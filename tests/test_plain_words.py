#!/usr/bin/env python3
"""The public feed speaks in plain words. Synthetic sentences only."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from config.plain_words import phrase, plain_field, prose  # noqa: E402
from public_lens import sanitize_listing  # noqa: E402

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  PASS  " if ok else "  FAIL  ") + name + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(name)


def main() -> None:
    check("an engine sentence becomes a plain one",
          phrase("Address parsed and normalized with high confidence") == "We found the exact address")
    check("a trailing full stop is kept",
          phrase("Investigate first.") == "Look into it first.")
    check("the every-listing fresh line is dropped",
          phrase("Fresh listing discovered within the last few hours.") is None)
    check("a claim the engine does not measure is dropped",
          phrase("Listings at this price move fast in this neighborhood.") is None)
    check("a score line keeps its number",
          phrase("Search fit: 24.5") == "Fits the search: 24.5", str(phrase("Search fit: 24.5")))
    check("a negative adjustment keeps its sign",
          phrase("Geography adjustment: -3") == "Location check: -3", str(phrase("Geography adjustment: -3")))
    check("numbers inside a sentence survive",
          phrase("clean building record (2 complaints, 0 open violations, 0 litigation)")
          == "Clean record: 2 complaints, 0 open violations, 0 court cases")
    check("an internal building id never reaches the reader",
          "12502" not in (phrase("Building in pre-war ZIP (10010), HPD-registered, low building ID (12502) suggests older building — rent stabilization possible.") or ""))
    check("an unknown sentence passes through unchanged",
          phrase("Something the table has never seen.") == "Something the table has never seen.")
    why = prose("Address parsed and normalized with high confidence. Fresh listing discovered within the last few hours. "
                "Note: Only seen on a single source — verify independently; Risk scores are estimated (not from verified data).")
    check("prose keeps the Note tail the clients split on", why.startswith("We found the exact address. Note: "), why)
    check("prose drops the fresh line", "Fresh listing" not in why, why)
    check("a list field is translated item by item",
          plain_field("trust_strengths", ["Fresh listing discovered within the last few hours", "Post gives a street or address to look up"])
          == ["The post gives an address we can look up"])
    check("a field outside the table is untouched", plain_field("title", "Fresh listing discovered within the last few hours") == "Fresh listing discovered within the last few hours")
    row = sanitize_listing({"listing_uid": "listing-test", "next_move": "Investigate first. Check the address on StreetEasy, then reach out if it checks out.",
                            "owner_read": "Unclear who's behind this — verify before calling"})
    check("the public lens applies the plain words", row.get("next_move") == "Look into it first. Look up the address, then reach out if it checks out.", str(row.get("next_move")))
    check("the public lens rewrites the owner line", row.get("owner_read") == "We cannot tell who is behind this, so check before you call", str(row.get("owner_read")))
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED: " + "; ".join(FAILURES))
        raise SystemExit(1)
    print("all plain-words tests passed")


if __name__ == "__main__":
    main()
