"""Prepare a private interactive atlas from verified completed wildfire outputs."""

import base64
import csv
import gzip
import hashlib
import json
import sys
import uuid
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import rasterio
import shapely

from run_singapore import CLASSES, classify, sample

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "results/global-2026-10-21.0"
SITE = ROOT / "data/atlas-wildfire-site"
VENDOR = ROOT / "atlas/vendor"
AUDIT = ROOT / "review/atlas"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(array):
    return base64.b64encode(gzip.compress(array.tobytes(), mtime=0)).decode()


def main():
    SITE.mkdir(parents=True, exist_ok=True)
    AUDIT.mkdir(parents=True, exist_ok=True)
    summary = json.loads((RESULT / "summary.json").read_text())
    identity = json.loads((RESULT / "identity.json").read_text())
    audit = json.loads((RESULT / "id_audit.json").read_text())
    assert summary["complete"] and summary["global_cross_file_distinct_audit"] == "passed"
    assert audit["duplicate_extra_rows"] == 0
    assert hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest() == summary["identity_sha256"]
    with np.load(RESULT / "counts.npz", allow_pickle=False) as saved:
        native_classes = saved["hazard_classes"][30:297].astype("u1")
        all_counts = saved["cells"].copy()
    paths = [ROOT / f"data/source/csiro_wf_max_fwi_rp{rp}.tif" for rp in [2, 10, 30]]
    values = []
    for path in paths:
        assert sha(path) == identity["raster_sha256"][path.name]
        with rasterio.open(path) as ds:
            values.append(ds.read(1).astype("<f4"))
            transform, height, width = ds.transform, ds.height, ds.width
    raw = np.stack(values, axis=-1)
    labels, reason = classify(raw.reshape(-1, 3))
    classes = np.array([CLASSES.index(x) for x in labels], dtype="u1").reshape(height, width)
    assert np.array_equal(classes, native_classes)
    reasons = ["", "zero_support_ambiguous", "return_level_inversion", "nonfinite", "negative_or_nodata", "declared_nodata", "outside_extent"]
    reason_codes = np.array([reasons.index(x) for x in reason], dtype="u1")

    manifest_path = ROOT / "data/source/global/building_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert sha(manifest_path) == identity["manifest_sha256"]
    fragments = json.loads((VENDOR / "fragment-index.json").read_text())
    by_key = {x["key"]: x for x in manifest["files"]}
    assert len(fragments) == len(by_key) == 512
    for item in fragments:
        source = by_key[item["url"].split(".amazonaws.com/", 1)[1]]
        assert item["bytes"] == source["bytes"] and item["rows"] == source["rows"]
        item["etag"] = source["etag"]
        assert len(item["bbox"]) == 4 and all(np.isfinite(item["bbox"]))

    countries_path = ROOT / "data/source/global/country_territories.parquet"
    assert sha(countries_path) == identity["countries_sha256"]
    countries_source = pq.read_table(countries_path, columns=["country", "geometry", "names"]).to_pylist()
    geometries = {r["country"]: shapely.from_wkb(r["geometry"]) for r in countries_source}
    source_names = {r["country"]: dict(r["names"].get("common") or []).get("en", r["names"]["primary"]) for r in countries_source}
    country_codes = json.loads((VENDOR / "country-codes.json").read_text())
    countries, diagnostic = [], []
    with (RESULT / "country_counts.csv").open() as f:
        for row in csv.DictReader(f):
            code = row["country_code"]
            if code.startswith("__"):
                diagnostic.append(row)
                continue
            g = geometries[code]
            part = max(shapely.get_parts(g), key=lambda x: x.area)
            p = part.representative_point()
            meta = country_codes.get(code, {"iso3": code, "name": source_names[code]})
            countries.append({"iso3": meta["iso3"], "alpha2": code, "name": meta["name"],
                "standard_code": code in country_codes,
                "total": int(row["mapped_points"]), "assessed": int(row["classified_points"]),
                "counts": {k: int(row[k]) for k in CLASSES}, "bounds": list(part.bounds), "locator": [p.x, p.y]})
    assert len(countries) == 219
    for name in CLASSES:
        assert sum(x["counts"][name] for x in countries) + sum(int(x[name]) for x in diagnostic) == summary["class_counts"][name]

    sg_path = ROOT / "results/singapore_points.parquet"
    sg = pq.read_table(sg_path)
    dtype = np.dtype([("id", "V16"), ("x", "<f8"), ("y", "<f8"), ("cell", "<i4")])
    points = np.empty(len(sg), dtype=dtype)
    points["id"] = [np.void(uuid.UUID(x).bytes) for x in sg["id"].to_pylist()]
    points["x"], points["y"] = sg["longitude"].to_numpy(), sg["latitude"].to_numpy()
    points["cell"] = sg["raster_row"].to_numpy() * width + sg["raster_column"].to_numpy()
    sampled, sg_classes, _, rr, cc = sample(points["x"], points["y"], paths)
    assert np.array_equal(rr * width + cc, points["cell"])
    assert sg_classes.tolist() == sg["hazard_class"].to_pylist()
    assert np.array_equal(np.frombuffer(gzip.decompress(base64.b64decode(encode(points))), dtype=dtype), points)

    style = json.loads((VENDOR / "basemap-positron.json").read_text())
    for layer in style["layers"]:
        layer["id"] = "street-" + layer["id"]
        if layer["type"] == "symbol" and "name" in json.dumps(layer.get("layout", {}).get("text-field")):
            layer["layout"]["text-field"] = ["coalesce", ["get", "name:en"], ["get", "name_en"], ["get", "name:latin"], ["get", "name"]]
    roster = {x["iso3"] for x in countries}
    cities = []
    for f in json.loads((VENDOR / "navigation-cities.geojson").read_text())["features"]:
        prop = f["properties"]
        iso = {"SDS": "SSD", "PSX": "PSE", "KOS": "XKX"}.get(prop.get("ADM0_A3"), prop.get("ADM0_A3"))
        if iso in roster:
            cities.append({"name": prop.get("NAME_EN") or prop["NAME"], "english": prop.get("NAME_EN") or prop["NAME"], "country": iso, "point": f["geometry"]["coordinates"]})
    data = {"release": summary["release"], "data_commit": "d4a462ab16613117b115791012c07a3a9ca9a7ac",
        "countries": countries, "cities": cities, "diagnostic_countries": diagnostic,
        "basemap_style": style, "basemap_layer_ids": [x["id"] for x in style["layers"]],
        "world": json.loads((VENDOR / "world-countries.topojson").read_text()),
        "display_id_aliases": {"SDS": "SSD", "PSX": "PSE", "KOS": "XKX"},
        "grid": {"width": width, "height": height, "x": transform.c, "y": transform.f, "dx": transform.a, "dy": transform.e},
        "heat_payload": encode(classes), "reason_payload": encode(reason_codes),
        "fwi_payloads": {str(rp): encode(v) for rp, v in zip([2, 10, 30], values)},
        "sgp_payload": encode(points), "sgp_count": len(sg), "sgp_cells": [],
        "sgp_basemap": {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": shapely.geometry.mapping(shapely.simplify(geometries["SG"], .0001, preserve_topology=True))}]},
        "fragments": fragments, "classes": list(CLASSES), "reasons": reasons,
        "global_class_counts": summary["class_counts"], "source_unique_records": summary["retained_mapped_building_points"],
        "classification_coverage_percent": summary["classification_coverage_percent"],
        "tile_url": "https://overturemaps-extras-us-west-2.s3.us-west-2.amazonaws.com/tiles/2026-10-21.0/buildings.pmtiles"}
    output = SITE / "atlas-data.json"
    output.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    receipt = {"status": "passed", "source_result_identity": summary["identity_sha256"],
        "source_summary_sha256": sha(RESULT / "summary.json"), "source_country_csv_sha256": sha(RESULT / "country_counts.csv"),
        "source_singapore_points_sha256": sha(sg_path), "atlas_data_sha256": sha(output), "atlas_data_bytes": output.stat().st_size,
        "countries": len(countries), "source_fragments": len(fragments), "global_points": data["source_unique_records"],
        "all_native_cell_classifications_reconciled": int(classes.size), "singapore_ID_coordinate_cell_roundtrip": len(points),
        "singapore_class_regression": "passed", "country_and_diagnostic_totals": "passed",
        "grid": data["grid"], "raw_fwi_units": "dimensionless", "country_statistics": "Source-integrated composite only; raw RP views change the displayed FWI grid, not national statistics.",
        "scope": "Private local presentation of completed results; no new global compute, risk-footprint inference or heat-data substitution."}
    (AUDIT / "data-audit.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
