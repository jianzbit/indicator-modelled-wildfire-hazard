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


def audit_uuid_files(parts, directory, expected_rows, identity_sha256):
    """In-place sorting and exact adjacent comparison; no hash collision claim."""
    directory = Path(directory)
    if sum(part["rows"] for part in parts) != expected_rows:
        raise ValueError("ID parts do not cover every source building row.")
    if shutil.disk_usage(directory).free < expected_rows * 16 + 3 * 2**30:
        raise RuntimeError("Insufficient disk for the exact UUID sort; preserve source parts and retry with space.")
    started = time.monotonic()
    combined = directory / "global_uuid128.sorted.bin"
    with combined.open("wb") as output:
        for part in parts:
            source = directory / part["name"]
            if source.stat().st_size != part["bytes"]:
                raise ValueError("UUID part size differs from capture receipt.")
            digest = hashlib.sha256()
            with source.open("rb") as stream:
                for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
                    digest.update(block)
                    output.write(block)
            if digest.hexdigest() != part["sha256"]:
                raise ValueError("UUID part hash differs from source capture receipt.")
    if combined.stat().st_size != expected_rows * 16:
        raise ValueError("Combined UUID row count mismatch.")
    identifiers = np.memmap(combined, dtype=UUID_DTYPE, mode="r+")
    identifiers.sort(order=["high", "low"], kind="quicksort")
    identifiers.flush()
    duplicates = 0
    for start in range(1, len(identifiers), 1_000_000):
        stop = min(start + 1_000_000, len(identifiers))
        duplicates += int(np.count_nonzero(identifiers[start:stop] == identifiers[start - 1:stop - 1]))
    del identifiers
    result = {"status": "passed" if duplicates == 0 else "failed", "identity_sha256": identity_sha256,
        "source_rows": expected_rows, "exact_distinct_uuid_ids": expected_rows - duplicates,
        "duplicate_extra_rows": duplicates, "source_parts": len(parts),
        "conversion": "Canonical lowercase UUID strings mapped bijectively to their full 128 bits; no truncated/probabilistic hashes.",
        "method": "In-place structured 128-bit sort and exact adjacent equality comparison.",
        "elapsed_seconds": time.monotonic() - started,
        "parts_receipt_sha256": hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest(),
        "auditor_sha256": sha256(Path(__file__).resolve())}
    write_json(directory / "audit.json", result)
    return result
