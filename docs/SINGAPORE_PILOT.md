# Singapore fire weather building exposure pilot

The reviewed computation assigns a historical-climatology fire-weather class to **235,731 mapped Overture building points** within the declared Singapore territorial boundary. The class counts below describe this mapped inventory and the selected qualification policy. They are not actual fire occurrence, building-damage probabilities or a complete census.

Forge research indicator: `p-2eb74b3f5bfa05e42eda`. Method version: `0.3-reviewed-computation`. Code and calculation review is separate from independent scientific validation. No BIT transfer or merge has occurred.

## Counts and denominator

| Class | Mapped buildings | Share of classified buildings |
|---|---:|---:|
| High | 0 | 0.0000% |
| Medium | 230,885 | 97.9443% |
| Low | 4,846 | 2.0557% |
| Very Low | 0 | 0.0000% |
| Unknown | 0 | Outside classified denominator |

N = 235,731, V = 235,731, U = 0. Classification coverage: 100.0000% of the selected inventory. High-or-medium count: 230,885. Its classified-denominator share is 97.9443%. High-class within-inventory classification bounds: [0.0000%, 0.0000%]; these omit unmapped buildings and are not confidence intervals or a measure of absence of wildfire risk.

## Inputs and assignment

Overture Buildings and Divisions release `2026-10-21.0` is paired with the CSIRO/World Bank **1981-2016** climatology. Reported upstream support is about 0.5 degrees latitude by 0.66 degrees longitude; delivered TIFF spacing is 0.5 by 0.5 degrees. Resampling method and physical geolocation remain independently unverified. The building release date is not a shared construction or imagery date.

The regional query contains 1,301,465 rows and 1,301,465 unique IDs. Exclusions: missing ID 0; identical duplicate 0; unreadable geometry 0; invalid/nonpolygon geometry 0; outside Singapore territory 1,065,734. These exclusion counts concern the regional query; unusable geometry has no reliable country assignment.

The query box strictly encloses the selected country feature `7fe0dbea-cde2-4b8c-b8cb-9ad7ab910fa2`. A point-on-surface must be covered by that feature. `building_part` is not queried. Reviewed input bytes, download metadata, WKB/CRS and return-period mapping are checked before processing. The sidecars are local acquisition assertions, not independent publisher authentication. Byte-identical replay needs the retained raw regional extracts; a new download can differ in serialization and must not silently replace the reviewed snapshot.

Qualified values must be finite, strictly positive, non-NoData and nondecreasing across RP2/RP10/RP30. Ordered thresholds: high RP2>30; otherwise medium RP10>20; otherwise low RP30>15; otherwise very low. Unknown is separate from very low. Threshold equality stays in the lower class.

## Contributing hazard cells

The point inventory occupies **5 delivered-grid pixels**. Precise point coordinates do not improve hazard support.

| Raster row / column | RP2 FWI | RP10 FWI | RP30 FWI | Class | Buildings |
|---|---:|---:|---:|---|---:|
| 147 / 567 | 12.777913093566895 | 21.0748348236084 | 26.36792755126953 | medium | 22,448 |
| 147 / 568 | 12.777913093566895 | 21.0748348236084 | 26.36792755126953 | medium | 208,437 |
| 147 / 569 | 12.137127876281738 | 18.99211311340332 | 22.999807357788086 | low | 3 |
| 148 / 567 | 11.913963317871094 | 19.61607551574707 | 24.861732482910156 | low | 1,922 |
| 148 / 568 | 11.913963317871094 | 19.61607551574707 | 24.861732482910156 | low | 2,921 |

## Computational checks

The recorded run passed 33 tests with 0 skipped. See [verification receipt](../review/computational_verification.json). The saved point IDs, class percentages and denominators, unknown reasons, cell totals, source hashes and output fingerprint are reconciled separately.

Pillow/scalar indexing and Rasterio/vector indexing replayed 235,731 points. Raw-value disagreements: 0; class disagreements: 0. They share source tags and generated points: this establishes computational agreement, not physical accuracy or independent point generation.

## Sensitivity

Centroid substitution changes 0 classes in the baseline inventory. The land-clipped boundary retains 229,042 points, excludes 6,689 territorial-baseline points, and yields a 98.4352% medium share. These are reporting alternatives, not independent cadastral validation.

Positive-area footprint/cell intersection finds 152 footprints crossing grid lines and 43 intersecting multiple classes. 230,908 intersect at least one high-or-medium cell; 0 intersect high and 0 intersect unknown support. These non-exclusive footprint endpoints do not replace the primary point count.

The following 100/1000 m cardinal shifts are analyst-chosen stress scenarios, not calibrated positional errors, probability intervals or a causal explanation. They retain the same baseline IDs; shifted points are not reassigned to a new country inventory. Outside-country movements are reported explicitly. 4658 buildings change class in at least one examined scenario.

| Shift metres | Azimuth degrees | Class changes | High-or-medium points | Unknown | Shifted outside country |
|---|---:|---:|---:|---:|---:|
| 100 | 0 | 216 | 231,101 | 0 | 4 |
| 100 | 90 | 0 | 230,885 | 0 | 0 |
| 100 | 180 | 342 | 230,543 | 0 | 0 |
| 100 | 270 | 0 | 230,885 | 0 | 3 |
| 1000 | 0 | 1,744 | 232,629 | 0 | 1,099 |
| 1000 | 90 | 0 | 230,885 | 0 | 21 |
| 1000 | 180 | 2,914 | 227,971 | 0 | 0 |
| 1000 | 270 | 0 | 230,885 | 0 | 243 |

The source-defined primary medium cutoff remains 20. The following alternative cutoffs are analyst-chosen definition stress tests with high=30 and low=15 unchanged. Their range is not a confidence interval, a calibrated source-error range or permission to relabel the primary result. The near-cutoff values shared by many buildings make the chosen class definition consequential.

| Alternative medium RP10 cutoff | Medium share of classified points | Classes changed from primary |
|---|---:|---:|
| 18 | 100.0000% | 4,846 |
| 20 | 97.9443% | 0 |
| 22 | 0.0000% | 230,885 |

## Scope and review disposition

The old climatology, coarse support, mapping omissions, boundary choice and omission of fuel, ignition, topography and building vulnerability limit interpretation. This one coastal pilot does not establish global transfer or a current property-risk model. No predictive model is fitted; predictive cross-validation and model residual diagnostics are inapplicable. No country ranking is claimed. Native-cell and country reporting show aggregation support; finer resampling would not create new hazard observations. Independent fire-weather/geolocation assessment and human scientific/publication review remain outstanding.

Code and results remain in the owner's [private repository](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). Forge's personal-repository commit consultation is unavailable because the repository is not tracked. The review applies Forge's inspected method requirements locally and does not claim Forge certification. Any future BIT tree requires a separate formal consultation and review. The existing BIT code repository remains empty; no merge is performed.

Reproduction commands are in [README](../README.md), with [source attribution](../DATA_ATTRIBUTION.md), [result JSON](../results/singapore_summary.json), [cell CSV](../results/singapore_cells.csv) and the private per-point Parquet. The output verification receipt binds this report to its checked result files.
