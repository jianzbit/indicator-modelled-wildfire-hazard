# Building Wildfire Atlas

Local interactive fire-weather map adapted from the owner's private extreme-heat atlas. It retains its country/city navigation, country counts and shares, neighbourhood building points, layer controls, record inspection/export, presentation/full-screen controls and shareable camera URL. The heat source project was read only and is unchanged.

The default view shows the completed CSIRO **composite fire-weather** classes and the verified global country totals. The 2-, 10- and 30-year options show continuous native **FWI** grids and the selected return-level value in the inspector. Country totals, point colours and filters remain composite in those views. These options introduce no single-period hazard bins or national single-period exposure estimates. FWI is dimensionless. This atlas does not estimate wildfire reach, building ignition, damage, or complete global building stock.

The display embeds all 219 source territorial country rows, the global unknown/unassigned/overlap reconciliation, all 192,240 delivered FWI cells and all 235,731 Singapore building IDs/coordinates/cells. Native spacing remains 0.5 degrees. The continuous FWI colour scale is a display ramp, not an additional official classification. Source composite thresholds and the positive/monotonic qualification policy are unchanged.

Country percentages use all retained mapped points, including unknowns. A country with entirely unknown hazard support displays an unavailable classified endpoint, rather than a zero-risk claim. The source-specific territorial codes and neutral English source names remain separate; no new country-membership or political precedence rule is applied. Natural Earth country shapes, city coordinates and the street map provide display/navigation context only.

Outside Singapore, original building points load automatically at zoom ≥15 and viewport ≤16 km². Requests use anonymous HTTP ranges on the pinned Overture release, full unclipped original polygons, and the JSTS interior point algorithm checked against Shapely/GEOS. Limits are 12 source fragments, 96 MB and 250,000 candidate geometries per request. Grey footprint tiles are inspection previews and are never counted. Request failures are shown, without substituting a different release. Source availability/retention applies; this is not a permanent production tile service.

## Build and open

The preparation step requires the retained, hash-locked country snapshot, Singapore result, source TIFFs and completed global outputs already used by this repository. Install the pinned atlas dependencies with a normal Node/npm installation:

```sh
npm ci --prefix atlas
.venv/bin/python scripts/build_atlas_data.py
.venv/bin/python scripts/build_atlas_site.py
.venv/bin/python scripts/serve_atlas.py --port 8790 --background
```

Open `http://127.0.0.1:8790/`. The server exposes only `atlas/output`, binds to loopback, and does not serve the repository or AWS configuration. It uses a different port from the existing reference maps. Background mode starts an independent process with its log/PID under ignored `tmp/` and returns only after the health endpoint responds. Repeating the command reuses the live atlas instead of spawning duplicates. This keeps the map available after the launching chat command ends; run it again after a computer restart. Omit `--background` for a foreground server that stops with Ctrl-C. `atlas/output/index.html` is also a standalone saved copy containing all scientific display payloads and workers; the street basemap is disabled when opened from a file, and other-country source points still need internet.

The build uses the pinned platform esbuild binary directly through Python, so it does not need Node in PATH once the dependencies are installed. The generated ~12.5 MB HTML, installed dependencies and temporary input/case assets are ignored by Git. Source, vendor snapshots, output hashes and QA receipts stay in this private repository.

## Validation

```sh
.venv/bin/python scripts/make_atlas_cases.py
node atlas/verify.mjs
node atlas/verify-live.mjs
python scripts/verify_atlas_live.py --extension-directory /path/to/retained/duckdb_extensions
```

The optional independent live check needs DuckDB with its matching httpfs extension, NumPy, Rasterio and Shapely. It does not change or rerun the national/global computation.

Receipts are in `review/atlas/`:

- `data-audit.json`: input hashes, complete native-class reconstruction, all country/diagnostic totals and the complete Singapore roundtrip.
- `engine-payload-audit.json`: 5,010 actual/synthetic GEOS point comparisons; native grid/seam cases; all 192,240 cell classes; all 235,731 Singapore IDs/cells/counts; strict threshold edges. Zero mismatches.
- `live-read-audit.json` and `live-window-validation.json`: actual pinned-source range reads, independently checked full Atlanta (192 points) and Toronto (25 points) windows, with exact IDs, positions, cells and classes.
- `browser-audit.json`: actual browser checks of country statistics, raw RP views, original point inspection, filters, unknown handling, export and URL restoration. Screenshots and a selected-record export are retained alongside it.
- `build-audit.json`: generated HTML and data hashes, with the precise scope of the build.

The current edition is local and owner private. No public/Sites hosting, new AWS instance, BIT transfer/merge, scientific approval or formal Forge repository certification is claimed. The private repository remains outside Forge's tracked repository registry.
