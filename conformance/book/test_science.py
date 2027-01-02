"""Numerical projections of archived results, separate from structural validity."""
import json
from pathlib import Path

import numpy as np
import pytest

from qvf import Reader, Writer
from qvf.validate import validate_qvf

HERE = Path(__file__).parent
OBS = json.loads((HERE / "observables.json").read_text())
EV = 27.211386245988


def test_molecular():
    for name, counts, spin in [("CH2", [5, 3], 2.016298), ("OH", [5, 4], .7553),
                               ("O2", [9, 7], 2.0347)]:
        row = OBS[name + "_uhf"]
        assert list(map(sum, row["occupations"])) == counts
        assert abs(row["s2"] - spin) < 5e-5
    assert abs(OBS["CH2_uhf"]["energy"] - (-38.92099681430242)) < 2e-14
    assert OBS["h2_R0.80_rhf"]["stability"] == "verified_stable"
    assert OBS["h2_R3.00_rhf"]["stability"] == "unstable"
    assert OBS["dimer_water"]["stability"] == "unsupported"

    def energy(name):
        return OBS[name]["energy"]

    assert abs(energy("dimer_water") - energy("dimer_gas") + .01492914592083) < 1e-11
    cp = energy("cp_C") - energy("cp_A_ghostB") - energy("cp_B_ghostA")
    assert abs(cp + .0102058948473) < 1e-11
    assert cp > energy("cp_C") - energy("cp_A") - energy("cp_B")
    assert np.argmax(OBS["neb_pt_F"]["energies"]) == 6
    assert OBS["ch2o_hf_tda"]["stability"] == "unstable"
    for ev, strength, dipole in OBS["ch2o_hf_tda"]["lines"]:
        assert abs(2 / 3 * ev / EV * np.dot(dipole, dipole) - strength) < 1e-8
    np.testing.assert_allclose(OBS["water_freq"]["cm_inverse"][-3:],
                               [1826.3, 4056.1, 4174.2], atol=.05, rtol=0)


def test_metric():
    with Reader(HERE.parent / "corpus/wavefunction_overlap.qvf") as reader:
        c, s, p = [reader.tensor("wf", role).numpy()
                   for role in ("mo_coefficients", "overlap", "density_matrix")]
    np.testing.assert_allclose(c @ s @ c.T, np.eye(len(c)), atol=1e-10, rtol=0)
    assert abs(np.trace(p @ s) - 14) < 1e-10


def test_mesh():
    for name, electrons, gap in [("si1", 28, 2.589152), ("si2", 28, 2.547686),
                                 ("si3", 28, 2.542298), ("lih_rhf_k222", 4, None)]:
        item = OBS[name]
        occ = np.array(item["occupations_k"])
        e = np.array(item["eigenvalues"])
        w = np.array(item["weights"])
        assert abs(w.sum() - 1) < 1e-10 and np.all(w >= 0)
        assert abs(w @ occ.sum(axis=1) - electrons) < 1e-8
        if gap is not None:
            assert abs((e[occ == 0].min() - e[occ > 0].max()) * EV - gap) < 1e-6


def write_lih(path):
    d = OBS["lih_rhf_k222"]
    with Writer(path, "qvf-conformance", "1", "LiH", auto_metadata=False) as writer:
        writer.add_structure(d["atoms"], pbc=[True] * 3, lattice_vectors=d["cell"])
        writer.add_wavefunction_bloch(
            d["shells"], d["kpoints"], np.array(d["coefficients"])[:, None],
            np.array(d["eigenvalues"])[:, None], np.array(d["occupations_k"])[:, None],
            weights=d["weights"], n_electrons=4)


def test_lih(tmp_path):
    path = tmp_path / "lih.qvf"
    write_lih(path)
    report = validate_qvf(path)
    assert report["ok"], report["errors"]
    with Reader(path) as reader:
        for role, key in [("mo_coefficients", "coefficients"), ("energies", "eigenvalues"),
                          ("occupations", "occupations_k")]:
            np.testing.assert_array_equal(reader.tensor("wf_bloch", role).numpy()[:, 0], OBS["lih_rhf_k222"][key])


@pytest.mark.parametrize("slab,adsorbate,cross", [
    (.05065, .12588, .012750803620661718), (.04072, .12892, .01050041823308),
    (.05058, .12788, .012936165185300592), (.04051, .13097, .010611226223195942)])
def test_midpoint(slab, adsorbate, cross):
    # Signed fragment samples at the same point, rounded to five decimals.
    phase = np.exp(.7j)
    a, b = phase * slab, phase * adsorbate
    assert abs(2 * (a.conjugate() * b).real - cross) < 2e-6
    assert abs(a + b) ** 2 > abs(a) ** 2 + abs(b) ** 2 > abs(a - b) ** 2


@pytest.mark.parametrize("run,hydrated,stripped,water,steps,peak,expected", [
    ("manual", -85.749703, -80.659489, -5.0705447110, 81, .0032, -12.342665),
    ("course", -85.748912, -80.665445, -5.070544, 73, .0015, -8.109305)])
def test_adsorption(run, hydrated, stripped, water, steps, peak, expected):
    assert abs((hydrated - stripped - water) * 627.5094740631 - expected) < 5e-7
    assert abs((hydrated - (-80.609745) - water) * 627.5094740631 - expected) > 30
    assert peak > .0003 and steps == {"manual": 81, "course": 73}[run]


@pytest.mark.parametrize("name", ["negative/binary_size", "negative/byte_order_big",
                                  "negative/manifest_missing", "legacy/reaction_path_v2"])
def test_compatibility(name):
    stem = HERE.parent / name
    expected = json.loads(stem.with_suffix(".expected.json").read_text())
    report = validate_qvf(stem.with_suffix(".qvf"))
    assert report["ok"] == name.startswith("legacy/")
    assert {x["code"] for x in expected["expect"]} <= {x["code"] for x in report["findings"]}


@pytest.mark.parametrize("status", ["running", "failed"])
def test_partial_optimization(tmp_path, status):
    # Synthetic checkpoint. The SCF at the retained step succeeded.
    path = tmp_path / "partial.qvf"
    with Writer(path, "qvf-conformance", "1", "optimization") as writer:
        writer.set_provenance(run_status=status, scf_converged=True)
        writer.add_trajectory({"kind": "optimization", "symbols": ["H", "H"]},
                              [[[0, 0, 0], [1, 0, 0]]], energies=[-1.0],
                              gradient=[[[-.003, 0, 0], [.003, 0, 0]]])
    assert validate_qvf(path)["ok"]
    with Reader(path) as reader:
        p = reader.raw_manifest["provenance"]
        assert p["run_status"] == status and p["scf_converged"] is True
        assert np.abs(reader.tensor("trajectory", "gradient").numpy()).max() > .0003
    truncated = tmp_path / "interrupted.qvf"
    truncated.write_bytes(path.read_bytes()[:-32])
    assert not validate_qvf(truncated)["ok"]


def test_selective_md(tmp_path):
    # Omit step 10 as well as subsampling every fifth step.
    steps = np.array([0, 5, 15])
    path = tmp_path / "md.qvf"
    with Writer(path, "qvf-conformance", "1", "md") as writer:
        writer.set_provenance(resolved_settings={"integration_dt_fs": .5, "save_stride": 5})
        writer.add_trajectory({"kind": "md", "symbols": ["He"], "ensemble": "nvt"},
                              np.zeros((3, 1, 3)), times=steps * .5, temperatures=[300, 310, 290])
    assert validate_qvf(path)["ok"]
    with Reader(path) as reader:
        settings = reader.raw_manifest["provenance"]["resolved_settings"]
        times = reader.tensor("trajectory", "times").numpy()
        assert times.tolist() == [0, 2.5, 7.5]
        saved = times / settings["integration_dt_fs"]
        np.testing.assert_array_equal(saved, steps)
        assert set(range(0, 16, settings["save_stride"])) - set(saved) == {10}


def test_inventory():
    import csv
    from collections import Counter

    totals = Counter()
    chapters = set()
    with (HERE / "inventory.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["volume"] != "other":
                chapters.add((row["volume"], row["chapter"]))
            counts = Counter({k: int(v) for k, v in
                              (field.split(":") for field in row["counts"].split())})
            assert counts["accepted"] + counts["rejected"] == counts[".qvf"]
            totals.update(counts)
    assert len(chapters) == 83
    assert (totals[".qvf"], totals["accepted"], totals["rejected"]) == (1236, 1206, 30)


def test_requirement_links():
    import csv

    with (HERE / "requirements.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len({r["id"] for r in rows}) == len(rows)
    for row in rows:
        assert None not in row and all(row.values())
        name = row["fixture"]
        assert (name in OBS or name in globals() or
                (HERE.parent / "corpus" / (name + ".qvf")).is_file() or
                any(f"def {name}(" in path.read_text() for path in [
                    HERE / "replay.py", HERE / "inventory.py", HERE / "test_collection.py", HERE / "test_periodic.py",
                    HERE.parents[1] / "python/tests/test_convert_extxyz.py",
                    HERE.parents[1] / "python/tests/test_trajectory_extensions.py"]))


def occupied_spin(alpha, beta, n):
    """Equal spin counts, complete real MO bases, occupied rows first."""
    assert alpha.shape == beta.shape == (len(alpha), len(alpha))
    assert 0 < n <= len(alpha)
    # C_a and C_b are stored as rows. For a common AO metric S,
    # inv(C_a.T) C_b.T = C_a S C_b.T without an explicit S member.
    transform = np.linalg.solve(alpha.T, beta.T)
    np.testing.assert_allclose(transform.T @ transform, np.eye(len(alpha)), atol=1e-7, rtol=0)
    return n - np.sum(transform[:n, :n] ** 2)


def test_broken_symmetry():
    # A nonorthogonal AO basis and opposite signs for equivalent orbitals.
    alpha = np.array([[1., .25], [0., 2.]])
    beta = np.array([[.6, .8], [-.8, .6]]) @ alpha
    assert occupied_spin(alpha, -alpha, 1) == pytest.approx(0.)
    assert occupied_spin(alpha, beta, 1) == pytest.approx(.64)
    with pytest.raises(AssertionError):
        occupied_spin(alpha, beta * 2, 1)


def derivative_error(x, gradient, atom, axis, h, positions, energies):
    """Require the minus and plus samples to bracket the declared component."""
    delta = np.zeros_like(x)
    delta[atom, axis] = h
    np.testing.assert_allclose(positions, [x - delta, x + delta], atol=1e-9, rtol=0)
    return abs((energies[1] - energies[0]) / (2 * h) - gradient[atom, axis])


def test_local_derivative():
    x = np.zeros((2, 3))
    gradient = np.array([[.02, 0., 0.], [0., -.0002, 0.]])
    assert abs(gradient[1]).max() < .0003
    for h in (1e-4, 1e-5):
        points = np.zeros((2, 2, 3))
        points[:, 1, 1] = [-h, h]
        # Synthetic energy jump outside the smaller displacement.
        energies = -.0002 * points[:, 1, 1] + 1e-5 * (points[:, 1, 1] > 5e-5)
        error = derivative_error(x, gradient, 1, 1, h, points, energies)
        assert error == pytest.approx(.05 if h == 1e-4 else 0.)
        with pytest.raises(AssertionError):
            derivative_error(x, gradient, 1, 1, h, points[::-1], energies)
