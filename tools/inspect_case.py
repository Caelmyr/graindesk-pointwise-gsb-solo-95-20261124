#!/usr/bin/env python3
"""Throwaway inspection helper (kept for repeatable verification)."""
import json
from pathlib import Path

root = Path("/workspace/runtime-data")
for d in sorted((root / "plates").iterdir()):
    plate = json.loads((d / "plate.json").read_bytes())
    print(plate["id"], "|", plate["title"], "|", plate["width"], "x", plate["height"],
          "| rev", plate["revision"])
    for r in sorted(d.glob("report-*.json")):
        rep = json.loads(r.read_bytes())
        res = rep["results"]
        print("   report", rep["id"], "grains:", res["total"], "counted:", res["counted"],
              "grades:", [(g["hole"], g["count"]) for g in res["grades"]])
        for grain in res["grains"]:
            print("     grain", grain["id"], "area", grain["area_px"],
                  "eq_mm", None if grain["equivalent_mm"] is None else round(grain["equivalent_mm"], 3),
                  "grade", grain["grade"], "edge", grain["edge"])
