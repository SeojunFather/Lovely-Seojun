import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jig_designer.nest import PRESETS, nest_config, compute_nest_layout, nest_bom_rows  # noqa: E402
from jig_designer.preview import layout_to_svg  # noqa: E402

BBOX = (0, 0, 0, 120, 60, 8)


def test_preset_fills_material_and_clearance():
    cfg = nest_config({"preset": "soldering"})
    assert "Durostone" in cfg["material"]
    assert cfg["clearance"] == PRESETS["soldering"]["clearance"]
    assert nest_config({"preset": "gono", "clearance": 0.01})["clearance"] == 0.01


def test_unknown_preset():
    with pytest.raises(ValueError):
        nest_config({"preset": "nope"})


def test_plate_and_pocket_depth():
    cfg = nest_config()
    lay = compute_nest_layout(BBOX, cfg)
    pb = lay.by_role("plate")[0].bounds()
    assert pb[5] == pytest.approx(4.0)  # 높이 8 * 0.5 < 5
    assert pb[2] == pytest.approx(-cfg["floor_thickness"])
    assert any("깊이" in w for w in lay.warnings)


def test_counts_and_inside_plate():
    lay = compute_nest_layout(BBOX, nest_config())
    assert len(lay.by_role("notch")) == 2
    assert len(lay.by_role("relief")) == 4
    assert len([e for e in lay.elements if e.name.startswith("MOUNT_HOLE_")]) == 4
    pb = lay.by_role("plate")[0].bounds()
    for e in lay.elements:
        b = e.bounds()
        assert pb[0] <= b[0] and b[3] <= pb[3] and pb[1] <= b[1] and b[4] <= pb[4]


def test_notches_on_long_sides():
    lay = compute_nest_layout(BBOX, nest_config())
    ys = sorted(e.origin[1] for e in lay.by_role("notch"))
    assert ys[0] < 0 and ys[1] > 60
    lay2 = compute_nest_layout((0, 0, 0, 40, 100, 8), nest_config())
    xs = sorted(e.origin[0] for e in lay2.by_role("notch"))
    assert xs[0] < 0 and xs[1] > 40


def test_mount_holes_clear_of_pocket():
    lay = compute_nest_layout(BBOX, nest_config())
    for e in lay.by_role("hole"):
        b = e.bounds()
        assert b[3] < BBOX[0] or b[0] > BBOX[3] or b[4] < BBOX[1] or b[1] > BBOX[4]


def test_features_can_be_disabled():
    cfg = nest_config({"finger_notch_diameter": 0, "corner_relief_diameter": 0,
                       "mount_hole_diameter": 0})
    lay = compute_nest_layout(BBOX, cfg)
    assert [e.role for e in lay.elements] == ["plate", "pocket"]


def test_bom_and_svg():
    cfg = nest_config()
    lay = compute_nest_layout(BBOX, cfg)
    rows = nest_bom_rows(lay, cfg)
    assert rows[0][4] == cfg["material"] and rows[1][5] == 4
    assert layout_to_svg(lay).startswith("<svg")
