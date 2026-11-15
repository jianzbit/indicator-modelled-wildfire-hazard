# Buildings in modelled fire weather hazard zones

BIT-INDICATOR-CARD v1. Research version 0.3, 14 November 2026. Contributing analyst: Jian Zheng. Forge indicator ID: `p-2eb74b3f5bfa05e42eda`. Status: accepted research backlog indicator with a completed, computationally reviewed Singapore source-defined pilot; independent scientific validation and production release remain unestablished. The personal repository is outside Forge's formal submission registry, so this is local review against its inspected requirements, not Forge certification.

The personal private staging repository is [jianzbit/indicator-modelled-wildfire-hazard](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). BIT integration is deferred until review, as directed by the user. The [Singapore pilot result](SINGAPORE_PILOT.md) records 235,731 mapped building points: 230,885 medium and 4,846 low, with zero high, very-low or unknown classifications under the declared qualification policy. These are building counts on a historical fire-weather baseline, not probabilities of building damage.

The proposed indicator counts mapped Overture buildings whose representative points fall in cells assigned a modelled fire-weather hazard class. It supports broad geographic screening of where the mapped building inventory coincides with conditions conducive to fire spread. It describes a weather-based proxy: fuel availability, ignition, building vulnerability, actual fire occurrence and damage require additional evidence.

## 1. Target quantity and intended use

For a fixed Overture release, report the number and share of distinct mapped buildings in each of four fire-weather hazard classes by country, with regional summaries only where the coarse hazard support is useful. Propose the high-class count and classified-denominator share as the headline, accompanied by the complete class distribution, the combined high-or-medium measure and coverage. The headline choice remains subject to concept review.

Use one point on surface per distinct `type=building` GERS ID. Exclude `building_part` features. This point choice is a proposed method, not an Overture-supplied point dataset. Retain the polygon, source lineage and point-generation rule. Record invalid geometries, duplicate IDs, repairs and unassigned administrative records in an exclusion ledger; unresolved conflicting IDs are excluded rather than selected arbitrarily.

For jurisdiction j, N is its assigned unique mapped building-point inventory; V is the number with a qualified hazard class; U=N-V; and H is its high-class count. Report H, H/V when V>0, V/N coverage and U. Report [H/N, (H+U)/N] as classification bounds within this mapped inventory when N>0. These are not confidence intervals and do not include buildings absent from Overture. Missing or empty input inventories produce unavailable estimates, not an exposure rate of zero. If V=0, the headline share is null; H=0 is only the classified-subset count and cannot establish absence of hazard.

Planning and emergency-management teams could use the results to prioritise more detailed local assessment. Stakeholder agreement and BIT analyst/sponsor concept sign-off are pending. The proposal does not establish demand, operational suitability or approval for property-level decisions.

## 2. Sources and spatial and temporal support

| Input | Version and meaning | Support and limits |
|---|---|---|
| Overture Buildings | Release `2026-10-21.0`, schema v2.0.0; latest shipped release in the retained official STAC catalog on 14 November 2026 | Building polygons; heterogeneous upstream dates and mapping completeness. Release date is not construction date or a complete 2026 census. The Singapore region has been downloaded and clipped by representative point to the version-matched country territorial feature. |
| World Bank / CSIRO FWI | Dataset 0066912; modelled annual-maximum FWI return levels for 2, 10 and 30 years | Technical note uses 1981-2016 GFWED/MERRA-2 climatology. Reported upstream support is 0.5 degrees latitude by 0.66 degrees longitude; delivered TIFF spacing is 0.5 by 0.5 degrees. The resampling method is unverified. |
| Reporting boundaries | Singapore pilot: Overture `2026-10-21.0`, `country=SG`, `subtype=country`, `is_territorial=true`, feature `7fe0dbea-cde2-4b8c-b8cb-9ad7ab910fa2`. Global roster and reporting boundary policy remain to be pinned. | Use one deterministic administrative assignment per representative point; retain boundary version, ambiguous assignments and exclusions. Native raster cells remain the hazard observation support. |

This is the selected recent mapped building inventory overlaid on a historical fire-weather baseline. It is not a 2026 climate-risk estimate, a future-climate projection or an annual historical building-exposure series. Coarse hazard cells span tens of kilometres; precise building points do not improve hazard resolution.

The World Bank description says 2/5/30 years, whereas download labels, filenames and the technical note identify 2/10/30. Use the actual 2/10/30 assets and retain this metadata discrepancy for review. Dataset metadata updated in 2025 does not establish a 2025 hazard baseline.

Source URLs, local paths, licensing qualifications and the Overture data URI are in `config/sources.json`. Byte hashes and metadata checks are in `review/source_audit.json`. The catalog states CC BY 4.0 for the dataset. The technical report carries a separate CSIRO copyright notice; do not reproduce the report wholesale. Retain Overture source-specific lineage, attribution and applicable redistribution obligations.

## 3. Missingness and source qualification

The three TIFFs share a 720-column by 267-row grid, spanning longitude -180.3125 to 179.6875 and latitude -58.25 to 75.25. Their declared negative NoData sentinel is absent from the inspected arrays, but roughly 138,546-138,548 cells per layer contain exact zero. The report describes water and arid-region masks, and the classification table also permits genuine zero FWI. The delivered arrays alone do not distinguish masked background from valid zero hazard.

Propose a conservative exploratory policy: jointly classify only cells where all three return levels are finite, strictly positive and nondecreasing with return period. Treat zero/ambiguous support, negative/NoData, outside coverage and nonmonotonic cells as unknown. This policy excludes potentially valid zero-FWI cells and must be reported as a qualification of coverage, not a validated land mask. Retain raw values and separate flags so a later evidence-based mask can be tested without changing the source files.

The byte audit found 53,692 all-positive cells, two cells with mixed zero/positive support, and 68 all-positive cells with return-level inversions. Fifty inversions exceed one FWI unit; the maximum is about 27.09 units. These are raster-cell diagnostics, not building counts or a diagnosed cause. Flag and exclude the 68 cells from the provisional joint classes; keep raw-threshold tallies as a separate sensitivity. Do not repair or reorder the source values silently.

## 4. Structure and dependence

This is a descriptive spatial overlay, with a source-defined hazard classification and a building count. It has no fitted composite or predictive model. PCA, fitted-model holdouts and model residual diagnostics are inapplicable to this initial design. Shared hazard pixels induce common classifications across many buildings, so buildings cannot be treated as independent observations for a precision claim. Spatial clustering of unknowns and qualification exclusions should be reported by region.

## 5. Units and normalization

Counts use buildings; shares use percent of the explicitly stated denominator. FWI is dimensionless. There is no min-max scaling, z-score, cross-country ranking or invented normalized risk score. Report coverage and within-inventory classification bounds with the share.

## 6. Weights

One distinct building ID contributes one count. There is no weighting by footprint area, population, floorspace, value or vulnerability, and no weighting of the three return-period layers.

## 7. Classification and aggregation

After source qualification, apply the ordered rules from CSIRO Table 3 (report page 15 / PDF page 17):

| Class | Rule, evaluated in order |
|---|---|
| High | FWI at RP2 > 30 |
| Medium | Not high, and FWI at RP10 > 20 |
| Low | Neither high nor medium, and FWI at RP30 > 15 |
| Very low | Remaining qualified cells |

Threshold equality stays in the lower class. Visual inspection confirms the source table's upper bounds are inclusive; plain PDF text extraction loses the equality signs. The strict positive-support qualification above is narrower than the table's nonnegative very-low range and is an explicit temporary mask policy.

Sample the containing native delivered-grid pixel using its geotransform and half-open edge conventions. Do not interpolate FWI or rasterize buildings to an artificially fine hazard grid. Normalize longitude to the TIFF's full 360-degree domain before indexing, so its offset antimeridian seam does not drop legitimate points. Latitude outside the grid remains unknown. A point gets one class and one jurisdiction. Sum counts to country and global levels without double counting; compute a global share from summed numerators and denominators rather than averaging country percentages.

## 8. Evaluation and sensitivity plan

The source audit verifies source-byte fingerprints, common grid metadata, value support, return-level ordering and class partition accounting. The reviewed runner checks locked input bytes, return-period identity, acquisition semantics and GeoParquet CRS before computation. It classifies 235,731 mapped points and independently replays every sampled value and class through Pillow/scalar indexing versus Rasterio/vector indexing, with zero disagreements. Output reconciliation and the actual automated-test result are retained in `review/computational_verification.json`. This establishes scoped computational behavior, not independent source geolocation or physical wildfire-risk accuracy.

Singapore supplies one bounded coastal pilot; broader fire-prone, low-hazard, arid and antimeridian empirical cases remain outstanding. Synthetic checks cover threshold equalities, grid edges, zero/negative/nonfinite values and return-level inversions. The actual Singapore query has no duplicate IDs or invalid geometries. Its accounting reconciles N=V+U and the class-count sum to V. These favorable local checks do not establish global input quality.

Assess point-on-surface versus centroid, and point assignment versus positive-area footprint/cell intersections for buildings crossing cell boundaries. Any-cell footprint intersection is a separate endpoint. Test uncertain positions near native cell edges using declared geodesic offsets and report changes without treating scenario frequencies as probabilities. Publish separate class distributions for all three return levels and material threshold alternatives. Retain source-aligned baseline results alongside any proposed treatment of zeros or anomalous cells.

Assess aggregation sensitivity with native-grid, country and coarser regional reporting and with supported boundary alternatives. Finer reporting cannot improve the underlying hazard support. Compare inventories across Overture releases only as mapping/source sensitivity unless actual building change is independently established. Seek suitably independent fire-weather references aligned in construct, support and period; observed burned area is contextual evidence of a different process. No global accuracy rate or probabilistic confidence interval is established here.

Executed Singapore sensitivities: centroid replacement changes no class; territorial versus land reporting changes the selected inventory; 152 footprints cross grid lines, 43 intersect more than one class, and the any-footprint high-or-medium count is 230,908, 23 above the point count. Cardinal 100/1000 m position scenarios change 4,658 distinct buildings in at least one examined scenario. Medium cutoffs 18/20/22 yield medium shares 100%/97.9443%/0%. These analyst-chosen alternatives are stress tests, not estimated error distributions or confidence intervals; source-defined primary cutoff 20 is retained. Native-cell and country aggregation are reported; no ranking is claimed, and additional arbitrary subdivisions would not supply finer hazard observations.

## 9. Presentation and execution status

Show class counts, classified shares, coverage, unknown counts, source baseline and native support together. Maps must distinguish unknown from very low and retain the coarse hazard grid. The proposed headline is a screening proxy for mapped buildings in weather-hazard cells; it does not estimate burned, damaged or destroyed buildings, expected loss or annual ignition probability.

The Singapore pilot is executed and is described in `docs/SINGAPORE_PILOT.md`, `results/singapore_summary.json`, `results/singapore_cells.csv` and the locally retained per-point Parquet. Five hazard pixels contribute; centroid class sensitivity is zero. The land-clipped reporting alternative retains 229,042 points, 6,689 fewer than the territorial baseline, so the reporting boundary matters. Global computation and its exact UUID audit subsequently completed; [the global report](GLOBAL_RESULTS.md) preserves their exploratory scope and the interpretation review prompted by the broad High fire-weather class. A scientifically reviewed production national/global series remains pending. Reproduce the source audit with:

```sh
python3 -m pip install -r requirements-source-audit.txt
python3 scripts/audit_sources.py
```

## 10. Relationship to existing indicators and review

Forge's canonical Indicator 6.1.1 measures building overlap with mapped historical burned areas during a declared period. This indicator measures the mapped inventory's location within historical-climatology modelled fire-weather hazard cells. It complements 6.1.1 and does not replace its definition, data, pending research or publication conditions. The old wildfire repository retains the original intake discussion. The new research indicator was adopted at the user's instruction on 14 November 2026. Subsequent user direction places implementation and trial results in personal private staging first; the automatically provisioned BIT repository remains an empty code placeholder pending review and a separate integration step.

Research adoption is recorded; independent scientific, stakeholder, source-mask/anomaly and publication review remain outstanding. Research adoption does not scientifically validate the indicator. Every commit to its Forge-tracked repository requires exact tree/base consultation, the acknowledged `Forge-Challenge` trailer and commit-provenance registration.

## Sources

- [World Bank Global wildfire hazard dataset](https://datacatalog.worldbank.org/search/dataset/0066912/global-wildfire-hazard)
- [CSIRO technical note](https://datacatalogfiles.worldbank.org/ddh-published/0066912/DR0095597/THhazardclass_Wildfire_CSIRO.pdf), 23 June 2017, sections 2.1 and 2.4; Table 3.
- [Overture STAC catalog](https://stac.overturemaps.org/catalog.json), retained on 14 November 2026.
- [Overture release calendar](https://docs.overturemaps.org/release-calendar/), [Buildings guide](https://docs.overturemaps.org/guides/buildings/) and [21 October 2026 release notes](https://docs.overturemaps.org/blog/2026/10/21/release-notes/).
- Forge source cards `indicators/process` and `guidelines/methodology`, retrieved through Forge `get_content`; current inspected revisions are recorded in the proposal receipt.
- [Existing 6.1.1 Indicator Card](https://github.com/Building-Insights-Together/indicator-6.1.1-wildfire-risk/blob/main/docs/INDICATOR_CARD.md), inspected live on 14 November 2026.
