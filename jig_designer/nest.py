"""안착 지그 배치 계산 + CNC 가공성 검토 (NX 없이 동작).

치수측정, Laser 가공, Tape 조립, 부자재 조립, Soldering, 열융착, 고노(Go/No-go)
지그에 공통으로 쓰는 "제품을 포켓에 앉히는" 지그입니다.

가공 전제 (3축 머시닝센터, 평 엔드밀)
  - 포켓은 2.5D: 수직벽 + 평평한 바닥 → 위에서 한 번에 깎이고 언더컷이 없음
  - 포켓 모서리는 공구 R 그대로 (실제 지그 기본). 각진 소형 포켓만 ø2.2 모서리 릴리프
  - 깊이·간극·바닥 두께·공구는 Master 실제 지그 63종 포켓 측정값 기준
"""
from __future__ import division

import copy
import math

from .fasteners import (select_bolt, select_guide_screw, bolt_count, edge_distance,
                        dowel_for, thread_spec, EDGE_WALL)
from .layout import Element, Layout

# 공정별 기본값: Master 실제 지그 53종 분석(설계 기준표, 2026-12-17)
#   base_t   : 이 공정 베이스로 실제로 쓴 판 두께 (필요 두께가 더 크면 두께 단계에서 올림)
#   assumed  : 실제 지그 자료(사양서)가 없어 가장 흔한 값으로 가정한 항목
BAKE = "베이클라이트: 초경 공구, 분진 집진, 모서리 깨짐 주의(C0.3 모따기). 열에 강해 솔더·열융착에 사용."
PC = "투명 PC: 가공 열로 백화·응력 균열이 생기기 쉬움(절삭 이송 낮게, 냉각). 알코올·용제 세척 시 크랙 주의. 측정 시 비춰 보이도록 윗면·포켓 벽 투명 마무리 권장."
ALU = "알루미늄 아노다이징: 아노다이징 두께(약 10~20㎛)만큼 포켓이 좁아지므로 공차에 반영."
PRESETS = {
    # Master: 측정 지그는 유리판(정반) 위에 올려 측정 → 고정 구멍 없음, 재질 대부분 투명 PC
    "measure": {"label": "치수측정 지그", "material": "투명 PC", "mount": "none", "edge_chamfer": 0.5,
                "base_t": 15, "clearance": 0.02, "embed": "stable", "load": "light", "min_wall": 2.0, "machining": PC,
                # Master: 측정 지그는 여러 면을 재야 해서 전부 묻지 않음 → 기울기만 잡는 깊이
                # 간극 편측 0.02 + 포켓 폭 공차 +0.03/0 (Master: 0.05 도 큼, CNC 오차 보통 0.03)
                "assumed": ["묻힘", "간극"]},
    "cmm": {"label": "CMM·EOL 검사 지그", "material": "베이클라이트", "base_t": 30,
            "clearance": 1.5, "embed": 1, "load": "light", "min_wall": 2.0, "machining": BAKE, "assumed": ["간극", "묻힘"]},
    "laser": {"label": "Laser 가공 지그", "material": "A6061 + 아노다이징", "base_t": 6,
              "clearance": 0.2, "embed": 0.5, "load": "medium", "min_wall": 2.0, "machining": ALU},
    "laser_weld": {"label": "Laser 용접 지그", "material": "A6061 + 아노다이징", "base_t": 15,
                   "clearance": 0.2, "embed": 0.5, "load": "medium", "min_wall": 2.0, "machining": ALU, "assumed": ["묻힘"]},
    "heat_staking": {"label": "열융착 지그", "material": "베이클라이트", "base_t": 35,
                     "clearance": 0.2, "embed": 0.5, "load": "medium", "min_wall": 2.0, "machining": BAKE, "assumed": ["묻힘"]},
    "soldering": {"label": "Soldering 지그", "material": "베이클라이트", "base_t": 20,
                  "clearance": 0.6, "embed": 1, "load": "light", "min_wall": 2.0, "machining": BAKE},
    "induction": {"label": "유도가열 접합 지그", "material": "A6061", "base_t": 10,
                  "clearance": 0.2, "embed": 0.5, "load": "medium", "min_wall": 2.0, "machining": ALU, "assumed": ["묻힘"]},
    "tensile": {"label": "인장력 시험 지그", "material": "A6061", "base_t": 12,
                "clearance": 0.2, "embed": 0.5, "load": "heavy", "min_wall": 2.0, "machining": ALU, "assumed": ["묻힘"]},
    "rf": {"label": "RF 검사 지그", "material": "베이클라이트", "base_t": 8, "clearance": 0.2, "embed": 0.5,
           "load": "light", "min_wall": 2.0, "machining": BAKE, "assumed": ["재질", "묻힘"]},
    "bending": {"label": "벤딩·프레스 지그", "material": "A6061", "base_t": 20, "clearance": 0.2, "embed": 0.75,
                "load": "heavy", "min_wall": 2.0, "machining": ALU, "assumed": ["재질"]},
    "tape": {"label": "Tape 조립 지그", "material": "베이클라이트", "base_t": 6, "clearance": 0.5, "embed": 1.4,
             "load": "light", "min_wall": 2.0, "machining": BAKE, "assumed": ["재질", "판 두께"]},
    "sub_assembly": {"label": "부자재 조립 지그", "material": "베이클라이트", "base_t": 6,
                     "clearance": 0.5, "embed": 1, "load": "light", "min_wall": 2.0, "machining": BAKE,
                     "assumed": ["재질", "판 두께", "묻힘"]},
    "gono": {"label": "고노(Go/No-go) 지그", "material": "SKD11 (HRC58~60)", "base_t": 20,
             "clearance": 0.05, "embed": 1, "load": "light", "min_wall": 3.0,
             "machining": "열처리 후 정삭 또는 와이어컷/연삭 마무리 필요.",
             "assumed": ["재질", "판 두께", "묻힘"]},
}
GUIDE_MIN = 8.0
# 실제 지그에서 쓰는 판 두께 단계
THICK_STEPS = [6, 8, 10, 12, 15, 20, 22.5, 25, 30, 35]
# 기준표의 미확정 항목: 가장 흔한 실제 값으로 가정하고 리포트에 남김
# 자석에 붙는 재질 (마르텐사이트·페라이트계 스테인리스, 탄소강, 공구강)
MAGNET_FLOOR = 2.0  # 자석 구멍 밑 최소 살 (실측: 7~10T 판 최소 바닥 2.0)
MAGNETIC = ("SUS630", "17-4", "SUS4", "STS4", "SKD", "SKH", "S45C", "SS400", "SPCC", "SCM", "SUJ")
ASSUMPTIONS = [
    "볼트 중심~판 끝 = 카운터보어 반지름 + 1.5mm (실제 M3 4.0~5.4, M5 5~8 범위)",
    "다웰 핀 구멍 H7 리머, 핀 m6 (x_t 에 공차가 없어 일반값)",
    "관통·카운터보어 = NX 구멍 시리즈 ISO 소켓헤드 Normal(H13) 값 (Master 결정)",
    "완전 묻힘(비율 ≥ 1)일 때 제품 위로 추가 깊이는 최대 1mm (실측 비율은 얇은 FPCB 기준)",
    "손가락 홈 중심은 포켓 벽 바깥 3mm (실측: 중심이 포켓 밖, 위치값 없음)",
]

NEST_DEFAULTS = {
    "preset": "tape",
    "clearance": None,          # None 이면 프리셋 값
    "material": None,
    "load": None,               # light / medium / heavy (볼트 크기 선정)
    "base_material": "steel",
    "product_material": None,   # 제품 재질·공정 (리포트 기록용), 예: "SUS630 MIM"   # 지그를 고정하는 상대물 (나사 물림 길이 계산)

    # auto : rect 와 같음 (실제 지그 기본 = 사각 포켓)
    # guide: 평판 + 가이드 블록 (포켓 없음, 직접 지정할 때만)
    # rect : 2.5D 포켓, 깊이 = 공정별 묻힘 비율 x 제품 높이 (실측)
    # exact: 제품 형상 그대로 빼기 (비권장)
    "pocket_mode": "auto",
    "embed": None,              # None 이면 공정 프리셋 묻힘 비율 (포켓 깊이 / 제품 높이)
    "pocket_depth": None,       # 직접 지정(mm) 하면 묻힘 비율 무시
    "full_embed_extra": 1.0,    # 비율 ≥ 1 일 때 제품 높이 위로 더 파는 최대값
    "floor_thickness": 3.0,     # 포켓 바닥 최소 두께 (실측: 6T 판 최소 3)
    "plate_thickness": None,    # None 이면 공정 base_t, 포켓이 있으면 깊이+바닥을 두께 단계로 올림
    "margin": None,             # None 이면 볼트·벽두께로 자동 계산
    "pocket_edge_min": 5.0,     # 포켓 ~ 판 끝 최소 (실측 5~12)

    "guide_height": 5.0,
    "guide_length": 15.0,
    "guide_width": 10.0,
    "guide_inset_ratio": 0.2,
    "guide_material": None,     # None 이면 판과 같은 재질 (실제 지그: 가이드도 판 재질)

    # 포켓 공구: 포켓 짧은 변 기준 (실측 모서리 R: 소형 R2, 20~36 R3, 60~75 R4, 140 R5.84)
    "tool_by_width": [[20, 4.0], [40, 6.0], [100, 8.0], [1e9, 12.0]],
    "min_tool_diameter": 2.2,   # 실측 최소 공구 ø2.2
    "min_wall": None,
    # auto: 포켓 짧은 변 ≤ small_pocket 이면 ø2.2 모서리 릴리프(각진 커넥터류), 아니면 공구 R
    "corner_style": "auto",     # auto / radius / relief
    "small_pocket": 12.0,
    "relief_diameter": 2.2,
    "chamfer": 0.5,             # 포켓 입구 모따기
    "edge_chamfer": None,       # 판 바깥 모서리 모따기 (None 이면 공정 값, 0 이면 없음)
    # 포켓 바닥 자석: 자성 제품(SUS630 등)을 바닥에 붙여 들뜸·기울기 방지
    "magnet": None,             # None 이면 제품 재질로 자동 판단
    "magnet_d": 5.0,            # 실제 지그 자석 ø5 x 3T
    "magnet_t": 3.0,
    "cnc_tol": 0.03,            # CNC 가공 오차 (Master: 보통 0.03) → 포켓 폭 공차 +cnc_tol/0             # 포켓 입구 모따기 (실측 0.3~1.0, 대부분 0.5)

    "finger_notch_diameter": 20.0,  # 완전 묻힘일 때만 (실측 ø20~30)
    "finger_notch_offset": 3.0,     # 홈 중심이 포켓 벽 바깥으로 나간 거리 (가정)
    "finger_notch_extra": 3.0,      # 홈 깊이 = 포켓 + 3 (실측 3~5, 바닥이 남지 않으면 관통)
    "mount": None,              # None 이면 공정 값. bolt: 볼트+다웰 고정 / none: 올려놓고 사용(구멍 없음)
    "bolt": None,
    "max_bolt_pitch": 50.0,     # 실제 지그 베이스 볼트 50mm 격자
    "dowel": True,
    "screw_standard": "ISO 4762",
}


# 모서리 릴리프 (Master 스케치): ø2.2 원, 중심은 포켓 안 45°(135°/225°) 대각선 위
# 모서리점에서 1.1mm(= 반지름) → 원이 모서리점을 지나고, 양 변 밖으로 r(1-1/√2) 만큼 나감
RELIEF_CENTER = 1.1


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
    if cfg.get("embed") in (None, ""):
        cfg["embed"] = preset["embed"]
    if cfg.get("edge_chamfer") is None:
        cfg["edge_chamfer"] = preset.get("edge_chamfer", 0.0)
    if cfg.get("magnet") is None:
        pm = (cfg.get("product_material") or "").upper().replace(" ", "")
        cfg["magnet"] = any(k in pm for k in MAGNETIC)
    if cfg.get("mount") is None:
        cfg["mount"] = preset.get("mount", "bolt")
    cfg["base_t"] = preset["base_t"]
    cfg["assumed"] = list(preset.get("assumed", []))
    cfg["label"] = preset["label"]
    cfg["machining_note"] = preset["machining"]
    if cfg["corner_style"] not in ("auto", "radius", "relief"):
        raise ValueError("corner_style 는 auto / radius / relief 중 하나입니다.")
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


def pick_tool(width, cfg):
    """포켓 짧은 변으로 공구(=모서리 R) 선정. 실측: 소형 R2, 20~36 R3, 60~75 R4, 140 R5.84"""
    for limit, d in cfg["tool_by_width"]:
        if width < limit:
            return float(min(d, width))
    return float(cfg["tool_by_width"][-1][1])


MAX_TILT_DEG = 0.5  # 측정 지그 허용 기울기 (가정)
STABLE_MIN = 3.0    # 최소 안착 깊이 (가정)


def stable_depth(w, lz, c):
    """측정 지그 포켓 깊이: 제품이 포켓 안에서 기울 수 있는 각도로 정함.
    양쪽 간극 2c 를 포켓 깊이 d 에서 벽이 잡아주므로 tanθ ≈ 2c / d
    → d = 2c / tan(허용 기울기). 쓰러짐(tanθ = w/h)은 이보다 훨씬 큰 각이라 자동 만족."""
    return max(STABLE_MIN, 2.0 * c / math.tan(math.radians(MAX_TILT_DEG)))


def pocket_depth(lz, cfg, w=None):
    """공정별 묻힘 비율(실측) x 제품 높이. 비율 ≥ 1 이면 제품 위로 최대 full_embed_extra."""
    if cfg["pocket_depth"] is not None:
        d = float(cfg["pocket_depth"])
        return d, "직접 지정 {:g}mm".format(d)
    if cfg["embed"] == "stable":
        # 기울기는 가장 헐거운 경우로 계산: 편측 간극 + 포켓 폭 공차의 절반
        c = float(cfg["clearance"]) + float(cfg.get("cnc_tol") or 0) / 2.0
        d = stable_depth(w, lz, c)
        tilt = math.degrees(math.atan(2.0 * c / d))
        why = ("{}: 여러 면을 재야 해서 기울기만 잡는 깊이로 묻음. 기울기 tanθ = 최대 양쪽 간극 2x{:g} / 깊이 → "
               "{:g}° 이하가 되는 깊이 {:.2f}mm (제품 위끝 흔들림 {:.2f}mm, 바닥 짧은 변 {:.2f} 기준 쓰러짐 각 {:.0f}°)").format(
                   cfg["label"], c, MAX_TILT_DEG, d, lz * math.tan(math.radians(tilt)), w,
                   math.degrees(math.atan(w / lz)))
        if d > lz:
            d = lz
            why += " → 제품 높이로 제한"
        if d > lz / 2.0:
            why += " [간극이 커서 절반 넘게 묻힘: 간극을 줄이면 더 얕아짐]"
        return d, why
    e = float(cfg["embed"])
    d = lz * e
    why = "{} 실측 묻힘 비율 {:g} x 제품 높이 {:.2f} = {:.2f}mm".format(cfg["label"], e, lz, d)
    if e >= 1.0 and d > lz + cfg["full_embed_extra"]:
        d = lz + float(cfg["full_embed_extra"])
        why += " → 완전 묻힘, 제품 위 +{:g}mm 로 제한 = {:.2f}mm".format(cfg["full_embed_extra"], d)
    return d, why


def _merge_boxes(boxes, gap):
    """(x0, x1, y0, y1) 상자들 중 서로 겹치거나 gap 이내로 붙은 것을 하나로 합칩니다."""
    out = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if (a[0] - gap <= b[1] and b[0] - gap <= a[1] and
                        a[2] - gap <= b[3] and b[2] - gap <= a[3]):
                    out[i] = [min(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), max(a[3], b[3])]
                    del out[j]
                    changed = True
                    break
            if changed:
                break
    return [tuple(b) for b in sorted(out)]


def silhouette_regions(sections, depth, gap=2.0):
    """포켓 깊이 안에 들어가는 제품 단면들(높이별 영역 상자)을 위에서 본 영역으로 합칩니다.
    sections: [(바닥에서 높이, [(x0, x1, y0, y1), ...]), ...] (지그 좌표)
    gap: 이보다 얇은 벽은 남기지 않고 한 포켓으로 합침 (얇은 벽은 가공·강도 불리)"""
    boxes = [b for dz, bs in sections if dz <= depth + 1e-6 for b in bs]
    return _merge_boxes(boxes, gap) if boxes else []


def contact_pads(sections, max_dz=0.2):
    """제품 바닥(가장 낮은 단면)에서 실제로 닿는 영역들."""
    low = [(dz, bs) for dz, bs in sections if dz <= max_dz]
    if not low:
        return []
    return _merge_boxes(min(low)[1], 0.0)


def compute_nest_layout(bbox, cfg, sections=None):
    xmin, ymin, zmin, xmax, ymax, zmax = [float(v) for v in bbox]
    lx, ly, lz = xmax - xmin, ymax - ymin, zmax - zmin
    if lx <= 0 or ly <= 0 or lz <= 0:
        raise ValueError("바운딩박스 크기가 0 이하입니다: {}".format(bbox))

    warnings, els = [], []
    c = float(cfg["clearance"])
    min_wall = float(cfg["min_wall"])
    px0, py0, px1, py1 = xmin - c, ymin - c, xmax + c, ymax + c
    mode = cfg["pocket_mode"]
    if mode == "auto":
        mode = "rect"
    info = {"mode": mode, "auto": cfg["pocket_mode"] == "auto",
            "depth": 0.0, "notches": [], "fd": 0.0, "guides": [], "reliefs": [],
            "corners": [], "tool": 0.0, "corner_style": "", "depth_reason": ""}

    reach = 0.0
    if mode == "guide":
        top = zmin
        thick = float(cfg["plate_thickness"] or cfg["base_t"])
        info["thick_reason"] = "평판: {} 기본 {:g}T".format(cfg["label"], thick)
        bottom = top - thick
        gh = min(float(cfg["guide_height"]), lz * 0.6)
        if gh < cfg["guide_height"]:
            warnings.append("제품이 얇아 가이드 높이를 {:g}mm로 줄였습니다.".format(round(gh, 3)))
        if lz / min(lx, ly) > 2.0 and gh < 0.3 * lz:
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
        depth, info["depth_reason"] = pocket_depth(lz, cfg, min(lx, ly))
        style = cfg["corner_style"]
        if style == "auto":
            style = "relief" if width <= cfg["small_pocket"] else "radius"
        info["corner_style"] = style
        tool = pick_tool(width, cfg)
        if style == "relief":
            tool = float(cfg["relief_diameter"])
        info["tool"] = tool
        info["depth"] = depth
        fl = float(cfg["floor_thickness"])
        need = depth + fl
        need_why = "포켓 {:.2f} + 바닥 최소 {:g}".format(depth, fl)
        if cfg["magnet"]:
            mneed = depth + float(cfg["magnet_t"]) + MAGNET_FLOOR
            if mneed > need:
                need = mneed
                need_why = "포켓 {:.2f} + 자석 {:g}T + 자석 밑 살 {:g}".format(depth, cfg["magnet_t"], MAGNET_FLOOR)
        if cfg["plate_thickness"] and float(cfg["plate_thickness"]) >= need:
            thick = float(cfg["plate_thickness"])
            info["thick_reason"] = "직접 지정 {:g}T".format(thick)
        else:
            if cfg["plate_thickness"]:
                warnings.append("지정 두께 {:g}T 가 포켓 깊이+바닥 {:.1f}mm 보다 얇아 두께 단계로 올립니다."
                                .format(cfg["plate_thickness"], need))
            thick = snap_thickness(max(need, cfg["base_t"]))
            gov = ("필요 두께가 결정" if snap_thickness(need) >= cfg["base_t"]
                   else "공정 기본 두께가 결정 (필요 두께는 {:g}T)".format(snap_thickness(need)))
            info["thick_reason"] = "{} = {:.2f}, 공정 기본 {:g}T → 두께 단계 {:g}T: {}".format(
                need_why, need, cfg["base_t"], thick, gov)
        floor = thick - depth
        info["floor"] = floor
        top = zmin + depth
        bottom = zmin - floor
        # 제품 윤곽(단면) 기준 포켓 영역: 깊이 안에서 위에서 본 영역마다 사각 포켓
        regions = silhouette_regions(sections, depth, max(min_wall, 2.0)) if sections else []
        info["regions"] = regions
        if regions:
            rects = [(b[0] - c, b[2] - c, b[1] + c, b[3] + c) for b in regions]
        else:
            rects = [(px0, py0, px1, py1)]
        pockets = []
        for (q0, q1, q2, q3) in rects:
            pw = min(q2 - q0, q3 - q1)
            st = cfg["corner_style"]
            if st == "auto":
                st = "relief" if pw <= cfg["small_pocket"] else "radius"
            tl = float(cfg["relief_diameter"]) if st == "relief" else pick_tool(pw, cfg)
            rr = tl / 2.0
            pk = {"rect": (q0, q1, q2, q3), "style": st, "tool": tl, "corners": [], "reliefs": []}
            if st == "radius":
                # 모서리 = 공구 R 그대로 (실제 지그 기본): 원 중심은 양 변에서 r 안쪽
                pk["corners"] = [(q0 + rr, q1 + rr), (q2 - rr, q1 + rr), (q2 - rr, q3 - rr), (q0 + rr, q3 - rr)]
            else:
                # ø2.2 모서리 릴리프 (Master 스케치): 중심은 모서리점에서 대각선 안쪽 1.1mm
                k = RELIEF_CENTER / math.sqrt(2.0)
                for (cx, cy, sx, sy) in ((q0, q1, 1, 1), (q2, q1, -1, 1), (q2, q3, -1, -1), (q0, q3, 1, -1)):
                    pk["reliefs"].append((cx + sx * k, cy + sy * k))
            pockets.append(pk)
        info["pockets"] = pockets
        info["corner_style"] = pockets[0]["style"]
        info["tool"] = tool = min(pk["tool"] for pk in pockets)
        info["corners"] = [p for pk in pockets for p in pk["corners"]]
        info["reliefs"] = [p for pk in pockets for p in pk["reliefs"]]
        # 전체 포켓 범위 (벽 두께·판 크기 계산용)
        px0, py0 = min(q[0] for q in rects), min(q[1] for q in rects)
        px1, py1 = max(q[2] for q in rects), max(q[3] for q in rects)
        r = tool / 2.0
        if any(pk["style"] == "radius" for pk in pockets):
            rr = max(pk["tool"] for pk in pockets if pk["style"] == "radius") / 2.0
            # 각진 제품 모서리와 R 간섭 검사: 필요한 제품 모서리 R
            need_r = (math.sqrt(2.0) * (rr - c) - rr) / (math.sqrt(2.0) - 1.0)
            info["need_product_r"] = max(need_r, 0.0)
        fd = float(cfg["finger_notch_diameter"] or 0)
        notches = []
        if fd and depth >= lz - 1e-6:
            off = float(cfg["finger_notch_offset"])
            cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
            if lx >= ly:
                notches = [(cx, py0 - off), (cx, py1 + off)]
            else:
                notches = [(px0 - off, cy), (px1 + off, cy)]
        info["notches"], info["fd"] = notches, fd
        nd = depth + float(cfg["finger_notch_extra"])
        info["notch_through"] = nd > thick - 1.0
        info["notch_depth"] = thick if info["notch_through"] else nd
        reach = (fd / 2.0 + float(cfg["finger_notch_offset"])) if notches else 0.0
        if info["reliefs"]:
            # 릴리프 원이 포켓 변 밖으로 나간 양
            reach = max(reach, r - RELIEF_CENTER / math.sqrt(2.0))

    # --- 플레이트 고정 볼트 → 필요한 여유 ---
    margin = cfg["margin"]
    bolt = None
    for _ in range(4):
        guess = margin if margin is not None else (reach + min_wall + 20.0)
        plx, ply = (px1 - px0) + 2 * guess, (py1 - py0) + 2 * guess
        bolt = select_bolt(plx, ply, thick, cfg["load"], cfg["base_material"], cfg["bolt"])
        ed = edge_distance(bolt)
        need = max(reach + min_wall + bolt["cbore_d"] / 2.0 + ed + 0.5, 2.0 * ed,
                   reach + float(cfg["pocket_edge_min"]))
        if cfg["mount"] == "none":
            need = reach + float(cfg["pocket_edge_min"])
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
        note = "2.5D 포켓 깊이 {:.2f} (공차 {:g})".format(info["depth"], c)
        multi = len(info["pockets"]) > 1
        ci = ri = 0
        for n, pk in enumerate(info["pockets"], 1):
            q0, q1, q2, q3 = pk["rect"]
            sfx = "_{}".format(n) if multi else ""
            rr = pk["tool"] / 2.0
            if pk["style"] == "radius":
                # 둥근 사각 포켓 = X 방향 블록 + Y 방향 블록 + 모서리 공구 R 원기둥 4개
                els.append(Element("pocket", "POCKET_X" + sfx, "block",
                                   origin=(q0, q1 + rr, zmin), size=(q2 - q0, (q3 - q1) - 2 * rr, cut_h),
                                   note=note, op="subtract"))
                els.append(Element("pocket", "POCKET_Y" + sfx, "block",
                                   origin=(q0 + rr, q1, zmin), size=((q2 - q0) - 2 * rr, q3 - q1, cut_h),
                                   note=note, op="subtract"))
                for (x, y) in pk["corners"]:
                    ci += 1
                    els.append(Element("pocket", "CORNER_R_{}".format(ci), "cylinder",
                                       origin=(x, y, zmin), diameter=pk["tool"], height=cut_h,
                                       note="모서리 R{:g} (공구 ø{:g})".format(rr, pk["tool"]), op="subtract"))
            else:
                els.append(Element("pocket", "POCKET" + sfx, "block",
                                   origin=(q0, q1, zmin), size=(q2 - q0, q3 - q1, cut_h),
                                   note=note, op="subtract"))
                for (x, y) in pk["reliefs"]:
                    ri += 1
                    els.append(Element("relief", "CORNER_RELIEF_{}".format(ri), "cylinder",
                                       origin=(x, y, zmin), diameter=pk["tool"], height=cut_h,
                                       note="모서리 릴리프 ø{:g} (중심: 모서리에서 대각선 안쪽 {:g})".format(
                                           pk["tool"], RELIEF_CENTER), op="subtract"))
        for i, (x, y) in enumerate(info["notches"], 1):
            h = info["notch_depth"] + 1.0
            els.append(Element("notch", "FINGER_NOTCH_{}".format(i), "cylinder",
                               origin=(x, y, top - info["notch_depth"] - (1.0 if info["notch_through"] else 0.0)),
                               diameter=info["fd"], height=h + (1.0 if info["notch_through"] else 0.0),
                               note="손가락 홈 ø{:g}".format(info["fd"]), op="subtract"))

    # --- 포켓 바닥 자석 (제품 바닥 아래) ---
    magnets = []
    pads = contact_pads(sections) if sections else []
    info["pads"] = pads
    if mode == "rect" and cfg["magnet"] and pads:
        md, mt = float(cfg["magnet_d"]), float(cfg["magnet_t"])
        # 제품 바닥이 실제로 닿는 패드 중심에 자석. 패드가 자석보다 작으면 큰 패드부터, 가장 먼 2개
        ok = sorted(pads, key=lambda b: -(b[1] - b[0]) * (b[3] - b[2]))
        ok = [b for b in ok if min(b[1] - b[0], b[3] - b[2]) >= 0.6 * md] or ok[:1]
        cs = [((b[0] + b[1]) / 2.0, (b[2] + b[3]) / 2.0, b) for b in ok]
        if len(cs) > 2:
            best = max(((a, b) for ia, a in enumerate(cs) for b in cs[ia + 1:]),
                       key=lambda ab: math.hypot(ab[0][0] - ab[1][0], ab[0][1] - ab[1][1]))
            cs = list(best)
        if info["floor"] >= mt + MAGNET_FLOOR - 1e-6:
            for i, (x, y, b) in enumerate(cs, 1):
                magnets.append((x, y))
                els.append(hole("magnet", "MAGNET_{}".format(i), x, y, zmin, -1, "simple",
                                diameter=md, depth=mt, through=False,
                                note="자석 ø{:g}x{:g}T: 제품 바닥 접촉 패드 {:.1f}x{:.1f} 중심".format(
                                    md, mt, b[1] - b[0], b[3] - b[2])))
                if min(b[1] - b[0], b[3] - b[2]) < md:
                    warnings.append("MAGNET_{}: 접촉 패드 {:.1f}x{:.1f} 가 자석 ø{:g} 보다 작아 자석 일부가 패드 밖입니다."
                                    .format(i, b[1] - b[0], b[3] - b[2], md))
    elif mode == "rect" and cfg["magnet"]:
        md, mt = float(cfg["magnet_d"]), float(cfg["magnet_t"])
        long_x = lx >= ly
        L, S = (lx, ly) if long_x else (ly, lx)
        if S >= md + 0.5 and info["floor"] >= mt + MAGNET_FLOOR - 1e-6:
            n = 1 if L < 2 * md + 4.0 else (2 if L < 60 else 3)
            a = (xmin if long_x else ymin) + md / 2.0 + 1.0
            b = (xmax if long_x else ymax) - md / 2.0 - 1.0
            cs = (ymin + ymax) / 2.0 if long_x else (xmin + xmax) / 2.0
            for i, t in enumerate(_spread(a, b, n) if n > 1 else [((xmin + xmax) if long_x else (ymin + ymax)) / 2.0], 1):
                x, y = (t, cs) if long_x else (cs, t)
                magnets.append((x, y))
                els.append(hole("magnet", "MAGNET_{}".format(i), x, y, zmin, -1, "simple",
                                diameter=md, depth=mt, through=False,
                                note="자석 ø{:g}x{:g}T 매립 (포켓 바닥, 제품 바닥 아래)".format(md, mt)))
        else:
            warnings.append("자석 ø{:g}x{:g} 을 넣을 자리가 없습니다 (제품 짧은 변 {:.1f}, 바닥 두께 {:.1f})."
                            .format(md, mt, S, info["floor"]))
    info["magnets"] = magnets

    # --- 플레이트 고정 볼트 구멍 (위에서 카운터보어) ---
    ed = edge_distance(bolt)
    nx_, ny_ = bolt_count(pb[3] - pb[0], pb[4] - pb[1], cfg["max_bolt_pitch"], ed)
    xs = _spread(pb[0] + ed, pb[3] - ed, nx_)
    ys = _spread(pb[1] + ed, pb[4] - ed, ny_)
    holes = [(x, y) for x in xs for y in ys if x in (xs[0], xs[-1]) or y in (ys[0], ys[-1])]
    if cfg["mount"] == "none":
        holes = []
    for i, (x, y) in enumerate(holes, 1):
        els.append(hole("hole", "MOUNT_{}".format(i), x, y, top, -1, "counterbore",
                        screw=bolt["name"], diameter=bolt["hole"], depth=thick,
                        cbore_d=bolt["cbore_d"], cbore_depth=bolt["cbore_depth"],
                        note="고정 {} 카운터보어 ø{:g}x{:g}, 관통 ø{:g}".format(
                            bolt["spec"], bolt["cbore_d"], bolt["cbore_depth"], bolt["hole"])))

    dowels = []
    if cfg["dowel"] and cfg["mount"] != "none":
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

    if cfg.get("product_material"):
        add(True, "제품", cfg["product_material"])
    if mode == "rect" and info.get("regions") is not None and info.get("pockets"):
        regs = info["regions"]
        if not regs:
            add(None, "포켓 윤곽", "제품 단면을 못 읽어 바운딩박스 사각으로 만듦")
        else:
            add(True, "포켓 윤곽", "포켓 깊이 {:.2f} 안의 제품 단면을 위에서 본 영역 {}곳 → {}".format(
                info["depth"], len(regs),
                "제품 바운딩박스와 같아 사각 포켓 1개" if len(regs) == 1 and
                abs((regs[0][1] - regs[0][0]) - bx) < 0.05 and abs((regs[0][3] - regs[0][2]) - by) < 0.05
                else "영역마다 사각 포켓 (2mm 미만 벽은 합침)"))
        if info.get("pads"):
            add(True, "바닥 접촉", "제품 바닥이 실제로 닿는 패드 {}곳: {}".format(
                len(info["pads"]), ", ".join("{:.1f}x{:.1f}".format(b[1] - b[0], b[3] - b[2]) for b in info["pads"])))
    # 0. 묻힘 깊이 (공정별 실측 비율)
    if mode == "rect":
        add(None if "묻힘" in cfg["assumed"] else True, "묻힘 깊이",
            info["depth_reason"] + (" [가정: 이 공정 실측 없음]" if "묻힘" in cfg["assumed"] else " (실측)"))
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
        w = min(res.pocket[2] - res.pocket[0], res.pocket[3] - res.pocket[1])
        if info["corner_style"] == "radius":
            add(True, "공구·모서리", "포켓 짧은 변 {:.2f}mm → ø{:g} 엔드밀, 모서리 R{:g} 그대로 "
                "(실측: 소형 R2, 20~36 R3, 60~75 R4, 140 R5.84)".format(w, tool_d, tool_d / 2.0))
            nr = info.get("need_product_r", 0.0)
            if nr > 0:
                add(None, "모서리 간섭", "포켓 R{:g}, 간극 {:g}: 제품 모서리가 R{:.1f} 이상이어야 닿지 않음. "
                    "각진 제품이면 corner_style=relief (ø2.2 릴리프)".format(tool_d / 2.0, c, nr))
            else:
                add(True, "모서리 간섭", "간극 {:g}가 커서 각진 제품 모서리도 R{:g}에 닿지 않음".format(c, tool_d / 2.0))
        else:
            add(True, "공구·모서리", "포켓 짧은 변 {:.2f}mm ≤ {:g}: 각진 소형 포켓 → ø{:g} 모서리 릴리프 4곳, "
                "중심은 모서리점에서 45° 대각선 안쪽 {:g}mm, 원이 모서리점을 지남 (Master 스케치)".format(
                    w, cfg["small_pocket"], tool_d, RELIEF_CENTER))
    else:
        add(False, "가공 방식", "제품 3D 형상 그대로 빼기: 3축 엔드밀 가공 불가, 불필요 가공 많음 (비권장)")

    if mode != "guide":
        fl = cfg["floor_thickness"]
        add(info["floor"] >= fl - 1e-6, "포켓 바닥 두께",
            "{:.2f}mm (실측 최소: 6T 판 3, 7~10T 2.0 → 기준 ≥ {:g})".format(info["floor"], fl))
        if info["depth"] > 3.0 * tool_d:
            add(None, "깊이/공구", "포켓 깊이 {:.1f}mm 가 ø{:g} 공구 지름의 {:.1f}배: 실측 자료에 깊이 한계가 없어 "
                "형상은 그대로 두었음. 공구 돌출 길이 확인 필요".format(info["depth"], tool_d, info["depth"] / tool_d))
        if info["notches"]:
            add(True, "손가락 홈", "ø{:g} 2곳: 제품이 완전히 묻혀서 추가. 중심은 포켓 벽 밖 {:g}mm, "
                "깊이 {}".format(info["fd"], cfg["finger_notch_offset"],
                               "관통 (바닥이 1mm 미만으로 남아서)" if info["notch_through"]
                               else "포켓+{:g} = {:.2f}mm".format(cfg["finger_notch_extra"], info["notch_depth"])))
        else:
            add(True, "손가락 홈", "없음: 제품이 포켓 위로 {:.2f}mm 나와 잡을 수 있음".format(bz - info["depth"]))
        pb = res.by_role("plate")[0].bounds()
        edge = min(res.pocket[0] - pb[0], pb[3] - res.pocket[2], res.pocket[1] - pb[1], pb[4] - res.pocket[3])
        add(edge >= cfg["pocket_edge_min"] - 1e-6, "포켓~판 끝",
            "{:.1f}mm (실측 5~12, 기준 ≥ {:g})".format(edge, cfg["pocket_edge_min"]))

    if mode == "rect":
        add(tool_d >= cfg["min_tool_diameter"], "공구 지름",
            "ø{:g}, 실측 최소 ø{:g}".format(tool_d, cfg["min_tool_diameter"]))

    # 최소 벽두께
    plate = res.by_role("plate")[0].bounds()
    bolt = res.bolt
    rounds = [(x, y, bolt["cbore_d"] / 2.0, "볼트 카운터보어") for x, y in holes]
    rounds += [(x, y, dowel_for(bolt) / 2.0, "다웰") for x, y in dowels]
    others = [e for e in res.elements if e.role in ("relief", "notch")]
    others += [e for e in res.elements if e.name.startswith(("GUIDE_SCREW_", "GUIDE_DOWEL_"))]
    worst = (1e9, "")
    edge_worst = (1e9, "")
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
        if d < edge_worst[0]:
            edge_worst = (d, "{}↔플레이트 끝".format(name))
    if worst[1]:
        add(worst[0] >= min_wall - 1e-6, "최소 벽두께",
            "{:.1f}mm ({}) / 기준 {:g}mm (실측 포켓~구멍 2~8)".format(worst[0], worst[1], min_wall))
    if edge_worst[1]:
        add(edge_worst[0] >= EDGE_WALL - 1e-6, "구멍~판 끝",
            "{:.1f}mm ({}) / 기준 {:g}mm (실측 M3 볼트 중심~끝 4.0~5.4)".format(
                edge_worst[0], edge_worst[1], EDGE_WALL))

    if cfg["mount"] == "none":
        add(True, "고정", "없음: {}는 유리판 위에 올려놓고 측정 (척·볼트 고정 안 함, Master 기준) → 볼트·다웰·카운터보어 없음"
            .format(cfg["label"]))
    for r in (bolt["reasons"] if holes else []):
        add(None if r.startswith("[주의]") else True, "고정 볼트", r)
    if holes:
        add(True, "고정 볼트", "{} {} {}개: 구멍 기능 카운터보어 ø{:g}x{:g}, 관통 ø{:g}".format(
        cfg["screw_standard"], bolt["spec"], len(holes), bolt["cbore_d"], bolt["cbore_depth"],
        bolt["hole"]))
    if dowels:
        add(True, "다웰 핀", "ø{:g} H7 리머 {}개, 대각 비대칭: 재조립 반복성·오조립 방지"
            .format(dowel_for(bolt), len(dowels)))

    if info.get("magnets"):
        add(True, "자석", "ø{:g}x{:g}T {}개를 포켓 바닥에 매립: 제품({})이 자성 재질이라 바닥에 붙어 들뜸·기울기 방지. "
            "구멍 ø{:g} 깊이 {:g}, 자석 윗면 = 포켓 바닥 (본드 고정). 남는 바닥 {:.1f}mm".format(
                cfg["magnet_d"], cfg["magnet_t"], len(info["magnets"]), cfg.get("product_material"),
                cfg["magnet_d"], cfg["magnet_t"], info["floor"] - cfg["magnet_t"]))
    if cfg.get("edge_chamfer"):
        add(True, "바깥 모서리", "판 바깥 모서리 12곳 C{:g} 모따기: 손으로 자주 잡는 지그 (실측 모따기 0.3~1.0, 대부분 0.5)"
            .format(cfg["edge_chamfer"]))
    if mode != "guide":
        add(None, "포켓 입구", "C{:g} 모따기 (실측 0.3~1.0, 대부분 0.5): 도면 지시".format(cfg["chamfer"]))
    tol = cfg.get("cnc_tol") or max(0.02, c / 2.0)
    add(None, "공차 지시", "포켓 폭 +{:g}/0 지시 (CNC 오차 {:g}가 작게 나와도 제품이 들어가게). "
        "편측 간극 {:g} ~ {:g}".format(tol, tol, c, c + tol / 2.0))
    add(None, "재질 가공", cfg["machining_note"])
    if res.thick < 10 and "POM" in cfg["material"]:
        add(None, "판 휨", "POM 판 두께 {:.1f}mm: 10mm 미만은 가공 후 휨 가능성 큼".format(res.thick))
    if info.get("magnets"):
        add(None, "가정", "자석 구멍 = 자석 지름 그대로 + 본드 고정" + (
            "" if info.get("pads") else ", 자석 위치는 제품 바운딩박스 중심선 기준 (실제 바닥 접촉면 확인 필요)"))
    for a in ASSUMPTIONS:
        if not holes and ("볼트" in a or "다웰" in a or "카운터보어" in a):
            continue
        if "완전 묻힘" in a and not (mode == "rect" and cfg["embed"] != "stable" and float(cfg["embed"]) >= 1):
            continue
        if "손가락 홈" in a and not info["notches"]:
            continue
        add(None, "가정", a)
    if cfg["embed"] == "stable" and mode == "rect":
        add(None, "가정", "측정 지그 허용 기울기 {:g}°, 최소 깊이 {:g}mm".format(MAX_TILT_DEG, STABLE_MIN))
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
