"""Deterministic realistic Indian wedding dataset generator.

Generates:
  - 40 tables x 10 seats = 400 total venue seats:
      * 8 Stage View / VIP tables     (T01-T08, 80 seats)
      * 7 Warm / Heater Zone tables   (T09-T15, 70 seats)
      * 4 Wheelchair Accessible tables(T16-T19, 40 seats)
      * 21 General Hall tables        (T20-T40, 210 seats)
  - 385 initial wedding guests across ~55 families (15 buffer seats left).
  - Exact built-in edge cases:
      * 70 elderly guests (fills 70/70 warm_zone seats tightly, so adding +2
        late elderly guests reliably triggers a portable-heater Conflict Alert!)
      * 16 wheelchair guests (fit comfortably in 40 accessible seats)
      * 44 VIP guests (fit comfortably in 80 stage_view seats)
      * One 12-member Patel clan (> 10 seats) to exercise the Family Size Guardrail
      * Symmetric family rivalries (avoid_guest_ids) including Verma ji,
        Kapoor vs Malhotra, Gupta vs Singhal, Agarwal vs Bansal, Reddy vs Naidu
"""

from __future__ import annotations

import random
from typing import Any

FIRST_NAMES_M = [
    "Rajesh", "Suresh", "Vikram", "Amit", "Rohit", "Karan", "Arjun", "Siddharth",
    "Pranav", "Nitin", "Gaurav", "Deepak", "Manish", "Harsh", "Rohan", "Dev",
    "Ankit", "Rahul", "Vivek", "Ajay", "Sanjay", "Rakesh", "Mohan", "Ramesh",
    "Ashok", "Mahesh", "Kishore", "Vijay", "Dinesh", "Arvind", "Prakash", "Nikhil",
    "Varun", "Kunal", "Aditya", "Abhishek", "Yash", "Aarav", "Ishaan", "Kabir",
]

FIRST_NAMES_F = [
    "Sunita", "Anita", "Kavita", "Meena", "Priya", "Anjali", "Neha", "Pooja",
    "Ritu", "Shreya", "Divya", "Sneha", "Komal", "Aarti", "Rekha", "Geeta",
    "Seema", "Radha", "Kamla", "Shanti", "Lata", "Usha", "Savita", "Asha",
    "Nandini", "Tanvi", "Ishita", "Aanya", "Diya", "Mira", "Rhea", "Sonal",
    "Bhavna", "Pallavi", "Swati", "Kiran", "Maya", "Vandana", "Padma", "Shobha",
]

# 55 families summing strictly to 385 guests.
# Tuple: (family_name, size, elderly_count, wheelchair_count, vip_count, relation_tag)
# Totals: 385 guests | 70 elderly (fills 70/70 warm_zone!) | 16 wheelchair (<=40 accessible) | 47 VIP (<=80 stage_view)
FAMILY_BLUEPRINTS: list[tuple[str, int, int, int, int, str]] = [
    # Featured / Rival & Large-Family Edge Cases
    ("Patel", 12, 0, 0, 4, "Bride Maternal Clan"),          # > 10 guardrail demo
    ("Verma", 8, 0, 0, 2, "Groom Colleagues & Relatives"),   # Late RSVP Sharma rival
    ("Kapoor", 9, 0, 0, 8, "Bride Core VIP"),                # Rival: Malhotra
    ("Malhotra", 9, 0, 0, 8, "Groom Core VIP"),              # Rival: Kapoor
    ("Gupta", 8, 0, 1, 2, "Business Associates"),            # Rival: Singhal
    ("Singhal", 7, 0, 0, 1, "Family Friends"),               # Rival: Gupta
    ("Agarwal", 8, 0, 0, 2, "Bride Paternal Relatives"),     # Rival: Bansal
    ("Bansal", 7, 0, 1, 1, "Groom Paternal Relatives"),      # Rival: Agarwal
    ("Reddy", 8, 0, 1, 3, "Hyderabad Friends"),              # Rival: Naidu
    ("Naidu", 7, 0, 0, 2, "Bangalore Friends"),              # Rival: Reddy
    # VIP / Stage-View Clusters (fits cleanly into 8 stage_view tables = 80 seats)
    ("Mehta", 8, 0, 0, 8, "Bride Immediate Family"),
    ("Bhatia", 8, 0, 0, 6, "Groom Immediate Family"),
    ("Singhania", 7, 0, 0, 0, "Extended Family"),
    ("Oberoi", 6, 0, 0, 0, "Extended Family"),
    ("Khanna", 7, 0, 0, 0, "Extended Family"),
    # Elderly / Warm Zone Families (exact 70 elderly packed into 70 warm_zone seats!)
    ("Iyer", 10, 10, 0, 0, "Chennai Elders Table"),
    ("Nair", 10, 10, 0, 0, "Kerala Elders Table"),
    ("Joshi", 10, 10, 0, 0, "Pune Elders Table"),
    ("Kulkarni", 10, 10, 0, 0, "Nagpur Elders Table"),
    ("Chatterjee", 10, 10, 0, 0, "Kolkata Elders Table"),
    ("Banerjee", 10, 10, 0, 0, "Dada-Dadi Table"),
    ("Bose", 5, 5, 0, 0, "Maternal Elders"),
    ("Mukherjee", 5, 5, 0, 0, "Nana-Nani Friends"),
    # Accessible / Wheelchair Families (4 tables = 40 seats; 16 WC guests)
    ("Rao", 5, 0, 2, 0, "Accessibility Needs"),
    ("Menon", 5, 0, 2, 0, "Accessibility Needs"),
    ("Pillai", 5, 0, 2, 0, "Accessibility Needs"),
    ("Subramanian", 5, 0, 2, 0, "Accessibility Needs"),
    ("Chauhan", 5, 0, 2, 0, "Accessibility Needs"),
    ("Rathore", 5, 0, 1, 0, "Jaipur Relatives"),
    ("Sethi", 5, 0, 1, 0, "Chandigarh Friends"),
    ("Gill", 5, 0, 1, 0, "Ludhiana Relatives"),
    # General Families, Couples & Friend Groups (complementary sizes 2-10 summing strictly to 385)
    ("Sengupta", 10, 0, 0, 0, "Kolkata Relatives"),
    ("Desai", 10, 0, 0, 0, "Ahmedabad Relatives"),
    ("Shah", 10, 0, 0, 0, "Surat Family"),
    ("Chopra", 9, 0, 0, 0, "Delhi Family"),
    ("Tandon", 8, 0, 0, 0, "Lucknow Family"),
    ("Saxena", 8, 0, 0, 0, "Kanpur Family"),
    ("Srivastava", 8, 0, 0, 0, "Varanasi Family"),
    ("Mishra", 8, 0, 0, 0, "Prayagraj Family"),
    ("Tiwari", 7, 0, 0, 0, "Bride Aunt's Family"),
    ("Bhardwaj", 7, 0, 0, 0, "College Friends"),
    ("Arora", 7, 0, 0, 0, "Office Team"),
    ("Sood", 7, 0, 0, 0, "Neighbor Family"),
    ("Luthra", 6, 0, 0, 0, "School Friends"),
    ("Goyal", 6, 0, 0, 0, "Groom Cousins"),
    ("Jain", 6, 0, 0, 0, "Bride Cousins"),
    ("Kothari", 6, 0, 0, 0, "Indore Relatives"),
    ("Bhandari", 4, 0, 0, 0, "Udaipur Relatives"),
    ("Dutta", 4, 0, 0, 0, "Guwahati Friends"),
    ("Ghosh", 4, 0, 0, 0, "Mumbai Friends"),
    ("Chawla", 4, 0, 0, 0, "Gurgaon Neighbors"),
    ("Ahuja", 3, 0, 0, 0, "Noida Friends"),
    ("Narang", 3, 0, 0, 0, "Bride Friends"),
    ("Bakshi", 3, 0, 0, 0, "Groom Friends"),
    ("Malik", 2, 0, 0, 0, "Bride Colleagues"),
    ("Bedi", 2, 0, 0, 0, "Groom Colleagues"),
    ("Sarin", 2, 0, 0, 0, "Family Friends"),
    ("Grover", 2, 0, 0, 0, "Neighbors"),
]

# Symmetric family rivalries (every member of A avoids the head/anchor of B and vice versa,
# plus direct head-to-head rivalries so any member cannot sit at the same table).
RIVAL_FAMILY_PAIRS: list[tuple[str, str]] = [
    ("Kapoor", "Malhotra"),
    ("Gupta", "Singhal"),
    ("Agarwal", "Bansal"),
    ("Reddy", "Naidu"),
]


def compute_zone_counts(table_count: int) -> dict[str, int]:
    """Proportionally distribute tables across stage_view, warm_zone, accessible, general."""
    total = max(1, int(table_count))
    if total == 40:
        return {"stage_view": 8, "warm_zone": 7, "accessible": 4, "general": 21}

    stage_n = max(1 if total >= 2 else 0, round(total * 0.20))
    warm_n = max(1 if total >= 3 else 0, round(total * 0.175))
    acc_n = max(1 if total >= 4 else 0, round(total * 0.10))

    while stage_n + warm_n + acc_n > total:
        if acc_n > (1 if total >= 4 else 0):
            acc_n -= 1
        elif warm_n > (1 if total >= 3 else 0):
            warm_n -= 1
        elif stage_n > 0:
            stage_n -= 1
        else:
            break

    gen_n = max(0, total - stage_n - warm_n - acc_n)
    return {
        "stage_view": stage_n,
        "warm_zone": warm_n,
        "accessible": acc_n,
        "general": gen_n,
    }


def build_tables(table_count: int = 40, seats_per_table: int = 10) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    total = max(1, int(table_count))
    cap = max(1, int(seats_per_table))
    pad = 3 if total >= 100 else 2

    def _add_zone_tables(start: int, count: int, zone: str, zone_label: str, tags: list[str]) -> None:
        for i in range(count):
            num = start + i
            table_id = f"T{num:0{pad}d}"
            tables.append(
                {
                    "tableId": table_id,
                    "name": f"Table {num}",
                    "zone": zone,
                    "zoneLabel": zone_label,
                    "tags": list(tags),
                    "capacity": cap,
                    "is_locked": False,
                    "seat_guest_ids": [],
                    "version": 1,
                }
            )

    counts = compute_zone_counts(total)
    cursor = 1
    _add_zone_tables(cursor, counts["stage_view"], "stage_view", "Stage View / VIP", ["stage_view"])
    cursor += counts["stage_view"]
    _add_zone_tables(cursor, counts["warm_zone"], "warm_zone", "Warm / Heater Zone", ["warm_zone"])
    cursor += counts["warm_zone"]
    _add_zone_tables(cursor, counts["accessible"], "accessible", "Wheelchair Accessible", ["accessible"])
    cursor += counts["accessible"]
    _add_zone_tables(cursor, counts["general"], "general", "General Hall", ["general"])
    return tables


def generate_seed_data(seed: int = 2026) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate deterministic 40 tables and 385 Indian wedding guests."""
    rng = random.Random(seed)
    tables = build_tables()
    guests: list[dict[str, Any]] = []
    family_guest_ids: dict[str, list[str]] = {}
    guest_counter = 1

    # Verify blueprint invariant explicitly
    total_planned = sum(bp[1] for bp in FAMILY_BLUEPRINTS)
    if total_planned != 385:
        raise ValueError(f"Seed blueprint must sum to 385 guests, got {total_planned}")

    for idx, (family_name, size, elderly_n, wheelchair_n, vip_n, relation_tag) in enumerate(FAMILY_BLUEPRINTS, start=1):
        family_id = f"FAM-{idx:02d}"
        member_ids: list[str] = []

        # Build distinct per-member role flags without overlapping wheelchair & elderly
        # so hard accessible constraints never collide with warm_zone counts.
        role_slots: list[dict[str, bool]] = []
        for _ in range(wheelchair_n):
            role_slots.append({"wheelchair": True, "elderly": False, "vip": False})
        for _ in range(elderly_n):
            role_slots.append({"wheelchair": False, "elderly": True, "vip": False})
        for _ in range(vip_n):
            role_slots.append({"wheelchair": False, "elderly": False, "vip": True})
        while len(role_slots) < size:
            role_slots.append({"wheelchair": False, "elderly": False, "vip": False})

        for m_idx in range(size):
            guest_id = f"G{guest_counter:03d}"
            guest_counter += 1
            flags = role_slots[m_idx]

            is_male = (m_idx % 2 == 0)
            pool = FIRST_NAMES_M if is_male else FIRST_NAMES_F
            first_name = pool[(idx * 7 + m_idx * 3 + rng.randint(0, len(pool) - 1)) % len(pool)]

            if family_name == "Verma" and m_idx == 0:
                display_name = "Verma ji (Rajesh Verma)"
            elif family_name == "Patel" and m_idx == 0:
                display_name = "Patel ji (Mahesh Patel)"
            elif m_idx == 0 and flags["elderly"]:
                display_name = f"{first_name} {family_name} ji"
            else:
                display_name = f"{first_name} {family_name}"

            member_ids.append(guest_id)
            guests.append(
                {
                    "guestId": guest_id,
                    "name": display_name,
                    "family_id": family_id,
                    "family_name": family_name,
                    "relation": relation_tag,
                    "wheelchair": flags["wheelchair"],
                    "elderly": flags["elderly"],
                    "vip": flags["vip"],
                    "must_sit_with": [],
                    "avoid_guest_ids": [],
                    "is_late_rsvp": False,
                    "table_id": None,
                    "notes": "Requires wheelchair ramp" if flags["wheelchair"] else (
                        "Prefers heater/warm zone" if flags["elderly"] else (
                            "VIP stage view" if flags["vip"] else ""
                        )
                    ),
                }
            )

        family_guest_ids[family_name] = member_ids

    # Wire up light must_sit_with links for immediate couples/elders inside each family
    guest_by_id = {g["guestId"]: g for g in guests}
    for member_ids in family_guest_ids.values():
        if len(member_ids) >= 2:
            head, spouse = member_ids[0], member_ids[1]
            guest_by_id[head]["must_sit_with"] = [spouse]
            guest_by_id[spouse]["must_sit_with"] = [head]

    # Wire up symmetric avoid_guest_ids for rival families
    for fam_a, fam_b in RIVAL_FAMILY_PAIRS:
        ids_a = family_guest_ids.get(fam_a, [])
        ids_b = family_guest_ids.get(fam_b, [])
        for ga in ids_a:
            for gb in ids_b:
                if gb not in guest_by_id[ga]["avoid_guest_ids"]:
                    guest_by_id[ga]["avoid_guest_ids"].append(gb)
                if ga not in guest_by_id[gb]["avoid_guest_ids"]:
                    guest_by_id[gb]["avoid_guest_ids"].append(ga)

    return tables, guests
