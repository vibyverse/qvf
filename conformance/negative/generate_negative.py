#!/usr/bin/env python3
"""Generate the QVF negative (must-fail) conformance corpus.

Writes one small ``.qvf`` per validation rule next to this file, each paired
with a ``.expected.json`` naming the finding code(s) a conforming validator must
report (spec § 6, Appendix B). Every archive is a minimal *valid* archive with
exactly one defect, so it isolates one check.

The archives are built byte by byte with :mod:`zipfile` — deliberately **not**
with the reference writer, which refuses to produce them. Like the positive
corpus they are frozen test vectors: commit them, and regenerate only to extend
the set (zlib versions may change the compressed bytes, never the verdict).

Archives that exercise a resource cap stay tiny by naming a deliberately
lowered cap in their ``expected.json`` (``"limits": {...}``); the runner passes
those limits to the validator. With the default limits such an archive is
valid, which is the point: it proves the cap, not the archive, is what fails.

Run:  python generate_negative.py
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import struct
import warnings
import zipfile
import zlib
from typing import Any, Callable, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = HERE

_PROGRAM = "qvf-conformance"
_VERSION = "0.1.0"
_STORED = zipfile.ZIP_STORED
_DEFLATED = zipfile.ZIP_DEFLATED

WATER = {
    "atoms": [
        {"symbol": "O", "position": [0.0, 0.0, 0.1173], "atomic_number": 8},
        {"symbol": "H", "position": [0.0, 0.7572, -0.4692], "atomic_number": 1},
        {"symbol": "H", "position": [0.0, -0.7572, -0.4692], "atomic_number": 1},
    ],
    "pbc": [False, False, False],
    "lattice_vectors": None,
}


# --- building blocks ---------------------------------------------------------

def _json(obj: Any) -> bytes:
    return json.dumps(obj, indent=1).encode("utf-8")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_member(path: str, data: bytes) -> dict:
    return {"path": path, "format": "json", "sha256": _sha(data)}


def binary_member(path: str, data: bytes, dtype: str, shape: list) -> dict:
    return {"path": path, "format": "binary", "dtype": dtype, "shape": shape,
            "sha256": _sha(data)}


def opaque_member(path: str, data: bytes) -> dict:
    return {"path": path, "format": "binary", "sha256": _sha(data)}


class Archive:
    """A manifest plus ZIP entries, written in order (manifest STOREd last)."""

    def __init__(self, calculation: str) -> None:
        self.manifest: dict = {
            "qvf_version": 1,
            "source": {"program": _PROGRAM, "version": _VERSION,
                       "calculation": calculation},
            "sections": [],
        }
        self.entries: list[tuple[str, bytes, int]] = []
        self.manifest_bytes: Optional[bytes] = None   # override (broken JSON)
        self.include_manifest = True

    def add_entry(self, name: str, data: bytes, method: int = _DEFLATED) -> None:
        self.entries.append((name, data, method))

    def add_section(self, section: dict, files: dict[str, bytes]) -> dict:
        self.manifest["sections"].append(section)
        for name, data in files.items():
            self.add_entry(name, data)
        return section

    def add_structure(self, sid: str = "structure",
                      path: str = "structure/structure.json",
                      payload: Any = None) -> dict:
        data = _json(WATER if payload is None else payload)
        return self.add_section(
            {"id": sid, "kind": "structure",
             "members": {"structure": json_member(path, data)}},
            {path: data})

    def to_bytes(self) -> bytes:
        entries = list(self.entries)
        if self.include_manifest:
            mf = (self.manifest_bytes if self.manifest_bytes is not None
                  else _json(self.manifest))
            entries.append(("manifest.json", mf, _STORED))
        buf = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")      # zipfile warns on duplicates
            with zipfile.ZipFile(buf, "w") as zf:
                for name, data, method in entries:
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = method
                    info.create_system = 3
                    info.external_attr = 0o644 << 16
                    zf.writestr(info, data, compress_type=method, compresslevel=9)
        return buf.getvalue()


def base_archive() -> Archive:
    """The valid archive every negative case starts from (one water structure)."""
    a = Archive("negative-base")
    a.add_structure()
    return a


def _vendor(a: Archive, sid: str, role: str, path: str, data: bytes,
            fmt: str = "json", **section_extra: Any) -> dict:
    if fmt == "json":
        member = json_member(path, data)
    else:
        member = binary_member(path, data, "uint8", [len(data)])
    return a.add_section({"id": sid, "kind": f"x_test.{sid}",
                          "members": {role: member}, **section_extra},
                         {path: data})


def _nested(depth: int) -> bytes:
    return b"[" * depth + b"]" * depth


def _patch_declared_size(zip_bytes: bytes, name: str, new_size: int) -> bytes:
    """Rewrite one entry's uncompressed size in its local header and central
    directory record (the CRC is left alone)."""
    out = bytearray(zip_bytes)
    raw_name = name.encode("utf-8")
    patched = 0
    for sig, size_off, name_len_off, name_off in (
            (b"PK\x03\x04", 22, 26, 30), (b"PK\x01\x02", 24, 28, 46)):
        pos = out.find(sig)
        while pos != -1:
            n = struct.unpack_from("<H", out, pos + name_len_off)[0]
            if bytes(out[pos + name_off:pos + name_off + n]) == raw_name:
                struct.pack_into("<I", out, pos + size_off, new_size)
                patched += 1
            pos = out.find(sig, pos + 4)
    assert patched == 2, patched
    return bytes(out)


# --- cases -------------------------------------------------------------------
# Each case returns (archive bytes, description, expected findings, limits).

Case = Callable[[], tuple]
CASES: dict[str, Case] = {}


def case(name: str) -> Callable[[Case], Case]:
    def register(fn: Case) -> Case:
        CASES[name] = fn
        return fn
    return register


def _err(*codes: str) -> list[dict]:
    return [{"code": c, "severity": "error"} for c in codes]


# Container rules (new in this revision of spec § 6).

@case("zip_duplicate_entry")
def _():
    a = base_archive()
    a.entries.insert(0, ("structure/structure.json", _json({"atoms": []}),
                         _DEFLATED))
    return (a.to_bytes(),
            "structure/structure.json occurs twice in the ZIP with different "
            "bytes; readers disagree on which entry wins (spec § 2.1).",
            _err("E_ZIP_DUPLICATE_ENTRY"), None)


def _bad_path_case(path: str, what: str):
    a = Archive("bad-path")
    a.add_structure(path=path)
    return (a.to_bytes(), f"Member path {path!r} {what} (spec § 2.1).",
            _err("E_MEMBER_PATH"), None)


@case("path_backslash")
def _():
    return _bad_path_case("structure\\structure.json", "uses a backslash")


@case("path_drive_letter")
def _():
    return _bad_path_case("C:/structure/structure.json",
                          "begins with a drive letter")


@case("path_absolute")
def _():
    return _bad_path_case("/structure/structure.json", "begins with '/'")


@case("path_dotdot")
def _():
    return _bad_path_case("structure/../../structure.json",
                          "contains a '..' segment")


@case("json_too_large")
def _():
    a = base_archive()
    _vendor(a, "blob", "data", "x_test/blob.json",
            _json({"values": list(range(600))}))
    return (a.to_bytes(),
            "A JSON member larger than the JSON size cap (lowered to 2 KiB "
            "here; the reference value is 256 MiB).",
            _err("E_JSON_TOO_LARGE"), {"max_json_bytes": 2048})


@case("json_too_deep")
def _():
    a = base_archive()
    _vendor(a, "deep", "data", "x_test/deep.json", _nested(100))
    return (a.to_bytes(),
            "A JSON member nesting 100 arrays, over the depth cap of 64.",
            _err("E_JSON_TOO_DEEP"), None)


@case("manifest_too_deep")
def _():
    a = base_archive()
    a.manifest["provenance"] = {"x_nested": json.loads(_nested(70))}
    return (a.to_bytes(),
            "manifest.json nests 72 levels deep (70 arrays inside provenance), "
            "over the depth cap of 64.",
            _err("E_JSON_TOO_DEEP"), None)


@case("member_too_large")
def _():
    a = base_archive()
    _vendor(a, "big", "data", "x_test/big.bin",
            bytes(range(256)) * 16, fmt="binary")
    return (a.to_bytes(),
            "A 4 KiB member over the per-member size cap (lowered to 2 KiB "
            "here; the reference value is 8 GiB).",
            _err("E_MEMBER_TOO_LARGE"), {"max_member_bytes": 2048})


@case("total_too_large")
def _():
    a = base_archive()
    for k in range(3):
        _vendor(a, f"part{k}", "data", f"x_test/part{k}.bin",
                bytes(range(256)) * 8, fmt="binary")
    return (a.to_bytes(),
            "Members that are each under the member cap but together expand "
            "past the total cap (lowered to 4 KiB here; the reference value "
            "is 64 GiB).",
            _err("E_TOTAL_TOO_LARGE"), {"max_total_bytes": 4096})


@case("compression_ratio")
def _():
    a = base_archive()
    _vendor(a, "zeros", "data", "x_test/zeros.bin", bytes(65536), fmt="binary")
    return (a.to_bytes(),
            "A 64 KiB run of zeros deflated to well under 1 KiB: a ratio over "
            "the explicit application cap (100 with a 4 KiB exemption floor here). "
            "The default ratio policy is disabled; this is valid QVF.",
            _err("E_COMPRESSION_RATIO"),
            {"max_ratio": 100, "ratio_exempt_bytes": 4096})


def _crc_mismatch(method):
    a = Archive("crc-mismatch")
    data = bytes(4096)
    _vendor(a, "data", "data", "x_test/data.bin", data, fmt="binary")
    del a.manifest["sections"][0]["members"]["data"]["sha256"]
    a.entries = [(name, body, method) for name, body, _ in a.entries]
    raw = bytearray(a.to_bytes())
    for signature, offset in ((b"PK\x03\x04", 14), (b"PK\x01\x02", 16)):
        at = raw.index(signature)
        crc = struct.unpack_from("<I", raw, at + offset)[0]
        struct.pack_into("<I", raw, at + offset, crc ^ 1)
    return (bytes(raw),
            "A member without SHA-256 whose valid payload has a wrong ZIP CRC-32.",
            _err("E_ZIP_UNREADABLE"), None)


@case("crc_mismatch_stored")
def _():
    return _crc_mismatch(_STORED)


@case("crc_mismatch_deflated")
def _():
    return _crc_mismatch(_DEFLATED)


@case("entry_size_understated")
def _():
    a = base_archive()
    data = bytes((i * 7) % 251 for i in range(8192))
    _vendor(a, "liar", "data", "x_test/liar.bin", data, fmt="binary")
    return (_patch_declared_size(a.to_bytes(), "x_test/liar.bin", 1024),
            "A member whose ZIP headers declare 1 KiB uncompressed while its "
            "data inflates to 8 KiB: a reader must not inflate past the "
            "declared size, so the entry is unreadable.",
            _err("E_ZIP_UNREADABLE"), None)


def _patch_crc(zip_bytes: bytes, name: str, crc: int) -> bytes:
    """Rewrite one entry's CRC-32 in its local header and central record."""
    out = bytearray(zip_bytes)
    raw_name = name.encode("utf-8")
    for sig, crc_off, name_len_off, name_off in (
            (b"PK\x03\x04", 14, 26, 30), (b"PK\x01\x02", 16, 28, 46)):
        pos = out.find(sig)
        while pos != -1:
            n = struct.unpack_from("<H", out, pos + name_len_off)[0]
            if bytes(out[pos + name_off:pos + name_off + n]) == raw_name:
                struct.pack_into("<I", out, pos + crc_off, crc)
            pos = out.find(sig, pos + 4)
    return bytes(out)


@case("entry_inflates_past_size")
def _():
    a = base_archive()
    data = bytes((i * 7) % 251 for i in range(8192))
    head = data[:1024]
    member = opaque_member("x_test/liar.bin", head)
    a.add_section({"id": "liar", "kind": "x_test.liar", "members": {"data": member}},
                  {"x_test/liar.bin": data})
    raw = _patch_declared_size(a.to_bytes(), "x_test/liar.bin", 1024)
    return (_patch_crc(raw, "x_test/liar.bin", zlib.crc32(head)),
            "A member whose ZIP headers declare 1 KiB uncompressed, with the "
            "CRC-32 and sha256 of the first 1 KiB, while its DEFLATE stream "
            "goes on to 8 KiB: the entry does not end at its declared size, "
            "so it is unreadable even though a reader that stops there sees "
            "matching checksums (spec § 2.1, § 6.1).",
            _err("E_ZIP_UNREADABLE"), None)


@case("entry_size_overstated")
def _():
    a = base_archive()
    data = _json({"note": "x" * 1000})
    _vendor(a, "short", "data", "x_test/short.json", data)
    return (_patch_declared_size(a.to_bytes(), "x_test/short.json", 2 * len(data)),
            "A JSON member whose ZIP headers declare twice the bytes its "
            "DEFLATE stream holds; CRC-32 and sha256 match the bytes there "
            "are. An entry that inflates to less than its declared size is "
            "unreadable (spec § 6.1).",
            _err("E_ZIP_UNREADABLE"), None)


@case("entry_size_impossible")
def _():
    a = base_archive()
    data = bytes(4096)
    member = opaque_member("x_test/claim.bin", data)
    a.add_section({"id": "claim", "kind": "x_test.claim", "members": {"data": member}},
                  {"x_test/claim.bin": data})
    return (_patch_declared_size(a.to_bytes(), "x_test/claim.bin", 2 ** 31),
            "A member of a few compressed bytes whose ZIP headers declare 2 GiB "
            "uncompressed, under the 8 GiB per-member cap but far beyond what "
            "DEFLATE can expand those bytes to (about 1032:1). A reader must "
            "refuse it without allocating the declared size (spec § 2.1, § 6.1).",
            _err("E_ZIP_UNREADABLE"), None)


@case("compression_method_unsupported")
def _():
    a = base_archive()
    name, data, _method = a.entries[0]
    a.entries[0] = (name, data, zipfile.ZIP_BZIP2)
    return (a.to_bytes(),
            "The structure member is a well-formed bzip2 entry (ZIP method 12) "
            "with correct CRC-32 and sha256. QVF members are STORE or DEFLATE "
            "only (spec § 2.1), so the entry is unreadable even to a reader "
            "whose ZIP library could decode it.",
            _err("E_ZIP_UNREADABLE"), None)


def _patch_end_record(zip_bytes: bytes, offset: int, value: int) -> bytes:
    """Rewrite one 16-bit field of the end of central directory record."""
    out = bytearray(zip_bytes)
    end = out.rindex(b"PK\x05\x06")
    struct.pack_into("<H", out, end + offset, value)
    return bytes(out)


@case("zip_multi_volume")
def _():
    a = base_archive()
    return (_patch_end_record(a.to_bytes(), 4, 1),
            "The end of central directory record names disk 1: a split, "
            "multi-volume ZIP, which no QVF reader supports (spec § 2.1).",
            _err("E_ZIP_UNREADABLE"), None)


@case("orphan_member")
def _():
    a = base_archive()
    a.add_entry("stale/old_structure.json", _json(WATER))
    return (a.to_bytes(),
            "A ZIP entry no manifest member references (the by-product of an "
            "in-place update): a warning only, the archive stays valid.",
            [{"code": "W_ORPHAN_MEMBER", "severity": "warning"}], None)


# Member size and byte order (spec § 2.2, § 4.2). A duplicated entry name
# other than manifest.json is zip_duplicate_entry above.

@case("member_size_mismatch")
def _():
    a = base_archive()
    member = a.manifest["sections"][0]["members"]["structure"]
    data = _json(WATER)
    member["size"] = len(data) + 8
    return (a.to_bytes(),
            "The structure member declares a size 8 bytes larger than the "
            "uncompressed size its ZIP entry records; sha256 and payload are "
            "otherwise correct. A validator compares size with the central "
            "directory before reading the member (spec § 4.2).",
            _err("E_BINARY_SIZE"), None)


@case("byte_order_big")
def _():
    a = base_archive()
    a.manifest["byte_order"] = "big"
    return (a.to_bytes(),
            "A root byte_order of 'big': 'little' is the only byte order of "
            "QVF v1 (spec § 2.2), and the JSON Schema rejects any other value. "
            "Only a validator with a JSON Schema engine detects this; one "
            "without (it reports W_SCHEMA_SKIPPED) accepts the archive, while "
            "the reference readers refuse to open it.",
            _err("E_SCHEMA"), None)


@case("reserved_id_auto_open")
def _():
    a = Archive("reserved-id")
    a.add_structure(sid="auto_open")
    return (a.to_bytes(),
            "A section id 'auto_open', a reserved viewer_defaults key "
            "(spec § 3.1).",
            _err("E_RESERVED_ID"), None)


@case("reserved_id_bookmarks")
def _():
    a = Archive("reserved-id")
    a.add_structure(sid="bookmarks")
    return (a.to_bytes(),
            "A section id 'bookmarks', a reserved viewer_defaults key "
            "(spec § 3.1).",
            _err("E_RESERVED_ID"), None)


# Pre-existing checks, each with a stable code now.

@case("not_a_zip")
def _():
    return (b"This file is not a ZIP archive.\n",
            "Not a ZIP archive at all.", _err("E_ZIP_UNREADABLE"), None)


@case("manifest_missing")
def _():
    a = base_archive()
    a.include_manifest = False
    return (a.to_bytes(), "A ZIP archive without manifest.json.",
            _err("E_MANIFEST_MISSING"), None)


@case("manifest_json_invalid")
def _():
    a = base_archive()
    a.manifest_bytes = b'{"qvf_version": 1, "source": '
    return (a.to_bytes(), "manifest.json is truncated, invalid JSON.",
            _err("E_MANIFEST_JSON"), None)


@case("manifest_json_nan")
def _():
    a = base_archive()
    text = _json(a.manifest).decode("utf-8")
    a.manifest_bytes = text.replace('"qvf_version": 1', '"qvf_version": NaN', 1).encode()
    return (a.to_bytes(),
            "manifest.json holds the bare token NaN, which some JSON parsers "
            "accept as an extension but RFC 8259 JSON does not have.",
            _err("E_MANIFEST_JSON"), None)


@case("manifest_json_utf16")
def _():
    a = base_archive()
    a.manifest_bytes = _json(a.manifest).decode("utf-8").encode("utf-16")
    return (a.to_bytes(),
            "manifest.json is valid JSON encoded as UTF-16 with a byte order "
            "mark; a manifest parses as UTF-8 JSON (spec § 6).",
            _err("E_MANIFEST_JSON"), None)


@case("version_unsupported")
def _():
    a = base_archive()
    a.manifest["qvf_version"] = 3
    return (a.to_bytes(), "qvf_version 3, an unknown major version.",
            _err("E_VERSION"), None)


@case("source_empty")
def _():
    a = base_archive()
    a.manifest["source"]["program"] = ""
    return (a.to_bytes(), "source.program is empty.", _err("E_SOURCE"), None)


@case("section_malformed")
def _():
    a = base_archive()
    a.manifest["sections"].append(42)
    return (a.to_bytes(), "A sections entry that is not an object.",
            _err("E_SECTION_MALFORMED"), None)


@case("section_id_duplicate")
def _():
    a = base_archive()
    a.add_structure(path="structure/second.json")
    return (a.to_bytes(), "Two sections share the id 'structure'.",
            _err("E_SECTION_ID_DUPLICATE"), None)


@case("kind_unknown")
def _():
    a = base_archive()
    data = _json({"x": 1})
    a.add_section({"id": "bogus", "kind": "volume.bogus",
                   "members": {"data": json_member("bogus/data.json", data)}},
                  {"bogus/data.json": data})
    return (a.to_bytes(), "A non-vendor kind that is not canonical.",
            _err("E_KIND_UNKNOWN"), None)


@case("critical_undeclared")
def _():
    a = base_archive()
    _vendor(a, "ecp", "data", "x_test/ecp.json", _json({"core": 2}),
            critical=True)
    return (a.to_bytes(),
            "A critical vendor section whose namespace x_test is not declared "
            "in root extensions (spec § 7.4).",
            _err("E_CRITICAL_UNDECLARED"), None)


@case("member_malformed")
def _():
    a = base_archive()
    a.manifest["sections"][0]["members"]["bonds"] = {"format": "json"}
    return (a.to_bytes(), "A member spec without a path.",
            _err("E_MEMBER_MALFORMED"), None)


@case("member_missing")
def _():
    a = base_archive()
    a.manifest["sections"][0]["members"]["bonds"] = json_member(
        "structure/bonds.json", _json({"pairs": []}))
    return (a.to_bytes(), "A declared member path absent from the ZIP.",
            _err("E_MEMBER_MISSING"), None)


@case("sha256_mismatch")
def _():
    a = base_archive()
    a.manifest["sections"][0]["members"]["structure"]["sha256"] = _sha(b"other")
    return (a.to_bytes(), "A member whose bytes do not match its sha256.",
            _err("E_SHA256_MISMATCH"), None)


@case("json_invalid")
def _():
    a = Archive("json-invalid")
    data = b'{"atoms": ['
    a.add_section({"id": "structure", "kind": "structure",
                   "members": {"structure": json_member(
                       "structure/structure.json", data)}},
                  {"structure/structure.json": data})
    return (a.to_bytes(), "A JSON member that is not valid JSON.",
            _err("E_JSON_INVALID"), None)


@case("dtype_unknown")
def _():
    a = base_archive()
    data = bytes(6)
    a.add_section({"id": "atom_properties", "kind": "atom_properties",
                   "members": {"mulliken_charge": binary_member(
                       "atom_properties/q.bin", data, "float16", [3])}},
                  {"atom_properties/q.bin": data})
    return (a.to_bytes(), "A binary member with an unknown dtype.",
            _err("E_DTYPE"), None)


@case("binary_size")
def _():
    a = base_archive()
    data = struct.pack("<2d", -0.68, 0.34)
    a.add_section({"id": "atom_properties", "kind": "atom_properties",
                   "members": {"mulliken_charge": binary_member(
                       "atom_properties/q.bin", data, "float64", [3])}},
                  {"atom_properties/q.bin": data})
    return (a.to_bytes(),
            "A float64 [3] member that stores 16 bytes instead of 24.",
            _err("E_BINARY_SIZE"), None)


@case("run_record_utf8")
def _():
    a = base_archive()
    log = b"\xff\xfe not UTF-8\n"
    a.add_section({"id": "run_record", "kind": "run.record", "program": "t",
                   "members": {"log": opaque_member("run_record/log.txt", log)}},
                  {"run_record/log.txt": log})
    return (a.to_bytes(), "A run.record log that does not decode as UTF-8.",
            _err("E_UTF8"), None)


@case("files_index")
def _():
    a = base_archive()
    log = b"done\n"
    files = _json({"attachment.restart": {"filename": "restart.chk"}})
    a.add_section({"id": "run_record", "kind": "run.record", "program": "t",
                   "members": {
                       "log": opaque_member("run_record/log.txt", log),
                       "files": json_member("run_record/files.json", files)}},
                  {"run_record/log.txt": log, "run_record/files.json": files})
    return (a.to_bytes(),
            "A run.record files index naming a role with no member.",
            _err("E_FILES_INDEX"), None)


@case("ref_unresolved")
def _():
    a = base_archive()
    wp = _json({"waypoints": [{"frame": 0, "label": "reactant"}]})
    a.add_section({"id": "waypoints", "kind": "reaction.waypoints",
                   "trajectory_ref": "trajectory",
                   "members": {"waypoints": json_member("reaction/wp.json", wp)}},
                  {"reaction/wp.json": wp})
    return (a.to_bytes(),
            "reaction.waypoints.trajectory_ref names a section that does not "
            "exist.", _err("E_REF_UNRESOLVED"), None)


@case("structure_periodicity")
def _():
    payload = dict(WATER)
    del payload["pbc"]
    payload["lattice_vectors"] = [[5.0, 0, 0], [0, 5.0, 0], [0, 0, 5.0]]
    a = Archive("periodicity")
    a.add_structure(payload=payload)
    return (a.to_bytes(),
            "A structure payload with lattice_vectors but no pbc (spec § 5.1).",
            _err("E_STRUCTURE_PERIODICITY"), None)


@case("structure_occupancy_range")
def _():
    payload = json.loads(json.dumps(WATER))
    payload["atoms"][0].update({"alt_loc": "A", "occupancy": 1.5})
    a = Archive("occupancy")
    a.add_structure(payload=payload)
    return (a.to_bytes(),
            "A structure atom with alt_loc A and occupancy 1.5; occupancy is a "
            "fraction from 0 to 1 (spec § 5.1, Biomolecular atom identity).",
            _err("E_PAYLOAD_SCHEMA"), None)



@case("structure_helix_class_on_sheet")
def _():
    a = Archive("secondary structure")
    section = a.add_structure()
    section["secondary_structure"] = [
        {"type": "sheet", "chain": "A", "start_seq": 1, "end_seq": 3, "helix_class": 1}]
    return (a.to_bytes(),
            "A sheet secondary-structure range with a helix_class, which applies "
            "only to helix ranges (spec § 5.1, Secondary-structure ranges). Only a "
            "validator with a JSON Schema engine detects this; one without (it "
            "reports W_SCHEMA_SKIPPED) accepts the archive.",
            _err("E_SCHEMA"), None)

# Member payloads that break their $defs definition (spec § 5.4, § 5.7). The
# expected E_PAYLOAD_SCHEMA is a schema-engine code (Appendix B): a validator
# without a JSON Schema engine reports W_SCHEMA_SKIPPED instead and need not
# reject these archives, so the runners require the code only from a validator
# that ran the schema check.

def _payload_case(kind: str, sid: str, role: str, payload: Any) -> Archive:
    a = base_archive()
    path = f"{sid}/{role}.json"
    data = _json(payload)
    a.add_section({"id": sid, "kind": kind,
                   "members": {role: json_member(path, data)}}, {path: data})
    return a


@case("spectrum_length_mismatch")
def _():
    a = _payload_case("spectra.ir", "spectra_ir", "spectrum",
                      {"frequencies": [1595.0, 3657.0, 3756.0],
                       "intensities": [67.0, 4.0]})
    return (a.to_bytes(),
            "A spectra.ir payload with three frequencies but two intensities; "
            "the arrays must have one length (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("qtaim_point_type")
def _():
    a = _payload_case("topology.qtaim", "qtaim", "critical_points",
                      {"points": [{"type": "bond",
                                   "position": [0.0, 0.5788, -0.3149],
                                   "rho": 0.3653, "atom_pair": [0, 1]}]})
    return (a.to_bytes(),
            "A topology.qtaim critical point of type 'bond'; the type is one "
            "of bcp, rcp, ccp, ncp (spec § 5.7).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("scf_history_unknown_key")
def _():
    a = _payload_case("scf_history", "scf_history", "iterations",
                      {"iterations": [{"iter": 1, "energy": -75.9}]})
    return (a.to_bytes(),
            "An scf_history iteration that names its energy 'energy' instead "
            "of 'energy_eh': the strict payload rejects the unknown key and "
            "misses the required one (spec § 5.7).",
            _err("E_PAYLOAD_SCHEMA"), None)


# Payload definitions (spec § 5, § 6). Only a validator with a JSON Schema
# engine reports E_PAYLOAD_SCHEMA; one without (it reports W_SCHEMA_SKIPPED)
# must find nothing else wrong with these archives.

def _volume_density(a: Archive, grid: Any) -> dict:
    g = _json(grid)
    data = struct.pack("<64f", *([0.125] * 64))
    return a.add_section(
        {"id": "rho", "kind": "volume.density",
         "members": {"grid": json_member("volumes/rho_grid.json", g),
                     "data": binary_member("volumes/rho.dat", data, "float32",
                                           [4, 4, 4])}},
        {"volumes/rho_grid.json": g, "volumes/rho.dat": data})


def _wavefunction(a: Archive, basis: Any, mo_metadata: Any,
                  unrestricted: bool = False) -> dict:
    b, m = _json(basis), _json(mo_metadata)
    c = struct.pack("<4d", 1.0, 0.0, 0.0, 1.0)
    members = {"basis": json_member("wf/basis.json", b),
               "mo_metadata": json_member("wf/mo_metadata.json", m)}
    files = {"wf/basis.json": b, "wf/mo_metadata.json": m}
    roles = (("mo_coefficients_alpha", "mo_coefficients_beta") if unrestricted
             else ("mo_coefficients",))
    for role in roles:
        members[role] = binary_member(f"wf/{role}.dat", c, "float64", [2, 2])
        files[f"wf/{role}.dat"] = c
    return a.add_section({"id": "wf", "kind": "wavefunction.gto",
                          "members": members}, files)


_H2_BASIS = {"structure_ref": "structure", "pure": True, "n_ao": 2,
             "shells": [{"center": 1, "l": 0, "exponents": [1.24],
                         "coefficients": [1.0]},
                        {"center": 2, "l": 0, "exponents": [1.24],
                         "coefficients": [1.0]}]}


@case("payload_grid_shape")
def _():
    a = base_archive()
    _volume_density(a, {"origin": [-1.0, -1.0, -1.0],
                        "voxel_vectors": [[0.5, 0.0, 0.0], [0.0, 0.5, 0.0],
                                          [0.0, 0.0, 0.5]],
                        "shape": [4, 4]})
    return (a.to_bytes(),
            "A volume.density grid whose shape has two entries instead of "
            "three ($defs/VolumeGridPayload, spec § 5.2).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("payload_basis_exponent")
def _():
    a = base_archive()
    basis = json.loads(json.dumps(_H2_BASIS))
    basis["shells"][1]["exponents"] = [-1.24]
    _wavefunction(a, basis, {"n_mo": 2, "n_ao": 2, "spin": "restricted",
                             "orbital_kind": "canonical",
                             "energies": [-0.58, 0.67],
                             "occupations": [2.0, 0.0]})
    return (a.to_bytes(),
            "A wavefunction.gto basis shell with a negative primitive exponent "
            "($defs/BasisPayload, spec § 5.3).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("payload_mo_metadata_shape")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, {"n_ao": 2, "spin": "unrestricted",
                                 "orbital_kind": "canonical",
                                 "energies": [-0.58, 0.67],
                                 "occupations": [1.0, 0.0]},
                  unrestricted=True)
    return (a.to_bytes(),
            "An unrestricted mo_metadata that carries the restricted shape "
            "(top-level energies and occupations) instead of alpha and beta "
            "objects ($defs/MoMetadataPayload, spec § 5.3).",
            _err("E_PAYLOAD_SCHEMA"), None)


# --- driver ------------------------------------------------------------------

@case("bands_spin_mismatch")
def _():
    a = base_archive()
    kpath = _json({"n_spin": 1, "n_kpoints": 2, "n_bands": 2})
    eig = struct.pack("<4d", -1.0, 1.0, -0.5, 1.5)          # [1, 2, 2]
    proj = struct.pack("<8d", *([0.5] * 8))                 # [2, 2, 2, 1]
    a.add_section({"id": "bands", "kind": "bands", "members": {
        "kpath": json_member("bands/kpath.json", kpath),
        "eigenvalues": binary_member("bands/eigenvalues.bin", eig, "float64",
                                     [1, 2, 2]),
        "projections": binary_member("bands/projections.bin", proj, "float64",
                                     [2, 2, 2, 1])}},
        {"bands/kpath.json": kpath, "bands/eigenvalues.bin": eig,
         "bands/projections.bin": proj})
    return (a.to_bytes(),
            "A bands section whose rank-4 projections carry n_spin 2 while its "
            "eigenvalues carry n_spin 1 (spec § 5.6).",
            _err("E_MEMBER_MALFORMED"), None)


def _dos_projected(channels: Any, n_channels: int, n_spin: int = 0) -> Archive:
    """A dos.projected section with three energy points, n_channels rows of
    projections and the given channels field (None: no field). With n_spin
    the projections carry the spin axis and the section states n_spin."""
    a = base_archive()
    energies = struct.pack("<3d", -1.0, 0.0, 1.0)
    count = 3 * n_channels * (n_spin or 1)
    proj = struct.pack(f"<{count}d", *([0.5] * count))
    shape = [n_spin, n_channels, 3] if n_spin else [n_channels, 3]
    section = {"id": "dos_projected", "kind": "dos.projected", "members": {
        "energies": binary_member("dos_projected/energies.bin", energies,
                                  "float64", [3]),
        "projections": binary_member("dos_projected/projections.bin", proj,
                                     "float64", shape)}}
    if n_spin:
        section["n_spin"] = n_spin
    if channels is not None:
        section["channels"] = channels
    a.add_section(section, {"dos_projected/energies.bin": energies,
                            "dos_projected/projections.bin": proj})
    return a


@case("dos_projected_channels_empty")
def _():
    return (_dos_projected([], 2).to_bytes(),
            "A dos.projected section whose channels is an empty array beside "
            "two rows of projections: the projected DOS names no channel "
            "(spec § 5.6). A warning only, the archive stays valid.",
            [{"code": "W_DOS_CHANNELS_EMPTY", "severity": "warning"}], None)


@case("dos_projected_no_channel_rows")
def _():
    return (_dos_projected(None, 0).to_bytes(),
            "A dos.projected section without a channels field whose "
            "projections have the shape [0, 3]: a channel axis of length 0 "
            "(spec § 5.6). A warning only, the archive stays valid.",
            [{"code": "W_DOS_CHANNELS_EMPTY", "severity": "warning"}], None)


@case("dos_projected_spin_no_channel_rows")
def _():
    return (_dos_projected(None, 0, n_spin=2).to_bytes(),
            "A spin-polarised dos.projected section whose projections have the "
            "shape [2, 0, 3]: the channel axis, the second of three, has "
            "length 0 (spec § 5.6). A warning only, the archive stays valid.",
            [{"code": "W_DOS_CHANNELS_EMPTY", "severity": "warning"}], None)


@case("eos_model_unknown")
def _():
    a = base_archive()
    vols = struct.pack("<3d", 90.0, 100.0, 110.0)
    energies = struct.pack("<3d", -5.1, -5.2, -5.15)
    fit = _json({"model": "spline", "V0": 100.0, "E0": -5.2, "B0": 74.0,
                 "B0_prime": 4.0})
    a.add_section({"id": "eos", "kind": "equation_of_state", "members": {
        "volumes": binary_member("eos/volumes.bin", vols, "float64", [3]),
        "energies": binary_member("eos/energies.bin", energies, "float64", [3]),
        "fit": json_member("eos/fit.json", fit)}},
        {"eos/volumes.bin": vols, "eos/energies.bin": energies,
         "eos/fit.json": fit})
    return (a.to_bytes(),
            "An equation_of_state fit payload whose model is not one of the "
            "models of spec § 5.6. Only a validator with a JSON Schema engine "
            "detects this; one without (it reports W_SCHEMA_SKIPPED) accepts "
            "the archive.",
            _err("E_PAYLOAD_SCHEMA"), None)


# Declared units (spec § 4.3). An unknown unit name is the warning
# W_UNIT_UNKNOWN in every validator; the schema also types it, so a validator
# with a JSON Schema engine adds E_PAYLOAD_SCHEMA and rejects the archive.

_GRID = {"origin": [-1.0, -1.0, -1.0],
         "voxel_vectors": [[0.5, 0.0, 0.0], [0.0, 0.5, 0.0], [0.0, 0.0, 0.5]],
         "shape": [4, 4, 4]}


@case("unit_unknown")
def _():
    a = base_archive()
    _volume_density(a, {**_GRID, "units": {"origin": "bohr",
                                           "data": "electrons_per_bohr3"}})
    return (a.to_bytes(),
            "A volume.density grid whose units object declares "
            "'electrons_per_bohr3', which is not a unit name of spec § 4.3. "
            "Every validator warns (W_UNIT_UNKNOWN); one with a JSON Schema "
            "engine also rejects the payload (E_PAYLOAD_SCHEMA), while one "
            "without accepts the archive with the warning.",
            [{"code": "W_UNIT_UNKNOWN", "severity": "warning"}]
            + _err("E_PAYLOAD_SCHEMA"), None)


@case("unit_contradicts_fixed")
def _():
    a = base_archive()
    _volume_density(a, {**_GRID, "units": {"origin": "angstrom"}})
    return (a.to_bytes(),
            "A volume.density grid that declares units.origin 'angstrom', a "
            "unit name that contradicts the bohr spec § 4.3 fixes for the grid "
            "origin. Only a validator with a JSON Schema engine detects this; "
            "one without accepts the archive.",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("unit_compound_unknown")
def _():
    a = base_archive()
    _volume_density(a, {**_GRID, "units": {"origin": "bohr",
                                           "data": "e_per_angstrom3"}})
    return (a.to_bytes(),
            "A volume.density grid whose units object declares "
            "'e_per_angstrom3'. It follows the spelling rule of the compound "
            "unit names, but the vocabulary of spec § 4.3 is a closed list and "
            "does not hold it, so it is not a unit name. Every validator warns "
            "(W_UNIT_UNKNOWN), and one with a JSON Schema engine also rejects "
            "the payload (E_PAYLOAD_SCHEMA).",
            [{"code": "W_UNIT_UNKNOWN", "severity": "warning"}]
            + _err("E_PAYLOAD_SCHEMA"), None)


@case("unit_compound_contradicts_fixed")
def _():
    a = base_archive()
    _properties(a, "properties.elastic", "elastic", {
        "stiffness": _cubic_stiffness(), "units": {"compliance": "gpa"}})
    return (a.to_bytes(),
            "A properties.elastic payload that declares units.compliance "
            "'gpa', a unit name that contradicts the gpa-1 spec § 5.13 fixes "
            "for the compliance. Only a validator with a JSON Schema engine "
            "detects this. One without accepts the archive.",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("unit_grid_data_contradicts_kind")
def _():
    a = base_archive()
    _volume_density(a, {**_GRID, "units": {"origin": "bohr",
                                           "data": "hartree_per_e"}})
    return (a.to_bytes(),
            "A volume.density grid that declares units.data 'hartree_per_e', "
            "a unit name that contradicts the e_per_bohr3 spec § 4.3 fixes for "
            "volume.density data. The grid payload is shared by every volume "
            "kind, so the schema accepts it, and every validator reports the "
            "semantic finding E_UNIT_CONTRADICTED, with or without a JSON "
            "Schema engine.",
            _err("E_UNIT_CONTRADICTED"), None)

# Energy derivatives and the root energies block (spec § 3.6, § 5.10, § 5.11).

@case("forces_atom_count")
def _():
    a = base_archive()
    grad = struct.pack("<6d", 0.0, 0.0, 0.0025, 0.0, 0.0016, -0.0013)  # [2, 3]
    meta = _json({"structure_ref": "structure", "convention": "gradient"})
    a.add_section({"id": "forces", "kind": "forces", "members": {
        "gradient": binary_member("forces/gradient.bin", grad, "float64", [2, 3]),
        "meta": json_member("forces/meta.json", meta)}},
        {"forces/gradient.bin": grad, "forces/meta.json": meta})
    return (a.to_bytes(),
            "A forces gradient with 2 rows for a 3-atom structure named by "
            "meta.structure_ref; gradient must be [n_atoms, 3] (spec § 5.10).",
            _err("E_MEMBER_MALFORMED"), None)


@case("hessian_not_square")
def _():
    a = base_archive()
    matrix = struct.pack("<54d", *([0.0] * 54))                 # [9, 6]
    a.add_section({"id": "hessian", "kind": "hessian", "members": {
        "matrix": binary_member("hessian/matrix.bin", matrix, "float64", [9, 6])}},
        {"hessian/matrix.bin": matrix})
    return (a.to_bytes(),
            "A hessian matrix of shape [9, 6]; it must be the square [3N, 3N] "
            "(spec § 5.11).",
            _err("E_MEMBER_MALFORMED"), None)


@case("energies_inconsistent")
def _():
    a = base_archive()
    a.manifest["provenance"] = {
        "method": "rhf", "scf_energy": {"value": -74.9659011, "units": "hartree"}}
    a.manifest["energies"] = {
        "total": {"value": -74.9600000, "units": "hartree"}, "method": "rhf"}
    return (a.to_bytes(),
            "energies.total, stated for the method provenance.method names, "
            "differs from provenance.scf_energy by 5.9e-3 hartree; the two "
            "must agree within 1e-8 hartree (spec § 3.6).",
            _err("E_ROOT_INCONSISTENT"), None)

# Volumes (spec § 5.2): periodic grids against the cell of their structure, the
# data shape of the 4-D kinds, and a series axis against its slabs.

_CUBIC_CELL = {"atoms": [{"symbol": "Na", "position": [0.0, 0.0, 0.0],
                          "atomic_number": 11}],
               "pbc": [True, True, True],
               "lattice_vectors": [[4.0, 0.0, 0.0], [0.0, 4.0, 0.0],
                                   [0.0, 0.0, 4.0]]}
# One lattice step of the 4 Å cell over four points, in bohr (4 x 1.8897261246 / 4).
_CHGCAR_STEP = 1.8897261246


def _periodic_grid(voxel_vectors: list, includes_endpoint: bool) -> Archive:
    a = Archive("negative-periodic-grid")
    a.add_structure(payload=_CUBIC_CELL)
    _volume_density(a, {"origin": [0.0, 0.0, 0.0], "voxel_vectors": voxel_vectors,
                        "shape": [4, 4, 4], "periodic": [True, True, True],
                        "includes_endpoint": includes_endpoint})
    return a


def _volume_4d(a: Archive, kind: str, shape: list,
               axis: Optional[dict] = None) -> dict:
    n = 1
    for d in shape:
        n *= d
    data = struct.pack(f"<{n}f", *([0.25] * n))
    spatial = shape[1:] if kind == "volume.series" else shape[:3]
    g = _json({"origin": [-1.0, -1.0, -1.0],
               "voxel_vectors": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                                 [0.0, 0.0, 1.0]],
               "shape": spatial})
    members = {"grid": json_member("volumes/v_grid.json", g),
               "data": binary_member("volumes/v.dat", data, "float32", shape)}
    files = {"volumes/v_grid.json": g, "volumes/v.dat": data}
    if axis is not None:
        ax = _json(axis)
        members["axis"] = json_member("volumes/v_axis.json", ax)
        files["volumes/v_axis.json"] = ax
    return a.add_section({"id": "v", "kind": kind, "members": members}, files)


@case("volume_periodic_span")
def _():
    a = _periodic_grid([[_CHGCAR_STEP, 0.0, 0.0], [0.0, _CHGCAR_STEP, 0.0],
                        [0.0, 0.0, 1.9]], False)
    return (a.to_bytes(),
            "A volume.density grid periodic on all three axes of a 4 Å cubic "
            "cell, CHGCAR style (includes_endpoint false), whose third voxel "
            "vector times shape[2] is 7.6 bohr instead of the 7.5589 bohr of "
            "lattice row 2: a periodic grid must span its cell within 1e-6 "
            "relative (spec § 5.2).",
            _err("E_MEMBER_MALFORMED"), None)


@case("volume_endpoint_count")
def _():
    step = [[_CHGCAR_STEP, 0.0, 0.0], [0.0, _CHGCAR_STEP, 0.0],
            [0.0, 0.0, _CHGCAR_STEP]]
    a = _periodic_grid(step, True)
    return (a.to_bytes(),
            "A periodic volume.density grid with the CHGCAR-style point count "
            "(voxel_vectors[a] x shape[a] is the 4 Å cell) that declares "
            "includes_endpoint true, under which voxel_vectors[a] x "
            "(shape[a] - 1) must span the cell: the silent cube/CHGCAR mix-up "
            "the endpoint rule exists to catch (spec § 5.2).",
            _err("E_MEMBER_MALFORMED"), None)


@case("volume_series_axis_length")
def _():
    a = base_archive()
    _volume_4d(a, "volume.series", [3, 2, 2, 2],
               {"kind": "time", "values": [0.0, 10.0], "units": "fs"})
    return (a.to_bytes(),
            "A volume.series whose data holds 3 slabs but whose axis has 2 "
            "values; the axis needs one value per slab (spec § 5.2).",
            _err("E_MEMBER_MALFORMED"), None)


@case("volume_vector_trailing_axis")
def _():
    a = base_archive()
    _volume_4d(a, "volume.vector", [2, 2, 2, 2])
    return (a.to_bytes(),
            "A volume.vector whose data is [2, 2, 2, 2]; a vector field is "
            "[nx, ny, nz, 3] (spec § 5.2). A validator with a JSON Schema "
            "engine also reports E_SCHEMA.",
            _err("E_MEMBER_MALFORMED", "E_SCHEMA"), None)

# atom_properties roles (spec § 5.7). The role list, the vector shape and the
# custom-role rule are checked by every validator except the vector shape and
# the closed role list, which only a JSON Schema engine can judge.

def _atom_properties(a: Archive, roles: dict, meta: Any = None) -> dict:
    """An atom_properties section for the two atoms of a structure; `roles`
    maps a role to (values, shape), `meta` (when not None) is its meta member."""
    members: dict = {}
    files: dict[str, bytes] = {}
    for role, (values, shape) in roles.items():
        data = struct.pack(f"<{len(values)}d", *values)
        members[role] = binary_member(f"atom_properties/{role}.bin", data,
                                      "float64", shape)
        files[f"atom_properties/{role}.bin"] = data
    if meta is not None:
        data = _json(meta)
        members["meta"] = json_member("atom_properties/meta.json", data)
        files["atom_properties/meta.json"] = data
    return a.add_section({"id": "atom_properties", "kind": "atom_properties",
                          "members": members}, files)


_CUSTOM_ENTRY = {"units": "e", "kind": "scalar",
                 "description": "Illustrative net flux."}


def _two_atoms() -> Archive:
    a = Archive("negative-atom-properties")
    a.add_structure(payload={"atoms": WATER["atoms"][:2], "pbc": [False] * 3,
                             "lattice_vectors": None})
    return a


@case("atom_properties_custom_no_meta")
def _():
    a = _two_atoms()
    _atom_properties(a, {"custom.flux": ([0.5, -0.5], [2])})
    return (a.to_bytes(),
            "An atom_properties section with a custom.flux role and no meta "
            "member: a custom role is allowed only with a meta member that "
            "describes it (spec § 5.7). A validator with a JSON Schema engine "
            "also reports E_SCHEMA.",
            _err("E_MEMBER_MALFORMED", "E_SCHEMA"), None)


@case("atom_properties_custom_meta_entry_missing")
def _():
    a = _two_atoms()
    _atom_properties(a, {"custom.flux": ([0.5, -0.5], [2]),
                         "custom.other": ([1.0, 2.0], [2])},
                     {"custom.flux": _CUSTOM_ENTRY})
    return (a.to_bytes(),
            "An atom_properties section whose meta member describes "
            "custom.flux but not custom.other: every custom role needs its own "
            "entry (spec § 5.7).",
            _err("E_MEMBER_MALFORMED"), None)


@case("atom_properties_vector_shape")
def _():
    a = _two_atoms()
    _atom_properties(a, {"magnetic_moment": ([0.9, 0.1], [2])})
    return (a.to_bytes(),
            "An atom_properties magnetic_moment of shape [n_atoms] instead of "
            "[n_atoms, 3]; a vector role is float64 [n_atoms, 3] "
            "($defs/AtomVectorBinary, spec § 5.7). Only a validator with a "
            "JSON Schema engine detects this; one without (it reports "
            "W_SCHEMA_SKIPPED) accepts the archive.",
            _err("E_SCHEMA"), None)


@case("atom_properties_role_unknown")
def _():
    a = _two_atoms()
    _atom_properties(a, {"bogus_charge": ([-0.3, 0.3], [2])})
    return (a.to_bytes(),
            "An atom_properties role that is neither in the role list nor a "
            "custom.<name> role (spec § 5.7). Only a validator with a JSON "
            "Schema engine detects this; one without (it reports "
            "W_SCHEMA_SKIPPED) accepts the archive.",
            _err("E_SCHEMA"), None)


# Section references (spec § 4.1, § 5.5) and the root metadata block (§ 3.5).

def _bonds(a: Archive, **section_extra: Any) -> dict:
    data = _json({"pairs": [{"i": 0, "j": 1, "order": 1.0}]})
    return a.add_section({"id": "bonds", "kind": "bonds",
                          "members": {"bonds": json_member("bonds/bonds.json",
                                                           data)},
                          **section_extra},
                         {"bonds/bonds.json": data})


@case("structure_ref_wrong_kind")
def _():
    a = base_archive()
    log = b"SCF converged\n"
    a.add_section({"id": "run", "kind": "run.record", "program": "t",
                   "members": {"log": opaque_member("run/log.txt", log)}},
                  {"run/log.txt": log})
    _bonds(a, structure_ref="run")
    return (a.to_bytes(),
            "A section whose structure_ref names an existing section of kind "
            "run.record instead of a structure section (spec § 4.1).",
            _err("E_REF_UNRESOLVED"), None)


@case("run_ref_unresolved")
def _():
    a = base_archive()
    _bonds(a, structure_ref="structure", run_ref="run")
    return (a.to_bytes(),
            "A section whose run_ref names a section that does not exist "
            "(spec § 4.1).",
            _err("E_REF_UNRESOLVED"), None)


@case("trajectory_ref_wrong_kind")
def _():
    a = base_archive()
    wp = _json({"waypoints": [{"frame_index": 0, "label": "R",
                               "kind": "reactant"}]})
    a.add_section({"id": "waypoints", "kind": "reaction.waypoints",
                   "trajectory_ref": "structure",
                   "members": {"waypoints": json_member("reaction/wp.json", wp)}},
                  {"reaction/wp.json": wp})
    return (a.to_bytes(),
            "reaction.waypoints.trajectory_ref names an existing section of "
            "kind structure instead of a trajectory section (spec § 5.5).",
            _err("E_REF_UNRESOLVED"), None)


@case("metadata_uuid_invalid")
def _():
    a = base_archive()
    a.manifest["metadata"] = {"title": "uuid without hyphens",
                              "uuid": "3f2504e04f8941d39a0c0305e82c3301"}
    return (a.to_bytes(),
            "A root metadata uuid of 32 hex digits without the hyphens of the "
            "RFC 4122 8-4-4-4-12 form (spec § 3.5). Only a validator with a "
            "JSON Schema engine detects this; one without (it reports "
            "W_SCHEMA_SKIPPED) accepts the archive.",
            _err("E_SCHEMA"), None)


# Wavefunction extensions (spec § 5.3, Appendix A.1).

def _primitive_norm(alpha: float, l: int) -> float:
    """N_i of spec Appendix A.1: the norm of the axial component (l, 0, 0)."""
    df = 1.0
    for k in range(1, 2 * l, 2):
        df *= k
    return ((2.0 * alpha / math.pi) ** 0.75 * (4.0 * alpha) ** (l / 2.0)
            / math.sqrt(df))


def _one_centre_overlap(aos: list) -> list:
    """Overlap matrix of single N_i-normalized Cartesian primitives on one
    centre; ``aos`` is a list of ``(alpha, l, (l_x, l_y, l_z))``. Per axis,
    int x^n exp(-p x^2) dx = (n - 1)!! / (2p)^(n/2) sqrt(pi / p) for even n."""
    rows = []
    for a, la, pa in aos:
        row = []
        for b, lb, pb in aos:
            p = a + b
            value = _primitive_norm(a, la) * _primitive_norm(b, lb)
            for k in range(3):
                n = pa[k] + pb[k]
                if n % 2:
                    value = 0.0
                    break
                df = 1.0
                for j in range(1, n, 2):
                    df *= j
                value *= df / (2.0 * p) ** (n // 2) * math.sqrt(math.pi / p)
            row.append(value)
        rows.append(row)
    return rows


@case("wavefunction_normalization")
def _():
    a = base_archive()
    # An s and a Cartesian d shell on the oxygen, one primitive each with
    # coefficient 1, so every axial self-overlap is 1 and d_xy's is 1/3.
    basis = _json({"structure_ref": "structure", "pure": False, "n_ao": 7,
                   "shells": [{"center": 0, "l": 0, "exponents": [1.2],
                               "coefficients": [1.0]},
                              {"center": 0, "l": 2, "exponents": [0.8],
                               "coefficients": [1.0]}]})
    meta = _json({"n_mo": 7, "n_ao": 7, "spin": "restricted",
                  "orbital_kind": "canonical", "energies": [0.0] * 7,
                  "occupations": [2.0] + [0.0] * 6})
    powers = [(0, 0, 0), (2, 0, 0), (1, 1, 0), (1, 0, 1), (0, 2, 0),
              (0, 1, 1), (0, 0, 2)]
    overlap = _one_centre_overlap(
        [(1.2, 0, powers[0])] + [(0.8, 2, p) for p in powers[1:]])
    overlap[2][2] *= 3.0          # d_xy: 1/3 becomes 1, the per-component bug
    s = struct.pack("<49d", *[x for row in overlap for x in row])
    c = struct.pack("<49d", *[1.0 if i == j else 0.0
                              for i in range(7) for j in range(7)])
    a.add_section({"id": "wf", "kind": "wavefunction.gto", "members": {
        "basis": json_member("wf/basis.json", basis),
        "mo_metadata": json_member("wf/mo_metadata.json", meta),
        "mo_coefficients": binary_member("wf/mo_coefficients.dat", c,
                                         "float64", [7, 7]),
        "overlap": binary_member("wf/overlap.dat", s, "float64", [7, 7])}},
        {"wf/basis.json": basis, "wf/mo_metadata.json": meta,
         "wf/mo_coefficients.dat": c, "wf/overlap.dat": s})
    return (a.to_bytes(),
            "A wavefunction.gto overlap member whose d_xy diagonal is 1, three "
            "times the 1/3 that Appendix A.1 gives for the stored Cartesian d "
            "shell: the overlap of a producer that normalized each Cartesian "
            "component on its own (spec § 5.3, Appendix A.1).",
            _err("E_NORMALIZATION"), None)


@case("wavefunction_n_electrons")
def _():
    a = base_archive()
    basis = json.loads(json.dumps(_H2_BASIS))
    basis["n_electrons"] = 3
    _wavefunction(a, basis, {"n_mo": 2, "n_ao": 2, "spin": "restricted",
                             "orbital_kind": "canonical",
                             "energies": [-0.58, 0.67],
                             "occupations": [2.0, 0.0]})
    return (a.to_bytes(),
            "A wavefunction.gto basis whose n_electrons is 3 while the "
            "mo_metadata occupations sum to 2; the two must agree (spec § 5.3).",
            _err("E_MEMBER_MALFORMED"), None)


@case("wavefunction_complex_rank2")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, {"n_mo": 2, "n_ao": 2, "spin": "restricted",
                                 "orbital_kind": "canonical", "complex": True,
                                 "energies": [-0.58, 0.67],
                                 "occupations": [2.0, 0.0]})
    return (a.to_bytes(),
            "A wavefunction.gto whose mo_metadata says complex: true while its "
            "mo_coefficients member is the real rank-2 [2, 2], without the "
            "trailing [re, im] axis (spec § 5.3).",
            _err("E_MEMBER_MALFORMED"), None)


# Excited states (spec § 5.12). The state table's index order, its references
# and its orbital rows are checked by every validator, with or without a JSON
# Schema engine.

def _excited_states(a: Archive, states: list, **section_extra: Any) -> dict:
    data = _json({"states": states, "meta": {"method": "tddft",
                                              "n_states": len(states)}})
    return a.add_section({"id": "excited_states", "kind": "excited_states",
                          **section_extra,
                          "members": {"states": json_member(
                              "excited_states/states.json", data)}},
                         {"excited_states/states.json": data})


def _state(index: int, energy_ev: float, **fields: Any) -> dict:
    return {"index": index,
            "excitation_energy": {"value": energy_ev, "units": "ev"}, **fields}


_H2_MO = {"n_mo": 2, "n_ao": 2, "spin": "restricted", "orbital_kind": "canonical",
          "energies": [-0.58, 0.67], "occupations": [2.0, 0.0]}


@case("excited_states_index_duplicate")
def _():
    a = base_archive()
    _excited_states(a, [_state(1, 7.4), _state(2, 9.2), _state(2, 9.85)])
    return (a.to_bytes(),
            "An excited_states payload whose third state repeats index 2; "
            "state indices are unique and ascending (spec § 5.12).",
            _err("E_MEMBER_MALFORMED"), None)


@case("excited_states_nto_ref_wrong_kind")
def _():
    a = base_archive()
    _excited_states(a, [_state(1, 7.4, nto_ref="structure")])
    return (a.to_bytes(),
            "An excited state whose nto_ref names an existing section of kind "
            "structure instead of a wavefunction.gto section holding its "
            "natural transition orbitals (spec § 5.12).",
            _err("E_REF_UNRESOLVED"), None)


@case("excited_states_to_mo_out_of_range")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, _H2_MO)
    _excited_states(a, [_state(1, 7.4, contributions=[
        {"from_mo": 0, "to_mo": 2, "weight": 0.98}])], wavefunction_ref="wf")
    return (a.to_bytes(),
            "An excited state whose contribution has to_mo 2, but the "
            "wavefunction.gto that wavefunction_ref names has 2 orbital rows "
            "(0 and 1) in mo_coefficients (spec § 5.12).",
            _err("E_MEMBER_MALFORMED"), None)



# Volumes that name their wavefunction and orbital (spec § 5.2, Volumes of a
# wavefunction).

_H2_MO_UNRESTRICTED = {"n_ao": 2, "spin": "unrestricted", "orbital_kind": "canonical",
                       "alpha": {"energies": [-0.61, 0.31], "occupations": [1.0, 0.0]},
                       "beta": {"energies": [-0.42, 0.55], "occupations": [1.0, 0.0]}}


def _linked_volume(a: Archive, kind: str, sid: str, **fields: Any) -> dict:
    grid = _json({"origin": [-1.0, -1.0, -1.0],
                  "voxel_vectors": [[0.5, 0.0, 0.0], [0.0, 0.5, 0.0],
                                    [0.0, 0.0, 0.5]],
                  "shape": [4, 4, 4]})
    data = struct.pack("<64f", *([0.125] * 64))
    return a.add_section(
        {"id": sid, "kind": kind,
         "members": {"grid": json_member(f"volumes/{sid}_grid.json", grid),
                     "data": binary_member(f"volumes/{sid}.dat", data, "float32",
                                           [4, 4, 4])},
         **fields},
        {f"volumes/{sid}_grid.json": grid, f"volumes/{sid}.dat": data})


@case("volume_wavefunction_ref_wrong_kind")
def _():
    a = base_archive()
    _linked_volume(a, "volume.density", "rho", wavefunction_ref="structure")
    return (a.to_bytes(),
            "A volume.density whose wavefunction_ref names an existing section of "
            "kind structure instead of a wavefunction.gto section (spec § 5.2).",
            _err("E_REF_UNRESOLVED"), None)


@case("volume_orbital_mo_index_out_of_range")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, _H2_MO)
    _linked_volume(a, "volume.orbital", "mo_2", wavefunction_ref="wf", mo_index=2)
    return (a.to_bytes(),
            "A volume.orbital with mo_index 2, but the wavefunction.gto that "
            "wavefunction_ref names has 2 rows (0 and 1) in mo_coefficients "
            "(spec § 5.2).",
            _err("E_REF_UNRESOLVED"), None)


@case("volume_orbital_spin_missing")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, _H2_MO_UNRESTRICTED, unrestricted=True)
    _linked_volume(a, "volume.orbital", "mo_0", wavefunction_ref="wf", mo_index=0)
    return (a.to_bytes(),
            "A volume.orbital with mo_index 0 and no spin, but the wavefunction.gto "
            "that wavefunction_ref names is unrestricted: row 0 of "
            "mo_coefficients_alpha or of mo_coefficients_beta (spec § 5.2).",
            _err("E_REF_UNRESOLVED"), None)


@case("volume_orbital_spin_restricted")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, _H2_MO)
    _linked_volume(a, "volume.orbital", "mo_0", wavefunction_ref="wf", mo_index=0,
                   spin="alpha")
    return (a.to_bytes(),
            "A volume.orbital with spin 'alpha', but the wavefunction.gto that "
            "wavefunction_ref names carries one set of orbitals in "
            "mo_coefficients (spec § 5.2).",
            _err("E_REF_UNRESOLVED"), None)


@case("volume_orbital_mo_index_without_ref")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, _H2_MO)
    _linked_volume(a, "volume.orbital", "mo_0", mo_index=0)
    return (a.to_bytes(),
            "A volume.orbital with mo_index but no wavefunction_ref, which "
            "mo_index requires (spec § 5.2). Only a validator with a JSON Schema "
            "engine detects this; one without (it reports W_SCHEMA_SKIPPED) "
            "accepts the archive.",
            _err("E_SCHEMA"), None)

# Typed provenance fields (spec § 3.2) and the grown job.spec payload (§ 5.9).

@case("job_spec_structure_ref_wrong_kind")
def _():
    a = base_archive()
    _bonds(a)
    spec = _json({"job_type": "molecular", "method": "rhf",
                  "structure_ref": "bonds"})
    a.add_section({"id": "job_spec", "kind": "job.spec",
                   "members": {"spec": json_member("job_spec/spec.json", spec)}},
                  {"job_spec/spec.json": spec})
    return (a.to_bytes(),
            "A job.spec payload whose structure_ref names an existing section "
            "of kind bonds instead of a structure section (spec § 5.9).",
            _err("E_REF_UNRESOLVED"), None)


@case("provenance_git_commit_not_hex")
def _():
    a = base_archive()
    a.manifest["provenance"] = {"method": "rhf", "git_commit": "9f2b6c1d4e7g"}
    return (a.to_bytes(),
            "A provenance git_commit of 12 characters, one of which ('g') is "
            "not a hexadecimal digit (spec § 3.2). Only a validator with a "
            "JSON Schema engine detects this; one without (it reports "
            "W_SCHEMA_SKIPPED) accepts the archive.",
            _err("E_SCHEMA"), None)


@case("provenance_started_utc_not_utc")
def _():
    a = base_archive()
    a.manifest["provenance"] = {"method": "rhf",
                                "started_utc": "2026-10-07T14:00:00+02:00"}
    return (a.to_bytes(),
            "A provenance started_utc with a +02:00 offset instead of the "
            "trailing Z of the UTC form YYYY-MM-DDThh:mm:ssZ (spec § 3.2). "
            "Only a validator with a JSON Schema engine detects this; one "
            "without (it reports W_SCHEMA_SKIPPED) accepts the archive.",
            _err("E_SCHEMA"), None)

# Trajectory members (spec § 5.5): rules every validator checks, schema or not.

_TRAJ_COORDS = [0.0, 0.0, 0.1173, 0.0, 0.7572, -0.4692, 0.0, -0.7572, -0.4692,
                0.0, 0.0, 0.1180, 0.0, 0.7580, -0.4700, 0.0, -0.7580, -0.4700]


def _trajectory(a: Archive, meta: dict, coords_dtype: str = "float64",
                extra: Optional[dict] = None) -> dict:
    """A 2-frame water trajectory with metadata `meta`, coords of
    `coords_dtype` and float64 `extra` members (role -> (values, shape))."""
    m = _json(meta)
    fmt = "<18f" if coords_dtype == "float32" else "<18d"
    coords = struct.pack(fmt, *_TRAJ_COORDS)
    members = {"metadata": json_member("trajectory/metadata.json", m),
               "coords": binary_member("trajectory/coords.bin", coords,
                                       coords_dtype, [2, 3, 3])}
    files = {"trajectory/metadata.json": m, "trajectory/coords.bin": coords}
    for role, (values, shape) in (extra or {}).items():
        data = struct.pack(f"<{len(values)}d", *values)
        members[role] = binary_member(f"trajectory/{role}.bin", data, "float64",
                                      shape)
        files[f"trajectory/{role}.bin"] = data
    return a.add_section({"id": "md", "kind": "trajectory", "members": members},
                         files)


_TRAJ_META = {"symbols": ["O", "H", "H"], "kind": "md", "timestep_fs": 0.5}


@case("trajectory_lattice_without_pbc")
def _():
    a = base_archive()
    cell = [9.0, 0.0, 0.0, 0.3, 9.0, 0.0, 0.2, 0.4, 9.0]
    _trajectory(a, _TRAJ_META, extra={"lattice": (cell, [3, 3])})
    return (a.to_bytes(),
            "A trajectory with a lattice member (rows, Angstrom) whose metadata "
            "has no pbc; pbc is REQUIRED when lattice is present (spec § 5.5).",
            _err("E_MEMBER_MALFORMED"), None)


@case("trajectory_float32_without_precision")
def _():
    a = base_archive()
    _trajectory(a, _TRAJ_META, coords_dtype="float32")
    return (a.to_bytes(),
            "Trajectory coords stored as float32 while the metadata sets no "
            "precision; float32 coords require metadata.precision 'float32' "
            "(spec § 5.5).",
            _err("E_MEMBER_MALFORMED"), None)


@case("trajectory_velocities_frame_count")
def _():
    a = base_archive()
    _trajectory(a, _TRAJ_META,
                extra={"velocities": ([0.001] * 27, [3, 3, 3])})
    return (a.to_bytes(),
            "Trajectory velocities of shape [3, 3, 3] for coords of 2 frames; "
            "every per-frame member has the leading extent of coords "
            "(spec § 5.5).",
            _err("E_MEMBER_MALFORMED"), None)


def _metadata_extent(kind, field, value):
    a = base_archive()
    section = _trajectory(a, {"symbols": ["O", "H", "H"], field: value})
    section["kind"] = kind
    return (a.to_bytes(),
            f"A {kind} with two frames and three atoms but metadata.{field} "
            f"set to {value!r} (spec § 5.5).",
            _err("E_MEMBER_MALFORMED"), None)


@case("trajectory_metadata_short_energies")
def _():
    return _metadata_extent("trajectory", "energies", [-76.0])


@case("reaction_path_metadata_long_energies")
def _():
    return _metadata_extent("reaction.path", "energies", [-76.0, -75.9, -76.1])


@case("trajectory_metadata_frame_count")
def _():
    return _metadata_extent("trajectory", "n_frames", 3)


@case("reaction_path_metadata_symbols")
def _():
    return _metadata_extent("reaction.path", "symbols", ["O", "H"])


@case("trajectory_metadata_numbers")
def _():
    return _metadata_extent("trajectory", "atomic_numbers", [8, 1])


@case("trajectory_metadata_atoms")
def _():
    return _metadata_extent("trajectory", "atoms", [{"symbol": "O", "atomic_number": 8}])


def _identity_conflict(kind, metadata, description):
    a = base_archive()
    _trajectory(a, metadata)["kind"] = kind
    return (a.to_bytes(), description + " (spec § 5.5).",
            _err("E_MEMBER_MALFORMED"), None)


@case("trajectory_identity_numbers")
def _():
    return _identity_conflict("trajectory", {"symbols": ["O", "H", "H"], "atomic_numbers": [8, 1, 8]},
                              "The last symbol is H but its atomic number is 8")


@case("reaction_path_identity_atom")
def _():
    atoms = [{"symbol": "O", "atomic_number": 8}, {"symbol": "H", "atomic_number": 1},
             {"symbol": "H", "atomic_number": 8}]
    return _identity_conflict("reaction.path", {"atoms": atoms},
                              "The last atom object pairs H with atomic number 8")


@case("trajectory_identity_symbols")
def _():
    atoms = [{"symbol": "O", "atomic_number": 8}] * 3
    return _identity_conflict("trajectory", {"symbols": ["O", "H", "O"], "atoms": atoms},
                              "The middle symbol disagrees with the atom object")


@case("reaction_path_identity_numbers")
def _():
    atoms = [{"symbol": "H", "atomic_number": 1}] * 3
    return _identity_conflict("reaction.path", {"atomic_numbers": [8, 1, 1], "atoms": atoms},
                              "The first atomic number disagrees with the atom object")


@case("trajectory_energies_disagree")
def _():
    a = base_archive()
    _trajectory(a, {**_TRAJ_META, "energies": [-76.4120, -76.4118]},
                extra={"energies": ([-76.4120, -76.4128], [2])})
    return (a.to_bytes(),
            "A trajectory whose binary energies member differs from "
            "metadata.energies by 1e-3 hartree in frame 1; the two must agree "
            "within 1e-10 hartree (spec § 5.5).",
            _err("E_MEMBER_MALFORMED"), None)


# ==== WP-29: property kinds (begin) ===========================================
# The rules of spec § 5.13 that JSON Schema cannot express: symmetric elastic
# matrices, static = electronic + ionic, one Born tensor per atom, and a dipole
# that agrees with the root dipole_moment. Every validator checks them, so each
# archive is invalid to the Python, C++ and JavaScript validators alike.

def _properties(a: Archive, kind: str, sid: str, payload: Any,
                **section_extra: Any) -> dict:
    """A property section: one JSON member `properties` (spec § 5.13)."""
    data = _json(payload)
    path = f"{sid}/properties.json"
    return a.add_section({"id": sid, "kind": kind, **section_extra,
                          "members": {"properties": json_member(path, data)}},
                         {path: data})


def _cubic_stiffness(c11: float = 36.4, c12: float = 8.8,
                     c44: float = 8.0) -> list:
    m = [[0.0] * 6 for _ in range(6)]
    for i in range(3):
        m[i][i], m[3 + i][3 + i] = c11, c44
        for j in range(3):
            if i != j:
                m[i][j] = c12
    return m


def _scaled_identity(x: float) -> list:
    return [[x if i == j else 0.0 for j in range(3)] for i in range(3)]


@case("elastic_not_symmetric")
def _():
    a = base_archive()
    stiffness = _cubic_stiffness()
    stiffness[1][0] = 9.9                      # entry (0, 1) is 8.8
    _properties(a, "properties.elastic", "elastic", {"stiffness": stiffness})
    return (a.to_bytes(),
            "A properties.elastic stiffness whose entry (0, 1) is 8.8 GPa and "
            "entry (1, 0) 9.9 GPa; the matrix must be symmetric to within 1e-6 "
            "of its largest entry (spec § 5.13).",
            _err("E_MEMBER_MALFORMED"), None)


@case("dielectric_static_mismatch")
def _():
    a = base_archive()
    _properties(a, "properties.dielectric", "dielectric", {
        "electronic": _scaled_identity(2.62), "ionic": _scaled_identity(4.58),
        "static": _scaled_identity(7.5)})     # electronic + ionic is 7.2
    return (a.to_bytes(),
            "A properties.dielectric whose static tensor has 7.5 on the "
            "diagonal while electronic + ionic is 7.2; static must equal "
            "their sum within 1e-6 (spec § 5.13).",
            _err("E_MEMBER_MALFORMED"), None)


@case("dielectric_born_atom_count")
def _():
    a = base_archive()
    _properties(a, "properties.dielectric", "dielectric", {
        "electronic": _scaled_identity(1.8),
        "born_charges": [_scaled_identity(-0.8), _scaled_identity(0.4)]})
    return (a.to_bytes(),
            "A properties.dielectric with 2 Born tensors for the 3-atom "
            "structure of the archive; there must be one per atom "
            "(spec § 5.13).",
            _err("E_MEMBER_MALFORMED"), None)


@case("electric_dipole_inconsistent")
def _():
    a = base_archive()
    a.manifest["dipole_moment"] = {"total_debye": 1.85,
                                   "vector_debye": [0.0, 0.0, -1.85],
                                   "origin": "center_of_mass"}
    _properties(a, "properties.electric", "electric", {
        "origin": "center_of_mass",
        "dipole": {"vector": [0.0, 0.0, -1.5], "total": 1.5, "units": "debye"}})
    return (a.to_bytes(),
            "A properties.electric dipole of 1.5 debye next to a root "
            "dipole_moment of 1.85 debye; the two state one dipole and must "
            "agree within 1e-6 debye (spec § 5.13).",
            _err("E_ROOT_INCONSISTENT"), None)
# ==== WP-29: property kinds (end) =============================================


# k-resolved Bloch orbitals (spec § 5.3.1). A minimal valid wavefunction.bloch
# section on a periodic hydrogen chain, with one defect per archive.

_CHAIN = {
    "atoms": [{"symbol": "H", "position": [0.0, 0.0, 0.0], "atomic_number": 1},
              {"symbol": "H", "position": [0.8, 0.0, 0.0], "atomic_number": 1}],
    "pbc": [True, False, False],
    "lattice_vectors": [[2.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 10.0]],
}


def _f64(shape: tuple, value: float = 0.5) -> bytes:
    n = 1
    for d in shape:
        n *= d
    return struct.pack(f"<{n}d", *([value] * n))


def _bloch_archive(*, structure: Any = None, weights: tuple = (0.5, 0.5),
                   coeff_shape: tuple = (2, 2, 2, 2, 2),
                   occ_shape: tuple = (2, 2, 2)) -> Archive:
    a = Archive("bloch")
    a.add_structure(payload=_CHAIN if structure is None else structure)
    docs = {
        "wf_bloch/basis.json": _json({
            "structure_ref": "structure", "pure": True, "n_ao": 2,
            "shells": [{"center": c, "l": 0, "exponents": [0.4166],
                        "coefficients": [1.0]} for c in (0, 1)]}),
        "wf_bloch/kpoints.json": _json({
            "kpoints": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0]],
            "weights": list(weights), "labels": ["G", "X"]}),
        "wf_bloch/mo_metadata.json": _json({
            "spin": "unrestricted", "n_spin": 2, "n_mo": 2, "n_ao": 2,
            "complex": True, "k_point_convention": "fractional"}),
    }
    arrays = {"mo_coefficients": coeff_shape, "energies": (2, 2, 2),
              "occupations": occ_shape}
    members = {role: json_member(path, docs[path]) for role, path in (
        ("basis", "wf_bloch/basis.json"), ("kpoints", "wf_bloch/kpoints.json"),
        ("mo_metadata", "wf_bloch/mo_metadata.json"))}
    files = dict(docs)
    for role, shape in arrays.items():
        data = _f64(shape)
        path = f"wf_bloch/{role}.bin"
        members[role] = binary_member(path, data, "float64", list(shape))
        files[path] = data
    a.add_section({"id": "wf_bloch", "kind": "wavefunction.bloch",
                   "members": members}, files)
    return a


@case("bloch_weights_sum")
def _():
    a = _bloch_archive(weights=(0.5, 0.25))
    return (a.to_bytes(),
            "A wavefunction.bloch kpoints payload whose two weights sum to "
            "0.75; the weights must sum to 1 within 1e-6 (spec § 5.3.1).",
            _err("E_MEMBER_MALFORMED"), None)


@case("bloch_coefficients_trailing_axis")
def _():
    a = _bloch_archive(coeff_shape=(2, 2, 2, 2, 1))
    return (a.to_bytes(),
            "wavefunction.bloch mo_coefficients of shape [2, 2, 2, 2, 1]: the "
            "last axis must be the (real, imaginary) pair, of length 2 (spec "
            "§ 5.3.1). Every validator reports the shape; one with a JSON "
            "Schema engine also reports the manifest schema violation.",
            _err("E_MEMBER_MALFORMED", "E_SCHEMA"), None)


@case("bloch_occupations_shape")
def _():
    a = _bloch_archive(occ_shape=(2, 2, 3))
    return (a.to_bytes(),
            "wavefunction.bloch occupations of shape [2, 2, 3] beside "
            "mo_coefficients [2, 2, 2, 2, 2]; occupations must be [n_k, "
            "n_spin, n_mo] = [2, 2, 2] (spec § 5.3.1).",
            _err("E_MEMBER_MALFORMED"), None)


@case("bloch_structure_molecular")
def _():
    a = _bloch_archive(structure=WATER)
    return (a.to_bytes(),
            "A wavefunction.bloch section whose basis.structure_ref names a "
            "molecular structure (no periodic axis in pbc); Bloch orbitals "
            "need a periodic structure (spec § 5.3.1).",
            _err("E_MEMBER_MALFORMED"), None)


# Sketch documents (spec § 5.1 chemical identity, § 5.8 job_ref, § 5.14
# reaction.scheme, § 5.15 preview).

def _png(width: int = 1, height: int = 1) -> bytes:
    """A valid grey PNG image."""
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


_PNG = _png()


def _scheme(a: Archive, steps: list) -> dict:
    data = _json({"steps": steps})
    return a.add_section(
        {"id": "scheme", "kind": "reaction.scheme",
         "members": {"scheme": json_member("scheme/scheme.json", data)}},
        {"scheme/scheme.json": data})


def _preview(a: Archive, thumbnail: bytes, thumbnail_type: Optional[str],
             image: Optional[bytes] = None,
             image_type: Optional[str] = None) -> dict:
    members = {"thumbnail": opaque_member("preview/thumbnail.png", thumbnail)}
    files = {"preview/thumbnail.png": thumbnail}
    if thumbnail_type is not None:
        members["thumbnail"]["media_type"] = thumbnail_type
    if image is not None:
        members["image"] = opaque_member("preview/image.svg", image)
        members["image"]["media_type"] = image_type
        files["preview/image.svg"] = image
    return a.add_section({"id": "preview", "kind": "preview",
                          "members": members}, files)


def _two_waters() -> Archive:
    a = Archive("sketch")
    a.add_structure("water_a", "water_a/structure.json")
    a.add_structure("water_b", "water_b/structure.json")
    return a


@case("structure_charge_impossible")
def _():
    a = base_archive()
    a.manifest["sections"][0].update({"charge": 0, "multiplicity": 2})
    return (a.to_bytes(),
            "A water structure section with charge 0 and multiplicity 2: ten "
            "electrons cannot leave one unpaired, because the unpaired "
            "electrons must have the parity of the electron count (spec § 5.1, "
            "Chemical identity).",
            _err("E_CHARGE_MULTIPLICITY"), None)


@case("structure_charge_provenance")
def _():
    a = base_archive()
    a.manifest["sections"][0].update({"charge": 0, "multiplicity": 1})
    a.manifest["provenance"] = {"charge": 1, "multiplicity": 2}
    return (a.to_bytes(),
            "The archive's only structure section states charge 0 and "
            "multiplicity 1 while provenance states charge 1 and multiplicity "
            "2; with one structure the two describe the same species and must "
            "agree (spec § 5.1).",
            _err("E_ROOT_INCONSISTENT"), None)


@case("reaction_scheme_ref_wrong_kind")
def _():
    a = base_archive()
    _bonds(a)
    _scheme(a, [{"id": "r1", "reactants": [{"structure_ref": "structure"}],
                 "products": [{"structure_ref": "bonds"}]}])
    return (a.to_bytes(),
            "A reaction.scheme step whose product names an existing section of "
            "kind bonds; every participant must name a structure section "
            "(spec § 5.14).",
            _err("E_REF_UNRESOLVED"), None)


@case("reaction_scheme_step_id_duplicate")
def _():
    a = _two_waters()
    step = {"id": "r1", "reactants": [{"structure_ref": "water_a"}],
            "products": [{"structure_ref": "water_b"}]}
    _scheme(a, [step, dict(step)])
    return (a.to_bytes(),
            "Two steps of a reaction.scheme share the id r1; step ids are "
            "unique within the payload (spec § 5.14).",
            _err("E_MEMBER_MALFORMED"), None)


@case("reaction_scheme_participant_repeated")
def _():
    a = _two_waters()
    _scheme(a, [{"id": "r1",
                 "reactants": [{"structure_ref": "water_a"},
                               {"structure_ref": "water_a"}],
                 "products": [{"structure_ref": "water_b"}]}])
    return (a.to_bytes(),
            "A reaction.scheme step that lists water_a twice among its "
            "reactants; a structure occurs once per role of a step, and a "
            "coefficient says how many (spec § 5.14).",
            _err("E_MEMBER_MALFORMED"), None)


@case("reaction_scheme_energies_reserved")
def _():
    a = _two_waters()
    _scheme(a, [{"id": "r1", "reactants": [{"structure_ref": "water_a"}],
                 "products": [{"structure_ref": "water_b"}],
                 "energies": {"delta_e": -0.01}}])
    return (a.to_bytes(),
            "A reaction.scheme step whose energies object has an ad-hoc "
            "shape ({delta_e}) instead of $defs/ReactionStepEnergies: no "
            "version, deltas or terms, and an unknown key (spec § 5.14, "
            "Reaction energies). Only a validator that runs the JSON Schema "
            "reports it.",
            _err("E_PAYLOAD_SCHEMA"), None)


def _energies_step(**changes: Any) -> dict:
    """water_a -> water_b with a valid energies object; ``changes`` edits it.

    ``changes`` keys are ``arrow`` (on the step), ``delta`` (energy value_eh),
    ``coefficient_a``, ``method_b``, ``run_ref_b`` and ``thermal`` (adds a
    Gibbs delta; ``True`` with, ``"bare"`` without temperature/pressure).
    """
    method = {"program": "qvf-conformance", "program_version": "0.1.0",
              "specification": {"task": "energy", "method": "HF", "basis": "STO-3G"}}

    def term(ref, coefficient, energy, gibbs):
        t = {"structure_ref": ref, "coefficient": coefficient, "energy_eh": energy,
             "method": dict(method),
             "source": {"name": ref + ".out", "sha256": _sha(ref.encode()),
                        "parser": "conformance/1",
                        "locations": {"energy_eh": "line 10"}}}
        if changes.get("thermal"):
            t["gibbs_free_energy_eh"] = gibbs
        return t
    a = term("water_a", changes.get("coefficient_a", -1), -74.96, -74.95)
    b = term("water_b", 1, -74.95, -74.945)
    if "method_b" in changes:
        b["method"] = changes["method_b"]
    if "run_ref_b" in changes:
        b["run_ref"] = changes["run_ref_b"]
    energies: dict = {"version": 1,
                      "deltas": {"energy": {"value_eh": changes.get("delta", 0.01)}},
                      "terms": [a, b]}
    if changes.get("thermal"):
        energies["deltas"]["gibbs_free_energy"] = {"value_eh": 0.005}
        if changes["thermal"] != "bare":
            energies.update(temperature_k=298.15, pressure_atm=1.0)
    step = {"id": "r1", "reactants": [{"structure_ref": "water_a"}],
            "products": [{"structure_ref": "water_b"}], "energies": energies}
    if "arrow" in changes:
        step["arrow"] = changes["arrow"]
    return step


def _energies_case(description: str, codes: list, **changes: Any):
    a = _two_waters()
    _scheme(a, [_energies_step(**changes)])
    return a.to_bytes(), description + " (spec § 5.14, Reaction energies).", codes, None


@case("reaction_scheme_energies_sum")
def _():
    return _energies_case(
        "Step r1 water_a -> water_b states an energy delta of 0.02 hartree, "
        "but its terms -1 x -74.96 + 1 x -74.95 sum to 0.01",
        _err("E_MEMBER_MALFORMED"), delta=0.02)


@case("reaction_scheme_energies_sign")
def _():
    return _energies_case(
        "The reactant water_a has the term coefficient +1 instead of -1, so "
        "the delta, though equal to the sum of its terms, adds a reactant",
        _err("E_MEMBER_MALFORMED"), coefficient_a=1, delta=-149.91)


@case("reaction_scheme_energies_method")
def _():
    return _energies_case(
        "The two terms of step r1 come from different methods (HF/STO-3G and "
        "HF/6-31G); a reaction energy needs one method",
        _err("E_MEMBER_MALFORMED"),
        method_b={"program": "qvf-conformance", "program_version": "0.1.0",
                  "specification": {"task": "energy", "method": "HF", "basis": "6-31G"}})


@case("reaction_scheme_energies_resonance")
def _():
    return _energies_case(
        "A resonance step with energies: two resonance structures of one "
        "species have no reaction energy",
        _err("E_MEMBER_MALFORMED"), arrow="resonance")


@case("reaction_scheme_energies_run_ref")
def _():
    return _energies_case(
        "A term's run_ref names the structure section water_b instead of a "
        "run.record section",
        _err("E_REF_UNRESOLVED"), run_ref_b="water_b")


@case("reaction_scheme_energies_thermal_conditions")
def _():
    return _energies_case(
        "A Gibbs free energy delta without temperature_k and pressure_atm. "
        "Only a validator that runs the JSON Schema reports it",
        _err("E_PAYLOAD_SCHEMA"), thermal="bare")


@case("preview_signature_mismatch")
def _():
    a = base_archive()
    _preview(a, b"\xff\xd8\xff\xe0 not a png", "image/png")
    return (a.to_bytes(),
            "A preview thumbnail whose media_type is image/png but whose bytes "
            "begin with the JPEG marker FF D8 FF instead of the PNG signature "
            "(spec § 5.15).",
            _err("E_MEMBER_MALFORMED"), None)


@case("preview_svg_not_utf8")
def _():
    a = base_archive()
    _preview(a, _PNG, "image/png", b"<svg>\xff\xfe</svg>", "image/svg+xml")
    return (a.to_bytes(),
            "A preview image of media_type image/svg+xml whose bytes do not "
            "decode as UTF-8 (spec § 5.15).",
            _err("E_UTF8"), None)


@case("preview_media_type_missing")
def _():
    a = base_archive()
    _preview(a, _PNG, None)
    return (a.to_bytes(),
            "A preview thumbnail without media_type; preview members must say "
            "what their bytes are (spec § 5.15). Only a validator that runs "
            "the JSON Schema reports it.",
            _err("E_SCHEMA"), None)


@case("run_record_job_ref_wrong_kind")
def _():
    a = base_archive()
    log = b"done\n"
    a.add_section({"id": "run", "kind": "run.record", "program": "test-code",
                   "job_ref": "structure",
                   "members": {"log": opaque_member("run/log.txt", log)}},
                  {"run/log.txt": log})
    return (a.to_bytes(),
            "A run.record whose job_ref names the structure section instead of "
            "a job.spec section (spec § 5.8).",
            _err("E_REF_UNRESOLVED"), None)


# Toolkit 0.3.0: structure_ref on a standalone bonds section (spec § 5.1), the
# IAO reference basis of localized orbitals (§ 5.3) and the reserved
# viewer_defaults members camera and crossfade (§ 3.4).

_H2 = {
    "atoms": [
        {"symbol": "H", "position": [0.0, 0.0, 0.0], "atomic_number": 1},
        {"symbol": "H", "position": [0.0, 0.0, 0.74], "atomic_number": 1},
    ],
    "pbc": [False, False, False],
    "lattice_vectors": None,
}


def _water_and_h2() -> Archive:
    a = Archive("bonds")
    a.add_structure("structure_water", "structure_water/structure.json")
    a.add_structure("structure_h2", "structure_h2/structure.json", payload=_H2)
    return a


def _standalone_bonds(a: Archive, pairs: list, structure_ref: str) -> dict:
    data = _json({"pairs": pairs})
    return a.add_section({"id": "bonds", "kind": "bonds",
                          "structure_ref": structure_ref,
                          "members": {"bonds": json_member(
                              "bonds/connectivity.json", data)}},
                         {"bonds/connectivity.json": data})


@case("bonds_structure_ref_unresolved")
def _():
    a = _water_and_h2()
    _standalone_bonds(a, [{"i": 0, "j": 1}], "structure_ethanol")
    return (a.to_bytes(),
            "A standalone bonds section whose structure_ref names no section "
            "of the archive (spec § 4.1, § 5.1).",
            _err("E_REF_UNRESOLVED"), None)


@case("bonds_structure_ref_wrong_kind")
def _():
    a = _water_and_h2()
    spec = _json({"job_type": "molecular", "structure_ref": "structure_h2"})
    a.add_section({"id": "job", "kind": "job.spec",
                   "structure_ref": "structure_h2",
                   "members": {"spec": json_member("job/spec.json", spec)}},
                  {"job/spec.json": spec})
    _standalone_bonds(a, [{"i": 0, "j": 1}], "job")
    return (a.to_bytes(),
            "A standalone bonds section whose structure_ref names a job.spec "
            "section instead of a structure section (spec § 4.1, § 5.1).",
            _err("E_REF_UNRESOLVED"), None)


@case("bonds_atom_out_of_range")
def _():
    a = _water_and_h2()
    _standalone_bonds(a, [{"i": 0, "j": 1}, {"i": 1, "j": 2, "order": 1.0}],
                      "structure_h2")
    return (a.to_bytes(),
            "A standalone bonds section whose structure_ref names the second "
            "structure, H2 with atoms 0 and 1, and whose second pair joins "
            "atoms 1 and 2. Atom 2 exists in the first structure, water, so "
            "a validator that counted the atoms of the first structure "
            "instead of the referenced one would accept it (spec § 5.1).",
            _err("E_MEMBER_MALFORMED"), None)


# Periodic bond images (spec § 5.1, Periodic bond images).

_CUBIC = [[4.0, 0.0, 0.0], [0.0, 4.0, 0.0], [0.0, 0.0, 4.0]]


def _periodic_pair(pbc: list) -> dict:
    """Two hydrogen atoms in a 4 Å cubic cell with periodicity ``pbc``."""
    return {"atoms": [
        {"symbol": "H", "position": [0.4, 0.8, 1.2], "atomic_number": 1},
        {"symbol": "H", "position": [3.6, 3.2, 2.8], "atomic_number": 1}],
        "pbc": pbc, "lattice_vectors": _CUBIC}


def _imaged_bonds(pairs: list, *, pbc: Optional[list] = None,
                  payload: Any = None) -> Archive:
    a = Archive("bond-images")
    a.add_structure(payload=_periodic_pair(pbc or [True, True, True])
                    if payload is None else payload)
    _standalone_bonds(a, pairs, "structure")
    return a


@case("bonds_image_self_zero")
def _():
    a = _imaged_bonds([{"i": 1, "j": 1, "image": [0, 0, 0]}])
    return (a.to_bytes(),
            "A bond of atom 1 to itself with the image [0, 0, 0]: a self-bond "
            "joins an atom to one of its copies and needs a nonzero image "
            "(spec § 5.1, Periodic bond images).",
            _err("E_MEMBER_MALFORMED"), None)


@case("bonds_image_not_integer")
def _():
    a = _imaged_bonds([{"i": 0, "j": 1, "image": [0, 0.5, 0]}])
    return (a.to_bytes(),
            "A bond image with a non-integer component; an image is three "
            "integers ($defs/LatticeImage, spec § 5.1).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("bonds_image_molecule")
def _():
    a = _imaged_bonds([{"i": 0, "j": 1, "image": [0, 0, 0]}], payload=WATER)
    return (a.to_bytes(),
            "A bond of water, a molecule, that carries an image; a bond image "
            "needs a structure with a periodic axis (spec § 5.1).",
            _err("E_MEMBER_MALFORMED"), None)


@case("bonds_image_aperiodic_axis")
def _():
    a = _imaged_bonds([{"i": 0, "j": 1, "image": [0, 0, -1]}],
                      pbc=[True, True, False])
    return (a.to_bytes(),
            "A slab periodic along a and b whose bond image is -1 along c, "
            "which is not periodic; an image is 0 along every aperiodic axis "
            "(spec § 5.1).",
            _err("E_MEMBER_MALFORMED"), None)


@case("bonds_image_duplicate")
def _():
    a = _imaged_bonds([{"i": 0, "j": 1, "image": [-1, 0, 0]},
                       {"i": 1, "j": 0, "image": [1, 0, 0]}])
    return (a.to_bytes(),
            "Two pairs that are one bond: (0, 1, [-1, 0, 0]) and its reversal "
            "(1, 0, [1, 0, 0]). Each bond is written once (spec § 5.1).",
            _err("E_MEMBER_MALFORMED"), None)


# The symmetry site map (spec § 5.7, Site map): two atoms of P-1 in a 4 Å
# cubic cell, generated from the site (0.1, 0.2, 0.3) by the identity and by
# the inversion followed by the translation [1, 1, 1].

def _site_map(change: Optional[Callable[[dict], None]] = None,
              n_atoms: int = 2) -> Archive:
    data = {"source": "deposited", "spacegroup_number": 2,
            "operations": [
                {"rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                 "translation": [0, 0, 0]},
                {"rotation": [[-1, 0, 0], [0, -1, 0], [0, 0, -1]],
                 "translation": [0, 0, 0]}],
            "sites": [{"label": "H1", "position": [0.1, 0.2, 0.3]}],
            "atom_sites": [{"site": 0, "operation": 0, "translation": [0, 0, 0]},
                           {"site": 0, "operation": 1, "translation": [1, 1, 1]}]}
    if change is not None:
        change(data)
    payload = _periodic_pair([True, True, True])
    payload["atoms"] = payload["atoms"][:n_atoms]
    a = Archive("site-map")
    a.add_structure(payload=payload)
    raw = _json(data)
    a.add_section({"id": "symmetry", "kind": "structure.symmetry",
                   "structure_ref": "structure",
                   "members": {"data": json_member("symmetry/data.json", raw)}},
                  {"symmetry/data.json": raw})
    return a


@case("symmetry_site_operation_out_of_range")
def _():
    def change(d):
        d["atom_sites"][1]["operation"] = 2
    return (_site_map(change).to_bytes(),
            "A site map entry that names operation 2 of a payload with two "
            "operations (spec § 5.7, Site map).",
            _err("E_MEMBER_MALFORMED"), None)


@case("symmetry_site_translation_not_integer")
def _():
    def change(d):
        d["atom_sites"][1]["translation"] = [1, 1, 0.5]
    return (_site_map(change).to_bytes(),
            "A site map translation with a non-integer component; it is a "
            "lattice translation ($defs/LatticeImage, spec § 5.7).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("symmetry_site_position_mismatch")
def _():
    def change(d):
        d["atom_sites"][1]["translation"] = [1, 1, 0]
    return (_site_map(change).to_bytes(),
            "A site map whose second entry generates (0.9, 0.8, -0.3), 4 Å "
            "from atom 1 at (0.9, 0.8, 0.7) in fractional coordinates: the map "
            "disagrees with the atoms (spec § 5.7, Site map).",
            _err("E_MEMBER_MALFORMED"), None)


@case("symmetry_site_count_mismatch")
def _():
    return (_site_map(n_atoms=1).to_bytes(),
            "A site map with two entries for a structure of one atom; it has "
            "one entry per atom (spec § 5.7, Site map).",
            _err("E_MEMBER_MALFORMED"), None)


@case("symmetry_site_map_without_sites")
def _():
    def change(d):
        del d["sites"]
    return (_site_map(change).to_bytes(),
            "A site map (atom_sites) without the sites it indexes "
            "(spec § 5.7, Site map).",
            _err("E_MEMBER_MALFORMED"), None)


@case("payload_localization_reference_basis_empty")
def _():
    a = base_archive()
    _wavefunction(a, _H2_BASIS, {"n_mo": 2, "n_ao": 2, "spin": "restricted",
                                 "orbital_kind": "ibo",
                                 "energies": [-0.58, 0.67],
                                 "occupations": [2.0, 0.0],
                                 "localization_method": "ibo",
                                 "localization_reference_basis": ""})
    return (a.to_bytes(),
            "Localized orbitals whose mo_metadata names the IAO reference "
            "basis with an empty string; localization_reference_basis is a "
            "non-empty name ($defs/MoMetadataPayload, spec § 5.3).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("reserved_id_camera")
def _():
    a = Archive("reserved-id")
    a.add_structure(sid="camera")
    return (a.to_bytes(),
            "A section id 'camera', a reserved viewer_defaults member "
            "(spec § 3.1, § 3.4).",
            _err("E_RESERVED_ID"), None)


@case("reserved_id_crossfade")
def _():
    a = Archive("reserved-id")
    a.add_structure(sid="crossfade")
    return (a.to_bytes(),
            "A section id 'crossfade', a reserved viewer_defaults member "
            "(spec § 3.1, § 3.4).",
            _err("E_RESERVED_ID"), None)


def _unrestricted_nto_archive(defect):
    """Two raw NTO sections; isolate one issue-12 contract defect."""
    import copy
    a = base_archive()
    basis = copy.deepcopy(_H2_BASIS)
    for role in ("hole", "particle"):
        if defect == "partner_missing" and role == "particle":
            continue
        sid = "nto_" + role
        weights = {"alpha": [0.55, 0.15], "beta": [0.3]}
        rows = {"alpha": 2, "beta": 1}
        if role == "particle":
            if defect == "rows": rows["alpha"] = 1; weights["alpha"] = [0.7]
            if defect == "weights": weights["beta"] = [0.4]
        if defect == "order": weights["alpha"] = [0.15, 0.55]
        if defect == "negative": weights["beta"] = [-0.3]
        meta = {"spin": "unrestricted", "orbital_kind": "nto",
                "occupation_semantics": "transition_weight", "nto_role": role,
                "state_ref": "es", "state_index": 2 if defect == "state" else 1,
                "n_ao": 2}
        for ch in ("alpha", "beta"):
            meta[ch] = {"n_mo": rows[ch], "energies": [0.0] * rows[ch], "occupations": weights[ch]}
        if defect == "metadata_rows" and role == "hole": meta["alpha"]["n_mo"] = 3
        if defect == "energies_rows" and role == "hole": meta["beta"]["energies"] = []
        if defect == "missing_role" and role == "hole": del meta["nto_role"]
        if defect == "missing_state" and role == "hole": del meta["state_index"]
        members, files = {}, {}
        for key, value in (("basis", basis), ("mo_metadata", meta)):
            path = sid + "/" + key + ".json"; data = _json(value)
            members[key] = json_member(path, data); files[path] = data
        for ch in ("alpha", "beta"):
            key = "mo_coefficients_" + ch; path = sid + "/" + key + ".dat"
            data = struct.pack("<" + "d" * (rows[ch] * 2), *([1.0, 0.0] * rows[ch]))
            members[key] = binary_member(path, data, "float64", [rows[ch], 2]); files[path] = data
        a.add_section({"id": sid, "kind": "wavefunction.gto", "members": members}, files)
    path = "es/states.json"
    data = _json({"states": [{"index": 1, "excitation_energy": {"value": 4.0, "units": "ev"}, "nto_ref": "nto_hole"}]})
    a.add_section({"id": "es", "kind": "excited_states", "members": {"states": json_member(path, data)}}, {path: data})
    return a


for _defect in ("rows", "weights", "order", "negative", "metadata_rows", "energies_rows", "partner_missing", "state", "missing_role", "missing_state"):
    def _make_nto_case(defect=_defect):
        code = "E_REF_UNRESOLVED" if defect in ("partner_missing", "state", "missing_role") else "E_PAYLOAD_SCHEMA" if defect == "missing_state" else "E_MEMBER_MALFORMED"
        expected = _err(code)
        if defect == "missing_state":
            expected += _err("E_REF_UNRESOLVED")  # The particle cannot resolve its pair.
        return (_unrestricted_nto_archive(defect).to_bytes(),
                "Unrestricted NTO defect: " + defect + "; spec § 5.3.", expected, None)
    case("nto_unrestricted_" + _defect)(_make_nto_case)


# X-ray and Mössbauer spectra (spec § 5.4, format review P13). A 1-D X-ray
# spectrum shares SpectrumPayload, so its one-length and states_ref rules are
# checked with or without a JSON Schema engine; the xray block and the
# Mössbauer payload are strict.

_XAS_OK = {"frequencies": [7112.1, 7113.4], "intensities": [1.0e-4, 3.0e-4],
           "xray": {"edge": "K", "element": "Fe", "atom_indices": [0],
                    "core_orbital": "1s", "intensity": "oscillator_strength"}}


def _xray_case(kind: str, **changes: Any) -> Archive:
    payload = json.loads(json.dumps(_XAS_OK))
    xray = changes.pop("xray", None)
    if xray is not None:
        payload["xray"].update(xray)
    payload.update(changes)
    return _payload_case(kind, kind.replace(".", "_"), "spectrum", payload)


@case("xas_edge_label")
def _():
    a = _xray_case("spectra.xas", xray={"edge": "K-edge"})
    return (a.to_bytes(),
            "A spectra.xas xray block with edge 'K-edge'; the edge is an IUPAC "
            "label such as K, L3 or L2,3 (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("xas_xray_unknown_key")
def _():
    a = _xray_case("spectra.xas", xray={"absorber": 0})
    return (a.to_bytes(),
            "A spectra.xas xray block with the unknown key 'absorber'; the "
            "block is strict, and the absorbing atoms are atom_indices "
            "(spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("xas_cross_section_y_units")
def _():
    a = _xray_case("spectra.xas", xray={"intensity": "cross_section_mb"},
                   y_units="dimensionless")
    return (a.to_bytes(),
            "A spectra.xas payload whose intensities are cross sections in "
            "megabarn but that declares y_units 'dimensionless'; cross "
            "sections carry no y_units (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("xes_oscillator_strength_y_units")
def _():
    a = _xray_case("spectra.xes", xray={"line": "Kβ1,3"}, y_units="km_per_mol")
    return (a.to_bytes(),
            "A spectra.xes payload of oscillator strengths that declares "
            "y_units 'km_per_mol'; oscillator strengths are dimensionless "
            "(spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("xes_length_mismatch")
def _():
    a = _xray_case("spectra.xes", intensities=[1.0])
    return (a.to_bytes(),
            "A spectra.xes payload with two frequencies but one intensity; an "
            "X-ray spectrum is a one-dimensional spectrum, whose arrays have "
            "one length (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("xas_state_index_unresolved")
def _():
    a = _xray_case("spectra.xas", states_ref="es",
                   peaks=[{"x": 7112.1, "assignment": {"state_index": 1,
                                                       "atom_index": 0}},
                          {"x": 7113.4, "assignment": {"state_index": 3,
                                                       "atom_index": 0}}])
    path = "es/states.json"
    data = _json({"states": [
        {"index": 1, "excitation_energy": {"value": 7112.1, "units": "ev"}},
        {"index": 2, "excitation_energy": {"value": 7113.4, "units": "ev"}}]})
    a.add_section({"id": "es", "kind": "excited_states",
                   "members": {"states": json_member(path, data)}}, {path: data})
    return (a.to_bytes(),
            "A spectra.xas peak names state_index 3, but the excited_states "
            "section its states_ref names has states 1 and 2 (spec § 5.4).",
            _err("E_REF_UNRESOLVED"), None)


def _mossbauer_case(site: dict, **root: Any) -> Archive:
    payload: dict[str, Any] = {"isotope": "57Fe", **root}
    payload.setdefault("sites", [site])
    return _payload_case("spectra.mossbauer", "spectra_mossbauer", "spectrum",
                         payload)


@case("mossbauer_asymmetry_range")
def _():
    a = _mossbauer_case({"atom_index": 0, "isomer_shift_mm_s": 0.45,
                         "quadrupole_splitting_mm_s": 1.2, "asymmetry": 1.4})
    return (a.to_bytes(),
            "A spectra.mossbauer site with asymmetry parameter 1.4; η lies "
            "between 0 and 1 (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("mossbauer_unitless_key")
def _():
    a = _mossbauer_case({"atom_index": 0, "isomer_shift": 0.45})
    return (a.to_bytes(),
            "A spectra.mossbauer site that names its isomer shift "
            "'isomer_shift' without the unit; the strict payload accepts "
            "isomer_shift_mm_s only (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("mossbauer_no_sites")
def _():
    a = _mossbauer_case({}, sites=[])
    return (a.to_bytes(),
            "A spectra.mossbauer payload with an empty sites list; it needs at "
            "least one site (spec § 5.4).",
            _err("E_PAYLOAD_SCHEMA"), None)



# Energy decomposition analysis (spec § 5.16). The base structure is one water
# molecule, split into an O and an H2 "fragment" so the cases stay small.

def _eda_ok() -> dict:
    return {
        "scheme": "ziegler-rauk",
        "fragments": [{"label": "O", "atoms": [0]}, {"label": "H2", "atoms": [1, 2]}],
        "terms": [
            {"name": "interaction", "energy": {"value": -0.30, "units": "hartree"}},
            {"name": "electrostatic", "energy": {"value": -0.20, "units": "hartree"}},
            {"name": "pauli", "energy": {"value": 0.15, "units": "hartree"}},
            {"name": "orbital", "energy": {"value": -0.25, "units": "hartree"}},
        ],
        "sum_rules": [{"total": 0, "parts": [1, 2, 3]}],
        "orbital_pairs": {"type": "nocv", "eigenvalue_convention": "per_spin",
                          "pairs": [{"index": 1, "eigenvalue": 0.4,
                                     "energy": {"value": -0.2, "units": "hartree"}}]},
    }


def _eda_case(edit=None) -> Archive:
    payload = _eda_ok()
    if edit is not None:
        edit(payload)
    return _payload_case("energy_decomposition", "energy_decomposition", "decomposition", payload)


@case("energy_decomposition_sum_rule_violated")
def _():
    def edit(p):
        p["terms"][3]["energy"]["value"] = -0.20
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition payload whose declared sum rule does not hold: electrostatic + "
            "pauli + orbital is -0.25 hartree but the interaction is -0.30 hartree "
            "(spec § 5.16).",
            _err("E_SUM_RULE"), None)


@case("energy_decomposition_fragments_overlap")
def _():
    def edit(p):
        p["fragments"][1]["atoms"] = [0, 1, 2]
    return (_eda_case(edit).to_bytes(),
            "Two interacting fragments of an energy_decomposition payload share atom 0; interacting "
            "fragments are disjoint (spec § 5.16).",
            _err("E_MEMBER_MALFORMED"), None)


@case("energy_decomposition_fragment_atom_out_of_range")
def _():
    def edit(p):
        p["fragments"][1]["atoms"] = [1, 2, 3]
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition fragment names atom 3 of a three-atom structure (spec § 5.16).",
            _err("E_MEMBER_MALFORMED"), None)


@case("energy_decomposition_interaction_missing")
def _():
    def edit(p):
        p["terms"][0]["name"] = "x_total"
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition payload without a whole-system interaction term (spec § 5.16).",
            _err("E_MEMBER_MALFORMED"), None)


@case("energy_decomposition_term_parent_cycle")
def _():
    def edit(p):
        p["terms"][1]["parent"] = 2
        p["terms"][2]["parent"] = 1
    return (_eda_case(edit).to_bytes(),
            "Two energy_decomposition terms name each other as parent (spec § 5.16).",
            _err("E_MEMBER_MALFORMED"), None)


@case("energy_decomposition_energy_unit")
def _():
    def edit(p):
        p["terms"][2]["energy"]["units"] = "angstrom"
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition term energy in angstrom, which is not an energy unit (spec "
            "§ 5.16).",
            _err("E_UNIT_CONTRADICTED"), None)


@case("energy_decomposition_nocv_convention_missing")
def _():
    def edit(p):
        del p["orbital_pairs"]["eigenvalue_convention"]
    return (_eda_case(edit).to_bytes(),
            "A nocv orbital-pair table without its eigenvalue_convention (spec "
            "§ 5.16).",
            _err("E_MEMBER_MALFORMED"), None)


@case("energy_decomposition_density_ref_unresolved")
def _():
    def edit(p):
        p["orbital_pairs"]["pairs"][0]["density_ref"] = "nocv_1"
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition orbital pair whose density_ref names no volume.difference "
            "section (spec § 5.16).",
            _err("E_REF_UNRESOLVED"), None)


@case("energy_decomposition_pair_index_unresolved")
def _():
    a = _eda_case()
    grid = _json({"origin": [0.0, 0.0, 0.0], "voxel_vectors": [[0.5, 0, 0], [0, 0.5, 0],
                                                                 [0, 0, 0.5]],
                  "shape": [2, 2, 2]})
    data = bytes(8 * 4)
    a.add_section({"id": "nocv_2", "kind": "volume.difference", "decomposition_ref": "energy_decomposition",
                   "decomposition_role": "orbital_pair", "pair_index": 2,
                   "members": {"grid": json_member("volumes/nocv_2_grid.json", grid),
                               "data": binary_member("volumes/nocv_2.dat", data,
                                                     "float32", [2, 2, 2])}},
                  {"volumes/nocv_2_grid.json": grid, "volumes/nocv_2.dat": data})
    return (a.to_bytes(),
            "A volume.difference names orbital pair 2 of an energy_decomposition section that lists "
            "pair 1 only (spec § 5.2, § 5.16).",
            _err("E_REF_UNRESOLVED"), None)


@case("energy_decomposition_negative_tolerance")
def _():
    def edit(p):
        p["sum_rules"][0]["tolerance"] = {"value": -1e-6, "units": "hartree"}
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition sum rule with a negative tolerance (spec "
            "§ 5.16).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("energy_decomposition_scheme_unknown")
def _():
    def edit(p):
        p["scheme"] = "energy-split"
    return (_eda_case(edit).to_bytes(),
            "An energy_decomposition payload whose scheme is neither a scheme name of § 5.16 nor an "
            "x_ name (spec § 5.16).",
            _err("E_PAYLOAD_SCHEMA"), None)


# Crystallographic atom sites: displacement parameters and disorder groups
# (spec § 5.1, Crystallographic atom sites).

_MONOCLINIC = [[5.0, 0.0, 0.0], [0.0, 6.0, 0.0], [-1.2, 0.0, 6.8]]


def _crystal_atom(**extra: Any) -> dict:
    """A one-atom monoclinic cell whose atom carries ``extra``."""
    atom = {"symbol": "Fe", "position": [1.0, 1.5, 2.0], "atomic_number": 26}
    atom.update(extra)
    return {"atoms": [atom], "pbc": [True, True, True], "lattice_vectors": _MONOCLINIC}


def _crystal_archive(payload: dict) -> bytes:
    a = Archive("crystal-sites")
    a.add_structure(payload=payload)
    return a.to_bytes()


@case("adp_not_positive_definite")
def _():
    return (_crystal_archive(_crystal_atom(adp={
                "type": "Uani", "frame": "crystal",
                "aniso": [0.02, 0.02, 0.02, 0.03, 0.0, 0.0]})),
            "An anisotropic displacement tensor with U12 = 0.03 > sqrt(U11 U22) "
            "= 0.02 Å²: its second leading minor is negative, so it is not "
            "positive definite and describes no ellipsoid (spec § 5.1, "
            "Crystallographic atom sites).",
            _err("E_MEMBER_MALFORMED"), None)


@case("adp_crystal_frame_molecule")
def _():
    water = json.loads(json.dumps(WATER))
    water["atoms"][0]["adp"] = {"type": "Uani", "frame": "crystal",
                                "aniso": [0.02, 0.03, 0.04, 0.0, 0.0, 0.0]}
    return (_crystal_archive(water),
            "Water, a molecule, whose oxygen carries an anisotropic tensor in the "
            "crystal frame; the crystal frame needs reciprocal-cell lengths, so a "
            "structure periodic along all three axes (spec § 5.1).",
            _err("E_MEMBER_MALFORMED"), None)


@case("adp_aniso_without_frame")
def _():
    return (_crystal_archive(_crystal_atom(adp={
                "type": "Uani", "aniso": [0.02, 0.03, 0.04, 0.0, 0.0, 0.0]})),
            "A Uani displacement without `frame`: the six components mean nothing "
            "until the frame is stated ($defs/AtomDisplacement, spec § 5.1).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("adp_iso_with_aniso")
def _():
    return (_crystal_archive(_crystal_atom(adp={
                "type": "Uiso", "iso": 0.02, "frame": "cartesian",
                "aniso": [0.02, 0.03, 0.04, 0.0, 0.0, 0.0]})),
            "An isotropic (Uiso) displacement that also carries anisotropic "
            "components; an isotropic type has `iso` only "
            "($defs/AtomDisplacement, spec § 5.1).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("disorder_assembly_without_group")
def _():
    return (_crystal_archive(_crystal_atom(occupancy=0.5, disorder_assembly="A")),
            "An atom in disorder assembly A without a disorder group: an assembly "
            "is made of groups, so `disorder_assembly` requires `disorder_group` "
            "($defs/StructureAtom, spec § 5.1).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("disorder_group_placeholder")
def _():
    return (_crystal_archive(_crystal_atom(disorder_group=".")),
            "A disorder group written as the CIF placeholder '.'; a producer omits "
            "the field for an atom that is not disordered (spec § 5.1).",
            _err("E_PAYLOAD_SCHEMA"), None)


def _vibrations(a: Archive, convention: Any) -> dict:
    meta = _json({"frequencies": [1600.0], "displacement_convention": convention})
    data = struct.pack("<9d", *([1.0 / 3.0] * 9))
    return a.add_section(
        {"id": "vib", "kind": "vibrations",
         "members": {"metadata": json_member("vib/metadata.json", meta),
                     "displacements": binary_member("vib/displacements.bin", data,
                                                    "float64", [1, 3, 3])}},
        {"vib/metadata.json": meta, "vib/displacements.bin": data})


def _bad_convention(convention: Any, description: str):
    a = base_archive()
    _vibrations(a, convention)
    return (a.to_bytes(), description, _err("E_PAYLOAD_SCHEMA"), None)


@case("displacement_convention_contradiction")
def _():
    return _bad_convention(
        {"mass_weighted": True, "normalization": "mass_normalized"},
        "Mass-weighted displacements that claim mass_normalized, which is defined for "
        "Cartesian displacements only (spec § 5.5).")


@case("displacement_convention_incomplete")
def _():
    return _bad_convention(
        {"normalization": "unit_norm"},
        "A displacement convention without mass_weighted: the normalization alone does "
        "not say what the values are (spec § 5.5).")


@case("displacement_convention_unknown")
def _():
    return _bad_convention(
        {"mass_weighted": False, "normalization": "largest component"},
        "A normalization outside the vocabulary of spec § 5.5.")


# Powder diffraction (spec § 5.17). Each case changes one thing in a valid
# diffraction.powder pattern or diffraction.reflections table.

def _powder_ok() -> dict:
    return {"origin": "calculated",
            "radiation": {"type": "xray",
                          "lines": [{"wavelength_angstrom": 1.5406}]},
            "axis": {"quantity": "two_theta"},
            "intensity": {"convention": "arbitrary"},
            "x": [38.4, 38.5, 38.6],
            "intensities": [12.0, 96.0, 15.0]}


def _reflections_ok() -> dict:
    return {"basis": {"cell": "structure"},
            "radiation": {"type": "xray",
                          "lines": [{"wavelength_angstrom": 1.5406}]},
            "reflections": [{"hkl": [1, 1, 1], "d_angstrom": 2.33798,
                             "two_theta_deg": [38.4735], "multiplicity": 8}]}


def _diffraction_case(name: str, kind: str, edit: Callable[[dict], None],
                      description: str, code: str = "E_PAYLOAD_SCHEMA",
                      section: Optional[Callable[[dict], None]] = None) -> None:
    """Register the case ``name``: the valid payload of ``kind`` after
    ``edit``, in a section that ``section`` may change."""
    def build_case():
        powder = kind == "diffraction.powder"
        payload = _powder_ok() if powder else _reflections_ok()
        edit(payload)
        sid = "powder" if powder else "reflections"
        role = "pattern" if powder else "reflections"
        a = _payload_case(kind, sid, role, payload)
        sec = a.manifest["sections"][-1]
        sec["structure_ref"] = "structure"
        if section is not None:
            section(sec)
        return (a.to_bytes(), description, _err(code), None)
    CASES[name] = build_case


def _measured(p: dict) -> None:
    p["origin"] = "measured"
    p["source"] = {"description": "synthetic conformance data"}


def _edit(*steps: Callable[[dict], Any]) -> Callable[[dict], None]:
    def run(p: dict) -> None:
        for step in steps:
            step(p)
    return run


_P, _R = "diffraction.powder", "diffraction.reflections"
for _key, _why in (
        ("origin", "whether it was measured or calculated"),
        ("radiation", "its radiation"),
        ("axis", "what its x values are"),
        ("intensity", "its intensity convention"),
        ("x", "its x values"),
        ("intensities", "its intensities")):
    _diffraction_case(
        f"diffraction_powder_no_{_key}", _P,
        (lambda key: lambda p: p.pop(key))(_key),
        f"A diffraction.powder pattern without {_key}: a pattern states "
        f"{_why} (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_two_theta_no_wavelength", _P,
    lambda p: p["radiation"].pop("lines"),
    "A diffraction.powder pattern against 2θ whose radiation has no lines: "
    "a scattering angle means nothing without the wavelength (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_axis_unknown", _P,
    lambda p: p["axis"].update(quantity="theta"),
    "A diffraction.powder axis quantity 'theta'; the quantity is one of "
    "two_theta, q and d (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_zero_shift_on_q", _P,
    lambda p: p.update(axis={"quantity": "q", "zero_shift_deg": 0.02}),
    "A diffraction.powder q axis with a zero shift in degrees; the shift "
    "belongs to a 2θ axis (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_intensity_convention_unknown", _P,
    lambda p: p["intensity"].update(convention="cps"),
    "A diffraction.powder intensity convention 'cps'; the convention is one "
    "of counts, counts_per_second, normalized and arbitrary (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_normalized_no_rule", _P,
    lambda p: p["intensity"].update(convention="normalized"),
    "A normalized diffraction.powder pattern that does not name its "
    "normalization, maximum or area (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_length_mismatch", _P,
    lambda p: p.update(intensities=[12.0, 96.0]),
    "A diffraction.powder pattern with three x values but two intensities; "
    "the arrays have one length (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_uncertainties_length_mismatch", _P,
    lambda p: p.update(uncertainties=[3.5, 9.8, 3.9, 4.0]),
    "A diffraction.powder pattern with three points but four uncertainties; "
    "the arrays have one length (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_measured_no_source", _P,
    lambda p: p.update(origin="measured"),
    "A measured diffraction.powder pattern without its source (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_source_empty", _P,
    _edit(_measured, lambda p: p.update(source={"locator": "Figure 2a"})),
    "A measured diffraction.powder pattern whose source gives a figure but "
    "no DOI, data set, citation or description (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_measured_with_calculation", _P,
    _edit(_measured, lambda p: p.update(calculation={"theory": "kinematic"})),
    "A measured diffraction.powder pattern that carries calculation "
    "assumptions (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_processed_no_steps", _P,
    lambda p: p.update(processing={"state": "processed"}),
    "A processed diffraction.powder pattern that does not list its "
    "processing steps (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_raw_background_subtracted", _P,
    _edit(lambda p: p.update(processing={"state": "raw"}),
          lambda p: p["intensity"].update(background_subtracted=True)),
    "A diffraction.powder pattern declared raw whose background has been "
    "subtracted (spec § 5.17).")
_diffraction_case(
    "diffraction_powder_unknown_key", _P,
    lambda p: p.update(wavelength=1.5406),
    "A diffraction.powder pattern with the wavelength in a root key "
    "'wavelength'; the strict payload takes it in radiation.lines only "
    "(spec § 5.17).")
_diffraction_case(
    "diffraction_powder_overall_b_missing", _P,
    lambda p: p.update(calculation={"displacement": "overall"}),
    "A diffraction.powder calculation with an overall displacement "
    "parameter that it does not give (spec § 5.17).")

_diffraction_case(
    "diffraction_reflections_no_structure_ref", _R, lambda p: None,
    "A diffraction.reflections section without structure_ref: Miller "
    "indices mean nothing without the cell they refer to (spec § 5.17).",
    "E_SCHEMA", lambda s: s.pop("structure_ref"))
_diffraction_case(
    "diffraction_reflections_structure_ref_unresolved", _R, lambda p: None,
    "A diffraction.reflections section whose structure_ref names a section "
    "that does not exist (spec § 4.1, § 5.17).",
    "E_REF_UNRESOLVED", lambda s: s.update(structure_ref="crystal"))
for _key, _why in (
        ("basis", "the cell basis of its indices"),
        ("radiation", "its radiation"),
        ("reflections", "its rows")):
    _diffraction_case(
        f"diffraction_reflections_no_{_key}", _R,
        (lambda key: lambda p: p.pop(key))(_key),
        f"A diffraction.reflections table without {_key}: a table states "
        f"{_why} (spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_transformed_no_matrix", _R,
    lambda p: p.update(basis={"cell": "transformed"}),
    "A diffraction.reflections table in a transformed basis that does not "
    "give the transformation (spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_structure_basis_with_matrix", _R,
    lambda p: p["basis"].update(
        transformation=[[0.0, 0.5, 0.5], [0.5, 0.0, 0.5], [0.5, 0.5, 0.0]]),
    "A diffraction.reflections table that says its indices are in the "
    "structure's basis and gives a transformation (spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_hkl_shape", _R,
    lambda p: p["reflections"][0].update(hkl=[1, 1]),
    "A diffraction.reflections row with two Miller indices; hkl is three "
    "integers (spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_hkl_fractional", _R,
    lambda p: p["reflections"][0].update(hkl=[0.5, 1, 1]),
    "A diffraction.reflections row with a fractional Miller index; hkl is "
    "three integers (spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_no_d", _R,
    lambda p: p["reflections"][0].pop("d_angstrom"),
    "A diffraction.reflections row without its d spacing (spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_unknown_key", _R,
    lambda p: p["reflections"][0].update(two_theta=38.4735),
    "A diffraction.reflections row that names its angle 'two_theta' "
    "without the unit; the strict row takes two_theta_deg only "
    "(spec § 5.17).")
_diffraction_case(
    "diffraction_reflections_two_theta_lines_mismatch", _R,
    lambda p: p["reflections"][0].update(two_theta_deg=[38.4735, 38.5722]),
    "A diffraction.reflections row with two angles for a radiation of one "
    "line; there is one angle per line (spec § 5.17).")


# Pore analysis (spec § 5.18). Each case changes one thing in a valid
# pores.summary, pores.network or pores.size_distribution payload. The values
# are synthetic.

def _pore_settings_ok() -> dict:
    return {"probe": {"radius_angstrom": 1.82},
            "radii": {"set": "Bondi"},
            "method": {"type": "voronoi"}}


def _pores_summary_ok() -> dict:
    return {**_pore_settings_ok(),
            "diameters": {"largest_included_angstrom": 10.2876,
                          "largest_free_angstrom": 9.0462},
            "volumes": [{"definition": "probe_centre", "region": "accessible",
                         "volume_angstrom3": 480.6478}],
            "surface_areas": [{"definition": "probe_centre",
                               "region": "accessible",
                               "area_angstrom2": 172.0336}]}


def _pores_network_ok() -> dict:
    return {**_pore_settings_ok(),
            "nodes": [{"position_fractional": [0.3333333333, 0.6666666667, 0.5],
                       "diameter_angstrom": 10.2876, "system": 0},
                      {"position_fractional": [0.6666666667, 0.3333333333, 0.5],
                       "diameter_angstrom": 10.2876, "system": 0}],
            "edges": [{"nodes": [0, 1], "image": [-1, 0, 0],
                       "window_diameter_angstrom": 9.0462},
                      {"nodes": [0, 0], "image": [0, 0, 1],
                       "window_diameter_angstrom": 7.787}],
            "systems": [{"dimensionality": 3}]}


def _pores_distribution_ok() -> dict:
    return {**_pore_settings_ok(),
            "convention": "cumulative_volume",
            "normalization": "void_fraction",
            "diameters_angstrom": [7.8, 8.6, 9.4],
            "values": [1.0, 0.6, 0.2]}


_PORE_CASE = {"pores.summary": ("summary", "summary", _pores_summary_ok),
              "pores.network": ("network", "network", _pores_network_ok),
              "pores.size_distribution": ("distribution", "distribution",
                                          _pores_distribution_ok)}


def _pores_case(name: str, kind: str, edit: Callable[[dict], Any],
                description: str, code: str = "E_PAYLOAD_SCHEMA",
                section: Optional[Callable[[dict], Any]] = None) -> None:
    """Register the case ``name``: the valid payload of ``kind`` after
    ``edit``, in a section that ``section`` may change."""
    def build_case():
        sid, role, valid = _PORE_CASE[kind]
        payload = valid()
        edit(payload)
        a = _payload_case(kind, sid, role, payload)
        sec = a.manifest["sections"][-1]
        sec["structure_ref"] = "structure"
        if section is not None:
            section(sec)
        return (a.to_bytes(), description, _err(code), None)
    CASES[name] = build_case


_S, _N, _D = "pores.summary", "pores.network", "pores.size_distribution"
for _kind, _short in ((_S, "summary"), (_N, "network"),
                      (_D, "size_distribution")):
    _pores_case(
        f"pores_{_short}_no_structure_ref", _kind, lambda p: None,
        f"A {_kind} section without structure_ref: pore results belong to "
        f"the structure and cell that were analysed (spec § 5.18).",
        "E_SCHEMA", lambda s: s.pop("structure_ref"))
    _pores_case(
        f"pores_{_short}_no_probe_radius", _kind,
        lambda p: p["probe"].pop("radius_angstrom"),
        f"A {_kind} payload whose probe has no radius (spec § 5.18).")
    _pores_case(
        f"pores_{_short}_unknown_key", _kind,
        lambda p: p.update(probe_radius=1.82),
        f"A {_kind} payload with the probe radius in a root key "
        f"'probe_radius'; the strict payload takes it in "
        f"probe.radius_angstrom only (spec § 5.18).")
_pores_case(
    "pores_summary_structure_ref_unresolved", _S, lambda p: None,
    "A pores.summary section whose structure_ref names a section that does "
    "not exist (spec § 4.1, § 5.18).",
    "E_REF_UNRESOLVED", lambda s: s.update(structure_ref="framework"))
for _key, _why in (("probe", "its probe"), ("radii", "its atomic radii"),
                   ("method", "its method")):
    _pores_case(
        f"pores_summary_no_{_key}", _S,
        (lambda key: lambda p: p.pop(key))(_key),
        f"A pores.summary payload without {_key}: an analysis states "
        f"{_why} (spec § 5.18).")
_pores_case(
    "pores_summary_radii_unidentified", _S,
    lambda p: p.update(radii={"source": "program default"}),
    "A pores.summary payload whose radii give a source but neither the name "
    "of the set nor the table (spec § 5.18).")
_pores_case(
    "pores_summary_radius_no_symbol", _S,
    lambda p: p.update(radii={"table": [{"radius_angstrom": 1.88}]}),
    "A pores.summary radii table row without its element symbol "
    "(spec § 5.18).")
_pores_case(
    "pores_summary_method_unknown", _S,
    lambda p: p["method"].update(type="delaunay"),
    "A pores.summary method type 'delaunay'; the type is one of grid, "
    "voronoi and monte_carlo (spec § 5.18).")
_pores_case(
    "pores_summary_grid_no_resolution", _S,
    lambda p: p.update(method={"type": "grid"}),
    "A pores.summary grid analysis that does not state its resolution "
    "(spec § 5.18).")
_pores_case(
    "pores_summary_monte_carlo_no_samples", _S,
    lambda p: p.update(method={"type": "monte_carlo"}),
    "A pores.summary Monte Carlo analysis that does not state its number "
    "of samples (spec § 5.18).")
_pores_case(
    "pores_summary_no_results", _S,
    lambda p: [p.pop(k) for k in ("diameters", "volumes", "surface_areas")],
    "A pores.summary payload with settings but no diameter, volume or "
    "surface area (spec § 5.18).")
_pores_case(
    "pores_summary_diameters_empty", _S,
    lambda p: p.update(diameters={"uncertainty_angstrom": 0.1}),
    "A pores.summary diameters object with an uncertainty but no diameter "
    "(spec § 5.18).")
_pores_case(
    "pores_summary_negative_diameter", _S,
    lambda p: p["diameters"].update(largest_free_angstrom=-1.0),
    "A pores.summary largest free sphere of negative diameter; a diameter "
    "that was not determined is left out (spec § 5.18).")
_pores_case(
    "pores_summary_volume_no_definition", _S,
    lambda p: p["volumes"][0].pop("definition"),
    "A pores.summary volume that does not name its definition "
    "(spec § 5.18).")
_pores_case(
    "pores_summary_volume_no_region", _S,
    lambda p: p["volumes"][0].pop("region"),
    "A pores.summary volume that does not say which part of the void it "
    "covers (spec § 5.18).")
_pores_case(
    "pores_summary_volume_fraction_above_one", _S,
    lambda p: p["volumes"][0].update(fraction=69.4),
    "A pores.summary volume fraction given in percent; it is a fraction of "
    "the cell volume between 0 and 1 (spec § 5.18).")
_pores_case(
    "pores_summary_gravimetric_no_density", _S,
    lambda p: p["surface_areas"][0].update(area_m2_per_g=25932.0),
    "A pores.summary gravimetric surface area without the density it was "
    "converted with (spec § 5.18).")
_pores_case(
    "pores_summary_area_definition_unknown", _S,
    lambda p: p["surface_areas"][0].update(definition="bet"),
    "A pores.summary surface area of definition 'bet'; the definition is "
    "probe_centre or connolly (spec § 5.18).")
_pores_case(
    "pores_summary_structure_sha256_malformed", _S,
    lambda p: p.update(structure_sha256="3f2a9c0d5b7e4a16"),
    "A pores.summary structure_sha256 of 16 hex digits; it is the 64-digit "
    "sha256 of the structure member (spec § 5.18).")

for _key, _why in (("nodes", "its nodes"),
                   ("edges", "its edges, an empty list when it has none")):
    _pores_case(
        f"pores_network_no_{_key}", _N,
        (lambda key: lambda p: p.pop(key))(_key),
        f"A pores.network payload without {_key}: a network states {_why} "
        f"(spec § 5.18).")
_pores_case(
    "pores_network_node_no_position", _N,
    lambda p: p["nodes"][0].pop("position_fractional"),
    "A pores.network node without its fractional position (spec § 5.18).")
_pores_case(
    "pores_network_node_no_diameter", _N,
    lambda p: p["nodes"][0].pop("diameter_angstrom"),
    "A pores.network node without its included-sphere diameter "
    "(spec § 5.18).")
_pores_case(
    "pores_network_node_negative_diameter", _N,
    lambda p: p["nodes"][0].update(diameter_angstrom=-10.2876),
    "A pores.network node of negative diameter (spec § 5.18).")
_pores_case(
    "pores_network_node_system_out_of_range", _N,
    lambda p: p["nodes"][1].update(system=1),
    "A pores.network node in system 1 of a payload with one system; a "
    "system index names a row of systems (spec § 5.18).")
_pores_case(
    "pores_network_node_system_without_systems", _N,
    lambda p: p.pop("systems"),
    "A pores.network payload whose nodes name a system although it lists "
    "none (spec § 5.18).")
_pores_case(
    "pores_network_edge_no_image", _N,
    lambda p: p["edges"][0].pop("image"),
    "A pores.network edge without the image offset of its second node: in a "
    "periodic cell the two node indices alone do not say which neighbour is "
    "meant (spec § 5.18).")
_pores_case(
    "pores_network_edge_image_shape", _N,
    lambda p: p["edges"][0].update(image=[-1, 0]),
    "A pores.network edge with a two-component image offset; it is three "
    "integers (spec § 5.18).")
_pores_case(
    "pores_network_edge_image_fractional", _N,
    lambda p: p["edges"][0].update(image=[-0.5, 0, 0]),
    "A pores.network edge with a fractional image offset; it is three "
    "integers (spec § 5.18).")
_pores_case(
    "pores_network_edge_no_nodes", _N,
    lambda p: p["edges"][0].pop("nodes"),
    "A pores.network edge without its two node indices (spec § 5.18).")
_pores_case(
    "pores_network_edge_index_out_of_range", _N,
    lambda p: p["edges"][0].update(nodes=[0, 2]),
    "A pores.network edge to node 2 of a payload with two nodes; a node "
    "index names a row of nodes (spec § 5.18).")
_pores_case(
    "pores_network_edge_self_no_image", _N,
    lambda p: p["edges"][1].update(image=[0, 0, 0]),
    "A pores.network edge from a node to itself with image [0, 0, 0]; such "
    "an edge ends at another periodic image (spec § 5.18).")
_pores_case(
    "pores_network_edge_no_window", _N,
    lambda p: p["edges"][0].pop("window_diameter_angstrom"),
    "A pores.network edge without its window diameter that is not flagged "
    "unresolved (spec § 5.18).")
_pores_case(
    "pores_network_edge_negative_window", _N,
    lambda p: p["edges"][0].update(window_diameter_angstrom=-9.0462),
    "A pores.network edge with a window of negative diameter "
    "(spec § 5.18).")
_pores_case(
    "pores_network_system_no_dimensionality", _N,
    lambda p: p.update(systems=[{"label": "channels"}]),
    "A pores.network system without its dimensionality (spec § 5.18).")
_pores_case(
    "pores_network_dimensionality_out_of_range", _N,
    lambda p: p["systems"][0].update(dimensionality=4),
    "A pores.network system of dimensionality 4; it is 0 for a cavity and "
    "1 to 3 for channels (spec § 5.18).")

for _key, _why in (
        ("convention", "what its values are"),
        ("normalization", "the scale of its values"),
        ("diameters_angstrom", "its diameters"),
        ("values", "its values")):
    _pores_case(
        f"pores_size_distribution_no_{_key}", _D,
        (lambda key: lambda p: p.pop(key))(_key),
        f"A pores.size_distribution payload without {_key}: a distribution "
        f"states {_why} (spec § 5.18).")
_pores_case(
    "pores_size_distribution_convention_unknown", _D,
    lambda p: p.update(convention="cumulative"),
    "A pores.size_distribution convention 'cumulative'; the convention is "
    "one of cumulative_volume, derivative and histogram (spec § 5.18).")
_pores_case(
    "pores_size_distribution_histogram_no_bin_width", _D,
    lambda p: p.update(convention="histogram"),
    "A pores.size_distribution histogram that does not give its bin width "
    "(spec § 5.18).")
_pores_case(
    "pores_size_distribution_bin_width_on_cumulative", _D,
    lambda p: p.update(bin_width_angstrom=0.8),
    "A cumulative pores.size_distribution with a bin width; the width "
    "belongs to a histogram (spec § 5.18).")
_pores_case(
    "pores_size_distribution_length_mismatch", _D,
    lambda p: p.update(values=[1.0, 0.6]),
    "A pores.size_distribution with three diameters but two values; the "
    "arrays have one length (spec § 5.18).")
_pores_case(
    "pores_size_distribution_negative_diameter", _D,
    lambda p: p.update(diameters_angstrom=[-7.8, 8.6, 9.4]),
    "A pores.size_distribution with a negative pore diameter "
    "(spec § 5.18).")


# Electrochemistry (spec § 5.19). Each case changes one thing in a valid
# electrochemistry.series or electrochemistry.impedance payload.

def _series_ok() -> dict:
    return {"origin": "calculated",
            "axis": {"quantity": "potential"},
            "value": {"quantity": "current_density",
                      "sign_convention": "anodic_positive",
                      "normalization": {"basis": "geometric_area"}},
            "x": [0.0, 0.1, 0.2],
            "y": [0.0, 1.0e-4, 5.0e-4],
            "reference": {"electrode": "she"},
            "calculation": {"basis": "model"}}


def _impedance_ok() -> dict:
    return {"origin": "calculated",
            "impedance": {"quantity": "impedance",
                          "imaginary_convention": "im_z"},
            "frequencies_hz": [1000.0, 100.0, 10.0],
            "z_real": [10.5, 40.0, 105.0],
            "z_imaginary": [-8.0, -45.0, -20.0],
            "calculation": {"basis": "model"}}


_ECHEM_CASE = {
    "electrochemistry.series": ("series", "series", _series_ok),
    "electrochemistry.impedance": ("impedance", "impedance", _impedance_ok),
}


def _echem_case(name: str, kind: str, edit: Callable[[dict], Any],
                description: str) -> None:
    """Register the case ``name``: the valid payload of ``kind`` after
    ``edit``. Every case is an ``E_PAYLOAD_SCHEMA`` error."""
    def build_case():
        sid, role, valid = _ECHEM_CASE[kind]
        payload = valid()
        edit(payload)
        a = _payload_case(kind, sid, role, payload)
        return (a.to_bytes(), description, _err("E_PAYLOAD_SCHEMA"), None)
    CASES[name] = build_case


def _measured_series(p: dict) -> None:
    p["origin"] = "measured"
    del p["calculation"]
    p["technique"] = "steady_state_polarization"
    p["processing"] = {"state": "raw"}
    p["source"] = {"description": "synthetic conformance data"}


def _measured_impedance(p: dict) -> None:
    p["origin"] = "measured"
    del p["calculation"]
    p["perturbation"] = {"mode": "potentiostatic", "amplitude_v": 0.01}
    p["processing"] = {"state": "raw"}
    p["source"] = {"description": "synthetic conformance data"}


def _potential_value(p: dict) -> None:
    p["axis"] = {"quantity": "ph"}
    p["value"] = {"quantity": "potential", "potential_kind": "peak"}


def _echem_fit(**changes: Any) -> dict:
    fit = {"model": "linear", "origin": "producer",
           "expression": "y = a * x + b",
           "parameters": [{"name": "a", "value": 2.5e-3, "unit": "A/(cm2 V)"},
                          {"name": "b", "value": 0.0, "unit": "A/cm2"}],
           "range": {"min": 0.0, "max": 0.2}}
    fit.update(changes)
    return {k: v for k, v in fit.items() if v is not None}


_ES, _EI = "electrochemistry.series", "electrochemistry.impedance"
for _key, _why in (
        ("origin", "whether it was measured or calculated"),
        ("axis", "what its x values are"),
        ("value", "what its y values are"),
        ("x", "its x values"),
        ("y", "its y values")):
    _echem_case(
        f"electrochemistry_series_no_{_key}", _ES,
        (lambda key: lambda p: p.pop(key))(_key),
        f"An electrochemistry.series payload without {_key}: a series "
        f"states {_why} (spec § 5.19).")
for _name, _change, _text in (
    ("origin_unknown", lambda p: p.update(origin="simulated"),
     "An electrochemistry.series origin 'simulated'; the origin is measured "
     "or calculated."),
    ("measured_no_source",
     _edit(_measured_series, lambda p: p.pop("source")),
     "A measured electrochemistry.series without its source."),
    ("measured_no_technique",
     _edit(_measured_series, lambda p: p.pop("technique")),
     "A measured electrochemistry.series that does not name its technique."),
    ("measured_no_processing",
     _edit(_measured_series, lambda p: p.pop("processing")),
     "A measured electrochemistry.series that does not say how its values "
     "were treated; a source that does not say is written as the state "
     "'unknown'."),
    ("measured_with_calculation",
     _edit(_measured_series,
           lambda p: p.update(calculation={"basis": "model"})),
     "A measured electrochemistry.series that carries a calculation."),
    ("calculated_no_calculation", lambda p: p.pop("calculation"),
     "A calculated electrochemistry.series that does not say what it was "
     "calculated from."),
    ("calculation_no_basis",
     lambda p: p.update(calculation={"method": "Butler-Volmer"}),
     "An electrochemistry.series calculation without its basis: first "
     "principles, a model, or a fit to measured data."),
    ("source_empty",
     _edit(_measured_series,
           lambda p: p.update(source={"locator": "Figure 3b"})),
     "A measured electrochemistry.series whose source gives a figure but no "
     "DOI, data set, citation or description."),
    ("no_reference", lambda p: p.pop("reference"),
     "An electrochemistry.series against the potential without a reference "
     "electrode: a potential means nothing without its reference."),
    ("potential_value_no_reference",
     _edit(_potential_value, lambda p: p.pop("reference")),
     "An electrochemistry.series of peak potentials against the pH without "
     "a reference electrode."),
    ("applied_potential_no_reference",
     lambda p: (p.update(axis={"quantity": "time"},
                         settings={"applied_potential_v": 0.5}),
                p.pop("reference")),
     "An electrochemistry.series against the time with an applied potential "
     "of 0.5 V and no reference electrode."),
    ("reference_electrode_unknown",
     lambda p: p.update(reference={"electrode": "nhe"}),
     "An electrochemistry.series reference electrode 'nhe', which the list "
     "does not hold; a potential against the normal hydrogen electrode is "
     "written she with a label."),
    ("reference_other_no_label",
     lambda p: p.update(reference={"electrode": "other"}),
     "An electrochemistry.series against an 'other' reference electrode "
     "that no label names."),
    ("rhe_no_ph", lambda p: p.update(reference={"electrode": "rhe"}),
     "An electrochemistry.series against the reversible hydrogen electrode "
     "with no pH, no record of a conversion and no pH axis: an RHE "
     "potential depends on the pH."),
    ("rhe_ph_unknown",
     lambda p: p.update(reference={"electrode": "rhe"},
                        conditions={"ph": None}),
     "An electrochemistry.series against the reversible hydrogen electrode "
     "whose pH is null (unknown); the RHE scale needs the number or the "
     "record of the conversion."),
    ("no_sign_convention", lambda p: p["value"].pop("sign_convention"),
     "An electrochemistry.series current density that does not declare "
     "whether anodic or cathodic currents are positive; the sign convention "
     "is declared, not assumed."),
    ("sign_convention_unknown",
     lambda p: p["value"].update(sign_convention="iupac"),
     "An electrochemistry.series sign convention 'iupac'; the convention is "
     "anodic_positive or cathodic_positive."),
    ("sign_convention_on_potential",
     _edit(_potential_value,
           lambda p: p["value"].update(sign_convention="anodic_positive")),
     "An electrochemistry.series of potentials that carries the sign "
     "convention of a current."),
    ("potential_no_kind",
     _edit(_potential_value, lambda p: p["value"].pop("potential_kind")),
     "An electrochemistry.series of potentials that does not say which "
     "potential they are: a peak potential is not an equilibrium potential, "
     "so the kind is required."),
    ("potential_kind_unknown",
     _edit(_potential_value,
           lambda p: p["value"].update(potential_kind="oxidation")),
     "An electrochemistry.series potential kind 'oxidation'; the kind is "
     "one of peak, half_wave, formal, equilibrium, onset and other."),
    ("potential_kind_on_current",
     lambda p: p["value"].update(potential_kind="peak"),
     "An electrochemistry.series current density that carries a potential "
     "kind."),
    ("onset_no_definition",
     _edit(_potential_value,
           lambda p: p["value"].update(potential_kind="onset")),
     "An electrochemistry.series of onset potentials without the criterion "
     "that defines the onset."),
    ("current_density_no_normalization",
     lambda p: p["value"].pop("normalization"),
     "An electrochemistry.series current density that does not name the "
     "area it was divided by."),
    ("current_density_mass_basis",
     lambda p: p["value"].update(normalization={"basis": "mass"}),
     "An electrochemistry.series current density, a current per area, "
     "whose normalization names a mass."),
    ("current_per_mass_area_basis",
     lambda p: p["value"].update(quantity="current_per_mass"),
     "An electrochemistry.series current per mass whose normalization names "
     "an area."),
    ("current_with_normalization",
     lambda p: p["value"].update(quantity="current"),
     "An electrochemistry.series current in ampere that carries a "
     "normalization."),
    ("normalization_area_not_positive",
     lambda p: p["value"]["normalization"].update(area_cm2=0.0),
     "An electrochemistry.series normalization with an area of zero."),
    ("value_quantity_unknown",
     lambda p: p["value"].update(quantity="impedance"),
     "An electrochemistry.series value quantity 'impedance'; an impedance "
     "spectrum is the kind electrochemistry.impedance."),
    ("axis_unknown", lambda p: p.update(axis={"quantity": "frequency"}),
     "An electrochemistry.series axis quantity 'frequency'; the axis is one "
     "of potential, time, ph, scan_rate, concentration and temperature."),
    ("concentration_no_species",
     lambda p: p.update(axis={"quantity": "concentration"}),
     "An electrochemistry.series against a concentration that does not name "
     "the species."),
    ("cv_no_scan_rate",
     _edit(_measured_series,
           lambda p: p.update(technique="cyclic_voltammetry")),
     "A cyclic voltammogram without its scan rate; an unknown scan rate is "
     "written as null."),
    ("swv_no_frequency",
     _edit(_measured_series,
           lambda p: p.update(technique="square_wave_voltammetry",
                              settings={"amplitude_v": 0.025,
                                        "step_potential_v": 0.004})),
     "A square-wave voltammogram that gives its amplitude and step but not "
     "its frequency; an unknown frequency is written as null."),
    ("chronoamperometry_no_applied_potential",
     _edit(_measured_series,
           lambda p: p.update(technique="chronoamperometry",
                              axis={"quantity": "time"}, settings={})),
     "A chronoamperometry trace without the applied potential; an unknown "
     "one is written as null."),
    ("scan_rate_not_positive",
     lambda p: p.update(settings={"scan_rate_v_per_s": 0.0}),
     "An electrochemistry.series scan rate of zero."),
    ("setting_unknown_as_text",
     lambda p: p.update(settings={"scan_rate_v_per_s": "unknown"}),
     "An electrochemistry.series scan rate given as the text 'unknown'; an "
     "unknown value is null."),
    ("technique_other_no_label",
     _edit(_measured_series, lambda p: p.update(technique="other")),
     "An electrochemistry.series of an 'other' technique that no "
     "technique_label names."),
    ("processed_no_steps",
     lambda p: p.update(processing={"state": "processed"}),
     "A processed electrochemistry.series that does not list its processing "
     "steps."),
    ("raw_with_steps",
     lambda p: p.update(processing={"state": "raw", "steps": [
         {"type": "smoothing"}]}),
     "An electrochemistry.series declared raw that lists a processing "
     "step."),
    ("first_principles_no_potential_reference",
     _edit(_potential_value,
           lambda p: p.update(calculation={"basis": "first_principles"})),
     "A potential calculated from first principles that does not record "
     "how it was placed on the scale of its reference electrode."),
    ("absolute_potential_no_value",
     _edit(_potential_value,
           lambda p: p.update(calculation={
               "basis": "first_principles",
               "potential_reference": {"model": "absolute_potential"}})),
     "A potential calculated with an absolute reference potential that it "
     "does not give; published values differ."),
    ("fit_no_expression",
     lambda p: p.update(fits=[_echem_fit(expression=None)]),
     "An electrochemistry.series fit without its expression: a fit states "
     "its definition."),
    ("fit_no_range", lambda p: p.update(fits=[_echem_fit(range=None)]),
     "An electrochemistry.series fit without the range it was fitted over; "
     "unknown bounds are written as null."),
    ("fit_no_origin", lambda p: p.update(fits=[_echem_fit(origin=None)]),
     "An electrochemistry.series fit that does not say whether its source "
     "reported it or the producer made it."),
    ("fit_parameter_no_unit",
     lambda p: p.update(fits=[_echem_fit(
         parameters=[{"name": "a", "value": 2.5e-3}])]),
     "An electrochemistry.series fit parameter without its unit."),
    ("fit_no_parameters",
     lambda p: p.update(fits=[_echem_fit(parameters=[])]),
     "An electrochemistry.series fit with no parameters."),
    ("fit_circuit_on_linear",
     lambda p: p.update(fits=[_echem_fit(circuit="R(CR)")]),
     "A linear electrochemistry.series fit that names an equivalent "
     "circuit."),
    ("length_mismatch", lambda p: p.update(y=[0.0, 1.0e-4]),
     "An electrochemistry.series with three x values but two y values; the "
     "arrays have one length."),
    ("uncertainties_length_mismatch",
     lambda p: p.update(uncertainties=[1.0e-6, 1.0e-6, 1.0e-6, 1.0e-6]),
     "An electrochemistry.series with three points but four uncertainties; "
     "the arrays have one length."),
    ("unknown_key", lambda p: p.update(scan_rate=0.05),
     "An electrochemistry.series with the scan rate in a root key "
     "'scan_rate'; the strict payload takes it in "
     "settings.scan_rate_v_per_s only."),
    ("conditions_unknown_key", lambda p: p.update(conditions={"pH": 7.0}),
     "An electrochemistry.series whose conditions spell the pH 'pH'; the "
     "strict object takes 'ph'."),
    ("condition_unknown_as_text",
     lambda p: p.update(conditions={"ph": "unknown"}),
     "An electrochemistry.series pH given as the text 'unknown'; an unknown "
     "condition is null."),
):
    _echem_case(f"electrochemistry_series_{_name}", _ES, _change,
                _text + " (spec § 5.19)")

for _key, _why in (
        ("origin", "whether it was measured or calculated"),
        ("impedance", "what its values are"),
        ("frequencies_hz", "its frequencies"),
        ("z_real", "its real parts"),
        ("z_imaginary", "its imaginary parts")):
    _echem_case(
        f"electrochemistry_impedance_no_{_key}", _EI,
        (lambda key: lambda p: p.pop(key))(_key),
        f"An electrochemistry.impedance payload without {_key}: a spectrum "
        f"states {_why} (spec § 5.19).")
for _name, _change, _text in (
    ("no_imaginary_convention",
     lambda p: p["impedance"].pop("imaginary_convention"),
     "An electrochemistry.impedance spectrum that does not declare whether "
     "its imaginary part is Im Z or its negative; a Nyquist plot shows the "
     "negative, so the sign is declared, not assumed."),
    ("imaginary_convention_unknown",
     lambda p: p["impedance"].update(imaginary_convention="nyquist"),
     "An electrochemistry.impedance imaginary convention 'nyquist'; the "
     "convention is im_z or minus_im_z."),
    ("frequency_zero",
     lambda p: p.update(frequencies_hz=[1000.0, 100.0, 0.0]),
     "An electrochemistry.impedance spectrum with a frequency of zero; a "
     "frequency is positive."),
    ("frequency_negative",
     lambda p: p.update(frequencies_hz=[1000.0, -100.0, 10.0]),
     "An electrochemistry.impedance spectrum with a negative frequency."),
    ("length_mismatch", lambda p: p.update(z_real=[10.5, 40.0]),
     "An electrochemistry.impedance spectrum with three frequencies but two "
     "real parts; the arrays have one length."),
    ("imaginary_length_mismatch",
     lambda p: p.update(z_imaginary=[-8.0, -45.0, -20.0, -3.0]),
     "An electrochemistry.impedance spectrum with three frequencies but "
     "four imaginary parts; the arrays have one length."),
    ("measured_no_source",
     _edit(_measured_impedance, lambda p: p.pop("source")),
     "A measured electrochemistry.impedance spectrum without its source."),
    ("measured_no_perturbation",
     _edit(_measured_impedance, lambda p: p.pop("perturbation")),
     "A measured electrochemistry.impedance spectrum without its "
     "perturbation."),
    ("measured_no_processing",
     _edit(_measured_impedance, lambda p: p.pop("processing")),
     "A measured electrochemistry.impedance spectrum that does not say how "
     "its values were treated."),
    ("measured_with_calculation",
     _edit(_measured_impedance,
           lambda p: p.update(calculation={"basis": "model"})),
     "A measured electrochemistry.impedance spectrum that carries a "
     "calculation."),
    ("calculated_no_calculation", lambda p: p.pop("calculation"),
     "A calculated electrochemistry.impedance spectrum that does not say "
     "what it was calculated from."),
    ("potentiostatic_no_amplitude",
     _edit(_measured_impedance,
           lambda p: p.update(perturbation={"mode": "potentiostatic"})),
     "A potentiostatic electrochemistry.impedance spectrum without its "
     "amplitude; an unknown amplitude is written as null."),
    ("galvanostatic_no_amplitude",
     _edit(_measured_impedance,
           lambda p: p.update(perturbation={"mode": "galvanostatic",
                                            "amplitude_v": 0.01})),
     "A galvanostatic electrochemistry.impedance spectrum that gives an "
     "amplitude in volts but none in ampere."),
    ("perturbation_no_mode",
     _edit(_measured_impedance,
           lambda p: p.update(perturbation={"amplitude_v": 0.01})),
     "An electrochemistry.impedance perturbation that does not say whether "
     "it is potentiostatic or galvanostatic."),
    ("dc_potential_no_reference",
     _edit(_measured_impedance,
           lambda p: p["perturbation"].update(dc_potential_v=0.25)),
     "An electrochemistry.impedance spectrum at a bias of 0.25 V with no "
     "reference electrode: a potential means nothing without its "
     "reference."),
    ("rhe_no_ph",
     _edit(_measured_impedance,
           lambda p: p["perturbation"].update(dc_potential_v=0.25),
           lambda p: p.update(reference={"electrode": "rhe"})),
     "An electrochemistry.impedance spectrum at a bias against the "
     "reversible hydrogen electrode with no pH and no record of a "
     "conversion."),
    ("area_specific_no_normalization",
     lambda p: p["impedance"].update(quantity="area_specific_impedance"),
     "An area-specific electrochemistry.impedance spectrum that does not "
     "name the area."),
    ("area_specific_mass_basis",
     lambda p: p["impedance"].update(quantity="area_specific_impedance",
                                     normalization={"basis": "mass"}),
     "An area-specific electrochemistry.impedance spectrum whose "
     "normalization names a mass."),
    ("plain_with_normalization",
     lambda p: p["impedance"].update(
         normalization={"basis": "geometric_area"}),
     "An electrochemistry.impedance spectrum in ohm that carries a "
     "normalization."),
    ("quantity_unknown",
     lambda p: p["impedance"].update(quantity="admittance"),
     "An electrochemistry.impedance quantity 'admittance'; the quantity is "
     "impedance or area_specific_impedance."),
    ("unknown_key", lambda p: p.update(capacitance=[1.0e-5, 2.0e-5, 2.1e-5]),
     "An electrochemistry.impedance spectrum with a root key 'capacitance'; "
     "the strict payload has no derived quantities."),
    ("fit_circuit_no_circuit",
     lambda p: p.update(fits=[_echem_fit(model="equivalent_circuit")]),
     "An equivalent-circuit fit of an electrochemistry.impedance spectrum "
     "that does not name its circuit."),
    ("fit_parameter_no_value",
     lambda p: p.update(fits=[_echem_fit(
         model="equivalent_circuit", circuit="R(CR)",
         parameters=[{"name": "R_ct", "unit": "ohm"}])]),
     "An equivalent-circuit fit of an electrochemistry.impedance spectrum "
     "with an element that has no value."),
    ("fit_model_unknown",
     lambda p: p.update(fits=[_echem_fit(model="randles")]),
     "An electrochemistry.impedance fit model 'randles'; the model is "
     "linear, equivalent_circuit or other, and the circuit is named by "
     "'circuit'."),
):
    _echem_case(f"electrochemistry_impedance_{_name}", _EI, _change,
                _text + " (spec § 5.19)")


# Ghost atoms and named atom regions of a structure (spec § 5.1, vibyverse/qvf#43,
# #46). The region cases use a water dimer: the first molecule is the quantum
# region, the second the classical one.

def _ghost_water_oh(**section_extra: Any) -> Archive:
    """Water in the basis of a water-hydroxyl complex: the O and H of the
    hydroxyl are ghosts, so the atomic numbers of all atoms sum to 19 but the
    species has 10 electrons."""
    payload = json.loads(json.dumps(WATER))
    payload["atoms"] += [
        {"symbol": "O", "position": [0.0, 0.0, 2.9], "atomic_number": 8, "ghost": True},
        {"symbol": "H", "position": [0.0, 0.0, 3.87], "atomic_number": 1, "ghost": True},
    ]
    a = Archive("ghost-atoms")
    section = a.add_structure(payload=payload)
    section.update(section_extra)
    return a


@case("structure_ghost_not_boolean")
def _():
    payload = json.loads(json.dumps(WATER))
    payload["atoms"].append({"symbol": "O", "position": [0.0, 0.0, 2.9],
                             "atomic_number": 8, "ghost": "yes"})
    a = Archive("ghost-atoms")
    a.add_structure(payload=payload)
    return (a.to_bytes(),
            "A structure atom whose ghost flag is the string 'yes'; ghost is a "
            "boolean ($defs/StructureAtom, spec § 5.1, Ghost atoms).",
            _err("E_PAYLOAD_SCHEMA"), None)


@case("structure_ghost_multiplicity_parity")
def _():
    return (_ghost_water_oh(charge=0, multiplicity=2).to_bytes(),
            "Water with a ghost hydroxyl declared a neutral doublet. The ghosts "
            "carry no electrons, so the species has 10 and cannot be a doublet; "
            "counting the ghosts' atomic numbers (19 electrons) would wrongly "
            "accept it (spec § 5.1, Ghost atoms, Chemical identity).",
            _err("E_CHARGE_MULTIPLICITY"), None)


@case("structure_ghost_charge_exceeds_electrons")
def _():
    payload = {"atoms": [
        {"symbol": "H", "position": [0.0, 0.0, 0.0], "atomic_number": 1},
        {"symbol": "O", "position": [0.0, 0.0, 1.5], "atomic_number": 8, "ghost": True},
    ]}
    a = Archive("ghost-atoms")
    section = a.add_structure(payload=payload)
    section["charge"] = 2
    return (a.to_bytes(),
            "A hydrogen atom beside a ghost oxygen, declared with charge +2: the "
            "real atoms have one proton, so the electron count is -1. Counting "
            "the ghost (Z = 9 in all) would wrongly accept it (spec § 5.1, "
            "Ghost atoms).",
            _err("E_CHARGE_MULTIPLICITY"), None)


def _region_dimer(regions: Any, constraints: Any = None) -> Archive:
    """A water dimer whose payload carries ``regions``; ``constraints`` is
    written as the root block when given."""
    payload = {"atoms": [
        {"symbol": "O", "position": [0.0, 0.0, 0.0], "atomic_number": 8},
        {"symbol": "H", "position": [0.0, 0.0, 0.96], "atomic_number": 1},
        {"symbol": "H", "position": [0.0, 0.929, -0.24], "atomic_number": 1},
        {"symbol": "O", "position": [0.0, 0.0, 2.95], "atomic_number": 8},
        {"symbol": "H", "position": [0.0, 0.759, 3.538], "atomic_number": 1},
        {"symbol": "H", "position": [0.0, -0.759, 3.538], "atomic_number": 1},
    ], "regions": regions}
    a = Archive("regions")
    a.add_structure(payload=payload)
    if constraints is not None:
        a.manifest["constraints"] = constraints
    return a


_QM = {"name": "QM", "role": "qm", "atoms": [0, 1, 2]}
_MM = {"name": "MM", "role": "mm", "atoms": [3, 4, 5]}


def _link(**fields: Any) -> dict:
    out = {"name": "link", "role": "link", "atoms": [3],
           "boundary_bonds": [[1, 3]]}
    out.update(fields)
    return out


for _name, _regions, _text, _code in (
    ("region_atom_out_of_range",
     [_QM, {"name": "MM", "role": "mm", "atoms": [3, 4, 5, 6]}],
     "A region of a six-atom structure that names atom 6; region indices "
     "address the payload's atoms.", "E_MEMBER_MALFORMED"),
    ("region_name_repeated",
     [_QM, {"name": "QM", "role": "mm", "atoms": [3, 4, 5]}],
     "Two regions named 'QM'; region names are unique within a structure.",
     "E_MEMBER_MALFORMED"),
    ("region_layers_overlap",
     [_QM, {"name": "MM", "role": "mm", "atoms": [2, 3, 4, 5]}],
     "Atom 2 is in the qm region and in the mm region; an atom is in one "
     "layer of qm, qm2 and mm.", "E_MEMBER_MALFORMED"),
    ("region_boundary_bond_out_of_range",
     [_QM, _MM, _link(boundary_bonds=[[1, 7]], atoms=[3])],
     "A cut bond [1, 7] of a link region in a six-atom structure.",
     "E_MEMBER_MALFORMED"),
    ("region_boundary_bond_self",
     [_QM, _MM, _link(boundary_bonds=[[3, 3]])],
     "A cut bond [3, 3] that joins an atom to itself.", "E_MEMBER_MALFORMED"),
    ("region_boundary_bond_outside_region",
     [_QM, _MM, _link(boundary_bonds=[[1, 4]])],
     "A cut bond [1, 4] whose second atom, 4, is not an atom of its link "
     "region [3]; the second atom is the one a link atom replaces.",
     "E_MEMBER_MALFORMED"),
    ("region_boundary_bonds_not_link",
     [{"name": "QM", "role": "qm", "atoms": [0, 1, 2],
       "boundary_bonds": [[1, 3]]}, _MM],
     "A qm region that carries boundary_bonds; only a link region does "
     "($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("region_role_unknown",
     [{"name": "QM", "role": "quantum", "atoms": [0, 1, 2]}],
     "A region role 'quantum'; the role is one of the listed names or an x_ "
     "name ($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("region_atoms_empty",
     [{"name": "QM", "role": "qm", "atoms": []}],
     "A region without atoms; a region has at least one "
     "($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("region_atoms_repeated",
     [{"name": "QM", "role": "qm", "atoms": [0, 1, 1]}],
     "A region that lists atom 1 twice; region atoms are unique "
     "($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("region_no_name",
     [{"role": "qm", "atoms": [0, 1, 2]}],
     "A region without a name ($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("region_unknown_key",
     [{"name": "QM", "role": "qm", "atoms": [0, 1, 2], "method": "pbe"}],
     "A region with the key 'method'; the strict row allows its listed keys "
     "and x_ names ($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("region_multiplicity_zero",
     [{"name": "QM", "role": "qm", "atoms": [0, 1, 2], "multiplicity": 0}],
     "A region with multiplicity 0; a multiplicity is at least 1 "
     "($defs/StructureRegion).", "E_PAYLOAD_SCHEMA"),
    ("regions_empty", [],
     "A structure payload whose regions is an empty array; a payload without "
     "regions omits the key ($defs/StructurePayload).", "E_PAYLOAD_SCHEMA"),
):
    def _make(regions=_regions, text=_text, code=_code):
        return (_region_dimer(regions).to_bytes(),
                text + " (spec § 5.1, Named atom regions)", _err(code), None)
    case(_name)(_make)


@case("region_link_boundary_not_quantum")
def _():
    return (_region_dimer([{"name": "active", "role": "active", "atoms": [0, 1, 2]},
                           _MM, _link()]).to_bytes(),
            "A link region whose cut bond [1, 3] starts at atom 1, which is in no "
            "qm or qm2 region: the quantum side of the cut is not stated "
            "(spec § 5.1, Named atom regions). A warning only, the archive "
            "stays valid.",
            [{"code": "W_REGION_LINK_BOUNDARY", "severity": "warning"}], None)


@case("region_active_frozen")
def _():
    return (_region_dimer([_QM, _MM,
                           {"name": "active", "role": "active", "atoms": [0, 1, 2, 3]}],
                          {"frozen_atoms": [3, 4, 5]}).to_bytes(),
            "Atom 3 is in the active region of the archive's only structure and "
            "in the root constraints.frozen_atoms: it is said to have been both "
            "moved and held fixed (spec § 3.3, § 5.1). A warning only, the "
            "archive stays valid.",
            [{"code": "W_REGION_ACTIVE_FROZEN", "severity": "warning"}], None)


def _eda_region_case(fragment_edit) -> Archive:
    """The energy_decomposition negative base, whose water structure names
    the regions 'O' [0] and 'H2' [1, 2]; ``fragment_edit`` changes the
    payload's fragments."""
    a = Archive("negative-base")
    payload = json.loads(json.dumps(WATER))
    payload["regions"] = [{"name": "O", "role": "fragment", "atoms": [0]},
                          {"name": "H2", "role": "fragment", "atoms": [1, 2]}]
    a.add_structure(payload=payload)
    eda = _eda_ok()
    eda["fragments"][0]["region"] = "O"
    eda["fragments"][1]["region"] = "H2"
    fragment_edit(eda["fragments"])
    path = "energy_decomposition/decomposition.json"
    data = _json(eda)
    a.add_section({"id": "energy_decomposition", "kind": "energy_decomposition",
                   "members": {"decomposition": json_member(path, data)}}, {path: data})
    return a


@case("energy_decomposition_fragment_region_unknown")
def _():
    def edit(frags):
        frags[1]["region"] = "hydrogens"
    return (_eda_region_case(edit).to_bytes(),
            "An energy_decomposition fragment that names the region 'hydrogens', "
            "which its structure does not have (spec § 5.16).",
            _err("E_REF_UNRESOLVED"), None)


@case("energy_decomposition_fragment_region_atoms_differ")
def _():
    def edit(frags):
        frags[0]["region"] = "H2"
        frags[1]["region"] = "O"
    return (_eda_region_case(edit).to_bytes(),
            "Two energy_decomposition fragments whose atoms are not those of the "
            "regions they name: fragment 'O' [0] names region 'H2' [1, 2] "
            "(spec § 5.16).",
            _err("E_MEMBER_MALFORMED"), None)


# Spectrum sampling, line shapes and cuts, and spectra.2d (spec § 5.4).
# Each one-dimensional case changes one thing in a valid sampled curve; each
# spectra.2d case changes one thing in a valid plane.

def _curve_ok() -> dict:
    return {"frequencies": [400.0, 410.0, 420.0, 430.0],
            "intensities": [0.1, 0.8, 0.5, 0.1],
            "x_units": "nm", "y_units": "l_per_mol_cm",
            "sampling": "curve",
            "broadening": {"type": "gaussian", "fwhm": 12.0}}


def _sampling_case(name: str, edit: Callable[[dict], Any], description: str,
                   code: str = "E_PAYLOAD_SCHEMA",
                   kind: str = "spectra.uvvis") -> None:
    """Register the case ``name``: the valid curve after ``edit``."""
    def build_case():
        payload = _curve_ok()
        edit(payload)
        cut = payload.get("cut")
        if isinstance(cut, dict) and cut.get("plane_ref") == "plane":
            # A valid plane for the cut to name, so only the edit is wrong.
            a = _plane_archive(_plane_meta_ok(), _PLANE_X, _PLANE_Y, _PLANE_I)
            sid = kind.replace(".", "_")
            path = f"{sid}/spectrum.json"
            data = _json(payload)
            a.add_section({"id": sid, "kind": kind, "members": {
                "spectrum": json_member(path, data)}}, {path: data})
        else:
            a = _payload_case(kind, kind.replace(".", "_"), "spectrum", payload)
        return (a.to_bytes(), description, _err(code), None)
    CASES[name] = build_case


def _set(**changes: Any) -> Callable[[dict], None]:
    return lambda p: p.update(changes)


def _broaden(**b: Any) -> Callable[[dict], None]:
    return lambda p: p.update(broadening=b)


for _name, _change, _text in (
    ("sampling_unknown", _set(sampling="envelope"),
     "A spectrum with sampling 'envelope'; sampling is lines, curve or "
     "histogram."),
    ("curve_one_point", _set(frequencies=[410.0], intensities=[0.8]),
     "A sampled curve with one point; a curve has at least two."),
    ("curve_not_monotonic", _set(frequencies=[400.0, 420.0, 410.0, 430.0]),
     "A sampled curve whose x values go up, down and up again; the points of "
     "a curve are strictly monotonic."),
    ("curve_repeated_x", _set(frequencies=[400.0, 410.0, 410.0, 430.0]),
     "A sampled curve with the same x value twice; the points of a curve are "
     "strictly monotonic."),
    ("histogram_not_uniform",
     _set(sampling="histogram", frequencies=[400.0, 410.0, 420.0, 435.0]),
     "A histogram whose last bin is wider than the others; the bins of a "
     "histogram have one width."),
    ("histogram_not_monotonic",
     _set(sampling="histogram", frequencies=[430.0, 420.0, 410.0, 420.0]),
     "A histogram whose x values turn back; its bin centres are strictly "
     "monotonic."),
    ("broadening_type_unknown", _broaden(type="sinc", fwhm=12.0),
     "A broadening of type 'sinc'; the line shapes are none, gaussian, "
     "lorentzian, voigt and pseudo_voigt."),
    ("broadening_voigt_no_lorentzian", _broaden(type="voigt",
                                                 fwhm_gaussian=8.0),
     "A voigt broadening without fwhm_lorentzian; a Voigt profile names both "
     "component widths."),
    ("broadening_voigt_no_widths", _broaden(type="voigt", fwhm=12.0),
     "A voigt broadening with only a total fwhm; a Voigt profile names its "
     "Gaussian and Lorentzian widths."),
    ("broadening_pseudo_voigt_no_eta", _broaden(type="pseudo_voigt",
                                                 fwhm=12.0),
     "A pseudo_voigt broadening without eta; a pseudo-Voigt profile names its "
     "Lorentzian fraction."),
    ("broadening_pseudo_voigt_no_fwhm", _broaden(type="pseudo_voigt",
                                                  eta=0.3),
     "A pseudo_voigt broadening without fwhm; a pseudo-Voigt profile names "
     "the width of its two components."),
    ("broadening_eta_out_of_range", _broaden(type="pseudo_voigt", fwhm=12.0,
                                             eta=1.5),
     "A pseudo_voigt broadening with eta 1.5; the Lorentzian fraction lies in "
     "[0, 1]."),
    ("broadening_gaussian_with_component_width",
     _broaden(type="gaussian", fwhm=12.0, fwhm_gaussian=12.0),
     "A gaussian broadening with fwhm_gaussian; the component widths belong "
     "to a voigt broadening only."),
    ("broadening_lorentzian_with_eta", _broaden(type="lorentzian", fwhm=12.0,
                                                eta=1.0),
     "A lorentzian broadening with eta; the Lorentzian fraction belongs to a "
     "pseudo_voigt broadening only."),
    ("broadening_voigt_width_zero", _broaden(type="voigt", fwhm_gaussian=0.0,
                                             fwhm_lorentzian=4.0),
     "A voigt broadening with a Gaussian width of zero; widths are > 0."),
    ("cut_plane_unresolved",
     _set(cut={"plane_ref": "no_such_plane", "fixed_axis": "x",
               "type": "slice", "at_ev": 708.0}),
     "A spectrum whose cut names a plane that does not exist."),
    ("cut_slice_no_energy",
     _set(cut={"plane_ref": "plane", "fixed_axis": "x",
               "type": "slice"}),
     "A slice cut without at_ev; a slice names the energy it is taken at."),
    ("cut_integrated_with_energy",
     _set(cut={"plane_ref": "plane", "fixed_axis": "y",
               "type": "integrated", "at_ev": 2.0}),
     "An integrated cut with at_ev; an integrated cut has no single energy."),
    ("cut_fixed_axis_unknown",
     _set(cut={"plane_ref": "plane", "fixed_axis": "z",
               "type": "integrated"}),
     "A cut with fixed_axis 'z'; a plane has the axes x and y."),
    ("cut_unknown_key",
     _set(cut={"plane_ref": "plane", "fixed_axis": "x",
               "type": "slice", "at_ev": 708.0, "width_ev": 0.1}),
     "A cut with the unknown key 'width_ev'; the cut block is strict."),
):
    _sampling_case(f"spectrum_{_name}", _change, _text + " (spec § 5.4)",
                   code=("E_REF_UNRESOLVED" if _name == "cut_plane_unresolved"
                         else "E_PAYLOAD_SCHEMA"))


@case("spectrum_cut_plane_wrong_kind")
def _():
    payload = _curve_ok()
    payload["cut"] = {"plane_ref": "structure", "fixed_axis": "x",
                      "type": "slice", "at_ev": 708.0}
    a = _payload_case("spectra.xes", "spectra_xes", "spectrum", payload)
    return (a.to_bytes(),
            "A spectrum whose cut.plane_ref names the structure section; a cut "
            "names a spectra.2d section (spec § 5.4).",
            _err("E_REF_UNRESOLVED"), None)


def _plane_meta_ok() -> dict:
    return {"technique": "rixs",
            "x_axis": {"quantity": "incident_energy"},
            "y_axis": {"quantity": "energy_transfer",
                       "broadening": {"type": "gaussian", "fwhm": 0.3}},
            "intensity": "arbitrary",
            "xray": {"edge": "L3", "element": "Fe"}}


def _plane_archive(meta: dict, x: list, y: list, grid: list,
                   *, x_dtype: str = "float64", shape: Optional[list] = None,
                   component: Optional[str] = "total",
                   drop: Optional[str] = None,
                   extra_sections: Optional[Callable[[Archive], None]] = None
                   ) -> Archive:
    """A spectra.2d section ``plane`` with the given metadata and axes."""
    a = base_archive()
    if extra_sections is not None:
        extra_sections(a)
    files: dict[str, bytes] = {}
    meta_bytes = _json(meta)
    files["plane/metadata.json"] = meta_bytes
    members = {"metadata": json_member("plane/metadata.json", meta_bytes)}
    xb = struct.pack(f"<{len(x)}{'d' if x_dtype == 'float64' else 'f'}", *x)
    yb = struct.pack(f"<{len(y)}d", *y)
    flat = [v for row in grid for v in row]
    ib = struct.pack(f"<{len(flat)}d", *flat)
    for role, data, dtype, shp in (
            ("x", xb, x_dtype, [len(x)]), ("y", yb, "float64", [len(y)]),
            ("intensities", ib, "float64",
             shape if shape is not None else [len(grid), len(grid[0])])):
        path = f"plane/{role}.bin"
        files[path] = data
        members[role] = binary_member(path, data, dtype, shp)
    if drop is not None:
        del members[drop]
        files.pop(f"plane/{drop}.bin", None)
        files.pop(f"plane/{drop}.json", None)
    section: dict = {"id": "plane", "kind": "spectra.2d"}
    if component is not None:
        section["component"] = component
    section["members"] = members
    a.add_section(section, files)
    return a


_PLANE_X = [706.0, 707.0, 708.0]
_PLANE_Y = [0.0, 1.0, 2.0, 3.0]
_PLANE_I = [[0.1, 0.2, 0.1, 0.0], [0.3, 0.9, 0.4, 0.1], [0.1, 0.3, 0.2, 0.0]]


def _plane_case(name: str, description: str, code: str, *,
                meta_edit: Optional[Callable[[dict], Any]] = None,
                **kwargs: Any) -> None:
    def build_case():
        meta = _plane_meta_ok()
        if meta_edit is not None:
            meta_edit(meta)
        args = {"x": _PLANE_X, "y": _PLANE_Y, "grid": _PLANE_I}
        for key in ("x", "y", "grid"):
            if key in kwargs:
                args[key] = kwargs.pop(key)
        a = _plane_archive(meta, args["x"], args["y"], args["grid"], **kwargs)
        return (a.to_bytes(), description + " (spec § 5.4)", _err(code), None)
    CASES[name] = build_case


for _role in ("metadata", "x", "y", "intensities"):
    _plane_case(f"spectra_2d_no_{_role}",
                f"A spectra.2d section without its {_role} member; a plane "
                f"has metadata, x, y and intensities.", "E_SCHEMA",
                drop=_role)
_plane_case("spectra_2d_intensities_shape_mismatch",
            "A spectra.2d section whose intensities are [4, 3] while x has 3 "
            "and y 4 values; intensities are [n_x, n_y].",
            "E_MEMBER_MALFORMED",
            grid=[[0.1, 0.3, 0.1], [0.2, 0.9, 0.3], [0.1, 0.4, 0.2],
                  [0.0, 0.1, 0.0]])
_plane_case("spectra_2d_intensities_rank",
            "A spectra.2d section whose intensities are a flat [12] array; "
            "intensities are a two-dimensional [n_x, n_y] grid.",
            "E_SCHEMA", shape=[12])
_plane_case("spectra_2d_axis_float32",
            "A spectra.2d section whose x axis is float32; the axes are "
            "float64.", "E_SCHEMA", x_dtype="float32")
_plane_case("spectra_2d_x_not_monotonic",
            "A spectra.2d section whose incident energies are 706, 708, 707 "
            "eV; an axis is strictly monotonic.", "E_MEMBER_MALFORMED",
            x=[706.0, 708.0, 707.0])
_plane_case("spectra_2d_y_repeated",
            "A spectra.2d section whose y axis holds 1 eV twice; an axis is "
            "strictly monotonic.", "E_MEMBER_MALFORMED",
            y=[0.0, 1.0, 1.0, 3.0])
_plane_case("spectra_2d_y_not_finite",
            "A spectra.2d section with a NaN on its y axis; the axis values "
            "are finite.", "E_MEMBER_MALFORMED",
            y=[0.0, 1.0, float("nan"), 3.0])
_plane_case("spectra_2d_component_unknown",
            "A spectra.2d section with component 'resonant'; a plane is the "
            "total, direct or interference plane.", "E_SCHEMA",
            component="resonant")
_plane_case("spectra_2d_states_ref_unresolved",
            "A spectra.2d section whose metadata states_ref names a section "
            "that does not exist.", "E_REF_UNRESOLVED",
            meta_edit=lambda m: m.update(states_ref="no_such_states"))
for _name, _edit, _text in (
    ("no_x_axis", lambda m: m.pop("x_axis"),
     "A spectra.2d metadata without x_axis; a plane says what its axes are."),
    ("no_y_axis", lambda m: m.pop("y_axis"),
     "A spectra.2d metadata without y_axis; a plane says what its y axis is."),
    ("no_intensity", lambda m: m.pop("intensity"),
     "A spectra.2d metadata without intensity; a plane says what its "
     "intensities are."),
    ("intensity_unknown", lambda m: m.update(intensity="counts"),
     "A spectra.2d intensity 'counts'; a plane's intensities are arbitrary "
     "or normalized."),
    ("x_quantity_not_incident",
     lambda m: m["x_axis"].update(quantity="emission_energy"),
     "A spectra.2d x axis of quantity 'emission_energy'; x is the incident "
     "energy."),
    ("y_quantity_unknown",
     lambda m: m["y_axis"].update(quantity="incident_energy"),
     "A spectra.2d y axis of quantity 'incident_energy'; y is the emission "
     "energy or the energy transfer."),
    ("y_axis_no_quantity", lambda m: m["y_axis"].pop("quantity"),
     "A spectra.2d y axis without quantity; the flag says whether y is the "
     "emission energy or the energy transfer."),
    ("axis_units", lambda m: m["x_axis"].update(units="cm-1"),
     "A spectra.2d x axis that declares units 'cm-1'; the axes are in eV, "
     "fixed by the kind, and the axis object is strict."),
    ("unknown_key", lambda m: m.update(contributions=[]),
     "A spectra.2d metadata with the root key 'contributions'; the payload "
     "is strict."),
    ("technique_unknown", lambda m: m.update(technique="2dir"),
     "A spectra.2d technique '2dir'; the techniques are rixs and rxes."),
    ("broadening_voigt_no_widths",
     lambda m: m["y_axis"].update(broadening={"type": "voigt", "fwhm": 0.3}),
     "A spectra.2d y-axis voigt broadening without its component widths."),
    ("broadening_units",
     lambda m: m["y_axis"].update(broadening={"type": "gaussian", "fwhm": 0.3,
                                              "units": "ev"}),
     "A spectra.2d axis broadening with units; its widths are in eV, fixed "
     "by the kind."),
    ("xray_intensity",
     lambda m: m["xray"].update(intensity="arbitrary"),
     "A spectra.2d xray block with intensity; the payload's own intensity "
     "says what the values are."),
):
    _plane_case(f"spectra_2d_{_name}", _text, "E_PAYLOAD_SCHEMA",
                meta_edit=_edit)


# Anharmonic vibrational data (spec § 5.4, § 5.5). Each case changes one thing
# in a valid vibrations metadata payload with an anharmonic block, or in the
# peaks of a valid IR spectrum. The values are synthetic.

def _anharmonic_ok() -> dict:
    return {"frequencies": [1648.0, 3832.0, 3943.0],
            "anharmonic": {
                "method": "vpt2",
                "fundamentals": [1591.6, 3655.9, 3755.8],
                "fundamental_ir_intensities": [69.5, 3.1, 52.7],
                "constants": [[-16.8, -17.0, -19.2],
                              [-17.0, -42.6, -165.0],
                              [-19.2, -165.0, -46.4]],
                "zpve": {"value": 4614.4, "units": "cm-1"},
                "bands": [{"modes": [{"mode_index": 0, "quanta": 2}],
                           "wavenumber_cm": 3149.6},
                          {"modes": [{"mode_index": 0, "quanta": 1},
                                     {"mode_index": 2, "quanta": 1}],
                           "wavenumber_cm": 5328.2}],
                "resonances": [{"type": "darling_dennison", "modes": [1, 2]}]}}


def _anharmonic_case(name: str, edit: Callable[[dict], Any],
                     description: str, code: str = "E_PAYLOAD_SCHEMA") -> None:
    """Register ``name``: a three-mode vibrations section whose metadata is
    the valid anharmonic payload after ``edit``."""
    def build_case():
        payload = _anharmonic_ok()
        edit(payload)
        a = base_archive()
        meta = _json(payload)
        disp = struct.pack("<27d", *([0.1] * 27))
        a.add_section(
            {"id": "vibrations", "kind": "vibrations",
             "members": {
                 "metadata": json_member("vibrations/metadata.json", meta),
                 "displacements": binary_member(
                     "vibrations/displacements.bin", disp, "float64", [3, 3, 3])}},
            {"vibrations/metadata.json": meta,
             "vibrations/displacements.bin": disp})
        return (a.to_bytes(), description, _err(code), None)
    CASES[name] = build_case


def _anharm(edit: Callable[[dict], Any]) -> Callable[[dict], Any]:
    return lambda p: edit(p["anharmonic"])


for _name, _change, _text in (
    ("no_method", _anharm(lambda b: b.pop("method")),
     "An anharmonic block without method"),
    ("method_unknown", _anharm(lambda b: b.update(method="anharmonic")),
     "An anharmonic method 'anharmonic', not vpt2, gvpt2, vscf, vci or an x_ name"),
    ("no_results", _anharm(lambda b: [b.pop(k) for k in
                                      ("fundamentals", "constants", "bands",
                                       "zpve")]),
     "An anharmonic block with a method and no fundamentals, constants, bands "
     "or zero-point energy"),
    ("unknown_key", _anharm(lambda b: b.update(rotational_constants=[1.0, 2.0, 3.0])),
     "An anharmonic block with a key 'rotational_constants'; the strict block "
     "takes the keys of spec § 5.5 and x_ keys only"),
    ("fundamentals_length", _anharm(lambda b: b["fundamentals"].pop()),
     "Two anharmonic fundamentals for a section of three modes"),
    ("intensities_length",
     _anharm(lambda b: b["fundamental_ir_intensities"].append(1.0)),
     "Four fundamental IR intensities for a section of three modes"),
    ("constants_not_square", _anharm(lambda b: b["constants"][1].pop()),
     "An anharmonic constants matrix whose second row has two entries"),
    ("constants_shape",
     _anharm(lambda b: b.update(constants=[[-16.8, -17.0], [-17.0, -42.6]])),
     "A 2 x 2 anharmonic constants matrix for a section of three modes"),
    ("constants_asymmetric",
     _anharm(lambda b: b["constants"][2].__setitem__(1, -156.0)),
     "Anharmonic constants with x_23 = -165.0 and x_32 = -156.0; the matrix is "
     "symmetric"),
    ("constants_null_asymmetric",
     _anharm(lambda b: b["constants"][0].__setitem__(2, None)),
     "Anharmonic constants with x_13 null and x_31 a number; a pair is null "
     "in both places or in neither"),
    ("imaginary_fundamental",
     lambda p: p["frequencies"].__setitem__(0, -412.0),
     "A fundamental for mode 0, whose harmonic frequency is imaginary "
     "(-412 cm-1); its fundamental is null"),
    ("band_mode_out_of_range",
     _anharm(lambda b: b["bands"][1]["modes"][1].update(mode_index=3)),
     "A combination band naming mode 3 in a section of three modes"),
    ("band_mode_repeated",
     _anharm(lambda b: b["bands"][1]["modes"][1].update(mode_index=0)),
     "A band listing mode 0 twice; each mode appears once with its quanta"),
    ("band_one_quantum",
     _anharm(lambda b: b["bands"][0]["modes"][0].update(quanta=1)),
     "A band of one quantum of one mode, which is a fundamental, not an "
     "overtone or combination band"),
    ("band_zero_quanta",
     _anharm(lambda b: b["bands"][0]["modes"][0].update(quanta=0)),
     "A band naming a mode with zero quanta; quanta is an integer of at least 1"),
    ("band_no_wavenumber", _anharm(lambda b: b["bands"][0].pop("wavenumber_cm")),
     "A band without wavenumber_cm"),
    ("resonance_mode_out_of_range",
     _anharm(lambda b: b["resonances"][0].update(modes=[1, 5])),
     "A resonance naming mode 5 in a section of three modes"),
    ("resonance_one_mode",
     _anharm(lambda b: b["resonances"][0].update(modes=[1])),
     "A resonance of one mode; a resonance couples two or more"),
    ("resonance_type_unknown",
     _anharm(lambda b: b["resonances"][0].update(type="coriolis")),
     "A resonance of type 'coriolis', not fermi, darling_dennison or an x_ name"),
):
    _anharmonic_case(f"vibrations_anharmonic_{_name}", _change,
                     _text + " (spec § 5.5).")


def _ir_peaks_case(name: str, assignment: dict, description: str) -> None:
    def build_case():
        a = _payload_case("spectra.ir", "spectra_ir", "spectrum",
                          {"frequencies": [1591.6, 3149.6],
                           "intensities": [69.5, 0.9],
                           "peaks": [{"x": 3149.6, "y": 0.9,
                                      "assignment": assignment}]})
        return (a.to_bytes(), description, _err("E_PAYLOAD_SCHEMA"), None)
    CASES[name] = build_case


_ir_peaks_case(
    "spectrum_peak_mode_index_and_modes",
    {"mode_index": 0, "modes": [{"mode_index": 0, "quanta": 2}]},
    "A spectrum peak whose assignment has both mode_index and modes; it names "
    "one quantum of one mode or a list of quanta, not both (spec § 5.4).")
_ir_peaks_case(
    "spectrum_peak_modes_repeated",
    {"modes": [{"mode_index": 0, "quanta": 1}, {"mode_index": 0, "quanta": 1}]},
    "A spectrum peak whose assignment.modes lists mode 0 twice; 2ν1 is one "
    "entry with quanta 2 (spec § 5.4).")
_ir_peaks_case(
    "spectrum_peak_modes_no_quanta",
    {"modes": [{"mode_index": 0}]},
    "A spectrum peak whose assignment.modes entry has no quanta (spec § 5.4).")



# Magnetic properties (spec § 5.13). Each case changes one thing in a valid
# properties.magnetic payload. The values are synthetic.

def _magnetic_ok() -> dict:
    return {"magnetizability": {
        "tensor": [[-2.331, 0.0, 0.0], [0.0, -2.404, 0.0], [0.0, 0.0, -2.391]],
        "tensor_form": "symmetrized", "gauge": "giao",
        "convention": "minus_d2e_db2",
        "explicit": [[-3.012, 0.0, 0.0], [0.0, -2.841, 0.0], [0.0, 0.0, -2.953]],
        "response": [[0.681, 0.0, 0.0], [0.0, 0.437, 0.0], [0.0, 0.0, 0.562]],
        "isotropic": -2.3753333333333333}}


def _magnetic_case(name: str, edit: Callable[[dict], Any], description: str,
                   code: str = "E_PAYLOAD_SCHEMA") -> None:
    def build_case():
        payload = _magnetic_ok()
        edit(payload["magnetizability"])
        a = _payload_case("properties.magnetic", "magnetic", "properties",
                          payload)
        return (a.to_bytes(), description, _err(code), None)
    CASES[name] = build_case


_MALFORMED = "E_MEMBER_MALFORMED"
for _name, _change, _text, _code in (
    ("no_tensor", lambda b: b.pop("tensor"),
     "A magnetizability without its tensor", "E_PAYLOAD_SCHEMA"),
    ("no_tensor_form", lambda b: b.pop("tensor_form"),
     "A magnetizability that does not say whether its tensor is raw or "
     "symmetrized", "E_PAYLOAD_SCHEMA"),
    ("no_gauge", lambda b: b.pop("gauge"),
     "A magnetizability without its gauge", "E_PAYLOAD_SCHEMA"),
    ("gauge_unknown", lambda b: b.update(gauge="london"),
     "A gauge 'london', not giao, common_origin, igauge, csgt or an x_ name",
     "E_PAYLOAD_SCHEMA"),
    ("no_convention", lambda b: b.pop("convention"),
     "A magnetizability without its sign convention", "E_PAYLOAD_SCHEMA"),
    ("common_origin_no_origin", lambda b: b.update(gauge="common_origin"),
     "A common-origin magnetizability that does not state its origin",
     "E_PAYLOAD_SCHEMA"),
    ("giao_dia_para",
     lambda b: b.update(diamagnetic=b.pop("explicit"),
                        paramagnetic=b.pop("response")),
     "A GIAO magnetizability whose explicit and response terms are filed as "
     "diamagnetic and paramagnetic; that split is not the GIAO one",
     "E_PAYLOAD_SCHEMA"),
    ("part_without_pair", lambda b: b.pop("response"),
     "An explicit term without its response term", "E_PAYLOAD_SCHEMA"),
    ("both_splits",
     lambda b: b.update(gauge="csgt", diamagnetic=b["explicit"],
                        paramagnetic=b["response"]),
     "A magnetizability with both the dia/para and the explicit/response "
     "split", "E_PAYLOAD_SCHEMA"),
    ("axes_without_values",
     lambda b: b.update(principal_axes=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                                        [0.0, 0.0, 1.0]]),
     "Principal axes without principal values", "E_PAYLOAD_SCHEMA"),
    ("unknown_key", lambda b: b.update(susceptibility_cgs=-13.0),
     "A magnetizability with a key 'susceptibility_cgs'; the strict block "
     "takes the keys of spec § 5.13 and x_ keys only", "E_PAYLOAD_SCHEMA"),
    ("not_symmetric", lambda b: b["tensor"][0].__setitem__(1, 0.01),
     "A magnetizability declared symmetrized whose tensor has χxy = 0.01 and "
     "χyx = 0", _MALFORMED),
    ("parts_do_not_sum",
     lambda b: b["response"][2].__setitem__(2, 0.462),
     "Explicit and response terms that do not sum to the tensor", _MALFORMED),
    ("isotropic_not_trace", lambda b: b.update(isotropic=-2.5),
     "An isotropic magnetizability that is not one third of the trace", _MALFORMED),
):
    _magnetic_case(f"properties_magnetic_{_name}", _change,
                   _text + " (spec § 5.13).", _code)



# Surfaces sampled at points (spec § 5.20). Each case changes one thing in a
# valid surface.points section: a cavity of four points around the water
# structure. The values are synthetic.

def _surface_meta_ok() -> dict:
    return {"purpose": "solvation_cavity", "model": "cpcm",
            "charge_scaling": {"scaled": False},
            "atom_radii_angstrom": [1.824, 1.32, 1.32]}


def _surface_case(name: str, description: str, code: str,
                  edit: Optional[Callable[[dict, dict, dict], Any]] = None) -> None:
    """Register ``name``: a valid surface.points section after ``edit``,
    which receives the section, the binary arrays by role as
    ``(dtype, values, shape)`` and the meta payload."""
    def build_case():
        a = base_archive()
        arrays: dict = {
            "points": ("float64", [0.0, 0.0, 2.0, 0.0, 2.0, 0.0, 2.0, 0.0, 0.0,
                                   0.0, -2.0, 0.0], [4, 3]),
            "areas_angstrom2": ("float64", [12.5, 12.5, 12.5, 12.5], [4]),
            "atom_index": ("int32", [0, 1, 0, 2], [4]),
            "charge": ("float64", [0.01, -0.02, 0.0, 0.0105], [4]),
        }
        meta = _surface_meta_ok()
        section = {"id": "cavity", "kind": "surface.points",
                   "structure_ref": "structure", "members": {}}
        if edit is not None:
            edit(section, arrays, meta)
        if section.pop("_drop_meta", False):
            meta = None
        files = {}
        fmt = {"float64": "d", "int32": "i", "int64": "q"}
        for role, (dtype, values, shape) in arrays.items():
            data = struct.pack(f"<{len(values)}{fmt[dtype]}", *values)
            path = f"cavity/{role}.bin"
            section["members"][role] = binary_member(path, data, dtype, shape)
            files[path] = data
        if meta is not None:
            data = _json(meta)
            section["members"]["meta"] = json_member("cavity/meta.json", data)
            files["cavity/meta.json"] = data
        a.add_section(section, files)
        return (a.to_bytes(), description, _err(code), None)
    CASES[name] = build_case


def _set_member(role, value):
    return lambda s, arr, m: arr.__setitem__(role, value)


for _name, _text, _code, _edit in (
    ("no_structure_ref", "A surface.points section without structure_ref: "
     "the surface surrounds a structure", "E_SCHEMA",
     lambda s, arr, m: s.pop("structure_ref")),
    ("structure_ref_unresolved", "A surface.points section whose "
     "structure_ref names no section", "E_REF_UNRESOLVED",
     lambda s, arr, m: s.update(structure_ref="solute")),
    ("no_points", "A surface.points section without points", "E_SCHEMA",
     lambda s, arr, m: arr.pop("points")),
    ("points_shape", "Points of shape [6, 2]; a position has three "
     "coordinates", "E_SCHEMA",
     _set_member("points", ("float64", [0.0] * 12, [6, 2]))),
    ("no_meta", "A surface.points section without its meta member",
     "E_SCHEMA", lambda s, arr, m: s.update(_drop_meta=True)),
    ("unknown_role", "A member role 'sigma' outside the role list; a further "
     "value per point is a custom.<name> role", "E_SCHEMA",
     _set_member("sigma", ("float64", [0.001] * 4, [4]))),
    ("atom_index_float", "An atom_index member of dtype float64", "E_SCHEMA",
     _set_member("atom_index", ("float64", [0.0, 1.0, 0.0, 2.0], [4]))),
    ("charge_length", "Three charges for four points", "E_MEMBER_MALFORMED",
     _set_member("charge", ("float64", [0.01, -0.02, 0.0], [3]))),
    ("areas_length", "Five areas for four points", "E_MEMBER_MALFORMED",
     _set_member("areas_angstrom2", ("float64", [10.0] * 5, [5]))),
    ("area_zero", "A segment of area zero; every area is finite and positive",
     "E_MEMBER_MALFORMED",
     _set_member("areas_angstrom2", ("float64", [12.5, 0.0, 12.5, 12.5], [4]))),
    ("area_negative", "A segment of negative area", "E_MEMBER_MALFORMED",
     _set_member("areas_angstrom2", ("float64", [12.5, 12.5, -1.0, 12.5], [4]))),
    ("area_nan", "A segment whose area is NaN", "E_MEMBER_MALFORMED",
     _set_member("areas_angstrom2", ("float64", [12.5, 12.5, 12.5, math.nan], [4]))),
    ("atom_index_out_of_range", "A point owned by atom 3 of a structure of "
     "three atoms", "E_MEMBER_MALFORMED",
     _set_member("atom_index", ("int32", [0, 1, 3, 2], [4]))),
    ("atom_index_negative", "A point owned by atom -1", "E_MEMBER_MALFORMED",
     _set_member("atom_index", ("int64", [0, -1, 0, 2], [4]))),
    ("custom_no_meta_entry", "A custom.sigma member without its meta.custom "
     "entry", "E_MEMBER_MALFORMED",
     _set_member("custom.sigma", ("float64", [0.001] * 4, [4]))),
    ("radii_length", "Two atom radii for a structure of three atoms",
     "E_PAYLOAD_SCHEMA",
     lambda s, arr, m: m.update(atom_radii_angstrom=[1.824, 1.32])),
    ("no_purpose", "A meta payload without purpose", "E_PAYLOAD_SCHEMA",
     lambda s, arr, m: m.pop("purpose")),
    ("purpose_unknown", "A purpose 'cavity', not solvation_cavity or other",
     "E_PAYLOAD_SCHEMA", lambda s, arr, m: m.update(purpose="cavity")),
    ("other_no_description", "A surface of purpose 'other' without its "
     "description", "E_PAYLOAD_SCHEMA",
     lambda s, arr, m: m.update(purpose="other")),
    ("cavity_no_model", "A solvation cavity without its model",
     "E_PAYLOAD_SCHEMA", lambda s, arr, m: m.pop("model")),
    ("cavity_no_charge_scaling", "A solvation cavity that does not say "
     "whether its charges include f(eps)", "E_PAYLOAD_SCHEMA",
     lambda s, arr, m: m.pop("charge_scaling")),
    ("component_unknown", "A component 'reference', not solute or solvent",
     "E_PAYLOAD_SCHEMA", lambda s, arr, m: m.update(component="reference")),
    ("epsilon_zero", "A relative permittivity of 0", "E_PAYLOAD_SCHEMA",
     lambda s, arr, m: m.update(epsilon=0.0)),
    ("meta_unknown_key", "A meta key 'dielectric_energy'; the surface "
     "carries no energies, which belong to the root energies block",
     "E_PAYLOAD_SCHEMA",
     lambda s, arr, m: m.update(dielectric_energy={"value": -0.0089,
                                                   "units": "hartree"})),
):
    _surface_case(f"surface_points_{_name}", _text + " (spec § 5.20).",
                  _code, _edit)


def build(out_dir: str = OUT) -> list[str]:
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, fn in CASES.items():
        data, description, expect, limits = fn()
        assert len(data) < 100 * 1024, (name, len(data))
        with open(os.path.join(out_dir, f"{name}.qvf"), "wb") as fh:
            fh.write(data)
        expected: dict[str, Any] = {"archive": f"{name}.qvf",
                                    "description": description}
        if limits:
            expected["limits"] = limits
        expected["expect"] = expect
        with open(os.path.join(out_dir, f"{name}.expected.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(expected, fh, indent=2)
            fh.write("\n")
        written.append(name)
        print(f"  {name}.qvf  ({len(data)} bytes) -> "
              + ", ".join(e["code"] for e in expect))
    return written


if __name__ == "__main__":
    build()
