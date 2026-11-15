# Completed global fire-weather building overlay

The owner-private AWS run completed successfully at **03:10 UTC on 15 November 2026**, or **22:10 EST on 14 November in Toronto**. All 512 pinned source shards were processed. The 2,533,842,612 mapped building points have exactly 2,533,842,612 distinct full-width UUIDs; the audit found zero duplicate extra rows. No source-row geometry exclusions were recorded.

**Computational completion does not establish physical wildfire risk.** These are exploratory counts of mapped buildings in source-defined fire-weather classes, with scientific and product review pending. The source is a 1981-2016 weather climatology, combined with Overture release 2026-10-21.0.

## Counts and denominators

| Source fire-weather class | Mapped points | Share of all mapped points N | Share of classified points V |
|---|---:|---:|---:|
| High | 1,946,200,467 | 76.8083% | 80.8418% |
| Medium | 385,048,898 | 15.1962% | 15.9943% |
| Low | 52,466,379 | 2.0706% | 2.1794% |
| Very low | 23,702,019 | 0.9354% | 0.9845% |
| Unknown | 126,424,849 | 4.9895% | Excluded from V |

N = 2,533,842,612 retained mapped points. V = 2,407,417,763 qualified classified points. Classification coverage V/N = 95.0105%. Unknowns comprise 122,726,740 points on ambiguous zero support, 3,652,472 with return-level inversions and 45,637 outside the delivered hazard extent. Unknown is never reassigned to very low.

The country table includes 219 source country codes, plus 5,291,271 unassigned points and 2,877 points in territorial overlaps. All remain in world totals. The Singapore row exactly reproduces the pilot: 235,731 points, 230,885 medium, 4,846 low, and zero high/very-low/unknown.

## Why the High share is broad

The user's concern about interpreting 76.8083% as high building wildfire risk prompted a source recheck on 15 November. The [CSIRO technical report](https://datacatalogfiles.worldbank.org/ddh-published/0066912/DR0095597/THhazardclass_Wildfire_CSIRO.pdf) was re-read and visually inspected at PDF pages 9, 17, 18 and 21 (printed pages 7, 15, 16 and 19).

- Table 3 defines High as RP2 FWI >30. We retain that source rule without selecting a different threshold to change the resulting share.
- Figure 9 itself has extensive High regions, including much of the continental United States, southern Europe, India, China, southern Africa and Australia. The broad visual pattern in our result is consistent with that source figure; this is a qualitative comparison, not an independent geolocation or numerical validation.
- Section 2.1 states that FWI omits the amount of fuel present and the likelihood of an ignition source. The source describes a broad water/arid-region mask; this does not supply local vegetation, fuel continuity or urban separation around each building.
- Section 4 describes the map as fire-weather intensity and treats fuel, ignition, slope, infrastructure vulnerability and suppression capacity as equal when interpreting the classes. The delivered 0.5-degree grid assigns a common class to many different local environments.

Accordingly, the supported statement is: **76.8083% of the retained mapped Overture buildings lie in cells meeting the source's High fire-weather definition.** It is not a percentage of buildings likely to burn, a damage probability, or the footprint of a 2-year wildfire. The percentage also concerns the mapped Overture inventory, not a complete global building census.

The current overlay is usable as a coarse weather screening layer. An endpoint claiming actual wildfire reach or building risk needs additional evidence and a reviewed method for local fuels, ignition and fire spread, with vulnerability for damage estimation. Simply masking to forests would introduce a new endpoint and would not by itself create a validated fire footprint. No such modification or fresh paid run is made here.

## Private exports

![Source-defined global fire-weather classes in cells containing mapped buildings](../results/global-2026-10-21.0/global_fire_weather_exposure.png)

The map colors occupied native cells; it does not draw an individual-building danger footprint. Class High is a fire-weather class throughout this report.

- [PNG map](../results/global-2026-10-21.0/global_fire_weather_exposure.png) and [SVG map](../results/global-2026-10-21.0/global_fire_weather_exposure.svg).
- [Country counts and classified shares](../results/global-2026-10-21.0/country_counts.csv) and [native-cell counts](../results/global-2026-10-21.0/cell_counts.csv).
- [Native-grid building counts](../results/global-2026-10-21.0/global_building_counts_native_grid.tif) and [fire-weather classes](../results/global-2026-10-21.0/global_fire_weather_classes_native_grid.tif). These TIFFs cover the delivered hazard extent; the 45,637 outside-extent points remain in CSV/summary unknown counts.
- [Final summary](../results/global-2026-10-21.0/summary.json), [exact ID audit](../results/global-2026-10-21.0/id_audit.json), [run identity](../results/global-2026-10-21.0/identity.json) and [map/output hashes](../results/global-2026-10-21.0/map_provenance.json).

The full arrays and execution/completion receipts are retained in the same archive. The original full log, shard checkpoints and full-width UUID captures remain in the owner's private S3 prefix; UUID captures have a seven-day lifecycle. No billion-point or raw-geometry export is claimed.

## Verification and AWS state

[Delivery verification](../review/global_delivery_verification.json) records 12 passing actual-artifact checks: completion, full ID audit, input/code/output fingerprints, array/country/cell totals, native TIFF contents, unknown reconciliation and unchanged Singapore totals. Visual inspection found readable map labels, a complete legend and the declared coarse grid. The full run separately records 84,224 scalar/raw-class computational sample checks and 84,224 direct-country cache checks. These checks do not independently validate physical wildfire behaviour.

[The completion receipt](../review/aws_completion_receipt.json) distinguishes the historical root per-shard summary from the final `results/summary.json`. [Resource inspection](../review/aws_completion_resources.json) found no surviving instance, attached volume or network interface for this job; the AWS account remains FREE/ACTIVE. S3 result storage remains. The US$5 credit budget and account-upgrade prohibition were unchanged; current remaining credit is an account-wide observation, not an invoice for this job.

All results remain in **private jianzbit staging and draft PR #2**. No BIT merge/transfer or formal Forge certification is claimed. The numerical outputs are computationally complete; scientific interpretation and production suitability remain open for review.
