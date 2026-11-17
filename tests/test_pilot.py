"""Check material threshold, missingness and grid-edge behavior of the pilot."""

import importlib.util
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio
import pyarrow as pa
import pyarrow.parquet as pq
from rasterio.transform import from_origin

spec = importlib.util.spec_from_file_location("pilot", Path(__file__).parents[1] / "scripts/run_singapore.py")
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)
sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from write_pilot_report import render_report


@pytest.mark.parametrize("values,label,reason", [
    ([30, 30, 30], "medium", ""),
    ([30.01, 31, 32], "high", ""),
    ([10, 20, 25], "low", ""),
    ([10, 20.01, 25], "medium", ""),
    ([10, 12, 15], "very_low", ""),
    ([10, 12, 15.01], "low", ""),
    ([0, 0, 0], "unknown", "zero_support_ambiguous"),
    ([-1, 12, 15], "unknown", "negative_or_nodata"),
    ([10, 22, 21], "unknown", "return_level_inversion"),
    ([np.nan, 22, 25], "unknown", "nonfinite"),
])
def test_source_rules(values, label, reason):
    labels, reasons = pilot.classify([values])
    assert labels[0] == label
    assert reasons[0] == reason


def test_half_open_grid_edges_and_antimeridian(tmp_path):
    paths = []
    for rp in [2, 10, 30]:
        path = tmp_path / f"rp{rp}.tif"
        with rasterio.open(path, "w", driver="GTiff", height=2, width=720, count=1,
                           dtype="float32", crs="EPSG:4326", transform=from_origin(-180.3125, 1, 0.5, 0.5)) as dst:
            dst.write(np.full((2, 720), 10 + rp / 10, dtype="float32"), 1)
        paths.append(path)
    _, labels, reasons, rows, cols = pilot.sample([179.9, -180.1, 0, 0], [1, 1, 0, 1.00001], paths)
    assert cols[0] == cols[1] == 0
    assert rows[0] == rows[1] == 0
    assert labels.tolist() == ["very_low", "very_low", "unknown", "unknown"]
    assert reasons.tolist()[2:] == ["outside_extent", "outside_extent"]


def test_unknown_denominator_and_bounds():
    result = pilot.summarize(np.array(["high", "medium", "unknown", "unknown"]))
    assert result["classification_coverage_percent"] == 50
    assert result["class_percent_of_classified"]["high"] == 50
    assert result["high_classification_bounds_percent"] == [25, 75]
    assert pilot.summarize(np.array(["unknown"]))["class_percent_of_classified"]["high"] is None


def make_grid(tmp_path, array, nodata=None):
    paths = []
    for rp in [2, 10, 30]:
        path = tmp_path / f"rp{rp}.tif"
        with rasterio.open(path, "w", driver="GTiff", height=array.shape[0], width=array.shape[1], count=1,
                           dtype="float32", crs="EPSG:4326", transform=from_origin(0, 2, 1, 1), nodata=nodata) as dst:
            dst.write(array.astype("float32"), 1)
        paths.append(path)
    return paths


def test_positive_declared_nodata_is_unknown_in_both_readers(tmp_path):
    paths = make_grid(tmp_path, np.array([[99, 10], [10, 10]]), nodata=99)
    values, labels, reasons, _, _ = pilot.sample([0.5], [1.5], paths)
    assert labels[0] == "unknown" and reasons[0] == "declared_nodata"
    result = pilot.replay([0.5], [1.5], values, labels, paths)
    assert result["class_disagreements"] == 0


def test_footprint_intersection_excludes_boundary_touch(tmp_path):
    import shapely
    paths = make_grid(tmp_path, np.array([[10, 31], [10, 31]]))
    result = pilot.footprint_sensitivity([shapely.box(0.1, 0.1, 1, 0.9), shapely.box(0.9, 0.1, 1.1, 0.9)], paths)
    assert result["any_high_buildings"] == 1
    assert result["multiple_class_buildings"] == 1
    assert result["footprints_crossing_grid_lines"] == 1


def test_input_lock_rejects_modified_bytes(tmp_path):
    path = tmp_path / "snapshot"
    path.write_bytes(b"original")
    lock = {"files": [{"path": "snapshot", "bytes": 8, "sha256": hashlib.sha256(b"original").hexdigest()}]}
    pilot.check_input_lock(tmp_path, lock)
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        pilot.check_input_lock(tmp_path, lock)


def test_input_lock_cannot_omit_a_required_source(tmp_path):
    with pytest.raises(ValueError, match="exactly the required"):
        pilot.check_input_lock(tmp_path, {"files": []}, [tmp_path/"required"])


@pytest.mark.parametrize("crs,accepted", [("absent", True), (None, False), (4326, True), (3857, False)])
def test_geoparquet_crs_defaults_and_unknown(tmp_path, crs, accepted):
    from pyproj import CRS
    column = {"encoding": "WKB", "geometry_types": ["Polygon"]}
    if crs != "absent":
        column["crs"] = None if crs is None else CRS.from_epsg(crs).to_json_dict()
    table = pa.table({"geometry": pa.array([], type=pa.binary())}).replace_schema_metadata({b"geo": json.dumps({"version": "1.1.0", "primary_column": "geometry", "columns": {"geometry": column}}).encode()})
    path = tmp_path / "input.parquet"
    pq.write_table(table, path)
    if accepted:
        assert pilot.validate_geoparquet(path)["edges"] == "planar"
    else:
        with pytest.raises(ValueError, match="known WGS84"):
            pilot.validate_geoparquet(path)


def test_raster_order_comes_from_return_period_identity(tmp_path):
    layers = [{"return_period_years": rp, "path": str(rp)} for rp in [30, 2, 10]]
    assert [p.name for p in pilot.ordered_raster_paths(tmp_path, {"rasters": layers})] == ["2", "10", "30"]
    with pytest.raises(ValueError):
        pilot.ordered_raster_paths(tmp_path, {"rasters": [layers[0]]*3})


def test_report_uses_actual_high_unknown_bounds_and_recorded_tests():
    root = Path(__file__).parents[1]
    data = json.loads((root / "results/singapore_summary.json").read_text())
    data["summary"] = pilot.summarize(np.array(["high", "medium", "unknown", "unknown"]))
    text = render_report(data, {"tests": {"status": "passed", "passed": 37, "skipped": 2}})
    assert "| High | 1 | 50.0000% |" in text
    assert "[25.0000%, 75.0000%]" in text
    assert "37 tests with 2 skipped" in text
    assert "The high, very-low and unknown counts are zero" not in text
    data["summary"] = pilot.summarize(np.array(["unknown"]))
    assert "| High | 0 | unavailable |" in render_report(data)


def test_unknown_class_and_strict_json():
    with pytest.raises(ValueError, match="Unexpected hazard class"):
        pilot.summarize(np.array(["bogus"]))
    assert json.dumps(pilot.json_safe({"x": np.nan, "y": np.int64(2)}), allow_nan=False) == '{"x": null, "y": 2}'


def test_threshold_scenario_is_separate_from_primary_definition():
    raw = [[12, 21, 26]]
    assert pilot.classify(raw)[0][0] == "medium"
    assert pilot.classify(raw, thresholds=(30, 22, 15))[0][0] == "low"
    assert pilot.classify(raw)[0][0] == "medium"
    with pytest.raises(ValueError, match="thresholds"):
        pilot.classify(raw, thresholds=(15, 20, 30))


def test_acquisition_state_ignores_local_path_time_but_checks_source_scope():
    expected = {"last_release": "2026-10-21.0", "theme": "buildings", "type": "building", "backend": "geoparquet", "bbox": {"xmin": 103, "ymin": 0.8, "xmax": 105, "ymax": 1.8}}
    pilot.validate_download_state({**expected, "last_run": "different", "output": "/different/machine"}, expected)
    with pytest.raises(ValueError, match="type"):
        pilot.validate_download_state({**expected, "type": "building_part"}, expected)
