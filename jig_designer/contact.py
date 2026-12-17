"""제품 바닥 접촉면(단면 선분) 계산: 자석 위치 등. NX 없이 동작."""
from __future__ import division

import math


def close_gaps(segs, tol=0.8):
    """짝이 없는 끝점끼리 이어서(작은 호를 현으로 대신) 닫힌 윤곽으로 만듭니다."""
    ends = [p for s in segs for p in s]

    def has_mate(p, k):
        return any(i != k and abs(p[0] - q[0]) < 1e-3 and abs(p[1] - q[1]) < 1e-3
                   for i, q in enumerate(ends))
    lone = [p for k, p in enumerate(ends) if not has_mate(p, k)]
    out = list(segs)
    used = set()
    for i, p in enumerate(lone):
        if i in used:
            continue
        best, bj = None, None
        for j, q in enumerate(lone):
            if j == i or j in used:
                continue
            d = math.hypot(p[0] - q[0], p[1] - q[1])
            if d <= tol and (best is None or d < best):
                best, bj = d, j
        if bj is not None:
            used.update((i, bj))
            out.append((p, lone[bj]))
    return out


def inside(pt, segs):
    """짝수-홀수 규칙 점 포함 판정."""
    x, y = pt
    c = False
    for (a, b) in segs:
        if (a[1] > y) != (b[1] > y):
            xc = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if xc > x:
                c = not c
    return c


def best_magnet_center(segs, box, d, step=0.1, cand=0.2):
    """접촉면(segs 로 둘러싼 영역, box 안)을 자석 원이 가장 많이 덮는 중심.
    반환: (x, y, 덮인 접촉면 mm², 자석 면적 대비 비율)"""
    x0, x1, y0, y1 = box
    segs = close_gaps([s for s in segs if all(x0 - 1e-6 <= p[0] <= x1 + 1e-6 and
                                              y0 - 1e-6 <= p[1] <= y1 + 1e-6 for p in s)])
    cells = []
    ny = int((y1 - y0) / step)
    nx = int((x1 - x0) / step)
    for j in range(ny):
        y = y0 + (j + 0.5) * step
        for i in range(nx):
            x = x0 + (i + 0.5) * step
            if inside((x, y), segs):
                cells.append((x, y))
    if not cells:
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0, 0.0, 0.0)
    r2 = (d / 2.0) ** 2
    best = None
    k = 0
    while x0 + k * cand <= x1 + 1e-9:
        cx = x0 + k * cand
        m = 0
        while y0 + m * cand <= y1 + 1e-9:
            cy = y0 + m * cand
            n = sum(1 for (x, y) in cells if (x - cx) ** 2 + (y - cy) ** 2 <= r2)
            # 같은 면적이면 접촉면 도심에 가까운 쪽
            if best is None or n > best[2]:
                best = (cx, cy, n)
            m += 1
        k += 1
    area = best[2] * step * step
    return (best[0], best[1], area, area / (math.pi * r2))


def contact_cells(segs, box, step=0.1):
    """접촉면 안의 격자 점들 (box 안)."""
    segs = close_gaps(segs)
    x0, x1, y0, y1 = box
    out = []
    for j in range(int((y1 - y0) / step)):
        y = y0 + (j + 0.5) * step
        for i in range(int((x1 - x0) / step)):
            x = x0 + (i + 0.5) * step
            if inside((x, y), segs):
                out.append((x, y))
    return out


def symmetric_magnets(segs, box, axis_x, sizes, min_cover=0.6, step=0.1, cand=0.2, along_x=True):
    """제품 중심선(axis_x: 길이 방향 중심 좌표)에 대칭인 자석 2개 위치.
    sizes: [(지름, 두께), ...] 큰 것부터. 양쪽 모두 접촉면 덮는 비율 ≥ min_cover 인 가장 큰 자석.
    반환: (지름, 두께, [(x, y), (x', y)], 덮는 비율) 또는 None"""
    cells = contact_cells(segs, box, step)
    if not cells:
        return None
    if not along_x:
        cells = [(y, x) for (x, y) in cells]
        box = (box[2], box[3], box[0], box[1])
    x0, x1, y0, y1 = box
    a2 = step * step
    best_any = None
    for (d, t) in sorted(sizes, key=lambda s: -s[0]):
        r2 = (d / 2.0) ** 2
        area = math.pi * r2
        best = None
        cx = x0
        while cx <= axis_x + 1e-9:
            cy = y0
            while cy <= y1 + 1e-9:
                mx = 2 * axis_x - cx
                a = b = 0
                for (x, y) in cells:
                    dy = (y - cy) ** 2
                    if dy > r2:
                        continue
                    if (x - cx) ** 2 + dy <= r2:
                        a += 1
                    if (x - mx) ** 2 + dy <= r2:
                        b += 1
                sc = min(a, b) * a2 / area
                if best is None or sc > best[0] + 1e-9:
                    best = (sc, cx, cy)
                cy += cand
            cx += cand
        sc, cx, cy = best
        pts = [(cx, cy), (2 * axis_x - cx, cy)]
        if not along_x:
            pts = [(y, x) for (x, y) in pts]
        res = (d, t, pts, sc)
        if best_any is None:
            best_any = res
        if sc >= min_cover:
            return res
    return res
