import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from reat import blackmarble, metrics, osm, sentinel2
from reat.sites import load_sites


def test_load_sites_default():
    sites = load_sites()
    assert "busan_newport" in sites
    for s in sites.values():
        assert s.type in metrics.COMPONENTS
        assert s.bbox[0] < s.bbox[2] and s.bbox[1] < s.bbox[3]


def test_load_sites_rejects_bad_bbox(tmp_path):
    p = tmp_path / "s.toml"
    p.write_text('[sites.x]\nname="x"\ncountry="KR"\ntype="port"\nbbox=[2,0,1,1]\n')
    with pytest.raises(ValueError):
        load_sites(p)


def test_blackmarble_tiles_busan():
    # 부산(129E, 35N) → h=30, v=5
    assert blackmarble.tile_of(128.8, 35.08) == (30, 5)
    assert blackmarble.tiles_for_bbox((128.765, 35.055, 128.845, 35.105)) == [(30, 5)]


def test_blackmarble_tiles_cross_boundary():
    assert blackmarble.tiles_for_bbox((129.9, 39.9, 130.1, 40.1)) == [(30, 4), (30, 5), (31, 4), (31, 5)]


def test_pixel_window_size():
    r0, r1, c0, c1 = blackmarble.pixel_window((128.765, 35.055, 128.845, 35.105), 30, 5)
    # 0.08° x 0.05° at 1/240° → 약 20 x 12 px
    assert 19 <= c1 - c0 <= 21 and 12 <= r1 - r0 <= 14
    assert blackmarble.pixel_window((0, 0, 1, 1), 30, 5) is None


def test_blackmarble_summarize_handles_fill():
    arr = np.array([1.0, np.nan, 3.0])
    s = blackmarble.summarize(arr)
    assert s["ntl_mean"] == 2.0 and s["ntl_sum"] == 4.0 and s["ntl_valid"] == pytest.approx(2 / 3)


def test_indices_and_summary():
    shape = (4, 4)
    veg = {"blue": 0.03, "green": 0.06, "red": 0.04, "nir": 0.4, "swir16": 0.2}
    soil = {"blue": 0.10, "green": 0.12, "red": 0.18, "nir": 0.22, "swir16": 0.35}
    refl = {k: np.full(shape, veg[k], dtype="float32") for k in veg}
    for k in soil:
        refl[k][:2, :] = soil[k]  # 위쪽 절반 나지
    ix = sentinel2.compute_indices(refl)
    assert np.all(np.abs(ix["ndvi"]) <= 1)
    s = sentinel2.summarize(ix, np.ones(shape, bool))
    assert s["coverage"] == 1.0
    assert s["bare_frac"] == pytest.approx(0.5)


def test_summary_empty_mask():
    ix = {k: np.full((2, 2), np.nan) for k in ("ndvi", "ndbi", "bsi", "ndwi", "vis")}
    s = sentinel2.summarize(ix, np.ones((2, 2), bool))
    assert s["coverage"] == 0.0 and np.isnan(s["bare_frac"])


def test_overpass_parse_and_query():
    bbox = (0.0, 0.0, 1.0, 1.0)
    q = osm.build_query(bbox, "port")
    assert 'landuse="port"' in q and "(0.0,0.0,1.0,1.0)" in q
    data = {"elements": [{"type": "way", "geometry": [
        {"lon": 0.1, "lat": 0.1}, {"lon": 0.5, "lat": 0.1}, {"lon": 0.5, "lat": 0.5},
        {"lon": 0.1, "lat": 0.5}, {"lon": 0.1, "lat": 0.1}]}]}
    g = osm.parse_overpass(data, bbox)
    assert g.area == pytest.approx(0.16)
    assert osm.parse_overpass({"elements": []}, bbox) is None


def test_activity_index_and_coverage_filter():
    months = [str(p) for p in pd.period_range("2024-01", "2025-06", freq="M")]
    n = len(months)
    s2 = pd.DataFrame({"site": "a", "month": months, "coverage": [0.9] * n,
                       "bare_frac": np.linspace(0.1, 0.4, n), "built_frac": np.linspace(0.2, 0.3, n)})
    s2.loc[3, "coverage"] = 0.1
    s2.loc[3, "bare_frac"] = 9.9  # 구름 오염값 → 제외돼야 함
    df = metrics.add_derived(metrics.combine(s2, None), {"a": "construction"})
    assert df.loc[3, "low_coverage"] and np.isnan(df.loc[3, "bare_frac"])
    assert df["activity_index"].iloc[-1] > df["activity_index"].iloc[0]
    assert df["bare_frac_yoy"].notna().sum() > 0


def test_osm_fallback_without_network(monkeypatch):
    from dataclasses import replace
    site = replace(load_sites()["ulsan_mipo"], zones=())  # zones 없는 경우

    def boom(*a, **k):
        raise ConnectionError("offline")

    monkeypatch.setattr(osm.requests, "post", boom)
    geom, src = osm.fetch_aoi(site)
    assert src == "bbox" and geom.equals(box(*site.bbox))


def test_busan_zones_used_as_aoi():
    site = load_sites()["busan_newport"]
    assert len(site.zones) == 3
    geom, src = osm.fetch_aoi(site)
    assert src == "zones"
    assert box(*site.bbox).contains(geom)
    # 야적장 3곳 합계 약 4~6 km² (위도 35° 기준 대략 환산)
    km2 = geom.area * (111.0 * 91.0)
    assert 3.0 < km2 < 7.0


def test_cap_per_tile_keeps_every_tile():
    class It:
        def __init__(self, tile, cc):
            self.properties = {"grid:code": tile, "eo:cloud_cover": cc}
            self.id = f"S2A_{tile}_x"
    items = [It("A", c) for c in range(10)] + [It("B", 50 + c) for c in range(10)]
    out = sentinel2.cap_per_tile(items, 3)
    assert len(out) == 6
    assert {i.properties["grid:code"] for i in out} == {"A", "B"}
    assert max(i.properties["eo:cloud_cover"] for i in out if i.properties["grid:code"] == "A") == 2


def test_all_sites_have_zones_inside_bbox():
    for s in load_sites().values():
        assert s.zones, s.key
        geom, src = osm.fetch_aoi(s)
        assert src == "zones"
        assert box(*s.bbox).buffer(1e-3).contains(geom), s.key


def test_seasonality_removed_from_index():
    months = [str(p) for p in pd.period_range("2023-01", "2026-12", freq="M")]
    n = len(months)
    season = np.array([np.sin(2 * np.pi * int(m[5:]) / 12) for m in months])
    s2 = pd.DataFrame({"site": "a", "month": months, "coverage": 1.0,
                       "bare_frac": 0.5 + 0.3 * season, "built_frac": 0.2 + 0.1 * season})
    df = metrics.add_derived(s2, {"a": "construction"})
    # 순수 계절 패턴만 있으면 이상치는 0 → 활동지수 신호 없음
    assert np.nanmax(np.abs(df["bare_frac_anom"])) < 1e-9
