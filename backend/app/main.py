"""NeerNow API.

Run:  uvicorn backend.app.main:app --reload
Docs: http://localhost:8000/docs
"""
import hashlib
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
from fastapi import FastAPI, HTTPException, Query
from psycopg.rows import dict_row
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from . import config
from .schemas import ReportIn, ReportOut

IST = ZoneInfo("Asia/Kolkata")
state = {"geoms": [], "ward_nos": [], "tree": None, "geojson": None}


def connect():
    return psycopg.connect(config.DATABASE_URL, row_factory=dict_row)


def load_ward_index():
    """Load ward shapes once. Point-in-ward lookup runs in Python with shapely."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT w.ward_no, w.zone_no, z.zone_name, w.dae_no, w.boundary
               FROM wards w JOIN zones z USING (zone_no) WHERE w.boundary IS NOT NULL ORDER BY w.ward_no"""
        ).fetchall()
    state["ward_nos"] = [r["ward_no"] for r in rows]
    state["geoms"] = [shape(r["boundary"]) for r in rows]
    state["tree"] = STRtree(state["geoms"])
    state["geojson"] = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": r["boundary"],
                "properties": {k: r[k] for k in ("ward_no", "zone_no", "zone_name", "dae_no")},
            }
            for r in rows
        ],
    }


@asynccontextmanager
async def lifespan(app):
    load_ward_index()
    yield


app = FastAPI(title="NeerNow API", version="0.1.0", lifespan=lifespan)


def hash_device(device_id: str) -> str:
    return hashlib.sha256((config.DEVICE_SALT + device_id).encode()).hexdigest()


def require_ward(conn, ward_no: int):
    row = conn.execute(
        """SELECT w.*, z.zone_name, z.zone_roman, z.network_coverage_pct
           FROM wards w JOIN zones z USING (zone_no) WHERE w.ward_no = %s""",
        (ward_no,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"ward {ward_no} not found")
    return row


@app.get("/health")
def health():
    return {"status": "ok", "wards_with_shape": len(state["ward_nos"])}


@app.get("/wards")
def list_wards():
    with connect() as conn:
        return conn.execute(
            """SELECT w.ward_no, w.zone_no, z.zone_name, w.dae_no, w.zone_conflict,
                      (w.boundary IS NOT NULL) AS has_shape
               FROM wards w JOIN zones z USING (zone_no) ORDER BY w.ward_no"""
        ).fetchall()


@app.get("/wards/lookup")
def lookup_ward(lat: float = Query(ge=12.5, le=13.5), lng: float = Query(ge=79.9, le=80.6)):
    """Find the ward containing a point. The point is used for the lookup only and never stored."""
    point = Point(lng, lat)
    for idx in state["tree"].query(point, predicate="intersects"):
        ward_no = state["ward_nos"][int(idx)]
        with connect() as conn:
            return require_ward_summary(conn, ward_no)
    raise HTTPException(404, "that point is not inside any ward on the map")


def require_ward_summary(conn, ward_no):
    w = require_ward(conn, ward_no)
    return {k: w[k] for k in ("ward_no", "zone_no", "zone_name", "dae_no")}


@app.get("/wards/{ward_no}")
def ward_detail(ward_no: int):
    with connect() as conn:
        w = require_ward(conn, ward_no)
    w.pop("boundary", None)  # shapes come from /geo/wards
    return w


@app.get("/wards/{ward_no}/slot")
def ward_slot(ward_no: int, on: date | None = None):
    """Published supply slot(s) for a ward on a date, under the alternate-day rule."""
    on = on or datetime.now(IST).date()
    group = 1 if (on - config.CYCLE_START).days % 2 == 0 else 2
    with connect() as conn:
        require_ward(conn, ward_no)
        rows = conn.execute(
            """SELECT slot_order, start_time, end_time, source FROM slots
               WHERE ward_no = %s AND day_group = %s ORDER BY slot_order""",
            (ward_no, group),
        ).fetchall()
    return {
        "ward_no": ward_no,
        "date": on,
        "day_group": group,
        "supplied_today": bool(rows),
        "slots": rows,
        "assumption": f"Group 1 is supplied on {config.CYCLE_START} and every second day after it. "
                      "Confirm this against the Metrowater schedule.",
    }


@app.post("/reports", response_model=ReportOut, status_code=201)
def create_report(body: ReportIn):
    device = hash_device(body.device_id)
    with connect() as conn:
        require_ward(conn, body.ward_no)
        recent = conn.execute(
            """SELECT 1 FROM reports WHERE device_hash = %s AND ward_no = %s AND report_type = %s
               AND reported_at > now() - make_interval(mins => %s) LIMIT 1""",
            (device, body.ward_no, body.report_type, config.DUPLICATE_WINDOW_MINUTES),
        ).fetchone()
        if recent:
            raise HTTPException(429, "you already sent this report a moment ago")
        row = conn.execute(
            """INSERT INTO reports (ward_no, report_type, device_hash, note)
               VALUES (%s, %s, %s, %s) RETURNING report_id, ward_no, report_type, reported_at""",
            (body.ward_no, body.report_type, device, body.note),
        ).fetchone()
    return row


@app.get("/wards/{ward_no}/signal")
def ward_signal(ward_no: int, minutes: int = Query(60, ge=5, le=720)):
    """Neighbour signal: recent reports in a ward, shown only when enough devices agree."""
    since = datetime.now(IST) - timedelta(minutes=minutes)
    with connect() as conn:
        require_ward(conn, ward_no)
        rows = conn.execute(
            """SELECT report_type, count(*) AS reports, count(DISTINCT device_hash) AS devices,
                      max(reported_at) AS latest
               FROM reports WHERE ward_no = %s AND reported_at >= %s GROUP BY report_type""",
            (ward_no, since),
        ).fetchall()
    by_type = {r["report_type"]: r for r in rows}
    arrived = by_type.get("arrived", {}).get("devices", 0)
    return {
        "ward_no": ward_no,
        "window_minutes": minutes,
        "by_type": rows,
        "water_flowing_likely": arrived >= config.MIN_DEVICES_FOR_SIGNAL,
        "min_devices_needed": config.MIN_DEVICES_FOR_SIGNAL,
    }


@app.get("/geo/wards")
def ward_shapes():
    """All ward shapes as GeoJSON, for the map."""
    return state["geojson"]
