"""Resolve a coordinate to its real NYC neighborhood (NTA2020).

Most sources put a BOROUGH in the neighborhood field — "Brooklyn", not
"Williamsburg". The cheap filter compares that field against the target
neighborhoods, so a listing sitting on a target block was rejected as
"outside target neighborhoods", never got a city-record lookup, fell
back to synthetic risk scores, and could never be recommended. On
2026-08-03 that described 174 of 248 listings.

This resolves the coordinate to its actual NTA polygon so the filter
compares like with like. It does NOT loosen any criterion: a listing
genuinely outside the target neighborhoods still fails — it just fails
for the true reason.

Polygons: NYC DCP NTA2020 (open data 9nt8-h7nd), simplified to ~22m,
vendored at config/geo/nta_hoods.json and shared with the web app.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

GEO_DIR = Path(__file__).resolve().parent / "geo"
# Full city coverage first (all 197 residential NTAs, built by
# scripts/build_nta_polygons.py); the app's focus-area subset is the
# fallback so this still works if the full file is absent.
GEO_PATHS = (GEO_DIR / "nta_hoods_full.json", GEO_DIR / "nta_hoods.json")


@lru_cache(maxsize=1)
def _hoods() -> list[dict[str, Any]]:
    data = None
    for path in GEO_PATHS:
        try:
            data = json.loads(path.read_text())
            break
        except (OSError, json.JSONDecodeError):
            continue
    if data is None:
        return []
    out = []
    for h in data.get("hoods") or []:
        rings = h.get("r")
        if isinstance(rings, str):
            try:
                rings = json.loads(rings)
            except json.JSONDecodeError:
                continue
        if not rings:
            continue
        # precompute a bounding box per ring — the cheap reject
        boxes = []
        for ring in rings:
            lats = [p[0] for p in ring]
            lons = [p[1] for p in ring]
            boxes.append((min(lats), max(lats), min(lons), max(lons)))
        out.append({"name": h.get("n"), "boro": h.get("b"), "rings": rings, "boxes": boxes})
    return out


def _in_ring(lat: float, lon: float, ring: list) -> bool:
    """Ray casting. Ring points are [lat, lon]."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        yi, xi = ring[i][0], ring[i][1]
        yj, xj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):
            x_at = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
            if lon < x_at:
                inside = not inside
        j = i
    return inside


def neighborhood_at(lat: Any, lon: Any) -> str | None:
    """Return the NTA name containing this point, or None."""
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    for h in _hoods():
        for ring, (s, n, w, e) in zip(h["rings"], h["boxes"]):
            if not (s <= la <= n and w <= lo <= e):
                continue
            if _in_ring(la, lo, ring):
                return h["name"]
    return None


def borough_at(lat: Any, lon: Any) -> str | None:
    """Borough code (M/B/Q/X/S) containing this point, or None."""
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    for h in _hoods():
        for ring, (s, n, w, e) in zip(h["rings"], h["boxes"]):
            if not (s <= la <= n and w <= lo <= e):
                continue
            if _in_ring(la, lo, ring):
                return h.get("boro")
    return None


_TARGET_BORO_CACHE: dict[tuple, frozenset] = {}


def target_boroughs(targets: set[str] | list[str]) -> frozenset:
    """Which boroughs the target list actually covers.

    Derived from the target names rather than hardcoded, so adding a Queens
    neighbourhood to the preferences opens Queens automatically and nothing
    here has to be remembered.
    """
    key = tuple(sorted(str(t).strip().lower() for t in targets if str(t).strip()))
    if key in _TARGET_BORO_CACHE:
        return _TARGET_BORO_CACHE[key]

    hoods = _hoods()
    boros = set()
    for target in key:
        # Which boroughs does THIS one target name reach?
        hit = {h["boro"] for h in hoods
               if h.get("boro") and neighborhood_matches(h.get("name"), [target])}
        # A name that spans boroughs proves nothing about intent — "Murray
        # Hill" is both Manhattan and Flushing — and letting it widen the
        # allowed set is circular: the ambiguity being guarded against would
        # authorise itself. Only unambiguous targets contribute.
        if len(hit) == 1:
            boros |= hit
    result = frozenset(boros)
    _TARGET_BORO_CACHE[key] = result
    return result


BOROUGH_CODE_TO_NAME = {
    "M": "manhattan", "B": "brooklyn", "Q": "queens",
    "X": "bronx", "S": "staten-island",
}


def borough_of(name: Any) -> str | None:
    """The single borough a neighbourhood name belongs to, or None.

    None when the name reaches no NTA at all, or reaches more than one
    borough — "Murray Hill" is both Manhattan and Flushing, and a caller
    that scoped a search to the wrong one would get quietly useless results.
    """
    n = str(name or "").strip().lower()
    if not n:
        return None
    hit = {h["boro"] for h in _hoods()
           if h.get("boro") and neighborhood_matches(h.get("name"), [n])}
    return next(iter(hit)) if len(hit) == 1 else None


def in_target_area(listing: dict[str, Any], targets: set[str] | list[str]) -> bool:
    """Target match that a same-named neighbourhood elsewhere cannot fake.

    NYC reuses names across boroughs, and the compound-part match that makes
    "Upper East Side-Lenox Hill-Roosevelt Island" work also lets Queens in:
    two Craigslist listings at 40.7606,-73.7968 — Flushing — passed as the
    Manhattan target "Murray Hill" because the NTA there is called
    "Murray Hill-Broadway Flushing". One of them was titled "apt in flushing".

    So when the listing carries coordinates, the borough those coordinates
    fall in has to be one the target list actually covers. Without
    coordinates this is exactly the old name match — no listing is rejected
    for lacking data.
    """
    if not neighborhood_matches(listing.get("neighborhood"), targets):
        return False
    boro = borough_at(listing.get("latitude"), listing.get("longitude"))
    if not boro:
        return True
    allowed = target_boroughs(targets)
    if not allowed:          # nothing resolvable — do not invent a constraint
        return True
    return boro in allowed


BOROUGH_WORDS = {
    "manhattan", "brooklyn", "queens", "bronx", "the bronx",
    "staten island", "new york", "nyc", "new york city",
    # A New Jersey listing's "borough" is the state. It is not a neighbourhood,
    # so the town has to come from the listing's coordinates (jersey_town_at).
    "new jersey", "nj",
}


def is_borough_only(value: Any) -> bool:
    """True when the neighborhood field is really just a borough."""
    return str(value or "").strip().lower() in BOROUGH_WORDS


def resolve_neighborhood(listing: dict[str, Any]) -> tuple[str | None, bool]:
    """(neighborhood, was_resolved) from the city's own NTA polygons.

    This used to fill in only empty or borough-only fields, which left a
    confidently WRONG label untouched. RentHop was labelling 126 Grant Ave
    (Cypress Hills), 1751 85 St (Bath Beach), 1940 79 St (Bensonhurst) and
    215-07 Jamaica Ave (Queens Village) all as "East Village" — and VERA
    published every one of them that way, on the map and in the table.

    A listing carries its own coordinates. When those coordinates fall in a
    polygon that contradicts the label, the label is wrong: the point is the
    source's own data and the polygon is the city's official boundary.

    Compared in both directions because NTA names are compound — a listing
    labelled "Lenox Hill" sitting in "Upper East Side-Lenox Hill-Roosevelt
    Island" agrees, and must not be rewritten.
    """
    current = listing.get("neighborhood")
    # West of the Hudson the NTA polygons have nothing to say; the town's own
    # boundary does. A point inside a covered town is named for that town.
    town = jersey_town_at(listing.get("latitude"), listing.get("longitude"))
    if town:
        return town, str(current or "").strip().lower() != town.lower()
    resolved = neighborhood_at(listing.get("latitude"), listing.get("longitude"))

    if not current or is_borough_only(current):
        return (resolved, True) if resolved else (current, False)
    if not resolved:
        return current, False
    if neighborhood_matches(current, [resolved]) or neighborhood_matches(resolved, [current]):
        return current, False
    return resolved, True


def neighborhood_matches(value: Any, targets: set[str] | list[str]) -> bool:
    """Compound-aware target match.

    NTA2020 names are compound — "Upper East Side-Lenox Hill-Roosevelt
    Island", "East Harlem (South)". Exact set membership misses every one
    of them, so a listing genuinely on the Upper East Side reads as
    outside the target list. Compare on the parts as well as the whole.
    The target list itself is never modified.
    """
    n = str(value or "").strip().lower()
    if not n:
        return False
    tset = {str(t).strip().lower() for t in targets if str(t).strip()}
    if n in tset:
        return True
    parts = [p.strip() for p in n.replace("(", " ").replace(")", " ").split("-")]
    for p in parts:
        if p and p in tset:
            return True
    for t in tset:
        if t and t in n:
            return True
    return False



# ---------------------------------------------------------------------------
# The Jersey shore: the New Jersey towns that face Manhattan across the Hudson.
#
# VERA's public coverage is the five boroughs plus these nine towns (David,
# 2026-11-27). They are deliberately kept OUT of _hoods(): everything above
# reasons about NYC boroughs and NTA names, and a town called "Union City" or
# "Edgewater" must never be able to match a target neighbourhood or widen
# target_boroughs(). New Jersey is its own question with its own answer.
#
# Boundaries: NJ Office of GIS municipal boundaries, vendored by
# scripts/build_nj_shore_polygons.py at the same ~22 m tolerance as the NTAs.
# ---------------------------------------------------------------------------

JERSEY_LABEL = "New Jersey"
JERSEY_SHORE_TOWNS = (
    "Jersey City", "Hoboken", "Weehawken", "Union City", "West New York",
    "Guttenberg", "North Bergen", "Edgewater", "Fort Lee",
)
JERSEY_PATH = GEO_DIR / "nj_shore_towns.json"


@lru_cache(maxsize=1)
def _jersey_towns() -> list[dict[str, Any]]:
    try:
        data = json.loads(JERSEY_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for town in data.get("towns") or []:
        rings = town.get("r") or []
        boxes = []
        for ring in rings:
            lats = [p[0] for p in ring]
            lons = [p[1] for p in ring]
            boxes.append((min(lats), max(lats), min(lons), max(lons)))
        if rings and town.get("n") in JERSEY_SHORE_TOWNS:
            out.append({"name": town["n"], "rings": rings, "boxes": boxes})
    return out


def jersey_town_at(lat: Any, lon: Any) -> str | None:
    """The covered New Jersey town containing this point, or None.

    None for the rest of New Jersey: Newark, Bayonne and Secaucus are not
    part of the coverage and must not be admitted by proximity.
    """
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    for town in _jersey_towns():
        for ring, (s, n, w, e) in zip(town["rings"], town["boxes"]):
            if not (s <= la <= n and w <= lo <= e):
                continue
            if _in_ring(la, lo, ring):
                return town["name"]
    return None


def is_jersey_listing(listing: dict[str, Any]) -> bool:
    """True when a listing is in New Jersey, by its coordinates or its label.

    Used to keep NYC-only machinery away from it: NYC GeoSearch would hand a
    Hoboken address to the nearest New York building, and that building's
    violations would then be printed as this one's.
    """
    if not isinstance(listing, dict):
        return False
    lat = listing.get("latitude", listing.get("lat"))
    lon = listing.get("longitude", listing.get("lon"))
    if jersey_town_at(lat, lon):
        return True
    for key in ("borough", "borough_raw", "state"):
        if str(listing.get(key) or "").strip().lower() in ("new jersey", "nj"):
            return True
    return False


# ---------------------------------------------------------------------------
# Who gets judged.
#
# The private target list (preferences["neighborhoods"]) used to do two jobs:
# it said where David himself is hunting, AND it was the gate every listing
# had to pass before the engine would look up its building or recommend it.
# That was fine for one hunter. For a public product that covers five boroughs
# it means a Bronx or Staten Island apartment is skipped unread, however good.
#
# preferences["evaluation_scope"] separates the two jobs:
#   "neighborhoods" (or absent)  only the private target list is judged
#   "coverage"                   everything inside the public coverage is judged
# The private list keeps its other jobs either way: it still earns the
# search-fit points in scoring, still steers the discovery budget, and still
# decides which listings David's own alerts mention.
# ---------------------------------------------------------------------------

COVERAGE_BOROUGH_CODES = frozenset({"M", "B", "Q", "X", "S"})
COVERAGE_BOROUGH_WORDS = frozenset({"manhattan", "brooklyn", "queens", "bronx", "the bronx", "staten island"})


def evaluates_whole_coverage(preferences: dict[str, Any] | None) -> bool:
    return str((preferences or {}).get("evaluation_scope") or "").strip().lower() == "coverage"


def in_coverage(listing: dict[str, Any]) -> bool:
    """Inside the public coverage: the five boroughs or a covered Jersey town.

    A map pin decides when there is one. Without a pin a listing needs an
    explicit New York borough label; New Jersey is never admitted on a label
    alone, because a label cannot tell Hoboken from Newark.
    """
    if not isinstance(listing, dict):
        return False
    lat = listing.get("latitude", listing.get("lat"))
    lon = listing.get("longitude", listing.get("lon"))
    if lat is not None or lon is not None:
        return borough_at(lat, lon) in COVERAGE_BOROUGH_CODES or jersey_town_at(lat, lon) is not None
    return str(listing.get("borough") or "").strip().lower() in COVERAGE_BOROUGH_WORDS


def in_evaluation_area(listing: dict[str, Any], preferences: dict[str, Any] | None) -> bool:
    """Should the engine judge this listing at all? See the note above.

    Widening never narrows: anything the private list would have judged is
    still judged. That matters for listings with no pin and no borough, which
    the old gate accepted on a matching neighbourhood name alone.
    """
    targets = list((preferences or {}).get("neighborhoods") or [])
    if in_target_area(listing, targets):
        return True
    if not evaluates_whole_coverage(preferences):
        return False
    if in_coverage(listing):
        return True
    # No pin and no borough label: a name that belongs to exactly one borough
    # is still inside the coverage ("Astoria"); an ambiguous one is not.
    has_pin = listing.get("latitude", listing.get("lat")) is not None or listing.get("longitude", listing.get("lon")) is not None
    return (not has_pin) and borough_of(listing.get("neighborhood")) in COVERAGE_BOROUGH_CODES

