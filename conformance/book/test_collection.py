"""External collection pilot. Synthetic data, no additional v1 fields or logs."""
import hashlib
import json

import numpy as np
import pytest

from qvf import Reader, Writer
from qvf.validate import validate_qvf


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_attempt(path, role, *, series="first", cutoff=15, spin=1, shift=0.0, exit_status=0):
    # A model surface with water. No historical slab geometry.
    parts = {"slab": [("He", 0., 0.)], "fragment": [("O", 0., 2.), ("H", .76, 2.59), ("H", -.76, 2.59)]}
    sites = sum(parts.values(), []) if role == "combined" else parts[role]
    atoms = [{"symbol": symbol, "position": [x, 0., z + shift]} for symbol, x, z in sites]
    settings = {"method": "model", "cutoff_bohr": cutoff, "multiplicity": spin, "charge": 0}
    periodic = role != "fragment"
    with Writer(path, "qvf-conformance", "1", "single point", auto_metadata=False) as w:
        w.add_structure(atoms, pbc=[periodic, periodic, False],
                        lattice_vectors=np.diag([6., 6., 15.]).tolist() if periodic else None)
        w.add_job_spec(job_type="periodic" if periodic else "molecular", method="model",
                       multiplicity=spin, charge=0, structure_ref="structure")
        w.add_run_record(program="example", job_ref="job_spec", exit_status=exit_status,
                         input_text=json.dumps({"series": series, "role": role}))
        w.set_provenance(method="model", charge=0, multiplicity=spin, scf_converged=True,
                         run_status="converged", resolved_settings=settings)
        w.set_energies({"combined": -4.01, "slab": -3., "fragment": -1.}[role])
    return {"role": role, "sha256": digest(path.read_bytes()), "file": path.name}


def difference(directory, collection):
    """Compare with the trusted collection before applying its subtraction."""
    terms = {}
    geometry = {}
    for entry in collection["inputs"]:
        role = entry["role"]
        if role in terms:
            raise ValueError("duplicate role")
        raw = (directory / entry["file"]).read_bytes()
        if digest(raw) != entry["sha256"]:
            raise ValueError("digest")
        with Reader.from_bytes(raw) as reader:
            if not reader.validate()["ok"]:
                raise ValueError("invalid archive")
            m = reader.raw_manifest
            run = next(s for s in m["sections"] if s["id"] == "run_record")
            source = json.loads(reader.read_member(run["members"]["input"]))
            if source != {"series": collection["series"], "role": role}:
                raise ValueError("wrong attempt")
            job = reader.json(run["job_ref"], "spec")
            p = m["provenance"]
            if run.get("exit_status") != 0 or p.get("scf_converged") is not True or p.get("run_status") != "converged":
                raise ValueError("unfinished attempt")
            resolved = p["resolved_settings"]
            if resolved != collection["settings"] or any(
                    job[k] != resolved[k] or p[k] != resolved[k] for k in ("method", "charge", "multiplicity")):
                raise ValueError("settings")
            structure = reader.json(job["structure_ref"], "structure")
            geometry[role] = structure
            total = m["energies"]["total"]
            if total["units"] != "hartree" or not np.isfinite(total["value"]):
                raise ValueError("energy")
            terms[role] = total["value"]
    if set(terms) != {"combined", "slab", "fragment"}:
        raise ValueError("incomplete")
    a, b, c = (geometry[k] for k in ("combined", "slab", "fragment"))
    if (a["atoms"] != b["atoms"] + c["atoms"] or a["lattice_vectors"] != b["lattice_vectors"]
            or a["pbc"] != b["pbc"] or any(c["pbc"])):
        raise ValueError("geometry")
    return terms["combined"] - terms["slab"] - terms["fragment"]


@pytest.fixture
def collection(tmp_path):
    inputs = [write_attempt(tmp_path / f"{role}.qvf", role) for role in ("combined", "slab", "fragment")]
    # External review is deliberately separate from successful SCF and exit.
    record = {"inputs": inputs, "series": "first", "review": None,
              "settings": {"method": "model", "cutoff_bohr": 15, "multiplicity": 1, "charge": 0}}
    return json.loads(json.dumps(record))


def test_matched_collection(tmp_path, collection):
    assert difference(tmp_path, collection) == pytest.approx(-.01)
    assert collection["review"] is None
    collection["inputs"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        difference(tmp_path, collection)


@pytest.mark.parametrize("change,reason", [
    ({"exit_status": 1}, "unfinished attempt"), ({"series": "repeat"}, "wrong attempt"), ({"cutoff": 60}, "settings"),
    ({"spin": 3}, "settings"), ({"shift": .001}, "geometry")])
def test_swapped_reference(tmp_path, collection, change, reason):
    replacement = write_attempt(tmp_path / "fragment.qvf", "fragment", **change)
    with pytest.raises(ValueError, match="digest"):
        difference(tmp_path, collection)
    # Even a correct new digest cannot make an unmatched fragment comparable.
    collection["inputs"][-1] = replacement
    with pytest.raises(ValueError, match=reason):
        difference(tmp_path, collection)


def write_retained_steps(tmp_path):
    path = tmp_path / "optimization.qvf"
    x = np.zeros((4, 2, 3))
    x[:, 1, 0] = [1., 1.2, .8, .8]
    gradients = np.zeros_like(x)
    gradients[:, 0, 0] = -.01
    gradients[:, 1, 0] = [.003, .005, .0015, .0015]
    cells = np.stack([np.diag([a, 6., 10.]) for a in (5., 5.3, 5.2, 5.2)])
    with Writer(path, "qvf-conformance", "1", "optimization") as w:
        w.set_provenance(run_status="failed", scf_converged=True, optimization={"converged": False})
        w.add_structure([{"symbol": "H", "position": pos.tolist()} for pos in x[-1]],
                        lattice_vectors=cells[-1].tolist(), pbc=[True, True, False])
        w.add_trajectory({"symbols": ["H", "H"], "kind": "optimization", "pbc": [True, True, False]},
                         x, lattice=cells, gradient=gradients, energies=[-1., -.9, -1.1, -1.1])
        w.add_forces(gradients[-1], stress=np.diag([.01, .02, 0.]))
    assert validate_qvf(path)["ok"]
    evidence = {"archive": digest(path.read_bytes()), "atoms": ["anchor", "mobile"],
                "frozen": ["anchor"], "max_free_component_eh_bohr": .0003,
                "frames": [[0, 0, "initial"], [0, 5, "rejected"], [0, 12, "accepted"], [1, 12, "restart"]],
                "termination": "step limit", "optimizer": "BFGS"}
    sidecar = tmp_path / "selection.json"
    sidecar.write_text(json.dumps(evidence))
    return path, sidecar


def test_retained_steps(tmp_path):
    path, sidecar = write_retained_steps(tmp_path)
    selection = json.loads(sidecar.read_text())
    assert selection["archive"] == digest(path.read_bytes())
    with Reader(path) as r:
        coords, grad, cell, energies = [r.tensor("trajectory", k).numpy()
                                        for k in ("coords", "gradient", "lattice", "energies")]
        frames = selection["frames"]
        assert len(frames) == len(coords)
        assert [(segment, step) for segment, step, status in frames if status != "rejected"] == [
            (0, 0), (0, 12), (1, 12)]
        for array in (coords, grad, cell, energies):
            np.testing.assert_array_equal(array[-1], array[-2])
        assert cell[0, 0, 0] != cell[-1, 0, 0]
        frozen = np.isin(selection["atoms"], selection["frozen"])
        assert np.all(coords[:, frozen] == coords[0, frozen])
        np.testing.assert_array_equal(r.tensor("forces", "gradient").numpy(), grad[-1])
        assert r.tensor("forces", "stress").numpy()[1, 1] == .02
        free = grad[-1, ~frozen]
        assert -free[0, 0] == -.0015
        assert np.max(abs(free)) > selection["max_free_component_eh_bohr"]
        assert np.sqrt(np.mean(free ** 2)) == pytest.approx(.0015 / np.sqrt(3))
        assert selection["termination"] == "step limit"
        assert r.raw_manifest["provenance"]["scf_converged"]
