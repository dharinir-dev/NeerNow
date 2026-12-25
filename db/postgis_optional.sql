-- Optional PostGIS extras. Run after load_data.py, only on a database with PostGIS
-- (the docker-compose image has it). Not needed for the prototype, which looks up
-- wards in Python with shapely. Note: this file was not run in the build environment,
-- so test it on your machine.

CREATE EXTENSION IF NOT EXISTS postgis;

ALTER TABLE wards ADD COLUMN IF NOT EXISTS geom geometry(MultiPolygon, 4326);
UPDATE wards
SET geom = ST_SetSRID(ST_GeomFromGeoJSON(boundary::text), 4326)
WHERE boundary IS NOT NULL;
CREATE INDEX IF NOT EXISTS wards_geom_idx ON wards USING GIST (geom);

-- Example: which ward is this point in?
--   SELECT ward_no FROM wards
--   WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(80.2707, 13.0827), 4326));
