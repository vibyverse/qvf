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
            # These legacy companion orbitals lack a k label. Check numerical
            # consistency against every block without assigning by position.
            assert r.json("wf", "basis") == r.json("wf_bloch_kpoints", "basis")
            mo = r.json("wf", "mo_metadata")
            assert mo["occupation_semantics"] == "electron_occupation"
            assert "k_point" not in mo and "companion_orbitals" not in meta
            assert meta["density_layout"] == "ao_row_ao_column"
            assert meta["density_components"] == ["real", "imag"]
            for spin in ("alpha", "beta"):
                c = r.tensor("wf", "mo_coefficients_" + spin).numpy()
                density = (c.T * mo[spin]["occupations"]) @ c.conj()
                matches = []
                for block in meta["blocks"]:
                    assert "mo_coefficients" not in block
                    d = r.tensor("wf_bloch_kpoints", block["density_" + spin]).numpy()
                    error = np.max(abs(density - (d[..., 0] + 1j * d[..., 1])))
                    if error <= 1e-8:
                        matches.append(block["k_point"])
                    else:
                        assert error > .2
                assert matches == [[0., 0., 0.]]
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


def check_cluster(cluster, payload, rows, provenance):
    assert cluster["schema_version"] == 1
    primitive = payload(cluster["primitive_structure_ref"], "structure")
    repeated = payload(cluster["structure_ref"], "structure")
    transform = np.array(cluster["supercell_matrix"])
    np.testing.assert_array_equal(transform, np.diag(cluster["nrep"]))
    cells = cluster["n_cells"]
    assert abs(np.linalg.det(transform) - cells) < 1e-10
    assert len(primitive["atoms"]) == cluster["n_atoms_unit_cell"]
    assert len(repeated["atoms"]) == cluster["n_atoms"] == cells * len(primitive["atoms"])
    lattice = np.array(repeated["lattice_vectors"])
    np.testing.assert_allclose(lattice, transform @ primitive["lattice_vectors"], rtol=0, atol=1e-10)
    np.testing.assert_allclose(lattice, np.array(cluster["cluster_lattice_bohr"]).T * .529177210903,
                               rtol=0, atol=1e-10)
    assert abs(abs(np.linalg.det(lattice / .529177210903)) - cluster["wssc_volume_bohr3"]) < 1e-8
    for row in rows:
        assert row["energy_normalization"] == "per_repeat_cell" and row["n_cells"] == cells
        assert abs(row["energy_cyclic_eh"] / cells - row["energy_eh"]) < 1e-10
    assert provenance["scf_energy"] == {"units": "hartree", "value": rows[-1]["energy_eh"]}
    return cells


def test_historical_conflicts(tmp_path):
    """Classify each original. Project only iteration rows into new scratch archives."""
    import subprocess
    from collections import Counter

    import jsonschema

    schema = json.loads((Path(__file__).parents[2] / "spec/qvf_manifest.schema.json").read_text())
    history = schema["$defs"]["ScfHistoryPayload"]
    fields = history["properties"]["iterations"]["items"]["properties"]
    counts, clusters, histories = Counter(), [], []
    names = subprocess.check_output(["git", "ls-files", "-z", "*.qvf"], cwd=ROOT)
    for name in names.decode().split("\0"):
        if not name:
            continue
        path = ROOT / name
        with zipfile.ZipFile(path) as archive:
            m = json.loads(archive.read("manifest.json"))
            sections = {s["id"]: s for s in m["sections"]}
            p = m.get("provenance", {})

            def payload(sid, role):
                return json.loads(archive.read(sections[sid]["members"][role]["path"]))

            for sid, section in sections.items():
                if section["kind"] == "wavefunction.gto":
                    basis = payload(sid, "basis")
                    n = basis.get("n_electrons")
                    if n is None or p.get("n_electrons", n) == n:
                        continue
                    atoms = payload(basis["structure_ref"], "structure")["atoms"]
                    full = sum(a["atomic_number"] for a in atoms) - p["charge"]
                    cores = {e["center"]: e["n_core_electrons"] for e in basis["ecp"]}
                    assert len(cores) == len(basis["ecp"])
                    assert all(0 <= i < len(atoms) and 0 < c <= atoms[i]["atomic_number"]
                               for i, c in cores.items())
                    assert full == p["n_electrons"] and full - sum(cores.values()) == n
                    mo = payload(sid, "mo_metadata")
                    assert mo["occupation_semantics"] == "electron_occupation"
                    channels = [mo] if "occupations" in mo else [mo["alpha"], mo["beta"]]
                    assert abs(sum(sum(c["occupations"]) for c in channels) - n) < 1e-6
                    counts[full, n] += 1
                    expected = "E_ROOT_INCONSISTENT"
                elif section["kind"] == "scf_history":
                    raw = payload(sid, "iterations")
                    rows = raw["iterations"]
                    if all(k in fields or k.startswith("x_") for row in rows for k in row):
                        continue
                    renamed = [{k if k in fields or k.startswith("x_") else "x_vibeqc_" + k: v
                                for k, v in row.items()} for row in rows]
                    assert all(len(a) == len(b) for a, b in zip(rows, renamed, strict=True))
                    jsonschema.validate({"iterations": renamed}, history)
                    dest = tmp_path / f"history-{len(histories)}.qvf"
                    with Writer(dest, "qvf-conformance", "1", "history projection") as w:
                        w.add_scf_history(renamed)
                    with Reader(dest) as reader:
                        assert reader.validate()["ok"]
                        assert reader.json("scf_history", "iterations") == {"iterations": renamed}
                    histories.append(len(rows))
                    for ref, entry in sections.items():
                        if entry["kind"] == "x_vibeqc.cyclic_cluster":
                            clusters.append(check_cluster(payload(ref, "cluster"), payload, rows, p))
                    expected = "E_PAYLOAD_SCHEMA"
                else:
                    continue
                report = validate_qvf(path)
                assert not report["ok"]
                assert {f["code"] for f in report["findings"] if f["code"].startswith("E_")} == {expected}
    assert counts == {(79, 19): 6, (158, 38): 11, (316, 76): 4, (116, 76): 4}
    assert sorted(histories) == [3, 3, 7, 10, 11]
    assert sorted(clusters) == [1, 1, 2, 8]


def test_chain_curves(tmp_path):
    from test_periodic import write_chain

    directory = CALC / "Volume-III/Chapter-02/Python-chain"
    bands = np.loadtxt(directory / "bands.csv", delimiter=",")
    dos = np.loadtxt(directory / "dos.csv", delimiter=",")
    with Reader(write_chain(tmp_path / "chain.qvf")) as reader:
        kpath = reader.json("bands", "kpath")
        ka = np.asarray(kpath["kpoints"])[:, 0] * (2 * np.pi)
        levels = reader.tensor("bands", "eigenvalues").numpy()[0]
        np.testing.assert_allclose(np.column_stack((ka, levels)), bands, rtol=0, atol=1e-11)
        energy = reader.tensor("dos_total", "energies").numpy() + kpath["fermi"]
        values = reader.tensor("dos_total", "dos").numpy()
        np.testing.assert_allclose(np.column_stack((energy, values)), dos, rtol=0, atol=1e-11)


def test_counterpoise_centres():
    """The historical producer used X/0 plus separate element fields for ghosts."""
    directory = CALC / "Volume-III/Chapter-20/Lab-18-adsorption-linkers-extended"
    sites, real, energies = {}, {}, {}
    for name in ("C", "A", "B", "A_ghostB", "B_ghostA"):
        with Reader(directory / f"cp_{name}.qvf") as reader:
            p = reader.raw_manifest["provenance"]
            assert [p[k] for k in ("method", "functional", "basis", "charge", "multiplicity")] == [
                "rks", "pbe0", "def2-svp", 0, 1]
            atoms = reader.json("structure", "structure")["atoms"]
            sites[name] = [(a.get("element", a["symbol"]), a.get("element_atomic_number", a["atomic_number"]),
                            a["position"]) for a in atoms]
            real[name] = [i for i, a in enumerate(atoms) if not a.get("ghost")]
            assert sum(sites[name][i][1] for i in real[name]) == p["n_electrons"]
            assert p["scf_energy"]["units"] == "hartree"
            energies[name] = p["scf_energy"]["value"]
    assert sites["C"] == sites["A"] + sites["B"] == sites["A_ghostB"] == sites["B_ghostA"]
    assert real["A_ghostB"] == list(range(9))
    assert real["B_ghostA"] == [9, 10, 11]
    cp = energies["C"] - energies["A_ghostB"] - energies["B_ghostA"]
    bare = energies["C"] - energies["A"] - energies["B"]
    assert abs(cp + .0102058948473) < 1e-11
    assert abs(bare + .0157971967028) < 1e-11


def test_correlation_ledger():
    with (CALC / "review/observable-checks.csv").open() as stream:
        rows = [r for r in csv.DictReader(stream) if "correlated energy sum" in r["additional_checks"]]
    assert len(rows) == 98
    for row in rows:
        path = (CALC / row["file"]).with_suffix(".qvf")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["qvf_sha256"]
        with Reader(path) as reader:
            m = reader.raw_manifest
            e = m["energies"]
            assert row["energy_scope"] == "total" and e["method"] == row["method"].lower()
            # This subset defines one additive correction. Other archives
            # can contain overlapping terms and need a separate convention.
            assert set(e["components"]) == {"correlation"}
            ref, corr, total = m["provenance"]["scf_energy"], e["components"]["correlation"], e["total"]
            assert ref["units"] == corr["units"] == total["units"] == "hartree"
            assert abs(ref["value"] + corr["value"] - total["value"]) < 1e-10
            assert abs(total["value"] - float(row["energy_Ha"])) < 1e-11


def test_correlation_programs():
    volume = CALC / "Volume-II"
    comparison = volume / "Chapter-05/Hydrogen-method-comparison/h2-curve.txt"
    ci = np.loadtxt(volume / "Chapter-04/Python-CI/h2-ci.txt", skiprows=2, max_rows=8)
    curves = np.loadtxt(comparison, skiprows=3, max_rows=8)
    # R, RHF and FCI on the same grid. The last curve column is production MP2.
    np.testing.assert_allclose(ci[:, :3], curves[:, [0, 1, 6]], atol=2e-10, rtol=0)
    np.testing.assert_allclose(curves[:, 5], curves[:, 8], atol=2e-10, rtol=0)
    np.testing.assert_allclose(ci[:, 1] + ci[:, 3], ci[:, 2], atol=2e-10, rtol=0)
    np.testing.assert_allclose(2 * ci[:, 4:6] ** 2, ci[:, 6:8], atol=3e-10, rtol=0)
    np.testing.assert_allclose(ci[:, 6:8].sum(axis=1), 2., atol=2e-10, rtol=0)
    water = (volume / "Chapter-05/Python-MP2/water-mp2.txt").read_text()
    ref, os_term, ss_term, corr, total = map(float, re.findall(r"=\s+(-[\d.]+) Eh", water))
    assert abs(os_term + ss_term - corr) < 2e-10 and abs(ref + corr - total) < 2e-10
    production = comparison.read_text().splitlines()[1].split()[-4:]
    np.testing.assert_allclose([ref, os_term, ss_term, total], np.array(production, float),
                               atol=2e-10, rtol=0)


def test_silicon_requests():
    from test_periodic import check_full_mesh

    directory = CALC / "Volume-III/Chapter-08"
    zero = {}
    files = sorted(directory.glob("Silicon-strain-mesh-*/*.qvf"))
    assert len(files) == 17
    for path in files:
        request = tomllib.loads(path.with_suffix(".input.toml").read_text())["job"]["options"]
        with Reader(path) as reader:
            m = reader.raw_manifest
            p = m["provenance"]
            assert p["scf_converged"] is True
            spec = reader.json("job_spec", "spec")
            assert "kpoints" not in spec and set(p["resolved_settings"]) == {"scf"}
            meta = reader.json("wf_bloch_kpoints", "mo_metadata")
            assert meta["k_point_units"] == "fractional_reciprocal"
            points = [b["k_point"] for b in meta["blocks"]]
            assert len(points) == meta["n_kpoints"]
            check_full_mesh(request["kpoints"], points)
            if path.stem.endswith("_+00"):
                run = next(s for s in m["sections"] if s["kind"] == "run.record")
                evidence = (reader.json("structure", "structure"), spec, p["resolved_settings"],
                            reader.read_member(run["members"]["input"]))
                assert p["scf_energy"]["units"] == "hartree"
                zero[len(points)] = (evidence, p["scf_energy"]["value"])
    assert sorted(zero) == [8, 27, 64]
    assert zero[8][0] == zero[27][0] == zero[64][0]
    np.testing.assert_allclose([zero[n][1] for n in sorted(zero)],
                               [-571.9957152741624, -572.0616064069121, -572.072850907947],
                               rtol=0, atol=1e-10)


DIAGNOSTICS = CALC / "diagnostics/Volume-III"


def test_diagnostic_digests():
    hashes = (DIAGNOSTICS / "SHA256SUMS").read_text().splitlines()
    assert len(hashes) == 288
    for line in hashes:
        expected, name = line.split(maxsplit=1)
        assert hashlib.sha256((DIAGNOSTICS / name).read_bytes()).hexdigest() == expected


def test_stability_trials():
    from test_science import occupied_spin

    with (DIAGNOSTICS / "states.csv").open() as stream:
        rows = {(r["case"], r["seed"]): r for r in csv.DictReader(stream)}
    references = sorted(DIAGNOSTICS.rglob("restricted.qvf"))
    assert len(references) == 8 and len(rows) == 16
    restarts = 0
    for path in references:
        profiles, shifts = [], []
        for seed in ("restricted", "frontier", "block"):
            with Reader(path.with_name(seed + ".qvf")) as r:
                p = r.raw_manifest["provenance"]
                verdict = p["verdict"]
                assert p["scf_converged"] and p["multiplicity"] == 1 and p["basis"] == "minix"
                assert p["scf_energy"]["units"] == "hartree"
                energy = p["scf_energy"]["value"]
                atoms = r.json("structure", "structure")["atoms"]
                if seed == "restricted":
                    reference, geometry = energy, atoms
                    assert p["method"] == "rhf" and not verdict["usable"]
                    assert verdict["internal_stability"] == "verified_stable"
                    assert verdict["external_stability"] == verdict["stability"] == "unstable"
                    external = verdict["external_stability_eigenvalue"]
                    assert external < 0 and "complex_not_tested" in verdict["stability_scope"]
                    continue
                row = rows.pop((path.parent.name, seed))
                assert p["method"] == "uhf" and p["charge"] == int(row["charge"]) and atoms == geometry
                assert abs(external - float(row["external"])) < 1e-8
                assert verdict["stability"] == "verified_stable" and verdict["stability_eigenvalue"] > 0
                assert abs(verdict["stability_eigenvalue"] - float(row["internal"])) < 1e-8
                assert verdict["internal_stability"] == verdict["external_stability"] == "not_reported"
                assert verdict["stability_restarts"] == int(row["restarts"])
                restarts += int(verdict["stability_restarts"] > 0)
                meta = r.json("wf", "mo_metadata")
                n = p["n_electrons"] // 2
                assert 2 * n == p["n_electrons"]
                for spin in ("alpha", "beta"):
                    assert meta[spin]["occupations"] == [1] * n + [0] * (meta["n_ao"] - n)
                s2 = occupied_spin(r.tensor("wf", "mo_coefficients_alpha").numpy(),
                                   r.tensor("wf", "mo_coefficients_beta").numpy(), n)
                assert abs(s2 - p["spin_diagnostic"]["s_squared"]) < 1e-7
                assert abs(s2 - float(row["S2"])) < 1e-7 and s2 > .5
                profiles.append(r.tensor("props0", "spin_population").numpy().copy())
                assert abs(profiles[-1].sum()) < 1e-6
                shifts.append(energy - reference)
                assert abs(energy - float(row["UHF_Ha"])) < 1e-10
                assert abs(shifts[-1] * 1000 - float(row["delta_mHa"])) < 1e-8
                # Fixed composite corrections belong to the external estimate only.
                estimate = float(row["restricted_total_Ha"]) + shifts[-1]
                assert abs(estimate - float(row["fixed_correction_estimate_Ha"])) < 1e-10
        assert abs(shifts[0] - shifts[1]) < 1e-8
        assert min(np.max(abs(profiles[0] - sign * profiles[1])) for sign in (-1, 1)) < .001
    assert restarts == 13 and not rows


def _evaluations(directory):
    records = [json.loads(line) for line in (directory / "summary.jsonl").read_text().splitlines()]
    with zipfile.ZipFile(directory / "evaluations.zip") as archive:
        data = [json.loads(line) for line in archive.read("evaluations.jsonl").splitlines()]
    e, x, g = (np.asarray(column) for column in zip(*data, strict=True))
    assert all(np.isfinite(a).all() for a in (e, x, g))
    return records, e, x, g


def _check_displacements(folder, settings, energy, endpoint, gradient, row):
    from test_science import derivative_error

    errors = {}
    for series in (["cartesian", "cutoff-check"] if row["case"] == "hydrated" else ["cartesian"]):
        records, e, x, g = _evaluations(folder / series)
        assert all(records[0][key] == settings[key] for key in ("numbers", "free", "cutoff_bohr"))
        probes = [r for r in records if "axis" in r]
        # Sodium has additional single points at other cutoffs before the baseline.
        baseline = len(e) - 2 * len(probes) - 1
        assert baseline == sum("cross_cutoff" in r for r in records)
        if row["case"] in ("15", "45.35"):
            cross = [r for r in records if "cross_cutoff" in r]
            assert 60 in {r["cross_cutoff"] for r in cross}
            for i, other in enumerate(cross):
                np.testing.assert_allclose(x[i], endpoint, atol=1e-9, rtol=0)
                peak = abs(g[i, settings["free"]]).max()
                assert abs(peak - other["maxg"]) < 1e-10
                if other["cross_cutoff"] == 60:
                    assert peak > .0003
        assert abs(e[baseline] - energy) < 1e-9
        np.testing.assert_allclose(x[baseline], endpoint, atol=1e-9, rtol=0)
        np.testing.assert_allclose(g[baseline], gradient, atol=1e-9, rtol=0)
        if series == "cartesian":
            expected = [(i, j, .0001) for i in settings["free"] for j in range(3)]
            assert len(expected) == int(row["components"])
        else:
            expected = [(27, j, h) for h in (5e-5, 2e-5, 1e-5, 5e-6) for j in (0, 1)]
        for k, (probe, key) in enumerate(zip(probes, expected, strict=True)):
            assert (probe["atom"], probe["axis"], probe["h"]) == key
            start = baseline + 1 + 2 * k
            pair = x[start:start + 2]
            errors[key] = derivative_error(endpoint, gradient, *key, pair, e[start:start + 2])
            if series == "cutoff-check":
                shift = np.array([4, 2, 0]) * 7.16 / .529177210903
                distances = np.linalg.norm(pair[:, 27] - pair[:, 18] + shift, axis=1)
                crossing = distances.min() <= settings["cutoff_bohr"] < distances.max()
                assert crossing == (errors[key] >= 1e-6)
    coarse = {(i, j): err for (i, j, h), err in errors.items() if h == .0001}
    failed = {key for key, err in coarse.items() if err >= 1e-6}
    assert len(failed) == int(row["failures_at_1e-4"])
    np.testing.assert_allclose(max(coarse.values()), float(row["max_error_at_1e-4"]), rtol=5e-6, atol=1e-12)
    if row["case"] == "hydrated":
        assert failed == {(27, 0), (27, 1)}
        assert all(errors[27, j, h] < 1e-6 for j in (0, 1) for h in (1e-5, 5e-6))
    else:
        assert not failed


def test_slab_refinements(tmp_path):
    with (DIAGNOSTICS / "slabs.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    bohr = .529177210903
    # The third row is the source's 40 bohr placeholder, with no periodic images.
    cell = np.diag([7.16, 7.16, 40 * bohr])
    energies, initial, final = {}, {}, {}
    total = 0
    for row in rows:
        case = row["case"]
        if case in ("15", "45.35"):
            folder = DIAGNOSTICS / "Chapter-21/Slab-sodium" / (case + "-bohr")
        else:
            folder = DIAGNOSTICS / "Chapter-20/Slab-water" / case
        records, e, x, g = _evaluations(folder / "force-relaxation")
        header = records[0]
        steps = [r for r in records if "step" in r]
        count = int(row["steps"]) + 1
        assert [r["step"] for r in steps] == list(range(count))
        # Directional probes and final reevaluation are not optimizer steps.
        e, x, g = e[:count], x[:count] * bohr, g[:count]
        total += count
        path = tmp_path / (case + ".qvf")
        with Writer(path, "qvf-conformance", "1", "optimization") as writer:
            writer.set_provenance(resolved_settings={"cutoff_bohr": header["cutoff_bohr"],
                                                     "free": header["free"]})
            writer.add_trajectory({"kind": "optimization", "atomic_numbers": header["numbers"],
                                   "pbc": [True, True, False]}, x, gradient=g, energies=e, lattice=cell)
        assert validate_qvf(path)["ok"]
        with Reader(path) as reader:
            settings = reader.raw_manifest["provenance"]["resolved_settings"]
            assert settings["cutoff_bohr"] == float(row["cutoff_bohr"])
            meta = reader.json("trajectory", "metadata")
            assert meta["atomic_numbers"] == header["numbers"] and meta["pbc"] == [True, True, False]
            np.testing.assert_array_equal(reader.tensor("trajectory", "lattice").numpy(), cell)
            coords, gradients, values = [reader.tensor("trajectory", role).numpy()
                                          for role in ("coords", "gradient", "energies")]
            np.testing.assert_array_equal(coords, x)
            np.testing.assert_array_equal(gradients, g)
            np.testing.assert_allclose(values, [s["energy"] for s in steps], atol=1e-9, rtol=0)
            free = settings["free"]
            frozen = np.setdiff1d(np.arange(coords.shape[1]), free)
            assert len(frozen) == 14 and np.all(coords[:, frozen] == coords[0, frozen])
            peaks = abs(gradients[:, free]).max(axis=(1, 2))
            np.testing.assert_allclose(peaks, [s["maxg"] for s in steps], atol=1e-9, rtol=0)
            assert peaks[-1] <= .0003 and abs(peaks[-1] - float(row["max_free_Eh_bohr"])) < 1e-10
            assert abs(values[-1] - float(row["E_Ha"])) < 1e-10
            initial[case], final[case] = coords[0].copy(), coords[-1].copy()
            energies[case] = values[-1]
            _check_displacements(folder, header, values[-1], coords[-1] / bohr, gradients[-1], row)
    assert total == 709
    np.testing.assert_allclose(final["hydrated"][:-3], initial["remove-after-refinement"], atol=1e-9, rtol=0)
    water = CALC / "Volume-III/Chapter-20/Lab-18-adsorption-linkers-extended/mono_H2O.qvf"
    with Reader(water) as reader:
        ref = reader.raw_manifest["provenance"]["scf_energy"]
        assert ref["units"] == "hartree"
    for role, expected in (("stripped", -19.21), ("remove-after-refinement", -19.27)):
        result = (energies["hydrated"] - energies[role] - ref["value"]) * 627.5094740631
        assert abs(result - expected) < .005
