"""NASA Black Marble VNP46A3 (월간 야간조도) AOI 집계.

데이터: LAADS DAAC, collection 5200, 15 arc-sec(약 500m), 10°x10° 타일(h,v)
인증:   NASA Earthdata 토큰 → 환경변수 EARTHDATA_TOKEN (urs.earthdata.nasa.gov 에서 발급)
지표:
  ntl_mean   AOI 평균 복사휘도 (nW/cm²/sr), 눈 제거 근천정 합성값
  ntl_sum    AOI 합계 (≈ 총 조명량, 픽셀 수 × 평균)
  ntl_valid  유효 픽셀 비율
"""
from __future__ import annotations

import io
import logging
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd
import requests

log = logging.getLogger(__name__)

LAADS = "https://ladsweb.modaps.eosdis.nasa.gov"
PRODUCT_PATH = "allData/5200/VNP46A3"
DATASET = "HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/NearNadir_Composite_Snow_Free"
TILE_PX = 2400
PX_DEG = 10.0 / TILE_PX
FILL = 65535
SCALE = 0.1


def tile_of(lon: float, lat: float) -> tuple[int, int]:
    return int(math.floor((lon + 180) / 10)), int(math.floor((90 - lat) / 10))


def tiles_for_bbox(bbox) -> list[tuple[int, int]]:
    min_lon, min_lat, max_lon, max_lat = bbox
    h0, v0 = tile_of(min_lon, max_lat)
    h1, v1 = tile_of(max_lon - 1e-9, min_lat + 1e-9)
    return [(h, v) for h in range(h0, h1 + 1) for v in range(v0, v1 + 1)]


def pixel_window(bbox, h: int, v: int) -> tuple[int, int, int, int] | None:
    """타일(h,v) 안에서 bbox 가 차지하는 (row0, row1, col0, col1). 겹침 없으면 None."""
    min_lon, min_lat, max_lon, max_lat = bbox
    west, north = h * 10 - 180, 90 - v * 10
    c0 = max(0, int(math.floor((min_lon - west) / PX_DEG)))
    c1 = min(TILE_PX, int(math.ceil((max_lon - west) / PX_DEG)))
    r0 = max(0, int(math.floor((north - max_lat) / PX_DEG)))
    r1 = min(TILE_PX, int(math.ceil((north - min_lat) / PX_DEG)))
    if c0 >= c1 or r0 >= r1:
        return None
    return r0, r1, c0, c1


def _session(token: str | None) -> requests.Session:
    s = requests.Session()
    if token:
        s.headers["Authorization"] = f"Bearer {token}"
    return s


def find_file(session, period: pd.Period, h: int, v: int) -> str | None:
    doy = period.start_time.dayofyear
    url = f"{LAADS}/api/v2/content/details/{PRODUCT_PATH}/{period.year}/{doy:03d}"
    r = session.get(url, timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    tag = f".h{h:02d}v{v:02d}."
    for f in r.json().get("content", []):
        if tag in f["name"] and f["name"].endswith(".h5"):
            return f["downloadsLink"]
    return None


def read_window(h5_bytes: bytes, window) -> np.ndarray:
    import h5py

    r0, r1, c0, c1 = window
    with h5py.File(io.BytesIO(h5_bytes), "r") as f:
        raw = f[DATASET][r0:r1, c0:c1].astype("float64")
    raw[raw == FILL] = np.nan
    return raw * SCALE


def summarize(arr: np.ndarray) -> dict[str, float]:
    valid = np.isfinite(arr)
    if not valid.any():
        return {"ntl_mean": np.nan, "ntl_sum": np.nan, "ntl_valid": 0.0}
    return {"ntl_mean": float(np.nanmean(arr)), "ntl_sum": float(np.nansum(arr)),
            "ntl_valid": float(valid.mean())}


def site_monthly_ntl(site, start: str, end: str, cache_dir: Path | None = None,
                     token: str | None = None) -> pd.DataFrame:
    token = token or os.environ.get("EARTHDATA_TOKEN")
    if not token:
        log.warning("EARTHDATA_TOKEN 없음: Black Marble 단계 건너뜀")
        return pd.DataFrame(columns=["site", "month", "ntl_mean", "ntl_sum", "ntl_valid"])
    sess = _session(token)
    rows = []
    for p in pd.period_range(start, end, freq="M"):
        parts = []
        for h, v in tiles_for_bbox(site.bbox):
            win = pixel_window(site.bbox, h, v)
            if win is None:
                continue
            link = find_file(sess, p, h, v)
            if not link:
                continue
            cache = Path(cache_dir) / Path(link).name if cache_dir else None
            if cache and cache.exists():
                data = cache.read_bytes()
            else:
                resp = sess.get(link, timeout=300)
                resp.raise_for_status()
                if resp.content[:4] != b"\x89HDF":
                    raise RuntimeError("HDF5가 아닌 응답: 토큰이 유효한지 확인하세요")
                data = resp.content
                if cache:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_bytes(data)
            parts.append(read_window(data, win).ravel())
        arr = np.concatenate(parts) if parts else np.array([np.nan])
        rows.append({"site": site.key, "month": str(p)} | summarize(arr))
        log.info("NTL %s %s mean=%.2f", site.key, p, rows[-1]["ntl_mean"])
    return pd.DataFrame(rows)
