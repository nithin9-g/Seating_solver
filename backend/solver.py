"""Hybrid Shaadi Seating Solver: Family-Block Bin Packing + Simulated Annealing.

Stages:
  0. Family Size Guardrail:
     Partitions any atomic family / must_sit_with connected component with
     len > table capacity (10) into balanced sub-blocks of <= 10 (keeping
     wheelchair and elderly subgroups cohesive where possible).
  1. Greedy Family-Block Bin Packing:
     Places blocks sorted by (has_wheelchair, has_elderly, rival_count,
     has_vip, block_size) descending into valid unlocked tables minimizing
     soft penalty (with simple displacement/repair fallback if needed).
  2. Simulated Annealing / Local Swap Search:
     Runs 2,000 iterations of valid guest relocates, guest swaps, and small
     block relocations using table-local delta scoring while strictly
     forbidding hard-constraint regressions.

Minimal-Disruption Re-Solver (mode="LATE_RSVP"):
  - Freezes tables where is_locked is True (never touched).
  - Anchors existing seated guests with a +25 penalty per moved guest.
  - Returns exact move diffs, newly seated guests, modified table IDs,
    harmony score, hard violations, soft alerts, and portable-heater
    Conflict Alerts when elderly guests exceed warm_zone seat capacity.
"""

from __future__ import annotations

import copy
import math
import random
from collections import defaultdict, deque
from typing import Any, Optional

TABLE_CAPACITY = 10

# Default soft penalty weights
PENALTY_ELDERLY_NO_WARM = 15
PENALTY_VIP_NO_STAGE = 10
PENALTY_SPLIT_FAMILY = 20
PENALTY_MOVED_GUEST = 25

DEFAULT_WEIGHTS: dict[str, int] = {
    "elderly_no_warm": PENALTY_ELDERLY_NO_WARM,
    "vip_no_stage": PENALTY_VIP_NO_STAGE,
    "split_family": PENALTY_SPLIT_FAMILY,
    "moved_guest": PENALTY_MOVED_GUEST,
}

# Hard constraint penalty (infinite relative to soft penalties)
PENALTY_HARD = 100_000


def resolve_weights(weights: Optional[dict[str, Any]] = None) -> dict[str, int]:
    out = dict(DEFAULT_WEIGHTS)
    if isinstance(weights, dict):
        for k in DEFAULT_WEIGHTS:
            if k in weights and weights[k] is not None:
                try:
                    out[k] = max(0, int(weights[k]))
                except (TypeError, ValueError):
                    pass
    return out


def _table_has_tag(table: dict[str, Any], tag: str) -> bool:
    return tag in table.get("tags", []) or table.get("zone") == tag


def _build_symmetric_rival_map(guests: list[dict[str, Any]]) -> dict[str, set[str]]:
    guest_ids = {g["guestId"] for g in guests}
    rivals: dict[str, set[str]] = defaultdict(set)
    for g in guests:
        gid = g["guestId"]
        for rid in g.get("avoid_guest_ids", []) or []:
            if rid in guest_ids and rid != gid:
                rivals[gid].add(rid)
                rivals[rid].add(gid)
    return rivals


def build_atomic_blocks(
    guests: list[dict[str, Any]],
    max_block_size: int = TABLE_CAPACITY,
) -> list[list[dict[str, Any]]]:
    """Group guests by family_id & must_sit_with and split any block > max_block_size.

    Family Size Guardrail: keeps wheelchair and elderly guests together inside
    cohesive sub-blocks when splitting a large clan (e.g., 12-member Patel clan
    -> balanced sub-blocks of 6 and 6).
    """
    if not guests:
        return []

    by_id = {g["guestId"]: g for g in guests}
    adj: dict[str, set[str]] = defaultdict(set)

    # Group by family_id
    by_family: dict[str, list[str]] = defaultdict(list)
    for g in guests:
        gid = g["guestId"]
        fam = g.get("family_id") or gid
        by_family[fam].append(gid)
    for member_ids in by_family.values():
        for i in range(len(member_ids) - 1):
            a, b = member_ids[i], member_ids[i + 1]
            adj[a].add(b)
            adj[b].add(a)

    # Also merge explicit must_sit_with edges
    for g in guests:
        gid = g["guestId"]
        for peer in g.get("must_sit_with", []) or []:
            if peer in by_id and peer != gid:
                adj[gid].add(peer)
                adj[peer].add(gid)

    # Connected components
    visited: set[str] = set()
    raw_blocks: list[list[dict[str, Any]]] = []
    for g in guests:
        gid = g["guestId"]
        if gid in visited:
            continue
        queue = deque([gid])
        visited.add(gid)
        comp: list[dict[str, Any]] = []
        while queue:
            cur = queue.popleft()
            comp.append(by_id[cur])
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        raw_blocks.append(comp)

    # Apply Family Size Guardrail (<= max_block_size)
    final_blocks: list[list[dict[str, Any]]] = []
    for block in raw_blocks:
        if len(block) <= max_block_size:
            final_blocks.append(block)
            continue

        # Sort so wheelchair, then elderly, then VIP stay adjacent when splitting
        ordered = sorted(
            block,
            key=lambda x: (
                0 if x.get("wheelchair") else 1,
                0 if x.get("elderly") else 1,
                0 if x.get("vip") else 1,
                x["guestId"],
            ),
        )
        num_parts = math.ceil(len(ordered) / max_block_size)
        base_size, remainder = divmod(len(ordered), num_parts)
        cursor = 0
        for part_idx in range(num_parts):
            part_len = base_size + (1 if part_idx < remainder else 0)
            final_blocks.append(ordered[cursor : cursor + part_len])
            cursor += part_len

    return final_blocks


def _table_has_rival(
    guest_id: str,
    table_guests: list[str],
    rivals: dict[str, set[str]],
    ignore_ids: Optional[set[str]] = None,
) -> bool:
    g_rivals = rivals.get(guest_id)
    if not g_rivals:
        return False
    for other_id in table_guests:
        if ignore_ids and other_id in ignore_ids:
            continue
        if other_id in g_rivals:
            return True
    return False


def _is_hard_valid_for_guest(
    guest: dict[str, Any],
    table: dict[str, Any],
    table_guests: list[str],
    rivals: dict[str, set[str]],
    ignore_ids: Optional[set[str]] = None,
) -> bool:
    if guest.get("wheelchair") and not _table_has_tag(table, "accessible"):
        return False
    if _table_has_rival(guest["guestId"], table_guests, rivals, ignore_ids=ignore_ids):
        return False
    return True


def _guest_zone_penalty(
    guest: dict[str, Any],
    table: dict[str, Any],
    weights: Optional[dict[str, int]] = None,
) -> int:
    w_warm = weights["elderly_no_warm"] if weights else PENALTY_ELDERLY_NO_WARM
    w_vip = weights["vip_no_stage"] if weights else PENALTY_VIP_NO_STAGE
    penalty = 0
    if guest.get("elderly") and not _table_has_tag(table, "warm_zone"):
        penalty += w_warm
    if guest.get("vip") and not _table_has_tag(table, "stage_view"):
        penalty += w_vip
    return penalty


def _compute_max_possible_penalty(
    guests: list[dict[str, Any]],
    mode: str,
    weights: Optional[dict[str, int]] = None,
) -> float:
    w = weights or DEFAULT_WEIGHTS
    elderly_n = sum(1 for g in guests if g.get("elderly"))
    vip_n = sum(1 for g in guests if g.get("vip"))
    families = {g.get("family_id") or g["guestId"] for g in guests}
    max_pen = (
        elderly_n * w["elderly_no_warm"]
        + vip_n * w["vip_no_stage"]
        + max(1, len(families)) * w["split_family"]
    )
    if mode == "LATE_RSVP":
        max_pen += len(guests) * 2
    return float(max(1, max_pen))


def evaluate_plan(
    guests: list[dict[str, Any]],
    tables: list[dict[str, Any]],
    assignments: dict[str, str],
    previous_assignments: Optional[dict[str, str]] = None,
    mode: str = "FULL",
    weights: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Compute harmony index, hard violations, soft alerts, and conflict alerts."""
    w = resolve_weights(weights)
    table_by_id = {t["tableId"]: t for t in tables}
    guest_by_id = {g["guestId"]: g for g in guests}
    rivals = _build_symmetric_rival_map(guests)

    seats_by_table: dict[str, list[str]] = {t["tableId"]: [] for t in tables}
    for gid, tid in assignments.items():
        if gid in guest_by_id and tid in seats_by_table:
            seats_by_table[tid].append(gid)

    violation_details: list[dict[str, Any]] = []
    # 1. Capacity violations
    for tid, gids in seats_by_table.items():
        cap = int(table_by_id[tid].get("capacity", TABLE_CAPACITY))
        if len(gids) > cap:
            violation_details.append(
                {
                    "type": "capacity",
                    "tableId": tid,
                    "message": f"{tid} exceeds capacity ({len(gids)}/{cap}).",
                }
            )

    # 2. Wheelchair accessibility violations & zone match tracking
    elderly_unwarmed = 0
    vip_unstaged = 0
    wc_violations = 0
    family_tables: dict[str, set[str]] = defaultdict(set)

    for gid, tid in assignments.items():
        g = guest_by_id.get(gid)
        t = table_by_id.get(tid)
        if not g or not t:
            continue
        if g.get("wheelchair") and not _table_has_tag(t, "accessible"):
            wc_violations += 1
            violation_details.append(
                {
                    "type": "wheelchair",
                    "tableId": tid,
                    "guestId": gid,
                    "message": f"{g['name']} requires an accessible table (currently at {tid}).",
                }
            )
        if g.get("elderly") and not _table_has_tag(t, "warm_zone"):
            elderly_unwarmed += 1
        if g.get("vip") and not _table_has_tag(t, "stage_view"):
            vip_unstaged += 1
        family_tables[g.get("family_id") or gid].add(tid)

    # 3. Rival pair violations (deduplicated)
    seen_rival_pairs: set[tuple[str, str]] = set()
    for tid, gids in seats_by_table.items():
        gid_set = set(gids)
        for gid in gids:
            for rid in rivals.get(gid, set()):
                if rid in gid_set:
                    pair = (min(gid, rid), max(gid, rid))
                    if pair not in seen_rival_pairs:
                        seen_rival_pairs.add(pair)
                        g_a = guest_by_id[pair[0]]["name"]
                        g_b = guest_by_id[pair[1]]["name"]
                        violation_details.append(
                            {
                                "type": "rival",
                                "tableId": tid,
                                "guestIds": list(pair),
                                "message": f"Rival pair {g_a} and {g_b} share table {tid}.",
                            }
                        )

    # 4. Unseated guests
    unseated_ids = [g["guestId"] for g in guests if g["guestId"] not in assignments]

    # Split families (a family spanning > 1 table; note clans > 10 must naturally span >= 2)
    family_sizes: dict[str, int] = defaultdict(int)
    for g in guests:
        family_sizes[g.get("family_id") or g["guestId"]] += 1

    split_families = 0
    extra_family_splits = 0
    max_table_cap = max((int(t.get("capacity", TABLE_CAPACITY)) for t in tables), default=TABLE_CAPACITY)
    max_table_cap = max(1, max_table_cap)
    for fam_id, tset in family_tables.items():
        min_tables = math.ceil(family_sizes[fam_id] / max_table_cap)
        if len(tset) > 1:
            split_families += 1
        if len(tset) > min_tables:
            extra_family_splits += len(tset) - min_tables

    moved_count = 0
    if previous_assignments:
        for gid, old_tid in previous_assignments.items():
            if gid in assignments and assignments[gid] != old_tid:
                moved_count += 1

    penalty_warm = elderly_unwarmed * w["elderly_no_warm"]
    penalty_vip = vip_unstaged * w["vip_no_stage"]
    penalty_split = extra_family_splits * w["split_family"]
    soft_penalty = penalty_warm + penalty_vip + penalty_split
    max_possible = _compute_max_possible_penalty(guests, mode, w)
    harmony_score = (
        max(0.0, min(100.0, round(100.0 * (1.0 - soft_penalty / max_possible), 1)))
        if assignments
        else 0.0
    )

    # Zone capacity stats
    warm_zone_seats = sum(int(t.get("capacity", TABLE_CAPACITY)) for t in tables if _table_has_tag(t, "warm_zone"))
    accessible_seats = sum(int(t.get("capacity", TABLE_CAPACITY)) for t in tables if _table_has_tag(t, "accessible"))
    stage_view_seats = sum(int(t.get("capacity", TABLE_CAPACITY)) for t in tables if _table_has_tag(t, "stage_view"))
    elderly_total = sum(1 for g in guests if g.get("elderly"))
    wheelchair_total = sum(1 for g in guests if g.get("wheelchair"))
    vip_total = sum(1 for g in guests if g.get("vip"))
    total_capacity = sum(int(t.get("capacity", TABLE_CAPACITY)) for t in tables)
    elderly_seated = sum(1 for gid in assignments if guest_by_id.get(gid, {}).get("elderly"))
    vip_seated = sum(1 for gid in assignments if guest_by_id.get(gid, {}).get("vip"))
    wc_seated = sum(1 for gid in assignments if guest_by_id.get(gid, {}).get("wheelchair"))
    elderly_at_warm = max(0, elderly_seated - elderly_unwarmed)
    vip_at_stage = max(0, vip_seated - vip_unstaged)
    wc_at_accessible = max(0, wc_seated - wc_violations)

    # Conflict Alerts (actionable operational recommendations once guests are seated)
    conflict_alerts: list[dict[str, Any]] = []
    if assignments:
        if elderly_total > warm_zone_seats or elderly_unwarmed > 0:
            overflow = max(elderly_total - warm_zone_seats, elderly_unwarmed)
            # Recommend the unlocked general/non-warm table holding the most elderly guests
            candidate_tables: list[tuple[int, int, str, str]] = []
            for t in tables:
                tid = t["tableId"]
                if _table_has_tag(t, "warm_zone") or t.get("is_locked"):
                    continue
                elderly_here = sum(1 for gid in seats_by_table[tid] if guest_by_id[gid].get("elderly"))
                if elderly_here > 0:
                    is_general = 1 if t.get("zone") == "general" else 0
                    candidate_tables.append((elderly_here, is_general, tid, t.get("name", tid)))
            candidate_tables.sort(key=lambda x: (-x[0], -x[1], x[2]))

            rec_table_id = candidate_tables[0][2] if candidate_tables else None
            rec_elderly = candidate_tables[0][0] if candidate_tables else 0

            if not rec_table_id:
                fallback_gen = next(
                    (t["tableId"] for t in tables if t.get("zone") == "general" and not t.get("is_locked")),
                    None,
                )
                rec_table_id = fallback_gen

            if rec_table_id:
                msg = (
                    f"Warm Zone at capacity ({elderly_total} elderly guests vs {warm_zone_seats} heated seats). "
                    f"Recommend converting {rec_table_id} to Warm Zone (add portable heater"
                    + (f" — covers {rec_elderly} elderly guest(s)" if rec_elderly else "")
                    + ")."
                )
            else:
                msg = (
                    f"Warm Zone at capacity ({elderly_total} elderly guests vs {warm_zone_seats} heated seats). "
                    f"No unlocked table available to convert."
                )
            conflict_alerts.append(
                {
                    "id": "warm-zone-overflow",
                    "severity": "warning",
                    "type": "warm_zone_capacity",
                    "overflowCount": overflow,
                    "recommendedTableId": rec_table_id,
                    "elderlyAtRecommended": rec_elderly,
                    "message": msg,
                    "actionLabel": f"Convert {rec_table_id} to Warm Zone" if rec_table_id else None,
                }
            )

        if wheelchair_total > accessible_seats:
            conflict_alerts.append(
                {
                    "id": "accessible-overflow",
                    "severity": "error",
                    "type": "accessible_capacity",
                    "overflowCount": wheelchair_total - accessible_seats,
                    "recommendedTableId": None,
                    "message": (
                        f"Accessible capacity exceeded ({wheelchair_total} wheelchair guests vs {accessible_seats} accessible seats)."
                    ),
                }
            )

        if violation_details:
            conflict_alerts.append(
                {
                    "id": "hard-constraint-alert",
                    "severity": "error",
                    "type": "hard_violation",
                    "count": len(violation_details),
                    "message": (
                        f"{len(violation_details)} hard constraint conflict(s) detected. "
                        "Unlock conflicting tables or adjust guest constraints."
                    ),
                }
            )

    soft_alerts = elderly_unwarmed + vip_unstaged + extra_family_splits

    return {
        "totalCapacity": total_capacity,
        "totalGuests": len(guests),
        "seatedCount": len(assignments),
        "unseatedCount": len(unseated_ids),
        "bufferSeats": max(0, total_capacity - len(assignments)),
        "harmonyScore": harmony_score,
        "softPenalty": soft_penalty,
        "maxPossiblePenalty": max_possible,
        "penaltyWarm": penalty_warm,
        "penaltyVip": penalty_vip,
        "penaltySplit": penalty_split,
        "weights": w,
        "hardViolations": len(violation_details),
        "softAlerts": soft_alerts,
        "elderlyUnwarmed": elderly_unwarmed,
        "vipUnstaged": vip_unstaged,
        "splitFamilies": split_families,
        "extraFamilySplits": extra_family_splits,
        "elderlyCount": elderly_total,
        "elderlyAtWarm": elderly_at_warm,
        "warmZoneSeats": warm_zone_seats,
        "wheelchairCount": wheelchair_total,
        "wheelchairAtAccessible": wc_at_accessible,
        "accessibleSeats": accessible_seats,
        "vipCount": vip_total,
        "vipAtStage": vip_at_stage,
        "stageViewSeats": stage_view_seats,
        "lockedTablesCount": sum(1 for t in tables if t.get("is_locked")),
        "lockedGuestsCount": sum(1 for g in guests if g.get("is_locked")),
        "lastResolveMoves": moved_count,
        "conflictAlerts": conflict_alerts,
        "violationDetails": violation_details,
    }


def _block_priority_key(
    block: list[dict[str, Any]],
    rivals: dict[str, set[str]],
) -> tuple[int, float, int, float, int]:
    size = max(1, len(block))
    has_wc = 1 if any(g.get("wheelchair") for g in block) else 0
    elderly_ratio = sum(1 for g in block if g.get("elderly")) / size
    rival_count = sum(len(rivals.get(g["guestId"], set())) for g in block)
    vip_ratio = sum(1 for g in block if g.get("vip")) / size
    return (has_wc, elderly_ratio, rival_count, vip_ratio, len(block))


def _block_placement_score(
    block: list[dict[str, Any]],
    table: dict[str, Any],
    existing_ids: list[str],
    guest_by_id: dict[str, dict[str, Any]],
    rivals: dict[str, set[str]],
    family_table_map: dict[str, dict[str, int]],
) -> int:
    """Lower is better. Returns >= PENALTY_HARD if any hard constraint fails."""
    cap = int(table.get("capacity", TABLE_CAPACITY))
    if len(existing_ids) + len(block) > cap:
        return PENALTY_HARD * 10

    score = 0
    block_ids = {g["guestId"] for g in block}
    has_wc = any(g.get("wheelchair") for g in block)
    has_elderly = any(g.get("elderly") for g in block)
    has_vip = any(g.get("vip") for g in block)

    for g in block:
        gid = g["guestId"]
        if g.get("wheelchair") and not _table_has_tag(table, "accessible"):
            return PENALTY_HARD * 5
        if _table_has_rival(gid, existing_ids, rivals, ignore_ids=block_ids):
            return PENALTY_HARD * 4
        score += _guest_zone_penalty(g, table)

        # Avoid splitting a family already seated at a different table
        fam_id = g.get("family_id") or gid
        other_tables = family_table_map.get(fam_id, {})
        if other_tables and table["tableId"] not in other_tables:
            score += PENALTY_SPLIT_FAMILY // max(1, len(block))

    # Strongly preserve specialized zone capacity for guests who actually need it
    zone = table.get("zone")
    if zone == "accessible" and not has_wc:
        score += 18
    if zone == "warm_zone" and not has_elderly:
        score += 14
    if zone == "stage_view" and not has_vip:
        score += 8

    # Check if this family is NOT being split at all vs already split
    # Reward exact bin fit and penalize leaving small awkward gaps (1 or 2 seats)
    leftover = cap - (len(existing_ids) + len(block))
    if leftover == 0:
        score -= 6
    elif leftover == 1:
        score += 4
    elif leftover == 2:
        score += 2
    else:
        score += leftover // 4

    return score


def _table_soft_cost(
    table: dict[str, Any],
    gids: list[str],
    guest_by_id: dict[str, dict[str, Any]],
    prev_assignments: dict[str, str],
    move_penalty: int,
) -> int:
    """Table-local zone + displacement cost (fast delta evaluation for SA)."""
    tid = table["tableId"]
    cost = 0
    for gid in gids:
        g = guest_by_id[gid]
        cost += _guest_zone_penalty(g, table)
        if move_penalty and prev_assignments.get(gid) not in (None, tid):
            cost += move_penalty
    return cost


def _family_split_delta_for_guest(
    fam_id: str,
    from_tid: str,
    to_tid: str,
    fam_counts: dict[str, dict[str, int]],
    split_weight: int = PENALTY_SPLIT_FAMILY,
) -> int:
    """O(1) delta in extra-family-table count cost when moving 1 guest from_tid -> to_tid."""
    if from_tid == to_tid:
        return 0
    counts = fam_counts[fam_id]
    old_n = counts.get(from_tid, 0)
    new_n = counts.get(to_tid, 0)
    delta_tables = 0
    if old_n == 1:
        delta_tables -= 1  # leaving from_tid vacates this family from from_tid
    if new_n == 0:
        delta_tables += 1  # entering to_tid adds a new table for this family
    return delta_tables * split_weight


def _family_split_delta_for_batch(
    fam_id: str,
    from_tid: str,
    to_tid: str,
    count: int,
    fam_counts: dict[str, dict[str, int]],
    split_weight: int = PENALTY_SPLIT_FAMILY,
) -> int:
    """O(1) delta in family-table count cost when moving `count` members from_tid -> to_tid."""
    if from_tid == to_tid or count <= 0:
        return 0
    counts = fam_counts[fam_id]
    old_n = counts.get(from_tid, 0)
    new_n = counts.get(to_tid, 0)
    delta_tables = 0
    if old_n <= count:
        delta_tables -= 1
    if new_n == 0:
        delta_tables += 1
    return delta_tables * split_weight


def _move_guest_state(
    gid: str,
    fam_id: str,
    from_tid: str,
    to_tid: str,
    seats_by_table: dict[str, list[str]],
    assignments: dict[str, str],
    family_table_map: dict[str, dict[str, int]],
) -> None:
    seats_by_table[from_tid].remove(gid)
    seats_by_table[to_tid].append(gid)
    assignments[gid] = to_tid
    family_table_map[fam_id][from_tid] -= 1
    if family_table_map[fam_id][from_tid] <= 0:
        del family_table_map[fam_id][from_tid]
    family_table_map[fam_id][to_tid] += 1


def _place_single_guest_best_effort(
    guest: dict[str, Any],
    unlocked_tables: list[dict[str, Any]],
    seats_by_table: dict[str, list[str]],
    guest_by_id: dict[str, dict[str, Any]],
    rivals: dict[str, set[str]],
    family_table_map: dict[str, dict[str, int]],
) -> Optional[str]:
    """Place a single guest into the best valid unlocked table (with hard-valid filter)."""
    gid = guest["guestId"]
    fam_id = guest.get("family_id") or gid
    best_tid: Optional[str] = None
    best_score = 10**9

    for t in unlocked_tables:
        tid = t["tableId"]
        cap = int(t.get("capacity", TABLE_CAPACITY))
        occupants = seats_by_table[tid]
        if len(occupants) >= cap:
            continue
        if not _is_hard_valid_for_guest(guest, t, occupants, rivals):
            continue
        score = _guest_zone_penalty(guest, t)
        fam_tables = family_table_map.get(fam_id, {})
        if fam_tables:
            if tid in fam_tables:
                # Strong consolidation bonus to keep overflow members on one shared table
                score -= 12 + fam_tables[tid] * 0.5
            else:
                score += PENALTY_SPLIT_FAMILY
        if t.get("zone") == "accessible" and not guest.get("wheelchair"):
            score += 22
        if t.get("zone") == "warm_zone" and not guest.get("elderly"):
            score += 14
        if t.get("zone") == "stage_view" and not guest.get("vip"):
            score += 8
        # Slight preference for tighter fill when consolidating
        score += (cap - len(occupants) - 1) * 0.15
        if score < best_score:
            best_score = score
            best_tid = tid

    return best_tid


def _place_single_guest_with_swap_repair(
    guest: dict[str, Any],
    unlocked_tables: list[dict[str, Any]],
    seats_by_table: dict[str, list[str]],
    guest_by_id: dict[str, dict[str, Any]],
    rivals: dict[str, set[str]],
    family_table_map: dict[str, dict[str, int]],
    assignments: dict[str, str],
) -> Optional[str]:
    """Attempt 1-hop displacement repair if no unlocked table can directly accept guest."""
    gid = guest["guestId"]
    table_by_id = {t["tableId"]: t for t in unlocked_tables}

    for src_table in unlocked_tables:
        src_tid = src_table["tableId"]
        if guest.get("wheelchair") and not _table_has_tag(src_table, "accessible"):
            continue
        occupants = list(seats_by_table[src_tid])
        cap = int(src_table.get("capacity", TABLE_CAPACITY))

        # Identify occupants blocking guest (either rival conflict or full table)
        if len(occupants) < cap:
            blockers = [oid for oid in occupants if oid in rivals.get(gid, set())]
            if len(blockers) != 1:
                continue
        else:
            rivals_here = [oid for oid in occupants if oid in rivals.get(gid, set())]
            if len(rivals_here) > 1:
                continue
            blockers = rivals_here if rivals_here else sorted(
                occupants,
                key=lambda oid: (
                    1 if guest_by_id[oid].get("wheelchair") else 0,
                    1 if guest_by_id[oid].get("elderly") else 0,
                    1 if guest_by_id[oid].get("vip") else 0,
                ),
            )

        for blocker_id in blockers:
            blocker = guest_by_id[blocker_id]
            remaining_at_src = [oid for oid in occupants if oid != blocker_id]
            if not _is_hard_valid_for_guest(guest, src_table, remaining_at_src, rivals):
                continue

            # Find destination table for blocker
            dest_candidates = [t for t in unlocked_tables if t["tableId"] != src_tid]
            dest_tid = _place_single_guest_best_effort(
                blocker, dest_candidates, seats_by_table, guest_by_id, rivals, family_table_map
            )
            if dest_tid is None:
                continue

            # Apply relocation
            seats_by_table[src_tid].remove(blocker_id)
            seats_by_table[dest_tid].append(blocker_id)
            assignments[blocker_id] = dest_tid
            b_fam = blocker.get("family_id") or blocker_id
            family_table_map[b_fam][src_tid] -= 1
            if family_table_map[b_fam][src_tid] <= 0:
                del family_table_map[b_fam][src_tid]
            family_table_map[b_fam][dest_tid] += 1

            seats_by_table[src_tid].append(gid)
            assignments[gid] = src_tid
            g_fam = guest.get("family_id") or gid
            family_table_map[g_fam][src_tid] += 1
            return src_tid

    return None


def _compute_total_soft_cost(
    assignments: dict[str, str],
    table_by_id: dict[str, dict[str, Any]],
    guest_by_id: dict[str, dict[str, Any]],
    family_table_map: dict[str, dict[str, int]],
    prev_assignments: dict[str, str],
    move_penalty: int,
    weights: dict[str, int],
) -> int:
    cost = 0
    for gid, tid in assignments.items():
        g = guest_by_id[gid]
        cost += _guest_zone_penalty(g, table_by_id[tid], weights)
        if move_penalty and prev_assignments.get(gid) not in (None, tid):
            cost += move_penalty
    # Family spread term (monotonically aligned with extra_family_splits since len >= min_tables)
    w_split = weights["split_family"]
    for tcounts in family_table_map.values():
        if len(tcounts) > 1:
            cost += (len(tcounts) - 1) * w_split
    return cost


def _group_unlocked_family_at_table(
    fam_id: str,
    tid: str,
    seats_by_table: dict[str, list[str]],
    guest_by_id: dict[str, dict[str, Any]],
    locked_guest_ids: set[str],
) -> list[str]:
    return [
        gid
        for gid in seats_by_table[tid]
        if gid not in locked_guest_ids and (guest_by_id[gid].get("family_id") or gid) == fam_id
    ]


def _run_simulated_annealing(
    unlocked_tables: list[dict[str, Any]],
    table_by_id: dict[str, dict[str, Any]],
    seats_by_table: dict[str, list[str]],
    assignments: dict[str, str],
    guest_by_id: dict[str, dict[str, Any]],
    rivals: dict[str, set[str]],
    family_table_map: dict[str, dict[str, int]],
    prev_assignments: dict[str, str],
    locked_guest_ids: set[str],
    move_penalty: int,
    iterations: int,
    rng: random.Random,
    weights: Optional[dict[str, int]] = None,
) -> None:
    """Multi-operator SA (block relocate, block swap, split consolidation, guest swap/relocate).

    Tracks and restores the lowest-cost valid state discovered so SA can never
    regress below the greedy Stage 1 baseline.
    """
    if len(unlocked_tables) < 2 or iterations <= 0:
        return

    w = resolve_weights(weights)
    w_split = w["split_family"]
    unlocked_ids = [t["tableId"] for t in unlocked_tables]
    movable_guests = [gid for gid in assignments if gid not in locked_guest_ids]
    if not movable_guests:
        return

    current_cost = _compute_total_soft_cost(
        assignments, table_by_id, guest_by_id, family_table_map, prev_assignments, move_penalty, w
    )
    best_cost = current_cost
    best_assignments = dict(assignments)

    # Higher start temperature lets SA cross +20 split / +10 VIP barriers to reorganize blocks
    t_start = 18.0 if move_penalty == 0 else 8.0
    t_end = 0.08
    cooling = (t_end / t_start) ** (1.0 / max(1, iterations))
    temp = t_start

    for _ in range(iterations):
        move_type = rng.random()

        if move_type < 0.28:
            # 1) Family-sub-block relocate: move all unlocked members of fam from tid_a -> tid_b
            gid = rng.choice(movable_guests)
            from_tid = assignments[gid]
            to_tid = rng.choice(unlocked_ids)
            if to_tid == from_tid:
                temp *= cooling
                continue

            fam_id = guest_by_id[gid].get("family_id") or gid
            group = _group_unlocked_family_at_table(fam_id, from_tid, seats_by_table, guest_by_id, locked_guest_ids)
            if not group:
                temp *= cooling
                continue

            to_table = table_by_id[to_tid]
            if len(seats_by_table[to_tid]) + len(group) > int(to_table.get("capacity", TABLE_CAPACITY)):
                temp *= cooling
                continue

            # Hard constraint check for every guest in group against existing occupants at to_tid
            valid = True
            for mgid in group:
                if not _is_hard_valid_for_guest(guest_by_id[mgid], to_table, seats_by_table[to_tid], rivals):
                    valid = False
                    break
            if not valid:
                temp *= cooling
                continue

            from_table = table_by_id[from_tid]
            delta = _family_split_delta_for_batch(fam_id, from_tid, to_tid, len(group), family_table_map, w_split)
            for mgid in group:
                g = guest_by_id[mgid]
                old_l = _guest_zone_penalty(g, from_table, w) + (
                    move_penalty if move_penalty and prev_assignments.get(mgid) not in (None, from_tid) else 0
                )
                new_l = _guest_zone_penalty(g, to_table, w) + (
                    move_penalty if move_penalty and prev_assignments.get(mgid) not in (None, to_tid) else 0
                )
                delta += new_l - old_l

            if delta <= 0 or rng.random() < math.exp(-delta / max(0.05, temp)):
                for mgid in group:
                    _move_guest_state(mgid, fam_id, from_tid, to_tid, seats_by_table, assignments, family_table_map)
                current_cost += delta
                if current_cost < best_cost:
                    best_cost = current_cost
                    best_assignments = dict(assignments)

        elif move_type < 0.54:
            # 2) Family-sub-block swap between two tables (fixes Verma<->Singhal / VIP<->General in 1 step!)
            tid_a, tid_b = rng.sample(unlocked_ids, 2)
            if not seats_by_table[tid_a] or not seats_by_table[tid_b]:
                temp *= cooling
                continue

            gid_a = rng.choice(seats_by_table[tid_a])
            gid_b = rng.choice(seats_by_table[tid_b])
            if gid_a in locked_guest_ids or gid_b in locked_guest_ids:
                temp *= cooling
                continue

            fam_a = guest_by_id[gid_a].get("family_id") or gid_a
            fam_b = guest_by_id[gid_b].get("family_id") or gid_b
            if fam_a == fam_b:
                temp *= cooling
                continue

            group_a = _group_unlocked_family_at_table(fam_a, tid_a, seats_by_table, guest_by_id, locked_guest_ids)
            group_b = _group_unlocked_family_at_table(fam_b, tid_b, seats_by_table, guest_by_id, locked_guest_ids)
            table_a = table_by_id[tid_a]
            table_b = table_by_id[tid_b]
            cap_a = int(table_a.get("capacity", TABLE_CAPACITY))
            cap_b = int(table_b.get("capacity", TABLE_CAPACITY))

            if (len(seats_by_table[tid_a]) - len(group_a) + len(group_b) > cap_a) or (
                len(seats_by_table[tid_b]) - len(group_b) + len(group_a) > cap_b
            ):
                temp *= cooling
                continue

            set_a = set(group_a)
            set_b = set(group_b)
            valid = True
            for mgid in group_a:
                if not _is_hard_valid_for_guest(guest_by_id[mgid], table_b, seats_by_table[tid_b], rivals, ignore_ids=set_b):
                    valid = False
                    break
            if valid:
                for mgid in group_b:
                    if not _is_hard_valid_for_guest(guest_by_id[mgid], table_a, seats_by_table[tid_a], rivals, ignore_ids=set_a):
                        valid = False
                        break
            if not valid:
                temp *= cooling
                continue

            delta = (
                _family_split_delta_for_batch(fam_a, tid_a, tid_b, len(group_a), family_table_map, w_split)
                + _family_split_delta_for_batch(fam_b, tid_b, tid_a, len(group_b), family_table_map, w_split)
            )
            for mgid in group_a:
                g = guest_by_id[mgid]
                delta += (_guest_zone_penalty(g, table_b, w) - _guest_zone_penalty(g, table_a, w))
                if move_penalty:
                    old_m = move_penalty if prev_assignments.get(mgid) not in (None, tid_a) else 0
                    new_m = move_penalty if prev_assignments.get(mgid) not in (None, tid_b) else 0
                    delta += new_m - old_m
            for mgid in group_b:
                g = guest_by_id[mgid]
                delta += (_guest_zone_penalty(g, table_a, w) - _guest_zone_penalty(g, table_b, w))
                if move_penalty:
                    old_m = move_penalty if prev_assignments.get(mgid) not in (None, tid_b) else 0
                    new_m = move_penalty if prev_assignments.get(mgid) not in (None, tid_a) else 0
                    delta += new_m - old_m

            if delta <= 0 or rng.random() < math.exp(-delta / max(0.05, temp)):
                for mgid in group_a:
                    _move_guest_state(mgid, fam_a, tid_a, tid_b, seats_by_table, assignments, family_table_map)
                for mgid in group_b:
                    _move_guest_state(mgid, fam_b, tid_b, tid_a, seats_by_table, assignments, family_table_map)
                current_cost += delta
                if current_cost < best_cost:
                    best_cost = current_cost
                    best_assignments = dict(assignments)

        elif move_type < 0.74:
            # 3) Targeted split-family consolidation (reunites Jain, Kothari, overflow WC families)
            split_fams = [fid for fid, tc in family_table_map.items() if len(tc) > 1]
            if not split_fams:
                temp *= cooling
                continue
            fam_id = rng.choice(split_fams)
            fam_tables = list(family_table_map[fam_id].items())
            fam_tables.sort(key=lambda item: item[1])
            from_tid = fam_tables[0][0]
            to_tid = fam_tables[-1][0]
            if table_by_id[from_tid].get("is_locked") or table_by_id[to_tid].get("is_locked"):
                temp *= cooling
                continue

            group = _group_unlocked_family_at_table(fam_id, from_tid, seats_by_table, guest_by_id, locked_guest_ids)
            if not group:
                temp *= cooling
                continue

            to_table = table_by_id[to_tid]
            from_table = table_by_id[from_tid]
            cap_to = int(to_table.get("capacity", TABLE_CAPACITY))
            open_slots = cap_to - len(seats_by_table[to_tid])
            if open_slots >= len(group) and all(
                _is_hard_valid_for_guest(guest_by_id[mgid], to_table, seats_by_table[to_tid], rivals)
                for mgid in group
            ):
                delta = _family_split_delta_for_batch(fam_id, from_tid, to_tid, len(group), family_table_map, w_split)
                for mgid in group:
                    g = guest_by_id[mgid]
                    delta += _guest_zone_penalty(g, to_table, w) - _guest_zone_penalty(g, from_table, w)
                    if move_penalty:
                        old_m = move_penalty if prev_assignments.get(mgid) not in (None, from_tid) else 0
                        new_m = move_penalty if prev_assignments.get(mgid) not in (None, to_tid) else 0
                        delta += new_m - old_m
                if delta <= 0 or rng.random() < math.exp(-delta / max(0.05, temp)):
                    for mgid in group:
                        _move_guest_state(mgid, fam_id, from_tid, to_tid, seats_by_table, assignments, family_table_map)
                    current_cost += delta
                    if current_cost < best_cost:
                        best_cost = current_cost
                        best_assignments = dict(assignments)
            else:
                # Try swapping 1 guest from group with 1 non-family guest at to_tid
                mgid = rng.choice(group)
                other_candidates = [
                    oid
                    for oid in seats_by_table[to_tid]
                    if oid not in locked_guest_ids and (guest_by_id[oid].get("family_id") or oid) != fam_id
                ]
                if not other_candidates:
                    temp *= cooling
                    continue
                oid = rng.choice(other_candidates)
                g_m = guest_by_id[mgid]
                g_o = guest_by_id[oid]
                fam_o = g_o.get("family_id") or oid
                if not _is_hard_valid_for_guest(g_m, to_table, seats_by_table[to_tid], rivals, ignore_ids={oid}):
                    temp *= cooling
                    continue
                if not _is_hard_valid_for_guest(g_o, from_table, seats_by_table[from_tid], rivals, ignore_ids={mgid}):
                    temp *= cooling
                    continue
                delta = (
                    _family_split_delta_for_guest(fam_id, from_tid, to_tid, family_table_map, w_split)
                    + _family_split_delta_for_guest(fam_o, to_tid, from_tid, family_table_map, w_split)
                    + (_guest_zone_penalty(g_m, to_table, w) - _guest_zone_penalty(g_m, from_table, w))
                    + (_guest_zone_penalty(g_o, from_table, w) - _guest_zone_penalty(g_o, to_table, w))
                )
                if move_penalty:
                    delta += (
                        (move_penalty if prev_assignments.get(mgid) not in (None, to_tid) else 0)
                        - (move_penalty if prev_assignments.get(mgid) not in (None, from_tid) else 0)
                        + (move_penalty if prev_assignments.get(oid) not in (None, from_tid) else 0)
                        - (move_penalty if prev_assignments.get(oid) not in (None, to_tid) else 0)
                    )
                if delta <= 0 or rng.random() < math.exp(-delta / max(0.05, temp)):
                    _move_guest_state(mgid, fam_id, from_tid, to_tid, seats_by_table, assignments, family_table_map)
                    _move_guest_state(oid, fam_o, to_tid, from_tid, seats_by_table, assignments, family_table_map)
                    current_cost += delta
                    if current_cost < best_cost:
                        best_cost = current_cost
                        best_assignments = dict(assignments)

        elif move_type < 0.87:
            # 4) 1-guest relocate from A -> B
            gid = rng.choice(movable_guests)
            from_tid = assignments[gid]
            to_tid = rng.choice(unlocked_ids)
            if to_tid == from_tid:
                temp *= cooling
                continue

            to_table = table_by_id[to_tid]
            from_table = table_by_id[from_tid]
            if len(seats_by_table[to_tid]) >= int(to_table.get("capacity", TABLE_CAPACITY)):
                temp *= cooling
                continue

            g = guest_by_id[gid]
            if not _is_hard_valid_for_guest(g, to_table, seats_by_table[to_tid], rivals):
                temp *= cooling
                continue

            old_local = _guest_zone_penalty(g, from_table, w) + (
                move_penalty if move_penalty and prev_assignments.get(gid) not in (None, from_tid) else 0
            )
            new_local = _guest_zone_penalty(g, to_table, w) + (
                move_penalty if move_penalty and prev_assignments.get(gid) not in (None, to_tid) else 0
            )
            fam_id = g.get("family_id") or gid
            split_delta = _family_split_delta_for_guest(fam_id, from_tid, to_tid, family_table_map, w_split)
            delta = (new_local - old_local) + split_delta

            if delta <= 0 or rng.random() < math.exp(-delta / max(0.05, temp)):
                _move_guest_state(gid, fam_id, from_tid, to_tid, seats_by_table, assignments, family_table_map)
                current_cost += delta
                if current_cost < best_cost:
                    best_cost = current_cost
                    best_assignments = dict(assignments)
        else:
            # 5) 2-guest swap between A and B
            gid_a = rng.choice(movable_guests)
            tid_a = assignments[gid_a]
            tid_b = rng.choice(unlocked_ids)
            if tid_b == tid_a or not seats_by_table[tid_b]:
                temp *= cooling
                continue

            gid_b = rng.choice(seats_by_table[tid_b])
            if gid_b in locked_guest_ids or gid_b == gid_a:
                temp *= cooling
                continue

            g_a = guest_by_id[gid_a]
            g_b = guest_by_id[gid_b]
            table_a = table_by_id[tid_a]
            table_b = table_by_id[tid_b]

            if not _is_hard_valid_for_guest(g_a, table_b, seats_by_table[tid_b], rivals, ignore_ids={gid_b}):
                temp *= cooling
                continue
            if not _is_hard_valid_for_guest(g_b, table_a, seats_by_table[tid_a], rivals, ignore_ids={gid_a}):
                temp *= cooling
                continue

            old_local = (
                _guest_zone_penalty(g_a, table_a, w)
                + _guest_zone_penalty(g_b, table_b, w)
                + (move_penalty if move_penalty and prev_assignments.get(gid_a) not in (None, tid_a) else 0)
                + (move_penalty if move_penalty and prev_assignments.get(gid_b) not in (None, tid_b) else 0)
            )
            new_local = (
                _guest_zone_penalty(g_a, table_b, w)
                + _guest_zone_penalty(g_b, table_a, w)
                + (move_penalty if move_penalty and prev_assignments.get(gid_a) not in (None, tid_b) else 0)
                + (move_penalty if move_penalty and prev_assignments.get(gid_b) not in (None, tid_a) else 0)
            )

            fam_a = g_a.get("family_id") or gid_a
            fam_b = g_b.get("family_id") or gid_b
            if fam_a == fam_b:
                split_delta = 0
            else:
                split_delta = (
                    _family_split_delta_for_guest(fam_a, tid_a, tid_b, family_table_map, w_split)
                    + _family_split_delta_for_guest(fam_b, tid_b, tid_a, family_table_map, w_split)
                )

            delta = (new_local - old_local) + split_delta
            if delta <= 0 or rng.random() < math.exp(-delta / max(0.05, temp)):
                _move_guest_state(gid_a, fam_a, tid_a, tid_b, seats_by_table, assignments, family_table_map)
                _move_guest_state(gid_b, fam_b, tid_b, tid_a, seats_by_table, assignments, family_table_map)
                current_cost += delta
                if current_cost < best_cost:
                    best_cost = current_cost
                    best_assignments = dict(assignments)

        temp *= cooling

    # Restore best valid assignment snapshot discovered during search
    if best_cost < current_cost:
        assignments.clear()
        assignments.update(best_assignments)
        for tid in seats_by_table:
            seats_by_table[tid].clear()
        for gid, tid in assignments.items():
            seats_by_table[tid].append(gid)
        family_table_map.clear()
        family_table_map.update(_recompute_family_map(assignments, guest_by_id))


def _deterministic_polish(
    unlocked_tables: list[dict[str, Any]],
    table_by_id: dict[str, dict[str, Any]],
    seats_by_table: dict[str, list[str]],
    assignments: dict[str, str],
    guest_by_id: dict[str, dict[str, Any]],
    rivals: dict[str, set[str]],
    family_table_map: dict[str, dict[str, int]],
    locked_guest_ids: set[str],
    weights: dict[str, int],
) -> None:
    """Fast hill-climbing polish after SA:
    1) Merge split family fragments whenever a sibling table has room or a valid 1-to-1 swap.
    2) Move/swap unlocked VIP sub-blocks into Stage View (and elderly into Warm Zone) when beneficial.
    3) Evacuate non-wheelchair stragglers off accessible tables to reunite with their families
       or pack whole wheelchair families together cleanly.
    """
    if len(unlocked_tables) < 2:
        return

    w_split = weights["split_family"]
    unlocked_ids = [t["tableId"] for t in unlocked_tables]

    def _can_move_group(group: list[str], to_tid: str, ignore_ids: Optional[set[str]] = None) -> bool:
        to_table = table_by_id[to_tid]
        return all(
            _is_hard_valid_for_guest(guest_by_id[mg], to_table, seats_by_table[to_tid], rivals, ignore_ids=ignore_ids)
            for mg in group
        )

    def _group_zone_cost(group: list[str], tid: str) -> int:
        tbl = table_by_id[tid]
        return sum(_guest_zone_penalty(guest_by_id[mg], tbl, weights) for mg in group)

    for _pass in range(6):
        improved = False

        # Pass A: Reunite split family fragments onto a sibling table with open capacity
        split_fams = [fid for fid, tc in list(family_table_map.items()) if len(tc) > 1]
        for fam_id in split_fams:
            tc = family_table_map.get(fam_id)
            if not tc or len(tc) < 2:
                continue
            ordered_tids = [tid for tid, _ in sorted(tc.items(), key=lambda x: x[1])]
            for from_tid in ordered_tids:
                if table_by_id[from_tid].get("is_locked"):
                    continue
                group = _group_unlocked_family_at_table(fam_id, from_tid, seats_by_table, guest_by_id, locked_guest_ids)
                if not group:
                    continue
                for to_tid in reversed(ordered_tids):
                    if to_tid == from_tid or table_by_id[to_tid].get("is_locked"):
                        continue
                    to_table = table_by_id[to_tid]
                    open_n = int(to_table.get("capacity", TABLE_CAPACITY)) - len(seats_by_table[to_tid])
                    if open_n >= len(group) and _can_move_group(group, to_tid):
                        delta = (
                            _family_split_delta_for_batch(fam_id, from_tid, to_tid, len(group), family_table_map, w_split)
                            + _group_zone_cost(group, to_tid)
                            - _group_zone_cost(group, from_tid)
                        )
                        if delta < 0:
                            for mg in group:
                                _move_guest_state(mg, fam_id, from_tid, to_tid, seats_by_table, assignments, family_table_map)
                            improved = True
                            break
                if improved:
                    break

        # Pass B: Free-space-aware family block upgrades into Stage View / Warm Zone
        for tid_a in unlocked_ids:
            table_a = table_by_id[tid_a]
            if not _table_has_tag(table_a, "stage_view") and not _table_has_tag(table_a, "warm_zone"):
                continue
            fams_a = list({guest_by_id[g].get("family_id") or g for g in seats_by_table[tid_a]})
            for fam_a in fams_a:
                group_a = _group_unlocked_family_at_table(fam_a, tid_a, seats_by_table, guest_by_id, locked_guest_ids)
                if not group_a:
                    continue
                set_a = set(group_a)
                for tid_b in unlocked_ids:
                    if tid_b == tid_a:
                        continue
                    table_b = table_by_id[tid_b]
                    # Only inspect families at tid_b that currently pay a zone penalty
                    fams_b = list({
                        guest_by_id[g].get("family_id") or g
                        for g in seats_by_table[tid_b]
                        if _guest_zone_penalty(guest_by_id[g], table_b, weights) > 0
                    })
                    for fam_b in fams_b:
                        if fam_b == fam_a:
                            continue
                        group_b = _group_unlocked_family_at_table(fam_b, tid_b, seats_by_table, guest_by_id, locked_guest_ids)
                        if not group_b:
                            continue
                        cap_a = int(table_a.get("capacity", TABLE_CAPACITY))
                        cap_b = int(table_b.get("capacity", TABLE_CAPACITY))
                        if (len(seats_by_table[tid_a]) - len(group_a) + len(group_b) > cap_a) or (
                            len(seats_by_table[tid_b]) - len(group_b) + len(group_a) > cap_b
                        ):
                            continue
                        set_b = set(group_b)
                        if not _can_move_group(group_a, tid_b, ignore_ids=set_b):
                            continue
                        if not _can_move_group(group_b, tid_a, ignore_ids=set_a):
                            continue
                        delta = (
                            _family_split_delta_for_batch(fam_a, tid_a, tid_b, len(group_a), family_table_map, w_split)
                            + _family_split_delta_for_batch(fam_b, tid_b, tid_a, len(group_b), family_table_map, w_split)
                            + _group_zone_cost(group_a, tid_b) - _group_zone_cost(group_a, tid_a)
                            + _group_zone_cost(group_b, tid_a) - _group_zone_cost(group_b, tid_b)
                        )
                        if delta < 0:
                            for mg in group_a:
                                _move_guest_state(mg, fam_a, tid_a, tid_b, seats_by_table, assignments, family_table_map)
                            for mg in group_b:
                                _move_guest_state(mg, fam_b, tid_b, tid_a, seats_by_table, assignments, family_table_map)
                            improved = True
                            break
                    if improved:
                        break
                if improved:
                    break
            if improved:
                break

        # Pass C: Swap a single non-split/general guest out of a sibling's table to reunite a split family
        if not improved:
            split_fams = [fid for fid, tc in list(family_table_map.items()) if len(tc) > 1]
            for fam_id in split_fams:
                tc = family_table_map.get(fam_id)
                if not tc or len(tc) < 2:
                    continue
                ordered_tids = [tid for tid, _ in sorted(tc.items(), key=lambda x: x[1])]
                from_tid = ordered_tids[0]
                to_tid = ordered_tids[-1]
                if table_by_id[from_tid].get("is_locked") or table_by_id[to_tid].get("is_locked"):
                    continue
                group_m = _group_unlocked_family_at_table(fam_id, from_tid, seats_by_table, guest_by_id, locked_guest_ids)
                if not group_m:
                    continue
                # Find any other family block at to_tid whose size matches <= open+group_m
                fams_at_to = list({
                    guest_by_id[g].get("family_id") or g
                    for g in seats_by_table[to_tid]
                    if (guest_by_id[g].get("family_id") or g) != fam_id
                })
                for fam_o in fams_at_to:
                    group_o = _group_unlocked_family_at_table(fam_o, to_tid, seats_by_table, guest_by_id, locked_guest_ids)
                    if not group_o:
                        continue
                    cap_from = int(table_by_id[from_tid].get("capacity", TABLE_CAPACITY))
                    cap_to = int(table_by_id[to_tid].get("capacity", TABLE_CAPACITY))
                    if (len(seats_by_table[from_tid]) - len(group_m) + len(group_o) > cap_from) or (
                        len(seats_by_table[to_tid]) - len(group_o) + len(group_m) > cap_to
                    ):
                        continue
                    if not _can_move_group(group_m, to_tid, ignore_ids=set(group_o)):
                        continue
                    if not _can_move_group(group_o, from_tid, ignore_ids=set(group_m)):
                        continue
                    delta = (
                        _family_split_delta_for_batch(fam_id, from_tid, to_tid, len(group_m), family_table_map, w_split)
                        + _family_split_delta_for_batch(fam_o, to_tid, from_tid, len(group_o), family_table_map, w_split)
                        + _group_zone_cost(group_m, to_tid) - _group_zone_cost(group_m, from_tid)
                        + _group_zone_cost(group_o, from_tid) - _group_zone_cost(group_o, to_tid)
                    )
                    if delta < 0:
                        for mg in group_m:
                            _move_guest_state(mg, fam_id, from_tid, to_tid, seats_by_table, assignments, family_table_map)
                        for mg in group_o:
                            _move_guest_state(mg, fam_o, to_tid, from_tid, seats_by_table, assignments, family_table_map)
                        improved = True
                        break
                if improved:
                    break

        if not improved:
            break


def _recompute_family_map(
    assignments: dict[str, str],
    guest_by_id: dict[str, dict[str, Any]],
) -> dict[str, dict[str, int]]:
    fam_map: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for gid, tid in assignments.items():
        g = guest_by_id.get(gid)
        if not g:
            continue
        fam_id = g.get("family_id") or gid
        fam_map[fam_id][tid] += 1
    return fam_map


def solve_seating(
    guests: list[dict[str, Any]],
    tables: list[dict[str, Any]],
    current_assignments: Optional[dict[str, str]] = None,
    mode: str = "FULL",
    sa_iterations: int = 2000,
    seed: int = 42,
    weights: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run Hybrid Seating Solver (Bin Packing + Multi-Operator Simulated Annealing).

    Returns:
      {
        "assignments": dict[guestId, tableId],
        "tables": list[updated table dicts],
        "guests": list[updated guest dicts],
        "metrics": dict,
        "moved_guests": [{guestId, name, fromTable, toTable}],
        "newly_seated": [{guestId, name, toTable}],
        "modified_table_ids": [tableId, ...],
        "split_blocks_info": list[dict],
        "unseated_guest_ids": list[str],
      }
    """
    mode = (mode or "FULL").upper()
    w = resolve_weights(weights)
    rng = random.Random(seed)
    guests_copy = copy.deepcopy(guests)
    tables_copy = copy.deepcopy(tables)
    guest_by_id = {g["guestId"]: g for g in guests_copy}
    table_by_id = {t["tableId"]: t for t in tables_copy}
    rivals = _build_symmetric_rival_map(guests_copy)

    prev_assignments: dict[str, str] = {}
    if current_assignments:
        prev_assignments = {
            gid: tid
            for gid, tid in current_assignments.items()
            if gid in guest_by_id and tid in table_by_id
        }

    # Check total capacity
    total_capacity = sum(int(t.get("capacity", TABLE_CAPACITY)) for t in tables_copy)
    if len(guests_copy) > total_capacity:
        raise ValueError(
            f"Guest count ({len(guests_copy)}) exceeds venue capacity ({total_capacity})."
        )

    seats_by_table: dict[str, list[str]] = {t["tableId"]: [] for t in tables_copy}
    assignments: dict[str, str] = {}
    locked_guest_ids: set[str] = set()

    # Keep locked tables intact in BOTH modes if they already have valid seated guests;
    # also honor per-guest locks (guest["is_locked"] == True) for pinned guests.
    for t in tables_copy:
        if t.get("is_locked"):
            tid = t["tableId"]
            existing_ids = [gid for gid, assigned_tid in prev_assignments.items() if assigned_tid == tid]
            for gid in existing_ids:
                seats_by_table[tid].append(gid)
                assignments[gid] = tid
                locked_guest_ids.add(gid)

    for gid, tid in prev_assignments.items():
        if gid in assignments:
            continue
        if guest_by_id[gid].get("is_locked") and not table_by_id[tid].get("is_locked"):
            cap = int(table_by_id[tid].get("capacity", TABLE_CAPACITY))
            if len(seats_by_table[tid]) < cap:
                seats_by_table[tid].append(gid)
                assignments[gid] = tid
                locked_guest_ids.add(gid)

    if mode == "LATE_RSVP":
        for gid, tid in prev_assignments.items():
            if gid in assignments:
                continue
            cap = int(table_by_id[tid].get("capacity", TABLE_CAPACITY))
            if len(seats_by_table[tid]) < cap:
                seats_by_table[tid].append(gid)
                assignments[gid] = tid

    unlocked_tables = [t for t in tables_copy if not t.get("is_locked")]
    family_table_map = _recompute_family_map(assignments, guest_by_id)

    # Identify unseated guests to pack
    unseated_guests = [g for g in guests_copy if g["guestId"] not in assignments]

    # Record family-size guardrail splits for transparency
    max_table_cap = max((int(t.get("capacity", TABLE_CAPACITY)) for t in tables_copy), default=TABLE_CAPACITY)
    max_table_cap = max(1, max_table_cap)
    split_blocks_info: list[dict[str, Any]] = []
    fam_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for g in guests_copy:
        fam_groups[g.get("family_id") or g["guestId"]].append(g)
    for fam_id, members in fam_groups.items():
        if len(members) > max_table_cap:
            split_blocks_info.append(
                {
                    "family_id": fam_id,
                    "family_name": members[0].get("family_name", fam_id),
                    "original_size": len(members),
                    "sub_blocks": math.ceil(len(members) / max_table_cap),
                }
            )

    # Stage 1: Family-Block Bin Packing
    blocks = build_atomic_blocks(unseated_guests, max_block_size=max_table_cap)
    blocks.sort(key=lambda b: _block_priority_key(b, rivals), reverse=True)

    leftover_guests: list[dict[str, Any]] = []
    for block in blocks:
        best_table: Optional[dict[str, Any]] = None
        best_score = PENALTY_HARD

        for t in unlocked_tables:
            score = _block_placement_score(
                block,
                t,
                seats_by_table[t["tableId"]],
                guest_by_id,
                rivals,
                family_table_map,
            )
            if score < best_score:
                best_score = score
                best_table = t

        if best_table is not None:
            tid = best_table["tableId"]
            for g in block:
                gid = g["guestId"]
                seats_by_table[tid].append(gid)
                assignments[gid] = tid
                fam_id = g.get("family_id") or gid
                family_table_map[fam_id][tid] += 1
        else:
            # Try individual placement for block members
            for g in sorted(
                block,
                key=lambda x: (
                    0 if x.get("wheelchair") else 1,
                    0 if x.get("elderly") else 1,
                    0 if x.get("vip") else 1,
                ),
            ):
                dest_tid = _place_single_guest_best_effort(
                    g, unlocked_tables, seats_by_table, guest_by_id, rivals, family_table_map
                )
                if dest_tid is not None:
                    gid = g["guestId"]
                    seats_by_table[dest_tid].append(gid)
                    assignments[gid] = dest_tid
                    fam_id = g.get("family_id") or gid
                    family_table_map[fam_id][dest_tid] += 1
                else:
                    leftover_guests.append(g)

    # Repair pass for any leftover guests (1-hop displacement)
    still_unplaced: list[dict[str, Any]] = []
    for g in leftover_guests:
        dest_tid = _place_single_guest_with_swap_repair(
            g,
            unlocked_tables,
            seats_by_table,
            guest_by_id,
            rivals,
            family_table_map,
            assignments,
        )
        if dest_tid is None:
            still_unplaced.append(g)

    # Final best-effort placement (only triggered when locked tables make 0-violation impossible)
    for g in still_unplaced:
        open_unlocked = [
            t for t in unlocked_tables if len(seats_by_table[t["tableId"]]) < int(t.get("capacity", TABLE_CAPACITY))
        ]
        if not open_unlocked:
            break
        # Prefer accessible table for wheelchair guest even if rival exists, else fewest rivals
        open_unlocked.sort(
            key=lambda t: (
                0 if (not g.get("wheelchair") or _table_has_tag(t, "accessible")) else 1,
                sum(1 for oid in seats_by_table[t["tableId"]] if oid in rivals.get(g["guestId"], set())),
                _guest_zone_penalty(g, t),
                t["tableId"],
            )
        )
        dest_tid = open_unlocked[0]["tableId"]
        gid = g["guestId"]
        seats_by_table[dest_tid].append(gid)
        assignments[gid] = dest_tid
        fam_id = g.get("family_id") or gid
        family_table_map[fam_id][dest_tid] += 1

    # Stage 2: Simulated Annealing / Local Swap Search (2,000 iterations)
    # Only run heavy SA in FULL mode, or a lighter anchored SA in LATE_RSVP mode
    # that penalizes moving existing guests by +25 per guest.
    if mode == "LATE_RSVP":
        _run_simulated_annealing(
            unlocked_tables=unlocked_tables,
            table_by_id=table_by_id,
            seats_by_table=seats_by_table,
            assignments=assignments,
            guest_by_id=guest_by_id,
            rivals=rivals,
            family_table_map=family_table_map,
            prev_assignments=prev_assignments,
            locked_guest_ids=locked_guest_ids,
            move_penalty=w["moved_guest"],
            iterations=min(sa_iterations, 800),
            rng=rng,
            weights=w,
        )
    else:
        _run_simulated_annealing(
            unlocked_tables=unlocked_tables,
            table_by_id=table_by_id,
            seats_by_table=seats_by_table,
            assignments=assignments,
            guest_by_id=guest_by_id,
            rivals=rivals,
            family_table_map=family_table_map,
            prev_assignments={},
            locked_guest_ids=locked_guest_ids,
            move_penalty=0,
            iterations=sa_iterations,
            rng=rng,
            weights=w,
        )
        if sa_iterations > 0:
            _deterministic_polish(
                unlocked_tables=unlocked_tables,
                table_by_id=table_by_id,
                seats_by_table=seats_by_table,
                assignments=assignments,
                guest_by_id=guest_by_id,
                rivals=rivals,
                family_table_map=family_table_map,
                locked_guest_ids=locked_guest_ids,
                weights=w,
            )

    # Sync table seat lists and guest table_id fields
    for t in tables_copy:
        tid = t["tableId"]
        t["seat_guest_ids"] = sorted(seats_by_table[tid])
    for g in guests_copy:
        g["table_id"] = assignments.get(g["guestId"])

    # Compute move diffs & modified table IDs
    moved_guests: list[dict[str, Any]] = []
    newly_seated: list[dict[str, Any]] = []
    modified_table_ids: set[str] = set()

    if mode == "LATE_RSVP":
        for gid, new_tid in sorted(assignments.items()):
            g_name = guest_by_id[gid]["name"]
            old_tid = prev_assignments.get(gid)
            if old_tid is None:
                newly_seated.append({"guestId": gid, "name": g_name, "toTable": new_tid})
                modified_table_ids.add(new_tid)
            elif old_tid != new_tid:
                moved_guests.append(
                    {
                        "guestId": gid,
                        "name": g_name,
                        "fromTable": old_tid,
                        "toTable": new_tid,
                    }
                )
                modified_table_ids.add(old_tid)
                modified_table_ids.add(new_tid)
    else:
        # In FULL mode, do not mark all 40 tables as "modified" on initial solve
        if prev_assignments:
            for gid, new_tid in sorted(assignments.items()):
                old_tid = prev_assignments.get(gid)
                if old_tid and old_tid != new_tid:
                    moved_guests.append(
                        {
                            "guestId": gid,
                            "name": guest_by_id[gid]["name"],
                            "fromTable": old_tid,
                            "toTable": new_tid,
                        }
                    )
                    modified_table_ids.add(old_tid)
                    modified_table_ids.add(new_tid)

    metrics = evaluate_plan(
        guests=guests_copy,
        tables=tables_copy,
        assignments=assignments,
        previous_assignments=prev_assignments if mode == "LATE_RSVP" else None,
        mode=mode,
        weights=w,
    )
    metrics["lastResolveMoves"] = len(moved_guests)
    metrics["lastResolveAdded"] = len(newly_seated)
    metrics["splitBlocksInfo"] = split_blocks_info

    unseated_ids = [g["guestId"] for g in guests_copy if g["guestId"] not in assignments]

    return {
        "assignments": assignments,
        "tables": tables_copy,
        "guests": guests_copy,
        "metrics": metrics,
        "moved_guests": moved_guests,
        "newly_seated": newly_seated,
        "modified_table_ids": sorted(modified_table_ids),
        "split_blocks_info": split_blocks_info,
        "unseated_guest_ids": unseated_ids,
    }


def validate_guest_move(
    guests: list[dict[str, Any]],
    tables: list[dict[str, Any]],
    assignments: dict[str, str],
    guest_ids: list[str],
    to_table_id: str,
    swap_guest_id: Optional[str] = None,
) -> dict[str, Any]:
    """Validate moving one or more guests to `to_table_id` (optionally swapping 1 guest)."""
    table_by_id = {t["tableId"]: t for t in tables}
    guest_by_id = {g["guestId"]: g for g in guests}
    rivals = _build_symmetric_rival_map(guests)

    reasons: list[str] = []
    if not guest_ids:
        return {"valid": False, "reasons": ["No guests specified to move."]}
    to_table = table_by_id.get(to_table_id)
    if not to_table:
        return {"valid": False, "reasons": [f"Target table '{to_table_id}' does not exist."]}

    # Resolve target table lock
    if to_table.get("is_locked"):
        reasons.append(f"{to_table_id} is locked. Unlock it before moving guests here.")

    # Resolve moving guests & check source locks
    moving_guests: list[dict[str, Any]] = []
    source_tables: set[str] = set()
    for gid in guest_ids:
        g = guest_by_id.get(gid)
        if not g:
            reasons.append(f"Guest '{gid}' not found.")
            continue
        if g.get("is_locked"):
            reasons.append(f"{g['name']} is pinned/locked.")
        src_tid = assignments.get(gid)
        if src_tid:
            source_tables.add(src_tid)
            src_table = table_by_id.get(src_tid)
            if src_table and src_table.get("is_locked"):
                reasons.append(f"Source table {src_tid} is locked.")
        moving_guests.append(g)

    if moving_guests and all(assignments.get(g["guestId"]) == to_table_id for g in moving_guests):
        return {"valid": False, "reasons": [f"Already seated at {to_table_id}."]}

    # Current occupants at target table (excluding anyone being moved from there or swapped out)
    ignore_ids = set(guest_ids)
    swap_guest: Optional[dict[str, Any]] = None
    if swap_guest_id:
        swap_guest = guest_by_id.get(swap_guest_id)
        if not swap_guest:
            reasons.append(f"Swap target guest '{swap_guest_id}' not found.")
        elif assignments.get(swap_guest_id) != to_table_id:
            reasons.append(f"{swap_guest['name']} is not seated at {to_table_id}.")
        elif swap_guest.get("is_locked"):
            reasons.append(f"{swap_guest['name']} is pinned/locked.")
        else:
            ignore_ids.add(swap_guest_id)

    occupants_at_to = [
        gid for gid, tid in assignments.items() if tid == to_table_id and gid not in ignore_ids
    ]
    cap_to = int(to_table.get("capacity", TABLE_CAPACITY))
    incoming = [g for g in moving_guests if assignments.get(g["guestId"]) != to_table_id]
    if len(occupants_at_to) + len(incoming) > cap_to:
        open_seats = max(0, cap_to - len(occupants_at_to))
        reasons.append(
            f"{to_table_id} only has {open_seats} open seat(s); need {len(incoming)}."
        )

    # Hard constraints for moving guests at target table
    for g in incoming:
        if g.get("wheelchair") and not _table_has_tag(to_table, "accessible"):
            reasons.append(f"{g['name']} requires a wheelchair-accessible table.")
        for oid in occupants_at_to:
            if oid in rivals.get(g["guestId"], set()):
                r_name = guest_by_id[oid]["name"]
                reasons.append(f"Rival conflict: {g['name']} must avoid {r_name} at {to_table_id}.")
                break

    # Validate swapped guest moving back to source table (only for 1-for-1 swap)
    if swap_guest and len(source_tables) == 1 and len(moving_guests) == 1:
        src_tid = next(iter(source_tables))
        src_table = table_by_id.get(src_tid)
        if src_table:
            if swap_guest.get("wheelchair") and not _table_has_tag(src_table, "accessible"):
                reasons.append(f"{swap_guest['name']} requires a wheelchair-accessible table ({src_tid} is not).")
            src_occupants = [
                gid for gid, tid in assignments.items() if tid == src_tid and gid != moving_guests[0]["guestId"]
            ]
            for oid in src_occupants:
                if oid in rivals.get(swap_guest["guestId"], set()):
                    r_name = guest_by_id[oid]["name"]
                    reasons.append(f"Swap conflict: {swap_guest['name']} must avoid {r_name} at {src_tid}.")
                    break

    # Deduplicate reasons preserving order
    deduped: list[str] = []
    seen: set[str] = set()
    for r in reasons:
        if r not in seen:
            seen.add(r)
            deduped.append(r)

    return {"valid": len(deduped) == 0, "reasons": deduped}


def explain_guest_placement(
    guest: dict[str, Any],
    table: dict[str, Any],
    guests: list[dict[str, Any]],
    assignments: dict[str, str],
) -> list[str]:
    """Return plain-English reasons explaining why `guest` sits at `table`."""
    gid = guest["guestId"]
    tid = table["tableId"]
    fam_id = guest.get("family_id") or gid
    rivals = _build_symmetric_rival_map(guests)
    guest_by_id = {g["guestId"]: g for g in guests}

    same_table_ids = [ogid for ogid, otid in assignments.items() if otid == tid]
    fam_members = [g for g in guests if (g.get("family_id") or g["guestId"]) == fam_id]
    fam_here = sum(1 for g in fam_members if assignments.get(g["guestId"]) == tid)

    reasons: list[str] = []
    if len(fam_members) > 1:
        if fam_here == len(fam_members):
            reasons.append(f"Entire {guest.get('family_name')} family kept together ({fam_here}/{len(fam_members)})")
        else:
            reasons.append(f"{fam_here}/{len(fam_members)} family members at {tid}")

    if guest.get("wheelchair"):
        reasons.append(
            "Wheelchair-accessible table matched" if _table_has_tag(table, "accessible")
            else "WARNING: missing wheelchair access"
        )
    if guest.get("elderly"):
        reasons.append(
            "Heated warm zone matched" if _table_has_tag(table, "warm_zone")
            else "Outside warm zone (heated capacity full)"
        )
    if guest.get("vip"):
        reasons.append(
            "Stage-view VIP zone matched" if _table_has_tag(table, "stage_view")
            else "Outside stage view (kept with family / accessibility need)"
        )

    g_rivals = rivals.get(gid, set())
    if g_rivals:
        conflict_names = [guest_by_id[rid]["name"] for rid in same_table_ids if rid in g_rivals]
        if conflict_names:
            reasons.append(f"Rival conflict with {', '.join(conflict_names)}")
        else:
            rival_fams = sorted({guest_by_id[rid].get("family_name", "") for rid in g_rivals if rid in guest_by_id})
            reasons.append(f"Kept away from {', '.join(rf for rf in rival_fams if rf)}")
    else:
        reasons.append("No rival conflicts at this table")

    if table.get("is_locked") or guest.get("is_locked"):
        reasons.append("Locked against solver changes")

    return reasons
