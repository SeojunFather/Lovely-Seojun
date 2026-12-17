"""안착 지그 배치 계산 + CNC 가공성 검토 (NX 없이 동작).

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

from .fasteners import (select_bolt, select_guide_screw, bolt_count, edge_distance,
                        dowel_for, thread_spec)
from .layout import Element, Layout

# 공정별 기본값: Master 실제 지그 53종 분석(설계 기준표, 2026-12-17)
#   base_t   : 이 공정 베이스로 실제로 쓴 판 두께 (필요 두께가 더 크면 두께 단계에서 올림)
#   assumed  : 실제 지그 자료(사양서)가 없어 가장 흔한 값으로 가정한 항목
BAKE = "베이클라이트: 초경 공구, 분진 집진, 모서리 깨짐 주의(C0.3 모따기). 열에 강해 솔더·열융착에 사용."
ALU = "알루미늄 아노다이징: 아노다이징 두께(약 10~20㎛)만큼 포켓이 좁아지므로 공차에 반영."
PRESETS = {
    "measure": {"label": "치수측정 지그", "material": "베이클라이트 (소형 블록은 아세탈)",
                "base_t": 15, "clearance": 0.2, "load": "light", "min_wall": 1.5, "machining": BAKE},
    "cmm": {"label": "CMM·EOL 검사 지그", "material": "베이클라이트", "base_t": 30,
            "clearance": 0.2, "load": "light", "min_wall": 1.5, "machining": BAKE},
    "laser": {"label": "Laser 가공 지그", "material": "A6061 + 아노다이징", "base_t": 6,
              "clearance": 0.2, "load": "medium", "min_wall": 1.5, "machining": ALU},
    "laser_weld": {"label": "Laser 용접 지그", "material": "A6061 + 아노다이징", "base_t": 15,
                   "clearance": 0.2, "load": "medium", "min_wall": 1.5, "machining": ALU},
    "heat_staking": {"label": "열융착 지그", "material": "베이클라이트", "base_t": 35,
                     "clearance": 0.2, "load": "medium", "min_wall": 1.5, "machining": BAKE},
    "soldering": {"label": "Soldering 지그", "material": "베이클라이트", "base_t": 20,
                  "clearance": 0.2, "load": "light", "min_wall": 1.5, "machining": BAKE},
    "induction": {"label": "유도가열 접합 지그", "material": "A6061", "base_t": 10,
                  "clearance": 0.2, "load": "medium", "min_wall": 1.5, "machining": ALU},
    "tensile": {"label": "인장력 시험 지그", "material": "A6061", "base_t": 12,
                "clearance": 0.2, "load": "heavy", "min_wall": 1.5, "machining": ALU},
    "rf": {"label": "RF 검사 지그", "material": "베이클라이트", "base_t": 8, "clearance": 0.2,
           "load": "light", "min_wall": 1.5, "machining": BAKE, "assumed": ["재질"]},
    "bending": {"label": "벤딩·프레스 지그", "material": "A6061", "base_t": 20, "clearance": 0.2,
                "load": "heavy", "min_wall": 1.5, "machining": ALU, "assumed": ["재질"]},
    "tape": {"label": "Tape 조립 지그", "material": "베이클라이트", "base_t": 6, "clearance": 0.2,
             "load": "light", "min_wall": 1.5, "machining": BAKE, "assumed": ["재질", "판 두께"]},
    "sub_assembly": {"label": "부자재 조립 지그", "material": "베이클라이트", "base_t": 6,
                     "clearance": 0.2, "load": "light", "min_wall": 1.5, "machining": BAKE,
                     "assumed": ["재질", "판 두께"]},
    "gono": {"label": "고노(Go/No-go) 지그", "material": "SKD11 (HRC58~60)", "base_t": 20,
             "clearance": 0.02, "load": "light", "min_wall": 3.0,
             "machining": "열처리 후 정삭 또는 와이어컷/연삭 마무리 필요.",
             "assumed": ["재질", "판 두께", "공차"]},
}
GUIDE_MIN = 8.0
# 실제 지그에서 쓰는 판 두께 단계
THICK_STEPS = [6, 8, 10, 12, 15, 20, 22.5, 25, 30, 35]
# 기준표의 미확정 항목: 가장 흔한 실제 값으로 가정하고 리포트에 남김
ASSUMPTIONS = [
    "볼트 중심~판 끝 = 카운터보어 반지름 + 1.5mm (실제 M3 4.0~5.4, M5 5~8 범위)",
    "다웰 핀 구멍 H7 리머, 핀 m6 (x_t 에 공차가 없어 일반값)",
    "포켓 여유 편측 0.2mm (열융착 수정서: 0.2 더 키움)",
    "관통·카운터보어 = NX 구멍 시리즈 ISO 소켓헤드 Normal(H13) 값 (Master 결정)",
]

NEST_DEFAULTS = {
    "preset": "tape",
    "clearance": None,          # None 이면 프리셋 값
    "material": None,
    "load": None,               # light / medium / heavy (볼트 크기 선정)
    "base_material": "steel",   # 지그를 고정하는 상대물 (나사 물림 길이 계산)

    # auto : 제품 높이/바닥 짧은 변(세장비)으로 묻힘 깊이를 판단해서 guide 또는 rect 선택
    # guide: 평판 + 가이드 블록 (포켓 없음)
    # rect : 2.5D 사각 포켓 (깊이 = embed 비율 x 제품 높이)
    # exact: 제품 형상 그대로 빼기 (비권장)
    "pocket_mode": "auto",
    # 세장비 구간별 묻힘 비율: [상한, 비율]. 0 이면 묻지 않고 가이드
    "embed_rules": [[1.5, 0.0], [3.0, 0.3333], [1e9, 0.5]],
    "pocket_depth": None,       # 직접 지정(mm) 하면 embed_rules 무시
    "floor_thickness": 5.0,     # 포켓 바닥 아래 최소 두께 (판 두께 단계로 올리면 더 두꺼워짐)
    "plate_thickness": None,    # None 이면 공정 base_t, 포켓이 있으면 깊이+바닥을 두께 단계로 올림
    "margin": None,             # None 이면 볼트·벽두께로 자동 계산

    "guide_height": 5.0,
    "guide_length": 15.0,
    "guide_width": 10.0,
    "guide_inset_ratio": 0.2,
    "guide_material": None,     # None 이면 판과 같은 재질 (실제 지그: 가이드도 판 재질)

    # CNC 조건
    "tool_diameter": 12.0,      # 사용할 엔드밀 최대값 (포켓 폭·깊이에 맞춰 자동 선정)
    "std_tools": [12, 10, 8, 6, 5, 4, 3, 2],
    "min_tool_diameter": 3.0,   # 사내 보유 최소 엔드밀
    "max_ld_ratio": 3.0,        # 일반 엔드밀 돌출 길이/지름 한계
    "min_wall": None,
    "corner_relief": "dogbone",

    "finger_notch_diameter": 20.0,  # 포켓 위로 나온 제품이 10mm 미만일 때만
    "bolt": None,
    "max_bolt_pitch": 50.0,     # 실제 지그 베이스 볼트 50mm 격자
    "dowel": True,
    "screw_standard": "ISO 4762",
}


RELIEF_OVERCUT = 1.1  # 모서리 릴리프 원이 포켓 모서리점을 대각선으로 넘어서는 양 (Master 기준)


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
    if cfg.get("guide_material") is None:
        cfg["guide_material"] = cfg["material"]
    cfg["base_t"] = preset["base_t"]
    cfg["assumed"] = list(preset.get("assumed", []))
    cfg["label"] = preset["label"]
    cfg["machining_note"] = preset["machining"]
    if cfg["pocket_mode"] not in ("auto", "guide", "rect", "exact"):
        raise ValueError("pocket_mode 는 auto / guide / rect / exact 중 하나입니다.")
    return cfg


class NestResult(Layout):
    def __init__(self, bbox, elements, warnings, bolt, dfm, pocket):
        Layout.__init__(self, bbox, elements, warnings)
        self.bolt = bolt
        self.dfm = dfm          # [(등급, 항목, 내용)] 등급: OK / 주의 / NG
        self.pocket = pocket    # (xmin, ymin, xmax, ymax, z_floor, z_top)


def hole(role, name, x, y, z, direction, kind, screw=None, diameter=None, depth=None,
         through=True, cbore_d=None, cbore_depth=None, note="", **extra):
    """구멍 기능(Hole) 하나. z 는 시작면 높이, direction 은 +1(위로)/-1(아래로).

    kind: counterbore (볼트 간격 구멍+카운터보어) / simple (리머·관통) /
          series (구멍 시리즈: 시작 바디는 카운터보어 간격 구멍, 끝 바디는 나사 구멍)
    미리보기·간섭 검사를 위해 원통 Element 로도 표현합니다.
    """
    d_show = cbore_d or diameter
    h = depth if depth else 1.0
    z0 = z if direction > 0 else z - h
    e = Element(role, name, "cylinder", origin=(x, y, z0), diameter=d_show, height=h,
                note=note, op="subtract")
    e.hole = dict(kind=kind, screw=screw, diameter=diameter, depth=depth, through=through,
                  cbore_d=cbore_d, cbore_depth=cbore_depth, direction=direction,
                  start=(x, y, z))
    e.hole.update(extra)
    return e


def snap_thickness(t):
    """실제 지그 판 두께 단계 중 t 이상인 가장 얇은 값."""
    for s in THICK_STEPS:
        if s >= t - 1e-6:
            return float(s)
    return float(math.ceil(t))


def decide_embed(lx, ly, lz, cfg):
    """세장비(높이 / 바닥 짧은 변)로 묻힘 비율을 정합니다."""
    slender = lz / min(lx, ly)
    frac = 0.0
    for limit, f in cfg["embed_rules"]:
        if slender <= limit:
            frac = 1.0 / 3.0 if abs(f - 1.0 / 3.0) < 0.01 else f
            break
    return slender, frac


def pick_tool(width, depth, cfg):
    """포켓 공구 선정.
    1) 포켓 폭 x 0.8 이하인 표준 엔드밀만 후보 (설정 최대값 이하)
    2) 그중 L/D 한계를 만족하는 가장 작은 공구 (도그본 릴리프가 작아짐)
    3) 만족하는 공구가 없으면 후보 중 가장 큰 공구 (깊이를 줄이거나 롱넥 필요)"""
    cands = sorted(t for t in cfg["std_tools"] if t <= min(cfg["tool_diameter"], 0.8 * width))
    if not cands:
        return min(cfg["std_tools"])
    ok = [t for t in cands if (depth + 1.0) / t <= cfg["max_ld_ratio"]]
    return ok[0] if ok else cands[-1]


def compute_nest_layout(bbox, cfg):
    xmin, ymin, zmin, xmax, ymax, zmax = [float(v) for v in bbox]
    lx, ly, lz = xmax - xmin, ymax - ymin, zmax - zmin
    if lx <= 0 or ly <= 0 or lz <= 0:
        raise ValueError("바운딩박스 크기가 0 이하입니다: {}".format(bbox))

    warnings, els = [], []
    c = float(cfg["clearance"])
    min_wall = float(cfg["min_wall"])
    px0, py0, px1, py1 = xmin - c, ymin - c, xmax + c, ymax + c
    slender, frac = decide_embed(lx, ly, lz, cfg)
    mode = cfg["pocket_mode"]
    if mode == "auto":
        mode = "guide" if frac == 0 and cfg["pocket_depth"] is None else "rect"
    info = {"mode": mode, "auto": cfg["pocket_mode"] == "auto", "slender": slender,
            "frac": frac, "depth": 0.0, "notches": [], "fd": 0.0, "guides": [],
            "tool": float(cfg["tool_diameter"]), "depth_reason": ""}

    reach = 0.0
    if mode == "guide":
        top = zmin
        thick = float(cfg["plate_thickness"] or cfg["base_t"])
        info["thick_reason"] = "평판: {} 기본 {:g}T".format(cfg["label"], thick)
        bottom = top - thick
        gh = min(float(cfg["guide_height"]), lz * 0.6)
        if gh < cfg["guide_height"]:
            warnings.append("제품이 얇아 가이드 높이를 {:g}mm로 줄였습니다.".format(round(gh, 3)))
        if slender > 2.0 and gh < 0.3 * lz:
            gh = round(0.3 * lz, 1)
            warnings.append("세워 놓는 제품이라 가이드 높이를 {:g}mm(높이의 30%)로 올렸습니다.".format(gh))
        info["depth"] = gh
        short = min(lx, ly)
        # 최소 8mm: M3 탭(실제 지그 가이드 최소 규격) 주변 살 2.5d 확보
        gl = min(float(cfg["guide_length"]), max(GUIDE_MIN, 0.2 * max(lx, ly)))
        gw = min(float(cfg["guide_width"]), max(GUIDE_MIN, 0.3 * short))
        if gl < cfg["guide_length"] or gw < cfg["guide_width"]:
            warnings.append("제품 크기에 맞춰 가이드를 {:g} x {:g}mm로 줄였습니다.".format(
                round(gl, 1), round(gw, 1)))
        reach = c + gw
        info["guides"] = _guide_positions(xmin, ymin, xmax, ymax, c, gl, gw, cfg["guide_inset_ratio"])
        info["guide_size"] = (gl, gw, gh)
    else:
        width = min(px1 - px0, py1 - py0)
        if cfg["pocket_depth"] is not None:
            depth = float(cfg["pocket_depth"])
            info["depth_reason"] = "직접 지정 {:g}mm".format(depth)
            tool = pick_tool(width, depth, cfg)
        else:
            f = frac if frac > 0 else 1.0 / 3.0
            depth = lz * f
            info["depth_reason"] = "세장비 {:.1f} → 제품 높이의 {} 묻힘 ({:.1f}mm)".format(
                slender, "1/2" if f >= 0.49 else "1/3", depth)
            tool = pick_tool(width, depth, cfg)
            ld_lim = tool * cfg["max_ld_ratio"] - 1.0
            if depth > ld_lim:
                if ld_lim >= lz / 3.0:
                    info["depth_reason"] += " → 포켓 폭 {:.1f}에 들어가는 공구 ø{:g}의 L/D {:g} 한계로 {:.1f}mm".format(
                        width, tool, cfg["max_ld_ratio"], ld_lim)
                    depth = ld_lim
                else:
                    info["depth_reason"] += " (공구 ø{:g} 로는 L/D 초과: 롱넥 엔드밀/와이어컷/플레이트 적층 검토)".format(tool)
        info["tool"] = tool
        info["depth"] = depth
        need = depth + float(cfg["floor_thickness"])
        if cfg["plate_thickness"] and float(cfg["plate_thickness"]) >= need:
            thick = float(cfg["plate_thickness"])
            info["thick_reason"] = "직접 지정 {:g}T".format(thick)
        else:
            if cfg["plate_thickness"]:
                warnings.append("지정 두께 {:g}T 가 포켓 깊이+바닥 {:.1f}mm 보다 얇아 두께 단계로 올립니다."
                                .format(cfg["plate_thickness"], need))
            thick = snap_thickness(max(need, cfg["base_t"]))
            info["thick_reason"] = "포켓 {:.1f} + 바닥 최소 {:g} = {:.1f}, 공정 기본 {:g}T → 두께 단계 {:g}T".format(
                depth, cfg["floor_thickness"], need, cfg["base_t"], thick)
        floor = thick - depth
        info["floor"] = floor
        top = zmin + depth
        bottom = zmin - floor
        reliefs = []
        if mode == "rect" and cfg["corner_relief"] == "dogbone":
            # 모서리 릴리프 (Master 설계 방식, 2026-12-17 스케치): 원 중심은 포켓 안쪽
            # 45° 대각선 위, 원이 모서리점에서 대각선 방향으로 1.1mm 바깥까지 나감.
            # 중심이 포켓 안이라 같은 공구로 그대로 내려가 깎을 수 있음.
            k = max(tool / 2.0 - RELIEF_OVERCUT, 0.2) / math.sqrt(2.0)
            for (cx, cy, sx, sy) in ((px0, py0, 1, 1), (px1, py0, -1, 1),
                                     (px1, py1, -1, -1), (px0, py1, 1, -1)):
                reliefs.append((cx + sx * k, cy + sy * k))
        info["reliefs"] = reliefs
        fd = float(cfg["finger_notch_diameter"] or 0)
        notches = []
        if fd and (lz - depth) < 10.0:
            fd = max(fd, tool)
            cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
            notches = [(cx, py0), (cx, py1)] if lx >= ly else [(px0, cy), (px1, cy)]
        info["notches"], info["fd"] = notches, fd
        reach = max(fd / 2.0 if notches else 0.0, tool if reliefs else 0.0)

    # --- 플레이트 고정 볼트 → 필요한 여유 ---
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

    guide_screw = None
    if mode == "guide":
        gl, gw, gh = info["guide_size"]
        guide_screw = select_guide_screw(gl, gw, gh, thick, cfg["guide_material"])
        for i, g in enumerate(info["guides"], 1):
            (gx0, gy0, sx, sy, side) = g
            els.append(Element("guide", "GUIDE_{}".format(i), "block",
                               origin=(gx0, gy0, top), size=(sx, sy, gh),
                               material=cfg["guide_material"],
                               note="가이드 ({} 면, 공차 {:g})".format(side, c)))
            gcx, gcy = gx0 + sx / 2.0, gy0 + sy / 2.0
            along_x = sx >= sy
            off = (max(sx, sy) / 4.0) if guide_screw["dowel"] else 0.0
            scx = gcx - off if along_x else gcx
            scy = gcy if along_x else gcy - off
            els.append(hole("hole", "GUIDE_SCREW_{}".format(i), scx, scy, bottom, +1, "series",
                            screw=guide_screw["name"], diameter=guide_screw["hole"],
                            depth=thick + guide_screw["thread_depth"],
                            cbore_d=guide_screw["cbore_d"], cbore_depth=guide_screw["cbore_depth"],
                            thread=guide_screw["thread"], thread_depth=guide_screw["thread_depth"],
                            tap_drill=guide_screw["tap_drill"], end_body="GUIDE_{}".format(i),
                            plate_t=thick,
                            note="가이드 고정 {} (플레이트 바닥 카운터보어 → 가이드 탭 {})".format(
                                guide_screw["spec"], guide_screw["thread"])))
            if guide_screw["dowel"]:
                dcx = gcx + off if along_x else gcx
                dcy = gcy if along_x else gcy + off
                dd = float(guide_screw["d"])
                els.append(hole("dowel", "GUIDE_DOWEL_{}".format(i), dcx, dcy, bottom, +1, "simple",
                                diameter=dd, depth=thick + min(gh - 1.0, 2 * dd), through=False,
                                end_body="GUIDE_{}".format(i), plate_t=thick,
                                note="가이드 다웰 ø{:g} H7 (플레이트 관통 + 가이드 {:g}mm)".format(
                                    dd, min(gh - 1.0, 2 * dd))))
    else:
        cut_h = (top - zmin) + 1.0
        els.append(Element("pocket", "POCKET", "block",
                           origin=(px0, py0, zmin), size=(px1 - px0, py1 - py0, cut_h),
                           note="2.5D 포켓 깊이 {:.2f} (공차 {:g})".format(info["depth"], c),
                           op="subtract"))
        for i, (x, y) in enumerate(info["reliefs"], 1):
            els.append(Element("relief", "CORNER_RELIEF_{}".format(i), "cylinder",
                               origin=(x, y, zmin), diameter=info["tool"], height=cut_h,
                               note="도그본 릴리프 (공구 ø{:g})".format(info["tool"]), op="subtract"))
        for i, (x, y) in enumerate(info["notches"], 1):
            els.append(Element("notch", "FINGER_NOTCH_{}".format(i), "cylinder",
                               origin=(x, y, zmin), diameter=info["fd"], height=cut_h,
                               note="손가락 홈", op="subtract"))

    # --- 플레이트 고정 볼트 구멍 (위에서 카운터보어) ---
    ed = edge_distance(bolt)
    nx_, ny_ = bolt_count(pb[3] - pb[0], pb[4] - pb[1], cfg["max_bolt_pitch"], ed)
    xs = _spread(pb[0] + ed, pb[3] - ed, nx_)
    ys = _spread(pb[1] + ed, pb[4] - ed, ny_)
    holes = [(x, y) for x in xs for y in ys if x in (xs[0], xs[-1]) or y in (ys[0], ys[-1])]
    for i, (x, y) in enumerate(holes, 1):
        els.append(hole("hole", "MOUNT_{}".format(i), x, y, top, -1, "counterbore",
                        screw=bolt["name"], diameter=bolt["hole"], depth=thick,
                        cbore_d=bolt["cbore_d"], cbore_depth=bolt["cbore_depth"],
                        note="고정 {} 카운터보어 ø{:g}x{:g}, 관통 ø{:g}".format(
                            bolt["spec"], bolt["cbore_d"], bolt["cbore_depth"], bolt["hole"])))

    dowels = []
    if cfg["dowel"]:
        dd = dowel_for(bolt)
        off = bolt["cbore_d"] / 2.0 + dd / 2.0 + 4.0
        dowels = [(xs[0] + off, ys[0]), (xs[-1], ys[-1] - off * 1.5)]
        for i, (x, y) in enumerate(dowels, 1):
            els.append(hole("dowel", "DOWEL_{}".format(i), x, y, top, -1, "simple",
                            diameter=dd, depth=thick,
                            note="다웰 ø{:g} H7 리머 관통 (대각 비대칭)".format(dd)))

    pocket = (px0, py0, px1, py1, zmin, top)
    res = NestResult((xmin, ymin, zmin, xmax, ymax, zmax), els, warnings, bolt, [], pocket)
    res.info = info
    res.thick = thick
    res.guide_screw = guide_screw
    res.dfm.extend(review(res, cfg, holes, dowels))
    return res


def _guide_positions(xmin, ymin, xmax, ymax, c, gl, gw, inset_ratio):
    """긴 변 2개씩(공간이 없으면 1개), 짧은 변 1개씩. 반환: (x0, y0, size_x, size_y, 면)"""
    lx, ly = xmax - xmin, ymax - ymin
    out = []
    a = max(lx * inset_ratio, gl / 2.0)
    b = max(ly * inset_ratio, gl / 2.0)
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
    tool_d = info["tool"]
    min_wall = cfg["min_wall"]
    c = cfg["clearance"]
    bx, by, bz = [res.bbox[i + 3] - res.bbox[i] for i in range(3)]

    def add(ok, item, text):
        out.append(("OK" if ok is True else ("주의" if ok is None else "NG"), item, text))

    # 0. 묻힘 깊이 판단
    rule = ", ".join("≤{:g}: {}".format(l, "가이드" if f == 0 else ("1/3" if f < 0.4 else "1/2"))
                     for l, f in cfg["embed_rules"] if l < 1e8)
    add(True, "묻힘 판단", "세장비(높이 {:.1f} / 바닥 짧은 변 {:.1f}) = {:.2f}  [기준 {}, 초과: 1/2]"
        .format(bz, min(bx, by), info["slender"], rule))
    if mode == "rect":
        add(True, "묻힘 깊이", info["depth_reason"])
    add(True, "판 두께", info["thick_reason"])
    add(None if cfg["assumed"] else True, "재질",
        "{} ({}){}".format(cfg["material"], cfg["label"],
                           " [가정: {}]".format(", ".join(cfg["assumed"])) if cfg["assumed"] else
                           " - 실제 지그 기준표"))

    # 1. 가공 방식
    if mode == "guide":
        n = len(info["guides"])
        add(True, "가공 방식", "평판 + 가이드 블록 {}개: 플레이트는 윗면 정삭과 구멍 가공만, "
            "포켓 가공 없음".format(n))
        if n >= 6:
            add(True, "위치결정", "긴 변 2점 + 짧은 변 1점 기준(3-2-1 평면 기준), 반대편 가이드로 "
                "공차 {:g}mm 안에서 구속. 제품 바닥은 평판 윗면이 지지".format(c))
        else:
            add(None, "위치결정", "제품이 작아 변마다 가이드 1개씩({}개): 회전은 공차 범위에서만 "
                "구속됩니다".format(n))
        gs = res.guide_screw
        for r in gs["reasons"]:
            add(None if r.startswith("[주의]") else True, "가이드 체결", r)
        add(True, "가이드 체결", "구멍 시리즈 {}: 플레이트 바닥 카운터보어 ø{:g}x{:g} + 간격 ø{:g}, "
            "가이드 탭 {} 깊이 {:g} (기초 구멍 ø{:g})".format(
                cfg["screw_standard"], gs["cbore_d"], gs["cbore_depth"], gs["hole"], gs["thread"],
                gs["thread_depth"], gs["tap_drill"]))
        add(None, "가이드 블록", "6면 밀링 단순 블록, 제품 닿는 모서리 C0.5 투입 가이드 권장")
    elif mode == "rect":
        add(True, "가공 방식", "2.5D 사각 포켓 (수직벽·평바닥): 3축 평 엔드밀, 언더컷 없음. "
            "가공 범위는 제품 바닥 투영 면적 + 공차뿐")
        add(True, "공구 선정", "포켓 폭 {:.2f}mm x 0.8 이하 표준 엔드밀 → ø{:g}".format(
            min(res.pocket[2] - res.pocket[0], res.pocket[3] - res.pocket[1]), tool_d))
        add(True, "내측 코너", "모서리 릴리프 ø{:g} 4곳: 중심은 포켓 안 45° 대각선, 모서리 밖 1.1mm까지 (공구 R{:g} 잔류 없음, Master 방식)"
            .format(tool_d, tool_d / 2.0))
    else:
        add(False, "가공 방식", "제품 3D 형상 그대로 빼기: 3축 엔드밀 가공 불가, 불필요 가공 많음 (비권장)")

    if mode != "guide":
        depth = info["depth"]
        ld = (depth + 1.0) / tool_d
        add(ld <= cfg["max_ld_ratio"] + 1e-6, "포켓 깊이/공구",
            "깊이 {:.2f}mm / ø{:g} = L/D {:.1f} (한계 {:g})".format(depth, tool_d, ld, cfg["max_ld_ratio"]))
        add(info["floor"] >= max(5.0, min_wall), "포켓 바닥 두께",
            "{:g}mm (권장 ≥ {:g})".format(info["floor"], max(5.0, min_wall)))
        if info["notches"]:
            add(True, "손가락 홈", "ø{:g}: 포켓 위로 나온 높이가 10mm 미만이라 추가".format(info["fd"]))
        else:
            add(True, "손가락 홈", "없음: 포켓 위로 {:.1f}mm 나와서 잡기 충분".format(bz - depth))

    add(tool_d >= cfg["min_tool_diameter"], "공구 지름",
        "ø{:g}, 사내 최소 ø{:g}".format(tool_d, cfg["min_tool_diameter"]))

    # 최소 벽두께
    plate = res.by_role("plate")[0].bounds()
    bolt = res.bolt
    rounds = [(x, y, bolt["cbore_d"] / 2.0, "볼트 카운터보어") for x, y in holes]
    rounds += [(x, y, dowel_for(bolt) / 2.0, "다웰") for x, y in dowels]
    others = [e for e in res.elements if e.role in ("relief", "notch")]
    others += [e for e in res.elements if e.name.startswith(("GUIDE_SCREW_", "GUIDE_DOWEL_"))]
    worst = (1e9, "")
    px0, py0, px1, py1 = res.pocket[:4]
    for (x, y, r, name) in rounds:
        if mode != "guide":
            d = math.hypot(max(px0 - x, 0, x - px1), max(py0 - y, 0, y - py1)) - r
            if d < worst[0]:
                worst = (d, "{}↔포켓".format(name))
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
    if worst[1]:
        add(worst[0] >= min_wall - 1e-6, "최소 벽두께",
            "{:.1f}mm ({}) / 기준 {:g}mm".format(worst[0], worst[1], min_wall))

    for r in bolt["reasons"]:
        add(None if r.startswith("[주의]") else True, "고정 볼트", r)
    add(True, "고정 볼트", "{} {} {}개: 구멍 기능 카운터보어 ø{:g}x{:g}, 관통 ø{:g}".format(
        cfg["screw_standard"], bolt["spec"], len(holes), bolt["cbore_d"], bolt["cbore_depth"],
        bolt["hole"]))
    if dowels:
        add(True, "다웰 핀", "ø{:g} H7 리머 {}개, 대각 비대칭: 재조립 반복성·오조립 방지"
            .format(dowel_for(bolt), len(dowels)))

    if mode != "guide":
        add(None, "포켓 입구", "C0.3~0.5 모따기 권장 (제품 투입 가이드, 버 방지)")
    add(None, "공차 지시", "제품 맞닿는 치수 +{:.2f}/0 지시 권장 (제품 최대치수 + 공차 {:g})"
        .format(max(0.02, c / 2.0), c))
    add(None, "재질 가공", cfg["machining_note"])
    if res.thick < 10 and "POM" in cfg["material"]:
        add(None, "판 휨", "POM 판 두께 {:.1f}mm: 10mm 미만은 가공 후 휨 가능성 큼".format(res.thick))
    for a in ASSUMPTIONS:
        add(None, "가정", a)
    return out


def dfm_lines(res):
    return ["[{}] {}: {}".format(g, i, t) for g, i, t in res.dfm]


def nest_bom_rows(layout, cfg):
    plate = layout.by_role("plate")[0]
    bolt = layout.bolt
    mounts = [e for e in layout.elements if e.name.startswith("MOUNT_")]
    dowels = [e for e in layout.elements if e.name.startswith("DOWEL_")]
    rows = [[1, plate.name, "베이스", plate.spec(), plate.material, 1,
             "{} / {} 모드 / 공차 {:g}".format(cfg["label"], layout.info["mode"], cfg["clearance"])]]
    if mounts:
        rows.append([len(rows) + 1, "육각 구멍붙이 볼트", "체결", bolt["spec"],
                     "SCM435 (강도 12.9)", len(mounts), "{} 플레이트 고정".format(cfg["screw_standard"])])
    if dowels:
        d = dowels[0].hole["diameter"]
        rows.append([len(rows) + 1, "다웰 핀", "위치결정",
                     "ø{:g} m6 x {:g}".format(d, round(plate.size[2] + 2 * d)),
                     "SUJ2 (열처리)", len(dowels), "구멍 H7 리머"])
    guides = layout.by_role("guide")
    if guides:
        g = guides[0]
        gs = layout.guide_screw
        rows.append([len(rows) + 1, "가이드 블록", "위치결정", g.spec(), g.material, len(guides),
                     "탭 {} 깊이 {:g}, 제품 쪽 모서리 C0.5".format(gs["thread"], gs["thread_depth"])])
        rows.append([len(rows) + 1, "육각 구멍붙이 볼트", "체결", gs["spec"], "SCM435", len(guides),
                     "가이드 고정 (플레이트 바닥에서)"])
        gd = [e for e in layout.elements if e.name.startswith("GUIDE_DOWEL_")]
        if gd:
            d = gd[0].hole["diameter"]
            rows.append([len(rows) + 1, "다웰 핀", "위치결정", "ø{:g} m6 x {:g}".format(d, round(gd[0].hole["depth"])),
                         "SUJ2", len(gd), "가이드 회전 방지"])
    return rows
