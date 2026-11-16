# Buildings in modelled fire weather hazard zones

This personal private research staging repository implements an accepted Forge research-backlog indicator counting distinct mapped Overture building points in coarse modelled fire-weather hazard cells. Indicator ID: `p-2eb74b3f5bfa05e42eda`. It is separate from historical burned-area Indicator 6.1.1. The user requires review before any BIT repository integration.

The first pilot covers Singapore using Overture Buildings `2026-10-21.0` and World Bank/CSIRO fire-weather return levels based on the 1981-2016 climatology. It classifies 235,731 mapped buildings: 230,885 medium (97.9443%) and 4,846 low (2.0557%). High, very low and unknown counts are zero. This is a source-defined screening proxy; it does not establish annual wildfire probability, building damage or complete building-stock coverage.

Read the [Indicator Card](docs/INDICATOR_CARD.md), [Singapore pilot report](docs/SINGAPORE_PILOT.md) and [machine-readable result](results/singapore_summary.json).

![Audited Singapore building points and the native delivered fire-weather grid](results/singapore_fire_weather_map.png)

The map uses all 235,731 audited points, the actual delivered hazard cells and sourced Overture coastlines/territory. The main view contains 235,728 points; the context map also shows the three eastern points. Orange denotes medium and blue low. [SVG map](results/singapore_fire_weather_map.svg) and [map provenance](results/singapore_map_provenance.json) are available. It maps a historical coarse fire-weather proxy, not property-level fire or damage probability.

The [code and pilot review](docs/CODE_REVIEW.md) fixes input identity checks and data-driven reporting, and adds output reconciliation, position/footprint checks and threshold-definition scenarios. The primary counts above are unchanged. This is a local computational review against inspected Forge requirements; it is not formal Forge certification or independent physical validation.

## Global run

The selected global product uses the **source-integrated CSIRO classes**, combining RP2/RP10/RP30 into one four-class exposure map. It does not use the earlier uniform FWI >20 comparison as its primary definition.

The global computation completed on **15 November 2026 at 03:10 UTC (14 November, 22:10 Toronto)**: **2,533,842,612 mapped building points in 512/512 shards**. The full-width exact UUID audit found the same number of distinct IDs and zero duplicate extra rows. Classification coverage is 95.0105%; 4.9895% remain unknown. [Global results, interpretation and exports](docs/GLOBAL_RESULTS.md) retain both inventory and classified denominators.

**Interpretation requires review:** 76.8083% of mapped points meet the source's **High fire-weather** rule (RP2 FWI >30). This is not a percentage of buildings with high physical wildfire risk. The source's Figure 9 already shows broad High regions; sections 2.1 and 4 explicitly limit the map to weather-based potential without site-specific fuel, ignition and vulnerability assessment. The completed counts remain private exploratory results, pending scientific/product review.

[The completion receipt](review/aws_completion_receipt.json) records the successful run and private archive; [delivery verification](review/global_delivery_verification.json) reconciles output hashes, native grids, country/cell totals, unknowns and the unchanged Singapore result. The historical [launch receipt](review/aws_launch_receipt.json) is an earlier partial snapshot. Cloud checks passed 10 with one skipped; all 48 prelaunch local checks passed. The small instance has finished, and the account remains on the Free plan.

Read [global method, validation and AWS execution](docs/GLOBAL_RUN.md), [the reviewed AWS plan snapshot](review/aws_plan.json), and [the source manifest](data/source/global/building_manifest.json). All development remains in this private personal repository; the draft PR is not merged into BIT.

## Interactive map

[Building Wildfire Atlas](atlas/README.md) reuses the extreme-heat map's country/city navigation, neighbourhood building points, layers, point inspection/export and shareable views. Open the generated local preview at `http://127.0.0.1:8790/` after starting `scripts/serve_atlas.py`. Source and QA receipts stay private in this repository.

The default statistics use the reviewed **composite fire-weather** definition. The 2-, 10- and 30-year options switch the raw FWI grid; country statistics and point classes remain composite, as labelled in the interface. These raw views do not claim RP wildfire footprints or physical building risk. See [atlas validation](review/atlas/engine-payload-audit.json) and [independent live-window checks](review/atlas/live-window-validation.json).

## Earlier common-threshold comparison

[The RP2/RP10/RP30 comparison](docs/RETURN_PERIOD_COMPARISON.md) uses the same **FWI > 20** numerical cutoff, inventory, common valid cohort, map extent and colors. This common cutoff is an analyst comparison setting; it is **not** an official uniform hazard classification. The original source-integrated indicator uses different FWI thresholds for the three return periods.

| Return period | Mapped points above FWI 20 | Share of common qualified points |
|---|---:|---:|
| 2 years | 0 | 0.0000% |
| 10 years | 230,885 | 97.9443% |
| 30 years | 235,731 | 100.0000% |

Separate maps: [2-year PNG](results/singapore_fwi_rp2_gt20.png), [10-year PNG](results/singapore_fwi_rp10_gt20.png), [30-year PNG](results/singapore_fwi_rp30_gt20.png). The report includes the matching SVG files and alternative common cutoffs 15 and 30. The shared denominator is 235,731; unknown support is zero here. FWI is a dimensionless weather/fire-intensity index, not a probability or a local building-damage estimate. Return period and FWI magnitude are separate dimensions.

```sh
.venv/bin/python scripts/compare_return_periods.py --map-threshold 20
```

## Reproduce

Python 3.12 was used. The raw Overture regional query extracts are retained locally, with hashes in the result manifest, and excluded from Git. The derived per-point result is included in this private repository. Overture public releases have limited retention; the analyst must preserve the pinned extracts for later exact replay.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-pilot.lock.txt
bash scripts/download_singapore.sh
bash scripts/review_pilot.sh
```

The input manifest retains the three small public World Bank TIFFs. The technical PDF is a separately licensed inspection source and is not part of the code package. The source-only audit additionally expects that retained PDF; its URL is in `config/sources.json`.

To regenerate the map with the same retained inputs:

```sh
.venv/bin/python -m pip install -r requirements-map.lock.txt
.venv/bin/python scripts/map_singapore.py
```

The map command verifies the audited point/output hashes and source lock, and reconciles every plotted class with the native grid. It uses EPSG:32648 and no remote basemap or point downsampling. Maps are derived displays and do not change the primary estimate.

`config/input_lock.json` locks the retained raw extract bytes and acquisition semantics before computation. The download command keeps an existing complete extract instead of overwriting it. A fresh download may change row order, serialization or sources; its bytes must be reviewed as a new input snapshot if the lock does not match. Do not replace the lock simply to bypass a failed comparison. Missing local extracts or public release expiry make exact replay unavailable until the retained original inputs are supplied. Timestamps and machine-local sidecar paths are not dataset identity.

## Interpretation

Each unique `building` ID contributes one point-on-surface; `building_part` is not queried. The point must be covered by the pinned Singapore territorial country feature. All three FWI return levels must be finite, positive and nondecreasing. Zero-support ambiguity and anomalous return levels stay unknown. Ordered thresholds are RP2>30 for high, otherwise RP10>20 for medium, otherwise RP30>15 for low, and otherwise very low on qualified support.

The 235,731 points occupy five coarse hazard cells. A second pixel reader/indexer agrees for all points, and centroid substitution changes no class. These computational checks share the source tags and points and do not validate physical fire risk. The land-clipped country feature retains 229,042 points; this boundary sensitivity is part of the result.

The footprint high-or-medium endpoint is 230,908, 23 more than representative-point assignment. Cardinal 100/1000 m shifts are explicitly labelled stress scenarios. Altering only the medium cutoff from the published 20 to 18 or 22 changes the medium share to 100% or 0%, respectively. These are changes of definition, not confidence limits; the primary source-defined cutoff remains 20.

## Data attribution and code availability

See [DATA_ATTRIBUTION.md](DATA_ATTRIBUTION.md). No new open-source license is applied to BIT code. Raw source rights remain with their licensors.

Development takes place in the owner's private repository, [jianzbit/indicator-modelled-wildfire-hazard](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). Source code, tests and pilot results are retained here and locally. Forge retains indicator registration and routing; the attempted commit consultation was unavailable because this personal repository is outside its tracked registry. No Forge challenge or submission approval is claimed. The automatically provisioned BIT repository has no code commits, and its initial result issue was withdrawn and closed after the user redirected the work. BIT integration remains deferred until review and consultation of the actual future BIT tree; no merge is authorized by this pilot alone.
