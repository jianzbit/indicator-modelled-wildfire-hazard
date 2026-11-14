"""The global DISTINCT check must retain all UUID bits and detect cross-file duplicates."""

import json
from pathlib import Path
import sys

import pyarrow as pa
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from audit_global_ids import audit_uuid_files, save_uuid_bytes


@pytest.mark.parametrize("duplicate", [False, True])
def test_exact_uuid_audit_including_zero_bytes_and_cross_file_duplicates(tmp_path, duplicate):
    a = "00000000-0000-0000-0000-000000000000"
    b = "00000000-0000-0000-0000-000000000001"
    c = "ffffffff-ffff-ffff-ffff-ffffffffffff"
    first = save_uuid_bytes(pa.array([c, a]), tmp_path / "first.bin")
    second = save_uuid_bytes(pa.array([b, a if duplicate else "00000000-0000-0000-0001-000000000000"]), tmp_path / "second.bin")
    audit = audit_uuid_files([first, second], tmp_path, 4, "identity")
    assert audit["status"] == ("failed" if duplicate else "passed")
    assert audit["exact_distinct_uuid_ids"] == (3 if duplicate else 4)
    assert audit["duplicate_extra_rows"] == int(duplicate)


def test_uuid_conversion_rejects_noncanonical_ids_and_audit_rejects_changed_parts(tmp_path):
    with pytest.raises(ValueError, match="canonical"):
        save_uuid_bytes(pa.array(["not-a-UUID"]), tmp_path / "bad.bin")
    part = save_uuid_bytes(pa.array(["00000000-0000-0000-0000-000000000000"]), tmp_path / "part.bin")
    (tmp_path / "part.bin").write_bytes(b"changed" * 2 + b"xx")
    with pytest.raises(ValueError, match="hash"):
        audit_uuid_files([part], tmp_path, 1, "identity")
