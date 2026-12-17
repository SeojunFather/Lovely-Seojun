import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jig_designer.nest import (PRESETS, nest_config, compute_nest_layout,  # noqa: E402
                               nest_bom_rows, dfm_lines)
from jig_designer.fasteners import select_bolt  # noqa: E402
from jig_designer.preview import layout_to_svg  # noqa: E402

BBOX = (0, 0, 0, 120, 60, 8)


def grades(res):
    return [g for g, _, _ in res.dfm]


def test_preset_fills_values():
    cfg = nest_config({"preset": "soldering"})
    assert "Durostone" in cfg["material"]
    assert cfg["clearance"] == PRESETS["soldering"]["clearance"]
    assert nest_config({"preset": "gono", "clearance": 0.01})["clearance"] == 0.01


def test_unknown_preset_and_mode():
    with pytest.raises(ValueError):
        nest_config({"preset": "nope"})
    with pytest.raises(ValueError):
        nest_config({"pocket_mode": "nope"})


def test_guide_mode_has_no_pocket_and_six_guides():
    res = compute_nest_layout(BBOX, nest_config())
    assert res.info["mode"] == "guide"  # 세장비 0.13 → 묻지 않음
    assert not res.by_role("pocket") and not res.by_role("notch")
    guides = res.by_role("guide")
    assert len(guides) == 6
    pb = res.by_role("plate")[0].bounds()
    assert pb[5] == pytest.approx(0.0)  # 평판 윗면 = 제품 바닥
    c = nest_config()["clearance"]
    for g in guides:
        b = g.bounds()
        gaps = [BBOX[0] - b[3], b[0] - BBOX[3], BBOX[1] - b[4], b[1] - BBOX[4]]
        assert max(gaps) == pytest.approx(c)  # 제품 면과 정확히 공차만큼 떨어짐
    assert "NG" not in grades(res)


def test_rect_mode_dogbone_uses_tool_diameter():
    res = compute_nest_layout((0, 0, 0, 120, 60, 40),
                              nest_config({"pocket_mode": "rect", "tool_diameter": 8}))
    rel = res.by_role("relief")
    t = res.info["tool"]
    assert len(rel) == 4 and all(e.diameter == t for e in rel)
    # 릴리프 원이 포켓 코너를 0.1mm 넘게 덮어야 함 (NX 부울 접촉 오류 방지)
    px0, py0 = res.pocket[0], res.pocket[1]
    e = min(rel, key=lambda e: e.origin[0] + e.origin[1])
    d = ((e.origin[0] - px0) ** 2 + (e.origin[1] - py0) ** 2) ** 0.5
    assert d == pytest.approx(t / 2.0 - 0.1)
    assert "NG" not in grades(res)


def test_exact_mode_is_flagged_ng():
    res = compute_nest_layout(BBOX, nest_config({"pocket_mode": "exact"}))
    assert "NG" in grades(res)


def test_ld_ratio_check():
    res = compute_nest_layout((0, 0, 0, 100, 50, 60),
                              nest_config({"pocket_mode": "rect", "pocket_depth": 20,
                                           "tool_diameter": 3}))
    assert any(g == "NG" and item == "포켓 깊이/공구" for g, item, _ in res.dfm)


def test_auto_embed_depth_by_slenderness():
    # 세장비 ≤1.5 가이드, ≤3 1/3, 초과 1/2
    r = compute_nest_layout((0, 0, 0, 60, 40, 90), nest_config())
    assert r.info["mode"] == "rect" and r.info["depth"] == pytest.approx(30.0)
    r = compute_nest_layout((0, 0, 0, 60, 40, 200), nest_config())
    assert r.info["frac"] == 0.5
    # 좁은 포켓은 공구 L/D 한계로 깊이 제한
    r = compute_nest_layout((0, 0, 0, 18.8, 5.9, 30.6), nest_config())
    assert r.info["tool"] == 4 and r.info["depth"] == pytest.approx(11.0)
    assert "NG" not in grades(r)


def test_holes_are_hole_features():
    r = compute_nest_layout(BBOX, nest_config())
    kinds = {e.hole["kind"] for e in r.elements if getattr(e, "hole", None)}
    assert kinds == {"counterbore", "simple", "series"}
    s = [e for e in r.elements if e.name.startswith("GUIDE_SCREW_")]
    assert len(s) == 6 and s[0].hole["thread"].startswith("M")


def test_bolt_selection_rules():
    assert select_bolt(90, 80, 12)["name"] == "M4"
    assert select_bolt(180, 120, 15)["name"] == "M5"
    assert select_bolt(300, 200, 20)["name"] == "M6"
    assert select_bolt(300, 200, 20, load="heavy")["name"] == "M8"
    thin = select_bolt(300, 200, 9)        # M6 카운터보어 6.5 → 살 2.5 부족 → 하향
    assert thin["name"] in ("M4", "M5")
    b = select_bolt(90, 80, 12)
    assert b["length"] in (12, 15, 16) and b["reasons"]


def test_holes_inside_plate_and_walls():
    for mode in ("guide", "rect"):  # noqa
        res = compute_nest_layout(BBOX, nest_config({"pocket_mode": mode}))
        pb = res.by_role("plate")[0].bounds()
        for e in res.elements:
            b = e.bounds()
            assert pb[0] - 1e-9 <= b[0] and b[3] <= pb[3] + 1e-9
            assert pb[1] - 1e-9 <= b[1] and b[4] <= pb[4] + 1e-9
        wall = [t for g, i, t in res.dfm if i == "최소 벽두께"]
        assert wall and not any(g == "NG" for g, i, _ in res.dfm if i == "최소 벽두께")


def test_bom_and_report_and_svg():
    cfg = nest_config()
    res = compute_nest_layout(BBOX, cfg)
    rows = nest_bom_rows(res, cfg)
    names = [r[1] for r in rows]
    assert "가이드 블록" in names and "다웰 핀" in names
    assert any("고정 볼트" in l for l in dfm_lines(res))
    assert layout_to_svg(res).startswith("<svg")
