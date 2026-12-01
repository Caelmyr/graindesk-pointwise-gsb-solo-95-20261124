#!/usr/bin/env python3
"""Solve the sealed solo95 tray case.

Reads silhouettes from the sealed A/B solo plates with the original threshold
and scale, enumerates every integer-cell shift allowed by the work card, keeps
the placements that explain the captured shadow (black covered / white free /
uncaptured left open), then applies the transillumination readings under one
single lamp factor shared by the whole plate.

Outputs a case report next to the original graded inspections and records the
shift hand-off (sealed trough) plus the *planned* (not executed) A-pull registry.
Run isolated: python -I tools/solve_case.py --data-root runtime-data
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from grain_desk import state  # noqa: E402


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load_manifest(case_dir):
    return json.loads((case_dir / "case_manifest.json").read_bytes())


def threshold_cells(library, plate_id, grid, threshold):
    """Return occupied tray cells for a sealed plate, read with its own settings."""
    record = library.plate(plate_id)
    options = record["settings"]
    left, top, right, bottom = options["box"]
    raster = np.asarray(library.image(plate_id).crop((left, top, right, bottom)).convert("L"))
    foreground = raster <= threshold
    occupied = []
    for cell in range(1, grid["cells"] + 1):
        x0 = grid["left_margin_px"] + (cell - 1) * grid["cell_pitch_px"] - left
        x1 = x0 + grid["cell_pitch_px"]
        if x1 <= 0 or x0 >= foreground.shape[1]:
            continue
        window = foreground[:, max(x0, 0):min(x1, foreground.shape[1])]
        if float(window.mean()) >= 0.3:
            occupied.append(cell)
    return occupied


def shift_footprint(base, start_cell, base_min):
    """Translate a footprint so its leftmost cell lands on start_cell."""
    return [cell - base_min + start_cell for cell in base]


def explain_shadow(placement, observed_black, observed_white, n_cells):
    covered = set(placement)
    if not covered.issubset(set(range(1, n_cells + 1))):
        return False
    return observed_black.issubset(covered) and not (covered & observed_white)


def gray_to_notches(gray, trans):
    base = 2 + (trans["gray_for_notch2"] - gray) // trans["gray_step_per_notch"]
    return int(base)


def expected_notches(cell, cells_a, cells_b, notch_a, notch_b):
    value = 0
    if cell in cells_a:
        value += notch_a
    if cell in cells_b:
        value += notch_b
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=str(Path(__file__).resolve().parents[1] / "runtime-data"))
    args = parser.parse_args()
    root = Path(args.data_root).resolve()
    library = state.Library(root)
    case_dir = root / "cases" / "solo95"
    manifest = load_manifest(case_dir)
    grid = manifest["grid"]
    threshold = manifest["thresholds"]["gray_threshold"]

    # 1. Read the real silhouettes from the two independent sealed solo plates.
    read_a = threshold_cells(library, manifest["pieces"]["A"]["solo_plate"], grid, threshold)
    read_b = threshold_cells(library, manifest["pieces"]["B"]["solo_plate"], grid, threshold)
    assert read_a == manifest["pieces"]["A"]["footprint_from_solo"], (read_a, manifest["pieces"]["A"])
    assert read_b == manifest["pieces"]["B"]["footprint_from_solo"], (read_b, manifest["pieces"]["B"])
    base_a, base_b = sorted(read_a), sorted(read_b)
    min_a, min_b = base_a[0], base_b[0]

    acquisition = manifest["acquisition_card"]
    black = set(acquisition["observed_black_cells"])
    white = set(acquisition["observed_white_cells"])
    missing = set(acquisition["not_captured_cells"])
    # A black cell may be unphotographed (physically covered but its read is missing);
    # an observed white cell can never be marked missing.
    assert not (white & missing)
    constrained_black = black - missing

    # 2. Enumerate every work-card-allowed shift pair; shadow must be explained
    #    with one shared pair of A/B placements (no per-cell independent guesses).
    shadow_solutions = []
    for start_a in manifest["work_card"]["allowed_start_cells"]["A"]:
        cells_a = shift_footprint(base_a, start_a, min_a)
        for start_b in manifest["work_card"]["allowed_start_cells"]["B"]:
            cells_b = shift_footprint(base_b, start_b, min_b)
            union = sorted(set(cells_a) | set(cells_b))
            if explain_shadow(union, constrained_black, white, grid["cells"]):
                shadow_solutions.append({
                    "A_start": start_a, "B_start": start_b,
                    "A_cells": cells_a, "B_cells": cells_b,
                    "overlap_cells": sorted(set(cells_a) & set(cells_b)),
                    "leftmost_piece": ("A" if start_a < start_b
                                       else "B" if start_b < start_a else "tie"),
                })

    # 3. Transillumination: one lamp factor for the entire plate.
    trans = manifest["transillumination"]
    notch_a = manifest["pieces"]["A"]["attenuation_notches"]
    notch_b = manifest["pieces"]["B"]["attenuation_notches"]
    observed = {int(cell): gray_to_notches(gray, trans)
                for cell, gray in trans["read_cells_gray"].items()}
    factor_results = {}
    for factor in trans["lamp_factors"]:
        fits = []
        per_cell = []
        for item in shadow_solutions:
            ok = True
            rows = []
            for cell, observed_notches in observed.items():
                expected = expected_notches(cell, item["A_cells"], item["B_cells"],
                                            notch_a, notch_b) * factor
                row = {"cell": cell, "observed_notches": observed_notches,
                       "expected_notches": expected, "fits": expected == observed_notches}
                rows.append(row)
                ok = ok and row["fits"]
            per_cell.append({"A_start": item["A_start"], "B_start": item["B_start"], "cells": rows})
            if ok:
                fits.append({"A_start": item["A_start"], "B_start": item["B_start"]})
        factor_results[str(factor)] = {"fits": fits, "per_cell_checks": per_cell}

    viable_factors = [int(f) for f, result in factor_results.items() if result["fits"]]
    final_solutions = []
    for factor in viable_factors:
        for fit in factor_results[str(factor)]["fits"]:
            item = next(s for s in shadow_solutions
                        if s["A_start"] == fit["A_start"] and s["B_start"] == fit["B_start"])
            final_solutions.append({**item, "lamp_factor": factor,
                                    "leftmost_piece": ("A" if item["A_start"] < item["B_start"]
                                                       else "B" if item["B_start"] < item["A_start"]
                                                       else "tie")})

    leftmost_values = sorted({item["leftmost_piece"] for item in final_solutions})
    if len(final_solutions) == 1:
        attribution = "confirmed"
    elif len(leftmost_values) == 1:
        attribution = "placement_ambiguous_but_left_attribution_determined"
    else:
        attribution = "left_attribution_undetermined"

    # 4. Shift decision: sealed trough hand-off (no physical pull executed).
    planned_pull = {
        "status": "planned_only_not_executed",
        "rule": "若现场提走 A：提走前必须先登记 A 最左托槽格位，再不动 B 从同一原位另拍；"
                "本班只登记计划，不把打算提走当成已经提走。",
        "candidate_A_leftmost_cells": sorted({item["A_start"] for item in final_solutions}),
        "registry_rows": [
            {"placement_id": f"P{i + 1}", "A_start": item["A_start"], "B_start": item["B_start"],
             "A_leftmost_cell_before_pull": item["A_start"],
             "B_held_unchanged_at_start": item["B_start"],
             "lamp_factor": item["lamp_factor"]}
            for i, item in enumerate(final_solutions)
        ],
    }
    handoff = {
        "decision": "keep_trough_sealed",
        "reason": "实影+透照后仍有多套摆法且左边归属不能唯一确定；本班不报哪块起在左边，"
                  "保持原托槽封样，把 A/B 原来的搭边交给下一班。",
        "pull_A_registered_as_executed": False,
        "planned_pull": planned_pull,
    }

    def fingerprint(solutions):
        payload = json.dumps(solutions, sort_keys=True, ensure_ascii=False).encode()
        return hashlib.sha256(payload).hexdigest()

    report = {
        "case_id": "solo95",
        "saved_at": utc_now(),
        "evidence": {
            "solo_A_plate": manifest["pieces"]["A"]["solo_plate"],
            "solo_B_plate": manifest["pieces"]["B"]["solo_plate"],
            "solo_A_report": manifest["pieces"]["A"]["solo_report"],
            "solo_B_report": manifest["pieces"]["B"]["solo_report"],
            "shadow_plate": manifest["shadow_plate"],
            "trans_plate": manifest["transillumination"]["plate"],
            "manifest": "case_manifest.json",
        },
        "silhouette_read_with_original_settings": {
            "threshold": threshold, "A_cells": read_a, "B_cells": read_b,
        },
        "shadow_stage": {
            "observed_black_cells": sorted(black), "observed_white_cells": sorted(white),
            "not_captured_cells": sorted(missing),
            "constrained_black_cells": sorted(constrained_black),
            "solutions": shadow_solutions,
        },
        "transillumination_stage": {
            "observed_notches_by_cell": observed,
            "factor_results": factor_results,
            "viable_lamp_factors": viable_factors,
        },
        "final_solutions": final_solutions,
        "left_right_attribution": {
            "state": attribution,
            "determined_left_piece": leftmost_values[0] if len(leftmost_values) == 1 else None,
            "candidate_left_pieces": leftmost_values,
        },
        "shift_handoff": handoff,
        "original_grading": {
            "rule": "原单照等面积分档继续照用，见两块 solo plate 的封存 report，本报告不重算阈值。",
            "A_report_id": manifest["pieces"]["A"]["solo_report"],
            "B_report_id": manifest["pieces"]["B"]["solo_report"],
        },
        "solutions_fingerprint_sha256": fingerprint(final_solutions),
    }
    state.save_json(case_dir / "case_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
