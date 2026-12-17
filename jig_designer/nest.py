"""안착(포켓) 지그 배치 계산 + CNC 가공성 검토 (NX 없이 동작).

치수측정, Laser 가공, Tape 조립, 부자재 조립, Soldering, 열융착, 고노(Go/No-go)
지그에 공통으로 쓰는 "제품을 포켓에 앉히는" 지그입니다.

가공 전제 (3축 머시닝센터, 평 엔드밀)
  - 포켓은 2.5D: 수직벽 + 평평한 바닥 → 위에서 한 번에 깎이고 언더컷이 없음
  - 내측 수직 코너는 공구 반경 R 이 남으므로 도그본 릴리프로 제품 모서리 간섭을 피함
  - 포켓 깊이 ≤ 공구 지름 × L/D 한계 (일반 엔드밀 3D)
"""
from __future__ import division

import copy
import math

from .fasteners import select_bolt, bolt_by_name, bolt_count, edge_distance, dowel_for
from .layout import Element, Layout

PRESETS = {
    "measure": {"label": "치수측정 지그", "material": "A6061 (흑색 아노다이징)",
                "clearance": 0.05, "load": "light", "min_wall": 3.0,
                "machining": "일반 초경 엔드밀. 아노다이징 두께(약 10~20㎛)만큼 포켓이 좁아지므로 공차에 반영."},
    "laser": {"label": "Laser 가공 지그", "material": "A6061 (흑색 아노다이징, 반사 방지)",
              "clearance": 0.1, "load": "medium", "min_wall": 3.0,
              "machining": "일반 초경 엔드밀. 레이저 조사 영역 아래는 관통 또는 도피 홈 검토."},
    "tape": {"label": "Tape 조립 지그", "material": "POM (백색)", "clearance": 0.1,
             "load": "light", "min_wall": 2.5,
             "machining": "POM은 열에 약해 고속 저절입, 버 제거 필요. 두께 10mm 이하 판은 휨 주의."},
    "sub_assembly": {"label": "부자재 조립 지그", "material": "POM (백색)", "clearance": 0.1,
                     "load": "light", "min_wall": 2.5,
                     "machining": "POM은 열에 약해 고속 저절입, 버 제거 필요."},
    "soldering": {"label": "Soldering 지그", "material": "Durostone (내열 합성석)",
                  "clearance": 0.15, "load": "medium", "min_wall": 3.0,
                  "machining": "유리섬유 복합재: 초경/다이아 코팅 공구, 분진 집진 필요, 공구 마모 큼."},
    "heat_staking": {"label": "열융착 지그", "material": "Durostone (내열 합성석)",
                     "clearance": 0.1, "load": "medium", "min_wall": 3.0,
                     "machining": "유리섬유 복합재: 초경/다이아 코팅 공구, 분진 집진 필요."},
    "gono": {"label": "고노(Go/No-go) 지그", "material": "SKD11 (HRC58~60)",
             "clearance": 0.02, "load": "light", "min_wall": 4.0,
             "machining": "열처리 후 정삭 또는 와이어컷/연삭 마무리 필요. 공차 ±0.005 수준이면 연삭."},
}

NEST_DEFAULTS = {
    "preset": "tape",
    "clearance": None,          # None 이면 프리셋 값
    "material": None,
    "load": None,               # light / medium / heavy (볼트 크기 선정)
    "base_material": "steel",   # 지그를 고정하는 상대물 (나사 물림 길이 계산)

    "pocket_mode": "guide",     # guide: 평판+가이드 블록 (최소 가공, 기본)
                                # rect: 2.5D 사각 포켓 / exact: 제품 형상 그대로 빼기 (비권장)
    "plate_thickness": 12.0,    # guide 모드 평판 두께
    "guide_height": 5.0,        # 제품 바닥에서 가이드 윗면까지 (제품 높이의 60% 이하로 자동 제한)
    "guide_length": 15.0,       # 제품 면을 따라가는 길이
    "guide_width": 10.0,        # 제품 면에 수직 방향 두께
    "guide_inset_ratio": 0.2,   # 끝단에서 안쪽으로 들어오는 비율
    "guide_screw": "M3",        # 가이드 고정 볼트 (플레이트 바닥에서 체결)
    "guide_material": "POM (백색)",
    "pocket_depth": 5.0,
    "depth_ratio": 0.5,
    "floor_thickness": 8.0,     # 포켓 바닥 아래 남는 두께
    "margin": None,             # None 이면 볼트·벽두께로 자동 계산

    # CNC 조건
    "tool_diameter": 6.0,       # 포켓 정삭 엔드밀
    "min_tool_diameter": 3.0,   # 사내 보유 최소 엔드밀
    "max_ld_ratio": 3.0,        # 일반 엔드밀 돌출 길이/지름 한계
    "min_wall": None,           # None 이면 프리셋 값
    "corner_relief": "dogbone",  # dogbone / none

    "finger_notch_diameter": 20.0,  # 0 이면 없음
    "bolt": None,               # None 이면 자동 선정, 예: "M5"
    "max_bolt_pitch": 150.0,
    "dowel": True,
}


def nest_config(user=None):
    cfg = copy.deepcopy(NEST_DEFAULTS)
    if user:
        cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
    preset = PRESETS.get(cfg["preset"])
    if preset is None:
        raise ValueError("알 수 없는 preset: {} (가능: {})".format(
            cfg["preset"], ", ".join(sorted(PRESETS))))
    for key in ("clearance", "material", "load", "min_wall"):
        if cfg.get(key) is None:
            cfg[key] = preset[key]
    cfg["label"] = preset["label"]
    cfg["machining_note"] = preset["machining"]
    if cfg["pocket_mode"] not in ("guide", "rect", "exact"):
        raise ValueError("pocket_mode 는 guide / rect / exact 중 하나입니다.")
    return cfg


class NestResult(Layout):
    def __init__(self, bbox, elements, warnings, bolt, dfm, pocket):
        Layout.__init__(self, bbox, elements, warnings)
        self.bolt = bolt
        self.dfm = dfm          # [(등급, 항목, 내용)] 등급: OK / 주의 / NG
        self.pocket = pocket    # (xmin, ymin, xmax, ymax, z_floor, z_top)


def compute_nest_layout(bbox, cfg):
    xmin, ymin, zmin, xmax, ymax, zmax = [float(v) for v in bbox]
    lx, ly, lz = xmax - xmin, ymax - ymin, zmax - zmin
    if lx <= 0 or ly <= 0 or lz <= 0:
        raise ValueError("바운딩박스 크기가 0 이하입니다: {}".format(bbox))

    warnings, els = [], []
    c = float(cfg["clearance"])
    tool_d = float(cfg["tool_diameter"])
    tool_r = tool_d / 2.0
    min_wall = float(cfg["min_wall"])
    mode = cfg["pocket_mode"]
    px0, py0, px1, py1 = xmin - c, ymin - c, xmax + c, ymax + c
    info = {"mode": mode, "depth": 0.0, "notches": [], "fd": 0.0, "guides": []}

    if mode == "guide":
        # 제품은 평판 윗면에 그대로 놓이고, 가이드 블록이 공차 c 를 두고 둘레를 잡음
        top = zmin
        thick = float(cfg["plate_thickness"])
        bottom = top - thick
        gh = min(float(cfg["guide_height"]), lz * 0.6)
        if gh < cfg["guide_height"]:
            warnings.append("제품이 얇아 가이드 높이를 {:g}mm로 줄였습니다.".format(round(gh, 3)))
        # 세워서 놓는 제품(높이 > 바닥 짧은 변 x2)은 넘어지지 않게 가이드를 높이의 30%까지 올림
        if lz > 2.0 * min(lx, ly) and gh < 0.3 * lz:
            gh = round(0.3 * lz, 1)
            warnings.append("세워 놓는 제품(높이 {:.1f} / 바닥 짧은 변 {:.1f})이라 넘어짐 방지를 위해 "
                            "가이드 높이를 {:g}mm(높이의 30%)로 올렸습니다.".format(lz, min(lx, ly), gh))
        info["depth"] = gh
        # 가이드 크기는 제품 크기에 맞춰 줄임 (작은 제품에 큰 블록이 겹치지 않게)
        short = min(lx, ly)
        gl = min(float(cfg["guide_length"]), max(5.0, 0.2 * max(lx, ly)))
        gw = min(float(cfg["guide_width"]), max(5.0, 0.3 * short))
        if gl < cfg["guide_length"] or gw < cfg["guide_width"]:
            warnings.append("제품 크기에 맞춰 가이드를 {:g} x {:g}mm로 줄였습니다.".format(
                round(gl, 1), round(gw, 1)))
        reach = c + gw
        guides = _guide_positions(xmin, ymin, xmax, ymax, c, gl, gw, cfg["guide_inset_ratio"])
        info["guides"] = guides
    else:
        depth = min(cfg["pocket_depth"], lz * cfg["depth_ratio"])
        if depth < cfg["pocket_depth"]:
            warnings.append("제품이 얇아 포켓 깊이를 {:g}mm로 줄였습니다.".format(round(depth, 3)))
        info["depth"] = depth
        floor = cfg["floor_thickness"]
        top = zmin + depth
        bottom = zmin - floor
        thick = top - bottom
        info["floor"] = floor
        reliefs = []
        if mode == "rect" and cfg["corner_relief"] == "dogbone":
            k = tool_r / math.sqrt(2.0)
            for (cx, cy, sx, sy) in ((px0, py0, -1, -1), (px1, py0, 1, -1),
                                     (px1, py1, 1, 1), (px0, py1, -1, 1)):
                reliefs.append((cx + sx * k, cy + sy * k))
        fd = float(cfg["finger_notch_diameter"] or 0)
        notches = []
        if fd:
            if fd < tool_d:
                fd = tool_d
                warnings.append("손가락 홈 지름을 공구 지름 {:g}mm로 키웠습니다.".format(tool_d))
            cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
            notches = [(cx, py0), (cx, py1)] if lx >= ly else [(px0, cy), (px1, cy)]
        info["notches"], info["fd"] = notches, fd
        reach = max(fd / 2.0 if fd else 0.0, tool_d if reliefs else 0.0)

    # --- 볼트 선정 → 필요한 여유(margin) 계산 반복 ---
    margin = cfg["margin"]
    bolt = None
    for _ in range(4):
        guess = margin if margin is not None else (reach + min_wall + 20.0)
        plx, ply = (px1 - px0) + 2 * guess, (py1 - py0) + 2 * guess
        bolt = select_bolt(plx, ply, thick, cfg["load"], cfg["base_material"], cfg["bolt"])
        ed = edge_distance(bolt)
        need = max(reach + min_wall + bolt["cbore_d"] / 2.0 + ed + 0.5, 2.0 * ed)
        if cfg["margin"] is not None:
            if margin < need:
                warnings.append("margin {:g}mm 가 볼트/벽두께 기준 {:.1f}mm 보다 작습니다."
                                .format(margin, need))
            break
        need = math.ceil(need)
        if margin is not None and abs(margin - need) < 1e-6:
            break
        margin = need

    plate = Element("plate", "NEST_PLATE", "block",
                    origin=(px0 - margin, py0 - margin, bottom),
                    size=((px1 - px0) + 2 * margin, (py1 - py0) + 2 * margin, thick),
                    material=cfg["material"], note=cfg["label"] + " 베이스")
    els.append(plate)
    pb = plate.bounds()

    if mode == "guide":
        gh = info["depth"]
        screw = cfg["guide_screw"]
        sb = bolt_by_name(screw)
        for i, g in enumerate(info["guides"], 1):
            (gx0, gy0, sx, sy, side) = g
            els.append(Element("guide", "GUIDE_{}".format(i), "block",
                               origin=(gx0, gy0, top), size=(sx, sy, gh),
                               material=cfg["guide_material"],
                               note="가이드 ({} 면, 공차 {:g})".format(side, c)))
            gcx, gcy = gx0 + sx / 2.0, gy0 + sy / 2.0
            els.append(Element("hole", "GUIDE_HOLE_{}".format(i), "cylinder",
                               origin=(gcx, gcy, bottom - 1.0), diameter=sb["hole"],
                               height=thick + 2.0, note="가이드 고정 {} (아래에서 체결)".format(screw),
                               op="subtract"))
            els.append(Element("hole", "GUIDE_CBORE_{}".format(i), "cylinder",
                               origin=(gcx, gcy, bottom - 1.0), diameter=sb["cbore_d"],
                               height=sb["cbore_depth"] + 1.0,
                               note="가이드 볼트 카운터보어 (바닥면)", op="subtract"))
    else:
        cut_h = (top - zmin) + 1.0
        if mode == "rect":
            els.append(Element("pocket", "POCKET", "block",
                               origin=(px0, py0, zmin), size=(px1 - px0, py1 - py0, cut_h),
                               note="2.5D 포켓 (공차 {:g})".format(c), op="subtract"))
            for i, (x, y) in enumerate(reliefs, 1):
                els.append(Element("relief", "CORNER_RELIEF_{}".format(i), "cylinder",
                                   origin=(x, y, zmin), diameter=tool_d, height=cut_h,
                                   note="도그본 릴리프 (공구 ø{:g})".format(tool_d), op="subtract"))
        else:
            els.append(Element("pocket", "POCKET", "block",
                               origin=(px0, py0, zmin), size=(px1 - px0, py1 - py0, cut_h),
                               note="제품 형상 빼기 (표시용)", op="subtract"))
        for i, (x, y) in enumerate(info["notches"], 1):
            els.append(Element("notch", "FINGER_NOTCH_{}".format(i), "cylinder",
                               origin=(x, y, zmin), diameter=info["fd"], height=cut_h,
                               note="손가락 홈", op="subtract"))

    # --- 플레이트 고정 볼트 ---
    ed = edge_distance(bolt)
    nx_, ny_ = bolt_count(pb[3] - pb[0], pb[4] - pb[1], cfg["max_bolt_pitch"])
    xs = _spread(pb[0] + ed, pb[3] - ed, nx_)
    ys = _spread(pb[1] + ed, pb[4] - ed, ny_)
    holes = [(x, y) for x in xs for y in ys
             if x in (xs[0], xs[-1]) or y in (ys[0], ys[-1])]
    for i, (x, y) in enumerate(holes, 1):
        els.append(Element("hole", "MOUNT_HOLE_{}".format(i), "cylinder",
                           origin=(x, y, bottom - 1.0), diameter=bolt["hole"],
                           height=thick + 2.0, note="{} 볼트 구멍".format(bolt["name"]),
                           op="subtract"))
        els.append(Element("hole", "MOUNT_CBORE_{}".format(i), "cylinder",
                           origin=(x, y, top - bolt["cbore_depth"]), diameter=bolt["cbore_d"],
                           height=bolt["cbore_depth"] + 1.0,
                           note="카운터보어 ø{:g} 깊이 {:g}".format(bolt["cbore_d"], bolt["cbore_depth"]),
                           op="subtract"))

    dowels = []
    if cfg["dowel"]:
        dd = dowel_for(bolt)
        off = bolt["cbore_d"] / 2.0 + dd / 2.0 + 4.0
        dowels = [(xs[0] + off, ys[0]), (xs[-1], ys[-1] - off * 1.5)]
        for i, (x, y) in enumerate(dowels, 1):
            els.append(Element("dowel", "DOWEL_{}".format(i), "cylinder",
                               origin=(x, y, bottom - 1.0), diameter=dd, height=thick + 2.0,
                               note="다웰 핀 ø{:g} H7 리머 (대각 비대칭)".format(dd),
                               op="subtract"))

    pocket = (px0, py0, px1, py1, zmin, top)
    res = NestResult((xmin, ymin, zmin, xmax, ymax, zmax), els, warnings, bolt, [], pocket)
    res.info = info
    res.thick = thick
    res.dfm.extend(review(res, cfg, holes, dowels))
    return res


def _guide_positions(xmin, ymin, xmax, ymax, c, gl, gw, inset_ratio):
    """긴 변 2개씩, 짧은 변 1개씩 = 6개. 반환: (x0, y0, size_x, size_y, 면)"""
    lx, ly = xmax - xmin, ymax - ymin
    out = []
    a = max(lx * inset_ratio, gl / 2.0)
    b = max(ly * inset_ratio, gl / 2.0)
    # 같은 변의 두 가이드가 겹치면 1개로
    two_x = (lx - 2 * a) >= gl + 2.0
    two_y = (ly - 2 * b) >= gl + 2.0
    if lx >= ly:
        xs = [xmin + a, xmax - a] if two_x else [(xmin + xmax) / 2.0]
        for x in xs:
            out.append((x - gl / 2.0, ymin - c - gw, gl, gw, "-Y"))
            out.append((x - gl / 2.0, ymax + c, gl, gw, "+Y"))
        cy = (ymin + ymax) / 2.0
        out.append((xmin - c - gw, cy - gl / 2.0, gw, gl, "-X"))
        out.append((xmax + c, cy - gl / 2.0, gw, gl, "+X"))
    else:
        ys = [ymin + b, ymax - b] if two_y else [(ymin + ymax) / 2.0]
        for y in ys:
            out.append((xmin - c - gw, y - gl / 2.0, gw, gl, "-X"))
            out.append((xmax + c, y - gl / 2.0, gw, gl, "+X"))
        cx = (xmin + xmax) / 2.0
        out.append((cx - gl / 2.0, ymin - c - gw, gl, gw, "-Y"))
        out.append((cx - gl / 2.0, ymax + c, gl, gw, "+Y"))
    return out


def _spread(a, b, n):
    if n <= 1:
        return [(a + b) / 2.0]
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def review(res, cfg, holes, dowels):
    """CNC 가공성 검토 항목. 등급: OK / 주의 / NG"""
    out = []
    info = res.info
    mode = info["mode"]
    tool_d = cfg["tool_diameter"]
    min_wall = cfg["min_wall"]
    c = cfg["clearance"]

    def add(ok, item, text):
        out.append(("OK" if ok is True else ("주의" if ok is None else "NG"), item, text))

    # 1. 가공 방식
    if mode == "guide":
        n = len(info["guides"])
        add(True, "가공 방식", "평판 + 가이드 블록 {}개: 플레이트는 윗면 정삭과 구멍 가공만, "
            "포켓 가공 없음 (제품 투영 면적 전체를 파내는 불필요 가공 제거)".format(n))
        if n >= 6:
            add(True, "위치결정", "긴 변 2점 + 짧은 변 1점 기준(3-2-1 평면 기준), 반대편 가이드로 "
                "공차 {:g}mm 안에서 구속. 제품 바닥은 평판 윗면이 지지".format(c))
        else:
            add(None, "위치결정", "제품이 작아 변마다 가이드 1개씩({}개): 회전은 공차 범위에서만 "
                "구속됩니다. 회전 정밀도가 중요하면 rect 모드를 검토하세요".format(n))
        add(None, "가이드 접촉", "가이드 위치는 바운딩박스 기준입니다. 제품에 컷아웃·라운드가 있으면 "
            "NX 실행 시 측정한 실제 간격을 확인하세요")
        gh = info["depth"]
        add(gh >= 2.0, "가이드 높이", "{:.2f}mm (제품 높이의 60% 이하, 2mm 이상 권장)".format(gh))
        bx, by, bz = res.bbox[3] - res.bbox[0], res.bbox[4] - res.bbox[1], res.bbox[5] - res.bbox[2]
        if bz > 2.0 * min(bx, by):
            add(None, "안착 안정성", "높이 {:.1f} / 바닥 짧은 변 {:.1f} = {:.1f}배: 세워 놓는 자세라 "
                "넘어짐·흔들림 주의. 더 넓은 면을 바닥으로 하는 방향도 검토하세요"
                .format(bz, min(bx, by), bz / min(bx, by)))
        add(None, "가이드 블록", "6면 밀링 단순 블록, 제품 닿는 모서리 C0.5 투입 가이드 권장")
    elif mode == "rect":
        add(True, "가공 방식", "2.5D 사각 포켓 (수직벽·평바닥): 3축 평 엔드밀 가공 가능, 언더컷 없음")
        add(None, "가공량", "제품 투영 면적 전체를 파냅니다. 최소 가공이 목적이면 pocket_mode 를 guide 로 쓰세요")
        add(True, "내측 코너", "도그본 릴리프 ø{:g} 4곳: 공구 R{:g}이 남아도 제품 모서리 간섭 없음"
            .format(tool_d, tool_d / 2.0) if cfg["corner_relief"] == "dogbone" else
            "포켓 코너 R{:g} 이 남음, 제품 모서리 확인 필요".format(tool_d / 2.0))
    else:
        add(False, "가공 방식", "제품 3D 형상 그대로 빼기: 경사·곡면·미세 홈이 남아 3축 엔드밀 가공 불가, "
            "불필요 가공 많음 (비권장)")

    # 2. 공구 L/D (포켓/손가락 홈)
    if mode != "guide":
        depth = info["depth"]
        ld = (depth + 1.0) / tool_d
        add(ld <= cfg["max_ld_ratio"], "포켓 깊이/공구",
            "깊이 {:.2f}mm / ø{:g} = L/D {:.1f} (한계 {:g})".format(depth, tool_d, ld, cfg["max_ld_ratio"]))
        add(info["floor"] >= max(5.0, min_wall), "포켓 바닥 두께",
            "{:g}mm (권장 ≥ {:g})".format(info["floor"], max(5.0, min_wall)))
        if info["notches"]:
            add(info["fd"] >= tool_d, "손가락 홈", "ø{:g} (공구 ø{:g})".format(info["fd"], tool_d))

    add(tool_d >= cfg["min_tool_diameter"], "공구 지름",
        "기준 공구 ø{:g}, 사내 최소 ø{:g}".format(tool_d, cfg["min_tool_diameter"]))

    # 3. 최소 벽두께 (구멍 ↔ 다른 가공부, 플레이트 끝)
    plate = res.by_role("plate")[0].bounds()
    bolt = res.bolt
    rounds = [(x, y, bolt["cbore_d"] / 2.0, "볼트 카운터보어") for x, y in holes]
    rounds += [(x, y, dowel_for(bolt) / 2.0, "다웰") for x, y in dowels]
    others = [e for e in res.elements if e.role in ("relief", "notch")]
    if mode == "guide":
        others += [e for e in res.elements if e.name.startswith("GUIDE_CBORE_")]
    worst = (1e9, "")
    px0, py0, px1, py1 = res.pocket[:4]
    for (x, y, r, name) in rounds:
        if mode != "guide":
            d = math.hypot(max(px0 - x, 0, x - px1), max(py0 - y, 0, y - py1)) - r
            if d < worst[0]:
                worst = (d, "{}↔포켓".format(name))
        else:
            for g in res.by_role("guide"):
                gb = g.bounds()
                d = math.hypot(max(gb[0] - x, 0, x - gb[3]), max(gb[1] - y, 0, y - gb[4])) - r
                if d < worst[0]:
                    worst = (d, "{}↔{}".format(name, g.name))
        for e in others:
            d = math.hypot(e.origin[0] - x, e.origin[1] - y) - r - e.diameter / 2.0
            if d < worst[0]:
                worst = (d, "{}↔{}".format(name, e.name))
        d = min(x - plate[0], plate[3] - x, y - plate[1], plate[4] - y) - r
        if d < worst[0]:
            worst = (d, "{}↔플레이트 끝".format(name))
    for e in others:
        d = min(e.origin[0] - plate[0], plate[3] - e.origin[0],
                e.origin[1] - plate[1], plate[4] - e.origin[1]) - e.diameter / 2.0
        if d < worst[0]:
            worst = (d, "{}↔플레이트 끝".format(e.name))
    if worst[1]:
        add(worst[0] >= min_wall - 1e-6, "최소 벽두께",
            "{:.1f}mm ({}) / 기준 {:g}mm".format(worst[0], worst[1], min_wall))

    # 4. 볼트 선정 근거
    for r in bolt["reasons"]:
        add(None if r.startswith("[주의]") else True, "고정 볼트", r)
    add(True, "고정 볼트", "{} {}개, 구멍 ø{:g} 관통 + 카운터보어 ø{:g}×{:g}".format(
        bolt["spec"], len(holes), bolt["hole"], bolt["cbore_d"], bolt["cbore_depth"]))
    if dowels:
        add(True, "다웰 핀", "ø{:g} H7 리머 {}개, 대각 비대칭 배치: 재조립 위치 반복성·오조립 방지"
            .format(dowel_for(bolt), len(dowels)))

    # 5. 권장 사항
    if mode != "guide":
        add(None, "포켓 입구", "C0.3~0.5 모따기 권장 (제품 투입 가이드, 버 방지)")
    add(None, "공차 지시", "제품 맞닿는 치수 +{:.2f}/0 지시 권장 (제품 최대치수 + 공차 {:g})"
        .format(max(0.02, c / 2.0), c))
    add(None, "재질 가공", cfg["machining_note"])
    if res.thick < 10 and "POM" in cfg["material"]:
        add(None, "판 휨", "POM 판 두께 {:.1f}mm: 10mm 미만은 가공 후 휨 가능성 큼".format(res.thick))
    return out


def dfm_lines(res):
    lines = []
    for grade, item, text in res.dfm:
        lines.append("[{}] {}: {}".format(grade, item, text))
    return lines


def nest_bom_rows(layout, cfg):
    plate = layout.by_role("plate")[0]
    bolt = layout.bolt
    holes = [e for e in layout.elements if e.name.startswith("MOUNT_HOLE_")]
    dowels = layout.by_role("dowel")
    rows = [[1, plate.name, "베이스", plate.spec(), plate.material, 1,
             "{} / 포켓 공차 {:g}mm".format(cfg["label"], cfg["clearance"])]]
    if holes:
        rows.append([2, "육각 구멍붙이 볼트", "체결", bolt["spec"], "SCM435 (강도 12.9)", len(holes),
                     "카운터보어 ø{:g}×{:g}".format(bolt["cbore_d"], bolt["cbore_depth"])])
    guides = layout.by_role("guide")
    if guides:
        g = guides[0]
        rows.append([len(rows) + 1, "가이드 블록", "위치결정", g.spec(), g.material, len(guides),
                     "제품 쪽 모서리 C0.5"])
        rows.append([len(rows) + 1, "육각 구멍붙이 볼트", "체결", "{} (가이드 고정)".format(cfg["guide_screw"]),
                     "SCM435", len(guides), "플레이트 바닥에서 체결, 가이드에 탭"])
    if dowels:
        d = dowels[0].diameter
        rows.append([len(rows) + 1, "다웰 핀", "위치결정", "ø{:g} m6 x {:g}".format(d, round(plate.size[2] + 2 * d)),
                     "SUJ2 (열처리)", len(dowels), "구멍 H7 리머"])
    return rows
