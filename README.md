# Lovely-Seojun · NX 지그·치구 반자동 설계 도구

대상: NX 1980 Series 이상 (NX Open Python). 3-2-1 기본 지그(`nx/jig_designer_nx.py`)와 안착(포켓) 지그(`nx/nest_jig_nx.py`) 두 가지를 제공합니다.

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

## 안착(포켓) 지그 모듈 (v0.2)

치수측정, Laser 가공, Tape 조립, 부자재 조립, Soldering, 열융착, 고노 지그처럼 **제품을 포켓에 앉히는 지그**를 만듭니다.

1. 제품 바디가 있는 파트를 작업 파트로 엽니다 (어셈블리면 WAVE 링크로 가져오기). 제품 바닥 = -Z.
2. `Alt+F8` 에서 `nx/nest_jig_nx.py` 실행 → 제품 바디 선택.
3. 생성 결과
   - `NEST_PLATE`: 실제 제품 형상으로 파낸 포켓 (제품 바디는 그대로 남음) + 포켓 면을 공차만큼 오프셋
   - 손가락 홈 2곳 (긴 변 가운데), 코너 릴리프 4곳, M6 카운터보어 고정 구멍 4곳
   - `<파트명>_NEST_BOM.csv`

`config/nest_config.json` 의 `preset` 으로 지그 유형을 고르면 재질과 공차 기본값이 정해집니다.

| preset | 지그 | 기본 재질 | 기본 공차 |
|---|---|---|---|
| measure | 치수측정 | A6061 흑색 아노다이징 | 0.05 |
| laser | Laser 가공 | A6061 흑색 아노다이징 | 0.1 |
| tape | Tape 조립 | POM 백색 | 0.1 |
| sub_assembly | 부자재 조립 | POM 백색 | 0.1 |
| soldering | Soldering | Durostone (내열) | 0.15 |
| heat_staking | 열융착 | Durostone (내열) | 0.1 |
| gono | 고노(Go/No-go) | SKD11 | 0.02 |

이 값들은 일반적인 출발점이라 사내 기준에 맞게 바꿔 쓰세요. 포켓 깊이는 `min(pocket_depth, 제품높이 × depth_ratio)` 이고, 각 기능은 지름을 0으로 두면 꺼집니다.

![안착 지그 예시](docs/nest_preview_120x60x8.svg)

```bash
python examples/preview_nest.py 120 60 8 --preset soldering
```

## 현재 가정과 한계

- 제품 바운딩박스(절대좌표 축정렬) 기준으로 배치합니다. 제품이 기울어져 있거나 바닥이 평면이 아니면 받침 위치를 손으로 옮겨야 합니다.
- 클램프는 실제 토글 클램프가 아니라 위치 표시용 바디입니다.
- 볼트 구멍, 다웰 핀, 표준품(미스미 등) 품번 연결은 아직 없습니다.
- 안착 지그의 포켓 공차는 Offset Face 로 넓힙니다. 오프셋이 실패하면 공차 없는 포켓으로 남고 정보 창에 알려 줍니다.
- 안착 지그 저널은 NX 1980에서 실제 제품(30.8×20×6.7mm)으로 실행 확인했습니다. 3-2-1 지그 저널은 아직 NX에서 돌려 보지 않았습니다. 오류가 나면 정보 창 메시지를 알려 주세요.

## 구조

```
jig_designer/   NX와 무관한 계산부 (배치, BOM, SVG 미리보기)
nx/             NX Open 저널 (바디 선택 → 피처 생성)
config/         파라미터 JSON
examples/       NX 없이 미리보기
tests/          pytest
```
