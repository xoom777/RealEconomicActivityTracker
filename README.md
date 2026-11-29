# Real Economic Activity Tracker

**Track physical activity at ports, fabs and industrial complexes from free satellite imagery.**
No API keys, no GPU, one monthly batch.

![Ulsan before/after](docs/share/en_1_ulsan_before_after.png)

*Ulsan, Korea. A construction lot in April 2023 became about 0.2 km² of new factory roofs by April 2026. The pipeline flagged the change automatically.*

> **About this project.** This is a build-in-public experiment: build something real with AI tools, share the results *and* the mistakes, and expand the parts people find useful. Progress and reactions are tracked in [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md).

---

## Why

Official production statistics come out about a month late, and company earnings about a quarter late. Sentinel-2 photographs the same spot every 5 days.

This project builds an independent, near-real-time read on physical activity: whether a fab is still expanding, whether a port yard is filling up or emptying, whether a new plant is actually being built. Anyone can rerun it for free and check capex or trade stories against what the ground shows.

## How it works

![Pipeline](docs/share/en_2_pipeline.png)

1. **Imagery**: ESA Sentinel-2 L2A (10–20 m, revisit about 5 days), streamed as Cloud-Optimized GeoTIFFs from the [Earth Search STAC](https://earth-search.aws.element84.com/v1) on AWS Open Data. No account needed.
2. **Monthly composite**: per-pixel cloud and shadow masking with the Scene Classification Layer, then a median of the 8 least-cloudy scenes per tile.
3. **Fixed site boundaries**: each site is a set of hand-checked polygons in [`config/sites.toml`](config/sites.toml), such as container yards, fab blocks or tank farms. Every month is measured on exactly the same ground.
4. **Indices** inside those boundaries:

   | Metric | Definition | Proxy for |
   |---|---|---|
   | `bright_frac` | visible reflectance > 0.15, NDVI < 0.2, not water | new roofs, paved or cleared land, yard fill |
   | `bare_frac` | BSI > 0.05 and NDVI < 0.2 | earthworks / construction |
   | `built_frac` | NDBI > 0, NDVI < 0.2, not bare | built-up surface |
   | `vis_texture` | spatial std of visible brightness | yard density / heterogeneity |
   | `coverage` | cloud-free share of the site | reliability (< 50% → month dropped) |

5. **Deseasonalize**: the same ground looks very different in winter and summer because of sun angle and shadows. Each month is compared with the same calendar month in other years, and the activity index is a z-score of those anomalies.
6. **Output**: `data/metrics.csv` and a static dashboard at `docs/index.html`.

## What it found so far (2023-01 → 2026-10)

![Ulsan monthly data](docs/share/en_4_ulsan_data.png)

| Site | Signal | Confidence |
|---|---|---|
| **Ulsan industrial zones** | Bright non-vegetated surface 4.5% → 6.2% of site area. 2026 beats 2023 in **8 of 8** comparable months. More than half of the newly bright area is one riverside lot that turned from bare ground into large new roofs, consistent with public reports of Hyundai's new Ulsan EV plant. | High (visually confirmed) |
| Samsung Pyeongtaek | Built-up share up vs 2023 in 8 of 8 months, but down in 2026 vs 2025 | Mixed |
| Samsung Taylor, TX | Campus build-out is obvious in imagery, but simple thresholds read white roofs and concrete as "bare", so the indices barely move | Low: needs a learned model |
| Busan New Port | Bright share fell in 2024 and rebounded in 2026. Bright pixels can mean an empty concrete yard *or* stacked containers, so the direction is ambiguous. | Not interpretable yet |

## Lessons learned

![Mistake](docs/share/en_3_mistake.png)

- **Segmentation models confuse roofs with containers at 10 m.** Prompting SAM for "shipping containers" over the whole port also tagged colorful factory roofs. The tagged area drifted year to year and produced a fake +8.7% signal. Fixed boundaries solved it.
- **Check the picture before the numbers.** The first Taylor bounding box was farmland about 5 km from the fab.
- **Seasonality dominates raw indices.** In the Busan yards, the bare-soil share swings between about 25% and 80% every year purely from illumination. Compare same months only.
- **Public Overpass (OSM) servers are unreliable from cloud IPs** (502s and timeouts). Hand-checked polygons are more robust for a monthly job.

## Quickstart

```bash
pip install -r requirements.txt
python -m reat run --start 2023-01            # all sites, up to last month (cached months are skipped)
python -m reat run --sites ulsan_mipo --start 2025-01 --end 2025-12
python -m reat dashboard                      # rebuild docs/index.html from data/
python -m reat.share beforeafter ulsan_mipo 2023-04 2026-04   # before/after image
pytest -q
```

Optional: set `EARTHDATA_TOKEN` (free at [urs.earthdata.nasa.gov](https://urs.earthdata.nasa.gov)) to add NASA Black Marble monthly night lights (`ntl_mean`). This is not yet included in the published results.

### Add a site

```toml
[sites.my_site]
name = "My plant"
country = "KR"
type = "industrial"          # port | industrial | construction
bbox = [min_lon, min_lat, max_lon, max_lat]
osm = false

[[sites.my_site.zones]]
key = "main"
name = "Main building block"
polygon = [[lon, lat], [lon, lat], [lon, lat], [lon, lat]]
```

Use `reat.sentinel2.export_rgb(site, "2026-04", "check.tif")` to draw polygons on a real composite and verify them visually.

## Limitations

- 10 m pixels measure **area and surface change**, not container counts or fab utilization.
- Cloudy months (monsoon season, winter storms) are dropped.
- Zone names such as "automotive plant (likely)" are inferred from imagery and have not been verified on the ground.
- Not yet validated against official statistics, so it is **not** a proven leading indicator.

## Roadmap

- [ ] Correlate with Busan port throughput and Korea's industrial production index (BOK ECOS)
- [ ] NASA Black Marble night lights
- [ ] Sentinel-1 SAR (sees through clouds; containers and ships are strong reflectors)
- [ ] Label-free change scores from geospatial foundation models (Clay / Prithvi embeddings)
- [ ] Scheduled monthly run and public dashboard

## Project layout

```
config/sites.toml     sites and fixed analysis zones
reat/sentinel2.py     STAC search, cloud mask, monthly composite, indices
reat/metrics.py       coverage filter, deseasonalized activity index
reat/blackmarble.py   NASA VNP46A3 night lights (token required)
reat/osm.py           zones → AOI (OSM Overpass fallback)
reat/dashboard.py     static HTML dashboard
reat/share.py         images for sharing
notebooks/            optional Colab notebooks (SAM-Geo experiment)
data/                 monthly metrics (CSV)
```

## Data attribution

Contains modified Copernicus Sentinel data 2023–2026, processed by this project. Imagery accessed via Element 84 Earth Search on AWS Open Data.

## License

[MIT](LICENSE)

---

<details>
<summary>한국어 요약</summary>

무료 위성영상(Sentinel-2)으로 항만, 반도체 팹, 산업단지의 물리적 활동을 월 단위로 추적하는 프로젝트입니다. API 키와 GPU 없이 돌아갑니다. 사이트마다 고정 분석 구역을 정해 매달 같은 땅을 비교하고, 계절 효과는 같은 달끼리 비교해서 제거합니다. 지금까지 가장 뚜렷한 결과는 울산입니다. 고반사 비식생 면적이 2023년 대비 비교 가능한 8개월 모두 증가했고, 증가분의 절반 이상이 강변 공사 부지에 새로 들어선 대형 건물 한 곳에서 나왔습니다. 아직 공식 통계와 비교 검증하지 않았습니다.
</details>
