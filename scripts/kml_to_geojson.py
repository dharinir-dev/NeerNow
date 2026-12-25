"""Convert the two KML boundary files to GeoJSON (always MultiPolygon, WGS84).

Usage:  python scripts/kml_to_geojson.py
Reads:  data/raw/depot_boundaries.kml, data/raw/dae_boundaries.kml
Writes: data/processed/depot_boundaries.geojson, data/processed/dae_boundaries.geojson
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon, mapping
from shapely.validation import make_valid

KML = "{http://www.opengis.net/kml/2.2}"
ROOT = Path(__file__).resolve().parent.parent


def parse_ring(coords_el):
    """KML coordinates are 'lon,lat,alt' tokens separated by whitespace."""
    ring = []
    for token in (coords_el.text or "").split():
        lon, lat = token.split(",")[:2]
        ring.append((float(lon), float(lat)))
    return ring


def parse_polygon(poly_el):
    outer = poly_el.find(f"{KML}outerBoundaryIs/{KML}LinearRing/{KML}coordinates")
    holes = [
        parse_ring(c)
        for c in poly_el.findall(f"{KML}innerBoundaryIs/{KML}LinearRing/{KML}coordinates")
    ]
    return Polygon(parse_ring(outer), holes)


def to_number(value):
    """Turn '13' into 13 and '3.56' into 3.56; leave anything else as text."""
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def convert(kml_path, out_path):
    root = ET.parse(kml_path).getroot()
    features, repaired = [], 0
    for pm in root.iter(f"{KML}Placemark"):
        props = {d.attrib["name"]: to_number(d.text or "") for d in pm.iter(f"{KML}SimpleData")}
        polys = [parse_polygon(p) for p in pm.iter(f"{KML}Polygon")]
        geom = MultiPolygon(polys)
        if not geom.is_valid:
            repaired += 1
            geom = make_valid(geom)
            if geom.geom_type == "Polygon":
                geom = MultiPolygon([geom])
            elif geom.geom_type != "MultiPolygon":
                geom = MultiPolygon([g for g in geom.geoms if g.geom_type == "Polygon"])
        features.append({"type": "Feature", "properties": props, "geometry": mapping(geom)})
    out_path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    print(f"{kml_path.name}: {len(features)} features, {repaired} repaired -> {out_path.name}")


if __name__ == "__main__":
    out_dir = ROOT / "data" / "processed"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("depot_boundaries", "dae_boundaries"):
        src = ROOT / "data" / "raw" / f"{name}.kml"
        if not src.exists():
            sys.exit(f"missing {src}")
        convert(src, out_dir / f"{name}.geojson")
