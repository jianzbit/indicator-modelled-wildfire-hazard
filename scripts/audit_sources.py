"""Audit the downloaded source layers. This script does not count buildings."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(root):
    manifest = json.loads((root / "config/sources.json").read_text())
    arrays, layers, grids = {}, [], []
    for source in manifest["rasters"]:
        path = root / source["path"]
        with Image.open(path) as im:
            array = np.array(im)
            scale = list(im.tag_v2[33550])
            tiepoint = list(im.tag_v2[33922])
            geokeys = list(im.tag_v2[34735])
            nodata = float(im.tag_v2[42113])
            grid = [list(im.size), scale, tiepoint, geokeys]
        rp = source["return_period_years"]
        arrays[rp] = array
        grids.append(grid)
        layers.append({
            **source, "sha256": fingerprint(path), "bytes": path.stat().st_size,
            "shape_rows_columns": list(array.shape), "dtype": str(array.dtype),
            "pixel_scale": scale, "model_tiepoint": tiepoint, "geokeys": geokeys,
            "declared_nodata": nodata,
            "declared_nodata_cells": int((array == nodata).sum()),
            "nonfinite_cells": int((~np.isfinite(array)).sum()),
            "negative_cells": int((array < 0).sum()),
            "zero_cells": int((array == 0).sum()),
            "positive_cells": int((array > 0).sum()),
            "min": float(array.min()), "max": float(array.max()),
        })
    if any(grid != grids[0] for grid in grids[1:]):
        raise ValueError("Source grids differ: align and review before any overlay.")
    size, scale, tiepoint, keys = grids[0]
    scalar_keys = {keys[i]: keys[i+3] for i in range(4, len(keys), 4) if keys[i+1] == 0 and keys[i+2] == 1}
    if scalar_keys.get(2048) != 4326 or scalar_keys.get(1025) != 1:
        raise ValueError("Expected geographic EPSG:4326 PixelIsArea source metadata.")
    west = tiepoint[3] - tiepoint[0]*scale[0]
    north = tiepoint[4] + tiepoint[1]*scale[1]
    positive = np.logical_and.reduce([np.isfinite(a) & (a > 0) for a in arrays.values()])
    any_positive = np.logical_or.reduce([a > 0 for a in arrays.values()])
    inversion_size = np.maximum(arrays[2] - arrays[10], arrays[10] - arrays[30])
    inversion = positive & (inversion_size > 0)
    qualified = positive & ~inversion
    high = qualified & (arrays[2] > 30)
    medium = qualified & ~high & (arrays[10] > 20)
    low = qualified & ~high & ~medium & (arrays[30] > 15)
    very_low = qualified & ~high & ~medium & ~low
    counts = {name: int(mask.sum()) for name, mask in {
        "high": high, "medium": medium, "low": low, "very_low": very_low,
        "unknown_under_proposed_strict_policy": ~qualified,
    }.items()}
    if sum(counts.values()) != arrays[2].size:
        raise ValueError("Classification does not partition the raster.")
    stac_path = root / manifest["overture"]["stac_snapshot"]
    catalog = json.loads(stac_path.read_text())
    releases = sorted(link["title"].split()[0] for link in catalog["links"] if link["rel"] == "child")
    if not releases or releases[-1] != manifest["overture"]["release"]:
        raise ValueError("Pinned Overture release differs from the retained STAC catalog.")
    return {
        "checked_on": manifest["checked_on"], "status": "source_audit_only",
        "buildings_processed": 0, "building_counts": None,
        "layers": layers,
        "grid": {"crs": "EPSG:4326", "pixel_is_area": True,
                 "bounds": [west, north-size[1]*scale[1], west+size[0]*scale[0], north],
                 "delivered_spacing_degrees": scale[:2],
                 "upstream_spacing_reported_degrees_lat_lon": [0.5, 0.66],
                 "resampling_method": "not_verified"},
        "joint_checks": {
            "all_positive_cells": int(positive.sum()),
            "mixed_zero_positive_support_cells": int((any_positive & ~positive).sum()),
            "positive_support_return_level_inversions": int(inversion.sum()),
            "inversions_larger_than_one_fwi_unit": int((positive & (inversion_size > 1)).sum()),
            "maximum_inversion_fwi_units": float(inversion_size[inversion].max()) if inversion.any() else 0,
            "threshold_equalities": {str(rp): int((arrays[rp] == threshold).sum())
                                     for rp, threshold in [(2, 30), (10, 20), (30, 15)]},
        },
        "raster_cell_counts_not_building_counts": counts,
        "proposed_policy": "Require all three positive finite values and nondecreasing return levels for the joint classification. Zero-support ambiguity and inversions remain unknown, with separate diagnostics; this is not a publisher-validated mask.",
        "other_sources": [
            {"path": manifest["technical_note"]["path"],
             "sha256": fingerprint(root / manifest["technical_note"]["path"])},
            {"path": manifest["overture"]["stac_snapshot"], "sha256": fingerprint(stac_path),
             "available_releases": releases, "latest": releases[-1]},
        ],
        "limitations": ["No building overlay executed.",
                        "Raster byte checks and class counts do not validate physical wildfire risk.",
                        "Water/arid masking and valid zero FWI cannot be separated from these bytes alone.",
                        "No independent source geolocation or modern fire-climate validation established."],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="review/source_audit.json")
    args = parser.parse_args()
    project_root = Path(__file__).resolve().parents[1]
    result = audit(project_root)
    output = project_root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"output": str(output), "status": result["status"],
                      "building_counts": result["building_counts"],
                      "joint_checks": result["joint_checks"]}))
