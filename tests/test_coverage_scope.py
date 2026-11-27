#!/usr/bin/env python3
"""Coverage tests. `python3 tests/test_coverage_scope.py`

On 2026-11-27 VERA's public coverage grew from four boroughs to all five plus
the New Jersey towns that face Manhattan. Two things can go quietly wrong when
a product crosses a state line, and both would look fine on the page:

1. Admission by proximity. Craigslist files all of North Jersey under one
   sub-area. Only nine towns are covered, so the posting's own map pin has to
   sit inside one of them. Newark, Bayonne and Secaucus must stay out.

2. New York machinery applied to New Jersey. NYC GeoSearch answers a Hoboken
   address with its nearest New York building, at full confidence. That
   building's violations would then be printed as this one's. Rent
   stabilization, the FARE Act and HPD are New York things.

Nothing here touches the network.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from config import nta_lookup as nl  # noqa: E402

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  PASS  " if ok else "  FAIL  ") + name + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(name)


# One point well inside each covered town.
SHORE = {
    "Jersey City": (40.7178, -74.0431),
    "Hoboken": (40.7390, -74.0304),
    "Weehawken": (40.7695, -74.0204),
    "Union City": (40.7795, -74.0238),
    "West New York": (40.7879, -74.0143),
    "Guttenberg": (40.7921, -74.0038),
    "North Bergen": (40.8043, -74.0121),
    "Edgewater": (40.8270, -73.9757),
    "Fort Lee": (40.8509, -73.9701),
}
# New Jersey that is NOT covered, and New York that must never read as Jersey.
ELSEWHERE = {
    "Newark": (40.7357, -74.1724),
    "Bayonne": (40.6687, -74.1143),
    "Secaucus": (40.7895, -74.0565),
    "Cliffside Park": (40.8215, -73.9876),
    "Manhattan (Union Square)": (40.7359, -73.9906),
    "Staten Island (St George)": (40.6437, -74.0736),
    "Brooklyn (Williamsburg)": (40.7081, -73.9571),
}


def test_the_nine_towns() -> None:
    print("\nthe Jersey shore towns, by map pin:")
    check("the boundary file is vendored and holds exactly the nine towns",
          sorted(t["name"] for t in nl._jersey_towns()) == sorted(nl.JERSEY_SHORE_TOWNS))
    for town, (lat, lon) in SHORE.items():
        got = nl.jersey_town_at(lat, lon)
        check(f"{town} resolves to {town}", got == town, str(got))
    for place, (lat, lon) in ELSEWHERE.items():
        got = nl.jersey_town_at(lat, lon)
        check(f"{place} is not a covered Jersey town", got is None, str(got))
    check("a missing or malformed pin is not New Jersey",
          nl.jersey_town_at(None, None) is None and nl.jersey_town_at("x", "y") is None)


def test_new_york_logic_is_untouched() -> None:
    print("\nNew Jersey cannot leak into the New York neighbourhood logic:")
    prefs = json.loads((ROOT / "configs" / "user_preferences.json").read_text())
    targets = prefs["neighborhoods"]
    check("the target list still reaches only the boroughs it always did",
          nl.target_boroughs(targets) == frozenset({"M", "B"}), str(sorted(nl.target_boroughs(targets))))
    hoboken = {"neighborhood": "Hoboken", "latitude": 40.7390, "longitude": -74.0304}
    union_city = {"neighborhood": "Union City", "latitude": 40.7795, "longitude": -74.0238}
    check("a Hoboken listing is not in the target area", not nl.in_target_area(hoboken, targets))
    check("Union City does not match the target Union Square", not nl.in_target_area(union_city, targets))
    check("NTA lookups still return nothing west of the river",
          nl.neighborhood_at(40.7390, -74.0304) is None and nl.borough_at(40.7390, -74.0304) is None)
    check("Staten Island still resolves through the city's own polygons",
          nl.borough_at(40.5795, -74.1502) == "S")


def test_naming_a_new_jersey_listing() -> None:
    print("\na New Jersey listing is named for its town:")
    name, resolved = nl.resolve_neighborhood({"neighborhood": "New Jersey", "latitude": 40.7390, "longitude": -74.0304})
    check("a state-only label becomes the town", name == "Hoboken" and resolved, f"{name}, {resolved}")
    name, resolved = nl.resolve_neighborhood({"neighborhood": "Hoboken", "latitude": 40.7390, "longitude": -74.0304})
    check("a correct town label is kept and not reported as rewritten", name == "Hoboken" and not resolved)
    name, resolved = nl.resolve_neighborhood({"neighborhood": "East Village", "latitude": 40.7178, "longitude": -74.0431})
    check("a wrong label on a Jersey City pin is corrected", name == "Jersey City" and resolved, f"{name}, {resolved}")
    name, resolved = nl.resolve_neighborhood({"neighborhood": "Brooklyn", "latitude": 40.7143, "longitude": -73.9540})
    check("New York listings are resolved exactly as before", name is not None and "Williamsburg" in name and resolved, str(name))
    check("'New Jersey' counts as a borough-only label", nl.is_borough_only("New Jersey") and nl.is_borough_only("NJ"))
    check("is_jersey_listing reads the pin",
          nl.is_jersey_listing({"latitude": 40.7390, "longitude": -74.0304})
          and nl.is_jersey_listing({"lat": 40.8509, "lon": -73.9701}))
    check("is_jersey_listing reads the label when there is no pin",
          nl.is_jersey_listing({"borough": "New Jersey"}) and nl.is_jersey_listing({"borough_raw": "new jersey"}))
    check("is_jersey_listing is false for New York and for junk",
          not nl.is_jersey_listing({"borough": "Brooklyn", "latitude": 40.7143, "longitude": -73.9540})
          and not nl.is_jersey_listing({}) and not nl.is_jersey_listing(None))


def test_discovery() -> None:
    print("\ncraigslist discovery reaches Staten Island and New Jersey:")
    import discover_listings as dl
    check("the New Jersey sub-area is mapped both ways",
          dl.BOROUGH_NAME_TO_SITE.get("new jersey") == "jsy" and dl.BOROUGH_SITE_TO_NAME.get("jsy") == "New Jersey")
    check("a New Jersey posting URL reads as New Jersey",
          dl.borough_from_craigslist_url("https://newyork.craigslist.org/jsy/apa/d/hoboken-sunny-one-bedroom/7890123456.html") == "New Jersey")
    check("a Staten Island posting URL reads as Staten Island",
          dl.borough_from_craigslist_url("https://newyork.craigslist.org/stn/apa/d/staten-island-studio/7890123457.html") == "Staten Island")
    check("the category segment is still not mistaken for a sub-area",
          dl.borough_from_craigslist_url("https://newyork.craigslist.org/apa/d/x/7890123458.html") is None)
    check("the breadcrumb pattern accepts the New Jersey sub-area",
          bool(dl.CRAIGSLIST_SUBAREA_RE.search("https://newyork.craigslist.org/search/subarea/jsy")))
    catalog = json.loads((ROOT / "configs" / "source_catalog.json").read_text())
    sources = catalog if isinstance(catalog, list) else catalog.get("sources", catalog)
    sources = sources if isinstance(sources, list) else list(sources.values())
    craigslist = next(s for s in sources if isinstance(s, dict) and s.get("source_name") == "craigslist")
    prefs = json.loads((ROOT / "configs" / "user_preferences.json").read_text())
    searches = {s["label"]: s for s in dl.build_craigslist_searches(craigslist, prefs)}
    check("all six feeds are searched", set(searches) == {"Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island", "New Jersey"},
          str(sorted(searches)))
    check("the New Jersey search is scoped to its sub-area, not a text query",
          "searchPath=jsy%2Fapa" in searches["New Jersey"]["url"] and "query=" not in searches["New Jersey"]["url"])
    check("the Staten Island search is scoped to its sub-area",
          "searchPath=stn%2Fapa" in searches["Staten Island"]["url"])


def test_new_york_records_stay_in_new_york() -> None:
    print("\nNew York records and New York law stay on the New York side:")
    import refresh_public_records as rp
    calls: list[str] = []
    original = rp.read_json_url
    rp.read_json_url = lambda url, *a, **k: calls.append(url) or {"features": []}
    try:
        geo = rp.geosearch_lookup({"address_normalized": "221 washington st", "borough": "New Jersey",
                                   "neighborhood": "Hoboken", "latitude": 40.7390, "longitude": -74.0304})
        check("a New Jersey listing is never sent to NYC GeoSearch", calls == [], str(calls))
        check("it comes back as an honest no-match",
              geo.get("lookup_status") == "no_match" and geo.get("match_type") == "not_applicable_new_jersey", str(geo))
        rp.geosearch_lookup({"address_normalized": "83 powers st", "borough": "Brooklyn",
                             "latitude": 40.7122, "longitude": -73.9478})
        check("a New York listing still goes to NYC GeoSearch", len(calls) >= 1 and "geosearch" in calls[0])
    finally:
        rp.read_json_url = original

    import enrich_listings as el
    jersey = {"borough": "New Jersey", "neighborhood": "Hoboken", "latitude": 40.7390, "longitude": -74.0304,
              "rent_stabilized_signal": "possible"}
    signal, confidence, note = el.rent_stabilization_signal({"lookup_status": "matched", "building_age_band": "prewar",
                                                             "unit_count": 12}, jersey)
    check("New York rent stabilization is never signalled for New Jersey",
          signal == "unclear" and confidence == "low" and "New Jersey" in note, f"{signal}, {note}")
    checklist = el.verify_before_applying(jersey, None, "no_public_match")
    check("the New Jersey checklist asks about town rent control and the registration statement",
          any("rent control office" in line for line in checklist) and any("registration statement" in line for line in checklist),
          str(checklist))
    check("the New Jersey checklist does not ask about rent stabilization",
          not any("rent stabilized" in line for line in checklist))
    brooklyn = {"borough": "Brooklyn", "latitude": 40.7143, "longitude": -73.9540, "rent_stabilized_signal": "possible"}
    check("the New York checklist is unchanged",
          any("rent stabilized" in line for line in el.verify_before_applying(brooklyn, None, "matched_public_records")))


if __name__ == "__main__":
    test_the_nine_towns()
    test_new_york_logic_is_untouched()
    test_naming_a_new_jersey_listing()
    test_discovery()
    test_new_york_records_stay_in_new_york()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILED: " + "; ".join(FAILURES))
        sys.exit(1)
    print("\nall coverage tests passed")
