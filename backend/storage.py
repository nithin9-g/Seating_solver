"""Single-item DynamoDB persistence with automatic local JSON fallback.

Schema:
  DynamoDB table: ShaadiEvents (env var DYNAMODB_TABLE)
  Partition key:  eventId (String)
  Item payload:   {
      "eventId": str,
      "guests": list[dict],
      "tables": list[dict],
      "assignments": dict[str, str],   # guestId -> tableId
      "metrics": dict,
      "lastDiff": dict,
      "version": int,
      "updatedAt": str,
  }
"""

from __future__ import annotations

import copy
import json
import os
import threading
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

try:
    import boto3
    from botocore.exceptions import ClientError, NoCredentialsError
except ImportError:  # pragma: no cover - local zero-dependency fallback
    boto3 = None  # type: ignore[assignment]
    ClientError = Exception  # type: ignore[assignment,misc]
    NoCredentialsError = Exception  # type: ignore[assignment,misc]

DEFAULT_EVENT_ID = os.environ.get("EVENT_ID", "shaadi-2026")
LOCAL_DATA_PATH = Path(__file__).resolve().parent / "data" / "local_state.json"


class VersionConflictError(RuntimeError):
    """Raised when an optimistic-locking version check fails."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def to_dynamo(value: Any) -> Any:
    """Recursively convert Python floats to Decimal for DynamoDB compatibility."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        # Guard against NaN/Inf which DynamoDB rejects
        if value != value or value in (float("inf"), float("-inf")):
            return Decimal("0")
        return Decimal(str(value))
    if isinstance(value, int):
        return value
    if isinstance(value, list):
        return [to_dynamo(item) for item in value]
    if isinstance(value, dict):
        return {str(k): to_dynamo(v) for k, v in value.items()}
    return value


def from_dynamo(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values back to int/float."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [from_dynamo(item) for item in value]
    if isinstance(value, dict):
        return {k: from_dynamo(v) for k, v in value.items()}
    return value


def _default_event_name(event_id: str) -> str:
    if event_id == DEFAULT_EVENT_ID:
        return "Shaadi 2026"
    return event_id


def _summarize_event_state(state: dict[str, Any]) -> dict[str, Any]:
    event_id = str(state.get("eventId") or DEFAULT_EVENT_ID)
    tables = state.get("tables") or []
    metrics = state.get("metrics") or {}
    assignments = state.get("assignments") or {}
    table_count = int(state.get("tableCount") if state.get("tableCount") is not None else len(tables))
    if table_count <= 0 and metrics.get("totalCapacity"):
        default_seats = int(state.get("seatsPerTable") or 10)
        table_count = max(0, int(metrics.get("totalCapacity", 0)) // max(1, default_seats))
    if state.get("seatsPerTable") is not None:
        seats_per_table = int(state["seatsPerTable"])
    elif tables:
        seats_per_table = int(tables[0].get("capacity", 10))
    else:
        seats_per_table = 10
    seated_count = int(metrics.get("seatedCount", len(assignments)))
    harmony_score = float(metrics.get("harmonyScore", 0.0))
    return {
        "eventId": event_id,
        "name": str(state.get("name") or _default_event_name(event_id)),
        "tableCount": table_count,
        "seatsPerTable": seats_per_table,
        "seatedCount": seated_count,
        "harmonyScore": harmony_score,
        "updatedAt": state.get("updatedAt"),
    }


def empty_event_state(
    event_id: str = DEFAULT_EVENT_ID,
    name: Optional[str] = None,
    table_count: Optional[int] = None,
    seats_per_table: int = 10,
) -> dict[str, Any]:
    effective_tables = int(table_count) if table_count is not None else 0
    effective_seats = int(seats_per_table) if seats_per_table else 10
    total_cap = effective_tables * effective_seats if effective_tables > 0 else 400
    return {
        "eventId": event_id,
        "name": name or _default_event_name(event_id),
        "tableCount": effective_tables,
        "seatsPerTable": effective_seats,
        "guests": [],
        "tables": [],
        "assignments": {},
        "metrics": {
            "totalCapacity": total_cap,
            "totalGuests": 0,
            "seatedCount": 0,
            "unseatedCount": 0,
            "bufferSeats": total_cap,
            "harmonyScore": 0.0,
            "softPenalty": 0,
            "hardViolations": 0,
            "softAlerts": 0,
            "splitFamilies": 0,
            "elderlyCount": 0,
            "warmZoneSeats": 0,
            "wheelchairCount": 0,
            "accessibleSeats": 0,
            "vipCount": 0,
            "stageViewSeats": 0,
            "lockedTablesCount": 0,
            "lastResolveMoves": 0,
            "lastResolveAdded": 0,
            "conflictAlerts": [],
            "violationDetails": [],
        },
        "lastDiff": {
            "mode": "NONE",
            "moved_guests": [],
            "newly_seated": [],
            "modified_table_ids": [],
            "rsvp_message": "",
            "parsed_summary": None,
            "timestamp": None,
        },
        "version": 0,
        "updatedAt": utc_now_iso(),
    }


class LocalJsonStore:
    """Thread-safe local JSON + in-memory fallback with version locking."""

    def __init__(self, path: Path = LOCAL_DATA_PATH) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._events: dict[str, dict[str, Any]] = {}
        self._load_from_disk()

    @property
    def backend_name(self) -> str:
        return "local-json"

    def _load_from_disk(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._events = raw
        except (OSError, json.JSONDecodeError):
            self._events = {}

    def _flush_to_disk(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(self._events, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self._path)

    def list_events(self) -> list[dict[str, Any]]:
        with self._lock:
            summaries = [_summarize_event_state(state) for state in self._events.values()]
        summaries.sort(key=lambda item: (item.get("updatedAt") or "", item["eventId"]), reverse=True)
        return summaries

    def get_state(self, event_id: str = DEFAULT_EVENT_ID) -> dict[str, Any]:
        with self._lock:
            state = self._events.get(event_id)
            if state is None:
                return empty_event_state(event_id)
            return copy.deepcopy(state)

    def save_state(
        self,
        state: dict[str, Any],
        expected_version: Optional[int] = None,
        force: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            event_id = state.get("eventId") or DEFAULT_EVENT_ID
            existing = self._events.get(event_id)
            current_version = int(existing.get("version", 0)) if existing else 0

            if not force and expected_version is not None and current_version != expected_version:
                raise VersionConflictError(
                    f"Version conflict for event '{event_id}': expected {expected_version}, found {current_version}."
                )

            next_state = copy.deepcopy(state)
            next_state["eventId"] = event_id
            next_state["version"] = current_version + 1
            next_state["updatedAt"] = utc_now_iso()
            self._events[event_id] = next_state
            self._flush_to_disk()
            return copy.deepcopy(next_state)


class DynamoEventStore:
    """Single-item Amazon DynamoDB store with atomic version checks."""

    def __init__(self, table_name: str, region_name: Optional[str] = None) -> None:
        self._table_name = table_name
        kwargs: dict[str, Any] = {}
        if region_name:
            kwargs["region_name"] = region_name
        self._dynamodb = boto3.resource("dynamodb", **kwargs)
        self._table = self._dynamodb.Table(table_name)

    @property
    def backend_name(self) -> str:
        return f"dynamodb:{self._table_name}"

    def list_events(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        scan_kwargs: dict[str, Any] = {
            "ProjectionExpression": (
                "eventId, #n, tableCount, seatsPerTable, "
                "#m.seatedCount, #m.harmonyScore, #m.totalCapacity, updatedAt"
            ),
            "ExpressionAttributeNames": {"#n": "name", "#m": "metrics"},
        }
        while True:
            resp = self._table.scan(**scan_kwargs)
            items.extend(resp.get("Items") or [])
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key
        summaries = [_summarize_event_state(from_dynamo(item)) for item in items]
        summaries.sort(key=lambda item: (item.get("updatedAt") or "", item["eventId"]), reverse=True)
        return summaries

    def get_state(self, event_id: str = DEFAULT_EVENT_ID) -> dict[str, Any]:
        response = self._table.get_item(Key={"eventId": event_id}, ConsistentRead=True)
        item = response.get("Item")
        if not item:
            return empty_event_state(event_id)
        return from_dynamo(item)

    def save_state(
        self,
        state: dict[str, Any],
        expected_version: Optional[int] = None,
        force: bool = False,
    ) -> dict[str, Any]:
        event_id = state.get("eventId") or DEFAULT_EVENT_ID
        next_version = (int(expected_version) + 1) if expected_version is not None else (int(state.get("version", 0)) + 1)

        next_state = copy.deepcopy(state)
        next_state["eventId"] = event_id
        next_state["version"] = next_version
        next_state["updatedAt"] = utc_now_iso()

        dynamo_item = to_dynamo(next_state)
        put_kwargs: dict[str, Any] = {"Item": dynamo_item}

        if not force and expected_version is not None:
            if expected_version == 0:
                put_kwargs["ConditionExpression"] = "attribute_not_exists(eventId) OR version = :expected"
                put_kwargs["ExpressionAttributeValues"] = {":expected": 0}
            else:
                put_kwargs["ConditionExpression"] = "version = :expected"
                put_kwargs["ExpressionAttributeValues"] = {":expected": expected_version}

        try:
            self._table.put_item(**put_kwargs)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ConditionalCheckFailedException":
                raise VersionConflictError(
                    f"Optimistic lock failed for event '{event_id}' at expected version {expected_version}."
                ) from exc
            raise
        return from_dynamo(dynamo_item)


def _has_aws_credentials() -> bool:
    if boto3 is None:
        return False
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return True
    try:
        session = boto3.session.Session()
        return session.get_credentials() is not None
    except (NoCredentialsError, Exception):
        return False


def create_store() -> LocalJsonStore | DynamoEventStore:
    """Select DynamoDB when DYNAMODB_TABLE and AWS credentials exist; else local JSON."""
    storage_mode = os.environ.get("STORAGE_MODE", "").lower()
    table_name = os.environ.get("DYNAMODB_TABLE", "").strip()

    if storage_mode != "local" and table_name and _has_aws_credentials():
        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        return DynamoEventStore(table_name=table_name, region_name=region)
    return LocalJsonStore()


_STORE_INSTANCE: Optional[LocalJsonStore | DynamoEventStore] = None


def get_store() -> LocalJsonStore | DynamoEventStore:
    global _STORE_INSTANCE
    if _STORE_INSTANCE is None:
        _STORE_INSTANCE = create_store()
    return _STORE_INSTANCE


def reset_store_for_tests(path: Optional[Path] = None) -> LocalJsonStore:
    global _STORE_INSTANCE
    _STORE_INSTANCE = LocalJsonStore(path=path) if path else LocalJsonStore(path=LOCAL_DATA_PATH.with_name("test_state.json"))
    return _STORE_INSTANCE
