"""Pin the public Overture inventory and size a bounded-memory global run."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import pyarrow.compute as pc
import pyarrow.fs as pafs
import pyarrow.parquet as pq

from run_singapore import ROOT, sha256, validate_geoparquet

BUCKET = "overturemaps-us-west-2"
REGION = "us-west-2"


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def public_inventory(release, theme, feature_type):
    prefix = f"release/{release}/theme={theme}/type={feature_type}/"
    namespace = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
    files, token = [], None
    while True:
        query = {"list-type": "2", "prefix": prefix}
        if token:
            query["continuation-token"] = token
        url = f"https://{BUCKET}.s3.{REGION}.amazonaws.com/?" + urllib.parse.urlencode(query)
        with urllib.request.urlopen(url, timeout=60) as response:
            document = ET.fromstring(response.read())
        for item in document.findall("s:Contents", namespace):
            key = item.findtext("s:Key", namespaces=namespace)
            if key.endswith(".parquet"):
                files.append({"key": key,
                    "bytes": int(item.findtext("s:Size", namespaces=namespace)),
                    "etag": item.findtext("s:ETag", namespaces=namespace).strip('"'),
                    "last_modified": item.findtext("s:LastModified", namespaces=namespace)})
        token = document.findtext("s:NextContinuationToken", namespaces=namespace)
        if not token:
            break
    if not files or len({item["key"] for item in files}) != len(files):
        raise ValueError("Empty or duplicate public source inventory.")
    return {"release": release, "bucket": BUCKET, "region": REGION,
        "listed_at_utc": datetime.now(timezone.utc).isoformat(), "prefix": prefix,
        "file_count": len(files), "total_bytes": sum(item["bytes"] for item in files),
        "files": sorted(files, key=lambda item: item["key"])}


def filesystem():
    return pafs.S3FileSystem(anonymous=True, region=REGION, connect_timeout=15, request_timeout=90)


def inspect_file(entry, s3):
    path = BUCKET + "/" + entry["key"]
    if s3.get_file_info(path).size != entry["bytes"]:
        raise ValueError("Remote source size changed: " + path)
    parquet = pq.ParquetFile(path, filesystem=s3, pre_buffer=False)
    validate_geoparquet_schema(parquet.schema_arrow)
    metadata = parquet.metadata
    compressed = {"id": 0, "geometry": 0}
    for row_group in range(metadata.num_row_groups):
        group = metadata.row_group(row_group)
        for column in range(group.num_columns):
            chunk = group.column(column)
            if chunk.path_in_schema in compressed:
                compressed[chunk.path_in_schema] += chunk.total_compressed_size
    return {**entry, "rows": metadata.num_rows, "row_groups": metadata.num_row_groups,
        "metadata_bytes": metadata.serialized_size, "projected_compressed_bytes": compressed}


def validate_geoparquet_schema(schema):
    # Use exactly the pilot's CRS/edge validator without writing remote bytes.
    from pyproj import CRS
    metadata = json.loads((schema.metadata or {}).get(b"geo", b"{}"))
    column = metadata.get("columns", {}).get("geometry", {})
    crs = column.get("crs", "OGC:CRS84")
    if (metadata.get("primary_column") != "geometry" or column.get("encoding") != "WKB"
            or column.get("edges", "planar") != "planar" or crs is None
            or not CRS.from_user_input(crs).equals(CRS.from_epsg(4326), ignore_axis_order=True)):
        raise ValueError("Unsupported GeoParquet geometry/CRS/edges.")


def building_manifest(directory, release, workers):
    inventory_path = directory / "overture_building_inventory.json"
    if not inventory_path.exists():
        write_json(inventory_path, public_inventory(release, "buildings", "building"))
    inventory = json.loads(inventory_path.read_text())
    if inventory["release"] != release:
        raise ValueError("Inventory release mismatch.")
    s3 = filesystem()
    cache = directory / "metadata"
    cache.mkdir(parents=True, exist_ok=True)
    files, pending = [], []
    for index, entry in enumerate(inventory["files"]):
        receipt = cache / f"{index:05d}.json"
        if receipt.exists():
            value = json.loads(receipt.read_text())
            if any(value.get(key) != entry[key] for key in ("key", "bytes", "etag")):
                raise ValueError("Metadata cache differs from pinned inventory.")
            files.append(value)
        else:
            pending.append((index, entry))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(inspect_file, entry, s3): index for index, entry in pending}
        for future in as_completed(futures):
            value = future.result()
            write_json(cache / f"{futures[future]:05d}.json", value)
            files.append(value)
            if len(files) % 32 == 0:
                print(json.dumps({"metadata_files_completed": len(files), "total": len(inventory["files"])}), flush=True)
    files.sort(key=lambda item: item["key"])
    manifest = {"release": release, "bucket": BUCKET, "region": REGION,
        "inventory_sha256": sha256(inventory_path), "file_count": len(files),
        "rows": sum(item["rows"] for item in files),
        "total_bytes": sum(item["bytes"] for item in files),
        "projected_compressed_bytes": {name: sum(item["projected_compressed_bytes"][name] for item in files)
            for name in ("id", "geometry")},
        "remote_identity": "Pinned release/key/size/ETag; multipart ETag is not a SHA-256 content digest.",
        "files": files}
    write_json(directory / "building_manifest.json", manifest)
    print(json.dumps({key: value for key, value in manifest.items() if key != "files"}), flush=True)


def country_snapshot(directory, release):
    import pyarrow as pa
    inventory_path = directory / "overture_division_inventory.json"
    if not inventory_path.exists():
        write_json(inventory_path, public_inventory(release, "divisions", "division_area"))
    inventory = json.loads(inventory_path.read_text())
    if inventory["release"] != release:
        raise ValueError("Division inventory release mismatch.")
    s3, tables, reads = filesystem(), [], []
    cache = directory / "country_parts"
    cache.mkdir(exist_ok=True)
    for index, entry in enumerate(inventory["files"]):
        cached = cache / f"{index:03d}.parquet"
        cached_receipt = cached.with_suffix(".json")
        if cached.exists() and cached_receipt.exists():
            receipt = json.loads(cached_receipt.read_text())
            if any(receipt.get(key) != entry[key] for key in ("key", "bytes", "etag")) or sha256(cached) != receipt["snapshot_sha256"]:
                raise ValueError("Country cache differs from pinned source.")
            tables.append(pq.read_table(cached))
            reads.append(receipt)
            continue
        parquet = pq.ParquetFile(BUCKET + "/" + entry["key"], filesystem=s3, pre_buffer=True)
        validate_geoparquet_schema(parquet.schema_arrow)
        selected_groups, file_tables, offset = [], [], 0
        flags = parquet.read(columns=["subtype", "is_territorial"], use_threads=False)
        all_mask = pc.and_(pc.equal(flags["subtype"], "country"), pc.equal(flags["is_territorial"], True))
        for group in range(parquet.num_row_groups):
            count = parquet.metadata.row_group(group).num_rows
            mask = all_mask.slice(offset, count)
            offset += count
            if not pc.any(mask).as_py():
                continue
            table = parquet.read_row_group(group, columns=["id", "division_id", "country", "geometry", "names"], use_threads=False)
            file_tables.append(table.filter(mask))
            selected_groups.append(group)
        if file_tables:
            file_table = pa.concat_tables(file_tables)
        else:
            file_table = parquet.read_row_group(0, columns=["id", "division_id", "country", "geometry", "names"], use_threads=False).slice(0, 0)
        pq.write_table(file_table, cached, compression="zstd")
        receipt = {**entry, "country_row_groups": selected_groups, "snapshot_sha256": sha256(cached)}
        write_json(cached_receipt, receipt)
        tables.append(file_table)
        reads.append(receipt)
        print(json.dumps({"country_files_completed": len(reads), "total": len(inventory["files"]),
            "country_features": sum(table.num_rows for table in tables)}), flush=True)
    if not tables:
        raise ValueError("No territorial country features found.")
    table = pa.concat_tables(tables)
    if pc.count_distinct(table["id"]).as_py() != len(table):
        raise ValueError("Duplicate country feature IDs.")
    output = directory / "country_territories.parquet"
    pq.write_table(table, output, compression="zstd")
    validate_geoparquet(output)
    write_json(directory / "country_snapshot.json", {"release": release,
        "selection": "division_area subtype=country AND is_territorial=true", "features": len(table),
        "path": output.name, "bytes": output.stat().st_size, "sha256": sha256(output),
        "inputs": reads})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="2026-10-21.0")
    parser.add_argument("--directory", type=Path, default=ROOT / "data/source/global")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--countries", action="store_true")
    args = parser.parse_args()
    if args.countries:
        country_snapshot(args.directory, args.release)
    else:
        building_manifest(args.directory, args.release, args.workers)


if __name__ == "__main__":
    main()
