"""Plain words for the sentences the engine writes about a listing.

The engine's own phrasing is written for the people who build it ("Address parsed and
normalized with high confidence"). A renter reads the public feed, so the public lens puts
each known sentence through this table on the way out. Wording only: no score, gate or rule
changes here. A sentence the table does not know passes through unchanged.
"""
from __future__ import annotations

import re
from typing import Any

# Said of every listing in every sweep, so it tells a renter nothing. The clients show real
# freshness themselves from the first-seen date.
DROPPED = (
    re.compile(r"^Fresh listing discovered within the last few hours\.?$", re.I),
    # Not something the engine measures.
    re.compile(r"^Listings at this price move fast in this neighborhood\.?$", re.I),
)

EXACT = {
    "Post gives a street or address to look up": "The post gives an address we can look up",
    "Address parsed and normalized with high confidence": "We found the exact address",
    "Listing includes contact info, description, and media": "The post has photos, a description and a way to reach someone",
    "Building registration appears active in public records": "The building is registered with the city",
    "Building matched to public records with exact address": "We matched this building to city records",
    "Only seen on a single source — verify independently": "We only found this on one site, so double-check it yourself",
    "Risk scores are estimated (not from verified data)": "We could not match the building to city records, so its safety numbers are a guess",
    "Geography flag: address has no street number — likely partial": "The address has no building number, so we cannot pin down the building",
    "Listing type flagged as potentially fraudulent": "This post has signs of a scam",
    "This appears to be a broker solicitation, not a direct listing": "This looks like a broker looking for clients, not a real apartment",
    "Search fit": "Fits the search",
    "Independent-landlord fit": "Small landlord",
    "Building and landlord safety": "Building safety",
    "Rent-stability upside": "Rent protection",
    "Listing quality": "How complete the post is",
    "Authenticity adjustment": "Looks real",
    "Geography adjustment": "Location check",
    "Risk numbers are synthetic here because the building did not resolve cleanly to public records": "The safety numbers are a guess here because we could not match the building to city records",
    "Risk numbers are placeholders here: New Jersey publishes no open violation record to check this building against": "The safety numbers are a guess here because New Jersey does not publish violation records",
    "Confirm the exact unit number, lease term, and whether the apartment is still available": "Ask for the unit number, how long the lease is, and whether it is still available",
    "Ask for the exact move-in amount due at signing and whether any broker fee applies": "Ask exactly how much you pay at signing and whether there is a broker fee",
    "Verify the source contact is authorized to rent the unit": "Make sure the person you are talking to is allowed to rent it out",
    "Verify the full street address independently before sharing personal information": "Get the full street address before you share anything personal",
    "Review the building's open Class C / serious violations before applying": "Look at the building's serious open violations before you apply",
    "Ask about the building's heat and hot-water complaint history": "Ask about past heat and hot water problems",
    "no address provided — vague listing": "No address in the post",
    "public record suggests LLC ownership": "City records show a company owns it",
    "no-fee signal": "The post says no fee",
    "larger-building ownership scale": "It is a larger building",
    "owner-direct listing language": "The post reads like it is from the owner",
    "broker fee listed": "The post lists a broker fee",
    "small-building signal": "It is a small building",
    "management or leasing-office language": "The post reads like it is from a management office",
    "No public-record match yet": "We have not matched this building to city records yet",
    "No regulation clue found in the visible reference layer": "We found no sign of rent stabilization in the records we can see",
    "Building joined through NYC GeoSearch with BBL/BIN-first lookups": "We matched the building using the city's address service",
    "Building-health counts are from HPD and NYC Open Data; unit-level status remains unconfirmed": "The counts cover the whole building and come from city housing records. We cannot confirm this exact apartment",
    "Investigate first": "Look into it first",
    "Check the address on StreetEasy, then reach out if it checks out": "Look up the address, then reach out if it checks out",
    "Better options available": "There are better options",
    "Unclear who's behind this — verify before calling": "We cannot tell who is behind this, so check before you call",
    "Likely owner-direct, good sign": "Probably posted by the owner, which is a good sign",
    "Unclear": "We cannot tell who is behind this",
    "No map-backed building record matched this listing": "We could not place this building on the map from city records",
}

PATTERNS = (
    (re.compile(r"^Overall score ([\d.]+) is the sum of search fit, landlord fit, building safety, stabilization upside, and listing quality$"),
     r"The score of \1 adds up five things: how well it fits the search, the landlord, building safety, rent protection and how complete the post is"),
    (re.compile(r"^Multiple geography flags raised \((\d+)\)$"), "The location details in the post do not agree with each other"),
    (re.compile(r"^Geography flag: ZIP (\d+) belongs to (.+?) but borough is '(.+?)'$"), r"ZIP code \1 is in \2, but the post says \3"),
    (re.compile(r"^owner registered on only (\d+) building\(s\) — single-building owner signal$"), r"The owner is registered on only \1 building(s)"),
    (re.compile(r"^owner registered on (\d+) buildings — portfolio landlord$"), r"The owner is registered on \1 buildings"),
    (re.compile(r"^public record suggests individual owner(?: \(.*\))?$"), "City records show a person owns it"),
    (re.compile(r"^HPD registration current \(within \d+ years?\)$"), "The city registration is up to date"),
    (re.compile(r"^HPD registration recent \(within (\d+) years?\)$"), r"The city registration was updated in the last \1 years"),
    (re.compile(r"^clean building record \((\d+) complaints?, (\d+) open violations?, (\d+) litigation\)$"), r"Clean record: \1 complaints, \2 open violations, \3 court cases"),
    (re.compile(r"^moderate building record \((\d+) complaints?, (\d+) violations?\)$"), r"Some record: \1 complaints, \2 violations"),
    (re.compile(r"^co-op building \(class [A-Z0-9]+\) — rental offered in a cooperative$"), "It is a co-op building"),
    (re.compile(r"^Building in pre-war ZIP \(\d+\)(?:,| and) HPD-registered.*$"), "This is an older, registered building. Rent stabilization is possible but not confirmed"),
    (re.compile(r"^GeoSearch resolved this building in (.+)$"), r"City records place this building in \1"),
    (re.compile(r"^Neighborhood corrected to (.+?) from the building's map record \(source listing said (.+)\)$"), r"City records place this building in \1. The post said \2"),
)

_LABEL = re.compile(r"^([A-Za-z][A-Za-z \-]+?)(: -?[\d.]+)$")


def phrase(text: str) -> str | None:
    """One sentence in plain words. None when the sentence should not be shown at all."""
    stripped = text.strip()
    if any(rule.match(stripped) for rule in DROPPED):
        return None
    core = stripped.rstrip(".")
    stop = "." if stripped.endswith(".") else ""
    if core in EXACT:
        return EXACT[core] + stop
    label = _LABEL.match(core)                      # "Search fit: 24.5"
    if label and label.group(1) in EXACT:
        return EXACT[label.group(1)] + label.group(2) + stop
    for rule, replacement in PATTERNS:
        if rule.match(core):
            return rule.sub(replacement, core) + stop
    return stripped


def _sentences(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=\.)\s+", text.strip()) if part]


def prose(text: str) -> str:
    """A run of sentences, with the engine's "Note: a; b; c" tail kept as a tail."""
    head, mark, tail = text.partition("Note:")
    said = [plain for plain in (phrase(part) for part in _sentences(head)) if plain]
    out = " ".join(said)
    if mark:
        notes = [plain for plain in (phrase(part.strip().rstrip(".")) for part in tail.split(";") if part.strip()) if plain]
        if notes:
            out = (out + " " if out else "") + "Note: " + "; ".join(notes) + "."
    return out


LIST_FIELDS = frozenset({
    "trust_strengths", "trust_caveats", "score_explanation_lines",
    "what_to_verify_before_applying", "landlord_reason_summary",
})
PROSE_FIELDS = frozenset({
    "why_this_listing", "rent_stabilized_notes", "public_record_notes", "next_move",
    "owner_read", "neighborhood_verification_note",
})


def plain_field(key: str, value: Any) -> Any:
    """The public wording of one listing field. Other fields come back untouched."""
    if key in LIST_FIELDS and isinstance(value, list):
        return [plain for plain in (phrase(item) for item in value if isinstance(item, str)) if plain]
    if key in PROSE_FIELDS and isinstance(value, str):
        return prose(value) or None
    return value
