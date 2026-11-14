"""Stream pinned public building shards into resumable global exposure counts.

The source-defined hazard rules and planar point-on-surface match the Singapore
pilot. Cloud runs additionally capture all UUID bits and execute an exact
cross-file DISTINCT audit before generating their final map.
"""

import argparse
import csv
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import resource
import sys
import subprocess
import time
import urllib.request

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import rasterio
import shapely

from global_preflight import BUCKET, filesystem, validate_geoparquet_schema, write_json
from run_singapore import CLASSES, ROOT, classify, ordered_raster_paths, replay, sha256
from audit_global_ids import audit_uuid_files, save_uuid_bytes

CLASS_INDEX = {name: index for index, name in enumerate(CLASSES)}
GLOBAL_ROWS, GLOBAL_COLUMNS = 361, 720
GLOBAL_WEST, GLOBAL_NORTH, RESOLUTION = -180.3125, 90.25, 0.5


class HazardGrid:
    """Cache the native cells; extend support with explicitly unknown cells."""

    def __init__(self, paths):
        values, profiles, nodata = [], [], None
        for path in paths:
            with rasterio.open(path) as source:
                profiles.append((source.shape, source.transform, source.crs))
                array = source.read(1)
                values.append(array.ravel())
                mask = np.zeros(source.shape, bool) if source.nodata is None else array == source.nodata
                nodata = mask if nodata is None else nodata | mask
        shape, transform, crs = profiles[0]
        if (any(profile != profiles[0] for profile in profiles)
                or crs != rasterio.crs.CRS.from_epsg(4326)
                or shape != (267, 720)
                or tuple(transform)[:6] != (0.5, 0.0, -180.3125, 0.0, -0.5, 75.25)):
            raise ValueError("Global runner requires the inspected native delivered grid.")
        self.values = np.column_stack(values)
        labels, reasons = classify(self.values)
        labels[nodata.ravel()], reasons[nodata.ravel()] = "unknown", "declared_nodata"
        self.labels = np.full((GLOBAL_ROWS, GLOBAL_COLUMNS), CLASS_INDEX["unknown"], np.int8)
        self.reasons = np.full((GLOBAL_ROWS, GLOBAL_COLUMNS), "outside_extent", dtype="<U24")
        self.labels[30:297] = np.array([CLASS_INDEX[value] for value in labels], dtype=np.int8).reshape(shape)
        self.reasons[30:297] = reasons.reshape(shape)

    @staticmethod
    def indices(longitude, latitude):
        longitude, latitude = np.asarray(longitude), np.asarray(latitude)
        if not (np.isfinite(longitude).all() and np.isfinite(latitude).all()
                and (np.abs(longitude) <= 180).all() and (np.abs(latitude) <= 90).all()):
            raise ValueError("Global grid requires finite geographic point coordinates.")
        normalized = (longitude - GLOBAL_WEST) % 360 + GLOBAL_WEST
        columns = np.floor((normalized - GLOBAL_WEST) / RESOLUTION).astype(np.int32)
        rows = np.floor((GLOBAL_NORTH - latitude) / RESOLUTION).astype(np.int32)
        return rows, columns

    def lookup(self, longitude, latitude):
        rows, columns = self.indices(longitude, latitude)
        return rows, columns, self.labels[rows, columns]

    def raw_values(self, rows, columns):
        native_rows = np.asarray(rows) - 30
        inside = (native_rows >= 0) & (native_rows < 267)
        values = np.full((len(rows), 3), np.nan)
        values[inside] = self.values[native_rows[inside] * GLOBAL_COLUMNS + np.asarray(columns)[inside]]
        return values


def representative_points(wkb):
    """Account for unusable geometries instead of silently repairing them."""
    geoms = shapely.from_wkb(np.asarray(wkb, dtype=object), on_invalid="ignore")
    readable = ~shapely.is_missing(geoms)
    valid = readable & ~shapely.is_empty(geoms) & shapely.is_valid(geoms)
    valid &= np.isin(shapely.get_type_id(geoms), [3, 6])
    bounds = shapely.bounds(geoms)
    wraps = valid & ((bounds[:, 2] - bounds[:, 0]) > 180)
    valid &= ~wraps
    indices = np.flatnonzero(valid)
    geometries = geoms[valid]
    points = shapely.point_on_surface(geometries)
    if not shapely.covers(geometries, points).all():
        raise ValueError("Point is not covered by its source building footprint.")
    longitude, latitude = shapely.get_x(points), shapely.get_y(points)
    geographic = np.isfinite(longitude) & np.isfinite(latitude) & (np.abs(longitude) <= 180) & (np.abs(latitude) <= 90)
    ledger = {"unreadable_geometry": int((~readable).sum()),
        "invalid_or_nonpolygon_geometry": int((readable & ~valid & ~wraps).sum()),
        "antimeridian_footprint_requires_review": int(wraps.sum()),
        "nongeographic_point": int((~geographic).sum())}
    return indices[geographic], points[geographic], longitude[geographic], latitude[geographic], ledger


class CountryIndex:
    """Prepared territorial polygons with a geometry-only acceleration grid."""

    def __init__(self, path):
        table = pq.read_table(path, columns=["id", "country", "geometry"])
        validate_geoparquet_schema(table.schema)
        by_country, invalid = {}, []
        for item in table.to_pylist():
            geometry = shapely.from_wkb(item["geometry"])
            code = item["country"]
            if not code or not geometry.is_valid or geometry.is_empty:
                invalid.append({"id": item["id"], "country": code})
                continue
            by_country.setdefault(code, []).append(geometry)
        quarantined = {item["country"] for item in invalid}
        self.codes = sorted(code for code in by_country if code not in quarantined)
        self.geometries = np.array([shapely.union_all(by_country[code]) for code in self.codes], dtype=object)
        if not shapely.is_valid(self.geometries).all():
            raise ValueError("Invalid union of territorial country geometries.")
        shapely.prepare(self.geometries)
        self.tree = shapely.STRtree(self.geometries)
        self.core = np.full(360 * 720, -1, dtype=np.int16)
        self.boundary = {}
        # These 0.5 degree cells accelerate country geometry queries only.
        # They never replace or resample the offset native FWI cells.
        for start in range(0, len(self.core), 4096):
            flat = np.arange(start, min(start + 4096, len(self.core)))
            row, col = flat // 720, flat % 720
            west, north = -180 + col * 0.5, 90 - row * 0.5
            cells = shapely.box(west, north - 0.5, west + 0.5, north)
            pairs = self.tree.query(cells)
            if not pairs.size:
                continue
            keep = shapely.intersects(self.geometries[pairs[1]], cells[pairs[0]])
            pairs = pairs[:, keep]
            groups = {}
            for local, country in pairs.T:
                groups.setdefault(int(local), []).append(int(country))
            for local, countries in groups.items():
                cell = int(flat[local])
                if len(countries) == 1 and shapely.covers(self.geometries[countries[0]], cells[local]):
                    self.core[cell] = countries[0]
                else:
                    self.core[cell] = -2
                    self.boundary[cell] = tuple(countries)
        self.metadata = {"valid_country_codes": len(self.codes), "invalid_features": invalid,
            "quarantined_country_codes": sorted(str(code) for code in quarantined),
            "assignment": "Unique valid territorial country covering point; overlaps remain ambiguous; no political precedence imposed."}
        self.codes += ["__unassigned__", "__ambiguous__"]

    def assign(self, points, longitude, latitude):
        cols = np.clip(np.floor((np.asarray(longitude) + 180) / 0.5).astype(int), 0, 719)
        rows = np.clip(np.floor((90 - np.asarray(latitude)) / 0.5).astype(int), 0, 359)
        cells = rows * 720 + cols
        result = self.core[cells].copy()
        result[result == -1] = len(self.codes) - 2
        for cell in np.unique(cells[result == -2]):
            indices = np.flatnonzero((cells == cell) & (result == -2))
            found = np.zeros(len(indices), np.int8)
            assigned = np.full(len(indices), len(self.codes) - 2, dtype=np.int16)
            for country in self.boundary[int(cell)]:
                covered = shapely.covers(self.geometries[country], points[indices])
                assigned[covered] = country
                found += covered
            assigned[found > 1] = len(self.codes) - 1
            result[indices] = assigned
        return result


def execution_identity(manifest_path, countries_path, raster_paths, exact_id_audit=False):
    paths = [ROOT / "scripts/run_global.py", ROOT / "scripts/global_preflight.py",
        ROOT / "scripts/run_singapore.py", ROOT / "scripts/audit_global_ids.py",
        ROOT / "config/sources.json", ROOT / "requirements-pilot.lock.txt"]
    return {"manifest_sha256": sha256(manifest_path), "countries_sha256": sha256(countries_path),
        "raster_sha256": {path.name: sha256(path) for path in raster_paths},
        "code_sha256": {str(path.relative_to(ROOT)): sha256(path) for path in paths},
        "runtime": {"python": platform.python_version(), "numpy": np.__version__,
            "pyarrow": pa.__version__, "shapely": shapely.__version__, "GEOS": shapely.geos_version_string,
            "rasterio": rasterio.__version__, "GDAL": rasterio.__gdal_version__},
        "point_rule": "Planar Shapely point_on_surface in WGS84; building only; source GERS uniqueness contract.",
        "global_cross_file_distinct_strategy": "full_uuid128_exact_sort" if exact_id_audit else "upstream_source_contract_only"}


def check_remote_identity(entry):
    url = f"https://{BUCKET}.s3.us-west-2.amazonaws.com/" + entry["key"]
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as response:
        if int(response.headers["Content-Length"]) != entry["bytes"] or response.headers["ETag"].strip('"') != entry["etag"]:
            raise ValueError("Remote object differs from pinned inventory: " + entry["key"])


def save_partition(path, metadata, cells, countries):
    temporary = path.with_suffix(".npz.tmp")
    with temporary.open("wb") as output:
        np.savez_compressed(output, metadata=np.array(json.dumps(metadata, allow_nan=False)),
            cells=cells, countries=countries)
        output.flush()
        os.fsync(output.fileno())
    temporary.replace(path)


def load_partition(path, identity_sha256):
    with np.load(path, allow_pickle=False) as data:
        metadata = json.loads(str(data["metadata"]))
        if metadata["identity_sha256"] != identity_sha256:
            raise ValueError("Partition belongs to different inputs/code: " + str(path))
        cells, countries = data["cells"].copy(), data["countries"].copy()
    if int(cells.sum()) != metadata["retained_points"] or int(countries.sum()) != metadata["retained_points"]:
        raise ValueError("Partition accounting mismatch.")
    if metadata["processed_rows"] != metadata["retained_points"] + sum(metadata["exclusions"].values()):
        raise ValueError("Partition exclusion ledger mismatch.")
    return metadata, cells, countries


def process_partition(entry, output, identity_sha256, grid, country_index, s3, batch_size, checkpoint_groups, raster_paths=None, id_directory=None):
    id_started = time.monotonic()
    check_remote_identity(entry)
    path = BUCKET + "/" + entry["key"]
    source = pq.ParquetFile(path, filesystem=s3, pre_buffer=True)
    validate_geoparquet_schema(source.schema_arrow)
    if source.metadata.num_rows != entry["rows"] or source.num_row_groups != entry["row_groups"]:
        raise ValueError("Parquet structure differs from pinned manifest.")
    if output.exists():
        state, cells, countries = load_partition(output, identity_sha256)
        if id_directory is not None:
            captured = state.get("uuid128_capture")
            if not captured or sha256(id_directory / captured["name"]) != captured["sha256"]:
                raise ValueError("Captured UUID part missing or changed; restore the pinned part before resuming.")
        if state["complete"]:
            return
    else:
        # Full-shard ID check is bounded to one ~5 million-row source shard.
        # It does not constitute a cross-shard DISTINCT audit.
        ids = source.read(columns=["id"], use_threads=False)["id"]
        if ids.null_count or pc.any(pc.equal(ids, "")).as_py():
            raise ValueError("Missing source building ID; explicit source review required.")
        distinct = pc.count_distinct(ids).as_py()
        if distinct != len(ids):
            raise ValueError("Duplicate IDs in source shard; do not count duplicate buildings.")
        captured = save_uuid_bytes(ids, id_directory / (Path(entry["key"]).name + ".uuid128")) if id_directory is not None else None
        del ids
        pa.default_memory_pool().release_unused()
        cells = np.zeros((GLOBAL_ROWS, GLOBAL_COLUMNS), np.int64)
        countries = np.zeros((len(country_index.codes), len(CLASSES)), np.int64)
        state = {"identity_sha256": identity_sha256, "key": entry["key"], "expected_rows": entry["rows"],
            "shard_id_check": {"rows": entry["rows"], "distinct_ids": distinct, "scope": "within shard"},
            "processed_rows": 0, "retained_points": 0, "exclusions": {}, "next_row_group": 0,
            "complete": False, "elapsed_seconds": 0.0,
            "id_check_seconds": time.monotonic() - id_started,
            "uuid128_capture": captured,
            "independent_computational_sample_points": 0, "country_cache_sample_points": 0}
    started = time.monotonic()
    initial_elapsed = state["elapsed_seconds"]
    for group in range(state["next_row_group"], source.num_row_groups):
        for batch_number, batch in enumerate(source.iter_batches(batch_size=batch_size, row_groups=[group], columns=["geometry"], use_threads=False)):
            _, points, longitude, latitude, excluded = representative_points(batch.column(0).to_numpy(zero_copy_only=False))
            row, col, labels = grid.lookup(longitude, latitude)
            np.add.at(cells, (row, col), 1)
            assignments = country_index.assign(points, longitude, latitude)
            if len(points) and batch_number == 0 and group % 32 == 0:
                indices = np.linspace(0, len(points) - 1, min(32, len(points)), dtype=int)
                direct = np.full(len(indices), len(country_index.codes) - 2, np.int16)
                matches = np.zeros(len(indices), np.int16)
                for country, geometry in enumerate(country_index.geometries):
                    covered = shapely.covers(geometry, points[indices])
                    matches += covered
                    direct[covered] = country
                direct[matches > 1] = len(country_index.codes) - 1
                if not np.array_equal(direct, assignments[indices]):
                    raise ValueError("Country acceleration grid disagrees with direct territorial point queries.")
                state["country_cache_sample_points"] += len(indices)
                if raster_paths:
                    checked = replay(longitude[indices], latitude[indices],
                        grid.raw_values(row[indices], col[indices]),
                        [CLASSES[value] for value in labels[indices]], raster_paths)
                    if checked["raw_value_disagreements"] or checked["class_disagreements"]:
                        raise ValueError("Pillow/scalar native raster replay disagrees.")
                    state["independent_computational_sample_points"] += len(indices)
            np.add.at(countries, (assignments, labels), 1)
            state["processed_rows"] += batch.num_rows
            state["retained_points"] += len(points)
            state["exclusions"] = dict(Counter(state["exclusions"]) + Counter(excluded))
        state["next_row_group"] = group + 1
        state["complete"] = group + 1 == source.num_row_groups
        state["elapsed_seconds"] = initial_elapsed + time.monotonic() - started
        state["peak_rss_bytes"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024))
        if state["complete"] or (group + 1) % checkpoint_groups == 0:
            if state["complete"] and state["processed_rows"] != entry["rows"]:
                raise ValueError("Shard rows do not reconcile with source manifest.")
            save_partition(output, state, cells, countries)
            print(json.dumps({"event": "checkpoint", "key": entry["key"].split("/")[-1],
                "rows": state["processed_rows"], "expected_rows": entry["rows"],
                "next_row_group": group + 1, "complete": state["complete"],
                "seconds": round(state["elapsed_seconds"], 2)}), flush=True)


def aggregate(output, manifest, identity_sha256, grid, country_index):
    total_cells = np.zeros((GLOBAL_ROWS, GLOBAL_COLUMNS), np.int64)
    total_countries = np.zeros((len(country_index.codes), len(CLASSES)), np.int64)
    completed, processed_rows, partial_rows, replayed_points, country_checked_points = [], 0, 0, 0, 0
    elapsed, peak_rss = 0.0, 0
    exclusions = Counter()
    for index, entry in enumerate(manifest["files"]):
        path = output / "partitions" / f"{index:05d}.npz"
        if not path.exists():
            continue
        metadata, cells, countries = load_partition(path, identity_sha256)
        # Live totals include safely committed partial shards, labelled partial.
        total_cells += cells
        total_countries += countries
        processed_rows += metadata["processed_rows"]
        replayed_points += metadata["independent_computational_sample_points"]
        country_checked_points += metadata["country_cache_sample_points"]
        elapsed += metadata.get("id_check_seconds", 0) + metadata.get("elapsed_seconds", 0)
        peak_rss = max(peak_rss, metadata.get("peak_rss_bytes", 0))
        exclusions.update(metadata["exclusions"])
        if metadata["complete"]:
            completed.append(index)
        else:
            partial_rows += metadata["processed_rows"]
    counts = np.bincount(grid.labels.ravel(), weights=total_cells.ravel(), minlength=len(CLASSES)).astype(np.int64)
    if not np.array_equal(counts, total_countries.sum(axis=0)):
        raise ValueError("Global country/cell class totals disagree.")
    retained = int(counts.sum())
    if processed_rows != retained + sum(exclusions.values()):
        raise ValueError("Global source-row accounting failed.")
    classified = retained - int(counts[-1])
    complete = len(completed) == len(manifest["files"])
    audit_path = output / "id_audit.json"
    audit = json.loads(audit_path.read_text()) if audit_path.exists() else None
    if audit and audit["identity_sha256"] != identity_sha256:
        raise ValueError("Global ID audit belongs to different source/code identity.")
    audit_status = audit["status"] if audit else "not_run"
    status = ("global_exact_id_exploratory_complete" if audit_status == "passed" else "global_source_contract_exploratory_complete") if complete else "partial_global_run"
    if audit_status == "failed":
        status = "global_distinct_audit_failed"
    summary = {"status": status,
        "complete": complete, "completed_shards": len(completed), "total_shards": len(manifest["files"]),
        "source_rows_expected": manifest["rows"], "source_rows_processed": processed_rows,
        "source_row_progress_percent": 100 * processed_rows / manifest["rows"],
        "safely_checkpointed_rows_in_partial_shards": partial_rows,
        "retained_mapped_building_points": retained, "classified_points": classified,
        "exclusions": dict(exclusions), "class_counts": {name: int(counts[i]) for i, name in enumerate(CLASSES)},
        "class_percent_of_classified": {name: 100 * int(counts[i]) / classified if classified else None for i, name in enumerate(CLASSES[:-1])},
        "class_percent_of_retained_inventory": {name: 100 * int(counts[i]) / retained if retained else None for i, name in enumerate(CLASSES)},
        "classification_coverage_percent": 100 * classified / retained if retained else None,
        "unknown_reasons": {str(reason): int(total_cells[grid.reasons == reason].sum()) for reason in np.unique(grid.reasons) if reason},
        "release": manifest["release"], "hazard_baseline": "1981-2016", "identity_sha256": identity_sha256,
        "country_assignment": country_index.metadata,
        "independent_computational_sample_points": replayed_points,
        "country_cache_sample_points": country_checked_points,
        "sum_partition_processing_seconds": elapsed, "peak_worker_rss_bytes": peak_rss,
        "estimated_remaining_seconds_at_observed_row_rate": elapsed * (manifest["rows"] - processed_rows) / processed_rows if processed_rows else None,
        "global_cross_file_distinct_audit": audit_status if audit else "not_run; relies on published source GERS uniqueness contract",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "limitations": ["Partial runs are not spatially representative global estimates.",
            "Global coverage of source rows does not independently verify unique IDs across files or physical fire risk.",
            "Mapped inventory is not a building census; coarse historical fire-weather exposure is not predicted burned area or damage.",
            "Unknown hazard support and ambiguous/unassigned countries remain explicit."]}
    write_json(output / "summary.json", summary)
    with (output / "country_counts.csv.tmp").open("w", newline="") as stream:
        fields = ["country_code", "mapped_points", "classified_points", *CLASSES,
            "classification_coverage_percent", *[name + "_percent_of_classified" for name in CLASSES[:-1]]]
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for code, country_counts in zip(country_index.codes, total_countries):
            n, unknown = int(country_counts.sum()), int(country_counts[-1])
            valid = n - unknown
            writer.writerow({"country_code": code, "mapped_points": n, "classified_points": valid,
                **{name: int(country_counts[i]) for i, name in enumerate(CLASSES)},
                "classification_coverage_percent": 100 * valid / n if n else "",
                **{name + "_percent_of_classified": 100 * int(country_counts[i]) / valid if valid else "" for i, name in enumerate(CLASSES[:-1])}})
    (output / "country_counts.csv.tmp").replace(output / "country_counts.csv")
    temporary = output / "counts.npz.tmp"
    with temporary.open("wb") as stream:
        np.savez_compressed(stream, cells=total_cells, countries=total_countries,
            country_codes=np.array(country_index.codes), hazard_classes=grid.labels)
    temporary.replace(output / "counts.npz")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "data/source/global/building_manifest.json")
    parser.add_argument("--countries", type=Path, default=ROOT / "data/source/global/country_territories.parquet")
    parser.add_argument("--output", type=Path, default=ROOT / "results/global")
    parser.add_argument("--batch-size", type=int, default=16384)
    parser.add_argument("--checkpoint-groups", type=int, default=8)
    parser.add_argument("--max-files", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--id-audit-directory", type=Path)
    parser.add_argument("--checkpoint-s3-prefix")
    parser.add_argument("--aggregate-only", action="store_true")
    args = parser.parse_args()
    if args.batch_size < 1 or args.checkpoint_groups < 1 or args.workers < 1 or (args.max_files is not None and args.max_files < 1):
        parser.error("Batch, checkpoint and file limits must be positive.")
    args.output.mkdir(parents=True, exist_ok=True)
    import fcntl
    lock_stream = (args.output / "run.lock").open("a")
    try:
        fcntl.flock(lock_stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise RuntimeError("Another worker owns this run directory.") from error
    (args.output / "partitions").mkdir(exist_ok=True)
    manifest = json.loads(args.manifest.read_text())
    expected_prefix = f"release/{manifest['release']}/theme=buildings/type=building/"
    if (not manifest["files"] or manifest["file_count"] != len(manifest["files"])
            or manifest["rows"] != sum(entry["rows"] for entry in manifest["files"])
            or len({entry["key"] for entry in manifest["files"]}) != len(manifest["files"])
            or any(not entry["key"].startswith(expected_prefix) for entry in manifest["files"])):
        raise ValueError("Incomplete or inconsistent global building manifest.")
    source_config = json.loads((ROOT / "config/sources.json").read_text())
    if manifest["release"] != source_config["overture"]["release"]:
        raise ValueError("Global source release differs from the declared indicator source.")
    paths = ordered_raster_paths(ROOT, source_config)
    pilot_lock = json.loads((ROOT / "config/input_lock.json").read_text())
    locked = {entry["path"]: entry["sha256"] for entry in pilot_lock["files"]}
    for path in paths:
        if sha256(path) != locked[str(path.relative_to(ROOT))]:
            raise ValueError("Hazard bytes differ from reviewed Singapore inputs.")
    country_receipt = json.loads(args.countries.with_name("country_snapshot.json").read_text())
    if country_receipt["release"] != manifest["release"] or sha256(args.countries) != country_receipt["sha256"]:
        raise ValueError("Country snapshot does not match pinned receipt/release.")
    identity = execution_identity(args.manifest, args.countries, paths, args.id_audit_directory is not None)
    identity_hash = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    identity_path = args.output / "identity.json"
    if identity_path.exists() and json.loads(identity_path.read_text()) != identity:
        raise ValueError("Run directory belongs to different inputs or code; use a new output directory.")
    write_json(identity_path, identity)
    grid = HazardGrid(paths)
    print(json.dumps({"event": "country_index_start", "pid": os.getpid()}), flush=True)
    country_index = CountryIndex(args.countries)
    print(json.dumps({"event": "country_index_ready", **country_index.metadata}), flush=True)
    if args.aggregate_only:
        print(json.dumps(aggregate(args.output, manifest, identity_hash, grid, country_index)), flush=True)
        return
    s3 = filesystem()
    if args.id_audit_directory:
        args.id_audit_directory.mkdir(parents=True, exist_ok=True)
    def upload(path, relative):
        if args.checkpoint_s3_prefix:
            subprocess.run(["aws", "s3", "cp", str(path), args.checkpoint_s3_prefix.rstrip("/") + "/" + relative, "--only-show-errors"], check=True)
    def execute_one(index):
        entry = manifest["files"][index]
        path = args.output / "partitions" / f"{index:05d}.npz"
        for attempt in range(3):
            try:
                process_partition(entry, path, identity_hash, grid, country_index, s3, args.batch_size, args.checkpoint_groups, paths, args.id_audit_directory)
                if args.id_audit_directory:
                    state = load_partition(path, identity_hash)[0]
                    upload(args.id_audit_directory / state["uuid128_capture"]["name"], "uuid128/" + state["uuid128_capture"]["name"])
                upload(path, "partitions/" + path.name)
                return index
            except (OSError, TimeoutError) as error:
                if attempt == 2:
                    raise
                print(json.dumps({"event": "retry", "shard": index, "attempt": attempt + 1, "error": str(error)}), flush=True)
                time.sleep(2 ** attempt)
    pending = []
    for index, entry in enumerate(manifest["files"]):
        path = args.output / "partitions" / f"{index:05d}.npz"
        if path.exists() and load_partition(path, identity_hash)[0]["complete"]:
            continue
        pending.append(index)
    if args.max_files:
        pending = pending[:args.max_files]
    write_json(args.output / "execution.json", {"pid": os.getpid(), "state": "running", "workers": args.workers,
        "total_shards": len(manifest["files"]), "updated_at_utc": datetime.now(timezone.utc).isoformat()})
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(execute_one, index): index for index in pending}
        try:
            for future in as_completed(futures):
                index = future.result()
                if shutil.disk_usage(args.output).free < 3 * 2**30:
                    raise RuntimeError("Less than 3 GiB disk headroom; retained checkpoints are safe.")
                summary = aggregate(args.output, manifest, identity_hash, grid, country_index)
                for name in ["identity.json", "summary.json", "country_counts.csv", "counts.npz"]:
                    upload(args.output / name, name)
                print(json.dumps({"event": "shard_completed", "shard": index,
                    "completed_shards": summary["completed_shards"], "source_rows_processed": summary["source_rows_processed"]}), flush=True)
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    summary = aggregate(args.output, manifest, identity_hash, grid, country_index)
    if summary["complete"] and args.id_audit_directory:
        captured = [load_partition(args.output / "partitions" / f"{index:05d}.npz", identity_hash)[0]["uuid128_capture"]
            for index in range(len(manifest["files"]))]
        audit = audit_uuid_files(captured, args.id_audit_directory, manifest["rows"], identity_hash)
        write_json(args.output / "id_audit.json", audit)
        upload(args.output / "id_audit.json", "id_audit.json")
        summary = aggregate(args.output, manifest, identity_hash, grid, country_index)
        if audit["status"] != "passed":
            raise ValueError("Cross-shard duplicate building IDs detected; global count needs correction before release.")
    if summary["complete"]:
        from map_global import render
        render(args.output, args.countries)
    write_json(args.output / "execution.json", {"pid": os.getpid(),
        "state": "completed" if summary["complete"] else "bounded_run_stopped",
        "completed_shards": summary["completed_shards"], "total_shards": len(manifest["files"]),
        "updated_at_utc": datetime.now(timezone.utc).isoformat()})


if __name__ == "__main__":
    main()
