# Real Economic Activity Tracker

무료 위성영상과 OpenStreetMap을 결합해 **산업단지·항만·공사 현장의 실물 활동을 월 단위로 정량화**하는 대안데이터 파이프라인입니다.
재무제표나 공식 통계보다 먼저 움직이는 신호(공사 면적, 야적장 밀도, 야간조도)를 추적하는 것이 목표입니다.

## 데이터 소스 (모두 무료)

| 소스 | 내용 | 해상도/주기 | 인증 |
|---|---|---|---|
| ESA Sentinel-2 L2A ([Earth Search STAC](https://earth-search.aws.element84.com/v1)) | 광학 반사도, SCL 구름 분류 | 10–20 m / 약 5일 | 불필요 |
| NASA Black Marble VNP46A3 ([LAADS](https://ladsweb.modaps.eosdis.nasa.gov)) | 월간 야간조도 | 약 500 m / 월 | Earthdata 토큰 |
| OpenStreetMap (Overpass) | 산단·항만·물류창고 폴리곤 → 분석영역(AOI) | — | 불필요 |

## 파이프라인

```
config/sites.toml ─▶ osm.fetch_aoi ─▶ sentinel2.site_monthly_metrics ─┐
                                      blackmarble.site_monthly_ntl ───┼─▶ metrics.add_derived ─▶ data/metrics.csv
                                                                       │                         docs/index.html
notebooks/02_samgeo_colab.ipynb (GPU, SAM-Geo 면적) ──────────────────┘ (다음 단계에서 결합)
```

### 월간 지표 정의

| 지표 | 정의 | 의미 |
|---|---|---|
| `bare_frac` | BSI > 0.05 & NDVI < 0.2 픽셀 비율 | 토목·신축 공사 면적 proxy |
| `built_frac` | NDBI > 0 & NDVI < 0.2 & 나지 아님 | 시가화(건물) 면적 |
| `bright_frac` | 가시광 평균 > 0.15 & 비식생 & 비수면 | 항만 컨테이너·야적 면적 proxy |
| `vis_texture` | 육지 픽셀 가시광 밝기 표준편차 | 야적장 밀도 proxy |
| `ntl_mean` / `ntl_sum` | VNP46A3 근천정 눈 제거 합성 복사휘도 | 가동·조업 강도 |
| `coverage` | 구름 제거 후 관측된 AOI 픽셀 비율 | 신뢰도. 0.5 미만인 달은 지표에서 제외 |
| `activity_index` | 유형별 핵심 지표(3개월 이동중앙값)의 z-score 평균 | 사이트 종합 활동지수 |

유형별 구성 지표: `port` = bright_frac, vis_texture, ntl_mean · `industrial` = built_frac, ntl_mean, bright_frac · `construction` = bare_frac, built_frac, ntl_mean

임계값은 초기 휴리스틱입니다. 사이트별 검증(공식 물동량·산업생산 통계와의 상관 분석)이 다음 과제입니다.

## 실행

### 로컬 / 서버
```bash
pip install -r requirements.txt
export EARTHDATA_TOKEN=...        # 선택. 없으면 야간조도 생략
python -m reat run --start 2023-01   # 전체 사이트, 지난달까지
python -m reat run --sites busan_newport --start 2025-01 --end 2025-06
python -m reat dashboard          # 저장된 데이터로 HTML만 재생성
pytest -q
```
이미 계산된 달은 `data/raw/<site>_s2.csv` 캐시에서 건너뛰므로, 매월 같은 명령을 다시 실행하면 새 달만 추가됩니다.

### Google Colab
- [`notebooks/01_pipeline_colab.ipynb`](notebooks/01_pipeline_colab.ipynb): CPU 월간 배치. Colab Secrets에 `EARTHDATA_TOKEN`을 넣어두면 야간조도까지 실행됩니다.
- [`notebooks/02_samgeo_colab.ipynb`](notebooks/02_samgeo_colab.ipynb): T4 GPU 런타임에서 SAM-Geo(LangSAM, SAM2)로 두 시점의 `shipping containers`, `construction site` 영역 면적 변화를 측정합니다.

## 사이트 추가
`config/sites.toml`에 아래 블록을 추가합니다.
```toml
[sites.my_site]
name = "이름"
country = "KR"
type = "industrial"     # port | industrial | construction
bbox = [min_lon, min_lat, max_lon, max_lat]
osm = true
```

## 알려진 한계
- Sentinel-2(10 m)로는 컨테이너를 개별로 셀 수 없습니다. 측정하는 것은 **적재 구역 면적과 밀도 proxy**입니다.
- 장마철과 겨울에는 구름 때문에 결측월이 생깁니다(`coverage`, `low_coverage` 컬럼). 레이더(Sentinel-1 SAR)를 추가하면 보완할 수 있습니다.
- Black Marble은 약 500 m 해상도라서 작은 단지에서는 주변 도시 불빛이 섞입니다.
- Overpass API는 일부 클라우드 IP를 차단합니다. 차단되면 bbox 전체를 AOI로 사용하며, 사용 여부는 대시보드에 `AOI bbox`로 표시됩니다.

## 로드맵
1. SAM-Geo 월별 면적을 `metrics.COMPONENTS`에 결합
2. Sentinel-1 SAR 추가(구름 무관, 선박·컨테이너 후방산란)
3. Clay/Prithvi 임베딩 기반의 라벨 없는 변화 점수
4. 공식 통계(항만 물동량, 산업생산지수)와 시차 상관 검증 → 선행성 확인
5. GitHub Actions로 월간 자동 실행 및 대시보드 배포
