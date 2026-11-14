# Singapore fire weather building exposure pilot

The pilot assigns a historical-climatology fire-weather class to **235,731 mapped Overture building points** inside the Singapore territorial boundary. **230,885 points (97.9443%) are medium and 4,846 (2.0557%) are low.** The high, very-low and unknown counts are zero under the declared qualification policy. This is a weather-hazard screening proxy, not the probability of building damage or actual fire occurrence.

Forge indicator `p-2eb74b3f5bfa05e42eda` was explicitly adopted as a new research backlog item on 14 November 2026. This pilot supplies scoped computational evidence; independent scientific validation and a production release remain outstanding.

## Counts and denominator

| Fire-weather class | Mapped buildings | Share of classified buildings |
|---|---:|---:|
| High | 0 | 0.0000% |
| Medium | 230,885 | 97.9443% |
| Low | 4,846 | 2.0557% |
| Very Low | 0 | 0.0000% |
| Unknown | 0 | Not in classified denominator |

N = 235,731, V = 235,731, U = 0. Classification coverage is 100.00% of the selected mapped inventory. It is not a measurement of inventory completeness relative to all real buildings. The high-or-medium count is 230,885. The [H/N,(H+U)/N] classification bound for the high class is [0%,0%] within this inventory; this does not imply absence of actual wildfire risk.

## Input and assignment

Overture Buildings and Divisions release `2026-10-21.0` are paired with the World Bank/CSIRO **1981-2016** fire-weather baseline. Reported upstream support is about 0.5 degrees latitude by 0.66 degrees longitude; delivered TIFF spacing is 0.5 by 0.5 degrees. The building release date is not a common imagery or construction date.

The pinned query box (103.0,0.8,105.0,1.8) strictly contains the entire selected Singapore territorial country feature `7fe0dbea-cde2-4b8c-b8cb-9ad7ab910fa2`. The regional query contains 1,301,465 rows and 1,301,465 unique IDs. All have readable valid polygon geometry; there are no duplicates. A generated point-on-surface is assigned with a country-boundary covers test. 1,065,734 regional points lie outside Singapore and are excluded. `building_part` was not queried.

All sampled FWI values are positive, finite and ordered by return period. The global source audit's ambiguous zero-support and inversion cases are absent from this selected inventory. After qualification, high means RP2>30; otherwise medium means RP10>20; otherwise low means RP30>15; otherwise very low. Threshold equality stays in the lower class.

## Contributing hazard cells

The 235,731 points occupy only **5 delivered-grid pixels**. Their precise coordinates do not imply building-scale hazard measurement.

| Raster row / column | RP2 FWI | RP10 FWI | RP30 FWI | Class | Buildings |
|---|---:|---:|---:|---|---:|
| 147 / 567 | 12.7779 | 21.0748 | 26.3679 | medium | 22,448 |
| 147 / 568 | 12.7779 | 21.0748 | 26.3679 | medium | 208,437 |
| 147 / 569 | 12.1371 | 18.9921 | 22.9998 | low | 3 |
| 148 / 567 | 11.9140 | 19.6161 | 24.8617 | low | 1,922 |
| 148 / 568 | 11.9140 | 19.6161 | 24.8617 | low | 2,921 |

## Computational checks and sensitivity

Twelve tests pass for threshold equality, unknown-value treatment, nonmonotonic return levels, grid edges, the offset antimeridian seam and unknown-denominator bounds. Every one of the 235,731 points was replayed using Pillow raw TIFF reads with scalar index arithmetic versus Rasterio transforms and vector indexing. Raw-value disagreements: 0; class disagreements: 0. The paths share source tags and generated points; this is computational agreement, not independent physical validation.

Centroid substitution changes 0 classes in the same baseline inventory and puts 0 centroids outside the territorial boundary. The source's land-clipped boundary retains 229,042 points and excludes 6,689 territorial-baseline points. Its medium share is 98.4352%. Land and territorial definitions are reporting alternatives; neither is independently validated here as a cadastral building frame. Footprint/cell intersection and geodesic perturbation sensitivities remain unexecuted.

## Evidence and reproduction

Exact input/output SHA-256 values, lineage counts, exclusions and qualifications are in [the JSON result](../results/singapore_summary.json); [the cell table](../results/singapore_cells.csv) is a compact independent accounting view. The per-point output `results/singapore_points.parquet` preserves ID, coordinates, three FWI values, class, unknown reason, pixel indices and full source records and is included in the private personal repository. Raw regional extracts remain local and are excluded from Git.

Use the commands in [README](../README.md). Source attribution is in [DATA_ATTRIBUTION](../DATA_ATTRIBUTION.md). Source code and results are retained locally and in the owner's [personal private staging repository](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). Forge retains registration and routing. Its commit consultation returned that the personal repository is outside the tracked registry; no Forge challenge or review approval was issued. The initially provisioned BIT repository has no code commits; its first result issue was withdrawn and closed after the user redirected the work. Review and formal consultation of the actual future BIT tree must precede BIT integration. No merge permission or scientific validation is inferred from this pilot.

The old climatology, coarse and partly resampled support, source inventory omissions, reporting-boundary choices and exclusion of fuel, ignition, topography and building vulnerability limit interpretation. Singapore is one coastal pilot, not a global validation sample or a basis for an independently verified loss estimate.
