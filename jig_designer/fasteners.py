"""지그 플레이트 고정 볼트·다웰 핀 선정.

치수 근거: NX 구멍 시리즈(ISO 4762 소켓헤드, Normal H13) 관통·카운터보어 값.
NX 저널은 이 값으로 '나사 간격 구멍'을 만들고, NX 가 돌려준 실제 값을 리포트에 적습니다.
규격 선정 규칙은 Master 실제 지그 53종 분석(설계 기준표, 2026-12-17)에서 가져왔습니다.
"""
from __future__ import division

# size: (볼트 구멍 지름, 카운터보어 지름, 카운터보어 깊이, 머리 높이)
BOLT_TABLE = [
    # NX 1980 UGII/modeling_standards/NX_Screw_Clearance_Hole_Standard.xml
    # ISO, Counterbored, "Socket Head, 4762", Normal (H13) 값 그대로
    ("M2", 2, 2.4, 4.4, 2.2, 2.0),
    ("M2.5", 2.5, 2.9, 5.5, 3.0, 2.5),
    ("M3", 3, 3.4, 6.5, 3.5, 3.0),
    ("M4", 4, 4.5, 8.0, 4.8, 4.0),
    ("M5", 5, 5.5, 10.0, 5.8, 5.0),
    ("M6", 6, 6.6, 11.0, 6.8, 6.0),
    ("M8", 8, 9.0, 15.0, 8.8, 8.0),
    ("M10", 10, 11.0, 18.0, 10.8, 10.0),
]
NX_SCREW_STANDARD = ("ISO", "Socket Head, 4762", "Normal (H13)")

EDGE_WALL = 1.5  # 카운터보어 벽 ~ 판 끝 최소 살 (가정)

# 보통 나사 피치 (KS B 0201 / ISO 261)
PITCH = {"M2": 0.4, "M2.5": 0.45, "M3": 0.5, "M4": 0.7, "M5": 0.8, "M6": 1.0,
         "M8": 1.25, "M10": 1.5}

STD_LENGTHS = [3, 4, 5, 6, 8, 10, 12, 15, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80]

# 판 두께 기준 1차 선정 (실제 지그: 6~8T 상판·RF 베이스 M3, 10~14T 블록·인장 베이스 M5,
# 15T 이상 베이스 M6 / 50mm 격자)
SIZE_BY_THICKNESS = [(8.0, "M3"), (14.0, "M5"), (1e9, "M6")]

# 탭 드릴 지름 (실제 지그 모델링 값)
TAP_DRILL = {"M2": 1.6, "M2.5": 2.05, "M3": 2.5, "M4": 3.3, "M5": 4.2, "M6": 5.0,
             "M8": 6.8, "M10": 8.5}

# 공정 하중 등급: 가공력·충격이 큰 공정은 한 단계 크게
LOAD_STEP = {"light": 0, "medium": 0, "heavy": 1}

# 베이스(상대물) 재질별 최소 나사 물림 길이 = 계수 × 호칭지름
ENGAGE_FACTOR = {"steel": 1.5, "aluminum": 2.0, "plastic": 2.5}


def material_class(material):
    m = (material or "").upper()
    if any(k in m for k in ("POM", "MC", "DUROSTONE", "BAKELITE", "PEEK", "베이클라이트", "아세탈")):
        return "plastic"
    if m.startswith("A") and any(ch.isdigit() for ch in m[:6]):
        return "aluminum"
    return "steel"


def bolt_by_name(name):
    for row in BOLT_TABLE:
        if row[0] == name:
            return {"name": row[0], "d": row[1], "hole": row[2], "cbore_d": row[3],
                    "cbore_depth": row[4], "head_h": row[5]}
    raise ValueError("지원하지 않는 볼트: {}".format(name))


def thread_spec(name):
    return "{}x{:g}".format(name, PITCH[name])


def _index(name):
    return [r[0] for r in BOLT_TABLE].index(name)


def select_bolt(plate_lx, plate_ly, plate_t, load="light", base="steel", forced=None):
    """볼트 규격을 고르고 선정 근거 문장을 함께 돌려줍니다.

    규칙
      1) 판 두께로 1차 선정 (≤8T: M3, ≤14T: M5, 그 이상: M6), heavy 면 한 단계 상향
      2) 카운터보어 아래 살두께 >= 0.8d, 판 짧은 변 >= 카운터보어 지름 x 4 가 안 되면 하향
      3) 길이 = 머리 아래 플레이트 두께 + 나사 물림(강 1.5d / 알루미늄 2d), 표준 길이로 올림
    """
    reasons = []
    if forced:
        idx = _index(forced)
        reasons.append("{} 지정값 사용".format(forced))
    else:
        name = next(n for limit, n in SIZE_BY_THICKNESS if plate_t <= limit + 1e-6)
        idx = _index(name)
        reasons.append("판 두께 {:g}T → {} (실제 지그 기준: ≤8T M3, ≤14T M5, 15T 이상 M6)"
                       .format(plate_t, name))
        step = LOAD_STEP.get(load, 0)
        if step:
            idx = min(idx + step, len(BOLT_TABLE) - 1)
            reasons.append("공정 하중 '{}' → {} 로 상향".format(load, BOLT_TABLE[idx][0]))

    while True:
        b = bolt_by_name(BOLT_TABLE[idx][0])
        seat = plate_t - b["cbore_depth"]
        need = 0.8 * b["d"]
        short = min(plate_lx, plate_ly)
        if (seat >= need and short >= 4 * b["cbore_d"]) or idx <= _index("M3"):
            break
        if seat < need:
            reasons.append("{}: 카운터보어 후 살두께 {:.1f}mm < 0.8d {:.1f}mm → 한 단계 하향"
                           .format(b["name"], seat, need))
        else:
            reasons.append("{}: 판 짧은 변 {:.0f}mm < 카운터보어 ø{:g} x 4 → 한 단계 하향"
                           .format(b["name"], short, b["cbore_d"]))
        idx -= 1

    b = bolt_by_name(BOLT_TABLE[idx][0])
    seat = plate_t - b["cbore_depth"]
    if seat < 0.8 * b["d"]:
        reasons.append("[주의] 플레이트가 얇아 {} 도 살두께가 부족합니다. 두께를 늘리세요.".format(b["name"]))

    engage = ENGAGE_FACTOR.get(base, 1.5) * b["d"]
    raw = seat + engage
    length = next((L for L in STD_LENGTHS if L >= raw), STD_LENGTHS[-1])
    b["length"] = length
    b["seat"] = seat
    reasons.append("길이: 살두께 {:.1f} + 나사 물림 {:.1f} ({} {:g}d) = {:.1f} → {}{}x{}".format(
        seat, engage, "강" if base == "steel" else "알루미늄",
        ENGAGE_FACTOR.get(base, 1.5), raw, b["name"], "", length))
    b["spec"] = "{}x{}".format(b["name"], length)
    b["reasons"] = reasons
    return b


def select_guide_screw(guide_len, guide_wid, guide_h, plate_t, guide_material):
    """가이드 블록 고정 볼트 (플레이트 바닥 → 가이드 탭).

    규칙
      1) 가이드 짧은 변 >= 2.5d (탭 주변 살두께 0.75d 이상) 이고
         가이드 높이 - 1 >= 1.5d (최소 나사 물림) 를 만족하는 가장 큰 규격, 최대 M6
      2) 나사 물림 = 가이드 재질 계수 x d (강 1.5d / 알루미늄 2d / 수지 2.5d),
         가이드 높이 - 1mm 를 넘으면 그만큼만 (부족하면 주의)
      3) 길이 = 플레이트 두께 - 카운터보어 깊이 + 물림 → 표준 길이로 내림(탭 바닥 닿지 않게)
      4) 가이드 길이 >= 4d + 2 이면 다웰 핀 1개 추가 (회전 방지)
    """
    reasons = []
    short = min(guide_len, guide_wid)
    pick = None
    for row in BOLT_TABLE:
        if 3 <= row[1] <= 6 and short >= 2.5 * row[1] and guide_h - 1.0 >= 1.5 * row[1]:
            pick = row[0]
    if pick is None:
        pick = "M3"
        reasons.append("[주의] 가이드 {:.1f}x{:.1f}mm 가 M3 (실제 지그 최소 규격) 기준보다 작습니다"
                       .format(short, guide_h))
        b = bolt_by_name(pick)
    else:
        b = bolt_by_name(pick)
        reasons.append("가이드 짧은 변 {:.1f}mm ≥ 2.5d, 가이드 높이 {:.1f}mm 에서 최소 물림 1.5d 확보 → {}"
                       .format(short, guide_h, pick))
    cls = material_class(guide_material)
    engage = ENGAGE_FACTOR[cls] * b["d"]
    if engage > guide_h - 1.0:
        reasons.append("[주의] 가이드 높이 {:.1f}mm 라 나사 물림을 {:.1f}mm 로 제한 (권장 {:.1f}). "
                       "수지 가이드는 헬리서트(인서트) 사용 권장"
                       .format(guide_h, max(guide_h - 1.0, 0), engage))
        engage = max(guide_h - 1.0, b["d"])
    raw = plate_t - b["cbore_depth"] + engage
    length = max([L for L in STD_LENGTHS if L <= raw] or [STD_LENGTHS[0]])
    b["length"] = length
    b["spec"] = "{}x{}".format(pick, length)
    b["thread"] = thread_spec(pick)
    b["thread_depth"] = round(min(engage + 1.5 * PITCH[pick], guide_h - 0.5), 2)
    b["tap_drill"] = TAP_DRILL[pick]
    b["dowel"] = guide_len >= 4 * b["d"] + 2
    reasons.append("길이: 플레이트 {:.1f} - 카운터보어 {:.1f} + 물림 {:.1f} ({} {:g}d) = {:.1f} → {}"
                   .format(plate_t, b["cbore_depth"], engage,
                           {"steel": "강", "aluminum": "알루미늄", "plastic": "수지"}[cls],
                           ENGAGE_FACTOR[cls], raw, b["spec"]))
    if not b["dowel"]:
        reasons.append("[주의] 가이드가 작아 다웰 핀 자리가 없습니다. 볼트 1개로만 고정되므로 "
                       "조립 시 가이드 면을 제품 기준으로 맞춘 뒤 조이세요")
    b["reasons"] = reasons
    return b


def bolt_count(plate_lx, plate_ly, max_pitch=50.0, edge=0.0):
    """모서리 4개 기본, 구멍 사이 간격이 max_pitch 를 넘으면 중간 추가."""
    sx, sy = plate_lx - 2 * edge, plate_ly - 2 * edge
    nx = max(2, int(-(-(sx - 1e-6) // max_pitch)) + 1)
    ny = max(2, int(-(-(sy - 1e-6) // max_pitch)) + 1)
    return nx, ny


def edge_distance(bolt):
    """구멍 중심 ~ 플레이트 끝: 카운터보어 반지름 + 벽 1.5mm 와 1.5d 중 큰 값.
    (실제 지그 M3 4.0~5.4, M5 5~8 → 가정값. 기준표 확인 질문 2번)"""
    return max(bolt["cbore_d"] / 2.0 + EDGE_WALL, 1.5 * bolt["d"])


def dowel_for(bolt):
    """다웰 핀 지름은 볼트 호칭지름과 같게 (M5 ↔ ø5). 구멍은 H7 리머."""
    return float(bolt["d"])
