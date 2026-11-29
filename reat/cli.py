"""월간 배치 실행.

  python -m reat run --start 2023-01 --end 2026-10            # 전체 사이트
  python -m reat run --sites busan_newport --start 2025-01
  python -m reat dashboard                                     # 저장된 metrics.csv로 HTML만 재생성
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd

from . import blackmarble, dashboard, metrics, osm, sentinel2
from .sites import DEFAULT_CONFIG, load_sites

log = logging.getLogger("reat")


def _cached_months(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"month": str}) if path.exists() else pd.DataFrame()


def run(args) -> None:
    sites = load_sites(args.config)
    keys = list(sites) if args.sites == ["all"] else args.sites
    data = Path(args.data)
    raw = data / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    end = args.end or (pd.Timestamp.now() - pd.offsets.MonthBegin(1)).strftime("%Y-%m")
    aoi_sources = {}
    for k in keys:
        site = sites[k]
        aoi, src = osm.fetch_aoi(site, cache_dir=raw)
        aoi_sources[k] = src
        log.info("%s AOI=%s (%.4f deg²)", k, src, aoi.area)

        s2_path = raw / f"{k}_s2.csv"
        old = _cached_months(s2_path)
        done = set(old["month"]) if not old.empty and not args.refresh else set()
        todo = [str(p) for p in sentinel2.month_range(args.start, end) if str(p) not in done]
        if todo:
            new = pd.concat([sentinel2.site_monthly_metrics(site, aoi, m, m) for m in todo])
            old = pd.concat([old[~old["month"].isin(todo)] if not old.empty else old, new])
            old.sort_values("month").to_csv(s2_path, index=False)

        ntl_path = raw / f"{k}_ntl.csv"
        nold = _cached_months(ntl_path)
        ndone = set(nold["month"]) if not nold.empty and not args.refresh else set()
        ntodo = [str(p) for p in sentinel2.month_range(args.start, end) if str(p) not in ndone]
        if ntodo:
            parts = [blackmarble.site_monthly_ntl(site, m, m, cache_dir=raw / "h5") for m in ntodo]
            nnew = pd.concat(parts) if parts else pd.DataFrame()
            if not nnew.empty:
                nold = pd.concat([nold, nnew]).drop_duplicates(["site", "month"], keep="last")
                nold.sort_values("month").to_csv(ntl_path, index=False)

    src_path = data / "aoi_sources.csv"
    merged = (pd.read_csv(src_path).set_index("site")["source"].to_dict()
              if src_path.exists() else {})
    merged.update(aoi_sources)  # 사이트별 개별 실행 시 다른 사이트 기록 보존
    src_path.write_text("site,source\n" + "".join(f"{k},{v}\n" for k, v in merged.items()))
    build_outputs(args, sites)


def build_outputs(args, sites) -> None:
    data = Path(args.data)
    raw = data / "raw"
    frames = []
    for k in sites:
        s2 = _cached_months(raw / f"{k}_s2.csv")
        if s2.empty:
            continue
        ntl = _cached_months(raw / f"{k}_ntl.csv")
        frames.append(metrics.combine(s2, ntl))
    if not frames:
        raise SystemExit("수집된 데이터가 없습니다. 먼저 `python -m reat run` 실행")
    df = metrics.add_derived(pd.concat(frames, ignore_index=True),
                             {k: s.type for k, s in sites.items()})
    df.to_csv(data / "metrics.csv", index=False)
    src_path = data / "aoi_sources.csv"
    aoi_sources = (pd.read_csv(src_path).set_index("site")["source"].to_dict()
                   if src_path.exists() else {})
    present = {k: s for k, s in sites.items() if k in set(df["site"])}
    out = dashboard.render(df, present, aoi_sources, metrics.COMPONENTS, Path(args.out))
    log.info("저장: %s, %s", data / "metrics.csv", out)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="reat")
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    p.add_argument("--data", default="data")
    p.add_argument("--out", default="docs/index.html")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="수집 + 지표 + 대시보드")
    r.add_argument("--sites", nargs="+", default=["all"])
    r.add_argument("--start", default="2023-01")
    r.add_argument("--end", default=None, help="기본: 지난달")
    r.add_argument("--refresh", action="store_true", help="캐시 무시하고 재계산")
    sub.add_parser("dashboard", help="저장된 데이터로 대시보드만 재생성")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("rasterio", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if args.cmd == "run":
        run(args)
    else:
        build_outputs(args, load_sites(args.config))


if __name__ == "__main__":
    main()
