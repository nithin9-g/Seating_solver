"""WhatsApp Late RSVP parser with Amazon Bedrock + deterministic Regex NLP fallback.

When USE_BEDROCK=true and boto3 + AWS credentials are available, calls Amazon Bedrock
to extract structured JSON constraints. Otherwise (default local zero-dependency mode),
parses Indian wedding WhatsApp messages accurately via deterministic regex/keyword NLP.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

try:
    import boto3
except ImportError:  # pragma: no cover - local zero-dependency fallback
    boto3 = None  # type: ignore[assignment]

EXTRA_FIRST_NAMES = [
    "Ramesh", "Suresh", "Dinesh", "Kavita", "Sunita", "Anil", "Ritu", "Pooja",
    "Manoj", "Deepa", "Vikas", "Meera", "Kiran", "Ajay", "Rekha", "Neha",
]


def _extract_primary_family(message: str) -> str:
    """Extract the leading guest/family name (e.g., 'Sharma' from 'Sharma ji + 5 ...')."""
    m = re.search(r"([A-Z][a-z]+)\s+(?:ji|family|uncle|aunt|aunty|cousin|group|team)", message)
    if m:
        return m.group(1)
    m = re.match(r"^\s*([A-Z][a-z]+)\b", message)
    if m:
        return m.group(1)
    return "LateGuest"


def _extract_party_size(message: str) -> int:
    """Extract total party size from patterns like '(6 total)', '+ 5 extra', '5 guests'."""
    # Highest priority: explicit total "(6 total)" or "6 total"
    m = re.search(r"\b(\d{1,2})\s*total\b", message, flags=re.IGNORECASE)
    if m:
        return max(1, min(30, int(m.group(1))))

    # "+ 5 extra" / "+ 5 members" / "+5 guests" => primary guest + 5
    m = re.search(r"\+\s*(\d{1,2})\b", message)
    if m:
        return max(1, min(30, 1 + int(m.group(1))))

    # "6 guests" / "6 people" / "6 members"
    m = re.search(r"\b(\d{1,2})\s*(?:guests?|people|persons?|members?|family)\b", message, flags=re.IGNORECASE)
    if m:
        return max(1, min(30, int(m.group(1))))

    return 1


def _extract_role_count(message: str, patterns: list[str]) -> int:
    for pat in patterns:
        m = re.search(pat, message, flags=re.IGNORECASE)
        if m:
            if m.groups():
                return max(0, int(m.group(1)))
            return 1
    return 0


def _extract_avoid_names(message: str) -> list[str]:
    """Find names mentioned after 'keep away from', 'avoid', 'not near', 'separate from'."""
    avoid_names: list[str] = []
    match = re.search(
        r"(?:keep\s+(?:them\s+)?away\s+from|away\s+from|avoid|not\s+(?:near|with)|separate\s+from|no\s+contact\s+with)\s+([A-Za-z][A-Za-z\s,&]+)",
        message,
        flags=re.IGNORECASE,
    )
    if not match:
        return avoid_names

    raw_clause = match.group(1)
    # Trim trailing sentence clauses
    raw_clause = re.split(r"[.;\n]|(?:\b(?:also|please|thanks|and\s+\d+)\b)", raw_clause, maxsplit=1, flags=re.IGNORECASE)[0]
    for token in re.split(r",|\band\b|&", raw_clause, flags=re.IGNORECASE):
        cleaned = re.sub(r"\b(?:ji|family|uncle|aunt|aunty|the|group)\b", "", token, flags=re.IGNORECASE).strip()
        if cleaned and len(cleaned) >= 2:
            avoid_names.append(cleaned)
    return avoid_names


def _resolve_avoid_guest_ids(
    avoid_names: list[str],
    existing_guests: list[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """Resolve family/guest name strings to concrete existing guestIds."""
    resolved_ids: set[str] = set()
    matched_labels: list[str] = []

    for name in avoid_names:
        needle = name.lower()
        hits = [
            g
            for g in existing_guests
            if needle == (g.get("family_name") or "").lower()
            or needle in (g.get("name") or "").lower()
            or needle in (g.get("family_name") or "").lower()
        ]
        if hits:
            fam_names = sorted({h.get("family_name", name) for h in hits})
            matched_labels.extend(fam_names)
            for h in hits:
                resolved_ids.add(h["guestId"])

    return sorted(resolved_ids), sorted(set(matched_labels))


def _build_guest_objects(
    primary_family: str,
    total_size: int,
    elderly_count: int,
    wheelchair_count: int,
    vip_count: int,
    avoid_ids: list[str],
    existing_guests: list[dict[str, Any]],
    raw_message: str,
) -> list[dict[str, Any]]:
    # Determine unique guestId and family_id counters
    max_gnum = 0
    max_fnum = 0
    for g in existing_guests:
        gm = re.search(r"(\d+)$", g.get("guestId", ""))
        if gm:
            max_gnum = max(max_gnum, int(gm.group(1)))
        fm = re.search(r"(\d+)$", g.get("family_id", ""))
        if fm:
            max_fnum = max(max_fnum, int(fm.group(1)))

    # Avoid colliding with an existing family_id while keeping late group cohesive
    existing_fam_ids = {g.get("family_id") for g in existing_guests}
    family_id = f"FAM-LATE-{max_fnum + 1:02d}"
    suffix = 1
    while family_id in existing_fam_ids:
        suffix += 1
        family_id = f"FAM-LATE-{max_fnum + suffix:02d}"

    elderly_left = min(elderly_count, total_size)
    wheelchair_left = min(wheelchair_count, total_size)
    vip_left = min(vip_count, total_size)

    # Front-pack wheelchair [0..wc-1], elderly right after (wrapping if wc+eld > total),
    # and VIP across the group starting from index 0.
    wc_indices = set(range(wheelchair_left))
    eld_indices = {(wheelchair_left + offset) % total_size for offset in range(elderly_left)} if total_size else set()
    vip_indices = set(range(vip_left))

    new_guests: list[dict[str, Any]] = []
    member_ids: list[str] = []

    for i in range(total_size):
        gid = f"G{max_gnum + i + 1:03d}"
        member_ids.append(gid)

        is_wc = i in wc_indices
        is_elderly = i in eld_indices
        is_vip = i in vip_indices

        if i == 0:
            name = f"{primary_family} ji"
        else:
            fname = EXTRA_FIRST_NAMES[(max_gnum + i) % len(EXTRA_FIRST_NAMES)]
            tag = " (Elder)" if is_elderly else (" (WC)" if is_wc else "")
            name = f"{fname} {primary_family}{tag}"

        notes_parts = ["Late RSVP"]
        if is_wc:
            notes_parts.append("Wheelchair ramp")
        if is_elderly:
            notes_parts.append("Needs heater/warm zone")
        if is_vip:
            notes_parts.append("VIP stage view")

        new_guests.append(
            {
                "guestId": gid,
                "name": name,
                "family_id": family_id,
                "family_name": primary_family,
                "relation": "Late WhatsApp RSVP",
                "wheelchair": is_wc,
                "elderly": is_elderly,
                "vip": is_vip,
                "must_sit_with": [],
                "avoid_guest_ids": list(avoid_ids),
                "is_late_rsvp": True,
                "table_id": None,
                "notes": " · ".join(notes_parts),
                "source_message": raw_message.strip(),
            }
        )

    # Link head & second member if party has >= 2 guests
    if len(member_ids) >= 2:
        new_guests[0]["must_sit_with"] = [member_ids[1]]
        new_guests[1]["must_sit_with"] = [member_ids[0]]

    return new_guests


def _try_bedrock_parse(message: str) -> dict[str, Any] | None:
    """Optional Amazon Bedrock JSON extractor (enabled only when USE_BEDROCK=true)."""
    if os.environ.get("USE_BEDROCK", "").lower() != "true" or boto3 is None:
        return None

    model_id = os.environ.get("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"

    prompt = (
        "Extract Indian wedding late RSVP details as strict JSON with keys: "
        "primary_family (string), total_size (int), elderly_count (int), "
        "wheelchair_count (int), vip_count (int), avoid_names (list of strings). "
        "Return ONLY valid JSON.\n"
        f"Message: {message}"
    )

    try:
        client = boto3.client("bedrock-runtime", region_name=region)
        body = json.dumps(
            {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 256,
                "temperature": 0.0,
                "messages": [{"role": "user", "content": prompt}],
            }
        )
        response = client.invoke_model(
            modelId=model_id,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
        payload = json.loads(response["body"].read().decode("utf-8"))
        text = payload["content"][0]["text"].strip()
        # Strip optional markdown code fences
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
        parsed = json.loads(text)
        if isinstance(parsed, dict) and parsed.get("total_size"):
            return parsed
    except Exception:
        return None
    return None


def parse_whatsapp_rsvp(
    message: str,
    existing_guests: list[dict[str, Any]],
) -> dict[str, Any]:
    """Parse a free-text WhatsApp RSVP message into structured guest records."""
    cleaned_msg = (message or "").strip()
    if not cleaned_msg:
        raise ValueError("RSVP message cannot be empty.")

    bedrock_result = _try_bedrock_parse(cleaned_msg)
    parser_engine = "bedrock" if bedrock_result else "regex-nlp-fallback"

    if bedrock_result:
        primary_family = str(bedrock_result.get("primary_family") or _extract_primary_family(cleaned_msg))
        total_size = max(1, min(30, int(bedrock_result.get("total_size") or _extract_party_size(cleaned_msg))))
        elderly_count = max(0, int(bedrock_result.get("elderly_count") or 0))
        wheelchair_count = max(0, int(bedrock_result.get("wheelchair_count") or 0))
        vip_count = max(0, int(bedrock_result.get("vip_count") or 0))
        avoid_names = [str(x) for x in (bedrock_result.get("avoid_names") or [])]
    else:
        primary_family = _extract_primary_family(cleaned_msg)
        total_size = _extract_party_size(cleaned_msg)
        elderly_count = _extract_role_count(
            cleaned_msg,
            [
                r"(\d{1,2})\s*(?:elderly|elders?|seniors?|dadi|dada|nani|nana|heater)",
                r"(?:elderly|elders?|seniors?|need\s+heater|warm\s+zone)",
            ],
        )
        wheelchair_count = _extract_role_count(
            cleaned_msg,
            [
                r"(\d{1,2})\s*(?:wheelchair|accessible|ramp|walker)",
                r"(?:wheelchair|accessible|ramp)",
            ],
        )
        vip_count = _extract_role_count(
            cleaned_msg,
            [
                r"(\d{1,2})\s*(?:vip|stage\s*view|front\s*row)",
                r"(?:vip|stage\s*view|front\s*row)",
            ],
        )
        avoid_names = _extract_avoid_names(cleaned_msg)

    avoid_guest_ids, matched_rival_families = _resolve_avoid_guest_ids(avoid_names, existing_guests)
    unmatched_avoid_names = [
        name for name in avoid_names
        if not any(
            name.lower() == m.lower() or name.lower() in m.lower()
            for m in matched_rival_families
        )
    ]

    new_guests = _build_guest_objects(
        primary_family=primary_family,
        total_size=total_size,
        elderly_count=elderly_count,
        wheelchair_count=wheelchair_count,
        vip_count=vip_count,
        avoid_ids=avoid_guest_ids,
        existing_guests=existing_guests,
        raw_message=cleaned_msg,
    )

    return {
        "parser_engine": parser_engine,
        "message": cleaned_msg,
        "primary_family": primary_family,
        "total_guests": len(new_guests),
        "elderly_count": sum(1 for g in new_guests if g["elderly"]),
        "wheelchair_count": sum(1 for g in new_guests if g["wheelchair"]),
        "vip_count": sum(1 for g in new_guests if g["vip"]),
        "avoid_names_raw": avoid_names,
        "unmatched_avoid_names": unmatched_avoid_names,
        "matched_rival_families": matched_rival_families,
        "avoid_guest_ids": avoid_guest_ids,
        "new_guests": new_guests,
    }


def build_guest_objects_from_parsed(
    parsed_payload: dict[str, Any],
    existing_guests: list[dict[str, Any]],
    raw_message: str = "",
) -> dict[str, Any]:
    """Build guest records directly from user-confirmed/edited preview fields."""
    primary_family = re.sub(r"\s+", " ", str(parsed_payload.get("primary_family") or "").strip())
    if not primary_family:
        raise ValueError("Family name is required.")

    total_size = int(parsed_payload.get("total_guests") or 0)
    if total_size < 1 or total_size > 30:
        raise ValueError("Total guests must be between 1 and 30.")

    elderly_count = max(0, int(parsed_payload.get("elderly_count") or 0))
    wheelchair_count = max(0, int(parsed_payload.get("wheelchair_count") or 0))
    vip_count = max(0, int(parsed_payload.get("vip_count") or 0))
    if elderly_count > total_size:
        raise ValueError("Elderly count cannot exceed total guests.")
    if wheelchair_count > total_size:
        raise ValueError("Wheelchair count cannot exceed total guests.")
    if vip_count > total_size:
        raise ValueError("VIP count cannot exceed total guests.")

    # Resolve avoid families cleanly (support avoid_families list of names and/or avoid_guest_ids)
    avoid_families_raw = parsed_payload.get("avoid_families")
    if avoid_families_raw is None:
        avoid_families_raw = parsed_payload.get("matched_rival_families") or []
    if isinstance(avoid_families_raw, str):
        avoid_names = [x.strip() for x in re.split(r"[,;]", avoid_families_raw) if x.strip()]
    else:
        avoid_names = [str(x).strip() for x in avoid_families_raw if str(x).strip()]

    avoid_guest_ids, matched_rival_families = _resolve_avoid_guest_ids(avoid_names, existing_guests)
    existing_ids = {g["guestId"] for g in existing_guests}
    for explicit_id in (parsed_payload.get("avoid_guest_ids") or []):
        if explicit_id in existing_ids and explicit_id not in avoid_guest_ids:
            avoid_guest_ids.append(explicit_id)
    avoid_guest_ids = sorted(set(avoid_guest_ids))

    # Refresh matched labels if explicit IDs were supplied
    if avoid_guest_ids and not matched_rival_families:
        matched_rival_families = sorted({
            g.get("family_name", "")
            for g in existing_guests
            if g["guestId"] in set(avoid_guest_ids) and g.get("family_name")
        })

    cleaned_msg = (raw_message or parsed_payload.get("message") or "").strip() or (
        f"{primary_family} ({total_size} guests confirmed via preview)"
    )

    new_guests = _build_guest_objects(
        primary_family=primary_family,
        total_size=total_size,
        elderly_count=elderly_count,
        wheelchair_count=wheelchair_count,
        vip_count=vip_count,
        avoid_ids=avoid_guest_ids,
        existing_guests=existing_guests,
        raw_message=cleaned_msg,
    )

    return {
        "parser_engine": str(parsed_payload.get("parser_engine") or "preview-confirmed"),
        "message": cleaned_msg,
        "primary_family": primary_family,
        "total_guests": len(new_guests),
        "elderly_count": sum(1 for g in new_guests if g["elderly"]),
        "wheelchair_count": sum(1 for g in new_guests if g["wheelchair"]),
        "vip_count": sum(1 for g in new_guests if g["vip"]),
        "avoid_names_raw": avoid_names,
        "matched_rival_families": matched_rival_families,
        "avoid_guest_ids": avoid_guest_ids,
        "new_guests": new_guests,
    }
