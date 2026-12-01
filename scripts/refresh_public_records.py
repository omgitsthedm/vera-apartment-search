#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.record_identity import EVIDENCE_VERSION, MORE_RECORD_FIELDS, address_key, street_key, valid_bin
from config.nta_lookup import is_jersey_listing
from config.paths import (VERA_ROOT as ROOT, DEDUPED_DIR as DEDUPED_ROOT, LOG_DIR as LOG_ROOT,
    REFERENCE_DIR as REFERENCE_ROOT, LEGACY_STATE_DIR as STATE_ROOT)

from workflow_support import (
    borough_code,
    borough_name,
    building_address,
    canonical_text,
    ensure_dir,
    infer_borough,
    latest_file,
    normalize_borough,
    read_json,
    state_path_or_latest,
    utc_now_iso,
    utc_stamp,
    write_json,
    write_text,
)

RUN_STAMP = utc_stamp()
LOOKBACK_START = (datetime.now(timezone.utc) - timedelta(days=365 * 3)).strftime("%Y-%m-%dT00:00:00")
CACHE_TTL_HOURS = 24 * 7
PARSER_VERSION = "exact-building-v2"

GEOSEARCH_URL = "https://geosearch.planninglabs.nyc/v2/search"
REQUEST_HEADERS = {
    "User-Agent": "VERA-ApartmentSearch/2.0",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
}

DATASETS = {
    "buildings": "https://data.cityofnewyork.us/resource/kj4p-ruqc.json",
    "complaints": "https://data.cityofnewyork.us/resource/ygpa-z7cr.json",
    "violations": "https://data.cityofnewyork.us/resource/wvxf-dwi5.json",
    "registrations": "https://data.cityofnewyork.us/resource/tesw-yqqr.json",
    "litigation": "https://data.cityofnewyork.us/resource/59kj-x8nc.json",
    "complaints_311": "https://data.cityofnewyork.us/resource/erm2-nwe9.json",
    "registration_contacts": "https://data.cityofnewyork.us/resource/feu5-w2e2.json",
    "pluto": "https://data.cityofnewyork.us/resource/64uk-42ks.json",
    # More on the record: shown to the renter, never scored.
    "evictions": "https://data.cityofnewyork.us/resource/6z8x-wfk4.json",
    "bedbug_filings": "https://data.cityofnewyork.us/resource/wz6d-d3jb.json",
    "rodent_inspections": "https://data.cityofnewyork.us/resource/p937-wjvj.json",
    "dob_violations": "https://data.cityofnewyork.us/resource/3h2n-5cm9.json",
    "tax_liens": "https://data.cityofnewyork.us/resource/9rz4-mjek.json",
    "alternative_enforcement": "https://data.cityofnewyork.us/resource/hcir-3275.json",
    "harassment_list": "https://data.cityofnewyork.us/resource/bzxi-2tsw.json",
}

# PLUTO building classes that identify cooperative buildings.
COOP_BLDG_CLASSES = ("C6", "C8", "D0", "D4")

# Suffixes that mark a PLUTO ownername as a business entity rather than a person.
CORPORATE_NAME_TOKENS = (
    " LLC", " L.L.C", " CORP", " INC", " LP", " L.P", " TRUST", " ASSOC",
    " REALTY", " MGMT", " MANAGEMENT", " HOLDINGS", " PARTNERS", " GROUP",
    " ESTATES", " PROPERTIES", " EQUITIES", " VENTURES", " CAPITAL",
)


def load_deduped_rows() -> list[dict[str, Any]]:
    state = read_json(STATE_ROOT / "current_deduped.json", default={})
    path = state_path_or_latest(state.get("deduped_path"), DEDUPED_ROOT, "deduped_listings_*.json")
    if not path:
        path = latest_file(DEDUPED_ROOT, "deduped_listings_*.json")
    if not path:
        raise FileNotFoundError("No deduped dataset found")
    return read_json(path, default=[])


def read_cache() -> dict[str, Any]:
    return read_json(REFERENCE_ROOT / "building_intel_cache.json", default={}) or {}


def write_cache(cache: dict[str, Any]) -> None:
    write_json(REFERENCE_ROOT / "building_intel_cache.json", cache)


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def cache_is_fresh(entry: dict[str, Any]) -> bool:
    refreshed_at = parse_iso(entry.get("lookup_refreshed_at"))
    if entry.get("parser_version") != PARSER_VERSION or not refreshed_at:
        return False
    return refreshed_at >= datetime.now(timezone.utc) - timedelta(hours=CACHE_TTL_HOURS)


def read_json_url(url: str, timeout: int = 30, attempts: int = 4) -> Any:
    """Fetch JSON, retrying transient upstream failures.

    The city's endpoints return 5xx in bursts. Without a retry a single
    blip wipes out the whole sweep's verification layer: every lookup
    fails, no listing gets a BBL, risk scores fall back to synthetic
    defaults, and the scorer — correctly — refuses to recommend anything.
    That is exactly how 2026-08-03's 15:02 run produced an empty drop
    while 11:00 matched 17 buildings. Retry 5xx/timeouts with backoff;
    a genuine 4xx still raises immediately (a bad address should not be
    retried).

    429 and 408 are the exceptions. "Too Many Requests" is not a bad
    address, it is the server asking us to wait, and it was being treated
    like a 400 and dropped on the spot. That costs the listing its BBL, so
    its risk scores fall back to the synthetic 50/45 and the scorer will
    never recommend it — the empty-drop failure at single-listing scale.
    Found on 2026-08-04: 337 E 77th St, a clean Upper East Side address
    that GeoSearch resolves to BBL 1014520016 on the exact query VERA
    builds, came back partial_address_only with hpd_risk_score 50.0. The
    day's sourcing work roughly doubled how many listings reach this
    lookup, which makes being rate-limited far more likely than it was.

    Retry-After is honoured when the server sends it, capped so a long
    header cannot stall the sweep.
    """
    RETRYABLE_4XX = {408, 429}
    request = urllib.request.Request(url, headers=REQUEST_HEADERS)
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code < 500 and exc.code not in RETRYABLE_4XX:
                raise
            if exc.code in RETRYABLE_4XX and attempt < attempts - 1:
                try:
                    wait = float(exc.headers.get("Retry-After") or 0)
                except (TypeError, ValueError):
                    wait = 0.0
                if wait > 0:
                    time.sleep(min(wait, 20.0))
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                insecure_context = ssl._create_unverified_context()
                with urllib.request.urlopen(request, timeout=timeout, context=insecure_context) as response:
                    return json.load(response)
        if attempt < attempts - 1:
            time.sleep(1.5 * (2 ** attempt))  # 1.5s, 3s, 6s
    raise last_exc if last_exc else RuntimeError(f"unreachable: {url}")


def socrata_request(url: str, params: dict[str, str], *, timeout: int = 30, attempts: int = 4) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    return read_json_url(f"{url}?{query}", timeout=timeout, attempts=attempts)


def count_query(url: str, where_clause: str, expression: str = "count(*)", **request_options: int) -> int:
    rows = socrata_request(url, {"$select": f"{expression} as n", "$where": where_clause}, **request_options)
    return int(rows[0]["n"])


def first_row_query(url: str, select_clause: str, where_clause: str) -> dict[str, Any] | None:
    rows = socrata_request(url, {"$select": select_clause, "$where": where_clause, "$limit": "1"})
    return rows[0] if rows else None


def _day(value: Any) -> str | None:
    text = str(value or "")
    return text[:10] if len(text) >= 10 else None


def equipment_violation_counts(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Active lift and boiler violations. DOB writes the status into the category:
    "V-DOB VIOLATION - ACTIVE" is open; "V*-... Resolved" and "V*-... DISMISSED" are closed."""
    elevator = boiler = 0
    for row in rows:
        if not str(row.get("violation_category") or "").upper().endswith("ACTIVE"):
            continue
        kind = str(row.get("violation_type") or "").upper()
        elevator += "ELEVATOR" in kind
        boiler += "BOILER" in kind
    return elevator, boiler


# The extra records are shown, never scored, so they must never hold the sweep up. Each is
# asked once with a short wait. A source that fails this many times in a row is left alone
# for the rest of the run; its fields stay absent and fill in on a later sweep.
MORE_REQUEST = {"timeout": 12, "attempts": 1}
MORE_SOURCE_STRIKES = 3
_more_failures: dict[str, int] = {}


def fetch_more_records(building_id: str, bin_value: str | None, bbl: str | None, unique_lot: bool) -> dict[str, Any]:
    """Seven more city records about one building. Each source is asked on its own:
    a source that fails leaves its fields absent (unknown), never zero, and never
    breaks the building match. None of these feed a score."""
    out: dict[str, Any] = {}
    # These values are written into query text, so each must be exactly what it claims to be.
    building_id = str(building_id or "")
    if not building_id.isdigit():
        return out
    bin_value = valid_bin(bin_value)

    def ask(name: str, fill) -> None:
        if _more_failures.get(name, 0) >= MORE_SOURCE_STRIKES:
            return
        try:
            fill()
            _more_failures[name] = 0
        except Exception as exc:  # one slow city endpoint must not cost the building its record
            _more_failures[name] = _more_failures.get(name, 0) + 1
            if _more_failures[name] == MORE_SOURCE_STRIKES:
                print(f"[records] more-record source {name} is not answering; skipping it for the rest of this run")
            else:
                print(f"[records] more-record source {name} failed for building {building_id}: {type(exc).__name__}")

    def evictions() -> None:
        if bin_value:
            out["evictions_3y"] = count_query(
                DATASETS["evictions"],
                f"bin='{bin_value}' AND residential_commercial_ind='Residential' AND executed_date >= '{LOOKBACK_START}'", **MORE_REQUEST)

    def bedbugs() -> None:
        rows = socrata_request(DATASETS["bedbug_filings"], {
            "$select": "infested_dwelling_unit_count,filing_date", "$where": f"building_id='{building_id}'",
            "$order": "filing_date DESC", "$limit": "1"}, **MORE_REQUEST)
        if rows and str(rows[0].get("infested_dwelling_unit_count") or "").isdigit():
            out["bedbug_filing_infested_units"] = int(rows[0]["infested_dwelling_unit_count"])
            out["bedbug_filing_date"] = _day(rows[0].get("filing_date"))

    def rodents() -> None:
        if not bin_value:
            return
        rows = socrata_request(DATASETS["rodent_inspections"], {
            "$select": "result,inspection_date", "$where": f"bin='{bin_value}' AND inspection_type='Initial'",
            "$order": "inspection_date DESC", "$limit": "1"}, **MORE_REQUEST)
        if rows and rows[0].get("result"):
            out["rodent_inspection_result"] = str(rows[0]["result"])
            out["rodent_inspection_date"] = _day(rows[0].get("inspection_date"))

    def equipment() -> None:
        if not bin_value:
            return
        rows = socrata_request(DATASETS["dob_violations"], {
            "$select": "violation_type,violation_category", "$where": f"bin='{bin_value}'", "$limit": "1000"}, **MORE_REQUEST)
        out["elevator_violations_open"], out["boiler_violations_open"] = equipment_violation_counts(rows)

    def lead() -> None:
        # The full phrase: a bare "LEAD" also matches "DOOR LEADING TO BASEMENT".
        out["lead_violations_open"] = count_query(
            DATASETS["violations"],
            f"buildingid='{building_id}' AND violationstatus='Open' AND novdescription like '%LEAD-BASED PAINT%'", **MORE_REQUEST)

    def liens() -> None:
        # The lien sale list is kept by tax lot, so it is read only when the lot holds one building.
        borough_id, block, lot = bbl_parts(bbl)
        if not (unique_lot and borough_id and block and lot):
            return
        rows = socrata_request(DATASETS["tax_liens"], {
            "$select": "month,cycle,water_debt_only",
            "$where": f"borough='{borough_id}' AND block='{block}' AND lot='{lot}'",
            "$order": "month DESC", "$limit": "1"}, **MORE_REQUEST)
        if rows and len(str(rows[0].get("month") or "")) >= 7:
            out["tax_lien_list_month"] = str(rows[0]["month"])[:7]
            out["tax_lien_list_cycle"] = str(rows[0].get("cycle") or "Lien sale list")
            out["tax_lien_water_only"] = str(rows[0].get("water_debt_only") or "").upper().startswith("Y")

    def enforcement() -> None:
        rows = socrata_request(DATASETS["alternative_enforcement"], {
            "$select": "current_status,aep_start_date", "$where": f"building_id='{building_id}'",
            "$order": "aep_start_date DESC", "$limit": "1"}, **MORE_REQUEST)
        if rows and rows[0].get("current_status"):
            out["aep_status"] = str(rows[0]["current_status"])
            out["aep_since"] = _day(rows[0].get("aep_start_date"))
        out["conh_listed"] = count_query(DATASETS["harassment_list"], f"building_id='{building_id}'", **MORE_REQUEST) > 0

    for name, fill in (("evictions", evictions), ("bedbug filings", bedbugs), ("rodent inspections", rodents),
                       ("dob equipment", equipment), ("lead paint", lead), ("tax liens", liens), ("enforcement lists", enforcement)):
        ask(name, fill)
    return {key: value for key, value in out.items() if value is not None}


def bbl_parts(bbl: str | None) -> tuple[str | None, str | None, str | None]:
    text = str(bbl or "").strip()
    if len(text) != 10 or not text.isdigit():
        return None, None, None
    return text[:1], text[1:6].lstrip("0") or "0", text[6:].lstrip("0") or "0"


def borough_text_from_id(boro_id: str | None) -> str | None:
    if not boro_id:
        return None
    mapping = {
        "1": "MANHATTAN",
        "2": "BRONX",
        "3": "BROOKLYN",
        "4": "QUEENS",
        "5": "STATEN ISLAND",
    }
    return mapping.get(str(boro_id))


def build_block_lot_where(block: str | None, lot: str | None, borough_text: str | None) -> str | None:
    if not block or not lot or not borough_text:
        return None
    return f"block='{block}' AND lot='{lot}' AND boro='{borough_text}'"


def geosearch_lookup(listing: dict[str, Any]) -> dict[str, Any]:
    """Forward geocode, from the address the poster wrote.

    DO NOT "improve" this by falling back to GeoSearch's reverse endpoint
    when the address is thin. The listing's own lat/lon is right there and
    the endpoint works, so it is a tempting three-line change — it was
    measured on 2026-08-04 and it is wrong.

    Craigslist offsets its map pins by design. Against 24 records that
    carried BOTH a full street-number address and a pin, reverse geocoding
    returned the correct house number **0 times**; 17 landed on the right
    street at the wrong building and 7 on a different street entirely, all
    within 40 m. 950 Nostrand Ave resolved to 370 Graham Avenue.

    A BBL obtained that way would attach a real building's violations,
    litigation and landlord record to an apartment that is not in it — and
    a wrong verification looks exactly like a right one, while a missing one
    is visible and honest. Full measurement:
    docs/proposals/reverse-geocoding-craigslist-pins.md

    The coordinates are still used, for the thing they are accurate enough
    for: resolving the neighbourhood (config/nta_lookup.py).
    """
    # NYC GeoSearch only knows New York City. Handed "221 Washington St,
    # Hoboken" it returns its nearest New York guess with full confidence, and
    # that building's violations would then be published as this one's. New
    # Jersey publishes no equivalent open record, so the honest answer for a
    # New Jersey listing is no building record at all.
    if is_jersey_listing(listing):
        return {
            "query_text": "",
            "lookup_status": "no_match",
            "match_type": "not_applicable_new_jersey",
        }
    address = listing.get("address_normalized") or listing.get("address_raw")
    neighborhood = listing.get("neighborhood")
    borough = listing.get("borough") or infer_borough(neighborhood, listing.get("zip"))
    query_parts = [part for part in [address, neighborhood, borough, "New York NY"] if part]
    query_text = ", ".join(str(part) for part in query_parts)
    if not street_key(address):
        return {
            "query_text": "",
            "lookup_status": "insufficient_address",
        }

    query = urllib.parse.urlencode({"text": query_text, "size": "5"})
    payload = read_json_url(f"{GEOSEARCH_URL}?{query}")
    features = payload.get("features") or []
    if not features and address:
        # Unit designators ("#1B", "Apt 4", "Unit 2F") routinely sink the
        # geocoder — retry once with the street address stripped down.
        bare = re.sub(r"\s*(#|\bapt\.?\b|\bunit\b|\bste\.?\b)\s*\S+", "", str(address), flags=re.I).strip(" ,")
        if bare and bare.lower() != str(address).lower():
            retry_parts = [part for part in [bare, neighborhood, borough, "New York NY"] if part]
            retry_text = ", ".join(str(part) for part in retry_parts)
            retry_query = urllib.parse.urlencode({"text": retry_text, "size": "5"})
            payload = read_json_url(f"{GEOSEARCH_URL}?{retry_query}")
            features = payload.get("features") or []
            if features:
                query_text = retry_text
    if not features:
        return {
            "query_text": query_text,
            "lookup_status": "no_match",
        }

    wanted = street_key(address)
    wanted_borough = normalize_borough(borough)
    exact = {}
    for feature in features:
        props = feature.get("properties") or {}
        key = street_key(f"{props.get('housenumber') or ''} {props.get('street') or ''}")
        local = normalize_borough(props.get("borough"))
        pad = (props.get("addendum") or {}).get("pad") or {}
        if key == wanted and local and (not wanted_borough or local == wanted_borough):
            exact[(local, pad.get("bbl"), pad.get("bin"))] = feature
    if len(exact) != 1:
        return {"query_text": query_text, "lookup_status": "no_match"}
    top = next(iter(exact.values()))
    props = top.get("properties") or {}
    addendum = ((props.get("addendum") or {}).get("pad") or {})
    coords = ((top.get("geometry") or {}).get("coordinates") or [None, None])
    return {
        "query_text": query_text,
        "lookup_status": "matched",
        "match_confidence": props.get("confidence"),
        "match_type": props.get("match_type"),
        "resolved_label": props.get("label"),
        "resolved_name": props.get("name"),
        "resolved_street": props.get("street"),
        "resolved_housenumber": props.get("housenumber"),
        "resolved_postalcode": props.get("postalcode"),
        "resolved_borough": props.get("borough"),
        "resolved_neighborhood": props.get("neighbourhood"),
        "latitude": coords[1] if len(coords) > 1 else None,
        "longitude": coords[0] if coords else None,
        "bbl": addendum.get("bbl"),
        "bin": addendum.get("bin"),
        "pad_version": addendum.get("version"),
    }


def _person_name(row: dict[str, Any]) -> str:
    return " ".join(p for p in [str(row.get("firstname") or "").strip(), str(row.get("lastname") or "").strip()] if p)


def _looks_corporate(name: str) -> bool:
    upper = f" {name.upper()}"
    return any(token in upper for token in CORPORATE_NAME_TOKENS)


def fetch_ownership(bbl: str | None, registration_id: str | None) -> dict[str, Any]:
    """Resolve real owner identity from HPD registration contacts + PLUTO.

    Returns owner_name / owner_type ('individual' | 'llc' | 'coop_hdfc'),
    owner_source, owner_portfolio_estimate (registration count sharing the
    same owner identity, '50' means 50+), unit_count, is_coop, coop_class.
    All Socrata calls go through the shared cached helpers.
    """
    out: dict[str, Any] = {
        "owner_name": None,
        "owner_type": None,
        "owner_source": None,
        "owner_portfolio_estimate": None,
        "unit_count": None,
        "is_coop": False,
        "coop_class": None,
    }

    # --- PLUTO: unit count, building class (co-op detection), owner fallback
    pluto_row = None
    bbl_digits = re.sub(r"\D", "", str(bbl or ""))
    if bbl_digits:
        rows = socrata_request(
            DATASETS["pluto"],
            {
                "$select": "ownername,unitsres,bldgclass,yearbuilt",
                "$where": f"bbl={bbl_digits}",
                "$limit": "1",
            },
        )
        pluto_row = rows[0] if rows else None
    if pluto_row:
        try:
            out["unit_count"] = int(float(pluto_row.get("unitsres") or 0)) or None
        except (TypeError, ValueError):
            pass
        bldgclass = str(pluto_row.get("bldgclass") or "").upper()
        if any(bldgclass.startswith(c) for c in COOP_BLDG_CLASSES):
            out["is_coop"] = True
            out["coop_class"] = bldgclass

    # --- HPD registration contacts: authoritative owner identity
    corporate_name = None
    individual_name = None
    head_officer = None
    if registration_id:
        contacts = socrata_request(
            DATASETS["registration_contacts"],
            {
                "$select": "type,corporationname,firstname,lastname",
                "$where": f"registrationid='{registration_id}'",
                "$limit": "20",
            },
        )
        for row in contacts:
            ctype = str(row.get("type") or "").strip().lower()
            if ctype == "corporateowner" and not corporate_name:
                corporate_name = str(row.get("corporationname") or "").strip() or _person_name(row) or None
            elif ctype in ("individualowner", "jointowner") and not individual_name:
                individual_name = _person_name(row) or None
            elif ctype == "headofficer" and not head_officer:
                head_officer = _person_name(row) or None

    if corporate_name:
        upper = corporate_name.upper()
        out["owner_type"] = "coop_hdfc" if "HDFC" in upper else "llc"
        out["owner_name"] = corporate_name
        out["owner_source"] = "hpd_registration_contacts"
    elif individual_name:
        out["owner_type"] = "individual"
        out["owner_name"] = individual_name
        out["owner_source"] = "hpd_registration_contacts"
    elif head_officer:
        # A head officer with no corporate owner reads as a person-run building.
        out["owner_type"] = "individual"
        out["owner_name"] = head_officer
        out["owner_source"] = "hpd_head_officer"
    elif pluto_row and str(pluto_row.get("ownername") or "").strip():
        pluto_owner = str(pluto_row["ownername"]).strip()
        out["owner_name"] = pluto_owner
        out["owner_source"] = "pluto_ownername"
        if "HDFC" in pluto_owner.upper():
            out["owner_type"] = "coop_hdfc"
        else:
            out["owner_type"] = "llc" if _looks_corporate(pluto_owner) else "individual"

    # --- Portfolio estimate: how many registered buildings share this owner?
    portfolio_where = None
    if corporate_name:
        safe = corporate_name.replace("'", "''")
        portfolio_where = f"upper(corporationname)='{safe.upper()}'"
    elif out["owner_name"] and out["owner_source"] in ("hpd_registration_contacts", "hpd_head_officer"):
        parts = out["owner_name"].split()
        if len(parts) >= 2:
            first = parts[0].replace("'", "''").upper()
            last = " ".join(parts[1:]).replace("'", "''").upper()
            portfolio_where = f"upper(firstname)='{first}' AND upper(lastname)='{last}'"
    if portfolio_where:
        rows = socrata_request(
            DATASETS["registration_contacts"],
            {
                "$select": "registrationid",
                "$where": portfolio_where,
                "$group": "registrationid",
                "$limit": "50",
            },
        )
        if rows:
            out["owner_portfolio_estimate"] = len(rows)

    return out


def address_where_clauses(geo: dict[str, Any], listing: dict[str, Any]) -> dict[str, str | None]:
    resolved_borough = geo.get("resolved_borough") or borough_name(
        normalize_borough(listing.get("borough")) or infer_borough(listing.get("neighborhood"), listing.get("zip"))
    )
    housenumber = str(geo.get("resolved_housenumber") or "").strip()
    street = str(geo.get("resolved_street") or "").strip()
    if resolved_borough:
        resolved_borough = str(resolved_borough).upper()

    address_where = None
    complaint_where = None
    if housenumber and street and resolved_borough:
        address_where = (
            f"housenumber='{housenumber}' AND streetname='{street}' AND boro='{resolved_borough}'"
        )
        complaint_where = (
            f"house_number='{housenumber}' AND street_name='{street}' AND borough='{resolved_borough}'"
        )
    return {
        "address_where": address_where,
        "complaint_where": complaint_where,
        "resolved_borough": resolved_borough,
    }


def live_reference_from_sources(listing: dict[str, Any], geo: dict[str, Any]) -> dict[str, Any]:
    bbl = str(geo.get("bbl") or "").strip()
    bin_value = str(geo.get("bin") or "").strip()
    borough_id, block, lot = bbl_parts(bbl)
    borough_text = borough_text_from_id(borough_id)
    fields = "buildingid,registrationid,boro,bin,housenumber,streetname,block,lot"
    lot_where = build_block_lot_where(block, lot, borough_text)
    building_row = None
    if valid_bin(bin_value):
        by_bin = socrata_request(DATASETS["buildings"], {"$select": fields, "$where": f"bin='{bin_value}'", "$limit": "2"})
        if len(by_bin) == 1:
            row = by_bin[0]
            if not lot_where or (row.get("boro"), str(row.get("block")), str(row.get("lot"))) == (borough_text, block, lot):
                building_row = row
    lot_rows = []
    if lot_where:
        limit = 2 if building_row else 1000
        lot_rows = socrata_request(DATASETS["buildings"], {"$select": fields, "$where": lot_where, "$limit": str(limit)})
        if not building_row and len(lot_rows) < limit:
            desired = street_key(f"{geo.get('resolved_housenumber') or ''} {geo.get('resolved_street') or ''}")
            matches = [row for row in lot_rows if desired and street_key(f"{row.get('housenumber')} {row.get('streetname')}") == desired]
            if len(matches) == 1:
                building_row = matches[0]
    building_id = (building_row or {}).get("buildingid")
    if not building_id:
        return {"lookup_status": "no_match", "lookup_refreshed_at": utc_now_iso(), "parser_version": PARSER_VERSION,
                "building_address": listing.get("address_normalized") or listing.get("address_raw"),
                "borough_resolved": normalize_borough(geo.get("resolved_borough")), "bbl": bbl or None,
                "notes": "No individual HPD building could be identified."}
    bin_value = valid_bin(building_row.get("bin"))
    unique_lot = len(lot_rows) == 1 and lot_rows[0].get("buildingid") == building_id
    registration_rows = socrata_request(DATASETS["registrations"], {
        "$select": "registrationid,lastregistrationdate,zip,bin", "$where": f"buildingid='{building_id}'",
        "$order": "lastregistrationdate DESC", "$limit": "1"})
    registration_row = registration_rows[0] if registration_rows else None
    complaints_where = f"building_id='{building_id}' AND received_date >= '{LOOKBACK_START}'"
    complaint_count = count_query(DATASETS["complaints"], complaints_where, "count(distinct complaint_id)")

    violations_base = f"buildingid='{building_id}'"

    total_violations = 0
    open_violations = 0
    serious_violations = 0
    serious_open_violations = 0
    if violations_base:
        total_violations = count_query(
            DATASETS["violations"],
            f"{violations_base} AND novissueddate >= '{LOOKBACK_START}'",
        )
        open_violations = count_query(
            DATASETS["violations"],
            f"{violations_base} AND violationstatus='Open'",
        )
        serious_violations = count_query(
            DATASETS["violations"],
            f"{violations_base} AND class='C' AND novissueddate >= '{LOOKBACK_START}'",
        )
        serious_open_violations = count_query(
            DATASETS["violations"],
            f"{violations_base} AND class='C' AND violationstatus='Open'",
        )

    litigation_where = f"buildingid='{building_id}' AND caseopendate >= '{LOOKBACK_START}'"
    litigation_count = count_query(DATASETS["litigation"], litigation_where)
    heat_count = None
    bedbug_count = None
    if unique_lot:
        heat_count = count_query(
            DATASETS["complaints_311"],
            f"bbl='{bbl}' AND complaint_type='HEAT/HOT WATER' AND created_date >= '{LOOKBACK_START}'",
        )
        bedbug_count = count_query(
            DATASETS["complaints_311"],
            f"bbl='{bbl}' AND lower(descriptor) LIKE '%bedbug%' AND created_date >= '{LOOKBACK_START}'",
        )

    ownership = fetch_ownership(
        bbl,
        (registration_row or {}).get("registrationid") or (building_row or {}).get("registrationid"),
    )

    # A geocoder handed a weak address will happily return a park, a school,
    # or a playground — 2026-08-04's reference layer held "morningside pg"
    # (NYC Dept of Parks), "st nicholas pg s" and "hamilton heights school"
    # among its 29 matches. No listing had picked one up yet, but a park's
    # violation file must never be able to attach to an apartment and be
    # printed as that building's record. Reject matches whose HPD owner is a
    # government parks or education agency; NYCHA stays, because NYCHA
    # buildings are genuinely residential.
    _owner = str(
        (registration_row or {}).get("ownername")
        or (building_row or {}).get("ownername")
        or (registration_row or {}).get("owner_name")
        or ""
    ).upper()
    _non_residential_owner = any(
        token in _owner
        for token in ("PARKS AND RECREATION", "DEPARTMENT OF PARKS", "DEPT OF PARKS",
                      "DEPARTMENT OF EDUCATION", "DEPT OF EDUCATION", "BOARD OF EDUCATION")
    )
    if _non_residential_owner:
        return {
            "building_address": building_address(listing.get("address_normalized") or ""),
            "lookup_status": "no_match",
            "lookup_source": "nyc_geosearch_plus_open_data",
            "lookup_refreshed_at": utc_now_iso(),
            "parser_version": PARSER_VERSION,
            "notes": (
                f"GeoSearch resolved this address to a non-residential property owned by "
                f"'{_owner.title()}' — a park or school, not an apartment building. Rejected "
                "rather than attach its record to a listing."
            ),
        }

    more_records = fetch_more_records(str(building_id), bin_value, bbl, unique_lot)

    lookup_status = "matched"
    notes = (
        "Building joined through NYC GeoSearch with BBL/BIN-first lookups. "
        "Building-health counts are from HPD and NYC Open Data; unit-level status remains unconfirmed."
    )

    return {
        "building_address": building_address(
            f"{geo.get('resolved_housenumber') or ''} {geo.get('resolved_street') or ''}".strip()
            or geo.get("resolved_name")
            or listing.get("address_normalized")
            or listing.get("address_raw")
        ),
        "lookup_status": lookup_status,
        "record_evidence_version": EVIDENCE_VERSION,
        "single_building_lot": unique_lot,
        "lookup_source": "nyc_geosearch_plus_open_data",
        "lookup_refreshed_at": utc_now_iso(),
        "parser_version": PARSER_VERSION,
        "bbl": bbl or None,
        "bin": bin_value or None,
        "buildingid": building_id or (building_row or {}).get("buildingid"),
        "registrationid": (registration_row or {}).get("registrationid") or (building_row or {}).get("registrationid"),
        "registration_signal": "registered" if (registration_row or {}).get("registrationid") or (building_row or {}).get("registrationid") else "not found",
        "lastregistrationdate": (registration_row or {}).get("lastregistrationdate"),
        "owner_name": ownership.get("owner_name"),
        "owner_type": ownership.get("owner_type"),
        "owner_source": ownership.get("owner_source"),
        "owner_portfolio_estimate": ownership.get("owner_portfolio_estimate"),
        "unit_count": ownership.get("unit_count"),
        "is_coop": ownership.get("is_coop"),
        "coop_class": ownership.get("coop_class"),
        "zip": (registration_row or {}).get("zip") or geo.get("resolved_postalcode") or listing.get("zip"),
        "borough_resolved": normalize_borough(geo.get("resolved_borough")) or normalize_borough(listing.get("borough")) or infer_borough(listing.get("neighborhood"), listing.get("zip")),
        "resolved_borough": geo.get("resolved_borough"),
        "resolved_neighborhood": geo.get("resolved_neighborhood"),
        "geosearch_query": geo.get("query_text"),
        "geosearch_match_confidence": geo.get("match_confidence"),
        "geosearch_match_type": geo.get("match_type"),
        "geosearch_label": geo.get("resolved_label"),
        "latitude": geo.get("latitude"),
        "longitude": geo.get("longitude"),
        "hpd_complaints_3y": complaint_count,
        "hpd_open_violations": open_violations,
        "hpd_total_violations_3y": total_violations,
        "serious_violations_3y": serious_violations,
        "serious_open_violations": serious_open_violations,
        "heat_hot_water_complaints_3y": heat_count,
        "bedbug_reports_3y": bedbug_count,
        "litigation_count_3y": litigation_count,
        "court_signal": (
            "no housing litigation found in the last 3 years"
            if litigation_count == 0
            else f"{litigation_count} housing-litigation record(s) found in the last 3 years"
        ),
        "notes": notes,
        **more_records,
    }


def cache_key_for(reference: dict[str, Any]) -> str | None:
    if value := valid_bin(reference.get("bin")):
        return f"bin:{value}"
    return address_key(normalize_borough(reference.get("borough_resolved")), reference.get("building_address"))


def listing_cache_key(listing: dict[str, Any], geo: dict[str, Any]) -> str | None:
    if value := valid_bin(geo.get("bin")):
        return f"bin:{value}"
    borough = normalize_borough(geo.get("resolved_borough") or listing.get("borough"))
    return address_key(borough, listing.get("address_normalized") or listing.get("address_raw"))


def should_refresh(listing: dict[str, Any]) -> tuple[bool, str]:
    if not (listing.get("cheap_filter_passed") or listing.get("qualification_passed")):
        return False, "cheap_filter_failed"
    if not (listing.get("address_normalized") or listing.get("address_raw")):
        return False, "missing_address"
    return True, "ok"


# The whole stage must finish well inside the nightly job's time limit, whatever the
# city's data service is doing. 40 minutes by default; VERA_RECORDS_BUDGET_SECONDS overrides.
DEFAULT_STAGE_BUDGET_SECONDS = 40 * 60


def lookup_priority(listing: dict[str, Any]) -> int:
    """Which listings get the stage's time first. Lower runs sooner.

    Only an address with a building number can be matched to a building, so those go first.
    When the city's service is slow and the budget runs out, the listings left unchecked are
    the ones that could not have matched anyway. Order only: no listing is skipped by this.
    """
    address = str(listing.get("address_normalized") or listing.get("address_raw") or "").strip()
    if not should_refresh(listing)[0]:
        return 2
    return 0 if re.match(r"^\d+[A-Za-z]?(-\d+)?\s+\S", address) else 1


def stage_budget_seconds(environ: dict[str, str] | None = None) -> float:
    import os
    raw = (os.environ if environ is None else environ).get("VERA_RECORDS_BUDGET_SECONDS", "")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return float(DEFAULT_STAGE_BUDGET_SECONDS)
    return value if value > 0 else float(DEFAULT_STAGE_BUDGET_SECONDS)


def deferred_reference(listing: dict[str, Any]) -> dict[str, Any]:
    """A building the stage ran out of time to check. Not a match, and it carries no numbers."""
    return {
        "building_address": building_address(listing.get("address_normalized") or listing.get("address_raw")),
        "lookup_status": "deferred",
        "lookup_source": "nyc_geosearch_plus_open_data",
        "lookup_refreshed_at": utc_now_iso(),
        "parser_version": PARSER_VERSION,
        "notes": "The record check ran out of time in this sweep. This building is checked on the next one.",
    }


def refresh_record(listing: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
    should_run, reason = should_refresh(listing)
    if not should_run:
        return {
            "building_address": building_address(listing.get("address_normalized") or listing.get("address_raw")),
            "lookup_status": "skipped",
            "lookup_source": "nyc_geosearch_plus_open_data",
            "lookup_refreshed_at": utc_now_iso(),
            "parser_version": PARSER_VERSION,
            "notes": f"Skipped expensive building lookup: {reason}.",
        }

    geo = geosearch_lookup(listing)
    cache_key = listing_cache_key(listing, geo)
    if cache_key and geo.get("lookup_status") == "matched":
        cached = cache.get(cache_key)
        if isinstance(cached, dict) and cache_is_fresh(cached):
            return {**cached, "lookup_cache_status": "hit"}

    if geo.get("lookup_status") != "matched":
        reference = {
            "building_address": building_address(listing.get("address_normalized") or listing.get("address_raw")),
            "lookup_status": "no_match",
            "lookup_source": "nyc_geosearch_plus_open_data",
            "lookup_refreshed_at": utc_now_iso(),
            "parser_version": PARSER_VERSION,
            "geosearch_query": geo.get("query_text"),
            "notes": (
                "New Jersey listing: New York City building records do not apply, "
                "and New Jersey publishes no equivalent open record."
                if geo.get("match_type") == "not_applicable_new_jersey"
                else "GeoSearch could not confidently resolve the listing address."
            ),
        }
    else:
        reference = live_reference_from_sources(listing, geo)
        reference["input_address"] = listing.get("address_normalized") or listing.get("address_raw")

    key = cache_key_for(reference) or cache_key
    if key:
        cache[key] = reference
    return reference


def main() -> int:
    ensure_dir(LOG_ROOT)
    ensure_dir(REFERENCE_ROOT)
    ensure_dir(STATE_ROOT)

    deduped_rows = load_deduped_rows()
    cache = read_cache()

    refreshed_rows: list[dict[str, Any]] = []
    log_lines: list[str] = []
    seen_keys: set[str] = set()
    started = time.monotonic()
    budget = stage_budget_seconds()
    deferred = 0

    # Stable sort: within each group the listings keep the order they arrived in.
    deduped_rows = sorted(deduped_rows, key=lookup_priority)

    for index, row in enumerate(deduped_rows, start=1):
        if index % 25 == 0:
            # Progress the log can show, and work a cancelled run does not lose.
            print(f"[records] {index}/{len(deduped_rows)} listings checked in {int(time.monotonic() - started)}s", flush=True)
            write_cache(cache)
        if time.monotonic() - started > budget and should_refresh(row)[0]:
            # Out of time. This building is left unverified in this edition, which is
            # honest, and is checked on the next sweep. It is never given numbers.
            deferred += 1
            refreshed_rows.append(deferred_reference(row))
            continue
        try:
            reference = refresh_record(row, cache)
            ref_key = cache_key_for(reference) or f"addr:{canonical_text(reference.get('building_address'))}"
            if ref_key in seen_keys:
                continue
            seen_keys.add(ref_key)
            refreshed_rows.append(reference)
            log_lines.append(
                f"{reference.get('building_address')}: status={reference.get('lookup_status')} "
                f"bbl={reference.get('bbl', 'n/a')} bin={reference.get('bin', 'n/a')} "
                f"heat={reference.get('heat_hot_water_complaints_3y', 'n/a')} "
                f"bedbug={reference.get('bedbug_reports_3y', 'n/a')} "
                f"serious_open={reference.get('serious_open_violations', 'n/a')}"
            )
        except Exception as exc:  # noqa: BLE001
            fallback_address = building_address(row.get("address_normalized") or row.get("address_raw"))
            refreshed_rows.append(
                {
                    "building_address": fallback_address,
                    "lookup_status": "error",
                    "lookup_source": "nyc_geosearch_plus_open_data",
                    "lookup_refreshed_at": utc_now_iso(),
                    "parser_version": PARSER_VERSION,
                    "notes": str(exc),
                }
            )
            log_lines.append(f"{fallback_address}: error={exc}")

    if deferred:
        print(f"[records] time budget of {int(budget)}s reached: {deferred} building lookups deferred to the next sweep", flush=True)
        log_lines.append(f"time budget reached: {deferred} lookups deferred")

    versioned_path = REFERENCE_ROOT / f"public_records_live_{RUN_STAMP}.json"
    current_path = REFERENCE_ROOT / "current_public_records_live.json"
    log_path = LOG_ROOT / f"refresh_public_records_{RUN_STAMP}.log"

    write_json(versioned_path, refreshed_rows)
    write_json(current_path, refreshed_rows)
    write_cache(cache)
    write_text(
        log_path,
        "\n".join(
            [f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}] {line}" for line in log_lines]
        )
        + "\n",
    )
    write_json(
        STATE_ROOT / "current_public_records_refresh.json",
        {
            "run_stamp": RUN_STAMP,
            "lookback_start": LOOKBACK_START,
            "record_count": len(refreshed_rows),
            "matched_count": sum(1 for row in refreshed_rows if row.get("lookup_status") == "matched"),
            "live_reference_path": str(current_path),
            "versioned_path": str(versioned_path),
            "cache_path": str(REFERENCE_ROOT / "building_intel_cache.json"),
            "log_path": str(log_path),
        },
    )

    print(
        json.dumps(
            {
                "run_stamp": RUN_STAMP,
                "lookback_start": LOOKBACK_START,
                "address_count": len(refreshed_rows),
                "matched_count": sum(1 for row in refreshed_rows if row.get("lookup_status") == "matched"),
                "live_reference_path": str(current_path),
                "versioned_path": str(versioned_path),
                "cache_path": str(REFERENCE_ROOT / "building_intel_cache.json"),
                "log": str(log_path),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
