import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jig_designer.frame import Frame, local_bbox  # noqa: E402


def test_absolute_bottom():
    f = Frame.from_bottom_normal((0, 0, -1))
    assert f.is_absolute()


def test_side_face_down():
    # +Y 면을 바닥으로: 지그 Z = -Y
    f = Frame.from_bottom_normal((0, 1, 0))
    assert f.z == pytest.approx((0, -1, 0))
    assert f.to_local(f.to_abs((1, 2, 3))) == pytest.approx((1, 2, 3))
    pts = [(0, 0, 0), (10, 20, 5)]
    b = local_bbox(pts, f)
    assert b[5] - b[2] == pytest.approx(20)  # 원래 Y 길이가 높이가 됨


def test_right_handed():
    f = Frame.from_bottom_normal((0.3, -0.5, 0.8), hint_x=(1, 1, 0))
    cx = (f.x[1] * f.y[2] - f.x[2] * f.y[1], f.x[2] * f.y[0] - f.x[0] * f.y[2],
          f.x[0] * f.y[1] - f.x[1] * f.y[0])
    assert cx == pytest.approx(f.z)
