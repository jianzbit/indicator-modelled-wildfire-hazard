"""Compare RP2/RP10/RP30 at identical numerical FWI cutoffs on one cohort."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from run_singapore import ROOT, sha256
from fwi_threshold import threshold_labels, threshold_summary
from map_singapore import main as render_map


def main(map_threshold=20, table_thresholds=(15,20,30)):
    verified = json.loads((ROOT/"review/computational_verification.json").read_text())
    for path, expected in verified["output_sha256"].items():
        if sha256(ROOT/path) != expected:
            raise ValueError("Comparison input differs from audited output: "+path)
    table = pq.read_table(ROOT/"results/singapore_points.parquet")
    raw = np.column_stack([table[f"fwi_rp{rp}"].to_numpy() for rp in [2,10,30]])
    common_valid = (np.asarray(table["hazard_class"].to_pylist()) != "unknown")
    common_valid &= np.isfinite(raw).all(axis=1) & (raw > 0).all(axis=1) & (np.diff(raw,axis=1)>=0).all(axis=1)
    thresholds = sorted(set([*table_thresholds, map_threshold]))
    rows = []
    for threshold in thresholds:
        for index, rp in enumerate([2,10,30]):
            result = threshold_summary(threshold_labels(raw[:,index], common_valid, threshold))
            row = {"return_period_years":rp,"fwi_threshold_strictly_greater_than":threshold,
                "mapped_buildings":result["mapped_buildings"],"common_valid_buildings":result["common_valid_buildings"],
                "above_threshold_count":result["above_threshold_count"],"at_or_below_threshold_count":result["at_or_below_threshold_count"],
                "unknown_buildings":result["unknown_buildings"],"above_percent_of_common_valid":result["above_percent_of_common_valid"],
                "above_percent_of_mapped_inventory":result["above_percent_of_mapped_inventory"],
                "sampled_fwi_min":float(raw[common_valid,index].min()) if common_valid.any() else None,
                "sampled_fwi_max":float(raw[common_valid,index].max()) if common_valid.any() else None}
            rows.append(row)
        series = [row["above_threshold_count"] for row in rows if row["fwi_threshold_strictly_greater_than"]==threshold]
        if series != sorted(series):
            raise ValueError("Fixed-cohort exceedance counts must be nested with increasing return level.")
    figures = []
    for rp in [2,10,30]:
        figure = render_map(return_period=rp,threshold=map_threshold)
        expected = next(row for row in rows if row["return_period_years"]==rp and row["fwi_threshold_strictly_greater_than"]==map_threshold)
        if figure["comparison"]["above_threshold_count"] != expected["above_threshold_count"]:
            raise ValueError("Plotted count differs from comparison table.")
        figures.append(figure)
    summary = {"analysis":"fixed_numerical_threshold_return_period_comparison", "map_threshold":map_threshold,
        "threshold_provenance":"Analyst-selected common comparison cutoff; not an official uniform hazard-class threshold across return periods.",
        "source_integrated_scheme_reference":{"high":{"rp_years":2,"fwi_gt":30},"medium":{"rp_years":10,"fwi_gt":20},"low":{"rp_years":30,"fwi_gt":15}},
        "population":"Same audited Singapore mapped building-point IDs and common qualified source cohort in every panel.",
        "mapped_buildings":len(raw),"common_valid_buildings":int(common_valid.sum()),"rows":rows,
        "point_sha256":sha256(ROOT/"results/singapore_points.parquet"),"script_sha256":sha256(Path(__file__)),
        "figures":figures,"scientific_scope":"Weather-index exceedance on a historical baseline, not fire occurrence, ignition or building-damage probability; no local calibration or BIT merge claimed."}
    (ROOT/"results/singapore_return_period_comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    with (ROOT/"results/singapore_return_period_comparison.csv").open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader(); writer.writerows(rows)
    def data_rows(threshold):
        def pct(value):
            return "unavailable" if value is None else f"{value:.4f}%"
        return "\n".join(f"| {r['return_period_years']} years | {r['above_threshold_count']:,} | {pct(r['above_percent_of_common_valid'])} | {pct(r['above_percent_of_mapped_inventory'])} | {r['unknown_buildings']:,} |" for r in rows if r['fwi_threshold_strictly_greater_than']==threshold)
    report=f"""# Singapore maps by return period at a common FWI threshold

The three separate maps use the **same numerical threshold, FWI > {map_threshold:g}**, the same {len(raw):,} mapped building IDs, the same native grid, projection, extents and point colors. Orange means above that cutoff; blue means at or below it on qualified support. Unknown is separate. **This common cutoff is an analyst comparison setting, not an official uniform risk class.** The original source-integrated hazard indicator and its primary result are unchanged.

## What FWI means

FWI is a dimensionless numerical rating of potential fire intensity under reference fuel conditions, derived from weather and fuel-moisture proxies. A value of 21 is an index value, not 21%, 21 degrees, a burned area or a damage estimate. A 10-year return level near 21 describes the modelled annual-maximum fire-weather distribution; it does not mean a building burns every ten years. The historical climate model and stationarity assumptions limit a current interpretation. Local fire-environment calibration is needed to interpret practical consequences.

[Natural Resources Canada fire-weather explanation](https://natural-resources.canada.ca/forests-forestry/wildland-fires/fire-weather) and [NASA GFWED interpretation and calibration](https://data.giss.nasa.gov/impacts/gfwed/) provide source context. The [CSIRO technical report](https://datacatalogfiles.worldbank.org/ddh-published/0066912/DR0095597/THhazardclass_Wildfire_CSIRO.pdf), Table 3 on printed page 15, instead combines different conditions: RP2 FWI>30 for high, otherwise RP10 FWI>20 for medium, otherwise RP30 FWI>15 for low. A shared >20 comparison must not be labelled that combined classification.

## Common-threshold building counts

The common qualified cohort is {int(common_valid.sum()):,} of {len(raw):,} mapped points. Shares use that cohort; the mapped-inventory shares are supplied separately, so unavailable source support cannot silently change denominators. Common qualification follows the reviewed finite, positive, non-NoData, ordered-return-level policy. Mapping completeness relative to actual stock remains unknown.

| Return period | Points above FWI {map_threshold:g} | Share of common qualified cohort | Share of mapped inventory | Unknown |
|---|---:|---:|---:|---:|
{data_rows(map_threshold)}

"""
    for rp in [2,10,30]:
        basename=f"singapore_fwi_rp{rp}_gt{map_threshold:g}"
        report+=f"\n## {rp}-year return period\n\n![Singapore RP{rp} fixed-threshold map](../results/{basename}.png)\n\n[SVG](../results/{basename}.svg)\n"
    report+="\n## Other common cutoffs\n\nThese alternative definitions are supplied to show cutoff sensitivity, not confidence intervals or local risk calibration. Every return period uses the same cutoff within each table.\n"
    for threshold in thresholds:
        if threshold == map_threshold:
            continue
        report+=f"\n### FWI > {threshold:g}\n\n| Return period | Above threshold | Share of common cohort | Share of mapped inventory | Unknown |\n|---|---:|---:|---:|---:|\n{data_rows(threshold)}\n"
    report+="\n## Reproduction and evidence\n\nRun `python scripts/compare_return_periods.py --map-threshold 20` with the pinned environment and retained audited inputs. The JSON/CSV in `results/singapore_return_period_comparison.*` contain all cutoffs, FWI ranges and source fingerprints. Each figure is generated independently from the source sampler and checked against the comparison table. All audited points are retained, with the three eastern points included in every context panel. No input inventory, original integrated indicator or BIT repository is changed.\n"
    (ROOT/"docs/RETURN_PERIOD_COMPARISON.md").write_text(report)
    print(json.dumps({"comparison_rows":rows,"map_threshold":map_threshold}))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-threshold",type=float,default=20)
    args=parser.parse_args()
    main(args.map_threshold)
