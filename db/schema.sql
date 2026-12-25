-- NeerNow database schema.
-- Runs on plain PostgreSQL 14+. PostGIS-only extras live in postgis_optional.sql.

DROP TABLE IF EXISTS reports CASCADE;
DROP TABLE IF EXISTS slots CASCADE;
DROP TABLE IF EXISTS wards CASCADE;
DROP TABLE IF EXISTS territories CASCADE;
DROP TABLE IF EXISTS zones CASCADE;

-- 15 Metrowater areas / Corporation zones (I to XV).
CREATE TABLE zones (
    zone_no               smallint PRIMARY KEY CHECK (zone_no BETWEEN 1 AND 15),
    zone_roman            text NOT NULL,
    zone_name             text NOT NULL,
    ward_range            text,
    capacity_lpd          bigint,    -- zone file: water supply capacity, litres/day (source date unknown)
    consumption_lpd       bigint,    -- zone file: domestic consumption, litres/day
    network_coverage_pct  smallint   -- zone file: % of area covered by the supply network
);

-- Larger territories made of several depots ("dae_range" in the boundary files).
-- What DAE stands for is not stated in the files, so the name is kept as given.
CREATE TABLE territories (
    dae_no       smallint PRIMARY KEY,
    area_sqkm    double precision,
    boundary     jsonb              -- GeoJSON MultiPolygon, WGS84
);

-- One row per depot / ward (1 to 200). Depots follow Corporation ward boundaries.
CREATE TABLE wards (
    ward_no                smallint PRIMARY KEY CHECK (ward_no BETWEEN 1 AND 200),
    zone_no                smallint NOT NULL REFERENCES zones(zone_no),
    map_area_no            smallint,           -- area number in the boundary file (may differ from zone_no)
    zone_conflict          boolean NOT NULL DEFAULT false,
    dae_no                 smallint REFERENCES territories(dae_no),
    se_territory           smallint,           -- "se_territory" in the boundary file, meaning unconfirmed
    office_address         text,
    office_landline        text,
    office_mobile          text,
    has_cash_counter       boolean,
    zonal_office_address   text,
    zonal_office_landline  text,
    area_sqkm              double precision,
    boundary               jsonb               -- GeoJSON MultiPolygon, WGS84; NULL if the map has no shape
);

-- Published supply slots. Fill from the 10 Dec 2026 alternate-day table (see README).
-- day_group 1 or 2 says which of the two alternate days the ward is supplied on.
CREATE TABLE slots (
    slot_id      serial PRIMARY KEY,
    ward_no      smallint NOT NULL REFERENCES wards(ward_no),
    day_group    smallint NOT NULL CHECK (day_group IN (1, 2)),
    slot_order   smallint NOT NULL DEFAULT 1,  -- 1, 2 when a ward gets two slots a day
    start_time   time NOT NULL,
    end_time     time NOT NULL,
    source       text,
    UNIQUE (ward_no, day_group, slot_order)
);

-- Resident reports. No names, addresses or coordinates are stored.
CREATE TABLE reports (
    report_id    bigserial PRIMARY KEY,
    ward_no      smallint NOT NULL REFERENCES wards(ward_no),
    report_type  text NOT NULL CHECK (report_type IN ('arrived', 'stopped', 'low_pressure', 'no_water')),
    reported_at  timestamptz NOT NULL DEFAULT now(),
    device_hash  text,                         -- salted hash of an anonymous device id, for rate limiting
    note         text CHECK (char_length(note) <= 280)
);

CREATE INDEX reports_ward_time_idx ON reports (ward_no, reported_at DESC);
CREATE INDEX reports_device_idx ON reports (device_hash, ward_no, report_type, reported_at DESC);
CREATE INDEX wards_zone_idx ON wards (zone_no);
CREATE INDEX wards_dae_idx ON wards (dae_no);
