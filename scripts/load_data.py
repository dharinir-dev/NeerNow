"""Load zones, territories and wards into the database. Safe to run again.

Usage:  python scripts/load_data.py
Needs:  DATABASE_URL in the environment (see .env.example), db/schema.sql already applied,
        and data/processed/*.geojson (run scripts/kml_to_geojson.py first).
"""
import csv
import json
import os
import re
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
RAW, PROCESSED = ROOT / "data" / "raw", ROOT / "data" / "processed"
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
         "IX": 9, "X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15}


def clean(value):
    value = (value or "").strip()
    return value or None


def read_csv(name):
    with open(RAW / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    divisions = read_csv("division_offices.csv")
    zone_rows = read_csv("zones.csv")
    depots = {f["properties"]["depot"]: f for f in json.loads((PROCESSED / "depot_boundaries.geojson").read_text())["features"]}
    daes = json.loads((PROCESSED / "dae_boundaries.geojson").read_text())["features"]

    zone_of_ward = {int(r["Division No"]): ROMAN[r["Zone No"].strip()] for r in divisions}

    # The zone file names zones by their ward range, e.g. "168 to 169 183 to 191". The first
    # ward number in the range identifies the zone through the division file.
    zones = {}
    for r in zone_rows:
        first_ward = int(re.search(r"\d+", r["Ward No."]).group())
        zone_no = zone_of_ward[first_ward]
        zones[zone_no] = {
            "name": r["Zone Name"].strip(),
            "range": " ".join(r["Ward No."].split()),
            "capacity": int(float(r["Water supply capacity (litres/day)"])),
            "consumption": int(float(r["Water usage or Domestic Water Consumption (litres/day)"])),
            "coverage": int(float(r["%age of Area with water supply network"])),
        }
    assert sorted(zones) == list(range(1, 16)), f"zone mapping incomplete: {sorted(zones)}"
    roman_of = {v: k for k, v in ROMAN.items()}

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE reports, slots, wards, territories, zones RESTART IDENTITY CASCADE")

        for zone_no, z in sorted(zones.items()):
            cur.execute(
                "INSERT INTO zones VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (zone_no, roman_of[zone_no], z["name"], z["range"], z["capacity"], z["consumption"], z["coverage"]),
            )

        for f in daes:
            p = f["properties"]
            cur.execute(
                "INSERT INTO territories VALUES (%s,%s,%s)",
                (int(p["dae_range"]), float(p["area_in_sqkm"]), Jsonb(f["geometry"])),
            )

        conflicts = []
        for r in divisions:
            ward_no = int(r["Division No"])
            zone_no = zone_of_ward[ward_no]
            feat = depots.get(ward_no)
            props = feat["properties"] if feat else {}
            map_area = int(props["area_field"]) if props else None
            conflict = map_area is not None and map_area != zone_no
            if conflict:
                conflicts.append((ward_no, zone_no, map_area))
            cur.execute(
                """INSERT INTO wards (ward_no, zone_no, map_area_no, zone_conflict, dae_no, se_territory,
                       office_address, office_landline, office_mobile, has_cash_counter,
                       zonal_office_address, zonal_office_landline, area_sqkm, boundary)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    ward_no, zone_no, map_area, conflict,
                    int(props["dae_range"]) if props else None,
                    int(props["se_territory"]) if props else None,
                    clean(r["Division Office Address"]), clean(r["Division Office Landline"]),
                    clean(r["Division Mobile No."]), r["Has Cash Counter ?"].strip().upper() == "YES",
                    clean(r["Zonal Office Address"]), clean(r["Zonal Office Landline"]),
                    float(props["area_in_sqkm"]) if props else None,
                    Jsonb(feat["geometry"]) if feat else None,
                ),
            )
        conn.commit()

    no_shape = sorted(set(zone_of_ward) - set(depots))
    print(f"loaded {len(zones)} zones, {len(daes)} territories, {len(divisions)} wards")
    print(f"wards with no map shape: {no_shape}")
    print(f"wards whose map area differs from the office-file zone: {conflicts}")


if __name__ == "__main__":
    main()
