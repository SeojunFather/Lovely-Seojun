"""지그 플레이트 고정 볼트·다웰 핀 선정.

치수 근거: 육각 구멍붙이 볼트(KS B 1003 / JIS B 1176)용 볼트 구멍과
카운터보어의 일반 가공 치수 (미스미 등 지그 부품 카탈로그 기준값과 동일).
"""
from __future__ import division

# size: (볼트 구멍 지름, 카운터보어 지름, 카운터보어 깊이, 머리 높이)
BOLT_TABLE = [
    ("M3", 3, 3.4, 6.5, 3.3, 3.0),
    ("M4", 4, 4.5, 8.0, 4.4, 4.0),
    ("M5", 5, 5.5, 9.5, 5.4, 5.0),
    ("M6", 6, 6.6, 11.0, 6.5, 6.0),
    ("M8", 8, 9.0, 14.0, 8.6, 8.0),
    ("M10", 10, 11.0, 17.5, 10.8, 10.0),
]

STD_LENGTHS = [6, 8, 10, 12, 15, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80]

# 플레이트 최대 변 길이 기준 1차 선정 (경하중 기준)
#   ~100mm: M4, ~200mm: M5, ~400mm: M6, 그 이상: M8
SIZE_BY_LENGTH = [(100, "M4"), (200, "M5"), (400, "M6"), (1e9, "M8")]

# 공정 하중 등급: 가공력·충격이 큰 공정은 한 단계 크게
LOAD_STEP = {"light": 0, "medium": 0, "heavy": 1}

# 베이스(상대물) 재질별 최소 나사 물림 길이 = 계수 × 호칭지름
ENGAGE_FACTOR = {"steel": 1.5, "aluminum": 2.0}


def bolt_by_name(name):
    for row in BOLT_TABLE:
        if row[0] == name:
            return {"name": row[0], "d": row[1], "hole": row[2], "cbore_d": row[3],
                    "cbore_depth": row[4], "head_h": row[5]}
    raise ValueError("지원하지 않는 볼트: {}".format(name))


def _index(name):
    return [r[0] for r in BOLT_TABLE].index(name)


def select_bolt(plate_lx, plate_ly, plate_t, load="light", base="steel", forced=None):
    """볼트 규격을 고르고 선정 근거 문장을 함께 돌려줍니다.

    규칙
      1) 플레이트 최대 변 길이로 1차 선정, 하중 등급이 heavy 면 한 단계 상향
      2) 카운터보어 아래 남는 살두께 >= max(3mm, 0.6d) 가 안 되면 한 단계씩 하향
      3) 길이 = 머리 아래 플레이트 두께 + 나사 물림(강 1.5d / 알루미늄 2d), 표준 길이로 올림
    """
    reasons = []
    if forced:
        idx = _index(forced)
        reasons.append("{} 지정값 사용".format(forced))
    else:
        longest = max(plate_lx, plate_ly)
        name = next(n for limit, n in SIZE_BY_LENGTH if longest <= limit)
        idx = _index(name)
        reasons.append("플레이트 최대 변 {:.0f}mm → {} (≤100:M4, ≤200:M5, ≤400:M6, 초과:M8)"
                       .format(longest, name))
        step = LOAD_STEP.get(load, 0)
        if step:
            idx = min(idx + step, len(BOLT_TABLE) - 1)
            reasons.append("공정 하중 '{}' → {} 로 상향".format(load, BOLT_TABLE[idx][0]))

    while True:
        b = bolt_by_name(BOLT_TABLE[idx][0])
        seat = plate_t - b["cbore_depth"]
        need = max(3.0, 0.6 * b["d"])
        if seat >= need or idx == 0:
            break
        reasons.append("{}: 카운터보어 후 살두께 {:.1f}mm < 필요 {:.1f}mm → 한 단계 하향"
                       .format(b["name"], seat, need))
        idx -= 1

    b = bolt_by_name(BOLT_TABLE[idx][0])
    seat = plate_t - b["cbore_depth"]
    if seat < max(3.0, 0.6 * b["d"]):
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


def bolt_count(plate_lx, plate_ly, max_pitch=150.0):
    """모서리 4개 기본, 변이 길면 피치 max_pitch 이하가 되도록 중간 추가."""
    nx = max(2, int(-(-plate_lx // max_pitch)) + 1)
    ny = max(2, int(-(-plate_ly // max_pitch)) + 1)
    return nx, ny


def edge_distance(bolt):
    """구멍 중심 ~ 플레이트 끝: 카운터보어 반지름 + 3mm 와 1.5d 중 큰 값."""
    return max(bolt["cbore_d"] / 2.0 + 3.0, 1.5 * bolt["d"])


def dowel_for(bolt):
    """다웰 핀 지름은 볼트 호칭지름과 같게 (M5 ↔ ø5). 구멍은 H7 리머."""
    return float(bolt["d"])
