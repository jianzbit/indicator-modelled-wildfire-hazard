"""Run the source-defined Singapore building-point fire-weather pilot offline."""

import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import rasterio
from PIL import Image
import shapely


ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("high", "medium", "low", "very_low", "unknown")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def classify(values, inside=None):
    """Qualify all return levels, then apply the ordered strict thresholds."""
    values = np.asarray(values, dtype=float)
    if values.ndim != 2 or values.shape[1] != 3:
        raise ValueError("Expected RP2, RP10, RP30 in that order.")
    inside = np.ones(len(values), dtype=bool) if inside is None else np.asarray(inside)
    finite = np.isfinite(values).all(axis=1)
    positive = (values > 0).all(axis=1)
    monotonic = (values[:, 0] <= values[:, 1]) & (values[:, 1] <= values[:, 2])
    valid = inside & finite & positive & monotonic
    labels = np.full(len(values), "unknown", dtype="<U8")
    labels[valid] = "very_low"
    labels[valid & (values[:, 2] > 15)] = "low"
    labels[valid & (values[:, 1] > 20)] = "medium"
    labels[valid & (values[:, 0] > 30)] = "high"
    reasons = np.full(len(values), "", dtype="<U24")
    reasons[~inside] = "outside_extent"
    reasons[inside & ~finite] = "nonfinite"
    reasons[inside & finite & (values < 0).any(axis=1)] = "negative_or_nodata"
    reasons[inside & finite & (values >= 0).all(axis=1) & ~positive] = "zero_support_ambiguous"
    reasons[inside & finite & positive & ~monotonic] = "return_level_inversion"
    return labels, reasons


def sample(x, y, raster_paths):
    """Use Rasterio transforms and array indexing; preserve raw sample values."""
    x, y = np.asarray(x), np.asarray(y)
    profiles, raw = [], []
    for path in raster_paths:
        with rasterio.open(path) as src:
            if src.crs != rasterio.crs.CRS.from_epsg(4326) or src.transform.b != 0 or src.transform.d != 0:
                raise ValueError("Expected a north-up EPSG:4326 source grid.")
            profiles.append((src.shape, src.transform, src.crs))
            width = src.bounds.right - src.bounds.left
            xx = (x - src.bounds.left) % width + src.bounds.left if math.isclose(width, 360) else x
            finite = np.isfinite(xx) & np.isfinite(y)
            rows, cols = rasterio.transform.rowcol(src.transform, np.where(finite, xx, 0), np.where(finite, y, 0))
            rows, cols = np.asarray(rows, dtype=int), np.asarray(cols, dtype=int)
            inside = finite & (rows >= 0) & (rows < src.height) & (cols >= 0) & (cols < src.width)
            array = src.read(1, masked=False)
            values = np.full(len(x), np.nan)
            values[inside] = array[rows[inside], cols[inside]]
            raw.append(values)
    if any(profile != profiles[0] for profile in profiles[1:]):
        raise ValueError("The return-level grids do not align.")
    values = np.column_stack(raw)
    labels, reasons = classify(values, inside)
    return values, labels, reasons, rows, cols


def summarize(labels):
    counts = {name: int(np.count_nonzero(labels == name)) for name in CLASSES}
    n, u = len(labels), counts["unknown"]
    v = n - u
    h, hm = counts["high"], counts["high"] + counts["medium"]
    return {
        "mapped_buildings": n, "classified_buildings": v, "unknown_buildings": u,
        "class_counts": counts,
        "class_percent_of_classified": {k: 100 * counts[k] / v if v else None for k in CLASSES[:-1]},
        "classification_coverage_percent": 100 * v / n if n else None,
        "high_or_medium_count": hm, "high_or_medium_percent_of_classified": 100 * hm / v if v else None,
        "high_classification_bounds_percent": [100 * h / n, 100 * (h + u) / n] if n else None,
    }


def replay(x, y, expected_values, expected_labels, paths):
    """Pillow raw TIFF reads and scalar arithmetic independently replay the sampler.

    Coordinates and source georeferencing are shared. This checks computation,
    not independent physical truth or independent representative-point creation.
    """
    images = [Image.open(path) for path in paths]
    grids = [(im.tag_v2[33922][3], im.tag_v2[33922][4], im.tag_v2[33550][0], im.tag_v2[33550][1]) for im in images]
    value_disagreements = label_disagreements = 0
    for i, (lon, lat) in enumerate(zip(x, y)):
        raw = []
        for im, (west, north, dx, dy) in zip(images, grids):
            width = im.width * dx
            lon_grid = (lon - west) % width + west if math.isclose(width, 360) else lon
            col, row = math.floor((lon_grid - west) / dx), math.floor((north - lat) / dy)
            raw.append(float(im.getpixel((col, row))) if 0 <= row < im.height and 0 <= col < im.width else math.nan)
        if not all((math.isnan(a) and math.isnan(b)) or a == b for a, b in zip(raw, expected_values[i])):
            value_disagreements += 1
        a, b, c = raw
        if not all(math.isfinite(z) and z > 0 for z in raw) or not a <= b <= c:
            label = "unknown"
        elif a > 30:
            label = "high"
        elif b > 20:
            label = "medium"
        elif c > 15:
            label = "low"
        else:
            label = "very_low"
        label_disagreements += label != expected_labels[i]
    for im in images:
        im.close()
    return {"points_replayed": len(x), "raw_value_disagreements": value_disagreements,
            "class_disagreements": int(label_disagreements),
            "scope": "Pillow/scalar indexing versus Rasterio/vector indexing; shares source tags and generated points; computational agreement only"}


def main():
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    building_path = ROOT / "data/source/singapore-region-buildings.parquet"
    boundary_path = ROOT / "data/source/singapore-region-division-areas.parquet"
    source_config = json.loads((ROOT / "config/sources.json").read_text())
    paths = [ROOT / item["path"] for item in source_config["rasters"]]
    for path in [building_path, boundary_path]:
        state = json.loads(Path(str(path) + ".state").read_text())
        if state["last_release"] != source_config["overture"]["release"]:
            raise ValueError("Download state differs from the pinned release.")
    boundaries = pq.read_table(boundary_path, columns=["id", "geometry", "country", "subtype", "is_land", "is_territorial", "division_id"])
    sg = boundaries.filter(pc.and_(pc.equal(boundaries["country"], "SG"), pc.equal(boundaries["subtype"], "country")))
    territories = sg.filter(pc.equal(sg["is_territorial"], True)).to_pylist()
    lands = sg.filter(pc.equal(sg["is_land"], True)).to_pylist()
    if len(territories) != 1 or len(lands) != 1:
        raise ValueError("Expected one Singapore country territorial feature and one land feature.")
    country = shapely.from_wkb(territories[0]["geometry"])
    land = shapely.from_wkb(lands[0]["geometry"])
    if not country.is_valid or not land.is_valid:
        raise ValueError("Country boundary is invalid; explicit review is required.")
    for path in [building_path, boundary_path]:
        bbox = json.loads(Path(str(path) + ".state").read_text())["bbox"]
        west, south, east, north = country.bounds
        if not (bbox["xmin"] < west and bbox["ymin"] < south and bbox["xmax"] > east and bbox["ymax"] > north):
            raise ValueError("The query bbox does not strictly contain the entire country boundary.")
    table = pq.read_table(building_path, columns=["id", "geometry"])
    rows = table.to_pylist()
    seen, retained, retained_query_indices, ledger = {}, [], [], Counter()
    for query_index, record in enumerate(rows):
        key, wkb = record["id"], record["geometry"]
        if not key:
            ledger["missing_id"] += 1
            continue
        if key in seen:
            if seen[key] != wkb:
                raise ValueError("Conflicting duplicate geometry for ID " + key)
            ledger["identical_duplicate_rows"] += 1
            continue
        seen[key] = wkb
        try:
            geom = shapely.from_wkb(wkb)
        except (TypeError, shapely.errors.GEOSException):
            ledger["unreadable_geometry"] += 1
            continue
        if geom is None or geom.is_empty or not geom.is_valid or geom.geom_type not in ("Polygon", "MultiPolygon"):
            ledger["invalid_or_nonpolygon_geometry"] += 1
            continue
        retained.append(record)
        retained_query_indices.append(query_index)
    geoms = shapely.from_wkb([r["geometry"] for r in retained])
    points = shapely.point_on_surface(geoms)
    if not shapely.covers(geoms, points).all():
        raise ValueError("Representative points are not covered by their footprints.")
    in_country = shapely.covers(country, points)
    ledger["outside_singapore_territory"] = int((~in_country).sum())
    indices = np.flatnonzero(in_country)
    geoms, points = geoms[in_country], points[in_country]
    x, y = shapely.get_x(points), shapely.get_y(points)
    ids = [retained[i]["id"] for i in indices]
    lineage_indices = [retained_query_indices[i] for i in indices]
    lineage = pq.read_table(building_path, columns=["sources"]).take(pa.array(lineage_indices, type=pa.int64()))["sources"].to_pylist()
    values, labels, reasons, raster_rows, raster_cols = sample(x, y, paths)
    checks = replay(x, y, values, labels, paths)
    if checks["raw_value_disagreements"] or checks["class_disagreements"]:
        raise ValueError("Independent raw-window replay disagrees.")
    centroids = shapely.centroid(geoms)
    _, centroid_labels, _, _, _ = sample(shapely.get_x(centroids), shapely.get_y(centroids), paths)
    cells = {}
    for i, key in enumerate(zip(raster_rows, raster_cols)):
        if key not in cells:
            cells[key] = {"row": int(key[0]), "column": int(key[1]), "fwi_rp2": values[i, 0], "fwi_rp10": values[i, 1], "fwi_rp30": values[i, 2], "class": labels[i], "mapped_buildings": 0}
        cells[key]["mapped_buildings"] += 1
    cell_rows = sorted(cells.values(), key=lambda z: (z["row"], z["column"]))
    with (output / "singapore_cells.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(cell_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(cell_rows)
    dataset_counts, license_counts = Counter(), Counter()
    for sources in lineage:
        dataset_counts.update(set(s["dataset"] for s in (sources or []) if s.get("dataset")))
        license_counts.update(set(s["license"] for s in (sources or []) if s.get("license")))
    point_table = pa.table({"id": ids, "longitude": x, "latitude": y,
        "raster_row": raster_rows, "raster_column": raster_cols,
        "fwi_rp2": values[:, 0], "fwi_rp10": values[:, 1], "fwi_rp30": values[:, 2],
        "hazard_class": labels, "unknown_reason": reasons,
        "sources_json": [json.dumps(s, sort_keys=True) for s in lineage]})
    point_path = output / "singapore_points.parquet"
    pq.write_table(point_table, point_path, compression="zstd")
    report = {"indicator_id": "p-2eb74b3f5bfa05e42eda", "country": "Singapore", "iso3": "SGP",
        "status": "exploratory_source_defined_pilot", "release": source_config["overture"]["release"],
        "hazard_baseline": "1981-2016", "point_rule": "Shapely point_on_surface in source EPSG:4326; one distinct building ID",
        "boundary": {"type": "Overture country is_territorial=true", "feature_id": territories[0]["id"],
            "division_id": territories[0]["division_id"], "bounds": list(country.bounds), "land_feature_id": lands[0]["id"]},
        "query_rows": len(rows), "query_unique_ids": len(seen), "query_exclusion_ledger": dict(ledger),
        "summary": summarize(labels), "unknown_reasons": dict(Counter(str(z) for z in reasons if z)),
        "boundary_sensitivity": {"baseline_points_in_land_boundary": int(shapely.covers(land, points).sum()),
            "baseline_points_outside_land_boundary": int((~shapely.covers(land, points)).sum()),
            "centroid_outside_territory": int((~shapely.covers(country, centroids)).sum()),
            "land_boundary_summary": summarize(labels[shapely.covers(land, points)])},
        "centroid_sensitivity_same_baseline_inventory": {"class_changes": int((labels != centroid_labels).sum()), "summary": summarize(centroid_labels)},
        "independent_computational_replay": checks, "hazard_cells": cell_rows,
        "source_datasets_buildings_with_each_dataset": dict(dataset_counts),
        "source_licenses_buildings_with_each_license": dict(license_counts),
        "inputs": [{"path": str(p.relative_to(ROOT)), "bytes": p.stat().st_size, "sha256": sha256(p)} for p in [building_path, boundary_path, *paths]],
        "point_output": {"path": str(point_path.relative_to(ROOT)), "bytes": point_path.stat().st_size, "sha256": sha256(point_path)},
        "limitations": ["Mapped inventory, not a census or a count of all actual Singapore buildings.",
            "Historical coarse fire-weather baseline; excludes fuel, ignition, vulnerability and current climate change.",
            "Qualification is a provisional strictly positive/monotonic support policy; unknown is not very low.",
            "Country boundary and land mask are reporting choices, not independently validated Singapore cadastral data.",
            "Two software sampling paths share source tags and generated points; agreement is not physical accuracy validation.",
            "No global representativeness, publication-ready national series or actual damage probability established."]}
    if sum(report["summary"]["class_counts"].values()) != len(ids):
        raise ValueError("Class accounting failed.")
    (output / "singapore_summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"summary": report["summary"], "cells": cell_rows, "replay": checks, "ledger": dict(ledger)}))


if __name__ == "__main__":
    main()
