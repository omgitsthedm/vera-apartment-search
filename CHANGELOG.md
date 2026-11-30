# VERA Platform — Version History

The canonical changelog for the whole platform: engine (this repo),
dashboard (`nyc-apartment-search-dashboard`), and the littlefightnyc.com
mount. Every change wave gets an entry here; the current version lives in
`VERSION` and is stamped into every published snapshot (`app.version`).

Component prefixes: **engine** · **dashboard** · **site** (littlefightnyc.com) · **ops** (scheduling/infra).

---

## 1.5.0 — 2026-11-27 · "Both Banks"

The public coverage grows from four boroughs to all five, plus the nine New
Jersey towns that face Manhattan: Jersey City, Hoboken, Weehawken, Union City,
West New York, Guttenberg, North Bergen, Edgewater, and Fort Lee. Approved by
David on 2026-11-27.

The engine now judges every listing inside that coverage, not only the ones in
David's private target neighborhoods (`"evaluation_scope": "coverage"` in
`configs/user_preferences.json`). His target list is untouched and keeps its
other jobs: it still earns the search-fit points, and his own email alerts
still go out only for his own neighborhoods. Set the scope back to
`"neighborhoods"`, or remove the key, to restore the old behaviour.

A New Jersey listing can be published and read, but it cannot earn a
recommendation. A recommendation needs a building matched to a public record,
and New Jersey publishes no open record the engine can match. Those listings
top out at "manual review" and say why.

### engine
- Craigslist discovery adds the Staten Island (`stn`) and New Jersey (`jsy`)
  sub-area feeds. Both are sampled like Queens and the Bronx. The wide-net
  floor rises from 8 to 18 results per feed so that two new feeds do not halve
  the Queens and Bronx sample; the daily result budget goes from about 250 to
  about 284.
- The New Jersey feed covers all of North Jersey, so a posting is kept only
  when its own map pin sits inside a covered town. Town boundaries are
  vendored at `config/geo/nj_shore_towns.json` (NJ Office of GIS municipal
  boundaries, ~22 m) and rebuilt by `scripts/build_nj_shore_polygons.py`.
- `config/nta_lookup.py` gains `jersey_town_at()` and `is_jersey_listing()`.
  The towns are kept out of the NTA set on purpose, so "Union City" can never
  match the target "Union Square" or widen the target boroughs.
- A New Jersey listing is named for its town and published with borough
  "New Jersey". `scripts/public_lens.py` admits it by coordinates only, and
  the payload audit rejects New Jersey outside the nine towns.
- New York machinery stays in New York. A New Jersey address is never sent to
  NYC GeoSearch, which would answer with its nearest New York building. New
  Jersey listings get no rent-stabilization signal, and their checklist asks
  about the town's rent control office and the landlord's New Jersey
  registration statement instead.
- New `tests/test_coverage_scope.py`, added to CI. `tests/test_public_lens.py`
  and `tests/test_source_honesty.py` now state the new coverage.

- Who gets judged. `config/nta_lookup.py` gains `in_coverage()`,
  `evaluates_whole_coverage()` and `in_evaluation_area()`. The private target
  list used to do two jobs, choosing where David hunts and deciding which
  listings were judged at all. With the scope set to coverage the second job
  moves to the public coverage. Widening never narrows: anything the private
  list judged is still judged. `normalize_listings.py` and
  `enrich_listings.py` use the new check, and `send_alerts.py` filters to the
  private list so David's inbox does not change.
- Trains do not cross water. A straight line put a listing by Hoboken
  Terminal 35 minutes' walk from Houston St on the 1 train, across the Hudson.
  `config/transit_reach.py` now picks
  the station by the shore a listing stands on: PATH and the Hudson-Bergen
  Light Rail for New Jersey, the Staten Island Railway for Staten Island, the
  subway everywhere else. PATH is named when one is within a 20 minute walk,
  even if a light rail stop is closer. The 25 New Jersey stations are vendored
  at `config/geo/nj_shore_stations.json` from the Port Authority's GTFS feed
  and NJ TRANSIT's own GIS layer, rebuilt by
  `scripts/build_nj_shore_stations.py`. Published line codes: `PATH`, `HBLR`,
  `SI`.
- A New Jersey row now carries borough "New Jersey" from normalization on,
  set from its map pin, instead of an empty borough.
- A craigslist search page gets one retry. In the trial a Staten Island search
  answered HTTP 400 once and the identical request succeeded after that.
  Without the retry that one blip removed the whole feed from a sweep.

### one building, not one tax lot (2026-11-28)
A tax lot can hold many buildings, and the record join used to read a whole
lot as one building.

- `scripts/refresh_public_records.py` now identifies a single HPD building
  before it reads any record: by BIN, or by the exact house number and street
  on the lot. When it cannot name one building, the answer is `no_match` and
  carries no building numbers. GeoSearch must resolve the address to exactly
  one building with the same house number and street, in the listing's
  borough when that is known.
- Open violations are counted with `violationstatus='Open'`. Complaints are
  counted by distinct complaint ID. The 311 heat and bedbug counts are read
  by lot, so they are only filled when the lot holds one building. Otherwise
  they stay empty and the listing gets no HPD risk score.
- A matched row carries `record_evidence_version` 2 (`EVIDENCE_VERSION` in
  `config/record_identity.py`). `scripts/enrich_listings.py` only joins a
  listing to a version-2 matched row, by borough and address or by BIN, and
  refuses the join when two keys point at different buildings. The record
  cache is keyed the same way, and entries written by the older parser are
  treated as stale (`PARSER_VERSION` is `exact-building-v2`).
- `scripts/public_lens.py` publishes `record_evidence_version`,
  `hpd_complaints_3y` and `owner_source`. A row that is not a version-2 match
  loses its building numbers before it is published, and a "matched" status on
  it is published as `partial_address_only`.
- The daily drop archive and David's email alerts skip a low-confidence
  listing, and skip a New York listing without a version-2 record and both
  risk scores.
- New `tests/test_record_identity.py`, added to CI.

### more on the record
- `scripts/refresh_public_records.py` asks seven more NYC Open Data sources for
  each matched building (`fetch_more_records`): marshal evictions, the owner's
  bedbug filing, rodent inspections, active elevator and boiler violations,
  open lead paint violations, the tax lien sale list (single-building lots
  only) and HPD's Alternative Enforcement and no-harassment lists. A source
  that fails leaves its fields absent, never zero, and never costs the match.
- The fields (`MORE_RECORD_FIELDS` in `config/record_identity.py`) are copied
  onto the listing and published by `scripts/public_lens.py` on version-2
  matched rows only. No score, gate or weight reads them.
- Cached building records fill these fields as the weekly cache refreshes.

### publishing
- The engine keeps publishing the sanitized `public.json`, `archive.json` and
  `meta.json` to the public `feed` branch. A plan to publish the edition to a
  private account service was cancelled by David on 2026-11-28 and its
  publisher script was removed before release.
- The nightly sweep no longer uploads the snapshot as a workflow artifact. The
  snapshot is the pre-lens file and this repository is public.

### what the trial run caught
A contained trial (scratch folder, nothing published, mailed or scheduled) read
real Staten Island and Jersey City postings end to end for the first time. It
found three wrong facts, none of them about geography, and all three were
already reaching the public feed for New York listings:

- "12ft by 12ft" was published as a 12 square foot apartment.
  `extract_square_feet` took the first number followed by "ft" anywhere on the
  page. It now needs craigslist's own "ft²" markup or the words people use for
  an area, and `plausible_square_feet()` drops any size under 80 or over
  10,000 square feet at normalization, whatever the source. The discovery
  `PARSER_VERSION` is `2026-11-27a`.
- "Partial address match found in public records" was printed on every listing
  whose address matched nothing. The status behind it, `partial_address_only`,
  means the post gave an address and no record matched. The line now reads
  "Post gives a street or address to look up".
- "Risk numbers are synthetic here" never printed on a first scoring pass.
  `score_explanation_lines()` read the flag off the listing
  before the caller had set it. The flag is now passed in. For New Jersey the
  line and the caveat say the real reason: the state publishes no open
  violation record, so the building is not graded.

### site
- The website stays public and is the product. The iPhone app reads the same
  public feed. There are no accounts and no private service.
- The website half is in progress on its own branch of the website repository,
  `claude/vera-coverage-20261127`, not merged and not deployed. Its job is to
  admit Staten Island and the nine towns, use New Jersey's rules on New Jersey
  listings, never walk a listing across water to a station, and stop grading
  buildings that matched no record.
- Release order: this engine change first, then the website, then the app.
  The website's and the app's new rule counts a building record as matched
  only when the row carries `record_evidence_version` 2, and the live feed
  carries no version yet. The website ships after the engine has published a
  version-2 edition. See `VERA-HANDOFF.md`.

---

## 1.4.0 — 2026-08-08 · "One Public Home"

VERA is now one Little Fight NYC demo product in public, with a separate
engine only where privacy and scheduled processing require it.

### engine
- The orphan `feed` branch remains the sanitized upstream source and carries
  exactly `public.json`, `archive.json`, and `meta.json` through the canonical
  `public_lens` privacy boundary.
- Local autonomous runners no longer sync or deploy a dashboard. They record
  publication as external and preserve their discovery, notification, and
  enrichment work.
- The historical local publisher and its standalone health entry point are
  hard-disabled. A static regression test rejects their reintroduction into
  active runner, config, or workflow code.

### site
- `https://littlefightnyc.com/vera/` is the sole public product and canonical
  URL.
- Browser code reads one first-party contract:
  `/vera/data/public.json`, `/vera/data/archive.json`, and
  `/vera/data/meta.json`. Little Fight's exact rewrites connect that contract
  to the sanitized upstream feed.

### ops
- The former dashboard checkout and dedicated VERA hosting project are
  historical, nondeployable records rather than live product surfaces.
- The stale Desktop/OpenClaw schedule installer is hard-disabled, its tracked
  templates are removed, and status/removal helpers now enumerate the actual
  daily, nightly, watchdog, and weekly agent set. No loaded agent was changed.
- The private/raw engine stays in its canonical Code checkout so no owner-only
  data enters the Little Fight repository or hosting property.
- VERA requires no dedicated hosting project, hosting credential, or personal
  access token.

---

## 1.3.0 — 2026-08-04 · "The Cloud Publishes, and Says What It Cannot See"

The fourth release. VERA had been finding real listings in the cloud every
night and burying every one of them in a 7-day artifact nothing could read;
the live feed only refreshed when a laptop happened to be awake. This wave
made the cloud the product, then spent the rest of its time finding out
what the product had been quietly getting wrong.

### engine
- **Cloud publish needs no secret.** The nightly sweep force-pushes its feed
  to an orphan `feed` branch, served by raw.githubusercontent with CORS
  open, using only the automatic `GITHUB_TOKEN`. The Netlify token gate is
  gone and no PAT exists — settled determination, recorded in
  `SOURCE_OF_TRUTH.md`.
- **One privacy boundary.** `scripts/public_lens.py` is now the single
  implementation; the dashboard imports it. Verified byte-identical on all
  three payloads before the switch. `audit_public_payload()` refuses to
  publish a payload carrying personal fields.
- **Sources stop asserting success.** All nineteen discovery functions wrote
  `status: "ok"` unconditionally, and the published feed carried streeteasy
  as healthy with zero listings. Status now derives from each run's own
  query outcomes, history-free, so it is right on a machine's first run.
- **The cloud has a memory.** `state/` is gitignored, so every run started
  from nothing — silently disabling cloned-photo detection, price history
  and day-over-day changes. Fourteen stores now persist through the Actions
  cache, deliberately not a branch: that data has not passed the public lens
  and the repo is public.
- **The enrichment layer runs in the cloud at all.** Price memory, photo
  fingerprints and JustFix landlord portfolios had never once executed there.
- **The neighbourhood gate had three faults.** The target list was passed
  through the street-address normaliser, so "Upper East Side" became
  `upper e side` and five of forty-two targets could never match; a
  confidently wrong source label survived unchallenged; and NYC's reused
  names let Flushing pass as Murray Hill.
- **Sources were asked for less than the hunt wanted.** Five of nine carried
  a stale $2,500 cap against a $3,000 ceiling. Every listing shortlisted
  after the fix sat in that missing band.
- **The result budget goes where the targets are.** Craigslist returns
  everything in one request; the engine kept 225 of 1,147 and spent half its
  detail fetches on boroughs holding no target neighbourhood. Reallocated
  85/15: in-target listings 81 → 136 at the same request count.
- **Fairness.** All three forensic tells scored a landlord's own ordinary
  behaviour as fraud — one owner reusing a photo, a template or a leasing
  phone across their own buildings. They now suppress only when both sides
  have a known owner and the owners match.
- **A rate-limited geocoder is retried, not dropped.** 429 was treated like a
  malformed address, costing the listing its BBL and leaving it with the
  synthetic risk scores that make it unrecommendable.
- **Measured and rejected:** reverse-geocoding craigslist map pins returned
  the correct house number 0 times out of 24. Craigslist offsets pins by
  design. Written up in `docs/proposals/`.

### site
- **The app takes the freshest feed, not the first to answer.** It also
  turned out the pipeline fallback had never worked — no CORS header — so
  VERA had one origin while appearing to have two.
- **An LLC is paperwork, not a corporation.** Owner classification used to
  read any LLC as Corporate, which in New York mislabels a family with one
  walk-up. It now uses JustFix building count.
- **The owner's record moved to the Owner tab**, from Records, where a
  renter looking up their landlord would never find it.
- **VERA says what it cannot see.** The System page publishes its own
  verification reach — 13% of the net — and the large-landlord skew that
  comes with it, computed live so it cannot drift into a comforting fiction.
- **The 87% it cannot verify get the tools anyway.** Six public records,
  offered on any unverified listing with a plain sentence on why VERA could
  not do it, plus write-in lines on the printed field kit for the address
  the renter gets at the door.
- Receipts read every origin and distinguish an outage from an empty
  archive; counters settle instead of freezing at zero in a background tab;
  the suite now asserts no sideways scroll on all eight routes.

### ops
- **Zero spend, verified.** Actions is unmetered because the repo is public;
  the cache sits at 613MB against a 10GB limit; the Hugging Face classifier
  runs on the runner's own CPU with no API bill. If the repo ever goes
  private, Actions starts metering — flag it first.
- Email alerts descoped by the owner. The code is config-absent-safe and
  simply stays dormant.

---

## 1.2.0 — 2026-08-04 · "The Verification Layer Tells the Truth"

The campaign that rebuilt VERA around a public product, then spent the
last stretch finding out why its core output was empty. Both causes were
in the plumbing, not the market.

### engine
- **Empty drop, cause 1: no retry on city outages.** A sweep's building
  lookups all returned HTTP 503, so no listing earned a BBL, risk scores
  fell back to the synthetic 50/45 defaults, `has_synthetic_risk_scores()`
  flagged every survivor and the scorer correctly refused to recommend
  anything. An earlier sweep the same day matched 17 buildings; the only
  difference was upstream weather. `read_json_url` now retries 5xx and
  timeouts with backoff (1.5s/3s/6s) and still raises 4xx immediately.
- **Empty drop, cause 2: borough-as-neighborhood.** 189 of 248 listings
  carried a borough ("Brooklyn") in the neighborhood field, so the cheap
  filter rejected them as "outside target neighborhoods" and they never
  reached a city-record lookup at all. `config/nta_lookup.py` resolves
  those coordinates to the true NTA2020 neighborhood, and both filters now
  match compound city names ("Upper East Side-Lenox Hill-Roosevelt
  Island", "East Harlem (South)") that exact matching could never hit.
  **Verification coverage 18 → 51 listings per sweep.** Target list
  unchanged; out-of-area listings still fail.
- **Full-city geography.** `build_nta_polygons.py` derives all 197
  residential NTAs from DCP NTA2020 (simplified ~22m, 167KB), replacing a
  70-hood focus subset. Borough-only resolution 62 → 167.
- **records_health** published end-to-end so a dead verification layer is
  never mistaken for a quiet day.
- **Forensic tells now count** (approved weights): relist −10, contact
  reuse −15, description clone −25, photo clone −20, capped −45, each
  deduction named on the listing.
- **Photo forensics**: perceptual hashing catches re-uploaded stolen
  photos; provenance scanning reads C2PA/XMP/EXIF generator markers as
  fact. An ML classifier was deliberately declined — see
  `docs/proposals/ai-photo-detection.md`.
- **Real transit**: MTA GTFS static supplies 496 stations and scheduled
  ride times, so commute minutes are quoted rather than invented.
- **Cloud-daily proven**: the full pipeline discovered 233 listings on
  GitHub runners (94% of local yield). Craigslist's API serves datacenter
  IPs fine; only renthop/leasebreak refuse.
- **Source honesty**: nybits, nooklyn and Housing Connect answered 200
  with JavaScript shells and yielded zero while reading green. Disabled
  with an explicit status; per-source `record_count` now published.
- Email-alert ingestion and Reddit OAuth are wired and config-absent-safe,
  awaiting credentials.

### site
- Ground-up rebuild: the daily drop, Steward Grades cited to HPD/DOB/311,
  Receipts archive, printable field kit, corrections channel, fair-housing
  statement, move-in ledger.
- **A real map**: MapLibre GL over OpenFreeMap vector tiles, listings as
  living markers, the hand-drawn city kept as offline fallback.
- One spring-based motion language across every surface, reduced-motion
  respected throughout.
- 89 in-page acceptance checks.

### ops
- Sanctioned cloud sweep runs daily on GitHub Actions; cloud publish
  awaits repository secrets.

---

## 1.1.0 — 2026-07-23 · "The Reviewed Building"

### engine
- **openigloo source rebuilt** (lost with the `~/Projects` copy in June, existed in no surviving code). Server-rendered unit cards carry everything VERA needs, so discovery costs one request per borough with zero detail fetches. Verification yield: **52 records** across Manhattan/Brooklyn/Queens/Bronx with 100% field coverage (address, zip, beds/baths, photos), two spot-checked against their live detail pages.
- The rebuild captures openigloo's signature signal the old adapter never had: **tenant building-review scores** (25 of 52 rated), **rent-stabilized / good-cause / verified badges** (35 flagged), and **price-drop detection** from struck-through prices (11 found). These flow into the record body, amenities, and a rent-stabilization hint.
- Groundwork: the StreetEasy React Flight parser was generalized (`_next_flight_stream` / `_next_flight_chunks`) for reuse across Next.js sources.

---

## 1.0.3 — 2026-07-23 · "Right Borough"

### engine
- Neighborhood labels corrected from the map, not the ad: when GeoSearch confidently resolves a building somewhere other than the listing's claimed neighborhood, the resolved place wins ("East Village" was being stamped on a Rosedale, Queens house because source hints echo the search query). Original hint preserved in `neighborhood_raw`; correction noted on the record.

---

## 1.0.2 — 2026-07-23 · "Pictures or It Didn't Happen"

### engine
- Photos now actually reach the shortlist: `normalize_listings.py` parsed `image_urls` from raw records but never emitted them — the field existed in every downstream schema, permanently empty, in every era of the pipeline. One line; the 1.0.1 extraction work now flows end-to-end.

---

## 1.0.1 — 2026-07-23 · "Wide Net"

### engine
- craigslist expanded city-wide: all five boroughs queried (was Manhattan+Brooklyn), 50 results/query — 228 records in verification (MN 49 / BK 50 / QN 48 / BX 50 / SI 31). Fixed a silent scope bug: `user_preferences.json` borough filter was overriding catalog discovery scope; catalog now defines the net, prefs only trim text-query noise.
- Listing photos restored: full-size images extracted (thumbnail-free, deduped, capped at 6) — 87% coverage in verification; StreetEasy photos flow through the Flight parser; RentHop JSON-LD images confirmed wired.

---

## 1.0.0 — 2026-07-23 · "Resurrection"

The day VERA became a platform. Full audit → rebuild → public launch in one wave.

### ops
- Engine consolidated at `~/Code/Personal/vera-apartment-search` (off iCloud, TCC-safe), first-ever git remote (private GitHub).
- launchd schedule restored: nightly 23:00 / daily 08:00 / weekly Sun 19:00 ET, once-per-ET-date guards; stale-run watchdog (Mac notification + ntfy phone push at >30h).
- Netlify data feed renamed `vera-pipeline` (was `nyc-apartment-search-vera`); littlefightnyc.com proxies from it — feed = loading dock, never a destination.
- Root-caused and fixed the silent publish gate: archive-era `.env` exported a dead `VERA_ROOT`; runners and publish now re-assert the checkout path after env load.

### engine
- **Ownership layer (new)**: HPD registration contacts + PLUTO + portfolio estimation resolve real `owner_name`/`owner_type` (individual / LLC / HDFC) per building; co-op detection via PLUTO building classes; GeoSearch unit-strip retry for higher BBL match rates. "Private landlord" is now records-driven, not text-guessed.
- craigslist scraper rebuilt on the `sapi` JSON endpoint (old HTML search was a dead JS shell): 0 → 59 records, borough-scoped queries, scam-price de-obfuscation.
- StreetEasy scraper rebuilt for React Flight streaming markup: 0 → 4 records (thin market at the $2,500 cap is real, documented).
- Big-three sources restored to daily cadence (hourly cadence had orphaned them); dead HDC source honestly disabled; ollama made optional (deterministic mode).
- Deterministic/free mode: `OPENAI_API_KEY` unset by runners; enrichment runs rules-only. Platform cost: $0/month.
- ntfy nightly digest (`notify_digest.py`) + zero-dependency `vera` MCP server (shortlist/listing/changes/status) registered for Claude sessions.

### dashboard
- Complete rebuild as branded mission control (commit `4742fdf`): radar-sweep insignia, token system, IBM Plex self-hosted, nav rail (Overview · Shortlist · Map · Intel · How it works · Ops), dossier deep links (`#/listing/<uid>`), self-hosted Leaflet map, lens dials that re-rank client-side, truth-telling Ops preserved.
- Payload split: `hunt.json` (full, `?full=1`) / `public.json` (default — landlord contacts, personal notes, and watchlist editorial stripped) / `dashboard.json` (ops, lazy).

### site
- **littlefightnyc.com/vera launched** — the platform's canonical front door and the first live entry in the "personal builds as public examples" program. Static mount in `app/public/vera/`, data proxied live from vera-pipeline, `/VERA` normalized, sitewide CSP passed without exceptions.

### Known gaps at 1.0.0
- Listing photos not yet extracted by rebuilt scrapers (fix in flight).
- craigslist queries limited to Manhattan/Brooklyn (borough expansion in flight).
- openigloo source (14 records in June) not yet rebuilt; nybits/nooklyn/housing_connect yield zero.
- Portfolio estimates null for 1–2 family homes (no HPD registration requirement — expected).
- Shortlist rebuilding from scratch post-resurrection; June-scale depth (~25 visible) returns as nightly runs accumulate.

---

## Prehistory (0.x, unversioned)

- **0.3** · 2026-04-01 → 06-30 — `~/Projects` era: nightly/daily/weekly production, 12 sources, ~140 records/night, 59k-record June peak. Killed mid-flight by the Jun-30 home-folder sweep; schedulers disabled Jul-3; survived only in a Jul-16 archive.
- **0.2** · 2026-03-26/27 — VERA proper: git repo, 6-dataset public-records vetting, scoring engine, publish guards. Broken by macOS TCC on the iCloud Desktop 3 days later.
- **0.1** · 2026-03-17 — `apartment_hunter` prototype (OpenClaw era).
