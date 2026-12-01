#!/usr/bin/env python3
"""openigloo unit photos: only this unit's photos, largest size, in page order. Synthetic page."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from discover_listings import openigloo_unit_photos  # noqa: E402

FAILURES: list[str] = []
HOST = "https://d15up2qb2e3glz.cloudfront.net/unit-images"


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  PASS  " if ok else "  FAIL  ") + name + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(name)


def img(path: str) -> str:
    return f'<img src="{path}">'


def main() -> None:
    card = f"{HOST}/100-200/09J/photo-a/s/one.webp"
    page = " ".join([
        img(f"{HOST}/100-200/09J/photo-a/s/one.webp"),
        img(f"{HOST}/100-200/09J/photo-a/l/one.webp"),
        img(f"{HOST}/100-200/09J/photo-b/m/two.webp"),
        img(f"{HOST}/100-200/09J/photo-b/s/two.webp"),
        img(f"{HOST}/100-200/11J/photo-z/l/other-unit.webp"),
        img("https://example.com/unit-images/100-200/09J/photo-q/l/elsewhere.webp"),
        img(f"{HOST}/100-200/09J/photo-c/s/three.jpg"),
    ])
    photos = openigloo_unit_photos(page, card)
    check("three photos of this unit are found", len(photos) == 3, str(photos))
    check("the largest size of each photo is chosen",
          photos[:2] == [f"{HOST}/100-200/09J/photo-a/l/one.webp", f"{HOST}/100-200/09J/photo-b/m/two.webp"], str(photos))
    check("another unit's photo is left out", all("/11J/" not in p for p in photos))
    check("a photo from another host is left out", all(p.startswith(HOST) for p in photos))
    check("page order is kept", [p.rsplit("/", 1)[1] for p in photos] == ["one.webp", "two.webp", "three.jpg"])
    check("the limit is honoured", len(openigloo_unit_photos(page, card, limit=2)) == 2)
    check("a page with nothing more keeps the card photo", openigloo_unit_photos("<html></html>", card) == [card])
    flat = f"{HOST}/unit-abc/s/first.webp"
    flat_page = " ".join([img(f"{HOST}/unit-abc/l/first.webp"), img(f"{HOST}/unit-abc/s/second.webp"), img(f"{HOST}/unit-xyz/l/no.webp")])
    got = openigloo_unit_photos(flat_page, flat)
    check("the short path form works too", got == [f"{HOST}/unit-abc/l/first.webp", f"{HOST}/unit-abc/s/second.webp"], str(got))
    check("an address that is not a unit photo is returned untouched",
          openigloo_unit_photos(page, "https://example.com/a.jpg") == ["https://example.com/a.jpg"])
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED: " + "; ".join(FAILURES))
        raise SystemExit(1)
    print("all openigloo photo tests passed")


if __name__ == "__main__":
    main()
