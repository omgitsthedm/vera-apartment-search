#!/usr/bin/env python3
"""Vendor the rail stations of the New Jersey towns that face Manhattan.

A listing's "nearest station" is measured in a straight line, and a straight
line does not see the Hudson. An apartment by Hoboken Terminal is 2.1 km from
Houston St on the 1 train, so the MTA's station list would promise it a 35
minute walk to a train it cannot walk to. New Jersey listings therefore get
New Jersey's own stations: PATH, and the Hudson-Bergen Light Rail.

Sources (both public and keyless):
  - PATH: the Port Authority's GTFS feed, as published for it by Trillium.
  - Hudson-Bergen Light Rail: NJ TRANSIT's own GIS layer, "Light Rail
    Stations of NJ Transit" (line code HB).

Only stations inside the nine covered towns are kept, by the same boundaries
that admit a listing (config/geo/nj_shore_towns.json). That drops Bayonne,
Harrison, Newark and PATH's Manhattan stations without a list to maintain.

Output: config/geo/nj_shore_stations.json

Run by hand when a station opens or closes (rare):
    python3 scripts/build_nj_shore_stations.py
"""
from __future__ import annotations

import csv
import io
import json
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.nta_lookup import jersey_town_at  # noqa: E402

PATH_GTFS = "http://data.trilliumtransit.com/gtfs/path-nj-us/path-nj-us.zip"
LIGHT_RAIL = (
    "https://services6.arcgis.com/M0t0HPE53pFK525U/arcgis/rest/services/"
    "NJTransit_Light_Rail_Stations/FeatureServer/0/query"
)
HEADERS = {"User-Agent": "VERA-ApartmentSearch/2.0"}
OUT = ROOT / "config" / "geo" / "nj_shore_stations.json"

# NJ TRANSIT's GIS layer abbreviates and, in one case, misspells. These are
# the names on its own rider-facing station pages.
LIGHT_RAIL_NAMES = {
    "Harismus Cove": "Harsimus Cove",
    "9th Street/Congress St": "9th Street-Congress Street",
    "Exchange Pl.": "Exchange Place",
    "Essex St.": "Essex Street",
    "Marin Blvd.": "Marin Boulevard",
    "Jersey Ave.": "Jersey Avenue",
    "Garfield Ave.": "Garfield Avenue",
    "Martin Luther King Dr.": "Martin Luther King Drive",
    "West Side Ave.": "West Side Avenue",
    "Richard St.": "Richard Street",
    "Danforth Ave": "Danforth Avenue",
    "Tonnelle Ave": "Tonnelle Avenue",
    "Bergenline Ave": "Bergenline Avenue",
}


def read(url: str, timeout: int = 90) -> bytes:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def path_stations() -> list[dict]:
    archive = zipfile.ZipFile(io.BytesIO(read(PATH_GTFS)))
    with archive.open("stops.txt") as handle:
        rows = list(csv.DictReader(io.TextIOWrapper(handle, "utf-8-sig")))
    out = []
    for row in rows:
        if row.get("location_type") != "1":
            continue  # platforms and entrances; the station itself is type 1
        out.append({"name": row["stop_name"].strip(), "system": "PATH",
                    "lat": float(row["stop_lat"]), "lon": float(row["stop_lon"])})
    return out


def light_rail_stations() -> list[dict]:
    params = {"where": "LINE_CODE='HB'", "outFields": "STATION,LINE_CODE", "outSR": "4326", "f": "json"}
    payload = json.loads(read(LIGHT_RAIL + "?" + urllib.parse.urlencode(params)))
    if "error" in payload:
        raise SystemExit(f"light rail service error: {payload['error']}")
    out = []
    for feature in payload.get("features") or []:
        raw = str(feature["attributes"].get("STATION") or "").strip()
        geometry = feature.get("geometry") or {}
        if not raw or "x" not in geometry:
            continue
        out.append({"name": LIGHT_RAIL_NAMES.get(raw, raw), "system": "HBLR",
                    "lat": float(geometry["y"]), "lon": float(geometry["x"])})
    return out


def main() -> int:
    found = path_stations() + light_rail_stations()
    kept = []
    for station in found:
        town = jersey_town_at(station["lat"], station["lon"])
        if not town:
            continue
        kept.append({"n": station["name"], "s": station["system"], "town": town,
                     "lat": round(station["lat"], 5), "lon": round(station["lon"], 5)})
    kept.sort(key=lambda s: (s["s"] != "PATH", -s["lat"]))
    systems = {s["s"] for s in kept}
    if systems != {"PATH", "HBLR"} or len(kept) < 20:
        print(f"refusing to write: only {len(kept)} stations across {sorted(systems)}", file=sys.stderr)
        return 1
    OUT.write_text(json.dumps({
        "source": [
            "PATH: Port Authority of NY & NJ GTFS (data.trilliumtransit.com/gtfs/path-nj-us)",
            "HBLR: NJ TRANSIT GIS, Light Rail Stations of NJ Transit (LINE_CODE HB)",
        ],
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "stations": kept,
    }, separators=(",", ":")) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(kept)} stations "
          f"({sum(1 for s in kept if s['s'] == 'PATH')} PATH, {sum(1 for s in kept if s['s'] == 'HBLR')} light rail)")
    for station in kept:
        print(f"  {station['s']:<5} {station['n']:<28} {station['town']:<14} {station['lat']}, {station['lon']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
