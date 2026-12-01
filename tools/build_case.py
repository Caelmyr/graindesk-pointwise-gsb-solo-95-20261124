#!/usr/bin/env python3
"""Build the sealed GrainDesk tray case (solo95): A/B solo plates, combined shadow,
transillumination plate, work card and acquisition card.

All generated data lands under GRAINDESK_DATA (default runtime-data), split into
the app's normal plate library (plates/) and a case folder (cases/solo95/).
Run with -I and explicit paths; this script writes only inside the data root.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from grain_desk import state  # noqa: E402

# --- Tray geometry (the single shared grid for every evidence image) ---
N_CELLS = 12
CELL_PX = 60
BAND_TOP = 90
BAND_H = 120
LEFT_MARGIN = 40
WIDTH = LEFT_MARGIN * 2 + N_CELLS * CELL_PX
HEIGHT = 300
TROUGH_Y0, TROUGH_Y1 = BAND_TOP, BAND_TOP + BAND_H
RULER_Y = 250
INK_DARK = 30          # silhouette gray (threshold 110 -> foreground)
SHADOW_DARK = 18       # combined shadow gray
HATCH_GRAY = 125       # "not captured" hatch overlay, above threshold
TRANS_BASE = 200       # unread trans cells: neutral mid-light gray
WHITE = 248

# Case design (see case_manifest for full justification):
# Two shadow-explaining placements remain after the transillumination stage:
#   P1 A[1..5] + B[4..7] (A leftmost),  P2 A[3..7] + B[1..4] (B leftmost).
# Both keep their shared 搭边 at cell 4 (overlap, notch sum 3). The read
# cells {4, 8, 9} have identical sums under both placements (3, 0, 0):
# the gray-142 overlap read fits lamp 1x and rejects 2x (which would need
# 6 notches), while 8/9 are empty under both. Every discriminating cell
# stays unread, so the lamp is fixed at 1x and left/right attribution
# remains undetermined.
A_FOOTPRINT = [3, 4, 5, 6, 7]
B_FOOTPRINT = [1, 2, 3, 4]
SHADOW_BLACK = [1, 2, 3, 4, 5, 6, 7]
SHADOW_WHITE = [8, 9]
NOT_CAPTURED = [6, 10, 11, 12]          # 10-12 outside the photographed window; 6 inside
# gray 172 = 2 notches, every -30 gray adds one notch: 142->3, 232->0
TRANS_READ = {4: 142, 8: 232, 9: 232}
ALLOWED_START = {"A": (1, 3), "B": (1, 4)}
NOTCH = {"A": 2, "B": 1}
LAMP_FACTORS = (1, 2)
CAL_MM = 12.0
CAL_PX = 2 * CELL_PX                # two tray pitches = 12 mm -> 6 mm/cell
DEFAULT_THRESHOLD = 110
DEFAULT_MIN_AREA = 200


def cell_x0(index):
    return LEFT_MARGIN + (index - 1) * CELL_PX


def wavy_fill(draw, cells, top, bottom, seed, fill):
    """Dark silhouette with irregular top/bottom edges, spanning whole cell widths."""
    rng = np.random.default_rng(seed)
    for cell in cells:
        x0, x1 = cell_x0(cell), cell_x0(cell) + CELL_PX
        step = 10
        upper, lower = [], []
        for x in range(x0, x1 + 1, step):
            upper.append((x, top + int(rng.uniform(6, 22))))
            lower.append((x, bottom - int(rng.uniform(6, 22))))
        polygon = upper + list(reversed(lower))
        draw.polygon(polygon, fill=fill)
        draw.rectangle((x0, top + 24, x1, bottom - 24), fill=fill)


def hatch_cell(draw, cell):
    """Diagonal 'not captured' marker clipped strictly inside one cell."""
    x0, x1 = cell_x0(cell), cell_x0(cell) + CELL_PX
    span = TROUGH_Y1 - TROUGH_Y0
    for offset in range(-span, CELL_PX + span, 12):
        xa, xb = x0 + max(offset, 0), x0 + min(offset + span, CELL_PX)
        if xb <= xa:
            continue
        draw.line([xa, TROUGH_Y1 - (xa - x0 - offset),
                   xb, TROUGH_Y1 - (xb - x0 - offset)],
                  fill=HATCH_GRAY, width=2)


def base_canvas():
    image = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(image)
    draw.rectangle((LEFT_MARGIN, TROUGH_Y0, LEFT_MARGIN + N_CELLS * CELL_PX, TROUGH_Y1),
                   outline=150, width=2)
    for cell in range(1, N_CELLS + 1):
        x = cell_x0(cell)
        draw.line((x, TROUGH_Y0, x, TROUGH_Y1), fill=170, width=1)
        draw.text((x + 4, TROUGH_Y0 - 18), str(cell), fill=90)
    return image, draw


def add_ruler(draw):
    x0, x1 = cell_x0(1), cell_x0(1) + CAL_PX
    draw.line((x0, RULER_Y, x1, RULER_Y), fill=60, width=2)
    for x in range(x0, x1 + 1, 20):
        draw.line((x, RULER_Y - 6, x, RULER_Y + 6), fill=60, width=2)
    draw.text((x0 + 30, RULER_Y + 10), "12 mm", fill=60)


def solo_image(footprint, seed):
    image, draw = base_canvas()
    wavy_fill(draw, footprint, TROUGH_Y0 + 12, TROUGH_Y1 - 12, seed, INK_DARK)
    add_ruler(draw)
    return image.convert("RGB")


def shadow_image():
    """One continuous dark block; the in-window uncaptured cell gets a hatch marker."""
    image, draw = base_canvas()
    draw.rectangle((cell_x0(min(SHADOW_BLACK)), TROUGH_Y0 + 10,
                    cell_x0(max(SHADOW_BLACK)) + CELL_PX, TROUGH_Y1 - 10), fill=SHADOW_DARK)
    for cell in NOT_CAPTURED:
        if cell not in SHADOW_BLACK:
            continue
        hatch_cell(draw, cell)
        draw.rectangle((cell_x0(cell) + 12, TROUGH_Y0 + 2,
                        cell_x0(cell) + 46, TROUGH_Y0 + 22), fill=SHADOW_DARK)
        draw.text((cell_x0(cell) + 15, TROUGH_Y0 + 5), "N/A", fill=235)
    add_ruler(draw)
    return image.convert("RGB")


def trans_image():
    image, draw = base_canvas()
    for cell in range(1, N_CELLS + 1):
        if cell in NOT_CAPTURED:
            hatch_cell(draw, cell)
            draw.rectangle((cell_x0(cell) + 12, TROUGH_Y0 + 2,
                            cell_x0(cell) + 46, TROUGH_Y0 + 22), fill=WHITE)
            draw.text((cell_x0(cell) + 15, TROUGH_Y0 + 5), "N/A", fill=60)
            continue
        gray = TRANS_READ.get(cell, TRANS_BASE)
        draw.rectangle((cell_x0(cell) + 2, TROUGH_Y0 + 2,
                        cell_x0(cell) + CELL_PX - 2, TROUGH_Y1 - 2), fill=gray)
        if cell in TRANS_READ:
            draw.text((cell_x0(cell) + 6, TROUGH_Y1 - 24), str(gray), fill=40)
    add_ruler(draw)
    return image.convert("RGB")


def plate_options():
    return {
        "box": [LEFT_MARGIN - 12, TROUGH_Y0 - 28, cell_x0(11) + CELL_PX + 12, TROUGH_Y1 + 28],
        "threshold": DEFAULT_THRESHOLD,
        "min_area": DEFAULT_MIN_AREA,
        "calibration": {"points": [[cell_x0(1), RULER_Y],
                                   [cell_x0(1) + CAL_PX, RULER_Y]], "mm": CAL_MM},
        "holes": [4, 8, 12, 16, 20],
        "excluded": [],
    }


def make_plate(library, image, title, filename, options, role):
    row = library.create(image, title, filename)
    library.update(row["id"], row["revision"], options)
    sidecar = {
        "case_id": "solo95",
        "role": role,
        "sealed": True,
        "note": "本板为 solo95 案封存原照/实影，阈值与标尺按工卡固定，不得重配。",
    }
    state.save_json(library.directory(row["id"]) / "case_sidecar.json", sidecar)
    return library.plate(row["id"])


def save_report(library, plate_id, options, title):
    record = library.plate(plate_id)
    return library.save_report(plate_id, record["revision"], options, title)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=str(Path(__file__).resolve().parents[1] / "runtime-data"))
    args = parser.parse_args()
    root = Path(args.data_root).resolve()
    library = state.Library(root)
    case_dir = root / "cases" / "solo95"
    raw_dir = case_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    image_a = solo_image(A_FOOTPRINT, seed=71)
    image_b = solo_image(B_FOOTPRINT, seed=97)
    image_shadow = shadow_image()
    image_trans = trans_image()
    for name, image in (("soloA_source.png", image_a), ("soloB_source.png", image_b),
                        ("combined_shadow.png", image_shadow), ("transillumination.png", image_trans)):
        image.save(raw_dir / name)

    options = plate_options()
    plate_a = make_plate(library, image_a, "solo95 · 试片 A 单照（封存）", "soloA_source.png",
                         options, "solo_A")
    plate_b = make_plate(library, image_b, "solo95 · 试片 B 单照（封存）", "soloB_source.png",
                         options, "solo_B")
    plate_shadow = make_plate(library, image_shadow, "solo95 · 同槽实影（一整块黑影）",
                              "combined_shadow.png", options, "combined_shadow")
    plate_trans = make_plate(library, image_trans, "solo95 · 同槽透照读数",
                             "transillumination.png", options, "transillumination")

    report_a = save_report(library, plate_a["id"], options, "solo95 · A 原单照等面积分档（封存）")
    report_b = save_report(library, plate_b["id"], options, "solo95 · B 原单照等面积分档（封存）")

    manifest = {
        "case_id": "solo95",
        "created_for": "GrainDesk 背照托盘双试片同槽实影判定",
        "grid": {"cells": N_CELLS, "cell_pitch_px": CELL_PX, "cell_pitch_mm": CAL_MM / 2,
                 "trough_y": [TROUGH_Y0, TROUGH_Y1], "left_margin_px": LEFT_MARGIN},
        "thresholds": {"gray_threshold": DEFAULT_THRESHOLD, "min_area_px": DEFAULT_MIN_AREA,
                       "calibration_mm": CAL_MM, "calibration_px": CAL_PX},
        "pieces": {
            "A": {"solo_plate": plate_a["id"], "solo_report": report_a["id"],
                  "footprint_from_solo": A_FOOTPRINT, "attenuation_notches": NOTCH["A"]},
            "B": {"solo_plate": plate_b["id"], "solo_report": report_b["id"],
                  "footprint_from_solo": B_FOOTPRINT, "attenuation_notches": NOTCH["B"]},
        },
        "work_card": {
            "allowed_start_cells": ALLOWED_START,
            "movement": "只沿槽横向挪整数格；不转、不变形；每块各一片且都在槽内",
        },
        "acquisition_card": {
            "photographed_window_cells": [1, 2, 3, 4, 5, 6, 7, 8, 9],
            "not_captured_cells": NOT_CAPTURED,
            "observed_black_cells": SHADOW_BLACK,
            "observed_white_cells": SHADOW_WHITE,
            "rule": "已拍黑格必须被盖到；已拍白格不能被盖；未拍格留缺、不参与约束",
        },
        "transillumination": {
            "plate": plate_trans["id"],
            "gray_for_notch2": 172,
            "gray_step_per_notch": 30,
            "gray_to_notches": {str(gray): 2 + (172 - gray) // 30
                                for gray in TRANS_READ.values()},
            "read_cells_gray": {str(k): v for k, v in TRANS_READ.items()},
            "single_piece_notches": {"A": NOTCH["A"], "B": NOTCH["B"]},
            "overlap_rule": "重叠格单片衰减相加",
            "lamp_factors": list(LAMP_FACTORS),
            "factor_rule": "整张透照共用同一灯倍率；实读刻数=本格单片衰减之和×灯倍率",
        },
        "shadow_plate": plate_shadow["id"],
        "raw_dir": str(raw_dir.relative_to(root)),
        "status": "sealed_pending_solve",
    }
    state.save_json(case_dir / "case_manifest.json", manifest)
    print(json.dumps({
        "plate_A": plate_a["id"], "plate_B": plate_b["id"],
        "shadow_plate": plate_shadow["id"], "trans_plate": plate_trans["id"],
        "report_A": report_a["id"], "report_B": report_b["id"],
        "case_dir": str(case_dir),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
