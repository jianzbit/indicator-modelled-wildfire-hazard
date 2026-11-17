"""Reconcile saved point, cell and summary outputs; retain actual test evidence."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pyarrow.parquet as pq
from run_singapore import ROOT, CLASSES, check_input_lock, sha256


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(root, pytest_report=None):
    lock = json.loads((root / "config/input_lock.json").read_text())
    report = json.loads((root / "results/singapore_summary.json").read_text())
    check_input_lock(root, lock, [root/item["path"] for item in report["inputs"]])
    table = pq.read_table(root / "results/singapore_points.parquet")
    labels, ids = table["hazard_class"].to_pylist(), table["id"].to_pylist()
    require(len(ids) == len(set(ids)) and all(ids), "Output IDs are missing or duplicated.")
    counts = Counter(labels)
    require(set(counts) <= set(CLASSES), "Output has unsupported classes.")
    s = report["summary"]
    require(s["mapped_buildings"] == len(ids), "Summary population differs from point output.")
    require(s["class_counts"] == {k: counts[k] for k in CLASSES}, "Class counts differ from output.")
    n, u = len(ids), counts["unknown"]
    require(s["classified_buildings"] + u == n, "N=V+U fails.")
    require(s["unknown_buildings"] == u, "Unknown count differs from output.")
    v = n-u
    for k in CLASSES[:-1]:
        expected = 100*counts[k]/v if v else None
        actual = s["class_percent_of_classified"][k]
        require(actual == expected, "Class percentage has the wrong denominator.")
    require(s["classification_coverage_percent"] == (100*v/n if n else None), "Coverage is inconsistent.")
    hm = counts["high"] + counts["medium"]
    require(s["high_or_medium_count"] == hm, "Combined count is inconsistent.")
    require(s["high_or_medium_percent_of_classified"] == (100*hm/v if v else None), "Combined share is inconsistent.")
    bounds = [100*counts["high"]/n, 100*(counts["high"]+u)/n] if n else None
    require(s["high_classification_bounds_percent"] == bounds, "Classification bounds are inconsistent.")
    require(sha256(root / report["point_output"]["path"]) == report["point_output"]["sha256"], "Point-output hash differs.")
    for item in report["inputs"]:
        require(sha256(root/item["path"]) == item["sha256"], "Input hash differs from result manifest.")
    grouped = Counter(zip(table["raster_row"].to_pylist(), table["raster_column"].to_pylist(), labels))
    with (root / "results/singapore_cells.csv").open() as stream:
        cells = list(csv.DictReader(stream))
    require(len(cells) == len(grouped), "Cell table has duplicate or missing rows.")
    for cell in cells:
        key = (int(cell["row"]), int(cell["column"]), cell["class"])
        require(grouped.get(key) == int(cell["mapped_buildings"]), "Cell counts differ from points.")
    require(sum(x["mapped_buildings"] for x in report["hazard_cells"]) == n, "JSON cell accounting fails.")
    point_rows, point_cols = np.asarray(table["raster_row"]), np.asarray(table["raster_column"])
    def number(value):
        return None if value is None or value == "" or not np.isfinite(float(value)) else float(value)
    for cell_table in [cells, report["hazard_cells"]]:
        keys = [(int(c["row"]), int(c["column"]), c["class"]) for c in cell_table]
        require(len(keys) == len(set(keys)) and set(keys) == set(grouped), "Cell table keys differ from points.")
        for cell, key in zip(cell_table, keys):
            require(int(cell["mapped_buildings"]) == grouped[key], "Cell count differs from points.")
            mask = (point_rows == key[0]) & (point_cols == key[1])
            for rp in [2, 10, 30]:
                expected = number(cell[f"fwi_rp{rp}"])
                require(all(number(x) == expected for x in table[f"fwi_rp{rp}"].to_numpy()[mask]), "Cell FWI values differ from points.")
    checks = report["independent_computational_replay"]
    require(checks["points_replayed"] == n and checks["raw_value_disagreements"] == checks["class_disagreements"] == 0,
            "Separate computational replay is incomplete or disagrees.")
    numeric = np.column_stack([table[f"fwi_rp{rp}"].to_numpy() for rp in [2, 10, 30]])
    known = np.asarray(labels) != "unknown"
    require((np.isfinite(numeric[known]) & (numeric[known] > 0)).all(), "Known classes have invalid FWI values.")
    require((np.diff(numeric[known], axis=1) >= 0).all(), "Known classes have inverted return levels.")
    reasons = table["unknown_reason"].to_pylist()
    require(all(bool(reason) == (label == "unknown") for label,reason in zip(labels,reasons)), "Unknown reasons are inconsistent.")
    tests = {"status": "not_run", "passed": 0}
    if pytest_report:
        tree = ET.parse(pytest_report).getroot()
        suites = [tree] if tree.tag == "testsuite" else tree.findall(".//testsuite")
        total, failed, errors, skipped = [sum(int(s.attrib.get(k, 0)) for s in suites) for k in ["tests", "failures", "errors", "skipped"]]
        require(total > 0 and failed == errors == 0, "Automated tests are absent or failed.")
        tests = {"status": "passed", "total": total, "passed": total-skipped, "skipped": skipped,
                 "junit_sha256": sha256(pytest_report), "scope": "Caller-executed tests; no independent Forge execution claimed."}
    outputs = ["results/singapore_summary.json", "results/singapore_cells.csv", "results/singapore_points.parquet"]
    code = (sorted(root.glob("scripts/*.py")) + sorted(root.glob("scripts/*.sh"))
            + sorted(root.glob("tests/*.py")) + sorted(root.glob("config/*.json"))
            + sorted(root.glob("requirements*.txt")))
    return {"status": "passed_computational_checks", "tests": tests, "mapped_buildings": n,
        "input_files_verified": len(lock["files"]), "input_lock_sha256": sha256(root/"config/input_lock.json"),
        "output_sha256": {p: sha256(root/p) for p in outputs},
        "code_sha256": {str(p.relative_to(root)): sha256(p) for p in code},
        "scientific_validation": "not_established", "forge_formal_commit_review": "unavailable_untracked_personal_repository",
        "bit_merge": "not_performed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pytest-report", type=Path)
    args = parser.parse_args()
    result = verify(ROOT, args.pytest_report)
    (ROOT/"review/computational_verification.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(json.dumps(result))
