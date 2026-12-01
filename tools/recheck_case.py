#!/usr/bin/env python3
"""Recheck tool for the sealed solo95 case.

When the original plate is reopened after a (real, separately registered) A pull,
the actual left/right attribution may only be signed when all three independent
sources agree on one single placement:

  1. pull registry  - the recorded A leftmost tray cell *before* A was removed,
                      optionally plus the recorded shared 搭边 (overlap) cell;
  2. remaining real shadow - B's re-shot read, taken from the original position
                      with B untouched (its own uncaptured cells stay open);
  3. first original photos - the sealed A/B solo silhouettes and placements.

Three outcomes are always distinguishable:
  * confirmed          - exactly one shared placement survives;
  * still_multiple     - more than one placement survives;
  * contradiction      - no placement survives.

This tool never mutates sealed evidence. Its built-in self-test uses only
synthetic inputs written under cases/solo95/sim and labelled as simulation.
Run isolated: python -I tools/run_isolated.py tools/recheck_case.py --selftest
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from grain_desk import state  # noqa: E402


def evaluate(pull_registry, b_reread_cells, case_report):
    """Three-source verdict. A planned (not executed) registry is refused."""
    if pull_registry.get("status") != "executed":
        raise ValueError("提片登记必须是已执行记录；计划登记不能用于签实际归属。")
    candidates = case_report["final_solutions"]
    reread = set(b_reread_cells)
    pinned_cell = pull_registry.get("A_leftmost_cell_before_pull")
    overlap_cell = pull_registry.get("recorded_overlap_cell")

    survivors, rejections = [], []
    for index, item in enumerate(candidates):
        reasons = []
        if pinned_cell is not None and item["A_start"] != pinned_cell:
            reasons.append(f"A 起格 {item['A_start']} 与提片登记 {pinned_cell} 不符")
        if overlap_cell is not None and overlap_cell not in item["overlap_cells"]:
            reasons.append(f"登记搭边格 {overlap_cell} 不在摆法搭边 {item['overlap_cells']} 内")
        # B's re-shot may itself have uncaptured cells: every read cell must lie
        # inside this candidate's B footprint; unread cells stay open.
        if not reread.issubset(set(item["B_cells"])):
            reasons.append(f"B 新照实读 {sorted(reread)} 超出摆法 B 槽位 {item['B_cells']}")
        if reasons:
            rejections.append({"placement_id": f"P{index + 1}", "reasons": reasons})
        else:
            survivors.append(item)

    verdict = ("confirmed" if len(survivors) == 1
               else "still_multiple" if len(survivors) > 1 else "contradiction")
    signed = None
    if verdict == "confirmed":
        only = survivors[0]
        signed = {"A_start": only["A_start"], "B_start": only["B_start"],
                  "leftmost_piece": only["leftmost_piece"], "lamp_factor": only["lamp_factor"]}
    return {
        "verdict": verdict,
        "survivors": survivors,
        "rejections": rejections,
        "signed_actual_attribution": signed,
        "evidence_rule": "仅当提片登记、留下的实影、首次原照共同支持同一摆法时签实际归属；"
                         "只封槽的照仍用原槽证据，不接受拆过的照片顶替。",
    }


def selftest(case_dir, case_report):
    """Exercise all three verdicts with clearly labelled synthetic inputs."""
    sim_dir = case_dir / "sim"
    sim_dir.mkdir(parents=True, exist_ok=True)
    solutions = case_report["final_solutions"]
    assert len(solutions) >= 2, "自检需要至少两套候选摆法"
    p1, p2 = solutions[0], solutions[1]
    shared_overlap = sorted(set(p1["overlap_cells"]) & set(p2["overlap_cells"]))
    assert shared_overlap, "自检设计需要两候选存在公共搭边格"
    # Cells B occupies under BOTH candidates: a partial B re-shot that cannot
    # separate the placements.
    common_b = sorted(set(p1["B_cells"]) & set(p2["B_cells"]))
    assert common_b, "自检设计需要两候选的 B 槽位有公共格"

    scenarios = [
        ("confirmed",
         {"status": "executed", "A_leftmost_cell_before_pull": p1["A_start"]},
         p1["B_cells"]),
        ("still_multiple",
         {"status": "executed", "A_leftmost_cell_before_pull": None,
          "recorded_overlap_cell": shared_overlap[0]},
         common_b),
        ("contradiction",
         {"status": "executed", "A_leftmost_cell_before_pull": 99},
         p1["B_cells"]),
    ]
    outputs = []
    for name, registry, b_cells in scenarios:
        result = evaluate(registry, b_cells, case_report)
        assert result["verdict"] == name, (name, result)
        outputs.append({"scenario": name,
                        "input": {"pull_registry": registry, "B_reread_cells": b_cells},
                        "output": result})

    refused = None
    try:
        evaluate({"status": "planned_only_not_executed",
                  "A_leftmost_cell_before_pull": p1["A_start"]}, p1["B_cells"], case_report)
    except ValueError as exc:
        refused = str(exc)
    assert refused

    payload = {"simulation": True,
               "note": "合成复核输入，仅用于三态自检，不是本班实物证据。",
               "scenarios": outputs, "planned_registry_refused": refused}
    state.save_json(sim_dir / "recheck_selftest.json", payload)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root",
                        default=str(Path(__file__).resolve().parents[1] / "runtime-data"))
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--pull-registry")
    parser.add_argument("--b-reread-cells")
    args = parser.parse_args()
    root = Path(args.data_root).resolve()
    case_dir = root / "cases" / "solo95"
    case_report = json.loads((case_dir / "case_report.json").read_bytes())

    if args.selftest:
        print(json.dumps(selftest(case_dir, case_report), ensure_ascii=False, indent=2))
        return
    if not args.pull_registry or not args.b_reread_cells:
        raise SystemExit("实物复核需同时提供 --pull-registry JSON 文件与 --b-reread-cells 格位 JSON。")
    registry = json.loads(Path(args.pull_registry).read_bytes())
    b_cells = json.loads(Path(args.b_reread_cells).read_bytes())
    print(json.dumps(evaluate(registry, b_cells, case_report), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
