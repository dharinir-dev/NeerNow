"""API tests. Run from the repo root against a TEST database:

    createdb neernow_test
    export DATABASE_URL=postgresql://neernow:neernow@localhost:5432/neernow_test
    psql "$DATABASE_URL" -f db/schema.sql
    python scripts/kml_to_geojson.py && python scripts/load_data.py
    python -m pytest -q

The tests delete reports and slots, so they refuse to run on a database not named *_test.
"""
import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

URL = os.environ.get("DATABASE_URL", "")
if not URL.rsplit("/", 1)[-1].endswith("_test"):
    pytest.skip("set DATABASE_URL to a database whose name ends in _test", allow_module_level=True)

from backend.app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # runs the startup that loads ward shapes
        yield c


@pytest.fixture(autouse=True)
def clean_tables():
    def wipe():
        with psycopg.connect(URL) as conn:
            conn.execute("DELETE FROM reports")
            conn.execute("DELETE FROM slots")
    wipe()
    yield
    wipe()


def device():
    return uuid.uuid4().hex


def post_report(client, ward_no=117, report_type="arrived", device_id=None, **extra):
    body = {"ward_no": ward_no, "report_type": report_type, "device_id": device_id or device(), **extra}
    return client.post("/reports", json=body)


def test_health_counts_wards_with_shapes(client):
    assert client.get("/health").json()["wards_with_shape"] == 199


def test_ward_list_flags_missing_shape_and_conflicts(client):
    wards = client.get("/wards").json()
    assert len(wards) == 200
    by_no = {w["ward_no"]: w for w in wards}
    assert by_no[147]["has_shape"] is False
    assert sorted(w["ward_no"] for w in wards if w["zone_conflict"]) == [22, 168, 169, 181, 182]


def test_lookup_finds_ward_for_a_point_inside_it(client):
    from shapely.geometry import shape
    feature = next(f for f in client.get("/geo/wards").json()["features"] if f["properties"]["ward_no"] == 117)
    p = shape(feature["geometry"]).representative_point()
    r = client.get("/wards/lookup", params={"lat": p.y, "lng": p.x})
    assert r.status_code == 200 and r.json()["ward_no"] == 117


def test_lookup_outside_city_and_out_of_range(client):
    assert client.get("/wards/lookup", params={"lat": 13.45, "lng": 80.0}).status_code == 404
    assert client.get("/wards/lookup", params={"lat": 20, "lng": 80.2}).status_code == 422


def test_ward_detail_has_office_and_no_shape(client):
    w = client.get("/wards/117").json()
    assert w["zone_name"] == "Teynampet" and w["office_address"] and "boundary" not in w
    assert client.get("/wards/999").status_code == 404


def test_slot_follows_alternate_day_rule(client):
    with psycopg.connect(URL) as conn:
        conn.execute("INSERT INTO slots (ward_no, day_group, start_time, end_time, source) "
                     "VALUES (117, 1, '08:00', '11:00', 'test')")
    on_day = client.get("/wards/117/slot", params={"on": "2026-12-10"}).json()
    assert on_day["day_group"] == 1 and on_day["supplied_today"] is True
    assert on_day["slots"][0]["start_time"] == "08:00:00"
    off_day = client.get("/wards/117/slot", params={"on": "2026-12-11"}).json()
    assert off_day["day_group"] == 2 and off_day["supplied_today"] is False


def test_report_is_stored_with_hashed_device_and_duplicates_are_blocked(client):
    d = device()
    assert post_report(client, device_id=d).status_code == 201
    assert post_report(client, device_id=d).status_code == 429
    assert post_report(client, device_id=d, report_type="stopped").status_code == 201
    with psycopg.connect(URL) as conn:
        hashes = [r[0] for r in conn.execute("SELECT device_hash FROM reports").fetchall()]
    assert hashes and all(h != d and len(h) == 64 for h in hashes)


def test_report_validation(client):
    assert post_report(client, ward_no=201).status_code == 422
    assert post_report(client, report_type="flooded").status_code == 422
    assert client.post("/reports", json={"ward_no": 5, "report_type": "arrived", "device_id": "short"}).status_code == 422
    assert post_report(client, ward_no=147).status_code == 201  # ward exists although the map has no shape


def test_neighbour_signal_needs_enough_devices(client):
    for _ in range(2):
        post_report(client)
    assert client.get("/wards/117/signal").json()["water_flowing_likely"] is False
    post_report(client)
    s = client.get("/wards/117/signal").json()
    assert s["water_flowing_likely"] is True
    assert s["by_type"][0]["devices"] == 3


def test_ward_shapes_geojson(client):
    fc = client.get("/geo/wards").json()
    assert fc["type"] == "FeatureCollection" and len(fc["features"]) == 199
