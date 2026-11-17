"""Global streaming must preserve classes, accounting and checkpoint identity."""

import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from run_global import (CountryIndex, HazardGrid, aggregate, load_partition,
    representative_points, save_partition)
from run_singapore import CLASSES, ordered_raster_paths, sample, sha256


@pytest.fixture
def hazard():
    config = json.loads((ROOT / "config/sources.json").read_text())
    return HazardGrid(ordered_raster_paths(ROOT, config))


def test_global_native_grid_matches_pilot_at_seam_edges_and_singapore(hazard):
    paths = ordered_raster_paths(ROOT, json.loads((ROOT / "config/sources.json").read_text()))
    longitude = np.array([179.9, -179.99, 103.8, 104.406, 0, 0, 180, -180])
    latitude = np.array([1, 1, 1.35, 1.33, 90, -90, -58.25, 75.25])
    _, expected, _, _, _ = sample(longitude, latitude, paths)
    _, _, actual = hazard.lookup(longitude, latitude)
    assert [CLASSES[value] for value in actual] == expected.tolist()
    with pytest.raises(ValueError, match="geographic"):
        hazard.lookup([-180.1], [0])


def test_unusable_geometries_are_accounted_without_repair():
    polygon = shapely.box(0, 0, 1, 1)
    invalid = shapely.Polygon([(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)])
    wrapped = shapely.box(-179, 0, 179, 1)
    wkb = [shapely.to_wkb(value) for value in [polygon, invalid, wrapped, shapely.Point(0, 0), shapely.box(200, 0, 201, 1)]]
    wkb += [b"bad"]
    indices, points, longitude, latitude, excluded = representative_points(wkb)
    assert indices.tolist() == [0]
    assert len(points) == 1
    assert excluded == {"unreadable_geometry": 1, "invalid_or_nonpolygon_geometry": 2,
        "antimeridian_footprint_requires_review": 1, "nongeographic_point": 1}
    assert 1 + sum(excluded.values()) == len(wkb)


def country_file(tmp_path):
    geometries = [shapely.box(0, 0, 2, 2), shapely.box(1, 0, 3, 2)]
    geo = {"version": "1.1.0", "primary_column": "geometry",
        "columns": {"geometry": {"encoding": "WKB", "geometry_types": ["Polygon"]}}}
    table = pa.table({"id": ["a", "b"], "country": ["AA", "BB"],
        "geometry": shapely.to_wkb(geometries)}).replace_schema_metadata({b"geo": json.dumps(geo).encode()})
    path = tmp_path / "countries.parquet"
    pq.write_table(table, path)
    return path


def test_country_assignment_preserves_overlap_and_unassigned(tmp_path):
    index = CountryIndex(country_file(tmp_path))
    longitude = np.array([0.25, 1.5, 2.5, 10, 1.0])
    latitude = np.ones(len(longitude))
    actual = index.assign(shapely.points(longitude, latitude), longitude, latitude)
    assert [index.codes[value] for value in actual] == ["AA", "__ambiguous__", "BB", "__unassigned__", "__ambiguous__"]


def test_checkpoint_identity_accounting_and_idempotent_aggregation(tmp_path, hazard):
    class Countries:
        codes = ["AA", "__unassigned__", "__ambiguous__"]
        metadata = {}
    index = Countries()
    (tmp_path / "partitions").mkdir()
    cells = np.zeros(hazard.labels.shape, dtype=np.int64)
    cells[177, 568] = 7
    countries = np.zeros((3, 5), dtype=np.int64)
    countries[0, hazard.labels[177, 568]] = 7
    state = {"identity_sha256": "identity", "retained_points": 7, "processed_rows": 8,
        "independent_computational_sample_points": 0, "country_cache_sample_points": 0,
        "exclusions": {"bad_geometry": 1}, "complete": True}
    path = tmp_path / "partitions/00000.npz"
    save_partition(path, state, cells, countries)
    manifest = {"files": [{"rows": 8}, {"rows": 9}], "rows": 17, "release": "test"}
    first = aggregate(tmp_path, manifest, "identity", hazard, index)
    second = aggregate(tmp_path, manifest, "identity", hazard, index)
    assert first["class_counts"] == second["class_counts"]
    assert first["source_rows_processed"] == 8
    assert first["completed_shards"] == 1 and not first["complete"]
    assert first["class_counts"]["medium"] == 7
    assert first["global_cross_file_distinct_audit"].startswith("not_run")
    with pytest.raises(ValueError, match="different inputs/code"):
        load_partition(path, "changed")
    countries[0, 0] += 1
    save_partition(path, state, cells, countries)
    with pytest.raises(ValueError, match="accounting"):
        load_partition(path, "identity")


@pytest.mark.parametrize("duplicate", [False, True])
def test_streaming_resume_counts_each_source_row_once_and_rejects_duplicate_ids(tmp_path, monkeypatch, hazard, duplicate):
    import pyarrow.fs as fs
    import run_global as global_runner
    countries = CountryIndex(country_file(tmp_path))
    source_directory = tmp_path / "bucket"
    source_directory.mkdir()
    geometry = shapely.to_wkb(shapely.box(0.1, 0.1, 0.2, 0.2))
    table = pa.table({"id": ["same"] * 6 if duplicate else [f"id{i}" for i in range(6)],
        "geometry": [geometry] * 6})
    geo = {"version": "1.1.0", "primary_column": "geometry",
        "columns": {"geometry": {"encoding": "WKB", "geometry_types": ["Polygon"]}}}
    table = table.replace_schema_metadata({b"geo": json.dumps(geo).encode()})
    pq.write_table(table, source_directory / "source.parquet", row_group_size=3)
    monkeypatch.setattr(global_runner, "BUCKET", str(source_directory))
    monkeypatch.setattr(global_runner, "check_remote_identity", lambda entry: None)
    entry = {"key": "source.parquet", "rows": 6, "row_groups": 2}
    output = tmp_path / "checkpoint.npz"
    if duplicate:
        with pytest.raises(ValueError, match="Duplicate IDs"):
            global_runner.process_partition(entry, output, "test", hazard, countries, fs.LocalFileSystem(), 2, 1)
        assert not output.exists()
        return
    original = global_runner.save_partition
    def interrupted(*args):
        original(*args)
        raise OSError("simulated interruption after atomic checkpoint")
    monkeypatch.setattr(global_runner, "save_partition", interrupted)
    with pytest.raises(OSError, match="simulated"):
        global_runner.process_partition(entry, output, "test", hazard, countries, fs.LocalFileSystem(), 2, 1)
    assert load_partition(output, "test")[0]["processed_rows"] == 3
    monkeypatch.setattr(global_runner, "save_partition", original)
    global_runner.process_partition(entry, output, "test", hazard, countries, fs.LocalFileSystem(), 2, 1)
    state, cells, country_counts = load_partition(output, "test")
    assert state["complete"] and state["processed_rows"] == 6
    assert int(cells.sum()) == int(country_counts.sum()) == 6
    global_runner.process_partition(entry, output, "test", hazard, countries, fs.LocalFileSystem(), 2, 1)
    assert load_partition(output, "test")[0]["processed_rows"] == 6


def test_streamed_real_singapore_matches_reviewed_point_ids_and_classes(hazard):
    source = ROOT / "data/source/singapore-region-buildings.parquet"
    if not source.exists():
        pytest.skip("Retained Singapore source extract is needed for real-data regression.")
    report = json.loads((ROOT / "results/singapore_summary.json").read_text())
    expected_source = next(value for value in report["inputs"] if value["path"] == str(source.relative_to(ROOT)))
    assert sha256(source) == expected_source["sha256"]
    boundary = pq.read_table(ROOT / "data/source/singapore-region-division-areas.parquet", columns=["id", "geometry"]).to_pylist()
    country = shapely.from_wkb(next(value["geometry"] for value in boundary if value["id"] == report["boundary"]["feature_id"]))
    shapely.prepare(country)
    expected = pq.read_table(ROOT / "results/singapore_points.parquet", columns=["id", "hazard_class"])
    expected = dict(zip(expected["id"].to_pylist(), expected["hazard_class"].to_pylist()))
    actual = {}
    for batch in pq.ParquetFile(source).iter_batches(batch_size=16384, columns=["id", "geometry"]):
        retained, points, longitude, latitude, excluded = representative_points(batch.column(1).to_numpy(zero_copy_only=False))
        assert sum(excluded.values()) == 0
        keep = shapely.covers(country, points)
        _, _, labels = hazard.lookup(longitude[keep], latitude[keep])
        ids = batch.column(0).to_numpy(zero_copy_only=False)[retained][keep]
        actual.update(zip(ids, [CLASSES[value] for value in labels]))
    assert actual == expected
