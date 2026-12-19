"""Automated unit & integration tests for Shaadi Seating Solver backend."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lambda_function import DEFAULT_RSVP_SAMPLE, lambda_handler
from parser import parse_whatsapp_rsvp
from seed_data import generate_seed_data
from solver import TABLE_CAPACITY, build_atomic_blocks, solve_seating
from storage import from_dynamo, reset_store_for_tests, to_dynamo


def _http_event(method: str, path: str, body: dict | None = None, qs: dict | None = None) -> dict:
    return {
        "httpMethod": method,
        "path": path,
        "rawPath": path,
        "queryStringParameters": qs or {},
        "body": json.dumps(body) if body is not None else "",
        "requestContext": {"http": {"method": method, "path": path}},
    }


class ShaadiSeatingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._state_path = Path(self._tmpdir.name) / "test_state.json"
        reset_store_for_tests(self._state_path)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_seed_invariants_and_family_size_guardrail(self) -> None:
        tables, guests = generate_seed_data()
        self.assertEqual(len(tables), 40)
        self.assertEqual(sum(t["capacity"] for t in tables), 400)
        self.assertEqual(len(guests), 385)
        self.assertEqual(sum(1 for g in guests if g["elderly"]), 70)
        self.assertEqual(sum(1 for t in tables if t["zone"] == "warm_zone"), 7)
        self.assertEqual(sum(1 for t in tables if t["zone"] == "stage_view"), 8)
        self.assertEqual(sum(1 for t in tables if t["zone"] == "accessible"), 4)
        self.assertEqual(sum(1 for t in tables if t["zone"] == "general"), 21)

        # Patel family has 12 members (> 10) -> must split cleanly into <= 10 sub-blocks
        patel = [g for g in guests if g["family_name"] == "Patel"]
        self.assertEqual(len(patel), 12)
        blocks = build_atomic_blocks(guests, max_block_size=TABLE_CAPACITY)
        for block in blocks:
            self.assertLessEqual(len(block), TABLE_CAPACITY)

    def test_initial_solve_385_guests_zero_hard_violations(self) -> None:
        tables, guests = generate_seed_data()
        result = solve_seating(guests, tables, mode="FULL", sa_iterations=2000)
        metrics = result["metrics"]

        self.assertEqual(metrics["seatedCount"], 385)
        self.assertEqual(metrics["unseatedCount"], 0)
        self.assertEqual(metrics["bufferSeats"], 15)
        self.assertEqual(metrics["hardViolations"], 0, f"Violations: {metrics['violationDetails']}")
        self.assertGreaterEqual(metrics["harmonyScore"], 80.0)

        # Every table stays within capacity 10
        for t in result["tables"]:
            self.assertLessEqual(len(t["seat_guest_ids"]), TABLE_CAPACITY)

    def test_whatsapp_parser_and_symmetric_rivals(self) -> None:
        _, guests = generate_seed_data()
        parsed = parse_whatsapp_rsvp(DEFAULT_RSVP_SAMPLE, guests)
        self.assertEqual(parsed["primary_family"], "Sharma")
        self.assertEqual(parsed["total_guests"], 6)
        self.assertEqual(parsed["elderly_count"], 2)
        self.assertIn("Verma", parsed["matched_rival_families"])
        self.assertGreater(len(parsed["avoid_guest_ids"]), 0)

        verma_ids = {g["guestId"] for g in guests if g["family_name"] == "Verma"}
        self.assertTrue(verma_ids.issubset(set(parsed["avoid_guest_ids"])))

    def test_locked_tables_immutability_and_late_rsvp_flow(self) -> None:
        # Seed -> Solve
        r_seed = lambda_handler(_http_event("POST", "/seed"))
        self.assertEqual(r_seed["statusCode"], 200)
        r_solve = lambda_handler(_http_event("POST", "/solve", {"mode": "FULL"}))
        self.assertEqual(r_solve["statusCode"], 200)
        solved_state = json.loads(r_solve["body"])
        self.assertEqual(solved_state["metrics"]["seatedCount"], 385)
        self.assertEqual(solved_state["metrics"]["hardViolations"], 0)

        # Lock 2 tables (T01 and T09)
        for tid in ("T01", "T09"):
            r_lock = lambda_handler(_http_event("POST", "/toggle-lock", {"tableId": tid, "is_locked": True}))
            self.assertEqual(r_lock["statusCode"], 200)

        before_state = json.loads(lambda_handler(_http_event("GET", "/state"))["body"])
        locked_before = {
            tid: sorted(t["seat_guest_ids"])
            for t in before_state["tables"]
            if (tid := t["tableId"]) in ("T01", "T09")
        }

        # Run Late RSVP (+6 guests, 2 elders, keep away from Verma ji)
        r_late = lambda_handler(_http_event("POST", "/late-rsvp", {"message": DEFAULT_RSVP_SAMPLE}))
        self.assertEqual(r_late["statusCode"], 200)
        after_state = json.loads(r_late["body"])

        self.assertEqual(after_state["metrics"]["seatedCount"], 391)
        self.assertEqual(after_state["metrics"]["bufferSeats"], 9)
        self.assertEqual(after_state["metrics"]["hardViolations"], 0, f"Violations: {after_state['metrics']['violationDetails']}")

        # Locked tables completely untouched
        for tid, expected_gids in locked_before.items():
            tbl = next(t for t in after_state["tables"] if t["tableId"] == tid)
            self.assertEqual(sorted(tbl["seat_guest_ids"]), expected_gids)

        # Warm zone Conflict Alert MUST trigger (72 elderly > 70 warm_zone seats)
        alerts = after_state["metrics"]["conflictAlerts"]
        warm_alert = next((a for a in alerts if a["type"] == "warm_zone_capacity"), None)
        self.assertIsNotNone(warm_alert, f"Expected warm_zone_capacity alert, got {alerts}")
        self.assertIsNotNone(warm_alert["recommendedTableId"])

        # Converting the recommended table to warm_zone adds 10 heated seats and resolves alert
        rec_tid = warm_alert["recommendedTableId"]
        r_conv = lambda_handler(_http_event("POST", "/convert-zone", {"tableId": rec_tid, "zone": "warm_zone"}))
        self.assertEqual(r_conv["statusCode"], 200)
        conv_state = json.loads(r_conv["body"])
        self.assertEqual(conv_state["metrics"]["warmZoneSeats"], 80)

        # Ensure Sharma and Verma never share a table
        sharma_tables = {g["table_id"] for g in after_state["guests"] if g["family_name"] == "Sharma"}
        verma_tables = {g["table_id"] for g in after_state["guests"] if g["family_name"] == "Verma"}
        self.assertTrue(sharma_tables.isdisjoint(verma_tables))

        # Check diff metadata exists
        self.assertEqual(len(after_state["lastDiff"]["newly_seated"]), 6)
        self.assertGreater(len(after_state["lastDiff"]["modified_table_ids"]), 0)

    def test_step_functions_pipeline_and_dynamo_decimals(self) -> None:
        # Decimal round-trip guardrail
        sample = {"harmonyScore": 94.7, "count": 385, "ok": True, "nested": [{"x": 1.25}, {"x": 2.0}]}
        encoded = to_dynamo(sample)
        self.assertIsInstance(encoded["harmonyScore"], Decimal)
        self.assertIsInstance(encoded["nested"][0]["x"], Decimal)
        self.assertTrue(encoded["ok"])
        decoded = from_dynamo(encoded)
        self.assertEqual(decoded["harmonyScore"], 94.7)
        self.assertIsInstance(decoded["nested"][1]["x"], int)
        self.assertEqual(decoded["nested"][1]["x"], 2)

        # Step Functions flow: validate -> optimize -> persist
        lambda_handler(_http_event("POST", "/seed"))
        step1 = lambda_handler({"action": "validate", "eventId": "shaadi-2026", "mode": "FULL"})
        self.assertEqual(step1["action"], "optimize")
        step2 = lambda_handler(step1)
        self.assertEqual(step2["action"], "persist")
        self.assertEqual(step2["metrics"]["hardViolations"], 0)
        step3 = lambda_handler(step2)
        self.assertEqual(step3["metrics"]["seatedCount"], 385)
        self.assertGreaterEqual(step3["version"], 2)

    def test_capacity_overflow_returns_400(self) -> None:
        lambda_handler(_http_event("POST", "/seed"))
        r_over = lambda_handler(
            _http_event("POST", "/late-rsvp", {"message": "BigClan + 19 extra family members (20 total)"})
        )
        self.assertEqual(r_over["statusCode"], 400)
        self.assertIn("Capacity exceeded", json.loads(r_over["body"])["error"])

    def test_cors_options_preflight(self) -> None:
        resp = lambda_handler(_http_event("OPTIONS", "/solve"))
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(resp["headers"]["Access-Control-Allow-Origin"], "*")
        self.assertIn("POST", resp["headers"]["Access-Control-Allow-Methods"])

    def test_import_csv_overlap_tags_vip_and_bidirectional_rivals(self) -> None:
        csv_text = "\n".join([
            "family_name,total_guests,elderly_count,wheelchair_count,is_vip,avoid_families",
            "Sharma Family,4,3,2,true,Verma;UnknownUncle",
            "Verma Family,3,1,0,false,",
            "Kapoor Family,5,0,1,true,Malhotra",
            "Malhotra Family,4,2,0,false,",
        ])
        resp = lambda_handler(_http_event("POST", "/import-csv", {"csv": csv_text}))
        self.assertEqual(resp["statusCode"], 200, resp["body"])
        data = json.loads(resp["body"])

        # Summary & metrics
        self.assertEqual(data["importSummary"]["families_count"], 4)
        self.assertEqual(data["importSummary"]["guests_count"], 16)
        self.assertEqual(data["metrics"]["seatedCount"], 16)
        self.assertEqual(data["metrics"]["hardViolations"], 0)
        self.assertEqual(len(data["tables"]), 40)
        self.assertGreaterEqual(data["version"], 1)

        # Unknown rival emits warning instead of failing
        warnings = data["importSummary"]["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("UnknownUncle", warnings[0])

        # Sharma overlap check: 3 elderly + 2 wheelchair across 4 total -> exactly 1 guest has BOTH
        sharma = [g for g in data["guests"] if g["family_name"] == "Sharma Family"]
        self.assertEqual(len(sharma), 4)
        self.assertEqual(sum(1 for g in sharma if g["elderly"]), 3)
        self.assertEqual(sum(1 for g in sharma if g["wheelchair"]), 2)
        self.assertEqual(sum(1 for g in sharma if g["elderly"] and g["wheelchair"]), 1)
        # VIP applies to every guest in a VIP family row
        self.assertTrue(all(g["vip"] for g in sharma))
        self.assertTrue(all(g["name"].startswith("Sharma Family - Guest ") for g in sharma))

        # Bidirectional rival linking ("Verma" matched "Verma Family")
        verma = [g for g in data["guests"] if g["family_name"] == "Verma Family"]
        sharma_ids = {g["guestId"] for g in sharma}
        verma_ids = {g["guestId"] for g in verma}
        for g in sharma:
            self.assertTrue(verma_ids.issubset(set(g["avoid_guest_ids"])))
        for g in verma:
            self.assertTrue(sharma_ids.issubset(set(g["avoid_guest_ids"])))

        # Ensure Sharma & Verma never share a table
        self.assertTrue({g["table_id"] for g in sharma}.isdisjoint({g["table_id"] for g in verma}))

    def test_import_csv_validation_errors_and_capacity_guardrail(self) -> None:
        # Missing required header
        r_bad_hdr = lambda_handler(_http_event("POST", "/import-csv", {"csv": "name,count\nA,2"}))
        self.assertEqual(r_bad_hdr["statusCode"], 400)
        self.assertIn("missing required column", json.loads(r_bad_hdr["body"])["error"].lower())

        # Invalid row (elderly_count > total_guests) fails fast with row number
        bad_csv = "\n".join([
            "family_name,total_guests,elderly_count,wheelchair_count,is_vip,avoid_families",
            "Good Family,3,1,0,false,",
            "Bad Family,2,5,0,false,",
        ])
        r_bad_row = lambda_handler(_http_event("POST", "/import-csv", {"csv": bad_csv}))
        self.assertEqual(r_bad_row["statusCode"], 400)
        err_msg = json.loads(r_bad_row["body"])["error"]
        self.assertIn("Row 3", err_msg)
        self.assertIn("elderly_count", err_msg)

        # Over capacity (401 > 400) via JSON array returns HTTP 400 and does not save
        r_over = lambda_handler(_http_event("POST", "/import-csv", {
            "families": [
                {"family_name": "Clan A", "total_guests": 201, "elderly_count": 0, "wheelchair_count": 0, "is_vip": False, "avoid_families": ""},
                {"family_name": "Clan B", "total_guests": 200, "elderly_count": 0, "wheelchair_count": 0, "is_vip": False, "avoid_families": ""},
            ]
        }))
        self.assertEqual(r_over["statusCode"], 400)
        self.assertIn("401", json.loads(r_over["body"])["error"])
        state_after = json.loads(lambda_handler(_http_event("GET", "/state"))["body"])
        self.assertEqual(state_after["metrics"]["totalGuests"], 0)

    def test_add_family_full_then_late_rsvp_with_lock(self) -> None:
        # 1. Cold start /add-family runs FULL solve
        r1 = lambda_handler(_http_event("POST", "/add-family", {
            "family_name": "Verma Family",
            "total_guests": 4,
            "elderly_count": 1,
            "wheelchair_count": 0,
            "is_vip": False,
            "avoid_families": [],
        }))
        self.assertEqual(r1["statusCode"], 200)
        s1 = json.loads(r1["body"])
        self.assertEqual(s1["addedFamily"]["mode"], "FULL")
        self.assertEqual(s1["metrics"]["seatedCount"], 4)
        verma_tid = s1["guests"][0]["table_id"]

        # Lock Verma's table
        r_lock = lambda_handler(_http_event("POST", "/toggle-lock", {"tableId": verma_tid, "is_locked": True}))
        self.assertEqual(r_lock["statusCode"], 200)
        locked_before = sorted(
            next(t for t in json.loads(r_lock["body"])["tables"] if t["tableId"] == verma_tid)["seat_guest_ids"]
        )

        # 2. Second /add-family runs minimal-disruption LATE_RSVP and links rivals symmetrically
        r2 = lambda_handler(_http_event("POST", "/add-family", {
            "family_name": "Sharma",
            "total_guests": 5,
            "elderly_count": 2,
            "wheelchair_count": 1,
            "is_vip": True,
            "avoid_families": ["Verma Family"],
        }))
        self.assertEqual(r2["statusCode"], 200)
        s2 = json.loads(r2["body"])
        self.assertEqual(s2["addedFamily"]["mode"], "LATE_RSVP")
        self.assertEqual(s2["metrics"]["seatedCount"], 9)
        self.assertEqual(s2["metrics"]["hardViolations"], 0)
        self.assertEqual(len(s2["lastDiff"]["newly_seated"]), 5)

        # Locked table remained untouched
        locked_after = sorted(next(t for t in s2["tables"] if t["tableId"] == verma_tid)["seat_guest_ids"])
        self.assertEqual(locked_after, locked_before)

        # Bidirectional rival link verified
        verma_g = [g for g in s2["guests"] if g["family_name"] == "Verma Family"]
        sharma_g = [g for g in s2["guests"] if g["family_name"] == "Sharma"]
        self.assertTrue({g["guestId"] for g in sharma_g}.issubset(set(verma_g[0]["avoid_guest_ids"])))
        self.assertTrue({g["table_id"] for g in sharma_g}.isdisjoint({g["table_id"] for g in verma_g}))

    def test_repaired_solver_quality_and_metrics_breakdown(self) -> None:
        tables, guests = generate_seed_data()

        stage0 = solve_seating(guests, tables, mode="FULL", sa_iterations=0)
        polished = solve_seating(guests, tables, mode="FULL", sa_iterations=4000)

        m0 = stage0["metrics"]
        m1 = polished["metrics"]
        self.assertEqual(m1["hardViolations"], 0)
        self.assertGreater(m1["harmonyScore"], m0["harmonyScore"])
        self.assertGreaterEqual(m1["harmonyScore"], 90.0)
        self.assertLess(m1["extraFamilySplits"], m0["extraFamilySplits"])
        # Unambiguous metric fields present
        self.assertEqual(m1["elderlyAtWarm"], 70)
        self.assertIn("vipAtStage", m1)
        self.assertEqual(
            m1["penaltyWarm"] + m1["penaltyVip"] + m1["penaltySplit"],
            m1["softPenalty"],
        )

    def test_manual_move_guest_validation_and_swap(self) -> None:
        lambda_handler(_http_event("POST", "/seed"))
        s = json.loads(lambda_handler(_http_event("POST", "/solve", {"mode": "FULL"}))["body"])
        guests = s["guests"]
        tables = s["tables"]

        # Find a wheelchair guest and a non-accessible table with room (or swap)
        wc_guest = next(g for g in guests if g["wheelchair"])
        non_acc_table = next(t for t in tables if t["zone"] != "accessible" and len(t["seat_guest_ids"]) < 10)
        r_bad_wc = lambda_handler(_http_event("POST", "/move-guest", {
            "guestId": wc_guest["guestId"],
            "toTableId": non_acc_table["tableId"],
        }))
        self.assertEqual(r_bad_wc["statusCode"], 400)
        self.assertIn("wheelchair", json.loads(r_bad_wc["body"])["error"].lower())

        # Rival conflict rejection: try moving Kapoor onto Malhotra's table
        kapoor = next(g for g in guests if g["family_name"] == "Kapoor")
        malhotra_tid = next(g["table_id"] for g in guests if g["family_name"] == "Malhotra")
        r_bad_rival = lambda_handler(_http_event("POST", "/move-guest", {
            "guestId": kapoor["guestId"],
            "toTableId": malhotra_tid,
        }))
        self.assertEqual(r_bad_rival["statusCode"], 400)
        self.assertIn("rival", " ".join(json.loads(r_bad_rival["body"])["reasons"]).lower())

        # Lock target table and reject move
        open_table = next(t for t in tables if len(t["seat_guest_ids"]) < 10 and t["tableId"] != kapoor["table_id"] and t["tableId"] != malhotra_tid)
        lambda_handler(_http_event("POST", "/toggle-lock", {"tableId": open_table["tableId"], "is_locked": True}))
        r_locked = lambda_handler(_http_event("POST", "/move-guest", {
            "guestId": kapoor["guestId"],
            "toTableId": open_table["tableId"],
        }))
        self.assertEqual(r_locked["statusCode"], 400)
        self.assertIn("locked", json.loads(r_locked["body"])["error"].lower())

        # Unlock and perform valid manual move + undo via restore-snapshot
        lambda_handler(_http_event("POST", "/toggle-lock", {"tableId": open_table["tableId"], "is_locked": False}))
        prev_assign = s["assignments"]
        # Pick a non-WC guest from a table without rivals at open_table
        valid_guest = next(
            g for g in guests
            if not g["wheelchair"]
            and g["table_id"] != open_table["tableId"]
            and not any(rid in open_table["seat_guest_ids"] for rid in (g.get("avoid_guest_ids") or []))
        )
        r_ok = lambda_handler(_http_event("POST", "/move-guest", {
            "guestId": valid_guest["guestId"],
            "toTableId": open_table["tableId"],
        }))
        self.assertEqual(r_ok["statusCode"], 200, r_ok["body"])
        moved_state = json.loads(r_ok["body"])
        self.assertEqual(moved_state["assignments"][valid_guest["guestId"]], open_table["tableId"])
        self.assertEqual(moved_state["lastDiff"]["mode"], "MANUAL_MOVE")

        r_undo = lambda_handler(_http_event("POST", "/restore-snapshot", {"assignments": prev_assign}))
        self.assertEqual(r_undo["statusCode"], 200)
        undone = json.loads(r_undo["body"])
        self.assertEqual(undone["assignments"][valid_guest["guestId"]], valid_guest["table_id"])

    def test_late_rsvp_parsed_override_and_revert_diff(self) -> None:
        lambda_handler(_http_event("POST", "/seed"))
        solved = json.loads(lambda_handler(_http_event("POST", "/solve", {"mode": "FULL"}))["body"])
        self.assertEqual(solved["metrics"]["totalGuests"], 385)
        verma_before = next(g for g in solved["guests"] if g["family_name"] == "Verma")
        verma_avoids_before = list(verma_before.get("avoid_guest_ids") or [])

        # Submit edited preview overriding the message completely
        r_late = lambda_handler(_http_event("POST", "/late-rsvp", {
            "message": "unclear message text",
            "parsed": {
                "primary_family": "Trivedi",
                "total_guests": 4,
                "elderly_count": 1,
                "wheelchair_count": 1,
                "vip_count": 2,
                "avoid_families": ["Verma"],
            },
        }))
        self.assertEqual(r_late["statusCode"], 200, r_late["body"])
        after = json.loads(r_late["body"])
        self.assertEqual(after["metrics"]["totalGuests"], 389)
        self.assertEqual(after["metrics"]["seatedCount"], 389)
        self.assertEqual(after["metrics"]["hardViolations"], 0)
        trivedi = [g for g in after["guests"] if g["family_name"] == "Trivedi"]
        self.assertEqual(len(trivedi), 4)
        self.assertEqual(sum(1 for g in trivedi if g["elderly"]), 1)
        self.assertEqual(sum(1 for g in trivedi if g["wheelchair"]), 1)
        self.assertEqual(sum(1 for g in trivedi if g["vip"]), 2)
        verma_tables = {g["table_id"] for g in after["guests"] if g["family_name"] == "Verma"}
        self.assertTrue({g["table_id"] for g in trivedi}.isdisjoint(verma_tables))

        # Revert re-solve cleanly removes Trivedi AND strips symmetric rival references from Verma
        r_rev = lambda_handler(_http_event("POST", "/revert-diff", {}))
        self.assertEqual(r_rev["statusCode"], 200, r_rev["body"])
        reverted = json.loads(r_rev["body"])
        self.assertEqual(reverted["metrics"]["totalGuests"], 385)
        self.assertEqual(reverted["metrics"]["seatedCount"], 385)
        self.assertEqual(reverted["assignments"], solved["assignments"])
        verma_after = next(g for g in reverted["guests"] if g["guestId"] == verma_before["guestId"])
        self.assertEqual(verma_after.get("avoid_guest_ids") or [], verma_avoids_before)

    def test_per_guest_lock_preserved_in_full_solve(self) -> None:
        tables, guests = generate_seed_data()
        initial = solve_seating(guests, tables, mode="FULL", sa_iterations=2000)
        target = next(g for g in initial["guests"] if not g["wheelchair"] and not g["elderly"])
        pinned_tid = initial["assignments"][target["guestId"]]
        for g in initial["guests"]:
            if g["guestId"] == target["guestId"]:
                g["is_locked"] = True
        rerun = solve_seating(
            initial["guests"],
            initial["tables"],
            current_assignments=initial["assignments"],
            mode="FULL",
            sa_iterations=2000,
            seed=99,
        )
        self.assertEqual(rerun["assignments"][target["guestId"]], pinned_tid)

    def test_multi_event_creation_isolation_and_dynamic_capacity(self) -> None:
        # Create Event A: 10 tables x 6 seats = 60 seats
        r_a = lambda_handler(_http_event("POST", "/events", {
            "name": "Sangeet Night",
            "tableCount": 10,
            "seatsPerTable": 6,
        }))
        self.assertEqual(r_a["statusCode"], 201, r_a["body"])
        ev_a = json.loads(r_a["body"])
        id_a = ev_a["eventId"]
        self.assertEqual(len(ev_a["tables"]), 10)
        self.assertEqual(ev_a["metrics"]["totalCapacity"], 60)
        self.assertTrue(all(t["capacity"] == 6 for t in ev_a["tables"]))
        zones_a = {z: sum(1 for t in ev_a["tables"] if t["zone"] == z) for z in ("stage_view", "warm_zone", "accessible", "general")}
        self.assertEqual(sum(zones_a.values()), 10)
        self.assertTrue(all(v >= 1 for v in zones_a.values()))

        # Create Event B: 4 tables x 4 seats = 16 seats
        r_b = lambda_handler(_http_event("POST", "/events", {
            "name": "Haldi Brunch",
            "tableCount": 4,
            "seatsPerTable": 4,
        }))
        self.assertEqual(r_b["statusCode"], 201, r_b["body"])
        ev_b = json.loads(r_b["body"])
        id_b = ev_b["eventId"]
        self.assertNotEqual(id_a, id_b)
        self.assertEqual(ev_b["metrics"]["totalCapacity"], 16)

        # Duplicate event name generates unique eventId
        r_a2 = lambda_handler(_http_event("POST", "/events", {
            "name": "Sangeet Night",
            "tableCount": 5,
            "seatsPerTable": 8,
        }))
        self.assertEqual(r_a2["statusCode"], 201, r_a2["body"])
        self.assertNotEqual(json.loads(r_a2["body"])["eventId"], id_a)

        # Add an 8-member family to Event A (exceeds 6 seats/table -> splits into 4+4 cleanly!)
        r_add_a = lambda_handler(_http_event("POST", "/add-family", {
            "eventId": id_a,
            "family_name": "Kapur",
            "total_guests": 8,
            "elderly_count": 2,
            "wheelchair_count": 1,
            "is_vip": True,
            "avoid_families": [],
        }))
        self.assertEqual(r_add_a["statusCode"], 200, r_add_a["body"])
        state_a = json.loads(r_add_a["body"])
        self.assertEqual(state_a["metrics"]["seatedCount"], 8)
        self.assertEqual(state_a["metrics"]["hardViolations"], 0)
        self.assertTrue(all(len(t["seat_guest_ids"]) <= 6 for t in state_a["tables"]))

        # Seed fails on small event (385 > 16 seats) instead of overwriting layout
        r_seed_fail = lambda_handler(_http_event("POST", "/seed", {"eventId": id_b}))
        self.assertEqual(r_seed_fail["statusCode"], 400)
        self.assertIn("Capacity exceeded", json.loads(r_seed_fail["body"])["error"])

        # CSV import exceeding Event B capacity (18 > 16) fails dynamically
        big_csv = "family_name,total_guests,elderly_count,wheelchair_count,is_vip,avoid_families\nBigFam,18,0,0,false,\n"
        r_csv_fail = lambda_handler(_http_event("POST", "/import-csv", {"eventId": id_b, "csv": big_csv}))
        self.assertEqual(r_csv_fail["statusCode"], 400)
        self.assertIn("16-seat", json.loads(r_csv_fail["body"])["error"])

        # CSV import within Event B capacity preserves Event B's 4 tables x 4 seats
        ok_csv = "family_name,total_guests,elderly_count,wheelchair_count,is_vip,avoid_families\nMehta,4,0,0,true,\nJain,4,1,0,false,\n"
        r_csv_ok = lambda_handler(_http_event("POST", "/import-csv", {"eventId": id_b, "csv": ok_csv}))
        self.assertEqual(r_csv_ok["statusCode"], 200, r_csv_ok["body"])
        state_b = json.loads(r_csv_ok["body"])
        self.assertEqual(len(state_b["tables"]), 4)
        self.assertEqual(state_b["metrics"]["totalCapacity"], 16)
        self.assertEqual(state_b["metrics"]["seatedCount"], 8)
        self.assertEqual(state_b["metrics"]["hardViolations"], 0)

        # Verify Event A and Event B guest lists remain strictly isolated
        get_a = json.loads(lambda_handler(_http_event("GET", "/state", qs={"eventId": id_a}))["body"])
        get_b = json.loads(lambda_handler(_http_event("GET", "/state", qs={"eventId": id_b}))["body"])
        self.assertEqual({g["family_name"] for g in get_a["guests"]}, {"Kapur"})
        self.assertEqual({g["family_name"] for g in get_b["guests"]}, {"Mehta", "Jain"})

        # GET /events lists all events with required summary fields
        r_list = lambda_handler(_http_event("GET", "/events"))
        self.assertEqual(r_list["statusCode"], 200, r_list["body"])
        events_list = json.loads(r_list["body"])["events"]
        by_id = {ev["eventId"]: ev for ev in events_list}
        self.assertIn(id_a, by_id)
        self.assertIn(id_b, by_id)
        for field in ("eventId", "name", "tableCount", "seatsPerTable", "seatedCount", "harmonyScore"):
            self.assertIn(field, by_id[id_a])
            self.assertIn(field, by_id[id_b])
        self.assertEqual(by_id[id_a]["tableCount"], 10)
        self.assertEqual(by_id[id_a]["seatsPerTable"], 6)
        self.assertEqual(by_id[id_a]["seatedCount"], 8)
        self.assertEqual(by_id[id_b]["tableCount"], 4)
        self.assertEqual(by_id[id_b]["seatsPerTable"], 4)
        self.assertEqual(by_id[id_b]["seatedCount"], 8)


if __name__ == "__main__":
    unittest.main()
