"""안착(포켓) 지그 배치 계산 (NX 없이 동작).

제품을 플레이트에 파낸 포켓에 앉히는 지그입니다. 치수측정, Laser 가공,
Tape 조립, 부자재 조립, Soldering, 열융착, 고노(Go/No-go) 지그에 공통으로 씁니다.

NX에서는 실제 제품 형상을 플레이트에서 빼고(Subtract) 포켓 면을 공차만큼
오프셋합니다. 여기서는 바운딩박스 기준으로 나머지 요소 위치를 계산합니다.
"""
from __future__ import division

import copy

from .layout import Element, Layout

# 지그 유형별 기본값 (현장 일반값 기준의 출발점, config 에서 덮어쓰기 가능)
PRESETS = {
    "measure": {"label": "치수측정 지그", "material": "A6061 (흑색 아노다이징)",
                "clearance": 0.05},
    "laser": {"label": "Laser 가공 지그", "material": "A6061 (흑색 아노다이징, 반사 방지)",
              "clearance": 0.1},
    "tape": {"label": "Tape 조립 지그", "material": "POM (백색)", "clearance": 0.1},
    "sub_assembly": {"label": "부자재 조립 지그", "material": "POM (백색)", "clearance": 0.1},
    "soldering": {"label": "Soldering 지그", "material": "Durostone (내열 합성석)",
                  "clearance": 0.15},
    "heat_staking": {"label": "열융착 지그", "material": "Durostone (내열 합성석)",
                     "clearance": 0.1},
    "gono": {"label": "고노(Go/No-go) 지그", "material": "SKD11 (HRC58~60)",
             "clearance": 0.02},
}

NEST_DEFAULTS = {
    "preset": "tape",
    "clearance": None,          # None 이면 프리셋 값
    "material": None,           # None 이면 프리셋 값
    "pocket_depth": 5.0,        # 포켓 최대 깊이
    "depth_ratio": 0.5,         # 제품 높이 대비 최대 깊이 비율
    "floor_thickness": 8.0,     # 포켓 바닥 아래 남는 두께
    "margin": 25.0,             # 제품 외곽 ~ 플레이트 끝
    "finger_notch_diameter": 20.0,  # 0 이면 손가락 홈 없음
    "corner_relief_diameter": 4.0,  # 0 이면 코너 릴리프 없음 (사각 제품용)
    "mount_hole_diameter": 6.6,     # M6 관통, 0 이면 없음
    "mount_cbore_diameter": 11.0,
    "mount_cbore_depth": 6.5,
    "mount_hole_inset": 10.0,
}


def nest_config(user=None):
    cfg = copy.deepcopy(NEST_DEFAULTS)
    if user:
        cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
    preset = PRESETS.get(cfg["preset"])
    if preset is None:
        raise ValueError("알 수 없는 preset: {} (가능: {})".format(
            cfg["preset"], ", ".join(sorted(PRESETS))))
    if cfg["clearance"] is None:
        cfg["clearance"] = preset["clearance"]
    if cfg["material"] is None:
        cfg["material"] = preset["material"]
    cfg["label"] = preset["label"]
    return cfg


def compute_nest_layout(bbox, cfg):
    xmin, ymin, zmin, xmax, ymax, zmax = [float(v) for v in bbox]
    lx, ly, lz = xmax - xmin, ymax - ymin, zmax - zmin
    if lx <= 0 or ly <= 0 or lz <= 0:
        raise ValueError("바운딩박스 크기가 0 이하입니다: {}".format(bbox))

    warnings = []
    els = []
    c = float(cfg["clearance"])

    depth = min(cfg["pocket_depth"], lz * cfg["depth_ratio"])
    if depth < cfg["pocket_depth"]:
        warnings.append("제품이 얇아 포켓 깊이를 {:g}mm로 줄였습니다.".format(depth))
    floor = cfg["floor_thickness"]
    top = zmin + depth
    bottom = zmin - floor
    thick = top - bottom

    m = cfg["margin"]
    hole_d = cfg["mount_hole_diameter"]
    if hole_d:
        need = cfg["mount_hole_inset"] + cfg["mount_cbore_diameter"] / 2.0 + 3.0
        if m < need:
            warnings.append("플레이트 여유 {:g}mm가 볼트 구멍에 부족해 {:g}mm로 늘렸습니다."
                            .format(m, need))
            m = need

    plate = Element("plate", "NEST_PLATE", "block",
                    origin=(xmin - m, ymin - m, bottom),
                    size=(lx + 2 * m, ly + 2 * m, thick),
                    material=cfg["material"], note=cfg["label"] + " 베이스")
    els.append(plate)

    # 포켓 (미리보기/BOM용 표시. NX에서는 실제 제품 형상 + 공차로 파냄)
    els.append(Element("pocket", "POCKET", "block",
                       origin=(xmin - c, ymin - c, zmin - (c if c else 0)),
                       size=(lx + 2 * c, ly + 2 * c, top - zmin + (c if c else 0)),
                       note="제품 형상 + 공차 {:g}mm".format(c), op="subtract"))

    cut_h = (top - zmin) + 1.0  # 포켓 바닥부터 윗면 위로 1mm

    # 손가락 홈: 긴 변 양쪽 가운데
    fd = cfg["finger_notch_diameter"]
    if fd:
        short = min(lx, ly)
        if fd > short * 0.8:
            fd = round(short * 0.8, 1)
            warnings.append("제품이 작아 손가락 홈 지름을 {:g}mm로 줄였습니다.".format(fd))
        if fd / 2.0 > m - 3.0:
            warnings.append("손가락 홈이 플레이트 끝에 너무 가깝습니다. margin을 늘리세요.")
        cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
        if lx >= ly:
            pts = [(cx, ymin - c), (cx, ymax + c)]
        else:
            pts = [(xmin - c, cy), (xmax + c, cy)]
        for i, (px, py) in enumerate(pts, 1):
            els.append(Element("notch", "FINGER_NOTCH_{}".format(i), "cylinder",
                               origin=(px, py, zmin), diameter=fd, height=cut_h,
                               note="손가락 홈 (제품 꺼내기)", op="subtract"))

    # 코너 릴리프: 엔드밀 R 때문에 제품 모서리가 걸리지 않게
    rd = cfg["corner_relief_diameter"]
    if rd:
        corners = [(xmin - c, ymin - c), (xmax + c, ymin - c),
                   (xmax + c, ymax + c), (xmin - c, ymax + c)]
        for i, (px, py) in enumerate(corners, 1):
            els.append(Element("relief", "CORNER_RELIEF_{}".format(i), "cylinder",
                               origin=(px, py, zmin), diameter=rd, height=cut_h,
                               note="코너 릴리프", op="subtract"))

    # 고정 볼트 구멍: 플레이트 네 모서리, 카운터보어
    if hole_d:
        pb = plate.bounds()
        ins = cfg["mount_hole_inset"]
        cb_d, cb_t = cfg["mount_cbore_diameter"], cfg["mount_cbore_depth"]
        if cb_t > thick - 3.0:
            cb_t = max(thick - 3.0, 0.0)
            warnings.append("플레이트가 얇아 카운터보어 깊이를 {:g}mm로 줄였습니다.".format(cb_t))
        pts = [(pb[0] + ins, pb[1] + ins), (pb[3] - ins, pb[1] + ins),
               (pb[3] - ins, pb[4] - ins), (pb[0] + ins, pb[4] - ins)]
        for i, (px, py) in enumerate(pts, 1):
            els.append(Element("hole", "MOUNT_HOLE_{}".format(i), "cylinder",
                               origin=(px, py, bottom - 1.0), diameter=hole_d,
                               height=thick + 2.0, note="고정 볼트 관통", op="subtract"))
            if cb_t > 0:
                els.append(Element("hole", "MOUNT_CBORE_{}".format(i), "cylinder",
                                   origin=(px, py, top - cb_t), diameter=cb_d,
                                   height=cb_t + 1.0, note="카운터보어", op="subtract"))

    return Layout((xmin, ymin, zmin, xmax, ymax, zmax), els, warnings)


def nest_bom_rows(layout, cfg):
    plate = layout.by_role("plate")[0]
    holes = [e for e in layout.elements if e.name.startswith("MOUNT_HOLE_")]
    rows = [[1, plate.name, "베이스", plate.spec(), plate.material, 1,
             "{} / 포켓 공차 {:g}mm".format(cfg["label"], cfg["clearance"])]]
    if holes:
        rows.append([2, "고정 볼트", "체결", "M6 렌치볼트 (길이 현장 결정)", "SCM435", len(holes),
                     "카운터보어 {:g}".format(cfg["mount_cbore_diameter"])])
    return rows
