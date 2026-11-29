"""metrics.csv → 단일 HTML 대시보드 (Plotly CDN)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

LABELS = {
    "activity_index": "종합 활동지수 (z)",
    "bare_frac": "나지 비율 (공사 proxy)",
    "built_frac": "시가화 비율",
    "bright_frac": "고반사 야적 비율 (항만 proxy)",
    "vis_texture": "야적장 텍스처",
    "ntl_mean": "야간조도 평균 (nW/cm²/sr)",
    "coverage": "관측 커버리지",
}

TEMPLATE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Real Economic Activity Tracker</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/plotly.js/2.35.2/plotly.min.js"></script>
<style>
:root{--bg:#fafaf9;--fg:#1c1917;--mut:#78716c;--card:#fff;--line:#e7e5e4;--up:#15803d;--dn:#b91c1c}
@media (prefers-color-scheme:dark){:root{--bg:#1c1917;--fg:#f5f5f4;--mut:#a8a29e;--card:#292524;--line:#44403c;--up:#4ade80;--dn:#f87171}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px}
h1{font-size:22px;margin:0 0 4px}.mut{color:var(--mut);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;margin:20px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.card b{font-size:26px;font-variant-numeric:tabular-nums}.up{color:var(--up)}.dn{color:var(--dn)}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin:14px 0}
section h2{font-size:16px;margin:0 0 8px}.chart{height:300px}
</style></head><body><main>
<h1>Real Economic Activity Tracker</h1>
<div class="mut">Sentinel-2 L2A · NASA Black Marble VNP46A3 · OpenStreetMap — 생성 __GENERATED__ · 최신 월 __LATEST__</div>
<div class="grid" id="cards"></div>
<div id="sites"></div>
<p class="mut">활동지수 = 사이트 유형별 핵심 지표(3개월 이동중앙값)의 z-score 평균. 구름 커버리지 50% 미만인 달은 제외. 지표 정의는 README 참조.</p>
</main><script>
const DATA=__DATA__, SITES=__SITES__, LABELS=__LABELS__;
const dark=matchMedia('(prefers-color-scheme: dark)').matches;
const fg=dark?'#f5f5f4':'#1c1917', grid=dark?'#44403c':'#e7e5e4';
const layout=(t)=>({title:{text:t,font:{size:13,color:fg}},margin:{l:48,r:16,t:32,b:32},paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{color:fg},xaxis:{gridcolor:grid},yaxis:{gridcolor:grid},showlegend:false});
const cards=document.getElementById('cards'), wrap=document.getElementById('sites');
for(const [key,s] of Object.entries(SITES)){
  const rows=DATA.filter(r=>r.site===key);
  const idx=rows.filter(r=>r.activity_index!=null);
  const last=idx[idx.length-1], prev=idx[idx.length-2];
  const d=last&&prev?last.activity_index-prev.activity_index:null;
  cards.insertAdjacentHTML('beforeend',`<div class="card"><div class="mut">${s.name} · ${s.type}</div><b>${last?last.activity_index.toFixed(2):'–'}</b> <span class="${d>=0?'up':'dn'}">${d==null?'':(d>=0?'▲':'▼')+Math.abs(d).toFixed(2)}</span><div class="mut">${last?last.month:''} 기준 · AOI ${s.aoi_source}</div></div>`);
  const sec=document.createElement('section');
  sec.innerHTML=`<h2>${s.name}</h2><div class="chart" id="a_${key}"></div><div class="chart" id="b_${key}"></div>`;
  wrap.appendChild(sec);
  const x=rows.map(r=>r.month);
  Plotly.newPlot('a_'+key,[{x,y:rows.map(r=>r.activity_index),type:'scatter',mode:'lines+markers',line:{color:'#2563eb'}}],layout(LABELS.activity_index),{displayModeBar:false,responsive:true});
  const comps=s.components.filter(c=>rows.some(r=>r[c]!=null));
  const colors=['#d97706','#0891b2','#7c3aed'];
  Plotly.newPlot('b_'+key,comps.map((c,i)=>({x,y:rows.map(r=>r[c]),name:LABELS[c]||c,type:'scatter',mode:'lines',line:{color:colors[i%3]},yaxis:c==='ntl_mean'?'y2':'y'})),
    Object.assign(layout('구성 지표'),{showlegend:true,legend:{orientation:'h',y:-0.2},yaxis2:{overlaying:'y',side:'right',showgrid:false}}),{displayModeBar:false,responsive:true});
}
</script></body></html>"""


def render(metrics: pd.DataFrame, sites: dict, aoi_sources: dict, components: dict,
           out: Path) -> Path:
    df = metrics.replace({np.nan: None})
    cols = ["site", "month", "activity_index", "coverage"] + sorted(
        {c for comp in components.values() for c in comp})
    records = df[[c for c in cols if c in df]].to_dict("records")
    site_meta = {k: {"name": s.name, "type": s.type, "aoi_source": aoi_sources.get(k, "bbox"),
                     "components": list(components.get(s.type, {}).keys())}
                 for k, s in sites.items()}
    latest = metrics.dropna(subset=["activity_index"])["month"].max() if len(metrics) else "-"
    html = (TEMPLATE.replace("__DATA__", json.dumps(records, ensure_ascii=False))
            .replace("__SITES__", json.dumps(site_meta, ensure_ascii=False))
            .replace("__LABELS__", json.dumps(LABELS, ensure_ascii=False))
            .replace("__GENERATED__", pd.Timestamp.now().strftime("%Y-%m-%d"))
            .replace("__LATEST__", str(latest)))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
