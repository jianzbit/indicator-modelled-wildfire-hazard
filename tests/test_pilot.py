"""Check material threshold, missingness and grid-edge behavior of the pilot."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

spec = importlib.util.spec_from_file_location("pilot", Path(__file__).parents[1] / "scripts/run_singapore.py")
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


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
