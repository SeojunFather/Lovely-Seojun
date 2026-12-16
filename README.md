# Lovely-Seojun · NX 지그·치구 반자동 설계 도구

제품 솔리드 바디를 하나 고르면 **3-2-1 위치결정 원리**에 맞춰 지그 기본 구성을 NX에 자동으로 그려 주고, BOM을 CSV로 뽑아 주는 NX Open(Python) 도구입니다. 나머지 디테일(볼트 구멍, 표준품 교체, 도면)은 설계자가 이어서 다듬는 "반자동" 방식입니다.

## 자동으로 만들어지는 것 (v0.1)

| 구성 | 수량 | 기준 | 위치 |
|---|---|---|---|
| 베이스 플레이트 | 1 | – | 제품 외곽 + 여유(기본 40mm) |
| 받침 패드 (원통) | 3 | 1차 기준 Z | 제품 바닥, 최대한 큰 삼각형 |
| 측면 로케이터 | 2 | 2차 기준 Y | 제품 -Y 면 |
| 엔드 스톱 | 1 | 3차 기준 X | 제품 -X 면 |
| 클램프 위치 | 3 | – | `top`: 받침 바로 위 / `side`: +Y, +X 반대편에서 밀기 / `both` |

모든 바디에는 이름(`REST_PAD_1` 등)과 색이 붙고 50번 레이어로 옮겨집니다. 실행 전체가 Undo 한 번(Ctrl+Z)으로 되돌려집니다.

![배치 예시](docs/preview_200x120x40.svg)

## NX에서 실행

1. 이 저장소를 PC에 받습니다 (폴더 구조 그대로 유지).
2. 제품 파트를 열고, 제품을 **지그에 놓일 자세**로 둡니다. 바닥 = -Z, 기준 측면 = -Y, 끝면 = -X.
3. `Alt+F8`(파일 > 실행 > NX Open)에서 `nx/jig_designer_nx.py` 를 선택합니다.
4. 제품 바디를 선택하면 지그 바디가 생성되고, 정보 창에 결과와 주의사항이, 파트 폴더에 `<파트명>_JIG_BOM.csv` 가 생깁니다.

## 치수 바꾸기

`config/jig_config.json` 을 수정합니다. 단위는 mm 이고, 빠진 항목은 `jig_designer/config.py` 의 기본값을 씁니다. 주요 항목:

- `plate_margin`, `plate_thickness`, `plate_material`
- `rest_pad_diameter`, `rest_pad_height`
- `locator_width`, `locator_length`, `locator_engage` (제품 바닥에서 위로 맞닿는 높이)
- `inset_ratio` (끝단에서 안쪽으로 들어오는 비율)
- `clamp_mode`: `top` / `side` / `both`

## NX 없이 미리보기

```bash
python examples/preview_layout.py 200 120 40 --clamp both --out jig
# → jig.svg (평면도), jig_BOM.csv
python -m pytest -q
```

## 현재 가정과 한계

- 제품 바운딩박스(절대좌표 축정렬) 기준으로 배치합니다. 제품이 기울어져 있거나 바닥이 평면이 아니면 받침 위치를 손으로 옮겨야 합니다.
- 클램프는 실제 토글 클램프가 아니라 위치 표시용 바디입니다.
- 볼트 구멍, 다웰 핀, 표준품(미스미 등) 품번 연결은 아직 없습니다.
- 실제 NX에서 아직 검증되지 않은 첫 버전입니다. 오류가 나면 정보 창 메시지를 알려 주세요.

## 구조

```
jig_designer/   NX와 무관한 계산부 (배치, BOM, SVG 미리보기)
nx/             NX Open 저널 (바디 선택 → 피처 생성)
config/         파라미터 JSON
examples/       NX 없이 미리보기
tests/          pytest
```
