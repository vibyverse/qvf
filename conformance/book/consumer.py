"""Read interoperability samples in an independent Viewer interpreter."""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from vibeviewer.calculation_summary import optimization_converged
from vibeviewer.qvf import QVFReader
from vibeviewer.renderers.bloch import BlochWavefunctionRenderer
from vibeviewer.renderers.trajectory import TrajectoryRenderer


def attempt(path):
    with QVFReader(path) as r:
        assert r.read_run_record("run_record0").exit_status == 1
        assert r.provenance["run_status"] == "failed"
        assert "scf_converged" not in r.provenance
        assert optimization_converged(r) is None
        assert r.read_job_spec("job_spec").solvation == {"model": "cpcm", "solvent": "water"}
        frames = r.read_trajectory("traj0")
        assert frames.energies == [-1., -.9, -1.1, -1.1]
        np.testing.assert_allclose(frames.coords[:, 1, 2], np.array([1.5, 1.8, 1.4, 1.4]) * .529177210903,
                                   rtol=0, atol=1e-9)


def evidence(path):
    with QVFReader(path) as r:
        assert r.provenance["n_electrons"] == 2
        assert sum(r.read_wavefunction_gto("wf").occupations) == 2
        rows = r.read_scf_history("scf_hist0").iterations
        assert rows[0]["x_vibeqc_grad_max"] == .03
        assert rows[1]["x_vibeqc_fock_mixing"] == 0.
        assert rows[1]["delta_e"] == -.1


def sparse(path):
    with QVFReader(path) as r:
        renderer = TrajectoryRenderer(r.get_section("trajectory"), r)
        np.testing.assert_array_equal(renderer.frame_times(), [0., 2.5, 7.5])
        np.testing.assert_array_equal(renderer.load().coords[:, 0, 0], [0., 3., 6.])
        dt = r.provenance["resolved_settings"]["integration_dt_fs"]
        np.testing.assert_array_equal(renderer.frame_times() / dt, [0, 5, 15])
        energy = r.read_binary_member("trajectory", "energies")
        np.testing.assert_array_equal(energy, [-1., -.8, -.9])
        force = -r.read_binary_member("trajectory", "gradient")
        np.testing.assert_array_equal(force[:, 0, 0], [.04, .01, -.02])
        # Distinguish access to the raw data from visible plot support.
        series = {s.key: s.values for s in renderer.plot_series()}
        if "energy" in series:
            np.testing.assert_array_equal(series["energy"], energy)
        else:
            sys.exit(42)  # Known plot omission, separate from a read failure.


def retained(path):
    selection = json.loads(path.with_name("selection.json").read_text())
    assert selection["archive"] == hashlib.sha256(path.read_bytes()).hexdigest()
    with QVFReader(path) as r:
        assert r.provenance["scf_converged"] is True
        assert optimization_converged(r) is False
        coords = r.read_trajectory("trajectory").coords
        gradient = r.read_binary_member("trajectory", "gradient")
        cells = r.read_binary_member("trajectory", "lattice")
        assert len(coords) == len(selection["frames"]) == 4
        assert selection["frames"][1:] == [[0, 5, "rejected"], [0, 12, "accepted"], [1, 12, "restart"]]
        for values in (coords, gradient, cells):
            np.testing.assert_array_equal(values[2], values[3])
        np.testing.assert_array_equal(cells[:, 0, 0], [5., 5.3, 5.2, 5.2])
        frozen = np.isin(selection["atoms"], selection["frozen"])
        assert np.all(coords[:, frozen] == coords[0, frozen])
        assert np.max(abs(gradient[-1, ~frozen])) > selection["max_free_component_eh_bohr"]
        assert selection["termination"] == "step limit"


def stability(root):
    references = sorted((root / "calculations/diagnostics/Volume-III").rglob("restricted.qvf"))
    assert len(references) == 8
    for reference in references:
        with QVFReader(reference) as r:
            assert r.read_wavefunction_gto("wf").spin == "restricted"
            assert r.provenance["scf_converged"] and not r.provenance["verdict"]["usable"]
            assert r.provenance["verdict"]["external_stability"] == "unstable"
        for name in ("block.qvf", "frontier.qvf"):
            with QVFReader(reference.with_name(name)) as r:
                wf = r.read_wavefunction_gto("wf")
                assert wf.spin == "unrestricted"
                a = wf.alpha_occupations == 1
                b = wf.beta_occupations == 1
                assert a.sum() == b.sum() == r.provenance["n_electrons"] // 2
                # Resolve occupied beta orbitals in the complete alpha basis.
                # Their norm in the virtual alpha space gives S² for equal counts.
                projected = np.linalg.solve(wf.mo_coefficients_alpha.T, wf.mo_coefficients_beta[b].T)
                s2 = np.sum(projected[~a] ** 2)
                assert abs(s2 - r.provenance["spin_diagnostic"]["s_squared"]) < 1e-7


def meshes(root):
    directory = root / "calculations/Volume-III/Chapter-01/Silicon-meshes"
    for n, gap in enumerate([2.589152, 2.547686, 2.542298], 1):
        with QVFReader(directory / f"si{n}.qvf") as r:
            data = r.read_wavefunction_bloch("wf_bloch_kpoints")
            w = np.asarray(data.weights)
            assert len(w) == n ** 3 and abs(w.sum() - 1) < 1e-10
            occ, e = data.occupations, data.energies
            assert abs(w @ occ.sum(axis=(1, 2)) - 28) < 1e-8
            assert abs((e[occ == 0].min() - e[occ > 0].max()) * 27.211386245988 - gap) < 1e-6
    with QVFReader(Path(__file__).parents[1] / "corpus/bloch.qvf") as r:
        data = r.read_wavefunction_bloch("wf_bloch")
        bands = r.read_bands("bands")
        np.testing.assert_allclose(bands.eigenvalues, data.energies.transpose(1, 0, 2) * 27.211386245988,
                                   rtol=0, atol=1e-7)
        renderer = BlochWavefunctionRenderer(r.get_section("wf_bloch"), r)
        # Reconstruct the chain axis with normalized s Gaussians and X phase.
        x = np.linspace(0., 2., 5)
        alpha = .4166
        ao = np.array([sum((-1.) ** n * np.exp(-alpha * ((x - a - 2*n) / .529177210903) ** 2)
                           for n in range(-10, 11)) for a in (0., .8)])
        ao *= (2 * alpha / np.pi) ** .75 / np.sqrt(2)
        for spin in (0, 1):
            for band in (0, 1):
                _, field, dropped = renderer.evaluate(1, spin, band, n_per_dim=5)
                assert dropped == 0
                expected = data.coefficients[1, spin, band] @ ao
                assert np.max(abs(expected.imag)) > .05
                np.testing.assert_allclose(field[:, 2, 2], expected, atol=1e-8, rtol=0)


def shifted(path):
    expected = np.load(path.with_suffix(".npy"), allow_pickle=False)
    with QVFReader(path) as r:
        renderer = BlochWavefunctionRenderer(r.get_section("wf"), r)
        data = renderer.load()
        np.testing.assert_array_equal(data.weights, [.5, .5])
        np.testing.assert_array_equal(data.kpoints[:, 0], [.25, -.25])
        for k, spin, band in np.ndindex(2, 2, 2):
            _, field, dropped = renderer.evaluate(k, spin, band, n_per_dim=5)
            assert dropped == 0
            axis = field[:, 0, 0]
            np.testing.assert_allclose(axis, expected[k, spin, band], atol=1e-8, rtol=0)
            assert abs(axis[0]) > .01
            assert abs(axis[-1] - (1j if k == 0 else -1j) * axis[0]) < 1e-8


def chain(path):
    with QVFReader(path) as r:
        bands, dos = r.read_bands("bands"), r.read_dos("dos_total")
        assert bands.eigenvalues.shape == (1, 101, 2)
        assert abs(bands.fermi - 10 / 99) < 1e-12
        np.testing.assert_allclose(bands.eigenvalues[0, -1] - bands.fermi,
                                   [-100 / 99, 100 / 99], atol=1e-12, rtol=0)
        np.testing.assert_allclose(dos.energies + bands.fermi, np.linspace(-4., 6., 1001), atol=1e-12, rtol=0)
        assert abs(np.dot(np.diff(dos.energies), (dos.values[:-1] + dos.values[1:]) / 2) - 4.) < 1e-10


if __name__ == "__main__":
    checks = {"stability": stability, "attempt": attempt, "evidence": evidence, "sparse": sparse, "retained": retained,
              "meshes": meshes, "shifted": shifted, "chain": chain}
    checks[sys.argv[1]](Path(sys.argv[2]))
