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
    assert cfg["material"] == "베이클라이트" and cfg["base_t"] == 20  # 실제 솔더 지그
    assert nest_config({"preset": "laser"})["material"].startswith("A6061")
    assert "재질" in nest_config({"preset": "tape"})["assumed"]
    assert cfg["clearance"] == PRESETS["soldering"]["clearance"]
    assert nest_config({"preset": "gono", "clearance": 0.01})["clearance"] == 0.01


def test_unknown_preset_and_mode():
    with pytest.raises(ValueError):
        nest_config({"preset": "nope"})
    with pytest.raises(ValueError):
        nest_config({"pocket_mode": "nope"})


def test_guide_mode_has_no_pocket_and_six_guides():
    res = compute_nest_layout(BBOX, nest_config({"pocket_mode": "guide"}))
    assert res.info["mode"] == "guide"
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


def test_auto_is_rect_with_tool_radius_corners():
    # 실측: 기본은 사각 포켓, 모서리 = 공구 R (릴리프 없음)
    res = compute_nest_layout((0, 0, 0, 30, 25, 6), nest_config({"preset": "laser"}))
    assert res.info["mode"] == "rect" and res.info["corner_style"] == "radius"
    assert not res.by_role("relief")
    # 짧은 변 25.4 → ø6 (R3), 실측 20~36 포켓 R3
    assert res.info["tool"] == 6.0
    cyl = [e for e in res.by_role("pocket") if e.kind == "cylinder"]
    assert len(cyl) == 4 and all(e.diameter == 6.0 for e in cyl)
    px0, py0 = res.pocket[:2]
    e = min(cyl, key=lambda e: e.origin[0] + e.origin[1])
    assert e.origin[0] == pytest.approx(px0 + 3.0) and e.origin[1] == pytest.approx(py0 + 3.0)
    assert "NG" not in grades(res)


def test_small_angular_pocket_uses_22_relief():
    # Master 스케치: ø2.2 릴리프, 중심은 모서리점에서 대각선 안쪽 1.1 (원이 모서리점을 지남)
    res = compute_nest_layout((0, 0, 0, 8.24, 6.24, 3), nest_config({"preset": "laser"}))
    assert res.info["corner_style"] == "relief"
    rel = res.by_role("relief")
    assert len(rel) == 4 and all(e.diameter == 2.2 for e in rel)
    px0, py0 = res.pocket[:2]
    e = min(rel, key=lambda e: e.origin[0] + e.origin[1])
    d = ((e.origin[0] - px0) ** 2 + (e.origin[1] - py0) ** 2) ** 0.5
    assert d == pytest.approx(1.1)
    assert e.origin[0] > px0 and e.origin[1] > py0


def test_exact_mode_is_flagged_ng():
    res = compute_nest_layout(BBOX, nest_config({"pocket_mode": "exact"}))
    assert "NG" in grades(res)


def test_embed_ratio_per_process():
    # 실측 묻힘 비율: Laser 0.5, 벤딩 0.75, Tape 1.4 (완전 묻힘은 제품 위 +1 까지)
    r = compute_nest_layout((0, 0, 0, 40, 30, 4), nest_config({"preset": "laser"}))
    assert r.info["depth"] == pytest.approx(2.0)
    r = compute_nest_layout((0, 0, 0, 40, 30, 4), nest_config({"preset": "bending"}))
    assert r.info["depth"] == pytest.approx(3.0)
    r = compute_nest_layout((0, 0, 0, 40, 30, 0.5), nest_config({"preset": "tape"}))
    assert r.info["depth"] == pytest.approx(0.7)
    r = compute_nest_layout((0, 0, 0, 40, 30, 10), nest_config({"preset": "tape"}))
    assert r.info["depth"] == pytest.approx(11.0)
    assert len(r.by_role("notch")) == 2  # 완전 묻힘 → 손가락 홈
    n = r.by_role("notch")[0]
    px0, py0, px1, py1 = r.pocket[:4]
    assert not (px0 < n.origin[0] < px1 and py0 < n.origin[1] < py1)  # 홈 중심은 포켓 밖
    r = compute_nest_layout((0, 0, 0, 40, 30, 10), nest_config({"preset": "laser"}))
    assert not r.by_role("notch")
    assert r.info["floor"] >= 3.0 - 1e-9


def test_thickness_steps_and_presets():
    from jig_designer.nest import snap_thickness
    assert snap_thickness(19) == 20 and snap_thickness(6) == 6 and snap_thickness(21) == 22.5
    g = compute_nest_layout((0, 0, 0, 120, 60, 4), nest_config({"preset": "laser"}))
    assert g.thick == 6.0 and g.bolt["name"] == "M3"
    h = compute_nest_layout(BBOX, nest_config({"preset": "heat_staking"}))
    assert h.thick == 35.0


def test_holes_are_hole_features():
    r = compute_nest_layout(BBOX, nest_config({"pocket_mode": "guide"}))
    kinds = {e.hole["kind"] for e in r.elements if getattr(e, "hole", None)}
    assert kinds == {"counterbore", "simple", "series"}
    s = [e for e in r.elements if e.name.startswith("GUIDE_SCREW_")]
    assert len(s) == 6 and s[0].hole["thread"].startswith("M")


def test_bolt_selection_rules():
    # 판 두께 기준 (실제 지그): ≤8T M3, ≤14T M5, 15T 이상 M6
    assert select_bolt(200, 100, 6)["name"] == "M3"
    assert select_bolt(90, 80, 12)["name"] == "M5"
    assert select_bolt(180, 120, 15)["name"] == "M6"
    assert select_bolt(300, 200, 20, load="heavy")["name"] == "M8"
    assert select_bolt(60, 40, 20)["name"] == "M5"   # 짧은 변 40 < M6 카운터보어 11 x 4
    b = select_bolt(90, 80, 12)
    assert b["length"] >= 12 and b["reasons"]


def test_holes_inside_plate_and_walls():
    for mode, pre in (("guide", "tape"), ("rect", "tape"), ("rect", "laser"), ("rect", "soldering")):
        res = compute_nest_layout(BBOX, nest_config({"pocket_mode": mode, "preset": pre}))
        pb = res.by_role("plate")[0].bounds()
        for e in res.elements:
            b = e.bounds()
            assert pb[0] - 1e-9 <= b[0] and b[3] <= pb[3] + 1e-9
            assert pb[1] - 1e-9 <= b[1] and b[4] <= pb[4] + 1e-9
        wall = [t for g, i, t in res.dfm if i == "최소 벽두께"]
        assert wall and not any(g == "NG" for g, i, _ in res.dfm if i == "최소 벽두께")


def test_bom_and_report_and_svg():
    cfg = nest_config({"pocket_mode": "guide"})
    res = compute_nest_layout(BBOX, cfg)
    rows = nest_bom_rows(res, cfg)
    names = [r[1] for r in rows]
    assert "가이드 블록" in names and "다웰 핀" in names
    assert any("고정 볼트" in l for l in dfm_lines(res))
    assert layout_to_svg(res).startswith("<svg")


def test_measure_jig_has_no_mount_holes():
    # Master: 측정 지그는 유리판 위에 올려 측정 → 볼트·다웰 없음, 재질 투명 PC, 전부 묻지 않음
    r = compute_nest_layout((0, 0, 0, 18.8, 5.9, 30.6), nest_config({"preset": "measure"}))
    assert not [e for e in r.elements if getattr(e, "hole", None)]
    assert "PC" in nest_config({"preset": "measure"})["material"]
    assert r.info["depth"] < 30.6 / 2 and not r.by_role("notch")
    assert "NG" not in grades(r)


def test_magnet_and_chamfer_for_magnetic_product():
    cfg = nest_config({"preset": "measure", "product_material": "SUS630 MIM"})
    assert cfg["magnet"] and cfg["edge_chamfer"] == 0.5
    r = compute_nest_layout((0, 0, 0, 18.8, 5.9, 30.6), cfg)
    mags = [e for e in r.elements if e.name.startswith("MAGNET_")]
    assert len(mags) == 2 and all(e.hole["cbore_d"] == 5.0 and e.hole["through"] for e in mags)
    assert r.info["floor"] >= 3.0 + 2.0 - 1e-9
    assert not nest_config({"preset": "measure", "product_material": "SUS304"})["magnet"]


def test_sections_give_regions_and_magnet_pads():
    from jig_designer.nest import silhouette_regions, contact_pads
    # 바닥 패드 2개(양 끝 다리) + 높이 6 에서 이어지는 선반 → 위에서 보면 하나
    secs = [(0.05, [(0, 4, 0, 6), (14, 19, 0, 6)]), (3.0, [(0, 1.5, 0, 6), (17.5, 19, 0, 6)]),
            (6.0, [(0.5, 18.5, 0.5, 5.9)])]
    assert silhouette_regions(secs, 5.0) == [(0, 4, 0, 6), (14, 19, 0, 6)]
    assert silhouette_regions(secs, 8.0) == [(0, 19, 0, 6)]
    assert contact_pads(secs) == [(0, 4, 0, 6), (14, 19, 0, 6)]
    cfg = nest_config({"preset": "measure", "product_material": "SUS630"})
    r = compute_nest_layout((0, 0, 0, 19, 6, 30.6), cfg, secs)
    # 바닥 접촉면 선분이 있으면: 중심선 대칭, 접촉면을 많이 덮는 위치
    segs = [((0, 0), (4, 0)), ((4, 0), (4, 6)), ((4, 6), (0, 6)), ((0, 6), (0, 0)),
            ((14, 0), (19, 0)), ((19, 0), (19, 6)), ((19, 6), (14, 6)), ((14, 6), (14, 0))]
    r = compute_nest_layout((0, 0, 0, 19, 6, 30.6), cfg, secs, segs)
    (x1, y1), (x2, y2) = r.info["magnets"]
    assert abs((x1 + x2) / 2 - 9.5) < 1e-6 and abs(y1 - y2) < 1e-9
    d, t, ej, cov = r.info["magnet_spec"]
    assert cov >= 0.6 and ej == d / 2.0
