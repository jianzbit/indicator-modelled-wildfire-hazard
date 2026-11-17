# Global source-integrated fire-weather building exposure

The user selected the CSIRO source-integrated rules for the global product on 14 November 2026. The three historical return-level maps are inputs to one mutually exclusive classification, followed by building counts and shares. The earlier common FWI >20 RP comparison remains a sensitivity display and is not the primary indicator. No EFFIS classification is substituted.

## Quantity and source frame

The target is the count of distinct mapped Overture `building` GERS IDs whose planar point-on-surface falls in each qualified native FWI hazard class. `building_part` is excluded. Buildings are equally weighted. This is a mapped inventory, not an actual building census, predicted burned area, annual building ignition probability or damage estimate.

The pinned Overture release is `2026-10-21.0`. The anonymous public S3 listing and every Parquet footer were inspected: **512 building shards, 2,533,842,612 rows, 276,943,764,116 complete-object bytes**. Reading just the necessary columns entails 53,745,836,296 compressed ID bytes and 171,242,162,569 compressed geometry bytes, before metadata/protocol overhead. Whole-object ETags are source object identities, not SHA-256 assertions for multipart objects. The full raw global files have not been downloaded or checksummed end to end.

The World Bank/CSIRO rasters are the same hash-locked RP2/RP10/RP30 inputs as the reviewed Singapore pilot. Their underlying climatology is **1981–2016**, not 2026 weather. Native delivered spacing is 0.5° × 0.5°; underlying support and the unverified delivery resampling remain as documented in the Indicator Card. No fine-scale hazard downscaling is performed.

The country extract contains **219 source territorial country features and codes** from the same Overture release. It is hashed and retained locally, and is included in the private AWS bundle. This is the source's country coverage, not a claim that every country or territory is represented. Public inputs can expire under the publisher's retention policy, so retained snapshots matter.

## Rules, exclusions and denominators

For qualified support, evaluate in order:

| Class | Rule |
|---|---|
| High | RP2 FWI >30 |
| Medium | Not high and RP10 FWI >20 |
| Low | Neither high nor medium and RP30 FWI >15 |
| Very low | Remaining qualified cells |

Source Table 3 permits RP30 FWI from **0 through 15** for very low. The exploratory source-qualification policy remains narrower: all three values must be finite, strictly positive, non-NoData and nondecreasing with RP. Ambiguous zero support, inversions and outside-footprint samples remain **unknown**, with separate reason counts. This conservative mask is an analyst policy, not an official land mask.

Unusable/nonpolygon/invalid geometries and nongeographic points have explicit source-row exclusion counts. A footprint spanning more than 180° longitude is quarantined for antimeridian review instead of treating its planar centre as a reliable location. No geometry repair is performed silently.

Global retained inventory N includes usable mapped points even when no unique country can be assigned. V excludes unknown hazard support. Output tables provide both class shares of V and shares of N, plus coverage V/N. Unknown is never converted into very low. Neither N nor V includes unreadable or excluded source rows; those remain visible in the reconciliation ledger.

Country assignment uses the unique valid territorial country covering the point. Territorial overlap is `__ambiguous__`; no match is `__unassigned__`. These groups remain in global counts and the country table, so they cannot create duplicate global buildings or disappear from the denominator. No precedence is imposed on disputed boundaries. Invalid territorial geometries would quarantine their country code; the retained 219 features were valid. A separate conventional 0.5° cache accelerates exact country geometry queries; it does not replace the offset native hazard grid.

## Execution and exact ID audit

`scripts/global_preflight.py` pins the listing, inspects all source footers and extracts country features with per-file caches. `scripts/run_global.py` checks source size/ETag and GeoParquet CRS/edges, checks IDs within each shard, generates points in batches, accumulates native-cell and country totals and commits atomic row-group checkpoints. An output lock prevents competing master runs. Inputs, source code and actual numerical/geospatial runtime versions are included in the run identity; changed identities cannot silently reuse checkpoints.

The AWS configuration uses two independent shard tasks in one worker process. Read-only hazard and prepared country geometries are shared. Every completed shard has its source row count, exclusions, retained totals and class/country totals reconciled. On sampled groups, Pillow/scalar TIFF reading independently checks raw values/classes, and direct country-polygon queries check the acceleration cache. Both checks share source inputs and are computational checks, not physical validation.

The cloud run additionally captures every canonical UUID's **full 128 bits**. Approximately 37.76 GiB of captured IDs and another 37.76 GiB for radix buckets fit the selected 150 GiB volume. Actual UUID bytes determine the buckets, and full-width sorting/adjacent equality within each bucket verifies distinct IDs across all shards. Leaf sorts are capped at 256 MiB; skewed buckets split recursively. Different byte prefixes cannot contain the same ID, so this remains an exact audit without a truncated hash or probabilistic estimate. A duplicate is a blocking data issue requiring correction; it is not silently discarded. The final cloud map is withheld until all source rows are accounted for and this exact audit passes. Sorting scratch is excluded from S3 synchronization.

Counts and UUID captures for completed shards are copied to the owner's private S3 prefix. An interrupted run retains completed work. Resume requires the same source/code/runtime identity and captured UUID parts. Partial summaries are explicitly labelled partial and must not be treated as representative global estimates. Automatic cloud retries cover transient object reads, not new instances or unbounded paid reruns.

## Evidence completed before AWS launch

| Check | Actual scope and result |
|---|---|
| Automated checks | 48 passing, including original pilot regressions, global grid/seam behavior, unknown accounting, overlap assignment, interrupted-checkpoint continuation, duplicate rejection, skewed-prefix radix recursion and AWS plan/budget gates |
| Real Singapore regression | Streamed retained regional geometries reproduce all 235,731 reviewed point IDs and classes |
| Full country catalogue against Singapore | All 235,731 baseline points assign uniquely to SG under the global country rule; no overlap or unassigned point in this cohort |
| Real source shard | All 5,002,132 rows of first source shard processed, no geometry exclusions; 128 raw-value/class replay samples and 128 direct-country-cache samples agree; peak worker RSS about 1 GiB |
| Exact UUID benchmark | All 5,002,132 first-shard IDs captured and exactly sorted; 5,002,132 distinct IDs, zero duplicates; this is not yet the full cross-shard audit |
| Map/export diagnostic | Explicitly partial first-shard PNG visually inspected; reconciled CSV/GeoTIFF exports created; final map rejects partial input |
| AWS dependency availability | All pinned dependencies resolved/downloaded as Linux x86_64 Python 3.12 wheels; Linux execution itself is still pending |
| AWS account/quota | Account identity and default Oregon networking checked; 16-vCPU quota accommodates the selected 2-vCPU instance; live API confirms the instance and official Amazon Linux image are free-tier eligible |

Receipts are in `review/global_tests.xml`, `review/global_shard_benchmark.json`, `review/global_id_benchmark.json` and `review/global_country_validation.json`. The shard benchmark used a country subset to measure the streaming kernel and does not produce national/global estimates. The separately saved full-country check covers Singapore. Source/model accuracy and global representativeness are not independently validated by these checks.

## Concrete AWS configuration — completed credit-only run

The reviewed plan snapshot is in `review/aws_plan.json`; launch is separately recorded in `review/aws_launch_receipt.json`. The corrected run completed successfully at 03:10 UTC on 15 November 2026: all 512 shards and 2,533,842,612 source rows were processed, the exact full-width UUID audit passed with zero duplicates, and final exports were preserved privately. See [actual results and interpretation](GLOBAL_RESULTS.md), `review/aws_completion_receipt.json` and `review/global_delivery_verification.json`. Linux checks passed 10 with one source-dependent regression skipped; code hashes match the retained source. The user explicitly chose **to keep the Free plan and adjust to a compatible small instance**. The earlier 64 GiB proposal is superseded and unexecuted. The attempt used a US$5 credit budget and the existing Free plan. Deployment checks the active Free plan and instance eligibility and never upgrades the account.

| Item | Configuration |
|---|---|
| Region | `us-west-2`, colocated with the public Overture source bucket |
| Compute | One free-plan-eligible `m7i-flex.large`: 2 vCPU, 8 GiB; two shard tasks |
| Storage | 150 GiB encrypted gp3 root volume, deleted on instance termination |
| Current quoted rates | Compute US$0.09576/hour; gp3 US$0.08/GiB-month; public IPv4 US$0.005/hour |
| 24-hour estimate | Approximately **US$2.81 credit** for compute, gp3 and IPv4, plus small S3 storage/request usage |
| Attempt budget | **US$5 credit**, keeping the current Free plan; no account upgrade is authorized |
| Runtime controls | 22-hour worker timeout, OS shutdown timer, external one-time EC2 termination schedule at the recorded deadline; success/failure also initiates termination |
| Access | No inbound security-group rules or SSH key; IMDSv2; instance role reads/writes only this private artifact prefix, plus AWS's managed SSM agent permissions |
| Private storage | S3 public access blocked, AES256 encryption, UUID captures expire after seven days; code/results remain owner private |

Rates were read from the official AWS Price List API on 14 November 2026; the plan retains descriptions/effective dates. The estimate is not an invoice-level hard spending cap. The one-time termination schedule has minute precision and retries; the OS timer provides a second control. Retained S3 data incurs storage charges. Free IAM/security-group/schedule metadata is removed with this job's CloudFormation stack after its results are reviewed. [AWS EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/) · [IPv4 pricing](https://aws.amazon.com/vpc/pricing/) · [Scheduler timing](https://docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html)

The initial Ubuntu bootstrap exited before producing result/log objects and its instance automatically terminated with no scratch volume remaining. The exact bootstrap cause was not established from the available console output. The corrected startup uses official Amazon Linux with AWS CLI already installed, uploads an early private log, and explicitly installs Python 3.12. Failed bootstrap attempts retain a five-minute diagnostic window before automatic termination; the external deadline still applies. See `review/aws_startup_attempts.json`.

Cloud startup installs the pinned dependencies, runs the available global checks, restores any matching private checkpoints, computes all shards, executes the exact ID audit, then creates the final exports. The startup receipt distinguishes Linux test passes/skips from local checks. S3 result/log synchronization and instance termination run on both success and failure. A failed CloudFormation provisioning attempt rolls back its own resources.

The final products are one combined global PNG/SVG map, country and native-cell count tables, two native-grid GeoTIFFs, coverage/unknown/exclusion summaries, the exact ID audit, and source/code/runtime/output provenance. GeoTIFFs cover the delivered FWI footprint; outside-footprint points are counted as unknown in the wider CSV/summary. The map colors occupied native cells; it does not display billions of individual points at an invented hazard precision.

The implementation remains in the private `jianzbit/indicator-modelled-wildfire-hazard` draft PR. No BIT transfer, merge, Forge certification or independent physical validation is claimed. Formal consultation of a future BIT tree remains a separate step.
