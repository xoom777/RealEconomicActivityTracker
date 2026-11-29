"""Sentinel-2 L2A 월간 지표 (CPU).

데이터: Element84 Earth Search STAC (AWS Open Data, 키 불필요)
처리:   월별 장면 → SCL 구름 마스크 → 픽셀 중앙값 합성 → AOI 내 지표 산출

지표 정의 (모두 AOI 내 유효 픽셀 기준):
  ndvi_mean    식생지수 평균
  ndbi_mean    건물지수 (B11-B08)/(B11+B08) 평균
  bsi_mean     나지(Bare Soil) 지수 평균
  bare_frac    나지 비율: BSI>0.05 & NDVI<0.2  → 토목·신축 공사 면적 proxy
  built_frac   시가화 비율: NDBI>0 & NDVI<0.2 & BSI<=0.05
  bright_frac  고반사 비식생·비수면 비율 → 항만 컨테이너/야적장 적재 proxy
  vis_texture  가시광 밝기의 공간 표준편차 → 야적장 밀도 proxy
  coverage     구름 제거 후 1회 이상 관측된 AOI 픽셀 비율 (신뢰도)

임계값은 초기 휴리스틱이다. 정밀 분할은 notebooks/02_samgeo_colab.ipynb (GPU).
"""
from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd
from rasterio.features import geometry_mask
from shapely.geometry import mapping
from shapely.ops import transform as shp_transform

log = logging.getLogger(__name__)

STAC_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
BANDS = ["blue", "green", "red", "nir", "swir16", "scl"]
# SCL: 4 식생, 5 나지, 6 수면, 7 미분류 만 유효. (구름·그림자·눈·포화 제외)
VALID_SCL = (4, 5, 6, 7)
RESOLUTION = 20  # m. swir16 원해상도.
MAX_SCENES = 8   # MGRS 타일별·월별 구름 적은 순 상위 N장 (궤도 중첩 지역은 월 20장 이상 → 속도)


def month_range(start: str, end: str) -> list[pd.Period]:
    return list(pd.period_range(start, end, freq="M"))


def search_items(bbox, start: date, end: date, max_cloud: float = 60.0):
    from pystac_client import Client

    client = Client.open(STAC_URL)
    search = client.search(collections=[COLLECTION], bbox=list(bbox),
                           datetime=f"{start.isoformat()}/{end.isoformat()}",
                           query={"eo:cloud_cover": {"lt": max_cloud}})
    return cap_per_tile(list(search.items()), MAX_SCENES)


def cap_per_tile(items, n: int):
    """타일별로 구름 적은 순 n장. 전체에서 n장만 고르면 한 타일만 뽑혀 AOI 일부가 비는 문제 방지."""
    by_tile: dict[str, list] = {}
    for it in items:
        tile = it.properties.get("grid:code") or it.properties.get("s2:mgrs_tile") or it.id.split("_")[1]
        by_tile.setdefault(tile, []).append(it)
    out = []
    for group in by_tile.values():
        out += sorted(group, key=lambda it: it.properties.get("eo:cloud_cover", 100))[:n]
    return out


def _scale_offset(item, asset: str) -> tuple[float, float]:
    rb = item.assets[asset].extra_fields.get("raster:bands") or [{}]
    return float(rb[0].get("scale", 1e-4)), float(rb[0].get("offset", 0.0))


def _aoi_mask(aoi, geobox) -> np.ndarray:
    """AOI 내부 True 마스크 (geobox 격자)."""
    from pyproj import Transformer

    tr = Transformer.from_crs("EPSG:4326", str(geobox.crs), always_xy=True)
    geom = shp_transform(tr.transform, aoi)
    return geometry_mask([mapping(geom)], out_shape=geobox.shape,
                         transform=geobox.affine, invert=True)


def compute_indices(refl: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    b, g, r, n, s = (refl[k] for k in ("blue", "green", "red", "nir", "swir16"))
    eps = 1e-6
    ndvi = (n - r) / (n + r + eps)
    ndbi = (s - n) / (s + n + eps)
    bsi = ((s + r) - (n + b)) / ((s + r) + (n + b) + eps)
    ndwi = (g - n) / (g + n + eps)
    vis = (r + g + b) / 3.0
    return {"ndvi": ndvi, "ndbi": ndbi, "bsi": bsi, "ndwi": ndwi, "vis": vis}


def summarize(ix: dict[str, np.ndarray], aoi_mask: np.ndarray) -> dict[str, float]:
    valid = aoi_mask & np.isfinite(ix["ndvi"])
    n_aoi = int(aoi_mask.sum())
    n = int(valid.sum())
    out = {"coverage": n / n_aoi if n_aoi else 0.0, "n_pixels": n}
    if n == 0:
        return out | {k: np.nan for k in ("ndvi_mean", "ndbi_mean", "bsi_mean", "bare_frac",
                                          "built_frac", "bright_frac", "vis_texture")}
    v = {k: a[valid] for k, a in ix.items()}
    land = v["ndwi"] < 0.0
    bare = (v["bsi"] > 0.05) & (v["ndvi"] < 0.2)
    built = (v["ndbi"] > 0.0) & (v["ndvi"] < 0.2) & ~bare
    bright = (v["vis"] > 0.15) & (v["ndvi"] < 0.2) & land
    return out | {
        "ndvi_mean": float(v["ndvi"].mean()),
        "ndbi_mean": float(v["ndbi"].mean()),
        "bsi_mean": float(v["bsi"].mean()),
        "bare_frac": float(bare.mean()),
        "built_frac": float(built.mean()),
        "bright_frac": float(bright.mean()),
        "vis_texture": float(v["vis"][land].std()) if land.any() else np.nan,
    }


def monthly_composite(items, aoi, resolution: int = RESOLUTION):
    """한 달치 items → (중앙값 반사도 dict, AOI 마스크). items 없으면 None."""
    import odc.stac

    if not items:
        return None
    ds = odc.stac.load(items, bands=BANDS, bbox=aoi.bounds, resolution=resolution,
                       groupby="solar_day", chunks=None)
    # 날짜별 scale/offset (processing baseline 04.00 이후 offset=-0.1)
    by_day = {}
    for it in items:
        by_day.setdefault(it.datetime.date(), it)
    stack = {k: [] for k in BANDS if k != "scl"}
    for t in range(ds.sizes["time"]):
        day = pd.Timestamp(ds.time.values[t]).date()
        item = by_day.get(day) or items[0]
        scl = ds["scl"].isel(time=t).values
        ok = np.isin(scl, VALID_SCL)
        for k in stack:
            dn = ds[k].isel(time=t).values.astype("float32")
            scale, offset = _scale_offset(item, k)
            # 음수 반사도(그림자·offset 적용분)는 지수 분모를 0 근처로 만들어 값이 폭주하므로 클리핑
            refl = np.clip(dn * scale + offset, 1e-4, 1.5)
            refl[(dn == 0) | ~ok] = np.nan
            stack[k].append(refl)
    with np.errstate(all="ignore"):
        med = {k: np.nanmedian(np.stack(v), axis=0) for k, v in stack.items()}
    mask = _aoi_mask(aoi, ds.odc.geobox)
    return med, mask


def export_rgb(site, month: str, path, resolution: int = 10, max_cloud: float = 30.0):
    """월간 true-color 중앙값 합성 GeoTIFF(uint8, 3밴드) 저장. SAM-Geo 입력용."""
    import odc.stac
    import rasterio

    p = pd.Period(month, freq="M")
    items = search_items(site.bbox, p.start_time.date(), p.end_time.date(), max_cloud)
    if not items:
        raise RuntimeError(f"{site.key} {month}: 장면 없음 (max_cloud={max_cloud})")
    ds = odc.stac.load(items, bands=["red", "green", "blue", "scl"], bbox=site.bbox,
                       resolution=resolution, groupby="solar_day", chunks=None)
    ok = ds["scl"].isin(list(VALID_SCL))
    rgb = []
    for b in ("red", "green", "blue"):
        scale, offset = _scale_offset(items[0], b)
        refl_all = (ds[b].astype("float32") * scale + offset).where(ds[b] > 0)
        clear = refl_all.where(ok).median("time")
        # 모든 장면에서 구름으로 판정된 픽셀은 마스크 없는 중앙값으로 채움 (검은 구멍 방지)
        rgb.append(clear.fillna(refl_all.median("time")).values)
    arr = np.stack(rgb)
    # 2~98 퍼센타일 스트레치 → uint8
    lo, hi = np.nanpercentile(arr, 2), np.nanpercentile(arr, 98)
    out = np.nan_to_num(np.clip((arr - lo) / (hi - lo) * 255, 0, 255)).astype("uint8")
    gb = ds.odc.geobox
    with rasterio.open(path, "w", driver="GTiff", width=gb.shape[1], height=gb.shape[0],
                       count=3, dtype="uint8", crs=str(gb.crs), transform=gb.affine) as dst:
        dst.write(out)
    return path


def site_monthly_metrics(site, aoi, start: str, end: str, max_cloud: float = 60.0) -> pd.DataFrame:
    rows = []
    for p in month_range(start, end):
        items = search_items(site.bbox, p.start_time.date(), p.end_time.date(), max_cloud)
        row = {"site": site.key, "month": str(p), "n_scenes": len(items)}
        try:
            comp = monthly_composite(items, aoi)
        except Exception as e:
            log.warning("%s %s 합성 실패: %s", site.key, p, e)
            comp = None
        if comp is None:
            row |= {"coverage": 0.0}
        else:
            med, mask = comp
            row |= summarize(compute_indices(med), mask)
        log.info("S2 %s %s scenes=%d coverage=%.2f", site.key, p, len(items),
                 row.get("coverage", 0))
        rows.append(row)
    return pd.DataFrame(rows)
