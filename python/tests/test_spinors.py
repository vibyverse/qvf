"""Public Pauli spinor profile and scalar compatibility."""

import hashlib
import json
from zipfile import ZipFile

import numpy as np
import pytest
from qvf.cli import main
from qvf.reader import Reader
from qvf.spinors import Spinors, encode, read, validate_link
from qvf.writer import Writer


def states():
    c = np.eye(2, dtype=complex).reshape(1, 2, 2, 1)
    c[0, 1, 1, 0] = 1j
    return Spinors(c, np.array([[-0.8, -0.5]]), np.ones((1, 2)))


def write_archive(path, data):
    with Writer(path, "example", "1") as writer:
        writer.add_structure(
            [{"symbol": "He", "atomic_number": 2, "position": [0.0, 0.0, 0.0]}],
            pbc=[True] * 3,
            lattice_vectors=(np.eye(3) * 8).tolist(),
        )
        sid = writer.add_wavefunction_bloch(
            [{"center": 0, "l": 0, "exponents": [1.0], "coefficients": [1.0]}],
            [[0, 0, 0]],
            np.ones((1, 1, 1, 1), complex),
            np.zeros((1, 1, 1)),
            np.full((1, 1, 1), 2.0),
            weights=[1.0],
            n_electrons=2,
            spinors=data,
        )
    return sid


def set_legacy_kind(manifest, child):
    # Change only the kind and namespace. Member bytes and digests stay identical.
    assert child["kind"] == "x_cp2k.spinors"
    child["kind"] = "x_vibyverse.spinors"
    extensions = manifest["extensions"]
    extensions["x_vibyverse"] = extensions.pop("x_cp2k")


def write_files(path, files, manifest):
    files["manifest.json"] = json.dumps(manifest).encode()
    with ZipFile(path, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)


@pytest.mark.parametrize("legacy", [False, True])
def test_complex_spinors_round_trip(tmp_path, legacy):
    path = tmp_path / "pauli.qvf"
    data = states()
    sid = write_archive(path, data)
    with ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files["manifest.json"])
    child = next(s for s in manifest["sections"] if s.get("x_parent") == sid)
    assert child["kind"] == "x_cp2k.spinors"
    assert manifest["extensions"] == {"x_cp2k": {"version": "1.0", "critical": False}}
    if legacy:
        set_legacy_kind(manifest, child)
        write_files(path, files, manifest)
    with Reader(path) as reader:
        assert reader.tensor(sid, "energies").shape == (1, 1, 1)
        result = read(reader, sid)
        np.testing.assert_array_equal(result.coefficients, data.coefficients)
        np.testing.assert_array_equal(result.energies, data.energies)
        np.testing.assert_array_equal(result.occupations, data.occupations)
    from qvf.validate import run

    assert run(path)["ok"]
    assert main(["validate", str(path)]) == 0


def test_scalar_only(tmp_path):
    path = tmp_path / "scalar.qvf"
    sid = write_archive(path, None)
    with Reader(path) as reader:
        assert read(reader, sid) is None
    assert main(["validate", str(path)]) == 0


@pytest.mark.parametrize(
    "change",
    [
        "parent",
        "occupations",
        "missing",
        "member",
        "empty",
        "energy",
        "charge",
        "shape",
    ],
)
@pytest.mark.parametrize("legacy", [False, True])
def test_invalid_spinor_extension(tmp_path, capsys, change, legacy):
    path = tmp_path / "spinors.qvf"
    sid = write_archive(path, states())
    with ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files["manifest.json"])
    child = next(s for s in manifest["sections"] if s.get("x_parent") == sid)
    if legacy:
        set_legacy_kind(manifest, child)
    if change == "parent":
        child["x_parent"] = "other"
    elif change == "missing":
        manifest["sections"].remove(child)
    elif change == "member":
        del child["members"]["x_spinor_energies"]
    elif change == "shape":
        child["members"]["x_spinor_coefficients"]["shape"] = [1, 2, 1, 2, 2]
    else:
        if change == "energy":
            member = child["members"]["x_spinor_energies"]
            raw = np.array([np.nan, 0.1], dtype="<f8").tobytes()
        elif change == "empty":
            member = child["members"]["x_spinor_coefficients"]
            raw = bytes(len(files[member["path"]]))
        else:
            member = child["members"]["x_spinor_occupations"]
            raw = np.array(
                [5.0 if change == "occupations" else 0.5, 1.0], dtype="<f8"
            ).tobytes()
        files[member["path"]] = raw
        member["sha256"] = hashlib.sha256(raw).hexdigest()
    write_files(path, files, manifest)

    assert main(["validate", "--json", str(path)]) == 1
    findings = json.loads(capsys.readouterr().out)["findings"]
    errors = [f for f in findings if f["severity"] == "error"]
    assert len(errors) == 1 and "spinor" in errors[0]["message"].lower()
    assert not any(f["code"] == "E_SHA256_MISMATCH" for f in findings)
    with Reader(path) as reader, pytest.raises(ValueError, match="(?i)spinor"):
        read(reader, sid)


def test_reject_charge_link_and_axis_errors():
    data = states()
    ref, _ = encode("wf", data, source="example")
    with pytest.raises(ValueError, match="reference"):
        validate_link("wf", ref, "x_cp2k.spinors", "other")
    with pytest.raises(ValueError, match="reference"):
        validate_link("wf", ref, "x_other.spinors", "wf")
    with pytest.raises(ValueError, match="electron count"):
        encode("wf", data, source="example", weights=[1], electrons=1)
    data.occupations[0, 0] = 1.25
    with pytest.raises(ValueError, match="Invalid Pauli"):
        encode("wf", data, source="example")
