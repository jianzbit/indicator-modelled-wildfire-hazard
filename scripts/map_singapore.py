"""Render the audited Singapore points and native fire-weather grid offline."""

from collections import Counter
import json
import math
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "tmp/matplotlib"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon, Rectangle
from matplotlib.ticker import FuncFormatter
import numpy as np
import pyarrow.parquet as pq
import rasterio
import shapely
from pyproj import Transformer

from run_singapore import check_input_lock, classify, ordered_raster_paths, sample, sha256


COLORS = {"medium": "#cc7c18", "low": "#087e9c", "high": "#a32626", "very_low": "#4d865f", "unknown": "#858585"}


def polygons(geometry):
    if geometry.geom_type == "Polygon":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from polygons(part)


def main():
    result = json.loads((ROOT / "results/singapore_summary.json").read_text())
    verified = json.loads((ROOT / "review/computational_verification.json").read_text())
    for path, fingerprint in verified["output_sha256"].items():
        if sha256(ROOT / path) != fingerprint:
            raise ValueError("Map source differs from the audited result: " + path)
    check_input_lock(ROOT, json.loads((ROOT / "config/input_lock.json").read_text()))
    config = json.loads((ROOT / "config/sources.json").read_text())
    raster_paths = ordered_raster_paths(ROOT, config)
    table = pq.read_table(ROOT / "results/singapore_points.parquet", columns=["longitude", "latitude", "hazard_class"])
    lon, lat = table["longitude"].to_numpy(), table["latitude"].to_numpy()
    classes = np.asarray(table["hazard_class"].to_pylist())
    _, expected, _, _, _ = sample(lon, lat, raster_paths)
    if not np.array_equal(classes, expected):
        raise ValueError("Stored map classes disagree with the source-grid sampler.")
    actual_counts = Counter(classes)
    if any(actual_counts.get(k, 0) != v for k, v in result["summary"]["class_counts"].items()):
        raise ValueError("Map class counts do not match the audited summary.")

    boundary_path = ROOT / "data/source/singapore-region-division-areas.parquet"
    rows = pq.read_table(boundary_path, columns=["id", "geometry", "country", "subtype", "is_land", "is_territorial"]).to_pylist()
    country = next(shapely.from_wkb(r["geometry"]) for r in rows if r["id"] == result["boundary"]["feature_id"])
    lands = {r["country"]: shapely.from_wkb(r["geometry"]) for r in rows
             if r["subtype"] == "country" and r["is_land"] and r["country"] in ("SG", "MY", "ID")}
    if set(lands) != {"SG", "MY", "ID"} or not all(g.is_valid for g in lands.values()):
        raise ValueError("Expected valid sourced land geometry for geographic context.")
    projection = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    project = lambda geom: shapely.transform(geom, projection.transform, interleaved=False)
    x, y = projection.transform(lon, lat)
    with rasterio.open(raster_paths[0]) as src:
        affine = src.transform
    arrays = []
    for path in raster_paths:
        with rasterio.open(path) as src:
            array = src.read(1).astype(float)
            if src.nodata is not None:
                array[array == src.nodata] = np.nan
            arrays.append(array)
    field_classes = classify(np.column_stack([a.ravel() for a in arrays]))[0].reshape(arrays[0].shape)

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.labelcolor": "#454d55", "axes.edgecolor": "#c9d0d5", "text.color": "#22303c", "svg.fonttype": "none"})
    fig = plt.figure(figsize=(14, 8.6), facecolor="white")
    ax = fig.add_axes([0.055, 0.19, 0.635, 0.635])
    context = fig.add_axes([0.735, 0.48, 0.235, 0.30])
    legend_ax = fig.add_axes([0.735, 0.19, 0.245, 0.25]); legend_ax.axis("off")
    main_extent, context_extent = (103.54, 1.12, 104.14, 1.55), (103.50, 1.08, 104.64, 1.59)

    def draw(axis, extent, detail):
        west, south, east, north = extent
        clip = shapely.box(*extent)
        axis.set_facecolor("#edf3f6")
        for geom in lands.values():
            clipped = project(geom.intersection(clip))
            for poly in polygons(clipped):
                axis.add_patch(Polygon(np.asarray(poly.exterior.coords), facecolor="#f8f9f8", edgecolor="none", zorder=1))
        c0, c1 = math.floor((west-affine.c)/affine.a), math.floor((east-affine.c)/affine.a)
        r0, r1 = math.floor((affine.f-north)/-affine.e), math.floor((affine.f-south)/-affine.e)
        for row in range(r0, r1+1):
            for col in range(c0, c1+1):
                cell = shapely.box(affine.c+col*affine.a, affine.f+(row+1)*affine.e, affine.c+(col+1)*affine.a, affine.f+row*affine.e).intersection(clip)
                if cell.is_empty:
                    continue
                label = str(field_classes[row, col])
                for poly in polygons(project(cell)):
                    axis.add_patch(Polygon(np.asarray(poly.exterior.coords), facecolor=COLORS[label], edgecolor="#6f777b", linewidth=0.65, alpha=0.13, zorder=2))
        for geom in lands.values():
            for poly in polygons(project(geom.intersection(clip))):
                px, py = poly.exterior.xy
                axis.plot(px, py, color="#67756f", linewidth=0.75 if detail else 0.55, zorder=3)
        for poly in polygons(project(country.intersection(clip))):
            px, py = poly.exterior.xy
            axis.plot(px, py, color="#384951", linewidth=1.0 if detail else 0.8, linestyle=(0,(4,3)), zorder=3)
        for label in ["medium", "low", "high", "very_low", "unknown"]:
            mask = classes == label
            axis.scatter(x[mask], y[mask], s=0.75 if detail else 0.30, color=COLORS[label], alpha=0.65 if detail else 0.8,
                         edgecolors="none", rasterized=True, zorder=4)
        projected_bounds = project(clip).bounds
        axis.set_xlim(projected_bounds[0], projected_bounds[2]); axis.set_ylim(projected_bounds[1], projected_bounds[3])
        axis.set_aspect("equal")
        axis.xaxis.set_major_formatter(FuncFormatter(lambda v,pos:f"{v/1000:.0f}"))
        axis.yaxis.set_major_formatter(FuncFormatter(lambda v,pos:f"{v/1000:.0f}"))
        axis.tick_params(labelsize=9, length=3, color="#9ba7ad")
        if detail:
            axis.set_xlabel("UTM 48N easting (km)", labelpad=8)
            axis.set_ylabel("Northing (km)", labelpad=8)
            axis.annotate("Grid N", xy=(0.94,0.95), xytext=(0.94,0.84), xycoords="axes fraction", ha="center", fontsize=10,
                          arrowprops={"arrowstyle":"-|>","color":"#384951","lw":1.1})
            bar_x = projected_bounds[0]+0.07*(projected_bounds[2]-projected_bounds[0])
            bar_y = projected_bounds[1]+0.055*(projected_bounds[3]-projected_bounds[1])
            axis.plot([bar_x,bar_x+10000],[bar_y,bar_y],color="#22303c",lw=2.5,zorder=5)
            axis.text(bar_x+5000,bar_y+800,"10 km",ha="center",fontsize=9,zorder=6)
        else:
            axis.set_xticks([]); axis.set_yticks([])

    draw(ax, main_extent, True)
    draw(context, context_extent, False)
    ax.set_title("Main view", loc="left", pad=9, fontsize=11)
    context.set_title("Full Singapore territorial extent", loc="left", fontsize=10, pad=8)
    main_rect = project(shapely.box(*main_extent)).bounds
    context.add_patch(Rectangle((main_rect[0],main_rect[1]),main_rect[2]-main_rect[0],main_rect[3]-main_rect[1],facecolor="none",edgecolor="#52656e",linewidth=0.8,zorder=6))
    eastern = (lon > main_extent[2]) | (lon < main_extent[0]) | (lat < main_extent[1]) | (lat > main_extent[3])
    if eastern.any():
        context.scatter([x[eastern].mean()],[y[eastern].mean()],s=30,facecolors="none",edgecolors=COLORS["low"],lw=1.2,zorder=7)
        context.annotate(f"{int(eastern.sum())} eastern points",xy=(x[eastern].mean(),y[eastern].mean()),xytext=(-10,-28),textcoords="offset points",
                         ha="right",fontsize=9,arrowprops={"arrowstyle":"-","color":"#52656e","lw":0.8},zorder=8)
    for name, lonlat in [("MALAYSIA", (103.84,1.525)), ("SINGAPORE", (103.82,1.375))]:
        tx,ty=projection.transform(*lonlat)
        ax.text(tx,ty,name,ha="center",fontsize=10,color="#334951",zorder=7,
                bbox={"facecolor":"white","edgecolor":"none","alpha":0.84,"pad":2})
    handles = []
    for label in ["high", "medium", "low", "very_low", "unknown"]:
        count = result["summary"]["class_counts"][label]
        if not count:
            continue
        share = result["summary"]["class_percent_of_classified"].get(label)
        share_text = f"{share:.2f}%" if share is not None else "unclassified"
        handles.append(Line2D([],[],marker="o",linestyle="none",markersize=6,color=COLORS[label],label=f"{label.replace('_',' ').title()}  {count:,} ({share_text})"))
    handles += [Line2D([],[],color="#6f777b",lw=0.7,label="Native delivered FWI cell edge"),
                Line2D([],[],color="#384951",lw=1,linestyle=(0,(4,3)),label="Singapore territorial boundary"),
                Line2D([],[],color="#67756f",lw=0.8,label="Sourced land / coastline")]
    legend_ax.text(0,1,"Mapped building points",fontsize=11,weight="normal",transform=legend_ax.transAxes,va="top")
    legend_ax.legend(handles=handles,loc="upper left",bbox_to_anchor=(-0.03,0.88),frameon=False,fontsize=9.5,labelspacing=1.0,handlelength=2)
    zero_classes = " / ".join(k.replace('_',' ') for k,v in result["summary"]["class_counts"].items() if v == 0)
    zero_text = zero_classes.capitalize()+": 0\n" if zero_classes else ""
    legend_ax.text(0,-0.05,zero_text+"All points retained; no downsampling.",fontsize=9,color="#5c6b73",va="top",transform=legend_ax.transAxes,linespacing=1.5)
    fig.text(0.055,0.94,"Singapore | Buildings by modelled fire-weather class",fontsize=20,weight="normal")
    fig.text(0.055,0.895,f"{len(lon):,} mapped buildings  |  Overture {result['release']}  |  FWI climatology {result['hazard_baseline']}",fontsize=11,color="#596b75")
    fig.text(0.055,0.065,"Cell shading preserves the 0.5-degree delivered grid. Point locations do not imply building-scale hazard accuracy.",fontsize=10,color="#42545f")
    fig.text(0.055,0.035,"Sources: Overture Maps Foundation / OpenStreetMap contributors; World Bank / CSIRO FWI.  Projection: EPSG:32648.  Research proxy, not damage probability.",fontsize=8.6,color="#65747d")
    outputs = [ROOT/"results/singapore_fire_weather_map.png", ROOT/"results/singapore_fire_weather_map.svg"]
    for output in outputs:
        fig.savefig(output,dpi=260,facecolor="white",metadata={"Creator":"Singapore reviewed pilot map"})
        if output.suffix == ".svg":
            output.write_text("\n".join(line.rstrip() for line in output.read_text().splitlines())+"\n")
    plt.close(fig)
    provenance = {"projection":"EPSG:32648", "all_points":len(lon), "main_view_points":int((~eastern).sum()), "eastern_context_points":int(eastern.sum()),
        "downsampling":False,"class_counts":result["summary"]["class_counts"], "point_sha256":sha256(ROOT/"results/singapore_points.parquet"),
        "boundary_sha256":sha256(boundary_path),"script_sha256":sha256(Path(__file__)),"matplotlib":matplotlib.__version__,
        "outputs":{p.name:sha256(p) for p in outputs},"source_scope":"Native delivered weather-class grid, sourced land/territory outlines and complete audited point inventory. No new hazard or building estimate."}
    (ROOT/"results/singapore_map_provenance.json").write_text(json.dumps(provenance,indent=2)+"\n")
    print(json.dumps(provenance))


if __name__ == "__main__":
    main()
