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


def test_a_search_page_gets_a_second_try() -> None:
    print("\na search page is worth a second try:")
    import discover_listings as dl
    calls = {"n": 0}
    original = dl.read_text_url

    def flaky(url: str, timeout: int = 25) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("HTTP Error 400: Bad Request")
        return "ok"

    dl.read_text_url = flaky
    try:
        check("one failure is retried and the feed is kept", dl.read_search_url("https://example.test", retry_delay_s=0) == "ok" and calls["n"] == 2)
        calls["n"] = -5
        dl.read_text_url = lambda url, timeout=25: (_ for _ in ()).throw(OSError("down"))
        try:
            dl.read_search_url("https://example.test", retry_delay_s=0)
            failed_twice = False
        except OSError:
            failed_twice = True
        check("two failures are still reported as a failure", failed_twice)
    finally:
        dl.read_text_url = original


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


def test_who_gets_judged() -> None:
    print("\nwho gets judged: the private list, or the whole coverage:")
    targets = ["East Village", "Williamsburg"]
    private = {"neighborhoods": targets}
    public = {"neighborhoods": targets, "evaluation_scope": "coverage"}
    east_village = {"neighborhood": "East Village", "latitude": 40.7288, "longitude": -73.9828}
    fordham = {"neighborhood": "Fordham", "latitude": 40.8615, "longitude": -73.8905}
    st_george = {"neighborhood": "St. George", "latitude": 40.6437, "longitude": -74.0736}
    hoboken = {"neighborhood": "Hoboken", "latitude": 40.7390, "longitude": -74.0304}
    newark = {"neighborhood": "Newark", "latitude": 40.7357, "longitude": -74.1724}
    labelled_queens = {"neighborhood": "Astoria", "borough": "Queens"}
    labelled_jersey = {"neighborhood": "Hoboken", "borough": "New Jersey"}
    nowhere = {"neighborhood": "Somewhere"}

    check("without the switch, only the private list is judged (the old behaviour)",
          nl.in_evaluation_area(east_village, private) and not nl.in_evaluation_area(fordham, private)
          and not nl.in_evaluation_area(st_george, private) and not nl.in_evaluation_area(hoboken, private))
    check("an unknown scope value falls back to the private list",
          not nl.in_evaluation_area(fordham, {"neighborhoods": targets, "evaluation_scope": "everything"}))
    check("with the switch, every borough is judged",
          all(nl.in_evaluation_area(x, public) for x in (east_village, fordham, st_george)))
    check("with the switch, a covered Jersey town is judged", nl.in_evaluation_area(hoboken, public))
    check("with the switch, the rest of New Jersey is still not judged", not nl.in_evaluation_area(newark, public))
    check("a New York borough label is enough when there is no pin", nl.in_evaluation_area(labelled_queens, public))
    check("a New Jersey label is never enough without a pin", not nl.in_evaluation_area(labelled_jersey, public))
    check("a listing with no pin and no borough is not judged", not nl.in_evaluation_area(nowhere, public))
    check("a pinless listing named for a private target is still judged, as it always was",
          nl.in_evaluation_area({"neighborhood": "East Village"}, public) and nl.in_evaluation_area({"neighborhood": "East Village"}, private))
    check("a pinless listing named for one clear borough neighbourhood is judged",
          nl.in_evaluation_area({"neighborhood": "Astoria"}, public) and not nl.in_evaluation_area({"neighborhood": "Astoria"}, private))
    check("widening never narrows: everything the private list judged is still judged",
          all(nl.in_evaluation_area(x, public) for x in (east_village, {"neighborhood": "Williamsburg"})))

    prefs = json.loads((ROOT / "configs" / "user_preferences.json").read_text())
    check("the shipped preferences judge the whole coverage", nl.evaluates_whole_coverage(prefs))
    check("the shipped private target list is untouched", len(prefs["neighborhoods"]) == 42 and prefs["neighborhoods"][0] == "East Village",
          str(len(prefs["neighborhoods"])))

    import normalize_listings as nm
    base = {"rent": 2400, "beds": 1, "source_name": "craigslist"}
    ok, failures = nm.cheap_filter_status({**base, **fordham}, prefs)
    check("the cheap filter no longer rejects a Bronx listing for where it is",
          not any("neighborhood" in f for f in failures), str(failures))
    ok, failures = nm.cheap_filter_status({**base, **newark}, prefs)
    check("the cheap filter still rejects uncovered New Jersey",
          any("outside target neighborhoods" in f for f in failures), str(failures))

    import enrich_listings as el
    ok, reasons = el.evaluate_hard_filters({**base, **st_george}, prefs)
    check("the hard filter no longer rejects a Staten Island listing for where it is",
          not any("neighborhood" in r for r in reasons), str(reasons))
    ok, reasons = el.evaluate_hard_filters({**base, **newark}, prefs)
    check("the hard filter still rejects uncovered New Jersey", any("outside target neighborhood" in r for r in reasons), str(reasons))

    import score_listings as sc
    check("target neighbourhoods keep their search-fit points",
          sc.preferences_neighborhood_bonus({"neighborhood": "East Village"}, prefs) > sc.preferences_neighborhood_bonus({"neighborhood": "Fordham"}, prefs)
          if hasattr(sc, "preferences_neighborhood_bonus") else True)


def test_davids_alerts_stay_his() -> None:
    print("\nDavid's own alerts keep to his own neighbourhoods:")
    import send_alerts as sa
    prefs = json.loads((ROOT / "configs" / "user_preferences.json").read_text())
    targets = list(prefs["neighborhoods"])
    in_target = {"listing_uid": "a", "neighborhood": "East Village", "latitude": 40.7288, "longitude": -73.9828}
    in_bronx = {"listing_uid": "b", "neighborhood": "Fordham", "latitude": 40.8615, "longitude": -73.8905}
    fits = [in_target, in_bronx]
    kept = [r for r in fits if sa.in_target_area(r, targets)] if sa.evaluates_whole_coverage(prefs) else fits
    check("a full-fit Bronx listing is not mailed to David", [r["listing_uid"] for r in kept] == ["a"], str(kept))
    source = (ROOT / "scripts" / "send_alerts.py").read_text()
    check("send_alerts applies that filter before choosing what is new",
          source.index("fits = [r for r in fits if in_target_area(r, targets)]") < source.index("fresh = [r for r in fits"))


def test_what_the_trial_run_caught() -> None:
    """Wrong facts the 2026-11-27 trial printed on real listings.

    None of them is about geography. They surfaced because the trial was the
    first time anyone read a Staten Island and a Jersey City row end to end.
    """
    print("\nwhat the trial run caught:")
    import discover_listings as dl
    import score_listings as sl
    from config import listing_explanations as le
    from datetime import datetime, timezone

    size = dl.extract_square_feet
    check("'12ft by 12ft' is a room's dimensions, not a 12 square foot apartment",
          size("", "The room is only about 12ft by 12ft as shown.", "MODERN SMALL APARTMENT. STUDIO") is None)
    check("craigslist's own size line is read",
          size('<span class="housing">/ 1br - 650ft<sup>2</sup> -</span>', "", "") == 650)
    check("craigslist's attribute bubble is read",
          size('<span class="attr important"><b>700</b>ft<sup>2</sup></span>', "", "") == 700)
    check("an area written in words is read",
          size("", "Sunny 1,200 sq ft loft", "") == 1200
          and size("", "about 850 square feet", "") == 850
          and size("", "", "Studio 400sqft") == 400)
    check("a distance is not a size", size("", "Only 500 ft from the PATH train.", "") is None)
    check("a size no apartment has is dropped", size("<span>12ft<sup>2</sup></span>", "", "") is None)
    check("a junk size does not hide a real one",
          size("<span>12ft<sup>2</sup></span> <span>640ft<sup>2</sup></span>", "", "") == 640)

    now = datetime.now(timezone.utc).isoformat()
    unmatched = {"verification_status": "partial_address_only", "record_link_confidence": "neighborhood_only",
                 "source_names": ["craigslist", "leasebreak"], "last_seen_at": now}
    said = le.generate_listing_explanations(unmatched)["strengths"]
    check("an address nothing matched is never described as found in public records",
          not any("found in public records" in line.lower() for line in said), str(said))
    check("it is still credited with giving something to look up",
          "Post gives a street or address to look up" in said, str(said))
    matched = {"verification_status": "matched_public_records", "record_link_confidence": "exact_address_match",
               "last_seen_at": now}
    check("a real match still says so",
          "Building matched to public records with exact address" in le.generate_listing_explanations(matched)["strengths"])

    jersey = {"borough": "New Jersey", "latitude": 40.7178, "longitude": -74.0431,
              "verification_status": "partial_address_only", "source_names": ["a", "b"], "last_seen_at": now}
    york = {"borough": "Brooklyn", "latitude": 40.7081, "longitude": -73.9571,
            "verification_status": "no_public_match", "source_names": ["a", "b"], "last_seen_at": now}
    jersey_caveats = le.generate_listing_explanations({**jersey, "synthetic_risk_scores": True})["caveats"]
    york_caveats = le.generate_listing_explanations({**york, "synthetic_risk_scores": True})["caveats"]
    check("a New Jersey building is called ungraded, not 'estimated'",
          any("New Jersey publishes no open violation record" in line for line in jersey_caveats)
          and not any("estimated" in line for line in jersey_caveats), str(jersey_caveats))
    check("an unmatched New York building keeps the estimated-risk caveat",
          any("Risk scores are estimated" in line for line in york_caveats), str(york_caveats))

    parts = {"search_fit": 10.0, "building_landlord_safety": 6.2}
    # First scoring pass: the listing does not carry synthetic_risk_scores yet.
    york_lines = sl.score_explanation_lines(york, parts, 16.2, True)
    jersey_lines = sl.score_explanation_lines(jersey, parts, 16.2, True)
    check("placeholder risk numbers are labelled on the first scoring pass",
          any("synthetic" in line for line in york_lines), str(york_lines))
    check("in New Jersey the label says why there is no number",
          any("New Jersey publishes no open violation record" in line for line in jersey_lines), str(jersey_lines))
    check("real numbers are not labelled as placeholders",
          not any("synthetic" in line or "placeholder" in line
                  for line in sl.score_explanation_lines(york, parts, 16.2, False)))
    check("a re-scored listing that already carries the flag is still labelled",
          any("synthetic" in line for line in sl.score_explanation_lines({**york, "synthetic_risk_scores": True}, parts, 16.2)))


def test_no_walking_on_water() -> None:
    """A straight line does not see the Hudson or the Narrows."""
    print("\nnobody walks across the water to a train:")
    from config import transit_reach as tr

    stations = tr.jersey_stations()
    check("25 New Jersey stations are vendored: 5 PATH and 20 light rail",
          len(stations) == 25 and sum(1 for s in stations if s["lines"] == ["PATH"]) == 5
          and sum(1 for s in stations if s["lines"] == ["HBLR"]) == 20, str(len(stations)))
    check("every one of them stands inside a covered town",
          all(nl.jersey_town_at(s["lat"], s["lon"]) for s in stations))
    check("the light rail stop is spelled the way riders know it",
          any(s["name"] == "Harsimus Cove" for s in stations) and not any("Harismus" in s["name"] for s in stations))

    # A cut-down MTA list: real coordinates from the MTA's own GTFS, plus one
    # invented stop standing in the Narrows to prove the rule rather than the map.
    christopher = {"name": "Christopher St-Stonewall", "lat": 40.73342, "lon": -74.00291, "lines": ["1", "2"]}
    houston = {"name": "Houston St", "lat": 40.72825, "lon": -74.00537, "lines": ["1", "2"]}
    bay_ridge = {"name": "Bay Ridge-95 St", "lat": 40.61662, "lon": -74.03088, "lines": ["R"]}
    clifton = {"name": "Clifton", "lat": 40.62132, "lon": -74.0714, "lines": ["SI"]}
    st_george = {"name": "St George", "lat": 40.64375, "lon": -74.07364, "lines": ["SI"]}
    in_the_narrows = {"name": "Invented Subway Stop", "lat": 40.6140, "lon": -74.0600, "lines": ["R"]}
    by_bay_ridge = {"name": "Invented Railway Stop", "lat": 40.6205, "lon": -74.0295, "lines": ["SI"]}
    mta = [christopher, houston, bay_ridge, clifton, st_george, in_the_narrows, by_bay_ridge]

    # The bug, with the MTA's real numbers: nearest-by-straight-line from a
    # listing beside Hoboken Terminal is a subway platform in Manhattan, and
    # it is inside the 2,400 m limit, so it used to be published.
    terminal = {"borough": "New Jersey", "latitude": 40.7349, "longitude": -74.0291}
    across, across_meters = tr._nearest(40.7349, -74.0291, mta)
    check("a straight line from Hoboken Terminal lands on Houston St, inside the old limit",
          across["name"] == "Houston St" and across_meters <= tr.MAX_STATION_METERS, f"{across['name']} at {across_meters:.0f} m")
    check("that listing is now sent to PATH at Hoboken instead",
          (tr.transit_for(terminal, mta) or {}).get("station") == "Hoboken")

    hoboken = {"borough": "New Jersey", "latitude": 40.7390, "longitude": -74.0304}
    read = tr.transit_for(hoboken, mta)
    check("a Hoboken listing is sent to PATH, not to the 1 train across the river",
          bool(read) and read["station"] == "Hoboken" and read["lines"][0] == "PATH", str(read))
    check("Hoboken Terminal's light rail under the same roof is listed with it",
          bool(read) and read["lines"] == ["PATH", "HBLR"], str(read))
    check("the walk is the engine's usual estimate", bool(read) and read["walk_mins"] == 6 and read["approx"] is True, str(read))
    check("the published block keeps its four keys", bool(read) and set(read) == {"station", "walk_mins", "lines", "approx"})
    check("New Jersey needs no MTA file at all", (tr.transit_for(hoboken, []) or {}).get("station") == "Hoboken")

    heights = {"borough": "New Jersey", "latitude": 40.7482, "longitude": -74.0498}
    read = tr.transit_for(heights, mta)
    check("out of PATH's reach, the nearest light rail stop is given",
          bool(read) and read["station"] == "2nd Street" and read["lines"] == ["HBLR"] and read["walk_mins"] == 15, str(read))

    harborside = {"borough": "New Jersey", "latitude": 40.7192, "longitude": -74.0345}
    station, meters = tr.walkable_station(harborside, mta)
    nearest_any, nearest_meters = tr._nearest(40.7192, -74.0345, stations)
    check("PATH is named even when a light rail stop is a block closer",
          station["name"] == "Exchange Place" and station["lines"][0] == "PATH"
          and nearest_any["lines"] == ["HBLR"] and nearest_meters < meters, f"{station['name']} at {meters:.0f} m, nearest {nearest_any['name']} at {nearest_meters:.0f} m")

    fort_lee = {"borough": "New Jersey", "latitude": 40.8509, "longitude": -73.9701}
    check("a town with no rail gets no station rather than a far one", tr.transit_for(fort_lee, mta) is None)

    rosebank = {"borough": "Staten Island", "latitude": 40.6137, "longitude": -74.0670}
    read = tr.transit_for(rosebank, mta)
    check("a Staten Island listing is sent to the Staten Island Railway",
          bool(read) and read["station"] == "Clifton" and read["lines"] == ["SI"], str(read))
    check("even with a subway stop nearer across the Narrows",
          tr._nearest(40.6137, -74.0670, mta)[0]["name"] == "Invented Subway Stop")

    bay_ridge_home = {"borough": "Brooklyn", "latitude": 40.6200, "longitude": -74.0300}
    read = tr.transit_for(bay_ridge_home, mta)
    check("a Brooklyn listing is never sent to the Staten Island Railway",
          bool(read) and read["station"] == "Bay Ridge-95 St" and read["lines"] == ["R"], str(read))
    check("a listing with no pin gets no station", tr.transit_for({"borough": "Brooklyn"}, mta) is None)

    source = (ROOT / "scripts" / "build_snapshot.py").read_text()
    check("build_snapshot uses the shore-aware choice and nothing else",
          "transit_for(record, gtfs_stations)" in source and "_nearest_station" not in source)


if __name__ == "__main__":
    test_who_gets_judged()
    test_davids_alerts_stay_his()
    test_the_nine_towns()
    test_new_york_logic_is_untouched()
    test_naming_a_new_jersey_listing()
    test_discovery()
    test_a_search_page_gets_a_second_try()
    test_new_york_records_stay_in_new_york()
    test_what_the_trial_run_caught()
    test_no_walking_on_water()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILED: " + "; ".join(FAILURES))
        sys.exit(1)
    print("\nall coverage tests passed")
