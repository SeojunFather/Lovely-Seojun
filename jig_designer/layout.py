"""3-2-1 위치결정 원리로 지그 구성요소 배치를 계산합니다 (NX 없이 동작).

입력: 제품의 축정렬 바운딩박스 (xmin, ymin, zmin, xmax, ymax, zmax)
가정:
  - 제품 바닥면(-Z)이 1차 기준면, -Y 측면이 2차, -X 끝면이 3차 기준면
  - 제품은 이미 원하는 지그 자세로 절대좌표에 놓여 있음
출력: Element 리스트 (블록/원통) + 경고 메시지
"""
from __future__ import division


class Element(object):
    """지그 구성요소 하나.

    kind == "block":    origin = 최소 코너 (x, y, z), size = (dx, dy, dz)
    kind == "cylinder": origin = 바닥 중심 (x, y, z), diameter, height (+Z 방향)
    """

    def __init__(self, role, name, kind, origin, size=None, diameter=None,
                 height=None, material="", note="", op="add"):
        self.role = role
        self.op = op  # "add" = 새 바디, "subtract" = 플레이트에서 빼기
        self.name = name
        self.kind = kind
        self.origin = tuple(float(v) for v in origin)
        self.size = tuple(float(v) for v in size) if size else None
        self.diameter = diameter
        self.height = height
        self.material = material
        self.note = note

    def bounds(self):
        """(xmin, ymin, zmin, xmax, ymax, zmax)"""
        x, y, z = self.origin
        if self.kind == "block":
            dx, dy, dz = self.size
            return (x, y, z, x + dx, y + dy, z + dz)
        r = self.diameter / 2.0
        return (x - r, y - r, z, x + r, y + r, z + self.height)

    def spec(self):
        if self.kind == "block":
            return "{:g} x {:g} x {:g}".format(*self.size)
        return "D{:g} x H{:g}".format(self.diameter, self.height)

    def __repr__(self):
        return "Element({!r}, {}, {})".format(self.name, self.kind, self.spec())


class Layout(object):
    def __init__(self, bbox, elements, warnings):
        self.bbox = bbox
        self.elements = elements
        self.warnings = warnings

    def by_role(self, role):
        return [e for e in self.elements if e.role == role]


def compute_layout(bbox, cfg):
    xmin, ymin, zmin, xmax, ymax, zmax = [float(v) for v in bbox]
    lx, ly, lz = xmax - xmin, ymax - ymin, zmax - zmin
    if lx <= 0 or ly <= 0 or lz <= 0:
        raise ValueError("바운딩박스 크기가 0 이하입니다: {}".format(bbox))

    warnings = []
    els = []

    pad_d = cfg["rest_pad_diameter"]
    pad_h = cfg["rest_pad_height"]
    plate_t = cfg["plate_thickness"]
    loc_w = cfg["locator_width"]
    loc_l = cfg["locator_length"]
    engage = min(cfg["locator_engage"], lz * 0.5)
    if engage < cfg["locator_engage"]:
        warnings.append("제품 높이가 낮아 로케이터 접촉 높이를 {:g}mm로 줄였습니다.".format(engage))

    ix = max(lx * cfg["inset_ratio"], cfg["min_inset"], pad_d / 2.0)
    iy = max(ly * cfg["inset_ratio"], cfg["min_inset"], pad_d / 2.0)
    if 2 * ix >= lx or 2 * iy >= ly:
        warnings.append("제품이 작아 받침/로케이터 간격이 매우 좁습니다. 배치를 확인하세요.")
        ix = min(ix, lx / 4.0)
        iy = min(iy, ly / 4.0)

    plate_top = zmin - pad_h

    # 플레이트 여유: 측면 로케이터/클램프가 들어갈 자리 보장
    need = loc_w + 5.0
    if cfg["clamp_mode"] in ("side", "both"):
        need = max(need, cfg["side_clamp_gap"] + cfg["side_clamp_size"][0] + 5.0)
    margin = cfg["plate_margin"]
    if margin < need:
        warnings.append("플레이트 여유 {:g}mm가 부족해 {:g}mm로 늘렸습니다.".format(margin, need))
        margin = need

    # 1) 베이스 플레이트
    els.append(Element(
        "plate", "BASE_PLATE", "block",
        origin=(xmin - margin, ymin - margin, plate_top - plate_t),
        size=(lx + 2 * margin, ly + 2 * margin, plate_t),
        material=cfg["plate_material"],
        note="베이스 플레이트"))

    # 2) 1차 기준(Z): 받침 패드 3점 — 가능한 큰 삼각형
    rest_pts = [
        (xmin + ix, ymin + iy),
        (xmin + ix, ymax - iy),
        (xmax - ix, (ymin + ymax) / 2.0),
    ]
    for i, (px, py) in enumerate(rest_pts, 1):
        els.append(Element(
            "rest_pad", "REST_PAD_{}".format(i), "cylinder",
            origin=(px, py, plate_top), diameter=pad_d, height=pad_h,
            material=cfg["rest_pad_material"],
            note="1차 기준(Z) 받침"))

    loc_h = pad_h + engage  # 플레이트 윗면부터 로케이터 높이

    # 3) 2차 기준(Y): -Y 면에 로케이터 2개
    for i, px in enumerate((xmin + ix, xmax - ix), 1):
        els.append(Element(
            "locator", "LOCATOR_Y{}".format(i), "block",
            origin=(px - loc_l / 2.0, ymin - loc_w, plate_top),
            size=(loc_l, loc_w, loc_h),
            material=cfg["locator_material"],
            note="2차 기준(Y) 측면 로케이터"))

    # 4) 3차 기준(X): -X 면에 엔드 스톱 1개
    cy = (ymin + ymax) / 2.0
    els.append(Element(
        "locator", "LOCATOR_X1", "block",
        origin=(xmin - loc_w, cy - loc_l / 2.0, plate_top),
        size=(loc_w, loc_l, loc_h),
        material=cfg["locator_material"],
        note="3차 기준(X) 엔드 스톱"))

    # 5) 클램프
    mode = cfg["clamp_mode"]
    if mode not in ("top", "side", "both"):
        raise ValueError("clamp_mode는 top/side/both 중 하나여야 합니다: {}".format(mode))

    if mode in ("top", "both"):
        # 받침 바로 위에서 눌러야 제품이 휘지 않음
        for i, (px, py) in enumerate(rest_pts, 1):
            els.append(Element(
                "clamp", "CLAMP_TOP_{}".format(i), "cylinder",
                origin=(px, py, zmax), diameter=cfg["clamp_pad_diameter"],
                height=cfg["clamp_pad_height"],
                material="",
                note="상부 클램프 누름 위치 ({})".format(cfg["clamp_spec"])))

    if mode in ("side", "both"):
        gap = cfg["side_clamp_gap"]
        cl, cw, ch = cfg["side_clamp_size"]
        cz = plate_top
        ch = max(ch, loc_h)
        # +Y 에서 -Y 로케이터 쪽으로 밀기 (로케이터와 같은 X 위치)
        for i, px in enumerate((xmin + ix, xmax - ix), 1):
            els.append(Element(
                "clamp", "CLAMP_SIDE_Y{}".format(i), "block",
                origin=(px - cw / 2.0, ymax + gap, cz), size=(cw, cl, ch),
                note="측면 클램프 (+Y→-Y) ({})".format(cfg["clamp_spec"])))
        # +X 에서 -X 엔드 스톱 쪽으로 밀기
        els.append(Element(
            "clamp", "CLAMP_SIDE_X1", "block",
            origin=(xmax + gap, cy - cw / 2.0, cz), size=(cl, cw, ch),
            note="측면 클램프 (+X→-X) ({})".format(cfg["clamp_spec"])))

    layout = Layout((xmin, ymin, zmin, xmax, ymax, zmax), els, warnings)
    warnings.extend(check_interference(layout))
    return layout


def check_interference(layout):
    """제품 바운딩박스와 지그 요소가 겹치는지 간단히 확인 (접촉면은 허용)."""
    xmin, ymin, zmin, xmax, ymax, zmax = layout.bbox
    eps = 1e-6
    out = []
    for e in layout.elements:
        if e.role in ("rest_pad", "clamp") and e.kind == "cylinder":
            continue  # 받침/누름은 의도적으로 접촉
        a = e.bounds()
        overlap = (a[0] < xmax - eps and a[3] > xmin + eps and
                   a[1] < ymax - eps and a[4] > ymin + eps and
                   a[2] < zmax - eps and a[5] > zmin + eps)
        if overlap:
            out.append("{} 이(가) 제품 외곽과 겹칩니다.".format(e.name))
    return out
