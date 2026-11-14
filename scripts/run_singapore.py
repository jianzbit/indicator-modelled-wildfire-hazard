"""Run the source-defined Singapore building-point fire-weather pilot offline."""

import csv
import hashlib
import json
import math
import platform
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import rasterio
from PIL import Image
import shapely
from pyproj import CRS, Geod


ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("high", "medium", "low", "very_low", "unknown")


def check_input_lock(root, lock, required_paths=None):
    """Verify the reviewed snapshot before reading any building geometry."""
    if required_paths is not None:
        expected = {str(p.relative_to(root)) for p in required_paths}
        actual = [item["path"] for item in lock["files"]]
        if set(actual) != expected or len(actual) != len(expected):
            raise ValueError("Input lock does not cover exactly the required source files.")
    for item in lock["files"]:
        path = root / item["path"]
        if path.stat().st_size != item["bytes"] or sha256(path) != item["sha256"]:
            raise ValueError("Input fingerprint mismatch: " + item["path"])
    if lock.get("source_config_sha256") and sha256(root / "config/sources.json") != lock["source_config_sha256"]:
        raise ValueError("Input source configuration differs from the reviewed snapshot.")


def validate_geoparquet(path):
    """GeoParquet 1.1 defaults absent CRS to CRS84; explicit null is unknown."""
    metadata = pq.read_schema(path).metadata or {}
    geo = json.loads(metadata.get(b"geo", b"{}"))
    column = geo.get("columns", {}).get("geometry", {})
    if geo.get("primary_column") != "geometry" or column.get("encoding") != "WKB":
        raise ValueError("Expected a WKB GeoParquet geometry column.")
    if column.get("edges", "planar") != "planar":
        raise ValueError("The point-generation method requires planar polygon edges.")
    crs = column.get("crs", "OGC:CRS84")
    if crs is None or not CRS.from_user_input(crs).equals(CRS.from_epsg(4326), ignore_axis_order=True):
        raise ValueError("Expected known WGS84 longitude/latitude geometry.")
    return {"geo_version": geo["version"], "crs": "WGS84 longitude/latitude", "edges": "planar"}


def validate_download_state(state, expected):
    for key in ["last_release", "theme", "type", "bbox", "backend"]:
        if state.get(key) != expected[key]:
            raise ValueError("Acquisition metadata differs for " + key)


def ordered_raster_paths(root, source_config):
    layers = source_config["rasters"]
    if len(layers) != 3 or sorted(x["return_period_years"] for x in layers) != [2, 10, 30]:
        raise ValueError("Require exactly one each of RP2, RP10 and RP30.")
    return [root / x["path"] for x in sorted(layers, key=lambda x: x["return_period_years"])]


def json_safe(value):
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def classify(values, inside=None, thresholds=(30, 20, 15)):
    """Qualify all return levels, then apply the ordered strict thresholds."""
    values = np.asarray(values, dtype=float)
    if values.ndim != 2 or values.shape[1] != 3:
        raise ValueError("Expected RP2, RP10, RP30 in that order.")
    if len(thresholds) != 3 or not all(math.isfinite(x) and x >= 0 for x in thresholds) or not thresholds[0] >= thresholds[1] >= thresholds[2]:
        raise ValueError("Expected three ordered nonnegative classification thresholds.")
    inside = np.ones(len(values), dtype=bool) if inside is None else np.asarray(inside)
    finite = np.isfinite(values).all(axis=1)
    positive = (values > 0).all(axis=1)
    monotonic = (values[:, 0] <= values[:, 1]) & (values[:, 1] <= values[:, 2])
    valid = inside & finite & positive & monotonic
    labels = np.full(len(values), "unknown", dtype="<U8")
    labels[valid] = "very_low"
    labels[valid & (values[:, 2] > thresholds[2])] = "low"
    labels[valid & (values[:, 1] > thresholds[1])] = "medium"
    labels[valid & (values[:, 0] > thresholds[0])] = "high"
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
    nodata_mask = np.zeros(len(x), dtype=bool)
    for path in raster_paths:
        with rasterio.open(path) as src:
            if (src.crs != rasterio.crs.CRS.from_epsg(4326) or src.transform.b != 0 or src.transform.d != 0
                    or src.transform.a <= 0 or src.transform.e >= 0):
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
            if src.nodata is not None:
                nodata_mask |= inside & (values == src.nodata)
            raw.append(values)
    if any(profile != profiles[0] for profile in profiles[1:]):
        raise ValueError("The return-level grids do not align.")
    values = np.column_stack(raw)
    labels, reasons = classify(values, inside)
    labels[nodata_mask], reasons[nodata_mask] = "unknown", "declared_nodata"
    return values, labels, reasons, rows, cols


def summarize(labels):
    labels = np.asarray(labels)
    if labels.ndim != 1 or not np.isin(labels, CLASSES).all():
        raise ValueError("Unexpected hazard class in aggregation.")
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
    nodata = [float(np.float32(im.tag_v2[42113])) if 42113 in im.tag_v2 else None for im in images]
    value_disagreements = label_disagreements = 0
    for i, (lon, lat) in enumerate(zip(x, y)):
        raw = []
        for im, (west, north, dx, dy) in zip(images, grids):
            if not math.isfinite(lon) or not math.isfinite(lat):
                raw.append(math.nan)
                continue
            width = im.width * dx
            lon_grid = (lon - west) % width + west if math.isclose(width, 360) else lon
            col, row = math.floor((lon_grid - west) / dx), math.floor((north - lat) / dy)
            raw.append(float(im.getpixel((col, row))) if 0 <= row < im.height and 0 <= col < im.width else math.nan)
        if not all((math.isnan(a) and math.isnan(b)) or a == b for a, b in zip(raw, expected_values[i])):
            value_disagreements += 1
        a, b, c = raw
        if (any(nd is not None and z == nd for z, nd in zip(raw, nodata))
                or not all(math.isfinite(z) and z > 0 for z in raw) or not a <= b <= c):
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


def position_sensitivity(x, y, labels, paths, country):
    """Analyst-chosen 100/1000 m cardinal scenarios, not an error distribution."""
    geod = Geod(ellps="WGS84")
    scenarios, changed = [], np.zeros(len(x), dtype=bool)
    for distance in [100, 1000]:
        for azimuth in [0, 90, 180, 270]:
            xx, yy, _ = geod.fwd(x, y, np.full(len(x), azimuth), np.full(len(x), distance))
            _, shifted, _, _, _ = sample(xx, yy, paths)
            changed |= shifted != labels
            scenarios.append({"distance_metres": distance, "azimuth_degrees": azimuth,
                "class_changes": int((shifted != labels).sum()), "summary": summarize(shifted),
                "shifted_points_outside_country": int((~shapely.covers(country, shapely.points(xx, yy))).sum())})
    return {"scenarios": scenarios, "ever_changed_buildings": int(changed.sum()),
        "scope": "Same baseline inventory; shifted points are not reselected by country. Analyst-chosen scenarios, not calibrated errors or probabilities."}


def footprint_sensitivity(geoms, paths):
    """Positive-area cell intersections for the bounded Singapore inventory."""
    with rasterio.open(paths[0]) as src:
        t, height, width = src.transform, src.height, src.width
    arrays, nodata_mask = [], np.zeros((height, width), dtype=bool)
    for path in paths:
        with rasterio.open(path) as src:
            array = src.read(1)
            if array.shape != (height, width) or src.transform != t:
                raise ValueError("Footprint source grids do not align.")
            arrays.append(array.ravel())
            if src.nodata is not None:
                nodata_mask |= array == src.nodata
    values = np.column_stack(arrays)
    grid_labels, _ = classify(values)
    grid_labels = grid_labels.reshape(height, width)
    grid_labels[nodata_mask] = "unknown"
    counts = Counter({"multiple_class_buildings": 0, "any_high_buildings": 0,
                      "any_high_or_medium_buildings": 0, "any_unknown_buildings": 0,
                      "footprints_crossing_grid_lines": 0})
    for geom in geoms:
        west, south, east, north = geom.bounds
        c0, c1 = math.floor((west - t.c) / t.a), math.ceil((east - t.c) / t.a) - 1
        r0, r1 = math.floor((t.f - north) / -t.e), math.ceil((t.f - south) / -t.e) - 1
        if (r1 - r0 + 1) * (c1 - c0 + 1) > 10000:
            raise ValueError("Footprint exceeds the bounded pilot intersection scope.")
        classes = set()
        if r0 == r1 and c0 == c1:
            classes.add(str(grid_labels[r0, c0]) if 0 <= r0 < height and 0 <= c0 < width else "unknown")
        else:
            counts["footprints_crossing_grid_lines"] += 1
            for row in range(r0, r1 + 1):
                for col in range(c0, c1 + 1):
                    cell = shapely.box(t.c + col*t.a, t.f + (row+1)*t.e, t.c + (col+1)*t.a, t.f + row*t.e)
                    if geom.intersection(cell).area > 0:
                        classes.add(str(grid_labels[row, col]) if 0 <= row < height and 0 <= col < width else "unknown")
        if not classes:
            raise ValueError("No positive-area cell for a retained footprint.")
        counts["multiple_class_buildings"] += len(classes) > 1
        counts["any_high_buildings"] += "high" in classes
        counts["any_high_or_medium_buildings"] += bool(classes & {"high", "medium"})
        counts["any_unknown_buildings"] += "unknown" in classes
    return {**dict(counts), "scope": "Positive planar intersection area, not boundary touch; separate non-exclusive footprint endpoint, not replacement of the primary representative point."}


def main():
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    building_path = ROOT / "data/source/singapore-region-buildings.parquet"
    boundary_path = ROOT / "data/source/singapore-region-division-areas.parquet"
    source_config = json.loads((ROOT / "config/sources.json").read_text())
    lock = json.loads((ROOT / "config/input_lock.json").read_text())
    paths = ordered_raster_paths(ROOT, source_config)
    check_input_lock(ROOT, lock, [building_path, boundary_path, *paths])
    geometry_metadata = {p.name: validate_geoparquet(p) for p in [building_path, boundary_path]}
    for path, feature_type, theme in [(building_path, "building", "buildings"), (boundary_path, "division_area", "divisions")]:
        state = json.loads(Path(str(path) + ".state").read_text())
        validate_download_state(state, lock["acquisition_states"][str(path.relative_to(ROOT))])
        if (state["last_release"] != source_config["overture"]["release"] or state["type"] != feature_type
                or state["theme"] != theme or state["backend"] != "geoparquet"):
            raise ValueError("Download state differs from the pinned release/type/backend.")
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
    seen, retained, retained_query_indices = {}, [], []
    ledger = Counter({k: 0 for k in ["missing_id", "identical_duplicate_rows", "unreadable_geometry", "invalid_or_nonpolygon_geometry"]})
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
    if not ids:
        raise ValueError("No retained Singapore building points; no estimate produced.")
    lineage_indices = [retained_query_indices[i] for i in indices]
    lineage = pq.read_table(building_path, columns=["sources"]).take(pa.array(lineage_indices, type=pa.int64()))["sources"].to_pylist()
    values, labels, reasons, raster_rows, raster_cols = sample(x, y, paths)
    checks = replay(x, y, values, labels, paths)
    if checks["raw_value_disagreements"] or checks["class_disagreements"]:
        raise ValueError("Independent raw-window replay disagrees.")
    centroids = shapely.centroid(geoms)
    _, centroid_labels, _, _, _ = sample(shapely.get_x(centroids), shapely.get_y(centroids), paths)
    positional = position_sensitivity(x, y, labels, paths, country)
    footprints = footprint_sensitivity(geoms, paths)
    threshold_scenarios = []
    for medium_threshold in [18, 20, 22]:
        alternate, _ = classify(values, thresholds=(30, medium_threshold, 15))
        # Do not promote a source NoData or outside-extent point in a scenario.
        alternate[labels == "unknown"] = "unknown"
        threshold_scenarios.append({"medium_rp10_threshold_strictly_greater_than": medium_threshold,
            "summary": summarize(alternate), "class_changes": int((alternate != labels).sum())})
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
        "position_sensitivity": positional, "footprint_sensitivity": footprints,
        "threshold_sensitivity": {"scenarios": threshold_scenarios,
            "scope": "Medium cutoff 18/20/22 with high=30 and low=15 held fixed. Analyst-chosen definition stress test, not probability, source-error calibration or a change to the source-defined primary cutoff 20."},
        "method_version": "0.3-reviewed-computation",
        "input_lock_sha256": sha256(ROOT / "config/input_lock.json"),
        "geoparquet_validation": geometry_metadata,
        "acquisition_state_semantics": lock["acquisition_states"],
        "runtime": {"python": platform.python_version(), "numpy": np.__version__, "shapely": shapely.__version__,
                    "GEOS": shapely.geos_version_string, "rasterio": rasterio.__version__, "GDAL": rasterio.__gdal_version__, "pyarrow": pa.__version__},
        "code_sha256": {p: sha256(ROOT / p) for p in ["scripts/run_singapore.py", "config/sources.json", "requirements-pilot.lock.txt"]},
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
    (output / "singapore_summary.json").write_text(json.dumps(json_safe(report), indent=2, allow_nan=False) + "\n")
    print(json.dumps({"summary": report["summary"], "cells": cell_rows, "replay": checks, "ledger": dict(ledger)}))


if __name__ == "__main__":
    main()
