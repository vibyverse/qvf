"""Synthetic examples and public conformance vectors for scientific checks."""
import json
from pathlib import Path

import numpy as np
import pytest

from qvf import Reader, Writer
from qvf.validate import validate_qvf

HERE = Path(__file__).parent
EV = 27.211386245988


def test_metric():
    with Reader(HERE.parent / "corpus/wavefunction_overlap.qvf") as reader:
        c, s, p = [reader.tensor("wf", role).numpy()
                   for role in ("mo_coefficients", "overlap", "density_matrix")]
    np.testing.assert_allclose(c @ s @ c.T, np.eye(len(c)), atol=1e-10, rtol=0)
    assert abs(np.trace(p @ s) - 14) < 1e-10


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
