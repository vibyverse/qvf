"""Small independent s/p Gaussian checks of §5.3.1 and §5.6."""
from pathlib import Path

import numpy as np
import pytest

from qvf import Reader
from test_science import EV


def overlap(structure, basis, points, radius, cutoff=None):
    # Integrate each pair analytically, then Fourier sum the lattice images.
    axes = [np.arange(-radius, radius + 1) if axis else [0] for axis in structure["pbc"]]
    cells = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    shifts = cells @ np.array(structure["lattice_vectors"]) / .529177210903
    centers = np.array([a["position"] for a in structure["atoms"]]) / .529177210903
    aos = []
    for shell in basis["shells"]:
        assert shell["pure"] and shell["l"] in (0, 1)
        for axis in ([None] if shell["l"] == 0 else [1, 2, 0]):
            aos.append((centers[shell["center"]], axis, list(zip(shell["exponents"], shell["coefficients"], strict=True))))
    blocks = np.zeros((len(cells), len(aos), len(aos)))
    for i, (a, u, left) in enumerate(aos):
        for j, (b, v, right) in enumerate(aos):
            delta = shifts + b - a
            rr = (delta ** 2).sum(axis=1)
            # The cutoff screens center pairs, including the basis
            # offset within the cell. Screening the translation alone differs.
            if cutoff is not None:
                rr[rr > cutoff ** 2] = np.inf
            for x, cx in left:
                for y, cy in right:
                    p = x + y
                    term = (2 * np.sqrt(x * y) / p) ** 1.5 * np.exp(-x * y * rr / p)
                    # Gaussian product center relative to each nucleus, plus
                    # the variance when both p functions point along one axis.
                    factor = 1.
                    if u is not None:
                        factor = 2 * np.sqrt(x) * y / p * delta[:, u]
                    if v is not None:
                        factor = factor * (-2 * np.sqrt(y) * x / p * delta[:, v])
                        if u == v:
                            factor += 2 * np.sqrt(x * y) / p
                    blocks[:, i, j] += cx * cy * term * factor
    return np.einsum("kt,tij->kij", np.exp(2j * np.pi * (points @ cells.T)), blocks)


def electron_count(samples, occupations):
    if "weights" not in samples or "segments" in samples:
        raise ValueError("integration requires a weighted mesh")
    w = np.asarray(samples["weights"])
    if w.shape != (len(occupations),) or not np.all(w >= 0) or not abs(w.sum() - 1) < 1e-10:
        raise ValueError("invalid weights")
    return w @ occupations.sum(axis=(1, 2))


def test_bloch_metric():
    path = Path(__file__).parents[1] / "corpus/bloch.qvf"
    with Reader(path) as r:
        structure = r.json("structure", "structure")
        basis = r.json("wf_bloch", "basis")
        samples = r.json("wf_bloch", "kpoints")
        points = np.array(samples["kpoints"])
        coeff = r.tensor("wf_bloch", "mo_coefficients").numpy()
        c = coeff[..., 0] + 1j * coeff[..., 1]
        occ = r.tensor("wf_bloch", "occupations").numpy()
        assert electron_count(samples, occ) == pytest.approx(2)
        s = overlap(structure, basis, points, 9)
        np.testing.assert_allclose(s, overlap(structure, basis, points, 8), atol=1e-9, rtol=0)

        metric = c.conj() @ s[:, None] @ c.swapaxes(-1, -2)
        np.testing.assert_allclose(metric, np.broadcast_to(np.eye(c.shape[2]), metric.shape), atol=1e-6, rtol=0)
        path_data = r.json("bands", "kpath")
        with pytest.raises(ValueError, match="weighted mesh"):
            electron_count(path_data, occ)
        e = r.tensor("wf_bloch", "energies").numpy()
        np.testing.assert_allclose(r.tensor("bands", "eigenvalues").numpy(), EV * e.transpose(1, 0, 2),
                                   atol=1e-7, rtol=0)
        np.testing.assert_array_equal(r.tensor("bands", "occupations").numpy(), occ.transpose(1, 0, 2))
        assert abs(c[1, 0, 0, 0].imag) > .5


def test_nonuniform_mesh():
    occ = np.array([[[2.]], [[0.]]])
    assert electron_count({"weights": [.25, .75]}, occ) == .5
    with pytest.raises(ValueError):
        electron_count({"weights": [-.25, 1.25]}, occ)


def test_phase_direction():
    # Two equal normalized s functions one bohr apart in a four-bohr cell.
    # At k=1/4 the nearest image on the left carries phase -i.
    structure = {"pbc": [True, False, False], "lattice_vectors": np.eye(3) * (4 * .529177210903),
                 "atoms": [{"position": [x, 0., 0.]} for x in (0., .529177210903)]}
    basis = {"shells": [dict(center=i, pure=True, l=0, exponents=[1.], coefficients=[1.])
                        for i in range(2)]}
    s = overlap(structure, basis, np.array([[.25, 0., 0.]]), 1)[0]
    expected = np.exp(-.5) + 1j * (np.exp(-12.5) - np.exp(-4.5))
    assert abs(s[0, 1] - expected) < 1e-14
    assert abs(s[1, 0] - expected.conjugate()) < 1e-14


def check_full_mesh(requested, points):
    """Check a full, unshifted fractional mesh, independent of order and image."""
    if (not isinstance(requested, list) or len(requested) != 3
            or any(type(n) is not int or n < 1 for n in requested)):
        raise ValueError("missing or invalid mesh request")
    scaled = np.asarray(points, dtype=float) * requested
    nearest = np.rint(scaled)
    count = requested[0] * requested[1] * requested[2]
    if (scaled.shape != (count, 3) or not np.isfinite(scaled).all()
            or np.any(abs(scaled - nearest) > 1e-9)
            or len(np.unique(nearest % requested, axis=0)) != count):
        raise ValueError("points do not cover the requested full mesh")


def test_full_mesh_identity():
    points = np.array([[0., 0., 0.], [-.5, 0., 0.]])
    check_full_mesh([2, 1, 1], points[::-1] + 1)
    for request in (None, [1, 2, 1], [1, 1, 1]):
        with pytest.raises(ValueError, match="mesh"):
            check_full_mesh(request, points)
    for other in ([1., 0., 0.], [.25, 0., 0.]):
        with pytest.raises(ValueError, match="mesh"):
            check_full_mesh([2, 1, 1], [points[0], other])
