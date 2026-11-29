"""OpenStreetMap(Overpass)에서 산업단지·항만·물류센터 폴리곤을 가져와 AOI를 만든다."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import requests
from shapely.geometry import MultiPolygon, Polygon, box, mapping, shape
from shapely.ops import unary_union

log = logging.getLogger(__name__)

# 공용 서버는 과부하(502)·클라우드 IP 차단이 잦아 미러를 순서대로 시도
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
HEADERS = {"User-Agent": "reat-research/0.1"}

# 사이트 유형별로 가져올 OSM 태그
TAG_FILTERS = {
    "port": ['landuse="port"', 'landuse="industrial"', 'industrial="port"',
             'harbour="yes"', 'building="warehouse"'],
    "industrial": ['landuse="industrial"', 'industrial', 'man_made="works"'],
    "construction": ['landuse="construction"', 'landuse="industrial"',
                     'landuse="brownfield"', 'man_made="works"'],
}


def build_query(bbox: tuple[float, float, float, float], site_type: str) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    b = f"({min_lat},{min_lon},{max_lat},{max_lon})"
    parts = []
    for tag in TAG_FILTERS.get(site_type, TAG_FILTERS["industrial"]):
        parts.append(f"way[{tag}]{b};")
        parts.append(f"relation[{tag}]{b};")
    return f"[out:json][timeout:60];({''.join(parts)});out geom;"


def _element_to_polygon(el: dict):
    if el["type"] == "way" and "geometry" in el:
        coords = [(p["lon"], p["lat"]) for p in el["geometry"]]
        if len(coords) >= 4 and coords[0] == coords[-1]:
            return Polygon(coords)
    if el["type"] == "relation":
        polys = []
        for m in el.get("members", []):
            if m.get("role") == "outer" and "geometry" in m:
                coords = [(p["lon"], p["lat"]) for p in m["geometry"]]
                if len(coords) >= 4 and coords[0] == coords[-1]:
                    polys.append(Polygon(coords))
        if polys:
            return unary_union(polys)
    return None


def parse_overpass(data: dict, bbox) -> MultiPolygon | Polygon | None:
    polys = [p for p in (_element_to_polygon(e) for e in data.get("elements", []))
             if p is not None and p.is_valid and not p.is_empty]
    if not polys:
        return None
    return unary_union(polys).intersection(box(*bbox))


def query_overpass(query: str, timeout: int = 90) -> dict | None:
    for url in OVERPASS_URLS:
        try:
            r = requests.post(url, data={"data": query}, timeout=timeout, headers=HEADERS)
            if r.ok and r.text.lstrip().startswith("{"):
                return r.json()
            log.warning("Overpass %s → HTTP %s", url, r.status_code)
        except Exception as e:
            log.warning("Overpass %s → %s", url, e)
    return None


def zones_geometry(site):
    """설정 파일의 고정 구역 폴리곤 합집합."""
    return unary_union([Polygon(z["polygon"]) for z in site.zones])


def fetch_aoi(site, cache_dir: Path | None = None, timeout: int = 90):
    """사이트 AOI(shapely geometry)와 출처('osm'|'bbox')를 반환.

    결과는 cache_dir/<site>.geojson 에 캐시한다. Overpass 실패 시 bbox 사용.
    """
    bbox_geom = box(*site.bbox)
    if site.zones:
        return zones_geometry(site), "zones"
    if not site.osm:
        return bbox_geom, "bbox"
    cache = Path(cache_dir) / f"{site.key}_aoi.geojson" if cache_dir else None
    if cache and cache.exists():
        gj = json.loads(cache.read_text())
        return shape(gj["geometry"]), gj["properties"]["source"]
    data = query_overpass(build_query(site.bbox, site.type), timeout)
    if data is None:
        log.warning("Overpass 전 미러 실패(%s): bbox를 AOI로 사용", site.key)
        return bbox_geom, "bbox"
    geom = parse_overpass(data, site.bbox)
    if geom is None or geom.is_empty or geom.area < 0.02 * bbox_geom.area:
        log.warning("OSM 폴리곤이 없거나 너무 작음(%s): bbox 사용", site.key)
        return bbox_geom, "bbox"
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"type": "Feature", "geometry": mapping(geom),
                                     "properties": {"source": "osm", "site": site.key}}))
    return geom, "osm"
