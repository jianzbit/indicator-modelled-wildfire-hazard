"""Render the checked Singapore JSON result into a compact Markdown report."""

import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
r = json.loads((root / "results/singapore_summary.json").read_text())
s = r["summary"]
rows = []
for k in ["high", "medium", "low", "very_low"]:
    rows.append(f"| {k.replace('_', ' ').title()} | {s['class_counts'][k]:,} | {s['class_percent_of_classified'][k]:.4f}% |")
rows.append(f"| Unknown | {s['unknown_buildings']:,} | Not in classified denominator |")
cell_rows = [f"| {c['row']} / {c['column']} | {c['fwi_rp2']:.4f} | {c['fwi_rp10']:.4f} | {c['fwi_rp30']:.4f} | {c['class']} | {c['mapped_buildings']:,} |" for c in r['hazard_cells']]
b = r['boundary_sensitivity']
report = f"""# Singapore fire weather building exposure pilot

The pilot assigns a historical-climatology fire-weather class to **{s['mapped_buildings']:,} mapped Overture building points** inside the Singapore territorial boundary. **{s['class_counts']['medium']:,} points ({s['class_percent_of_classified']['medium']:.4f}%) are medium and {s['class_counts']['low']:,} ({s['class_percent_of_classified']['low']:.4f}%) are low.** The high, very-low and unknown counts are zero under the declared qualification policy. This is a weather-hazard screening proxy, not the probability of building damage or actual fire occurrence.

Forge indicator `p-2eb74b3f5bfa05e42eda` was explicitly adopted as a new research backlog item on 14 November 2026. This pilot supplies scoped computational evidence; independent scientific validation and a production release remain outstanding.

## Counts and denominator

| Fire-weather class | Mapped buildings | Share of classified buildings |
|---|---:|---:|
{chr(10).join(rows)}

N = {s['mapped_buildings']:,}, V = {s['classified_buildings']:,}, U = {s['unknown_buildings']:,}. Classification coverage is {s['classification_coverage_percent']:.2f}% of the selected mapped inventory. It is not a measurement of inventory completeness relative to all real buildings. The high-or-medium count is {s['high_or_medium_count']:,}. The [H/N,(H+U)/N] classification bound for the high class is [0%,0%] within this inventory; this does not imply absence of actual wildfire risk.

## Input and assignment

Overture Buildings and Divisions release `{r['release']}` are paired with the World Bank/CSIRO **1981-2016** fire-weather baseline. Reported upstream support is about 0.5 degrees latitude by 0.66 degrees longitude; delivered TIFF spacing is 0.5 by 0.5 degrees. The building release date is not a common imagery or construction date.

The pinned query box (103.0,0.8,105.0,1.8) strictly contains the entire selected Singapore territorial country feature `{r['boundary']['feature_id']}`. The regional query contains {r['query_rows']:,} rows and {r['query_unique_ids']:,} unique IDs. All have readable valid polygon geometry; there are no duplicates. A generated point-on-surface is assigned with a country-boundary covers test. {r['query_exclusion_ledger']['outside_singapore_territory']:,} regional points lie outside Singapore and are excluded. `building_part` was not queried.

All sampled FWI values are positive, finite and ordered by return period. The global source audit's ambiguous zero-support and inversion cases are absent from this selected inventory. After qualification, high means RP2>30; otherwise medium means RP10>20; otherwise low means RP30>15; otherwise very low. Threshold equality stays in the lower class.

## Contributing hazard cells

The {s['mapped_buildings']:,} points occupy only **{len(r['hazard_cells'])} delivered-grid pixels**. Their precise coordinates do not imply building-scale hazard measurement.

| Raster row / column | RP2 FWI | RP10 FWI | RP30 FWI | Class | Buildings |
|---|---:|---:|---:|---|---:|
{chr(10).join(cell_rows)}

## Computational checks and sensitivity

Twelve tests pass for threshold equality, unknown-value treatment, nonmonotonic return levels, grid edges, the offset antimeridian seam and unknown-denominator bounds. Every one of the {s['mapped_buildings']:,} points was replayed using Pillow raw TIFF reads with scalar index arithmetic versus Rasterio transforms and vector indexing. Raw-value disagreements: {r['independent_computational_replay']['raw_value_disagreements']}; class disagreements: {r['independent_computational_replay']['class_disagreements']}. The paths share source tags and generated points; this is computational agreement, not independent physical validation.

Centroid substitution changes {r['centroid_sensitivity_same_baseline_inventory']['class_changes']} classes in the same baseline inventory and puts {b['centroid_outside_territory']} centroids outside the territorial boundary. The source's land-clipped boundary retains {b['baseline_points_in_land_boundary']:,} points and excludes {b['baseline_points_outside_land_boundary']:,} territorial-baseline points. Its medium share is {b['land_boundary_summary']['class_percent_of_classified']['medium']:.4f}%. Land and territorial definitions are reporting alternatives; neither is independently validated here as a cadastral building frame. Footprint/cell intersection and geodesic perturbation sensitivities remain unexecuted.

## Evidence and reproduction

Exact input/output SHA-256 values, lineage counts, exclusions and qualifications are in [the JSON result](../results/singapore_summary.json); [the cell table](../results/singapore_cells.csv) is a compact independent accounting view. The per-point output `results/singapore_points.parquet` preserves ID, coordinates, three FWI values, class, unknown reason, pixel indices and full source records and is included in the private personal repository. Raw regional extracts remain local and are excluded from Git.

Use the commands in [README](../README.md). Source attribution is in [DATA_ATTRIBUTION](../DATA_ATTRIBUTION.md). Source code and results are retained locally and in the owner's [personal private staging repository](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). Forge retains registration and routing. Its commit consultation returned that the personal repository is outside the tracked registry; no Forge challenge or review approval was issued. The initially provisioned BIT repository has no code commits; its first result issue was withdrawn and closed after the user redirected the work. Review and formal consultation of the actual future BIT tree must precede BIT integration. No merge permission or scientific validation is inferred from this pilot.

The old climatology, coarse and partly resampled support, source inventory omissions, reporting-boundary choices and exclusion of fuel, ignition, topography and building vulnerability limit interpretation. Singapore is one coastal pilot, not a global validation sample or a basis for an independently verified loss estimate.
"""
(root / "docs/SINGAPORE_PILOT.md").write_text(report)
print(root / "docs/SINGAPORE_PILOT.md")
