"""월간 원천 지표 결합 → 변화율·종합 활동지수."""
from __future__ import annotations

import numpy as np
import pandas as pd

# 사이트 유형별 핵심 지표 (활동지수 구성요소). 부호 +1 = 값이 클수록 활동 증가.
COMPONENTS = {
    "port": {"bright_frac": 1, "vis_texture": 1, "ntl_mean": 1},
    "industrial": {"built_frac": 1, "ntl_mean": 1, "bright_frac": 1},
    "construction": {"bare_frac": 1, "built_frac": 1, "ntl_mean": 1},
}
MIN_COVERAGE = 0.5  # 구름 제거 후 AOI 관측 비율이 이보다 낮은 달은 지표에서 제외


def combine(s2: pd.DataFrame, ntl: pd.DataFrame | None) -> pd.DataFrame:
    df = s2.copy()
    if ntl is not None and not ntl.empty:
        df = df.merge(ntl, on=["site", "month"], how="outer")
    return df.sort_values(["site", "month"]).reset_index(drop=True)


def add_derived(df: pd.DataFrame, site_types: dict[str, str]) -> pd.DataFrame:
    out = []
    for site, g in df.groupby("site", sort=False):
        g = g.sort_values("month").copy()
        low = g.get("coverage", pd.Series(1.0, index=g.index)).fillna(0) < MIN_COVERAGE
        s2_cols = [c for c in ("ndvi_mean", "ndbi_mean", "bsi_mean", "bare_frac", "built_frac",
                               "bright_frac", "vis_texture") if c in g]
        g.loc[low, s2_cols] = np.nan
        g["low_coverage"] = low
        comps = COMPONENTS.get(site_types.get(site, "industrial"), COMPONENTS["industrial"])
        zs = []
        for col, sign in comps.items():
            if col not in g or g[col].notna().sum() < 3:
                continue
            # 계절 보정: 태양고도·그림자 때문에 같은 땅도 겨울/여름 값이 크게 다름
            # → 같은 달(1~12월) 다년 평균을 뺀 이상치(anomaly)로 비교
            moy = g["month"].str[5:7]
            anom = g[col] - g.groupby(moy)[col].transform("mean")
            g[f"{col}_anom"] = anom
            # 3개월 이동중앙값으로 구름 잔여 노이즈 완화 후 z-score
            sm = anom.rolling(3, min_periods=1, center=True).median()
            z = (sm - sm.mean()) / (sm.std(ddof=0) or np.nan)
            g[f"z_{col}"] = sign * z
            zs.append(f"z_{col}")
            g[f"{col}_yoy"] = g[col] / g[col].shift(12) - 1
        g["activity_index"] = g[zs].mean(axis=1) if zs else np.nan
        out.append(g)
    return pd.concat(out, ignore_index=True) if out else df
