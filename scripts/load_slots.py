"""Load the published supply slots from data/slots_dec2026.csv. Safe to run again.

CSV columns: ward_no, day_group, slot_order, start_time, end_time, source
  ward_no     1 to 200
  day_group   1 or 2 (which of the two alternate days the ward is supplied on)
  slot_order  1, or 2 when a ward gets a second slot the same day
  start_time  24-hour time, e.g. 08:00
  end_time    24-hour time, e.g. 11:00
  source      the article or notice you copied it from

Usage:  python scripts/load_slots.py [path/to/file.csv]
"""
import csv
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "slots_dec2026.csv"

with open(path, encoding="utf-8-sig", newline="") as f:
    rows = [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]

if not rows:
    sys.exit(f"{path.name} has no rows yet. Fill it in from the published slot table first.")

with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
    conn.execute("DELETE FROM slots")
    for n, r in enumerate(rows, start=2):  # start=2: line 1 is the header
        try:
            conn.execute(
                "INSERT INTO slots (ward_no, day_group, slot_order, start_time, end_time, source) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (int(r["ward_no"]), int(r["day_group"]), int(r.get("slot_order") or 1),
                 r["start_time"].strip(), r["end_time"].strip(), (r.get("source") or "").strip() or None),
            )
        except Exception as e:  # report the CSV line, not a database stack trace
            sys.exit(f"line {n} of {path.name}: {e}")

print(f"loaded {len(rows)} slots from {path.name}")
