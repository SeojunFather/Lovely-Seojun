import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jig_designer import load_config, compute_layout, bom_rows  # noqa: E402
from jig_designer.preview import layout_to_svg  # noqa: E402

BBOX = (0, 0, 0, 200, 120, 40)


def test_321_counts():
    lay = compute_layout(BBOX, load_config())
    assert len(lay.by_role("plate")) == 1
    assert len(lay.by_role("rest_pad")) == 3
    assert len(lay.by_role("locator")) == 3
    assert len(lay.by_role("clamp")) == 3  # top 모드: 받침 위 3곳
    assert lay.warnings == []


def test_rest_pads_touch_part_bottom_and_plate_top():
    cfg = load_config()
    lay = compute_layout(BBOX, cfg)
    plate = lay.by_role("plate")[0].bounds()
    for pad in lay.by_role("rest_pad"):
        b = pad.bounds()
        assert b[2] == pytest.approx(plate[5])
        assert b[5] == pytest.approx(BBOX[2])


def test_locators_touch_datum_faces_without_overlap():
    lay = compute_layout(BBOX, load_config())
    ys = [e for e in lay.by_role("locator") if e.name.startswith("LOCATOR_Y")]
    xs = [e for e in lay.by_role("locator") if e.name.startswith("LOCATOR_X")]
    assert all(e.bounds()[4] == pytest.approx(BBOX[1]) for e in ys)
    assert xs[0].bounds()[3] == pytest.approx(BBOX[0])


def test_everything_on_plate():
    lay = compute_layout(BBOX, load_config(None, {"clamp_mode": "both"}))
    p = lay.by_role("plate")[0].bounds()
    for e in lay.elements:
        b = e.bounds()
        assert p[0] <= b[0] and b[3] <= p[3]
        assert p[1] <= b[1] and b[4] <= p[4]


def test_margin_auto_grows_for_side_clamps():
    lay = compute_layout(BBOX, load_config(None, {"clamp_mode": "side", "plate_margin": 10}))
    assert any("여유" in w for w in lay.warnings)


def test_small_part_warning():
    lay = compute_layout((0, 0, 0, 30, 20, 4), load_config())
    assert lay.warnings


def test_bad_bbox():
    with pytest.raises(ValueError):
        compute_layout((0, 0, 0, 0, 10, 10), load_config())


def test_bom_groups_identical_parts():
    rows = bom_rows(compute_layout(BBOX, load_config()))
    pads = [r for r in rows if r[2] == "받침 패드"][0]
    assert pads[5] == 3


def test_svg_renders():
    svg = layout_to_svg(compute_layout(BBOX, load_config()))
    assert svg.startswith("<svg") and svg.count("<circle") == 6
