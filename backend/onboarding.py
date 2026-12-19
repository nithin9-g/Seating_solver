"""Shared family-level guest onboarding helpers for CSV import & single-family add.

Supports:
  - Strict CSV & JSON row validation (fail-fast with 1-based row numbers)
  - Shared guest expansion with VIP propagation to all members and
    front-packed wheelchair/elderly tag assignment (overlapping strictly when
    elderly_count + wheelchair_count > total_guests)
  - Case-insensitive bidirectional avoid_families resolution ignoring trailing
    "Family" suffix (e.g., "Sharma" <-> "Sharma Family")
  - Warning collection for unknown rival family names (never fails hard)
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any, Optional

REQUIRED_COLUMNS = (
    "family_name",
    "total_guests",
    "elderly_count",
    "wheelchair_count",
    "is_vip",
    "avoid_families",
)


def normalize_family_key(name: str) -> str:
    """Normalize family name for case-insensitive matching, ignoring trailing 'Family'."""
    cleaned = re.sub(r"\s+", " ", (name or "").strip()).lower()
    cleaned = re.sub(r"\s+family$", "", cleaned).strip()
    return cleaned


def _display_family_label(family_name: str) -> str:
    """Format label for expanded guest names (e.g., 'Sharma Family - Guest 1')."""
    name = re.sub(r"\s+", " ", (family_name or "").strip())
    if not name:
        return "Guest Family"
    if re.search(r"\bfamily$", name, flags=re.IGNORECASE):
        return name
    return f"{name} Family"


def _parse_bool(raw: Any, row_label: str, field: str) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)) and raw in (0, 1):
        return bool(raw)
    text = str(raw if raw is not None else "").strip().lower()
    if text in ("", "false", "0", "no", "n"):
        return False
    if text in ("true", "1", "yes", "y"):
        return True
    raise ValueError(f"{row_label}: invalid boolean for '{field}' ('{raw}'). Use true/false or yes/no.")


def _parse_int(raw: Any, row_label: str, field: str, default: Optional[int] = None) -> int:
    if raw is None or str(raw).strip() == "":
        if default is not None:
            return default
        raise ValueError(f"{row_label}: missing integer value for '{field}'.")
    text = str(raw).strip()
    if not re.fullmatch(r"-?\d+", text):
        raise ValueError(f"{row_label}: '{field}' must be a whole number (got '{raw}').")
    return int(text)


def _parse_avoid_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    else:
        items = [tok.strip() for tok in str(raw).split(";") if tok.strip()]
    # Deduplicate while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        k = normalize_family_key(item)
        if k and k not in seen:
            seen.add(k)
            out.append(item)
    return out


def validate_family_row(raw_row: dict[str, Any], row_number: int) -> dict[str, Any]:
    """Validate and normalize a single family onboarding row."""
    row_label = f"Row {row_number}"
    if not isinstance(raw_row, dict):
        raise ValueError(f"{row_label}: expected a family object.")

    # Normalize keys to lowercase/stripped for resilient JSON/CSV parsing
    row = {str(k).strip().lower(): v for k, v in raw_row.items() if k is not None}

    family_name = re.sub(r"\s+", " ", str(row.get("family_name") or "").strip())
    if not family_name:
        raise ValueError(f"{row_label}: 'family_name' is required.")

    total_guests = _parse_int(row.get("total_guests"), row_label, "total_guests")
    if total_guests <= 0:
        raise ValueError(f"{row_label} ({family_name}): 'total_guests' must be at least 1 (got {total_guests}).")

    elderly_count = _parse_int(row.get("elderly_count"), row_label, "elderly_count", default=0)
    wheelchair_count = _parse_int(row.get("wheelchair_count"), row_label, "wheelchair_count", default=0)

    if elderly_count < 0:
        raise ValueError(f"{row_label} ({family_name}): 'elderly_count' cannot be negative.")
    if wheelchair_count < 0:
        raise ValueError(f"{row_label} ({family_name}): 'wheelchair_count' cannot be negative.")
    if elderly_count > total_guests:
        raise ValueError(
            f"{row_label} ({family_name}): 'elderly_count' ({elderly_count}) cannot exceed 'total_guests' ({total_guests})."
        )
    if wheelchair_count > total_guests:
        raise ValueError(
            f"{row_label} ({family_name}): 'wheelchair_count' ({wheelchair_count}) cannot exceed 'total_guests' ({total_guests})."
        )

    is_vip = _parse_bool(row.get("is_vip"), row_label, "is_vip")
    avoid_families = _parse_avoid_list(row.get("avoid_families"))

    return {
        "family_name": family_name,
        "total_guests": total_guests,
        "elderly_count": elderly_count,
        "wheelchair_count": wheelchair_count,
        "is_vip": is_vip,
        "avoid_families": avoid_families,
    }


def parse_family_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse and strictly validate a family onboarding CSV string."""
    text = (csv_text or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("CSV content is empty.")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV is missing a header row.")

    normalized_headers = {h.strip().lower() for h in reader.fieldnames if h}
    missing = [col for col in REQUIRED_COLUMNS if col not in normalized_headers]
    if missing:
        raise ValueError(
            f"CSV is missing required column(s): {', '.join(missing)}. "
            f"Expected: {','.join(REQUIRED_COLUMNS)}"
        )

    rows: list[dict[str, Any]] = []
    errors: list[str] = []

    for idx, raw_row in enumerate(reader, start=2):  # Row 1 is header
        # Skip completely blank trailing lines
        if not any(str(v or "").strip() for v in raw_row.values()):
            continue
        try:
            rows.append(validate_family_row(raw_row, row_number=idx))
        except ValueError as exc:
            errors.append(str(exc))

    if errors:
        raise ValueError("Invalid CSV row(s): " + " | ".join(errors[:5]))
    if not rows:
        raise ValueError("CSV contains no family data rows.")
    return rows


def validate_family_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate a JSON array of family rows with fail-fast error aggregation."""
    if not isinstance(raw_rows, list) or len(raw_rows) == 0:
        raise ValueError("Family list must be a non-empty array.")

    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, raw_row in enumerate(raw_rows, start=1):
        try:
            rows.append(validate_family_row(raw_row, row_number=idx))
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        raise ValueError("Invalid family row(s): " + " | ".join(errors[:5]))
    return rows


def _next_id_counters(existing_guests: list[dict[str, Any]]) -> tuple[int, int]:
    max_gnum = 0
    max_fnum = 0
    for g in existing_guests:
        gm = re.search(r"(\d+)$", str(g.get("guestId") or ""))
        if gm:
            max_gnum = max(max_gnum, int(gm.group(1)))
        fm = re.search(r"(\d+)$", str(g.get("family_id") or ""))
        if fm:
            max_fnum = max(max_fnum, int(fm.group(1)))
    return max_gnum, max_fnum


def expand_family_rows(
    normalized_rows: list[dict[str, Any]],
    existing_guests: Optional[list[dict[str, Any]]] = None,
    source_label: str = "CSV Import",
) -> dict[str, Any]:
    """Expand normalized family rows into guest objects + link bidirectional rivals.

    Does NOT mutate `existing_guests` in place — returns:
      {
        "new_guests": list[dict],
        "updated_existing_guests": list[dict],  # copies with symmetric avoid_guest_ids updated
        "all_guests": list[dict],               # updated_existing_guests + new_guests
        "warnings": list[str],
        "families_added": int,
        "guests_added": int,
      }
    """
    existing = [dict(g, avoid_guest_ids=list(g.get("avoid_guest_ids") or []), must_sit_with=list(g.get("must_sit_with") or [])) for g in (existing_guests or [])]
    max_gnum, max_fnum = _next_id_counters(existing)
    used_fam_ids = {g.get("family_id") for g in existing if g.get("family_id")}

    new_guests: list[dict[str, Any]] = []
    # Track avoid declarations per newly added family row: (member_ids, family_name, avoid_names)
    pending_avoids: list[tuple[list[str], str, list[str]]] = []

    for row in normalized_rows:
        max_fnum += 1
        fam_id = f"FAM-{max_fnum:02d}"
        while fam_id in used_fam_ids:
            max_fnum += 1
            fam_id = f"FAM-{max_fnum:02d}"
        used_fam_ids.add(fam_id)

        fam_name = row["family_name"]
        display_label = _display_family_label(fam_name)
        total = row["total_guests"]
        wc_n = row["wheelchair_count"]
        eld_n = row["elderly_count"]
        is_vip = row["is_vip"]

        # Front-packed tag assignment:
        #   - wheelchair: indices [0 .. wc_n - 1]
        #   - elderly: starts right after wc_n and wraps to 0 only when
        #              wc_n + eld_n > total (minimal natural overlap!)
        #   - vip: applied to EVERY guest in a VIP family row
        wc_indices = set(range(wc_n))
        eld_indices = {(wc_n + offset) % total for offset in range(eld_n)}

        member_ids: list[str] = []
        for idx in range(total):
            max_gnum += 1
            gid = f"G{max_gnum:03d}"
            member_ids.append(gid)

            has_wc = idx in wc_indices
            has_eld = idx in eld_indices

            note_parts: list[str] = []
            if has_wc:
                note_parts.append("Requires wheelchair ramp")
            if has_eld:
                note_parts.append("Prefers heater/warm zone")
            if is_vip:
                note_parts.append("VIP family")

            new_guests.append(
                {
                    "guestId": gid,
                    "name": f"{display_label} - Guest {idx + 1}",
                    "family_id": fam_id,
                    "family_name": fam_name,
                    "relation": source_label,
                    "wheelchair": has_wc,
                    "elderly": has_eld,
                    "vip": is_vip,
                    "must_sit_with": [],
                    "avoid_guest_ids": [],
                    "is_late_rsvp": source_label == "Added Family",
                    "table_id": None,
                    "notes": " · ".join(note_parts),
                }
            )

        # Light immediate-pair link for family cohesion when size >= 2
        if len(member_ids) >= 2:
            new_guests[-total]["must_sit_with"] = [member_ids[1]]
            new_guests[-total + 1]["must_sit_with"] = [member_ids[0]]

        if row["avoid_families"]:
            pending_avoids.append((member_ids, fam_name, row["avoid_families"]))

    all_guests = existing + new_guests
    guest_by_id = {g["guestId"]: g for g in all_guests}

    # Index all guests by normalized family key (allows duplicate family names to all match)
    key_to_ids: dict[str, list[str]] = {}
    for g in all_guests:
        key = normalize_family_key(g.get("family_name") or "")
        if key:
            key_to_ids.setdefault(key, []).append(g["guestId"])

    warnings: list[str] = []
    seen_warnings: set[str] = set()

    for src_ids, src_fam_name, avoid_names in pending_avoids:
        src_id_set = set(src_ids)
        for avoid_name in avoid_names:
            target_key = normalize_family_key(avoid_name)
            target_ids = [gid for gid in key_to_ids.get(target_key, []) if gid not in src_id_set]
            if not target_ids:
                warn_msg = f"Rival family '{avoid_name}' (listed by '{src_fam_name}') was not found and was skipped."
                if warn_msg not in seen_warnings:
                    seen_warnings.add(warn_msg)
                    warnings.append(warn_msg)
                continue

            # Link bidirectionally
            for sid in src_ids:
                s_avoids = set(guest_by_id[sid].get("avoid_guest_ids") or [])
                s_avoids.update(target_ids)
                guest_by_id[sid]["avoid_guest_ids"] = sorted(s_avoids)
            for tid in target_ids:
                t_avoids = set(guest_by_id[tid].get("avoid_guest_ids") or [])
                t_avoids.update(src_ids)
                guest_by_id[tid]["avoid_guest_ids"] = sorted(t_avoids)

    return {
        "new_guests": new_guests,
        "updated_existing_guests": existing,
        "all_guests": all_guests,
        "warnings": warnings,
        "families_added": len(normalized_rows),
        "guests_added": len(new_guests),
    }
