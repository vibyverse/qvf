"""Optional read-only replay on the source collection. Run with pytest explicitly."""
import csv
import hashlib
import io
import json
import os
import re
import tomllib
import zipfile
from pathlib import Path

import numpy as np
from ase.io import read
from ase.io.trajectory import Trajectory
from ase.units import Hartree

from qvf import Reader, Writer
from qvf.convert import export_xyz
from qvf.operations import repack
from qvf.validate import validate_qvf

ROOT = Path(os.environ["BOOK_ROOT"])
CALC = ROOT / "calculations"
OBS = json.loads(Path(__file__).with_name("observables.json").read_text())


def test_sources(tmp_path):
    with (CALC / "index.csv").open() as stream:
        index = {(r["series"], Path(r["file"]).stem): r for r in csv.DictReader(stream)
                 if r["file"].endswith(".qvf")}
    for name, case in OBS.items():
        rec = index[case["series"], name]
        source = CALC / rec["file"]
        assert hashlib.sha256(source.read_bytes()).hexdigest() == rec["sha256"]
        assert validate_qvf(source)["ok"]
        dest = tmp_path / source.name
        repack(source, dest)
        with Reader(source) as a, Reader(dest) as b:
            assert a.raw_manifest == b.raw_manifest
            for section in a.raw_manifest["sections"]:
                for spec in section["members"].values():
                    assert a.read_member(spec) == b.read_member(spec)
            m = a.raw_manifest
            assert m["source"]["version"] == case["producer"]
            assert m["source"]["calculation"] == case["method"]
            assert sorted({s.kind for s in a.sections}) == case["sections"]
            p = m["provenance"]
            assert p["scf_energy"] == {"units": "hartree", "value": case["energy"]}
            assert p.get("verdict", {}).get("stability") == case["stability"]
            if name == "CH2_uhf":
                verdict = p["verdict"]
                assert verdict["scf"] == "converged" and verdict["stability"] == "verified_stable"
                assert verdict["stability_matvec_used"] == 20
                assert verdict["stability_wall_s"] < verdict["stability_wall_budget_s"] == 600
                # Ignore numeric placeholders for unreported channels.
                for channel in ("internal", "external"):
                    assert verdict[channel + "_stability"] == "not_reported"
            if "occupations" in case:
                mo = a.json("wf", "mo_metadata")
                assert mo["occupation_semantics"] == "electron_occupation"
                assert [mo[k]["occupations"] for k in ("alpha", "beta")] == case["occupations"]
                assert p["spin_diagnostic"]["s_squared"] == case["s2"]
            for s in a.sections:
                if s.kind == "reaction.path":
                    assert a.json(s.id, "metadata")["energies"] == case["energies"]
                if s.kind == "vibrations":
                    assert a.json(s.id, "metadata")["frequencies"] == case["cm_inverse"]
                if s.kind == "excited_states":
                    states = a.json(s.id, "states")["states"]
                    assert [[t["excitation_energy"]["value"], t["oscillator_strength"],
                             t["transition_dipole"]] for t in states] == case["lines"]
                if s.kind == "x_vibeqc.bloch_wavefunction":
                    meta = a.json(s.id, "mo_metadata")
                    assert meta["schema_version"] == "1.0"
                    assert meta["restart_kind"] == "closed_shell_bloch_kpoints"
                    assert meta["spin"] == "restricted"
                    assert meta["k_point_units"] == "fractional_reciprocal"
                    assert meta["coefficient_encoding"] == "complex_split_last_axis"
                    assert meta["coefficient_components"] == ["real", "imag"]
                    blocks = meta["blocks"]
                    assert [x["k_index"] for x in blocks] == list(range(meta["n_kpoints"]))
                    np.testing.assert_array_equal([x["k_point"] for x in blocks], a.tensor(s.id, "kpoints").numpy())
                    assert [x["k_weight"] for x in blocks] == case["weights"]
                    for role, key in [("occupations", "occupations_k"), ("mo_energies", "eigenvalues"),
                                      ("mo_coefficients", "coefficients")]:
                        if key in case:
                            assert [a.tensor(s.id, x[role]).tolist() for x in blocks] == case[key]


def test_gradients(tmp_path):
    with (ROOT / "docs/lab18-forces.tsv").open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 9
    total = 0
    for i, row in enumerate(rows):
        path, _, member = row["Trajectory"].partition("!")
        src = ROOT / path
        if member:
            with zipfile.ZipFile(src) as z:
                raw = z.read(member)
            archive = src.parent / Path(member).with_suffix(".qvf").name
        else:
            raw = src.read_bytes()
            archive = ROOT / "results/volume-3/lab18-recovery/interrupted" / src.with_suffix(".qvf").name
        assert hashlib.sha256(raw).hexdigest() == row["SHA256"]
        with Trajectory(io.BytesIO(raw)) as frames, Reader(archive) as reader:
            meta = reader.json("traj0", "metadata")
            coords = reader.tensor("traj0", "coords").numpy()
            symbols = [atom["symbol"] for atom in meta["atoms"]]
            assert len(frames) == len(coords) == len(meta["energies"]) == int(row["Frames"])
            total += len(frames)
            forces = []
            for frame, x, e in zip(frames, coords, meta["energies"], strict=True):
                assert frame.get_chemical_symbols() == symbols
                np.testing.assert_allclose(frame.positions, x, rtol=0, atol=1e-10)
                assert abs(frame.calc.results["energy"] / Hartree - e) < 1e-10
                forces.append(frame.calc.results["forces"])
            final = reader.raw_manifest["provenance"]["optimization"]["final_forces"]
            assert final["units"] == "eV/angstrom"
            np.testing.assert_allclose(forces[-1], final["values"], rtol=0, atol=1e-10)
        # Reconstruct a NEW projection with all gradients from the companion.
        # The original QVF holds no independent intermediate force measurements.
        gradient = -np.asarray(forces) * .529177210903 / 27.211386245988
        assert np.isfinite(gradient).all()
        dest = tmp_path / f"{i}.qvf"
        with Writer(dest, "qvf-conformance", "1", "optimization") as writer:
            writer.add_trajectory({"symbols": symbols, "kind": "optimization"},
                                  coords, energies=meta["energies"], gradient=gradient)
        xyz = dest.with_suffix(".xyz")
        export_xyz(dest, xyz)
        for frame, x, e, f in zip(read(xyz, index=":"), coords, meta["energies"], forces, strict=True):
            assert frame.get_chemical_symbols() == symbols
            np.testing.assert_allclose(frame.positions, x, rtol=0, atol=1e-10)
            assert abs(frame.get_potential_energy() / 27.211386245988 - e) < 1e-10
            np.testing.assert_allclose(frame.get_forces(), f, rtol=0, atol=1e-9)
    assert total == 649


def test_sampling():
    water = CALC / "Volume-II/Chapter-34/Water-timestep"
    for dt, target in [(.25, .0000253725), (.5, .0001006748), (1, .0003876936), (2, .0033438923)]:
        t, e, _ = np.loadtxt(water / f"water-{dt}fs.csv", delimiter=",", skiprows=1).T
        np.testing.assert_array_equal(t, np.arange(0, 100 + dt, dt))
        assert abs(np.abs(e - e[0]).max() - target) < 5.1e-11
    methanol = CALC / "Volume-II/Chapter-35/Tutorial-12-fast-methods"
    for path in [methanol / f"meoh_nvt_{temp}K.xyz" for temp in (300, 1000)]:
        times = [float(line.split()[2]) for line in path.read_text().splitlines()[1::8]]
        np.testing.assert_array_equal(times, np.arange(81) * 2.5)


def test_geometry_and_basis_identity():
    # A calculation label alone cannot distinguish the two solvent environments.
    with (CALC / "index.csv").open() as stream:
        pair = [r for r in csv.DictReader(stream) if r["series"] == "lab11"
                and Path(r["file"]).name in {"dimer_gas.qvf", "dimer_water.qvf"}]
    assert len(pair) == 2
    structures, jobs = [], []
    for row in pair:
        with Reader(CALC / row["file"]) as r:
            structures.append(r.json("structure", "structure")["atoms"])
            jobs.append(r.json("job_spec", "spec"))
    assert structures[0] == structures[1]
    assert jobs[0]["basis"] == jobs[1]["basis"] and jobs[0]["method"] == jobs[1]["method"]
    # Historical producer omission. Replaying job.spec alone would lose the solvent.
    assert jobs[0] == jobs[1] and "solvation" not in jobs[0]
    options = [tomllib.loads((CALC / r["file"]).with_suffix(".input.toml").read_text())
               ["job"]["options"] for r in pair]
    assert [o.get("solvent") for o in options] == [None, "water"]
    assert pair[0]["sha256"] != pair[1]["sha256"]


def test_slab_energy():
    free = []
    for suffix in ("", "-relaxed"):
        path = CALC / "Volume-III/Chapter-15" / ("N2-Fe111" + suffix) / "fehb.qvf"
        with Reader(path) as r:
            meta = r.json("wf_bloch_kpoints", "mo_metadata")
            assert meta["schema_version"] == "1.1"
            assert meta["restart_kind"] == "spin_density_bloch_kpoints"
            assert meta["spin"] == "unrestricted"
            for block in meta["blocks"]:
                assert {"density_alpha", "density_beta"} <= block.keys()
                assert "mo_coefficients" not in block
            m = r.raw_manifest
            run = next(s for s in m["sections"] if s["kind"] == "run.record")
            log = r.read_member(run["members"]["log"]).decode()
            f, e = map(float, re.findall(r"F = ([-.\d]+) Ha \(free energy\); E = ([-.\d]+) Ha", log)[-1])
            kt = float(re.findall(r"kBT_smearing \(Ha\) =\s*([.\d]+)", log)[-1])
            entropy = float(re.findall(r"entropy S/kB =\s*([.\d]+)", log)[-1])
            assert kt == .015 and abs(f - (e - kt * entropy)) < 1e-9
            assert abs(m["provenance"]["scf_energy"]["value"] - e) < 1e-9
            free.append(f)
    assert abs(free[0] - free[1] - .0009212929) < 1e-9
