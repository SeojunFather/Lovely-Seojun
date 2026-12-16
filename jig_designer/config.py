"""지그 설계 파라미터 기본값과 JSON 로딩.

모든 치수 단위는 mm 입니다.
NX 12(Python 3.6)에서도 돌도록 dataclasses 등은 쓰지 않습니다.
"""
import copy
import json

DEFAULTS = {
    # 베이스 플레이트
    "plate_margin": 40.0,        # 제품 외곽에서 플레이트 끝까지 여유
    "plate_thickness": 20.0,
    "plate_material": "A5052",

    # 1차 기준면(Z): 받침 패드 3개 (원통)
    "rest_pad_diameter": 16.0,
    "rest_pad_height": 20.0,     # 플레이트 윗면 ~ 제품 바닥면 높이
    "rest_pad_material": "SCM435 (HRC40~45)",

    # 2차(Y) / 3차(X) 기준: 측면 로케이터 블록
    "locator_width": 15.0,       # 제품면에 수직 방향 두께
    "locator_length": 20.0,      # 제품면 따라가는 길이
    "locator_engage": 10.0,      # 제품 바닥에서 위로 맞닿는 높이
    "locator_material": "SKD11 (HRC58~60)",

    # 위치 배치
    "inset_ratio": 0.15,         # 제품 길이 대비 끝단에서 안쪽으로 들어오는 비율
    "min_inset": 10.0,

    # 클램프
    "clamp_mode": "top",         # "top"(받침 위에서 누름) / "side"(반대편에서 밀기) / "both"
    "clamp_pad_diameter": 20.0,
    "clamp_pad_height": 10.0,
    "side_clamp_gap": 2.0,       # 측면 클램프와 제품 사이 틈
    "side_clamp_size": [30.0, 25.0, 30.0],  # (밀기방향 길이, 폭, 높이)
    "clamp_spec": "토글 클램프 (규격 미정)",

    # NX 표시
    "layer": 50,
    "colors": {"plate": 130, "rest_pad": 6, "locator": 186, "clamp": 211},
}


def load_config(path=None, overrides=None):
    """기본값 위에 JSON 파일과 overrides(dict)를 덮어써서 돌려줍니다."""
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
        _merge(cfg, user)
    if overrides:
        _merge(cfg, overrides)
    return cfg


def _merge(base, extra):
    for key, value in extra.items():
        if key.startswith("_"):
            continue  # "_comment" 같은 설명용 키 무시
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
