"""Render reviewed results without fixed numerical or test-pass claims."""

import json
from pathlib import Path
from run_singapore import ROOT, CLASSES, sha256


def pct(value):
    return "unavailable" if value is None else f"{value:.4f}%"


def render_report(r, verification=None):
    s, b = r['summary'], r['boundary_sensitivity']
    rows = [f"| {k.replace('_',' ').title()} | {s['class_counts'][k]:,} | {pct(s['class_percent_of_classified'][k])} |" for k in CLASSES[:-1]]
    rows.append(f"| Unknown | {s['unknown_buildings']:,} | Outside classified denominator |")
    bounds = s['high_classification_bounds_percent']
    bounds_text = 'unavailable' if bounds is None else f"[{pct(bounds[0])}, {pct(bounds[1])}]"
    cell_rows = [f"| {c['row']} / {c['column']} | {c['fwi_rp2']} | {c['fwi_rp10']} | {c['fwi_rp30']} | {c['class']} | {c['mapped_buildings']:,} |" for c in r['hazard_cells']]
    ledger = r['query_exclusion_ledger']
    tests = (verification or {}).get('tests', {})
    test_text = f"The recorded run passed {tests['passed']} tests with {tests.get('skipped',0)} skipped." if tests.get('status') == 'passed' else 'No successful automated-test run is supplied with this report.'
    replay = r['independent_computational_replay']
    position = r.get('position_sensitivity', {})
    scenarios = [f"| {z['distance_metres']} | {z['azimuth_degrees']} | {z['class_changes']:,} | {z['summary']['high_or_medium_count']:,} | {z['summary']['unknown_buildings']:,} | {z['shifted_points_outside_country']:,} |" for z in position.get('scenarios', [])]
    threshold_rows = [f"| {z['medium_rp10_threshold_strictly_greater_than']} | {pct(z['summary']['class_percent_of_classified']['medium'])} | {z['class_changes']:,} |" for z in r.get('threshold_sensitivity', {}).get('scenarios', [])]
    f = r.get('footprint_sensitivity')
    footprint_text = ('Footprint sensitivity has not been executed.' if not f else
        f"Positive-area footprint/cell intersection finds {f['footprints_crossing_grid_lines']:,} footprints crossing grid lines and {f['multiple_class_buildings']:,} intersecting multiple classes. {f['any_high_or_medium_buildings']:,} intersect at least one high-or-medium cell; {f['any_high_buildings']:,} intersect high and {f['any_unknown_buildings']:,} intersect unknown support. These non-exclusive footprint endpoints do not replace the primary point count.")
    return f"""# Singapore fire weather building exposure pilot

The reviewed computation assigns a historical-climatology fire-weather class to **{s['mapped_buildings']:,} mapped Overture building points** within the declared Singapore territorial boundary. The class counts below describe this mapped inventory and the selected qualification policy. They are not actual fire occurrence, building-damage probabilities or a complete census.

Forge research indicator: `p-2eb74b3f5bfa05e42eda`. Method version: `{r.get('method_version','initial-pilot')}`. Code and calculation review is separate from independent scientific validation. No BIT transfer or merge has occurred.

## Counts and denominator

| Class | Mapped buildings | Share of classified buildings |
|---|---:|---:|
{chr(10).join(rows)}

N = {s['mapped_buildings']:,}, V = {s['classified_buildings']:,}, U = {s['unknown_buildings']:,}. Classification coverage: {pct(s['classification_coverage_percent'])} of the selected inventory. High-or-medium count: {s['high_or_medium_count']:,}. Its classified-denominator share is {pct(s['high_or_medium_percent_of_classified'])}. High-class within-inventory classification bounds: {bounds_text}; these omit unmapped buildings and are not confidence intervals or a measure of absence of wildfire risk.

## Inputs and assignment

Overture Buildings and Divisions release `{r['release']}` is paired with the CSIRO/World Bank **{r['hazard_baseline']}** climatology. Reported upstream support is about 0.5 degrees latitude by 0.66 degrees longitude; delivered TIFF spacing is 0.5 by 0.5 degrees. Resampling method and physical geolocation remain independently unverified. The building release date is not a shared construction or imagery date.

The regional query contains {r['query_rows']:,} rows and {r['query_unique_ids']:,} unique IDs. Exclusions: missing ID {ledger.get('missing_id',0):,}; identical duplicate {ledger.get('identical_duplicate_rows',0):,}; unreadable geometry {ledger.get('unreadable_geometry',0):,}; invalid/nonpolygon geometry {ledger.get('invalid_or_nonpolygon_geometry',0):,}; outside Singapore territory {ledger['outside_singapore_territory']:,}. These exclusion counts concern the regional query; unusable geometry has no reliable country assignment.

The query box strictly encloses the selected country feature `{r['boundary']['feature_id']}`. A point-on-surface must be covered by that feature. `building_part` is not queried. Reviewed input bytes, download metadata, WKB/CRS and return-period mapping are checked before processing. The sidecars are local acquisition assertions, not independent publisher authentication. Byte-identical replay needs the retained raw regional extracts; a new download can differ in serialization and must not silently replace the reviewed snapshot.

Qualified values must be finite, strictly positive, non-NoData and nondecreasing across RP2/RP10/RP30. Ordered thresholds: high RP2>30; otherwise medium RP10>20; otherwise low RP30>15; otherwise very low. Unknown is separate from very low. Threshold equality stays in the lower class.

## Contributing hazard cells

The point inventory occupies **{len(r['hazard_cells'])} delivered-grid pixels**. Precise point coordinates do not improve hazard support.

| Raster row / column | RP2 FWI | RP10 FWI | RP30 FWI | Class | Buildings |
|---|---:|---:|---:|---|---:|
{chr(10).join(cell_rows)}

## Computational checks

{test_text} See [verification receipt](../review/computational_verification.json). The saved point IDs, class percentages and denominators, unknown reasons, cell totals, source hashes and output fingerprint are reconciled separately.

Pillow/scalar indexing and Rasterio/vector indexing replayed {replay['points_replayed']:,} points. Raw-value disagreements: {replay['raw_value_disagreements']}; class disagreements: {replay['class_disagreements']}. They share source tags and generated points: this establishes computational agreement, not physical accuracy or independent point generation.

## Sensitivity

Centroid substitution changes {r['centroid_sensitivity_same_baseline_inventory']['class_changes']:,} classes in the baseline inventory. The land-clipped boundary retains {b['baseline_points_in_land_boundary']:,} points, excludes {b['baseline_points_outside_land_boundary']:,} territorial-baseline points, and yields a {pct(b['land_boundary_summary']['class_percent_of_classified']['medium'])} medium share. These are reporting alternatives, not independent cadastral validation.

{footprint_text}

The following 100/1000 m cardinal shifts are analyst-chosen stress scenarios, not calibrated positional errors, probability intervals or a causal explanation. They retain the same baseline IDs; shifted points are not reassigned to a new country inventory. Outside-country movements are reported explicitly. {position.get('ever_changed_buildings','Unavailable')} buildings change class in at least one examined scenario.

| Shift metres | Azimuth degrees | Class changes | High-or-medium points | Unknown | Shifted outside country |
|---|---:|---:|---:|---:|---:|
{chr(10).join(scenarios)}

The source-defined primary medium cutoff remains 20. The following alternative cutoffs are analyst-chosen definition stress tests with high=30 and low=15 unchanged. Their range is not a confidence interval, a calibrated source-error range or permission to relabel the primary result. The near-cutoff values shared by many buildings make the chosen class definition consequential.

| Alternative medium RP10 cutoff | Medium share of classified points | Classes changed from primary |
|---|---:|---:|
{chr(10).join(threshold_rows)}

## Scope and review disposition

The old climatology, coarse support, mapping omissions, boundary choice and omission of fuel, ignition, topography and building vulnerability limit interpretation. This one coastal pilot does not establish global transfer or a current property-risk model. No predictive model is fitted; predictive cross-validation and model residual diagnostics are inapplicable. No country ranking is claimed. Native-cell and country reporting show aggregation support; finer resampling would not create new hazard observations. Independent fire-weather/geolocation assessment and human scientific/publication review remain outstanding.

Code and results remain in the owner's [private repository](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). Forge's personal-repository commit consultation is unavailable because the repository is not tracked. The review applies Forge's inspected method requirements locally and does not claim Forge certification. Any future BIT tree requires a separate formal consultation and review. The existing BIT code repository remains empty; no merge is performed.

Reproduction commands are in [README](../README.md), with [source attribution](../DATA_ATTRIBUTION.md), [result JSON](../results/singapore_summary.json), [cell CSV](../results/singapore_cells.csv) and the private per-point Parquet. The output verification receipt binds this report to its checked result files.
"""


def main():
    r = json.loads((ROOT/'results/singapore_summary.json').read_text())
    verification = json.loads((ROOT/'review/computational_verification.json').read_text())
    for p, expected in {**verification['output_sha256'], **verification['code_sha256']}.items():
        if sha256(ROOT/p) != expected:
            raise ValueError('Verification receipt is stale: '+p)
    if verification['status'] != 'passed_computational_checks':
        raise ValueError('Output verification has not passed.')
    (ROOT/'docs/SINGAPORE_PILOT.md').write_text(render_report(r, verification))
    print(ROOT/'docs/SINGAPORE_PILOT.md')


if __name__ == '__main__':
    main()
