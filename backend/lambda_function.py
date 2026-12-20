"""AWS Lambda & Step Functions dual-mode handler for Shaadi Seating Solver.

HTTP Routes (Lambda Function URL / API Gateway HTTP API / local_server.py):
  GET  /events         - List saved events (eventId, name, tableCount, seatsPerTable, seatedCount, harmonyScore)
  POST /events         - Create a new event with proportionally distributed zones
  GET  /state          - Fetch full event state (guests, tables, metrics, lastDiff)
  POST /seed           - Reload uploaded CSV (or 385-guest dataset for shaadi-2026) onto empty tables
  POST /solve          - Run Hybrid Solver (FULL or LATE_RSVP mode)
  POST /parse-rsvp     - Preview structured extraction of a WhatsApp RSVP message
  POST /late-rsvp      - Parse RSVP (or accept confirmed parsed override) -> minimal-disruption re-solve
  POST /move-guest     - Manually move/swap a guest or family block with live hard-constraint validation
  POST /restore-snapshot - Restore a seating snapshot (Undo/Redo persistence)
  POST /revert-diff    - One-click revert of the most recent solve / late-RSVP re-solve
  POST /toggle-lock    - Lock or unlock a table (protects from future re-solves)
  POST /convert-zone   - Convert a table to warm_zone (portable heater) / accessible / stage_view
  POST /import-csv     - Replace event with family-level CSV or JSON rows onto empty tables (0/capacity)
  POST /add-family     - Append a single family row (FULL if unseated, else LATE_RSVP re-solve)
  OPTIONS *            - CORS preflight

Step Functions Mode (statemachine.asl.json):
  {"action": "validate" | "optimize" | "persist", ...}
"""

from __future__ import annotations

import copy
import json
import os
import re
import uuid
from typing import Any

from onboarding import expand_family_rows, parse_family_csv, validate_family_row, validate_family_rows
from parser import build_guest_objects_from_parsed, parse_whatsapp_rsvp
from seed_data import build_tables, generate_seed_data
from solver import evaluate_plan, solve_seating, validate_guest_move
from storage import DEFAULT_EVENT_ID, VersionConflictError, get_store, utc_now_iso

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Content-Type": "application/json",
}

DEFAULT_RSVP_SAMPLE = (
    "Sharma ji + 5 extra family members arriving late (6 total), "
    "2 elders need heater, keep away from Verma ji"
)


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body, ensure_ascii=False),
    }


def _parse_body(event: dict[str, Any], allow_raw_text: bool = False) -> Any:
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        if allow_raw_text:
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {"csv": raw}
        return json.loads(raw)
    return {}


def _extract_method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    # Support both API Gateway HTTP API (v2) and REST API (v1) event shapes
    rc = event.get("requestContext") or {}
    http_info = rc.get("http") or {}
    method = (http_info.get("method") or event.get("httpMethod") or "GET").upper()
    path = http_info.get("path") or event.get("rawPath") or event.get("path") or "/"
    # Normalize trailing slash
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return method, path


def _event_id_from(payload: dict[str, Any]) -> str:
    return str(payload.get("eventId") or os.environ.get("EVENT_ID") or DEFAULT_EVENT_ID)


def _enrich_state_response(state: dict[str, Any]) -> dict[str, Any]:
    store = get_store()
    out = copy.deepcopy(state)
    tables = out.get("tables") or []
    if out.get("tableCount") is None:
        out["tableCount"] = len(tables)
    if out.get("seatsPerTable") is None:
        out["seatsPerTable"] = int(tables[0].get("capacity", 10)) if tables else 10
    if not out.get("name"):
        ev_id = str(out.get("eventId") or DEFAULT_EVENT_ID)
        out["name"] = "Shaadi 2026" if ev_id == DEFAULT_EVENT_ID else ev_id
    source_rows = out.pop("sourceGuestRows", None)
    out["hasCustomCsv"] = bool(source_rows)
    if not out["hasCustomCsv"]:
        out["sourceFileName"] = None
    out["storageBackend"] = store.backend_name
    return out


def _source_meta_from(state: dict[str, Any] | None) -> dict[str, Any]:
    st = state or {}
    return {
        "sourceGuestRows": st.get("sourceGuestRows"),
        "sourceFileName": st.get("sourceFileName"),
    }


def _rebuild_empty_tables(
    existing_tables: list[dict[str, Any]],
    fallback_state: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build fresh empty tables honoring an event's configured layout and zone distribution."""
    if existing_tables:
        seats_per_table = int(existing_tables[0].get("capacity", 10))
        return build_tables(table_count=len(existing_tables), seats_per_table=seats_per_table)
    fb = fallback_state or {}
    if int(fb.get("tableCount") or 0) > 0:
        return build_tables(
            table_count=int(fb["tableCount"]),
            seats_per_table=int(fb.get("seatsPerTable") or 10),
        )
    return build_tables()


def _prepare_unseated_guest_state(
    *,
    event_id: str,
    existing_state: dict[str, Any],
    guests: list[dict[str, Any]],
    diff_mode: str,
    source_guest_rows: list[dict[str, Any]] | None,
    source_file_name: str | None,
    import_summary: dict[str, Any] | None = None,
    split_blocks_info: list[dict[str, Any]] | None = None,
    capacity_label: str = "guest list",
) -> dict[str, Any]:
    """Reset event tables to clean empty zones and stage unseated guests ready for Auto-Solver."""
    existing_tables = existing_state.get("tables") or []
    tables = _rebuild_empty_tables(existing_tables, existing_state)
    total_capacity = sum(int(t.get("capacity", 10)) for t in tables)
    if len(guests) > total_capacity:
        seats_per_table = int(tables[0].get("capacity", 10)) if tables else 10
        raise ValueError(
            f"Capacity exceeded: {capacity_label} has {len(guests)} guests, "
            f"which exceeds this event's {total_capacity}-seat capacity "
            f"({len(tables)} tables × {seats_per_table} seats)."
        )

    meta = _table_meta_from(tables, existing_state)
    metrics = evaluate_plan(guests=guests, tables=tables, assignments={}, mode="FULL")
    metrics["lastResolveMoves"] = 0
    metrics["lastResolveAdded"] = 0
    if split_blocks_info is not None:
        metrics["splitBlocksInfo"] = split_blocks_info

    last_diff: dict[str, Any] = {
        "mode": diff_mode,
        "moved_guests": [],
        "newly_seated": [],
        "modified_table_ids": [],
        "rsvp_message": "",
        "parsed_summary": None,
        "timestamp": utc_now_iso(),
    }
    if import_summary is not None:
        last_diff["import_summary"] = import_summary

    return {
        "eventId": event_id,
        **meta,
        "sourceGuestRows": source_guest_rows,
        "sourceFileName": source_file_name,
        "guests": guests,
        "tables": tables,
        "assignments": {},
        "metrics": metrics,
        "previousSnapshot": None,
        "lastDiff": last_diff,
    }


def _table_meta_from(tables: list[dict[str, Any]], fallback_state: dict[str, Any] | None = None) -> dict[str, Any]:
    fb = fallback_state or {}
    table_count = len(tables) if tables else int(fb.get("tableCount") or 0)
    seats_per_table = (
        int(tables[0].get("capacity", 10))
        if tables
        else int(fb.get("seatsPerTable") or 10)
    )
    meta: dict[str, Any] = {
        "tableCount": table_count,
        "seatsPerTable": seats_per_table,
    }
    if fb.get("name"):
        meta["name"] = str(fb["name"])
    return meta


def _parse_bounded_int(raw: Any, field_name: str, minimum: int, maximum: int, default: int) -> int:
    if raw is None or raw == "":
        return default
    try:
        if isinstance(raw, bool):
            raise ValueError()
        val = int(raw)
        if isinstance(raw, float) and raw != float(val):
            raise ValueError()
    except (TypeError, ValueError):
        raise ValueError(f"'{field_name}' must be a whole number between {minimum} and {maximum}.")
    if val < minimum or val > maximum:
        raise ValueError(f"'{field_name}' must be between {minimum} and {maximum}.")
    return val


def _generate_unique_event_id(name: str, existing_ids: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:32]
    if not slug:
        slug = f"event-{uuid.uuid4().hex[:6]}"
    if slug not in existing_ids:
        return slug
    for idx in range(2, 100):
        candidate = f"{slug}-{idx}"
        if candidate not in existing_ids:
            return candidate
    return f"{slug}-{uuid.uuid4().hex[:6]}"


def _create_event(payload: dict[str, Any]) -> dict[str, Any]:
    name = re.sub(r"\s+", " ", str(payload.get("name") or "").strip())
    if not name:
        raise ValueError("Event name is required.")
    if len(name) > 80:
        raise ValueError("Event name must be 80 characters or fewer.")

    table_count = _parse_bounded_int(payload.get("tableCount"), "tableCount", 1, 200, default=40)
    seats_per_table = _parse_bounded_int(payload.get("seatsPerTable"), "seatsPerTable", 2, 24, default=10)

    store = get_store()
    existing_ids = {ev["eventId"] for ev in store.list_events()}
    event_id = _generate_unique_event_id(name, existing_ids)
    tables = build_tables(table_count=table_count, seats_per_table=seats_per_table)
    metrics = evaluate_plan(guests=[], tables=tables, assignments={}, mode="FULL")
    metrics["lastResolveMoves"] = 0
    metrics["lastResolveAdded"] = 0
    metrics["splitBlocksInfo"] = []

    state = {
        "eventId": event_id,
        "name": name,
        "tableCount": len(tables),
        "seatsPerTable": seats_per_table,
        "sourceGuestRows": None,
        "sourceFileName": None,
        "guests": [],
        "tables": tables,
        "assignments": {},
        "metrics": metrics,
        "previousSnapshot": None,
        "lastDiff": {
            "mode": "NONE",
            "moved_guests": [],
            "newly_seated": [],
            "modified_table_ids": [],
            "rsvp_message": "",
            "parsed_summary": None,
            "timestamp": utc_now_iso(),
        },
    }
    saved = store.save_state(state, force=True)
    return _enrich_state_response(saved)


def _sync_assignments(
    guests: list[dict[str, Any]],
    tables: list[dict[str, Any]],
    assignments: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """Sync table.seat_guest_ids and guest.table_id from authoritative assignments map."""
    valid_gids = {g["guestId"] for g in guests}
    valid_tids = {t["tableId"] for t in tables}
    clean_assign = {
        gid: tid for gid, tid in (assignments or {}).items()
        if gid in valid_gids and tid in valid_tids
    }
    seats_by_table: dict[str, list[str]] = {t["tableId"]: [] for t in tables}
    for gid, tid in clean_assign.items():
        seats_by_table[tid].append(gid)
    for t in tables:
        t["seat_guest_ids"] = sorted(seats_by_table[t["tableId"]])
    for g in guests:
        g["table_id"] = clean_assign.get(g["guestId"])
    return guests, tables, clean_assign


def _build_metrics_summary(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "harmonyScore": metrics.get("harmonyScore", 0.0),
        "seatedCount": metrics.get("seatedCount", 0),
        "totalGuests": metrics.get("totalGuests", 0),
        "splitFamilies": metrics.get("splitFamilies", 0),
        "hardViolations": metrics.get("hardViolations", 0),
        "elderlyAtWarm": metrics.get("elderlyAtWarm", 0),
        "vipAtStage": metrics.get("vipAtStage", 0),
    }


def _strip_removed_guests(
    guests: list[dict[str, Any]],
    removed_ids: set[str],
) -> list[dict[str, Any]]:
    if not removed_ids:
        return guests
    kept = []
    for g in guests:
        if g["guestId"] in removed_ids:
            continue
        if g.get("avoid_guest_ids"):
            g["avoid_guest_ids"] = [rid for rid in g["avoid_guest_ids"] if rid not in removed_ids]
        if g.get("must_sit_with"):
            g["must_sit_with"] = [mid for mid in g["must_sit_with"] if mid not in removed_ids]
        kept.append(g)
    return kept


def _apply_symmetric_rivals(
    guests: list[dict[str, Any]],
    new_guests: list[dict[str, Any]],
    avoid_guest_ids: list[str],
) -> None:
    """Attach new_guests' avoid_guest_ids symmetrically onto existing rival guests."""
    if not avoid_guest_ids:
        return
    avoid_set = set(avoid_guest_ids)
    new_ids = [g["guestId"] for g in new_guests]
    for g in guests:
        if g["guestId"] in avoid_set:
            existing_avoids = set(g.get("avoid_guest_ids", []) or [])
            existing_avoids.update(new_ids)
            g["avoid_guest_ids"] = sorted(existing_avoids)


def _run_seed(event_id: str) -> dict[str, Any]:
    store = get_store()
    existing_state = store.get_state(event_id)
    source_rows = existing_state.get("sourceGuestRows")

    if isinstance(source_rows, list) and len(source_rows) > 0:
        normalized_rows = validate_family_rows(source_rows)
        expanded = expand_family_rows(normalized_rows, existing_guests=[], source_label="CSV Import")
        source_file_name = existing_state.get("sourceFileName") or "Uploaded CSV"
        import_summary = {
            "families_count": expanded["families_added"],
            "guests_count": expanded["guests_added"],
            "warnings": expanded["warnings"],
        }
        state = _prepare_unseated_guest_state(
            event_id=event_id,
            existing_state=existing_state,
            guests=expanded["all_guests"],
            diff_mode="LOAD_CSV",
            source_guest_rows=normalized_rows,
            source_file_name=source_file_name,
            import_summary=import_summary,
            capacity_label="imported guest list",
        )
        saved = store.save_state(state, force=True)
        enriched = _enrich_state_response(saved)
        enriched["dataSource"] = "csv"
        enriched["importSummary"] = import_summary
        return enriched

    if event_id != DEFAULT_EVENT_ID:
        raise ValueError("Guest data is not uploaded for this event. Upload a CSV file first.")

    _, guests = generate_seed_data()
    state = _prepare_unseated_guest_state(
        event_id=event_id,
        existing_state=existing_state,
        guests=guests,
        diff_mode="SEED",
        source_guest_rows=None,
        source_file_name=None,
        split_blocks_info=[
            {
                "family_id": "FAM-01",
                "family_name": "Patel",
                "original_size": 12,
                "sub_blocks": 2,
            }
        ],
        capacity_label="sample dataset",
    )
    saved = store.save_state(state, force=True)
    enriched = _enrich_state_response(saved)
    enriched["dataSource"] = "sample"
    return enriched


def _validate_step(payload: dict[str, Any]) -> dict[str, Any]:
    """Step Functions Validate stage (also shared by synchronous HTTP handlers)."""
    event_id = _event_id_from(payload)
    mode = str(payload.get("mode") or "FULL").upper()
    store = get_store()
    state = store.get_state(event_id)

    guests = copy.deepcopy(state.get("guests", []))
    tables = copy.deepcopy(state.get("tables", []))
    if not tables or not guests:
        raise ValueError("No guest data found. Load guest data or upload a CSV first.")

    prev_guest_ids = [g["guestId"] for g in guests]
    prev_assignments = copy.deepcopy(state.get("assignments", {}))
    prev_metrics_summary = _build_metrics_summary(state.get("metrics") or {})

    rsvp_message = (payload.get("message") or "").strip()
    parsed_override = payload.get("parsed")
    parsed_summary = None
    added_guest_ids: list[str] = []
    if mode == "LATE_RSVP":
        if isinstance(parsed_override, dict):
            parsed = build_guest_objects_from_parsed(parsed_override, guests, raw_message=rsvp_message)
            rsvp_message = parsed["message"]
            new_guests = parsed["new_guests"]
            _apply_symmetric_rivals(guests, new_guests, parsed["avoid_guest_ids"])
            guests.extend(new_guests)
            added_guest_ids = [g["guestId"] for g in new_guests]
            parsed_summary = {k: v for k, v in parsed.items() if k != "new_guests"}
        elif rsvp_message:
            parsed = parse_whatsapp_rsvp(rsvp_message, guests)
            new_guests = parsed["new_guests"]
            _apply_symmetric_rivals(guests, new_guests, parsed["avoid_guest_ids"])
            guests.extend(new_guests)
            added_guest_ids = [g["guestId"] for g in new_guests]
            parsed_summary = {k: v for k, v in parsed.items() if k != "new_guests"}

    total_capacity = sum(int(t.get("capacity", 10)) for t in tables)
    if len(guests) > total_capacity:
        raise ValueError(
            f"Capacity exceeded: {len(guests)} guests cannot fit in {total_capacity} total seats."
        )

    return {
        "action": "optimize",
        "eventId": event_id,
        **_table_meta_from(tables, state),
        **_source_meta_from(state),
        "mode": mode,
        "expectedVersion": int(state.get("version", 0)),
        "guests": guests,
        "tables": tables,
        "currentAssignments": prev_assignments,
        "previousMetricsSummary": prev_metrics_summary,
        "addedGuestIds": added_guest_ids,
        "prevGuestCount": len(prev_guest_ids),
        "rsvpMessage": rsvp_message,
        "parsedSummary": parsed_summary,
        "weights": payload.get("weights"),
        "saIterations": int(payload.get("saIterations", 4000)),
    }


def _optimize_step(payload: dict[str, Any]) -> dict[str, Any]:
    """Step Functions Optimize stage."""
    mode = str(payload.get("mode") or "FULL").upper()
    prev_assignments = payload.get("currentAssignments") or {}
    result = solve_seating(
        guests=payload["guests"],
        tables=payload["tables"],
        current_assignments=prev_assignments,
        mode=mode,
        sa_iterations=int(payload.get("saIterations", 4000)),
        weights=payload.get("weights"),
    )
    previous_snapshot = None
    if prev_assignments:
        previous_snapshot = {
            "assignments": prev_assignments,
            "addedGuestIds": payload.get("addedGuestIds") or [],
            "metricsSummary": payload.get("previousMetricsSummary") or {},
            "mode": mode,
            "timestamp": utc_now_iso(),
        }
    return {
        "action": "persist",
        "eventId": _event_id_from(payload),
        **_table_meta_from(result["tables"], payload),
        **_source_meta_from(payload),
        "mode": mode,
        "expectedVersion": int(payload.get("expectedVersion", 0)),
        "guests": result["guests"],
        "tables": result["tables"],
        "assignments": result["assignments"],
        "metrics": result["metrics"],
        "previousSnapshot": previous_snapshot,
        "lastDiff": {
            "mode": mode,
            "moved_guests": result["moved_guests"],
            "newly_seated": result["newly_seated"],
            "modified_table_ids": result["modified_table_ids"],
            "rsvp_message": payload.get("rsvpMessage") or "",
            "parsed_summary": payload.get("parsedSummary"),
            "previous_metrics": payload.get("previousMetricsSummary") or {},
            "new_metrics": _build_metrics_summary(result["metrics"]),
            "timestamp": utc_now_iso(),
        },
        "split_blocks_info": result["split_blocks_info"],
    }


def _persist_step(payload: dict[str, Any]) -> dict[str, Any]:
    """Step Functions Persist stage with optimistic-locking protection."""
    store = get_store()
    state_to_save = {
        "eventId": _event_id_from(payload),
        **_table_meta_from(payload["tables"], payload),
        **_source_meta_from(payload),
        "guests": payload["guests"],
        "tables": payload["tables"],
        "assignments": payload["assignments"],
        "metrics": payload["metrics"],
        "previousSnapshot": payload.get("previousSnapshot"),
        "lastDiff": payload["lastDiff"],
    }
    expected_version = payload.get("expectedVersion")
    saved = store.save_state(
        state_to_save,
        expected_version=int(expected_version) if expected_version is not None else None,
        force=False,
    )
    return _enrich_state_response(saved)


def _handle_step_function(event: dict[str, Any]) -> dict[str, Any]:
    action = str(event.get("action") or "").lower()
    if action == "validate":
        return _validate_step(event)
    if action == "optimize":
        return _optimize_step(event)
    if action == "persist":
        return _persist_step(event)
    raise ValueError(f"Unsupported Step Functions action: '{action}'.")


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Unified AWS Lambda entry point for both HTTP requests and Step Functions."""
    # Step Functions invocation mode
    if isinstance(event, dict) and "action" in event and "requestContext" not in event and "httpMethod" not in event:
        return _handle_step_function(event)

    method, path = _extract_method_and_path(event or {})

    if method == "OPTIONS":
        return _response(200, {"ok": True})

    try:
        store = get_store()
        raw_payload = _parse_body(event, allow_raw_text=(path == "/import-csv")) if method == "POST" else {}
        payload = raw_payload if isinstance(raw_payload, dict) else {"families": raw_payload}
        qs = event.get("queryStringParameters") or {}
        event_id = _event_id_from({**qs, **payload})

        if method == "GET" and path == "/events":
            return _response(
                200,
                {
                    "events": store.list_events(),
                    "storageBackend": store.backend_name,
                },
            )

        if method == "POST" and path == "/events":
            created = _create_event(payload)
            return _response(201, created)

        if method == "GET" and path in ("/state", "/"):
            state = store.get_state(event_id)
            return _response(200, _enrich_state_response(state))

        if method == "POST" and path == "/seed":
            seeded = _run_seed(event_id)
            return _response(200, seeded)

        if method == "POST" and path == "/solve":
            mode = str(payload.get("mode") or "FULL").upper()
            validated = _validate_step({**payload, "eventId": event_id, "mode": mode})
            optimized = _optimize_step(validated)
            persisted = _persist_step(optimized)
            return _response(200, persisted)

        if method == "POST" and path == "/parse-rsvp":
            state = store.get_state(event_id)
            message = str(payload.get("message") or "").strip()
            if not message:
                return _response(400, {"error": "Please enter a WhatsApp RSVP message to parse."})
            parsed = parse_whatsapp_rsvp(message, state.get("guests", []))
            return _response(200, parsed)

        if method == "POST" and path == "/late-rsvp":
            message = str(payload.get("message") or "").strip()
            parsed_override = payload.get("parsed")
            if not parsed_override and not message:
                message = DEFAULT_RSVP_SAMPLE
            validated = _validate_step(
                {
                    **payload,
                    "eventId": event_id,
                    "mode": "LATE_RSVP",
                    "message": message,
                    "parsed": parsed_override,
                }
            )
            optimized = _optimize_step(validated)
            persisted = _persist_step(optimized)
            return _response(200, persisted)

        if method == "POST" and path == "/move-guest":
            state = store.get_state(event_id)
            guests = copy.deepcopy(state.get("guests") or [])
            tables = copy.deepcopy(state.get("tables") or [])
            assignments = copy.deepcopy(state.get("assignments") or {})
            if not guests or not tables:
                return _response(400, {"error": "No event data loaded."})

            to_table_id = str(payload.get("toTableId") or "").strip()
            swap_guest_id = str(payload.get("swapGuestId") or "").strip() or None
            if not to_table_id:
                return _response(400, {"error": "toTableId is required."})

            # Support moving a single guestId, explicit guestIds list, or a family subgroup
            if isinstance(payload.get("guestIds"), list) and payload["guestIds"]:
                moving_ids = [str(gid) for gid in payload["guestIds"] if str(gid).strip()]
            elif payload.get("familyId"):
                fam_id = str(payload["familyId"])
                from_tid = str(payload.get("fromTableId") or "").strip()
                moving_ids = [
                    g["guestId"]
                    for g in guests
                    if (g.get("family_id") or g["guestId"]) == fam_id
                    and (not from_tid or assignments.get(g["guestId"]) == from_tid)
                ]
            elif payload.get("guestId"):
                moving_ids = [str(payload["guestId"])]
            else:
                return _response(400, {"error": "Provide guestId, guestIds, or familyId."})

            validation = validate_guest_move(
                guests=guests,
                tables=tables,
                assignments=assignments,
                guest_ids=moving_ids,
                to_table_id=to_table_id,
                swap_guest_id=swap_guest_id,
            )
            if not validation["valid"]:
                return _response(
                    400,
                    {"error": validation["reasons"][0], "reasons": validation["reasons"]},
                )

            guest_by_id = {g["guestId"]: g for g in guests}
            moved_records: list[dict[str, Any]] = []
            modified_tids: set[str] = {to_table_id}
            prev_assignments = copy.deepcopy(assignments)
            prev_metrics_summary = _build_metrics_summary(state.get("metrics") or {})

            # Determine source table for swap target before mutating assignments
            swap_dest_tid = assignments.get(moving_ids[0]) if swap_guest_id and len(moving_ids) == 1 else None

            for gid in moving_ids:
                old_tid = assignments.get(gid)
                if old_tid == to_table_id:
                    continue
                assignments[gid] = to_table_id
                if old_tid:
                    modified_tids.add(old_tid)
                moved_records.append(
                    {
                        "guestId": gid,
                        "name": guest_by_id[gid]["name"],
                        "fromTable": old_tid or "Unseated",
                        "toTable": to_table_id,
                    }
                )

            if swap_guest_id and swap_dest_tid:
                assignments[swap_guest_id] = swap_dest_tid
                modified_tids.add(swap_dest_tid)
                moved_records.append(
                    {
                        "guestId": swap_guest_id,
                        "name": guest_by_id[swap_guest_id]["name"],
                        "fromTable": to_table_id,
                        "toTable": swap_dest_tid,
                    }
                )

            guests, tables, assignments = _sync_assignments(guests, tables, assignments)
            metrics = evaluate_plan(
                guests=guests,
                tables=tables,
                assignments=assignments,
                previous_assignments=prev_assignments,
                mode="MANUAL",
            )
            metrics["lastResolveMoves"] = len(moved_records)
            metrics["lastResolveAdded"] = 0

            state["guests"] = guests
            state["tables"] = tables
            state["assignments"] = assignments
            state["metrics"] = metrics
            state["lastDiff"] = {
                "mode": "MANUAL_MOVE",
                "moved_guests": moved_records,
                "newly_seated": [],
                "modified_table_ids": sorted(modified_tids),
                "rsvp_message": "",
                "parsed_summary": None,
                "previous_metrics": prev_metrics_summary,
                "new_metrics": _build_metrics_summary(metrics),
                "timestamp": utc_now_iso(),
            }
            saved = store.save_state(state, expected_version=int(state.get("version", 0)))
            return _response(200, _enrich_state_response(saved))

        if method == "POST" and path == "/restore-snapshot":
            state = store.get_state(event_id)
            guests = copy.deepcopy(state.get("guests") or [])
            tables = copy.deepcopy(state.get("tables") or [])
            snapshot_assign = payload.get("assignments")
            if not isinstance(snapshot_assign, dict):
                return _response(400, {"error": "assignments map is required."})

            removed_ids = set(payload.get("removedGuestIds") or [])
            guests = _strip_removed_guests(guests, removed_ids)

            # Optional lock restoration map { tableId: bool }
            if isinstance(payload.get("tableLocks"), dict):
                for t in tables:
                    if t["tableId"] in payload["tableLocks"]:
                        t["is_locked"] = bool(payload["tableLocks"][t["tableId"]])

            guests, tables, clean_assign = _sync_assignments(guests, tables, snapshot_assign)
            metrics = evaluate_plan(guests=guests, tables=tables, assignments=clean_assign, mode="FULL")
            metrics["lastResolveMoves"] = 0
            metrics["lastResolveAdded"] = 0

            state["guests"] = guests
            state["tables"] = tables
            state["assignments"] = clean_assign
            state["metrics"] = metrics
            state["lastDiff"] = {
                "mode": "UNDO_RESTORE",
                "moved_guests": [],
                "newly_seated": [],
                "modified_table_ids": [],
                "rsvp_message": "",
                "parsed_summary": None,
                "timestamp": utc_now_iso(),
            }
            saved = store.save_state(state, expected_version=int(state.get("version", 0)))
            return _response(200, _enrich_state_response(saved))

        if method == "POST" and path == "/revert-diff":
            state = store.get_state(event_id)
            prev_snap = state.get("previousSnapshot")
            if not isinstance(prev_snap, dict) or not isinstance(prev_snap.get("assignments"), dict):
                return _response(400, {"error": "No previous seating snapshot available to revert."})

            guests = copy.deepcopy(state.get("guests") or [])
            tables = copy.deepcopy(state.get("tables") or [])
            removed_ids = set(prev_snap.get("addedGuestIds") or [])
            guests = _strip_removed_guests(guests, removed_ids)
            guests, tables, clean_assign = _sync_assignments(guests, tables, prev_snap["assignments"])
            metrics = evaluate_plan(guests=guests, tables=tables, assignments=clean_assign, mode="FULL")
            metrics["lastResolveMoves"] = 0
            metrics["lastResolveAdded"] = 0

            state["guests"] = guests
            state["tables"] = tables
            state["assignments"] = clean_assign
            state["metrics"] = metrics
            state["previousSnapshot"] = None
            state["lastDiff"] = {
                "mode": "REVERT",
                "moved_guests": [],
                "newly_seated": [],
                "modified_table_ids": [],
                "rsvp_message": "",
                "parsed_summary": None,
                "timestamp": utc_now_iso(),
            }
            saved = store.save_state(state, expected_version=int(state.get("version", 0)))
            return _response(200, _enrich_state_response(saved))

        if method == "POST" and path == "/toggle-lock":
            table_id = str(payload.get("tableId") or "").strip()
            if not table_id:
                return _response(400, {"error": "tableId is required."})
            state = store.get_state(event_id)
            found = False
            for t in state.get("tables", []):
                if t["tableId"] == table_id:
                    desired = payload.get("is_locked")
                    t["is_locked"] = (not t.get("is_locked", False)) if desired is None else bool(desired)
                    found = True
                    break
            if not found:
                return _response(404, {"error": f"Table '{table_id}' not found."})

            state["metrics"] = evaluate_plan(
                guests=state.get("guests", []),
                tables=state.get("tables", []),
                assignments=state.get("assignments", {}),
                mode=state.get("lastDiff", {}).get("mode", "FULL"),
            )
            state["metrics"]["lastResolveMoves"] = len(state.get("lastDiff", {}).get("moved_guests", []))
            state["metrics"]["lastResolveAdded"] = len(state.get("lastDiff", {}).get("newly_seated", []))
            saved = store.save_state(state, expected_version=int(state.get("version", 0)))
            return _response(200, _enrich_state_response(saved))

        if method == "POST" and path == "/convert-zone":
            table_id = str(payload.get("tableId") or "").strip()
            target_zone = str(payload.get("zone") or "warm_zone").strip()
            if not table_id:
                return _response(400, {"error": "tableId is required."})
            zone_labels = {
                "warm_zone": "Warm / Heater Zone",
                "accessible": "Wheelchair Accessible",
                "stage_view": "Stage View / VIP",
                "general": "General Hall",
            }
            if target_zone not in zone_labels:
                return _response(400, {"error": f"Unsupported zone '{target_zone}'."})

            state = store.get_state(event_id)
            target_table = None
            for t in state.get("tables", []):
                if t["tableId"] == table_id:
                    target_table = t
                    break
            if not target_table:
                return _response(404, {"error": f"Table '{table_id}' not found."})

            target_table["zone"] = target_zone
            target_table["zoneLabel"] = zone_labels[target_zone]
            tags = set(target_table.get("tags", []))
            tags.add(target_zone)
            if target_zone == "warm_zone":
                target_table["portable_heater_added"] = True
            target_table["tags"] = sorted(tags)

            state["metrics"] = evaluate_plan(
                guests=state.get("guests", []),
                tables=state.get("tables", []),
                assignments=state.get("assignments", {}),
                mode=state.get("lastDiff", {}).get("mode", "FULL"),
            )
            state["metrics"]["lastResolveMoves"] = len(state.get("lastDiff", {}).get("moved_guests", []))
            state["metrics"]["lastResolveAdded"] = len(state.get("lastDiff", {}).get("newly_seated", []))

            # Highlight converted table in lastDiff modified list
            last_diff = state.setdefault("lastDiff", {})
            mod_ids = set(last_diff.get("modified_table_ids", []))
            mod_ids.add(table_id)
            last_diff["modified_table_ids"] = sorted(mod_ids)
            last_diff["timestamp"] = utc_now_iso()

            saved = store.save_state(state, expected_version=int(state.get("version", 0)))
            return _response(200, _enrich_state_response(saved))

        if method == "POST" and path == "/import-csv":
            if "families" in payload and isinstance(payload["families"], list):
                normalized_rows = validate_family_rows(payload["families"])
            elif "rows" in payload and isinstance(payload["rows"], list):
                normalized_rows = validate_family_rows(payload["rows"])
            elif "csv" in payload:
                normalized_rows = parse_family_csv(str(payload.get("csv") or ""))
            else:
                return _response(400, {"error": "Provide either a 'csv' string or a 'families' array."})

            existing_state = store.get_state(event_id)
            expanded = expand_family_rows(normalized_rows, existing_guests=[], source_label="CSV Import")
            guests = expanded["all_guests"]
            file_name = re.sub(r"\s+", " ", str(payload.get("fileName") or "").strip())[:120] or "Uploaded CSV"
            import_summary = {
                "families_count": expanded["families_added"],
                "guests_count": expanded["guests_added"],
                "warnings": expanded["warnings"],
            }
            state_to_save = _prepare_unseated_guest_state(
                event_id=event_id,
                existing_state=existing_state,
                guests=guests,
                diff_mode="CSV_IMPORT",
                source_guest_rows=normalized_rows,
                source_file_name=file_name,
                import_summary=import_summary,
                capacity_label="imported guest list",
            )
            # Replace guest list cleanly onto empty tables (0/capacity) ready for Run Auto-Solver
            saved = store.save_state(state_to_save, force=True)
            enriched = _enrich_state_response(saved)
            enriched["dataSource"] = "csv"
            enriched["importSummary"] = import_summary
            return _response(200, enriched)

        if method == "POST" and path == "/add-family":
            row = validate_family_row(payload, row_number=1)
            state = store.get_state(event_id)
            tables = copy.deepcopy(state.get("tables") or [])
            if not tables:
                tables = build_tables()
            existing_guests = copy.deepcopy(state.get("guests") or [])
            current_assignments = copy.deepcopy(state.get("assignments") or {})

            total_capacity = sum(int(t.get("capacity", 10)) for t in tables)
            if len(existing_guests) + row["total_guests"] > total_capacity:
                return _response(
                    400,
                    {
                        "error": (
                            f"Capacity exceeded: adding {row['total_guests']} guest(s) from '{row['family_name']}' "
                            f"would bring the total to {len(existing_guests) + row['total_guests']} "
                            f"(max {total_capacity} seats)."
                        )
                    },
                )

            has_existing_seating = len(current_assignments) > 0
            solve_mode = "LATE_RSVP" if has_existing_seating else "FULL"
            prev_metrics_summary = _build_metrics_summary(state.get("metrics") or {})
            expanded = expand_family_rows(
                [row],
                existing_guests=existing_guests,
                source_label="Added Family",
            )
            added_guest_ids = [g["guestId"] for g in expanded["new_guests"]]

            result = solve_seating(
                guests=expanded["all_guests"],
                tables=tables,
                current_assignments=current_assignments,
                mode=solve_mode,
            )

            added_summary = {
                "family_name": row["family_name"],
                "total_guests": expanded["guests_added"],
                "elderly_count": row["elderly_count"],
                "wheelchair_count": row["wheelchair_count"],
                "is_vip": row["is_vip"],
                "avoid_families": row["avoid_families"],
                "mode": solve_mode,
                "warnings": expanded["warnings"],
            }
            previous_snapshot = None
            if has_existing_seating:
                previous_snapshot = {
                    "assignments": current_assignments,
                    "addedGuestIds": added_guest_ids,
                    "metricsSummary": prev_metrics_summary,
                    "mode": solve_mode,
                    "timestamp": utc_now_iso(),
                }
            next_state = {
                "eventId": event_id,
                **_table_meta_from(result["tables"], state),
                **_source_meta_from(state),
                "guests": result["guests"],
                "tables": result["tables"],
                "assignments": result["assignments"],
                "metrics": result["metrics"],
                "previousSnapshot": previous_snapshot,
                "lastDiff": {
                    "mode": solve_mode,
                    "moved_guests": result["moved_guests"],
                    "newly_seated": result["newly_seated"],
                    "modified_table_ids": result["modified_table_ids"],
                    "rsvp_message": "",
                    "parsed_summary": None,
                    "added_family": added_summary,
                    "previous_metrics": prev_metrics_summary,
                    "new_metrics": _build_metrics_summary(result["metrics"]),
                    "timestamp": utc_now_iso(),
                },
            }
            saved = store.save_state(next_state, expected_version=int(state.get("version", 0)))
            enriched = _enrich_state_response(saved)
            enriched["addedFamily"] = added_summary
            return _response(200, enriched)

        return _response(404, {"error": f"Route not found: {method} {path}"})

    except VersionConflictError as exc:
        return _response(
            409,
            {
                "error": "Someone else just updated this seating plan. Please reload to review the latest version.",
                "errorCode": "VERSION_CONFLICT",
                "detail": str(exc),
            },
        )
    except ValueError as exc:
        return _response(400, {"error": str(exc)})
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        return _response(500, {"error": f"Internal server error: {exc}"})
