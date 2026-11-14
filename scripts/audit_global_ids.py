"""Exactly audit cross-shard GERS uniqueness using fixed-width UUID bytes."""

import binascii
import hashlib
import json
from pathlib import Path
import shutil
import time

import numpy as np
import pyarrow.compute as pc

from global_preflight import write_json
from run_singapore import sha256

UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
UUID_DTYPE = np.dtype([("high", ">u8"), ("low", ">u8")])


def save_uuid_bytes(ids, path):
    """Validate a bijective canonical string-to-128-bit conversion."""
    if ids.null_count or not pc.all(pc.match_substring_regex(ids, UUID_PATTERN)).as_py():
        raise ValueError("Exact global ID audit requires canonical lowercase UUID strings.")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    digest = hashlib.sha256()
    with temporary.open("wb") as stream:
        for start in range(0, len(ids), 65536):
            data = binascii.unhexlify("".join(ids.slice(start, 65536).to_pylist()).replace("-", ""))
            digest.update(data)
            stream.write(data)
    if temporary.stat().st_size != len(ids) * 16:
        raise ValueError("UUID byte count mismatch.")
    temporary.replace(path)
    return {"name": path.name, "rows": len(ids), "bytes": len(ids) * 16, "sha256": digest.hexdigest()}


def distribute_uuid_blocks(blocks, destination, byte_position):
    """Partition by an actual UUID byte, retaining every bit and every row."""
    destination.mkdir()
    for block in blocks:
        if len(block) % 16:
            raise ValueError("UUID source block is not a whole number of identifiers.")
        if not block:
            continue
        prefixes = np.frombuffer(block, dtype=np.uint8).reshape(-1, 16)[:, byte_position]
        order = np.argsort(prefixes, kind="stable")
        ordered = np.frombuffer(block, dtype="V16")[order]
        keys = prefixes[order]
        boundaries = np.r_[0, np.flatnonzero(keys[1:] != keys[:-1]) + 1, len(keys)]
        for start, stop in zip(boundaries[:-1], boundaries[1:]):
            with (destination / f"{int(keys[start]):03d}.bin").open("ab") as stream:
                stream.write(ordered[start:stop].tobytes())
    return sorted(destination.glob("*.bin"))


def audit_uuid_files(parts, directory, expected_rows, identity_sha256, max_leaf_bytes=256 * 1024**2):
    """Exact radix partition and bounded-memory leaf sorts, including skew."""
    directory = Path(directory)
    if sum(part["rows"] for part in parts) != expected_rows:
        raise ValueError("ID parts do not cover every source building row.")
    if shutil.disk_usage(directory).free < expected_rows * 16 + 3 * 2**30:
        raise RuntimeError("Insufficient disk for exact UUID partitioning; preserve source parts and retry with space.")
    started = time.monotonic()
    buckets = directory / "uuid_sort_buckets"
    marker = directory / "uuid_sort_buckets.owner.json"
    if buckets.exists():
        if not marker.exists() or json.loads(marker.read_text()) != {"identity_sha256": identity_sha256}:
            raise ValueError("Existing sort scratch has an unknown owner; inspect before reuse.")
        shutil.rmtree(buckets)
    write_json(marker, {"identity_sha256": identity_sha256})
    def source_blocks():
        for part in parts:
            source = directory / part["name"]
            if source.stat().st_size != part["bytes"]:
                raise ValueError("UUID part size differs from capture receipt.")
            digest = hashlib.sha256()
            with source.open("rb") as stream:
                for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
                    digest.update(block)
                    yield block
            if digest.hexdigest() != part["sha256"]:
                raise ValueError("UUID part hash differs from source capture receipt.")
    roots = distribute_uuid_blocks(source_blocks(), buckets, 0)
    if sum(path.stat().st_size for path in roots) != expected_rows * 16:
        raise ValueError("Radix partition row count mismatch.")
    largest_leaf, maximum_depth, leaves = 0, 0, 0
    def count_duplicates(path, depth):
        nonlocal largest_leaf, maximum_depth, leaves
        size = path.stat().st_size
        maximum_depth = max(maximum_depth, depth)
        if size > max_leaf_bytes and depth < 16:
            if shutil.disk_usage(directory).free < size + 3 * 2**30:
                raise RuntimeError("Insufficient scratch space for a skewed UUID bucket.")
            def blocks():
                with path.open("rb") as stream:
                    yield from iter(lambda: stream.read(8 * 1024 * 1024), b"")
            children = distribute_uuid_blocks(blocks(), path.with_suffix(".buckets"), depth)
            if sum(child.stat().st_size for child in children) != size:
                raise ValueError("Recursive radix partition changed the row count.")
            path.unlink()
            return sum(count_duplicates(child, depth + 1) for child in children)
        if depth == 16 and size > max_leaf_bytes:
            # All sixteen bytes are equal, so all rows are the same UUID.
            path.unlink()
            return size // 16 - 1
        largest_leaf = max(largest_leaf, size)
        leaves += 1
        identifiers = np.fromfile(path, dtype=UUID_DTYPE)
        identifiers.sort(order=["high", "low"], kind="quicksort")
        duplicates = 0
        for start in range(1, len(identifiers), 1_000_000):
            stop = min(start + 1_000_000, len(identifiers))
            duplicates += int(np.count_nonzero(identifiers[start:stop] == identifiers[start - 1:stop - 1]))
        del identifiers
        path.unlink()
        return duplicates
    duplicates = sum(count_duplicates(path, 1) for path in roots)
    result = {"status": "passed" if duplicates == 0 else "failed", "identity_sha256": identity_sha256,
        "source_rows": expected_rows, "exact_distinct_uuid_ids": expected_rows - duplicates,
        "duplicate_extra_rows": duplicates, "source_parts": len(parts),
        "conversion": "Canonical lowercase UUID strings mapped bijectively to their full 128 bits; no truncated/probabilistic hashes.",
        "method": "Exact UUID-byte radix partition, bounded full-width 128-bit leaf sorts and adjacent equality comparison; different prefixes cannot share an ID.",
        "max_leaf_bytes_configured": max_leaf_bytes, "largest_sorted_leaf_bytes": largest_leaf,
        "radix_depth_max": maximum_depth, "sorted_leaves": leaves,
        "elapsed_seconds": time.monotonic() - started,
        "parts_receipt_sha256": hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest(),
        "auditor_sha256": sha256(Path(__file__).resolve())}
    write_json(directory / "audit.json", result)
    return result
