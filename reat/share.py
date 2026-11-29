"""X(트위터) 공유용 이미지 생성.

  python -m reat.share chart                     # 4개 사이트 활동지수 2x2 (1600x900)
  python -m reat.share beforeafter taylor_tx 2023-10 2026-10   # 위성 비포/애프터

모바일 타임라인에서 읽히도록 16:9, 큰 글씨, 사이트당 메시지 1개.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .sites import load_sites

OUT = Path("docs/share")
FONT_CANDIDATES = ["Noto Sans CJK KR", "NanumGothic", "Malgun Gothic", "AppleGothic"]
METRIC_LABEL = {"port": "야적 밀도", "industrial": "가동 지표", "construction": "공사·가동 지표"}


def _setup_font():
    from matplotlib import font_manager

    names = {f.name for f in font_manager.fontManager.ttflist}
    for n in FONT_CANDIDATES:
        if n in names:
            plt.rcParams["font.family"] = n
            break
    plt.rcParams["axes.unicode_minus"] = False


def chart(metrics_csv: str = "data/metrics.csv", out: Path = OUT / "activity_2x2.png") -> Path:
    _setup_font()
    df = pd.read_csv(metrics_csv, dtype={"month": str})
    sites = load_sites()
    keys = [k for k in sites if k in set(df["site"])]
    fig, axes = plt.subplots(2, 2, figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor("white")
    for ax, k in zip(axes.flat, keys):
        g = df[df["site"] == k].sort_values("month")
        x = pd.PeriodIndex(g["month"], freq="M").to_timestamp()
        y = g["activity_index"]
        ax.plot(x, y, color="#cbd5e1", lw=1.5)
        ax.plot(x, y.rolling(3, min_periods=2, center=True).mean(), color="#2563eb", lw=3)
        valid = g.dropna(subset=["activity_index"])
        if len(valid) >= 13:
            last, yago = valid.iloc[-1], valid.iloc[-13] if len(valid) > 13 else valid.iloc[0]
            delta = last["activity_index"] - yago["activity_index"]
            col = "#15803d" if delta >= 0 else "#b91c1c"
            ax.text(0.98, 0.92, f"{'▲' if delta >= 0 else '▼'} {abs(delta):.2f}σ (1년)",
                    transform=ax.transAxes, ha="right", fontsize=18, color=col, weight="bold")
        ax.axhline(0, color="#94a3b8", lw=0.8, ls="--")
        ax.set_title(f"{sites[k].name}", loc="left", fontsize=20, weight="bold")
        ax.text(0.0, 1.0, METRIC_LABEL.get(sites[k].type, ""), transform=ax.transAxes,
                fontsize=13, color="#64748b", va="bottom", ha="left",
                bbox=dict(boxstyle="square,pad=0", fc="none", ec="none"))
        ax.tick_params(labelsize=13)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.suptitle("위성으로 본 산업 현장 활동지수", fontsize=26, weight="bold", x=0.02, ha="left")
    fig.text(0.02, 0.01, "Sentinel-2 L2A 월간 합성 · 고정 구역 내 분광지표 z-score · 굵은 선=3개월 평균",
             fontsize=12, color="#64748b")
    fig.tight_layout(rect=(0, 0.03, 1, 0.94))
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    plt.close(fig)
    return out


def before_after(site_key: str, m0: str, m1: str, out: Path | None = None) -> Path:
    import rasterio
    from pyproj import Transformer

    from .sentinel2 import export_rgb

    _setup_font()
    site = load_sites()[site_key]
    out = out or OUT / f"{site_key}_{m0}_{m1}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    tifs = [export_rgb(site, m, out.parent / f"_{site_key}_{m}.tif") for m in (m0, m1)]
    fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=100)
    for ax, t, m in zip(axes, tifs, (m0, m1)):
        with rasterio.open(t) as src:
            ax.imshow(src.read().transpose(1, 2, 0))
            tr = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            for z in site.zones:
                xs, ys = zip(*[~src.transform * tr.transform(lon, lat) for lon, lat in z["polygon"]])
                ax.plot(list(xs) + [xs[0]], list(ys) + [ys[0]], color="#facc15", lw=1.5)
        ax.set_title(m, fontsize=26, weight="bold")
        ax.axis("off")
        Path(t).unlink(missing_ok=True)
    fig.suptitle(site.name, fontsize=28, weight="bold", x=0.02, ha="left")
    fig.text(0.02, 0.02, "Sentinel-2 (ESA Copernicus) 월간 중앙값 합성 · 노란 선 = 분석 구역",
             fontsize=13, color="#64748b")
    fig.tight_layout(rect=(0, 0.04, 1, 0.93))
    fig.savefig(out)
    plt.close(fig)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(prog="reat.share")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("chart")
    b = sub.add_parser("beforeafter")
    b.add_argument("site")
    b.add_argument("m0")
    b.add_argument("m1")
    a = p.parse_args(argv)
    print(chart() if a.cmd == "chart" else before_after(a.site, a.m0, a.m1))


if __name__ == "__main__":
    main()
