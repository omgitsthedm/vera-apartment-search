"""Which station a listing can actually walk to.

"Nearest station" is a straight-line measurement, and a straight line does
not see water. Until VERA's coverage crossed the harbour that never mattered:
inside Manhattan, Brooklyn, Queens and the Bronx the nearest station on the
map is, with the MTA's 496 stations, a station you can walk to.

It stops being true at the water's edge of the new coverage:

  * A listing by Hoboken Terminal is 2.1 km from Houston St on the 1 train.
    The MTA list would publish a 35 minute walk to a platform on the far bank
    of the Hudson. Exchange Place gets WTC Cortlandt, Weehawken gets Hudson
    Yards, Edgewater gets 125 St: all four were checked against the MTA's
    496 stations on 2026-11-27.
  * A Staten Island listing on the Narrows can be nearer to Bay Ridge-95 St
    than to anything on the island. The Verrazzano has no footpath.

So the pool of stations is chosen by the shore the listing stands on:

  New Jersey      PATH and the Hudson-Bergen Light Rail, never the subway
  Staten Island   the Staten Island Railway, never the subway
  everywhere else the subway, never the Staten Island Railway

Distances stay straight-line with the engine's existing 1.3 street-detour
factor at 80 m a minute. That is an estimate and is published as one.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from config.nta_lookup import borough_at, is_jersey_listing

STATIONS_FILE = Path(__file__).resolve().parent / "geo" / "nj_shore_stations.json"

# The engine's long-standing limits for a published walk.
MAX_STATION_METERS = 2400.0
STREET_DETOUR = 1.3
METERS_PER_MINUTE = 80.0

# PATH is the train to Manhattan; the light rail runs along the shore. When
# both are in reach, a renter wants to know about PATH even if a light rail
# stop is a block closer. 1,600 m is a 20 minute walk in a straight line.
PATH_PREFERRED_WITHIN_METERS = 1600.0
# Two systems under one roof (Hoboken Terminal, Newport, Exchange Place).
SAME_COMPLEX_METERS = 350.0

STATEN_ISLAND_LINE = "SI"   # the MTA's own route id for the Staten Island Railway
STATEN_ISLAND_CODE = "S"    # nta_lookup's borough code


@lru_cache(maxsize=1)
def jersey_stations() -> tuple[dict[str, Any], ...]:
    try:
        payload = json.loads(STATIONS_FILE.read_text())
    except (OSError, ValueError):
        return ()
    out = []
    for row in payload.get("stations") or []:
        try:
            out.append({"name": str(row["n"]), "lines": [str(row["s"])],
                        "lat": float(row["lat"]), "lon": float(row["lon"])})
        except (KeyError, TypeError, ValueError):
            continue
    return tuple(out)


def meters_between(lat: float, lon: float, station: dict[str, Any]) -> float:
    dy = (lat - float(station["lat"])) * 111320
    dx = (lon - float(station["lon"])) * 111320 * math.cos(lat * math.pi / 180)
    return math.hypot(dx, dy)


def _nearest(lat: float, lon: float, stations: Any) -> tuple[dict[str, Any] | None, float]:
    best, best_meters = None, float("inf")
    for station in stations:
        try:
            meters = meters_between(lat, lon, station)
        except (KeyError, TypeError, ValueError):
            continue
        if meters < best_meters:
            best, best_meters = station, meters
    return best, best_meters


def shore_of(listing: dict[str, Any]) -> str:
    """"jersey", "staten_island" or "subway": which stations this listing may be matched to."""
    if is_jersey_listing(listing):
        return "jersey"
    code = borough_at(listing.get("latitude"), listing.get("longitude"))
    if code == STATEN_ISLAND_CODE:
        return "staten_island"
    if code is None and str(listing.get("borough") or "").strip().lower() == "staten island":
        return "staten_island"
    return "subway"


def _is_island_railway(station: dict[str, Any]) -> bool:
    return STATEN_ISLAND_LINE in (station.get("lines") or [])


def walkable_station(listing: dict[str, Any], gtfs_stations: Any) -> tuple[dict[str, Any] | None, float]:
    """The station this listing can walk to, and how far it is in metres."""
    try:
        lat, lon = float(listing["latitude"]), float(listing["longitude"])
    except (KeyError, TypeError, ValueError):
        return None, float("inf")
    shore = shore_of(listing)
    if shore == "jersey":
        pool = jersey_stations()
        path_station, path_meters = _nearest(lat, lon, [s for s in pool if s["lines"] == ["PATH"]])
        if path_station is not None and path_meters <= PATH_PREFERRED_WITHIN_METERS:
            chosen, meters = path_station, path_meters
        else:
            chosen, meters = _nearest(lat, lon, pool)
        if chosen is None:
            return None, float("inf")
        lines = list(chosen["lines"])
        for other in pool:
            if other["lines"][0] not in lines and meters_between(chosen["lat"], chosen["lon"], other) <= SAME_COMPLEX_METERS:
                lines.append(other["lines"][0])
        return {**chosen, "lines": lines}, meters
    stations = gtfs_stations or []
    if shore == "staten_island":
        return _nearest(lat, lon, [s for s in stations if _is_island_railway(s)])
    return _nearest(lat, lon, [s for s in stations if not _is_island_railway(s)])


def transit_for(listing: dict[str, Any], gtfs_stations: Any) -> dict[str, Any] | None:
    """The public transit{} block for a listing, or None when nothing is in reach."""
    station, meters = walkable_station(listing, gtfs_stations)
    if station is None or meters > MAX_STATION_METERS:
        return None
    lines = list(station.get("lines") or [])
    return {
        "station": station["name"],
        # straight line x 1.3 street detour at 80 m a minute: approximate by construction
        "walk_mins": max(1, round(meters * STREET_DETOUR / METERS_PER_MINUTE)),
        "lines": [ln for ln in lines if not ln.endswith("X")][:6] or lines[:6],
        "approx": True,
    }
