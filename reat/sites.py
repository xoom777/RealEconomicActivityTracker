"""사이트 설정 로드."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "sites.toml"


@dataclass(frozen=True)
class Site:
    key: str
    name: str
    country: str
    type: str
    bbox: tuple[float, float, float, float]
    osm: bool = True
    zones: tuple = ()  # ({"key","name","polygon"}, ...)


def load_sites(path: Path | str = DEFAULT_CONFIG) -> dict[str, Site]:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    sites = {}
    for key, s in raw.get("sites", {}).items():
        bbox = tuple(float(v) for v in s["bbox"])
        if len(bbox) != 4 or bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
            raise ValueError(f"{key}: bbox must be [min_lon, min_lat, max_lon, max_lat]")
        sites[key] = Site(key=key, name=s["name"], country=s["country"], type=s["type"],
                          bbox=bbox, osm=bool(s.get("osm", True)),
                          zones=tuple(s.get("zones", [])))
    return sites
