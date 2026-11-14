# Buildings in modelled fire weather hazard zones

This personal private research staging repository implements an accepted Forge research-backlog indicator counting distinct mapped Overture building points in coarse modelled fire-weather hazard cells. Indicator ID: `p-2eb74b3f5bfa05e42eda`. It is separate from historical burned-area Indicator 6.1.1. The user requires review before any BIT repository integration.

The first pilot covers Singapore using Overture Buildings `2026-10-21.0` and World Bank/CSIRO fire-weather return levels based on the 1981-2016 climatology. It classifies 235,731 mapped buildings: 230,885 medium (97.9443%) and 4,846 low (2.0557%). High, very low and unknown counts are zero. This is a source-defined screening proxy; it does not establish annual wildfire probability, building damage or complete building-stock coverage.

Read the [Indicator Card](docs/INDICATOR_CARD.md), [Singapore pilot report](docs/SINGAPORE_PILOT.md) and [machine-readable result](results/singapore_summary.json).

## Reproduce

Python 3.12 was used. The raw Overture regional query extracts are retained locally, with hashes in the result manifest, and excluded from Git. The derived per-point result is included in this private repository. Overture public releases have limited retention; the analyst must preserve the pinned extracts for later exact replay.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-pilot.lock.txt
bash scripts/download_singapore.sh
.venv/bin/python scripts/run_singapore.py
.venv/bin/python -m pytest -q
```

The input manifest retains the three small public World Bank TIFFs. The technical PDF is a separately licensed inspection source and is not part of the code package. The source-only audit additionally expects that retained PDF; its URL is in `config/sources.json`.

## Interpretation

Each unique `building` ID contributes one point-on-surface; `building_part` is not queried. The point must be covered by the pinned Singapore territorial country feature. All three FWI return levels must be finite, positive and nondecreasing. Zero-support ambiguity and anomalous return levels stay unknown. Ordered thresholds are RP2>30 for high, otherwise RP10>20 for medium, otherwise RP30>15 for low, and otherwise very low on qualified support.

The 235,731 points occupy five coarse hazard cells. A second pixel reader/indexer agrees for all points, and centroid substitution changes no class. These computational checks share the source tags and points and do not validate physical fire risk. The land-clipped country feature retains 229,042 points; this boundary sensitivity is part of the result.

## Data attribution and code availability

See [DATA_ATTRIBUTION.md](DATA_ATTRIBUTION.md). No new open-source license is applied to BIT code. Raw source rights remain with their licensors.

Development takes place in the owner's private repository, [jianzbit/indicator-modelled-wildfire-hazard](https://github.com/jianzbit/indicator-modelled-wildfire-hazard). Source code, tests and pilot results are retained here and locally. Forge retains indicator registration and routing; the attempted commit consultation was unavailable because this personal repository is outside its tracked registry. No Forge challenge or submission approval is claimed. The automatically provisioned BIT repository has no code commits, and its initial result issue was withdrawn and closed after the user redirected the work. BIT integration remains deferred until review and consultation of the actual future BIT tree; no merge is authorized by this pilot alone.
