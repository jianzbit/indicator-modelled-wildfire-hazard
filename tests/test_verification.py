"""Regression tests for saved-output reconciliation, independent of real data."""

import csv
import json
from pathlib import Path
import sys

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from run_singapore import sha256, summarize
from verify_pilot import verify


@pytest.fixture
def saved_pilot(tmp_path):
    (tmp_path/"config").mkdir()
    (tmp_path/"results").mkdir()
    (tmp_path/"config/input_lock.json").write_text('{"files": []}')
    rows = [dict(row=0, column=0, fwi_rp2=12., fwi_rp10=21., fwi_rp30=26., **{"class":"medium"}, mapped_buildings=1),
            dict(row=0, column=1, fwi_rp2=12., fwi_rp10=19., fwi_rp30=26., **{"class":"low"}, mapped_buildings=1)]
    with (tmp_path/"results/singapore_cells.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader(); writer.writerows(rows)
    points = pa.table({"id":["a","b"], "raster_row":[0,0], "raster_column":[0,1], "hazard_class":["medium","low"],
        "unknown_reason":["",""], "fwi_rp2":[12.,12.], "fwi_rp10":[21.,19.], "fwi_rp30":[26.,26.]})
    path = tmp_path/"results/singapore_points.parquet"
    pq.write_table(points,path)
    report = {"summary":summarize(["medium","low"]), "hazard_cells":rows, "inputs":[],
              "point_output":{"path":"results/singapore_points.parquet", "sha256":sha256(path)},
              "independent_computational_replay":{"points_replayed":2,"raw_value_disagreements":0,"class_disagreements":0}}
    (tmp_path/"results/singapore_summary.json").write_text(json.dumps(report))
    return tmp_path


def test_saved_output_reconciliation(saved_pilot):
    assert verify(saved_pilot)["mapped_buildings"] == 2


def test_verification_detects_incorrect_saved_denominator(saved_pilot):
    path = saved_pilot/"results/singapore_summary.json"
    report = json.loads(path.read_text())
    report["summary"]["class_percent_of_classified"]["medium"] = 100
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="denominator"):
        verify(saved_pilot)


def test_verification_detects_cell_value_corruption(saved_pilot):
    path = saved_pilot/"results/singapore_cells.csv"
    path.write_text(path.read_text().replace("21.0", "22.0"))
    with pytest.raises(ValueError, match="Cell FWI"):
        verify(saved_pilot)
