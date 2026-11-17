# Singapore maps by return period at a common FWI threshold

The three separate maps use the **same numerical threshold, FWI > 20**, the same 235,731 mapped building IDs, the same native grid, projection, extents and point colors. Orange means above that cutoff; blue means at or below it on qualified support. Unknown is separate. **This common cutoff is an analyst comparison setting, not an official uniform risk class.** The original source-integrated hazard indicator and its primary result are unchanged.

## What FWI means

FWI is a dimensionless numerical rating of potential fire intensity under reference fuel conditions, derived from weather and fuel-moisture proxies. A value of 21 is an index value, not 21%, 21 degrees, a burned area or a damage estimate. A 10-year return level near 21 describes the modelled annual-maximum fire-weather distribution; it does not mean a building burns every ten years. The historical climate model and stationarity assumptions limit a current interpretation. Local fire-environment calibration is needed to interpret practical consequences.

[Natural Resources Canada fire-weather explanation](https://natural-resources.canada.ca/forests-forestry/wildland-fires/fire-weather) and [NASA GFWED interpretation and calibration](https://data.giss.nasa.gov/impacts/gfwed/) provide source context. The [CSIRO technical report](https://datacatalogfiles.worldbank.org/ddh-published/0066912/DR0095597/THhazardclass_Wildfire_CSIRO.pdf), Table 3 on printed page 15, instead combines different conditions: RP2 FWI>30 for high, otherwise RP10 FWI>20 for medium, otherwise RP30 FWI>15 for low. A shared >20 comparison must not be labelled that combined classification.

## Common-threshold building counts

The common qualified cohort is 235,731 of 235,731 mapped points. Shares use that cohort; the mapped-inventory shares are supplied separately, so unavailable source support cannot silently change denominators. Common qualification follows the reviewed finite, positive, non-NoData, ordered-return-level policy. Mapping completeness relative to actual stock remains unknown.

| Return period | Points above FWI 20 | Share of common qualified cohort | Share of mapped inventory | Unknown |
|---|---:|---:|---:|---:|
| 2 years | 0 | 0.0000% | 0.0000% | 0 |
| 10 years | 230,885 | 97.9443% | 97.9443% | 0 |
| 30 years | 235,731 | 100.0000% | 100.0000% | 0 |


## 2-year return period

![Singapore RP2 fixed-threshold map](../results/singapore_fwi_rp2_gt20.png)

[SVG](../results/singapore_fwi_rp2_gt20.svg)

## 10-year return period

![Singapore RP10 fixed-threshold map](../results/singapore_fwi_rp10_gt20.png)

[SVG](../results/singapore_fwi_rp10_gt20.svg)

## 30-year return period

![Singapore RP30 fixed-threshold map](../results/singapore_fwi_rp30_gt20.png)

[SVG](../results/singapore_fwi_rp30_gt20.svg)

## Other common cutoffs

These alternative definitions are supplied to show cutoff sensitivity, not confidence intervals or local risk calibration. Every return period uses the same cutoff within each table.

### FWI > 15

| Return period | Above threshold | Share of common cohort | Share of mapped inventory | Unknown |
|---|---:|---:|---:|---:|
| 2 years | 0 | 0.0000% | 0.0000% | 0 |
| 10 years | 235,731 | 100.0000% | 100.0000% | 0 |
| 30 years | 235,731 | 100.0000% | 100.0000% | 0 |

### FWI > 30

| Return period | Above threshold | Share of common cohort | Share of mapped inventory | Unknown |
|---|---:|---:|---:|---:|
| 2 years | 0 | 0.0000% | 0.0000% | 0 |
| 10 years | 0 | 0.0000% | 0.0000% | 0 |
| 30 years | 0 | 0.0000% | 0.0000% | 0 |

## Reproduction and evidence

Run `python scripts/compare_return_periods.py --map-threshold 20` with the pinned environment and retained audited inputs. The JSON/CSV in `results/singapore_return_period_comparison.*` contain all cutoffs, FWI ranges and source fingerprints. Each figure is generated independently from the source sampler and checked against the comparison table. All audited points are retained, with the three eastern points included in every context panel. No input inventory, original integrated indicator or BIT repository is changed.
