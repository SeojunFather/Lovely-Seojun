"""안착 방향(바닥면) 기준 좌표계 계산. NX 없이 테스트 가능한 순수 벡터 계산."""
from __future__ import division

import math


def _norm(v):
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-12:
        raise ValueError("0 벡터")
    return tuple(c / n for c in v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


class Frame(object):
    """절대좌표 안의 지그 좌표계. z 는 위쪽(제품이 놓인 바닥면의 반대 방향)."""

    def __init__(self, x, y, z):
        self.x, self.y, self.z = _norm(x), _norm(y), _norm(z)

    @classmethod
    def absolute(cls):
        return cls((1, 0, 0), (0, 1, 0), (0, 0, 1))

    @classmethod
    def from_bottom_normal(cls, outward_normal, hint_x=None):
        """바닥에 닿을 면의 바깥 법선(제품 밖을 향함)으로 좌표계를 만듭니다.
        지그 Z = -법선. X 는 hint_x(예: 바닥면의 가장 긴 모서리 방향)를 평면에 투영,
        없으면 절대 X, 그것도 평행하면 절대 Y 를 투영."""
        z = _norm(tuple(-c for c in outward_normal))
        cands = [hint_x] if hint_x else []
        cands += [(1, 0, 0), (0, 1, 0)]
        for h in cands:
            h = _norm(h)
            p = tuple(hc - _dot(h, z) * zc for hc, zc in zip(h, z))
            if math.sqrt(_dot(p, p)) > 1e-6:
                x = _norm(p)
                y = _cross(z, x)
                return cls(x, y, z)
        raise ValueError("X 축을 정할 수 없습니다.")

    def to_local(self, p):
        return (_dot(p, self.x), _dot(p, self.y), _dot(p, self.z))

    def to_abs(self, p):
        return tuple(p[0] * self.x[i] + p[1] * self.y[i] + p[2] * self.z[i] for i in range(3))

    def is_absolute(self, tol=1e-9):
        return (abs(self.x[0] - 1) < tol and abs(self.y[1] - 1) < tol and abs(self.z[2] - 1) < tol)


def local_bbox(points, frame):
    """점들(절대좌표)을 지그 좌표계로 옮겨 축정렬 바운딩박스를 구합니다."""
    loc = [frame.to_local(p) for p in points]
    return (min(p[0] for p in loc), min(p[1] for p in loc), min(p[2] for p in loc),
            max(p[0] for p in loc), max(p[1] for p in loc), max(p[2] for p in loc))
