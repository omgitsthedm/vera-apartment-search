#!/usr/bin/env python3
"""Vendor the boundaries of the New Jersey towns that face Manhattan.

VERA's public coverage is the five boroughs plus the Hudson waterfront towns
across from Manhattan (David, 2026-11-27). NYC's NTA polygons stop at the
river, so those towns need their own geometry: it is what admits a Craigslist
"New Jersey" posting into the net, names its town, and keeps everything else
in North Jersey out.

Source: NJ Office of GIS, "Municipal Boundaries of NJ" (public, keyless
ArcGIS feature service). Simplified to ~22 m, the same tolerance the NTA
file uses. Output: config/geo/nj_shore_towns.json, points as [lat, lon].

Run by hand when boundaries change (they almost never do):
    python3 scripts/build_nj_shore_polygons.py
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SERVICE = (
    "https://services2.arcgis.com/XVOqAjTOJ5P6ngMu/arcgis/rest/services/"
    "NJ_Municipalities_3857/FeatureServer/0/query"
)
# South to north along the river. The service's NAME carries the municipal
# type for some ("Fort Lee Borough"); the public name does not.
TOWNS = {
    "Jersey City": "Jersey City",
    "Hoboken": "Hoboken",
    "Weehawken Township": "Weehawken",
    "Union City": "Union City",
    "West New York": "West New York",
    "Guttenberg": "Guttenberg",
    "North Bergen Township": "North Bergen",
    "Edgewater Borough": "Edgewater",
    "Fort Lee Borough": "Fort Lee",
}
OUT = Path(__file__).resolve().parent.parent / "config" / "geo" / "nj_shore_towns.json"


def fetch() -> list[dict]:
    names = ", ".join("'" + n.replace("'", "''") + "'" for n in TOWNS)
    params = {
        "where": f"COUNTY IN ('HUDSON','BERGEN') AND NAME IN ({names})",
        "outFields": "NAME,COUNTY",
        "outSR": "4326",
        "geometryPrecision": "5",
        "maxAllowableOffset": "0.0002",
        "f": "json",
    }
    url = SERVICE + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "VERA-ApartmentSearch/2.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.load(response)
    if "error" in payload:
        raise SystemExit(f"boundary service error: {payload['error']}")
    return payload.get("features") or []


def main() -> int:
    features = fetch()
    towns = []
    for feature in features:
        name = TOWNS.get(str(feature["attributes"].get("NAME")))
        rings = feature.get("geometry", {}).get("rings") or []
        if not name or not rings:
            continue
        # ArcGIS rings are [lon, lat]; the NTA file and nta_lookup use [lat, lon].
        towns.append({
            "n": name,
            "county": str(feature["attributes"].get("COUNTY") or "").title(),
            "r": [[[round(p[1], 5), round(p[0], 5)] for p in ring] for ring in rings],
        })
    missing = sorted(set(TOWNS.values()) - {t["n"] for t in towns})
    if missing:
        print(f"missing towns: {missing}", file=sys.stderr)
        return 1
    order = list(TOWNS.values())
    towns.sort(key=lambda t: order.index(t["n"]))
    OUT.write_text(json.dumps({
        "source": "NJ Office of GIS, Municipal Boundaries of NJ (NJ_Municipalities_3857)",
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "towns": towns,
    }, separators=(",", ":")) + "\n")
    points = sum(len(ring) for town in towns for ring in town["r"])
    print(f"wrote {OUT.name}: {len(towns)} towns, {points} points, {OUT.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
