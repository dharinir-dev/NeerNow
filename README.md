# NeerNow

A resident-powered water supply tracker for Chennai. This is the starter backend: the 200 wards loaded into a database, the published supply slots, and an API that takes resident reports ("water arrived", "water stopped", "low pressure") and serves a ward's slot and neighbour signal.

Not affiliated with Chennai Metrowater. It is an independent prototype.

## What works today

| Part | Status |
| --- | --- |
| Convert the two KML boundary files to GeoJSON | Works, tested |
| Load zones, engineer territories and 200 wards (with office contacts and shapes) | Works, tested |
| Load published slots from a CSV | Works, tested; the CSV is empty until you fill it |
| API: wards, ward lookup by point, slot for a date, reports, neighbour signal, ward shapes | Works, 10 tests pass |
| PostGIS extras (`db/postgis_optional.sql`) | Not tested |
| `docker-compose.yml` | Not tested |
| Frontend, simulator, prediction model, dashboard | Not started (see "Next") |

Built and tested with Python 3.13 and PostgreSQL 16 without PostGIS. Needs Python 3.10 or newer.

## Run it

```bash
docker compose up -d                     # Postgres with PostGIS on port 5432
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && set -a && source .env && set +a

psql "$DATABASE_URL" -f db/schema.sql    # no psql? docker compose exec -T db psql -U neernow -d neernow < db/schema.sql
python scripts/kml_to_geojson.py         # data/raw/*.kml -> data/processed/*.geojson
python scripts/load_data.py              # zones, territories, wards
uvicorn backend.app.main:app --reload    # API docs at http://localhost:8000/docs
```

The database must use UTF-8 (the Docker image does).

## Fill in the slot table

`data/slots_dec2026.csv` has only a header. Copy the ward-by-ward alternate-day table from the news reports (DT Next, 10 Dec 2026) into it, then run `python scripts/load_slots.py`. The columns are explained at the top of that script.

Two things to confirm, because the research did not find them:
1. How the two alternate-day groups rotate. `CYCLE_START` in `.env` says which date group 1 is supplied on; check it against the schedule.
2. The full ward-by-ward table. The news articles may list only some wards.

## API

| Endpoint | What it does |
| --- | --- |
| `GET /wards` | All 200 wards, with flags for missing shape and zone conflict |
| `GET /wards/lookup?lat=&lng=` | Which ward a point is in. The point is never stored |
| `GET /wards/{ward_no}` | Ward detail: zone, depot office, phone, engineer territory |
| `GET /wards/{ward_no}/slot?on=YYYY-MM-DD` | Published slot(s) for that date |
| `POST /reports` | Submit `arrived`, `stopped`, `low_pressure` or `no_water` for a ward |
| `GET /wards/{ward_no}/signal?minutes=60` | Recent reports; `water_flowing_likely` needs 3 different devices |
| `GET /geo/wards` | All ward shapes as GeoJSON, for the map |

Reports store the ward, type, time and a salted hash of an anonymous device id. No names, addresses or coordinates are stored. The same device cannot send the same report for the same ward twice within 10 minutes.

## Data notes

- **Ward 147 has no shape** in the depot boundary file, so it never appears on the map and lookups cannot find it. It still exists in the database.
- **Five wards disagree on their zone** between the office file and the boundary file: 22, 168, 169, 181, 182. Both values are kept (`zone_no` from the office file, `map_area_no` from the boundary file) and `zone_conflict` is set. Find out which is current.
- **`zones.csv` looks old or partial.** Its capacities add up to about 478 million litres a day, against roughly 1,000 to 1,250 reported for the whole city. Record its source and date before quoting it.
- **Territory meaning is unconfirmed.** `dae_range` becomes `dae_no` and `se_territory` is kept as given. Confirm what they stand for.
- 14 depot shapes and 10 territory shapes were geometrically invalid in the KML and were repaired automatically. Areas stay within 0.1% of the file's own area values.
- Add the source and licence of the four data files here once you know them.

## Tests

```bash
createdb -E UTF8 neernow_test
export DATABASE_URL=postgresql://neernow:neernow@localhost:5432/neernow_test
psql "$DATABASE_URL" -f db/schema.sql && python scripts/kml_to_geojson.py && python scripts/load_data.py
python -m pytest -q
```

The tests delete reports and slots, so they refuse to run on any database whose name does not end in `_test`.

## Next

1. Fill in the slot table.
2. A simple page: pick a ward (or use lookup), see today's slot, tap "water arrived", see the neighbour signal. A map page can draw `/geo/wards`.
3. `ml/`: a simulator that generates labelled-as-simulated reports with delays and short slots in outer wards, then a LightGBM model for start delay and duration, compared against "arrives at the published time".
4. Dashboard: rank wards for inspection from repeat low-pressure and no-water reports, grouped by engineer territory. Call it "inspection priority", never "illegal".
