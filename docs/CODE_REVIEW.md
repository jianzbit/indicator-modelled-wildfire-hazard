# Code and Singapore pilot review

Review date: 14 November 2026. Baseline: `98d82b764849d93cea2eec0ccda840c22136a308` in the personal PRIVATE repository `jianzbit/indicator-modelled-wildfire-hazard`. Review scope is the code, reproducibility and reported Singapore computation. No BIT transfer or merge is performed.

The review applies the inspected Forge cards `indicators/process` (revision timestamp 2026-11-12T15:25:17.811307Z) and `guidelines/methodology` (2026-08-29T15:35:22.523747Z). The current process tailors checks to the actual claim, population and support. Its design-specific guidance is used for this descriptive overlay; unsupported predictive cross-validation, Monte Carlo probabilities or physical-validation claims are not invented to satisfy composite-model examples.

## Findings and corrections

| Finding | Consequence | Correction and evidence |
|---|---|---|
| Input hashes were reported after processing but were not enforced before execution. | Replaced raw inputs could retain the same release label while generating an apparently comparable result. | A reviewed byte lock checks the two retained regional extracts, three TIFFs and source configuration before geometry processing; local sidecar release/type/query semantics are checked separately. A mutation regression test proves rejection. Acquisition preserves an existing complete extract. |
| The report generator fixed some zero counts, [0,0] bounds, valid-geometry assertions and the number of passing tests. | A later high or unknown class could contradict the narrative despite correct computed tables. | Every count, bound, missing-data statement and test claim is derived from the result and verification receipt. Synthetic high/unknown and zero-classified cases verify correct rendering. Stale receipts are refused. |
| CRS, layer ordering and positive NoData were insufficiently checked. | Alternate schemas, swapped layers or declared positive NoData could silently change interpretation. | GeoParquet WKB/CRS/edge semantics, acquisition feature type, identity-based RP2/10/30 order, north-up raster transforms and declared NoData are checked. Regression tests cover CRS absence versus explicit null, non-WGS84 input, shuffled layers and positive NoData. Source-audit bounds now come from source tags. |
| Saved outputs had no separate complete reconciliation receipt. | Correct point sampling alone would not detect a modified summary denominator or incorrect cell table. | A separate verifier checks IDs, N=V+U, class percentages, bounds, unknown reasons, cell counts and FWI values, source and point-output fingerprints, and the full computational-replay receipt. Corruption regressions cover the denominator and cell FWI. Strict JSON retains nonfinite values as null rather than invalid NaN tokens. |
| Position and footprint sensitivities were planned but unexecuted. | The representative-point result lacked the local sensitivity evidence needed to support its scoped interpretation. | Actual cardinal offsets, positive-area footprint intersections, land/territorial reporting and centroid alternatives are now recorded. Policy threshold alternatives are kept distinct from primary measurement. |

No numerical error was found in the original primary Singapore class counts. The rerun retains **235,731** unique selected points: medium **230,885**, low **4,846**, high/very-low/unknown zero. The exact per-point Parquet SHA-256 remains `c3bda05a7670d2acf1d771c33e8544ef104e7a9f3c7cccf368ff6ff81c3af10a`.

## Sensitivity and interpretation

Five coarse hazard cells support the primary result. Centroid substitution changes no class. The land reporting alternative retains 229,042 points with a 98.4352% medium share. Positive-area footprint intersections find 152 footprints crossing grid lines, 43 intersecting multiple classes and an any-high-or-medium count of 230,908, 23 above the primary point endpoint. Boundary contact alone does not count as positive-area overlap.

Cardinal shifts of 100 m change between zero and 342 classes per scenario; 1000 m shifts change between zero and 2,914. In total 4,658 distinct points change in at least one of these scenarios. The baseline IDs are held fixed and shifted points outside the country are separately counted. The distances are analyst-chosen stress scenarios, not calibrated positional accuracy or probabilities.

With the high and low thresholds held at 30 and 15, changing only the medium cutoff to 18, 20 or 22 gives medium shares of 100%, 97.9443% or 0%. This is sensitivity to the class definition, not a confidence interval for the primary estimate or evidence that the source cutoff should be changed. It shows how a small number of near-cutoff weather values determine a large fraction of the mapped building classifications. The source-defined primary cutoff remains 20.

## Forge process coverage

| Step | Review disposition |
|---|---|
| 1. Construct and boundaries | Mapped-building location on a historical fire-weather baseline, explicit unit and denominators; no current damage probability or verified census claim. |
| 2. Inputs and support | Locked source bytes, verified declared geometry metadata, preserved lineage, 1981-2016 climate window and coarse native/delivered support. Local download state does not authenticate the publisher independently. |
| 3. Missingness | Strict positive/monotonic support policy is explicit; unknown remains separate. Actual selected points have no unknowns; stock omissions remain unquantified. |
| 4. Structure | No multivariate or fitted model is used. Shared hazard pixels and geographic qualification limit independence and inference; no inferred standard errors are claimed. |
| 5-7. Transformation and aggregation | Direct building counts, explicit classified share and coverage; one ID one count; no invented weighting or composite risk score. |
| 8. Checks and sensitivity | Independent computational indexing replay, input/output checks, regression tests, geometry/position/boundary and definition stress tests. No probability interpretation is assigned to scenario ranges. |
| 9. Presentation | Data-driven report binds to checked outputs and declares support, unknowns, sensitivity and research status. No ranking or production scientific release is claimed. |
| 10. Related measures | Historical burned-area Indicator 6.1.1 remains a different construct, not independent validation of this fire-weather proxy. |

## Remaining limits and disposition

The computation is suitable for scoped source-defined research diagnostics after these corrections. Independent physical fire-weather/geolocation assessment, calibrated source errors, contemporary fuel/ignition/vulnerability evidence, stakeholder agreement, global transfer and human publication review remain outstanding. No fitted model is present, so predictive holdouts and model-residual checks are inapplicable; no justified error distribution is available for Monte Carlo probability intervals. No country ranking is being validated. The old climatology and five-cell support limit a property-level interpretation.

The personal repository is outside Forge's tracked registry. Forge formal commit review and certification are **not obtained**; the work follows its inspected requirements locally, with evidence saved privately. Any future BIT migration requires review and a separate consultation on that tracked tree and base. No policy exception, merge approval or scientific certification is inferred from the research-backlog registration.

Run `bash scripts/review_pilot.sh` with the retained raw snapshots. The actual passing-test count and input/output/code fingerprints are in [the computational verification receipt](../review/computational_verification.json). A fresh download is a candidate new serialization/snapshot if its bytes differ; exact replay is unavailable without the retained originals, and the lock must not be silently rewritten. The report generator rejects output or code changes made after verification.

The CRS checks follow the [GeoParquet 1.1 specification](https://geoparquet.org/releases/v1.1.0/): absent CRS defaults to WGS84 longitude/latitude; explicit null is unknown. This metadata check does not independently validate source geolocation.
