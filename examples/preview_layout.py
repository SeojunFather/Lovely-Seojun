"""NX 없이 배치를 미리 보기: 제품 크기를 넣으면 평면도 SVG와 BOM CSV를 만듭니다.

예) python examples/preview_layout.py 200 120 40 --clamp both
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from jig_designer import load_config, compute_layout, write_bom_csv  # noqa: E402
from jig_designer.preview import write_svg  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="지그 배치 미리보기")
    p.add_argument("length", type=float, help="제품 X 길이")
    p.add_argument("width", type=float, help="제품 Y 폭")
    p.add_argument("height", type=float, help="제품 Z 높이")
    p.add_argument("--clamp", choices=["top", "side", "both"])
    p.add_argument("--config", default=os.path.join(ROOT, "config", "jig_config.json"))
    p.add_argument("--out", default="jig_preview")
    a = p.parse_args()

    overrides = {"clamp_mode": a.clamp} if a.clamp else None
    cfg = load_config(a.config if os.path.exists(a.config) else None, overrides)
    layout = compute_layout((0, 0, 0, a.length, a.width, a.height), cfg)

    for e in layout.elements:
        print("{:<16} {:<18} {}".format(e.name, e.spec(), e.note))
    for w in layout.warnings:
        print("[주의]", w)
    print("SVG:", write_svg(layout, a.out + ".svg"))
    print("BOM:", write_bom_csv(layout, a.out + "_BOM.csv"))


if __name__ == "__main__":
    main()
