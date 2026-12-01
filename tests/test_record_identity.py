"""Regressions for the HPD building join and for historical and partial editions."""
from pathlib import Path
import sys
from unittest import TestCase, main
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "scripts"), str(root)]
import refresh_public_records as records
from enrich_listings import build_reference_index, reference_for_listing
from public_lens import sanitize_listing


class Records(TestCase):
    def setUp(self):
        self.a = {"buildingid":"997030","housenumber":"409","streetname":"EAST 14 STREET","bin":"1000123","boro":"MANHATTAN","block":"972","lot":"1"}
        self.b = dict(self.a, buildingid="805344", housenumber="18", streetname="STUYVESANT OVAL", bin="1000124")
        self.geo = {"bbl":"1009720001", "resolved_housenumber":"18", "resolved_street":"Stuyvesant Oval","resolved_borough":"Manhattan"}
        self.calls = []
        def request(url, query, **options):
            self.calls.append((url, query))
            if url == records.DATASETS["buildings"]: return [self.a, self.b]
            if url == records.DATASETS["registrations"]: return []
            return [{"n":"33"}]
        self.enterContext(patch.object(records, "socrata_request", side_effect=request))
        self.enterContext(patch.object(records, "fetch_ownership", return_value={}))
        records._more_failures.clear()

    def test_shared_lot_and_exact_count_queries(self):
        reference = records.live_reference_from_sources({}, self.geo)
        self.assertEqual(reference["buildingid"], "805344")
        self.assertIsNone(reference["heat_hot_water_complaints_3y"])
        queries = [q for url,q in self.calls if url == records.DATASETS["violations"] and "LEAD-BASED PAINT" not in q["$where"]]
        self.assertEqual(sum("violationstatus='Open'" in q["$where"] for q in queries), 2)
        self.assertTrue(all("buildingid='805344'" in q["$where"] for q in queries))
        complaints = next(q for url,q in self.calls if url == records.DATASETS["complaints"])
        self.assertEqual(complaints["$select"], "count(distinct complaint_id) as n")

    def test_ambiguous_lot_returns_no_building_metrics(self):
        reference = records.live_reference_from_sources({}, dict(self.geo, resolved_housenumber="99"))
        self.assertEqual(reference["lookup_status"], "no_match")
        self.assertNotIn("serious_open_violations", reference)
        self.assertEqual(len(self.calls), 1)

    def test_legacy_cache_and_conflicting_ids(self):
        self.assertFalse(records.cache_is_fresh({"lookup_refreshed_at":records.utc_now_iso(),"parser_version":"old"}))
        def ref(row, addr):
            return dict(row, lookup_status="matched", record_evidence_version=2, borough_resolved="Manhattan", building_address=addr, bbl="1009720001")
        a, b = ref(self.a, "409 East 14 Street"), ref(self.b, "18 Stuyvesant Oval")
        index = build_reference_index([b,a])
        self.assertIsNone(reference_for_listing({"bbl":a["bbl"]}, index))
        self.assertEqual(reference_for_listing({"borough":"Manhattan","address_normalized":"18 Stuyvesant Oval"}, index), b)
        self.assertIsNone(reference_for_listing({"borough":"Queens","address_normalized":"18 Stuyvesant Oval"}, index))
        self.assertIsNone(reference_for_listing({"borough":"Manhattan","bin":a["bin"],"address_normalized":"18 Stuyvesant Oval"}, index))
        self.assertNotEqual(records.cache_key_for(a), records.cache_key_for(b))

    def test_geocoder_rejects_nearby_or_other_borough(self):
        def feature(number, borough, bin):
            return {"properties":{"housenumber":number,"street":"West 14 Street","borough":borough,"addendum":{"pad":{"bin":bin}}}}
        variants = [feature("44","Manhattan","1000123"),feature("43","Brooklyn","3000123")]
        listing = {"borough":"Manhattan","address_normalized":"43 W 14th St Apt 5"}
        with patch.object(records, "read_json_url", return_value={"features":variants}):
            self.assertEqual(records.geosearch_lookup(listing)["lookup_status"], "no_match")
        with patch.object(records, "read_json_url", return_value={"features":variants+[feature("43","Manhattan","1000124")]}):
            self.assertEqual(records.geosearch_lookup(listing)["bin"], "1000124")

    def test_sanitized_feed_strips_old_numbers_and_keeps_real_zeroes(self):
        row = {"verification_status":"matched_public_records","public_record_lookup_status":"matched","hpd_risk_score":0,
               "serious_open_violations":0,"heat_hot_water_complaints_3y":0,"bedbug_reports_3y":0}
        self.assertNotIn("hpd_risk_score", sanitize_listing(row))
        self.assertEqual(sanitize_listing(row)["verification_status"], "partial_address_only")
        self.assertEqual(sanitize_listing(dict(row,record_evidence_version=2))["hpd_risk_score"], 0)
        self.assertNotIn("hpd_risk_score",sanitize_listing(dict(row,record_evidence_version=2,heat_hot_water_complaints_3y=None)))


    # Rows below are real answers from NYC Open Data on 2026-11-30.
    def test_more_records_are_read_as_the_city_writes_them(self):
        D = records.DATASETS
        def request(url, query, **options):
            self.assertEqual(options, records.MORE_REQUEST)   # asked once, with a short wait
            where = query.get("$where", "")
            if url == D["evictions"]: return [{"n": "2"}]
            if url == D["bedbug_filings"]: return [{"infested_dwelling_unit_count": "0", "filing_date": "2026-08-17T00:00:00.000"}]
            if url == D["rodent_inspections"]: return [{"result": "Failed for Rat Activity and Other Reason", "inspection_date": "2026-10-01T07:59:12.000"}]
            if url == D["dob_violations"]: return [
                {"violation_type": "LBLVIO-LOW PRESSURE BOILER   BOILER  REQUIRED", "violation_category": "V-DOB VIOLATION - ACTIVE"},
                {"violation_type": "E-ELEVATOR   ELEVATORREQUIRED", "violation_category": "V*-DOB VIOLATION - Resolved"},
                {"violation_type": "EVCAT1-ELEVATOR ANNUAL", "violation_category": "V*-DOB VIOLATION - DISMISSED"},
                {"violation_type": "C-CONSTRUCTION", "violation_category": "V-DOB VIOLATION - ACTIVE"}]
            if url == D["violations"]:
                self.assertIn("LEAD-BASED PAINT", where)   # a bare LEAD also matches "DOOR LEADING TO BASEMENT"
                return [{"n": "1"}]
            if url == D["tax_liens"]:
                self.assertIn("borough='3' AND block='2774' AND lot='32'", where)
                return [{"month": "2025-06-01T00:00:00.000", "cycle": "Final Sale", "water_debt_only": "Y"}]
            if url == D["alternative_enforcement"]: return [{"current_status": "AEP Active", "aep_start_date": "2026-02-02T00:00:00.000"}]
            if url == D["harassment_list"]: return [{"n": "0"}]
            raise AssertionError(url)
        with patch.object(records, "socrata_request", side_effect=request):
            more = records.fetch_more_records("284263", "3100128", "3027740032", True)
            shared = records.fetch_more_records("284263", "3100128", "3027740032", False)
        self.assertEqual(more, {
            "evictions_3y": 2, "bedbug_filing_infested_units": 0, "bedbug_filing_date": "2026-08-17",
            "rodent_inspection_result": "Failed for Rat Activity and Other Reason", "rodent_inspection_date": "2026-10-01",
            "elevator_violations_open": 0, "boiler_violations_open": 1, "lead_violations_open": 1,
            "tax_lien_list_month": "2025-06", "tax_lien_list_cycle": "Final Sale", "tax_lien_water_only": True,
            "aep_status": "AEP Active", "aep_since": "2026-02-02", "conh_listed": False})
        self.assertTrue(set(more) <= set(records.MORE_RECORD_FIELDS))
        # The lien list is kept by tax lot: unread when several buildings share the lot.
        self.assertNotIn("tax_lien_list_month", shared)

    def test_a_failed_source_is_unknown_not_zero_and_never_costs_the_match(self):
        def request(url, query, **options):
            if url == records.DATASETS["evictions"]: return [{"n": "0"}]
            raise TimeoutError("city endpoint down")
        with patch.object(records, "socrata_request", side_effect=request):
            self.assertEqual(records.fetch_more_records("1", "1000123", "1009720001", True), {"evictions_3y": 0})

    def test_more_records_never_put_unchecked_text_into_a_query(self):
        with patch.object(records, "socrata_request", side_effect=AssertionError("no query may run")):
            self.assertEqual(records.fetch_more_records("1' OR '1'='1", "1000123", "1009720001", True), {})
        seen = []
        with patch.object(records, "socrata_request", side_effect=lambda url, q, **options: seen.append(q.get("$where", "")) or [{"n": "0"}]):
            records.fetch_more_records("42", "1' OR 1=1", "bad-bbl", True)
        self.assertFalse([w for w in seen if "OR 1=1" in w or "bad-bbl" in w])

    def test_more_records_publish_only_on_a_matched_building_and_never_score(self):
        more = {"evictions_3y": 2, "bedbug_filing_infested_units": 0, "bedbug_filing_date": "2026-08-17",
                "rodent_inspection_result": "Passed", "rodent_inspection_date": "2026-10-01", "elevator_violations_open": 0,
                "boiler_violations_open": 1, "lead_violations_open": 0, "tax_lien_list_month": "2025-06",
                "tax_lien_list_cycle": "Final Sale", "tax_lien_water_only": True, "aep_status": "AEP Active",
                "aep_since": "2026-02-02", "conh_listed": False}
        row = dict(more, public_record_lookup_status="matched", record_evidence_version=2,
                   heat_hot_water_complaints_3y=0, bedbug_reports_3y=0)
        published = sanitize_listing(row)
        for key, value in more.items():
            self.assertEqual(published.get(key), value, key)
        unmatched = sanitize_listing(dict(row, public_record_lookup_status="no_match"))
        self.assertFalse(set(more) & set(unmatched))
        import score_listings, inspect
        self.assertFalse([key for key in more if key in inspect.getsource(score_listings)])


    def test_a_source_that_is_down_is_left_alone_for_the_rest_of_the_run(self):
        calls = []
        def request(url, query, **options):
            calls.append(url)
            raise TimeoutError("city endpoint down")
        with patch.object(records, "socrata_request", side_effect=request):
            for _ in range(records.MORE_SOURCE_STRIKES + 4):
                self.assertEqual(records.fetch_more_records("1", "1000123", "1009720001", True), {})
        # Seven sources (eight requests when all answer): each is tried three times, then never again.
        self.assertEqual(len(calls), 7 * records.MORE_SOURCE_STRIKES)

    def test_the_stage_stops_at_its_time_budget_and_defers_honestly(self):
        self.assertEqual(records.stage_budget_seconds({}), records.DEFAULT_STAGE_BUDGET_SECONDS)
        self.assertEqual(records.stage_budget_seconds({"VERA_RECORDS_BUDGET_SECONDS": "90"}), 90.0)
        self.assertEqual(records.stage_budget_seconds({"VERA_RECORDS_BUDGET_SECONDS": "-5"}), records.DEFAULT_STAGE_BUDGET_SECONDS)
        self.assertEqual(records.stage_budget_seconds({"VERA_RECORDS_BUDGET_SECONDS": "soon"}), records.DEFAULT_STAGE_BUDGET_SECONDS)
        deferred = records.deferred_reference({"address_normalized": "18 Stuyvesant Oval Apt 2"})
        self.assertEqual(deferred["lookup_status"], "deferred")
        self.assertFalse({"hpd_open_violations", "record_evidence_version", "bbl", "bin"} & set(deferred))
        # A deferred row can never be joined to a listing as a building record.
        index = build_reference_index([dict(deferred, borough_resolved="Manhattan")])
        self.assertIsNone(reference_for_listing({"borough": "Manhattan", "address_normalized": "18 Stuyvesant Oval"}, index))

    def test_main_defers_what_it_has_no_time_for_and_saves_its_work(self):
        rows = [{"address_normalized": f"{n} Main St", "cheap_filter_passed": True} for n in range(1, 61)]
        saved = []
        with patch.object(records, "load_deduped_rows", return_value=rows), \
             patch.object(records, "read_cache", return_value={}), \
             patch.object(records, "write_cache", side_effect=lambda cache: saved.append(1)), \
             patch.object(records, "write_json"), patch.object(records, "write_text"), patch.object(records, "ensure_dir"), \
             patch.object(records, "stage_budget_seconds", return_value=-1.0), \
             patch.object(records, "refresh_record", side_effect=AssertionError("no lookup may start after the budget")):
            self.assertEqual(records.main(), 0)
        self.assertGreaterEqual(len(saved), 3)   # every 25 rows, and once at the end

    def test_matchable_addresses_are_checked_first(self):
        ok = {"cheap_filter_passed": True}
        numbered = {**ok, "address_normalized": "224 E 21st St"}
        queens = {**ok, "address_normalized": "31-10 23rd Ave"}
        vague = {**ok, "address_normalized": "East 58th Street and 1st Avenue"}
        filtered = {"address_normalized": "10 Main St"}
        self.assertEqual(records.lookup_priority(numbered), 0)
        self.assertEqual(records.lookup_priority(queens), 0)
        self.assertEqual(records.lookup_priority(vague), 1)
        self.assertEqual(records.lookup_priority(filtered), 2)
        ordered = sorted([vague, filtered, numbered, queens], key=records.lookup_priority)
        self.assertEqual(ordered, [numbered, queens, vague, filtered])   # stable within a group


if __name__ == "__main__":
    main()
