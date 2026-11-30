"""Keys for an individual building. A tax lot can contain many buildings."""
import re

EVIDENCE_VERSION = 2
ALIASES = dict(zip("STREET AVENUE ROAD DRIVE LANE PLACE COURT BOULEVARD PARKWAY TERRACE NORTH SOUTH EAST WEST".split(),
                   "ST AVE RD DR LN PL CT BLVD PKWY TER N S E W".split()))


def street_key(value):
    street = str(value or "").upper().split(",")[0].replace(".", "")
    street = re.sub(r"\s*(?:#\s*|\b(?:APT|APARTMENT|UNIT|FLOOR|FL|STE|SUITE)\s*#?\s*)[A-Z0-9-]+\b", "", street)
    words = [ALIASES.get(w, w) for w in re.sub(r"\b(\d+)(?:ST|ND|RD|TH)\b", r"\1", street).split()]
    if len(words) < 2 or not re.fullmatch(r"\d+(?:-\d+)?[A-Z]?", words[0]):
        return ""
    return " ".join(words)


def valid_bin(value):
    value = str(value or "")
    return value if re.fullmatch(r"[1-5]\d{6}", value) and not value.endswith("000000") else None


def address_key(borough, address):
    street = street_key(address)
    return f"address:{borough}:{street}" if borough and street else None


# More on the record: seven further city records shown to the renter beside the
# building file. They are evidence to read, never an input to any score.
MORE_RECORD_FIELDS = (
    "evictions_3y", "bedbug_filing_infested_units", "bedbug_filing_date",
    "rodent_inspection_result", "rodent_inspection_date",
    "elevator_violations_open", "boiler_violations_open", "lead_violations_open",
    "tax_lien_list_month", "tax_lien_list_cycle", "tax_lien_water_only",
    "aep_status", "aep_since", "conh_listed",
)
