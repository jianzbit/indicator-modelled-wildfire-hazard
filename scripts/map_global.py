"""Render one source-integrated global exposure map and native-grid exports."""

import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, BoundaryNorm
from matplotlib.lines import Line2D
import numpy as np
import pyarrow.parquet as pq
import rasterio
from rasterio.transform import from_origin
import shapely

from run_global import GLOBAL_COLUMNS, GLOBAL_NORTH, GLOBAL_ROWS, GLOBAL_WEST, RESOLUTION
from run_singapore import CLASSES, ROOT, sha256
from global_preflight import write_json

COLORS = ["#b3262e", "#e89427", "#287da5", "#b5c2bb", "#7d63a4"]
TITLES = ["High", "Medium", "Low", "Very low", "Unknown"]


def render(directory, countries_path, allow_partial=False):
    summary = json.loads((directory / "summary.json").read_text())
    identity = json.loads((directory / "identity.json").read_text())
    if not summary["complete"] and not allow_partial:
        raise ValueError("Global exposure map requires all source shards; --allow-partial explicitly labels a diagnostic preview.")
    if summary["complete"] and identity.get("global_cross_file_distinct_strategy") == "full_uuid128_exact_sort" and summary["global_cross_file_distinct_audit"] != "passed":
        raise ValueError("Final cloud map requires the promised exact global ID audit to pass.")
    if sha256(countries_path) != identity["countries_sha256"]:
        raise ValueError("Map country context differs from the actual run.")
    with np.load(directory / "counts.npz", allow_pickle=False) as data:
        counts, classes = data["cells"], data["hazard_classes"]
        country_counts = data["countries"]
    if counts.shape != (GLOBAL_ROWS, GLOBAL_COLUMNS) or classes.shape != counts.shape:
        raise ValueError("Unexpected native-offset global counting grid.")
    actual = np.bincount(classes.ravel(), weights=counts.ravel(), minlength=5).astype(np.int64)
    expected = np.array([summary["class_counts"][name] for name in CLASSES])
    if not np.array_equal(actual, expected) or not np.array_equal(actual, country_counts.sum(axis=0)):
        raise ValueError("Map counts disagree with saved global/country summaries.")
    title = "Global | Buildings by modelled fire-weather class"
    if not summary["complete"]:
        title = "PARTIAL RUN | " + title
    fig = plt.figure(figsize=(16, 10), facecolor="white")
    ax = fig.add_axes([0.045, 0.29, 0.91, 0.59])
    ax.set_facecolor("#f2f6f7")
    country_table = pq.read_table(countries_path, columns=["geometry"])
    for geometry in shapely.from_wkb(country_table["geometry"].to_numpy(zero_copy_only=False), on_invalid="ignore"):
        if geometry is None or not geometry.is_valid:
            continue
        simplified = shapely.simplify(geometry, 0.05, preserve_topology=True)
        for part in shapely.get_parts(simplified):
            if part.geom_type != "Polygon":
                continue
            coordinates = np.asarray(part.exterior.coords)
            jumps = np.abs(np.diff(coordinates[:, 0], prepend=coordinates[0, 0])) > 180
            coordinates = coordinates.copy()
            coordinates[jumps] = np.nan
            ax.plot(coordinates[:, 0], coordinates[:, 1], color="#aab3b5", linewidth=0.25, zorder=1)
    display = np.ma.masked_where(counts == 0, classes)
    cmap = ListedColormap(COLORS)
    norm = BoundaryNorm(np.arange(-0.5, 5.5), cmap.N)
    ax.imshow(display, origin="upper", extent=[GLOBAL_WEST, GLOBAL_WEST + 360, -90.25, GLOBAL_NORTH],
        interpolation="nearest", cmap=cmap, norm=norm, zorder=2, aspect="auto")
    # The native offset first column crosses the antimeridian. Show its eastern
    # portion as well without adding a second count anywhere in the tables.
    ax.imshow(display[:, :1], origin="upper", extent=[GLOBAL_WEST + 360, GLOBAL_WEST + 360.5, -90.25, GLOBAL_NORTH],
        interpolation="nearest", cmap=cmap, norm=norm, zorder=2, aspect="auto")
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.set_xticks(np.arange(-180, 181, 60))
    ax.set_yticks(np.arange(-90, 91, 30))
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.grid(color="#d8dfe2", linewidth=0.4, alpha=0.6)
    fig.text(0.045, 0.94, title, fontsize=20, color="#22333f")
    fig.text(0.045, 0.902,
        f"{summary['retained_mapped_building_points']:,} mapped points | Overture {summary['release']} | FWI baseline 1981-2016",
        fontsize=12, color="#5c6f78")
    handles = [Line2D([], [], marker="s", linestyle="", markersize=10, color=color,
        label=f"{title}: {summary['class_counts'][name]:,}")
        for name, title, color in zip(CLASSES, TITLES, COLORS)]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.18), ncol=5,
        frameon=False, fontsize=10)
    coverage = summary["classification_coverage_percent"]
    fig.text(0.045, 0.15, f"Classification coverage: {coverage:.2f}% of retained mapped points. Unoccupied cells are uncoloured.", fontsize=10)
    fig.text(0.045, 0.12, "Source-defined combination: RP2 FWI >30 high; otherwise RP10 >20 medium; otherwise RP30 >15 low; otherwise very low.", fontsize=10)
    fig.text(0.045, 0.09, "Native delivered 0.5-degree cells. Outlines: Overture territorial countries (display simplification only).", fontsize=10)
    id_note = "Exact cross-shard GERS ID audit passed." if summary["global_cross_file_distinct_audit"] == "passed" else "Upstream GERS uniqueness assumed across shards."
    fig.text(0.045, 0.06, "Exploratory weather-hazard exposure. " + id_note + " Not burned area or building damage.", fontsize=10)
    if not summary["complete"]:
        fig.text(0.045, 0.025, f"PARTIAL: {summary['completed_shards']}/{summary['total_shards']} completed shards; not representative global totals.", fontsize=11, color="#b3262e")
    else:
        fig.text(0.045, 0.025, "Sources: Overture Maps Foundation / upstream contributors; World Bank / CSIRO. Private research staging; review pending.", fontsize=9)
    png = directory / "global_fire_weather_exposure.png"
    svg = directory / "global_fire_weather_exposure.svg"
    fig.savefig(png, dpi=180, facecolor="white")
    fig.savefig(svg, facecolor="white")
    plt.close(fig)
    rows, columns = np.nonzero(counts)
    with (directory / "cell_counts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["native_raster_row", "native_raster_column", "hazard_class", "mapped_points"])
        writer.writerows((int(row - 30), int(col), CLASSES[int(classes[row, col])], int(counts[row, col]))
            for row, col in zip(rows, columns))
    native_counts = counts[30:297]
    if native_counts.max() > np.iinfo(np.uint32).max:
        raise ValueError("Native cell counts exceed uint32 export capacity.")
    profile = {"driver": "GTiff", "height": 267, "width": 720, "count": 1,
        "crs": "EPSG:4326", "transform": from_origin(-180.3125, 75.25, 0.5, 0.5), "compress": "deflate"}
    count_path = directory / "global_building_counts_native_grid.tif"
    with rasterio.open(count_path, "w", dtype="uint32", **profile) as destination:
        destination.write(native_counts.astype(np.uint32), 1)
        destination.update_tags(scope="Native delivered FWI footprint only; outside-footprint mapped points remain in CSV/summary as unknown.",
            outside_native_footprint_points=str(int(counts.sum() - native_counts.sum())))
    class_path = directory / "global_fire_weather_classes_native_grid.tif"
    with rasterio.open(class_path, "w", dtype="uint8", **profile) as destination:
        destination.write(classes[30:297], 1)
        destination.update_tags(class_codes=json.dumps(dict(enumerate(CLASSES))),
            scope="Qualified source-integrated weather-hazard classes; unknown=4; no building damage probability.")
    outputs = [png, svg, directory / "cell_counts.csv", count_path, class_path]
    write_json(directory / "map_provenance.json", {"complete": summary["complete"],
        "summary_sha256": sha256(directory / "summary.json"), "counts_sha256": sha256(directory / "counts.npz"),
        "renderer_sha256": sha256(Path(__file__).resolve()), "countries_sha256": sha256(countries_path),
        "outputs": [{"name": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)} for path in outputs]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "results/global")
    parser.add_argument("--countries", type=Path, default=ROOT / "data/source/global/country_territories.parquet")
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    render(args.directory, args.countries, args.allow_partial)


if __name__ == "__main__":
    main()
