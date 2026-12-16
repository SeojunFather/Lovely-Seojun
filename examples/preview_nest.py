"""NX 없이 안착(포켓) 지그 배치 미리보기.

예) python examples/preview_nest.py 120 60 8 --preset soldering
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from jig_designer.nest import PRESETS, nest_config, compute_nest_layout, nest_bom_rows, dfm_lines  # noqa: E402
from jig_designer.preview import write_svg  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="안착 지그 미리보기")
    p.add_argument("length", type=float)
    p.add_argument("width", type=float)
    p.add_argument("height", type=float)
    p.add_argument("--preset", choices=sorted(PRESETS))
    p.add_argument("--mode", choices=["guide", "rect", "exact"])
    p.add_argument("--config", default=os.path.join(ROOT, "config", "nest_config.json"))
    p.add_argument("--out", default="nest_preview")
    a = p.parse_args()

    user = {}
    if os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as f:
            user = json.load(f)
    if a.preset:
        user["preset"] = a.preset
    if a.mode:
        user["pocket_mode"] = a.mode
    cfg = nest_config(user)
    lay = compute_nest_layout((0, 0, 0, a.length, a.width, a.height), cfg)

    print("[{}] 재질 {} / 공차 {:g}mm".format(cfg["label"], cfg["material"], cfg["clearance"]))
    for e in lay.elements:
        print("{:<16} {:<20} {}".format(e.name, e.spec(), e.note))
    for r in nest_bom_rows(lay, cfg):
        print("BOM:", r)
    print("--- CNC 가공성 검토 ---")
    for line in dfm_lines(lay):
        print(line)
    for w in lay.warnings:
        print("[주의]", w)
    print("SVG:", write_svg(lay, a.out + ".svg", scale=3.0))


if __name__ == "__main__":
    main()
