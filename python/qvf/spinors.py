"""Optional Pauli spinor profile for wavefunction.bloch, version 1 (NumPy extra)."""

from dataclasses import dataclass

import numpy as np

KIND = "x_vibyverse.spinors"
BASIS = "Cartesian Pauli up/down"
ROLES = ("x_spinor_coefficients", "x_spinor_energies", "x_spinor_occupations")


@dataclass(frozen=True)
class Spinors:
    """Complex coefficients [k, band, spin, AO], energies in Ha and unweighted occupations."""

    coefficients: np.ndarray
    energies: np.ndarray
    occupations: np.ndarray


def validate_link(parent, ref, kind, owner):
    if (
        not isinstance(ref, dict)
        or type(ref.get("version")) is not int
        or ref["version"] != 1
        or ref.get("basis") != BASIS
        or ref.get("scalar_reference") is not True
        or type(ref.get("bands")) is not int
        or ref["bands"] < 1
        or not isinstance(ref.get("section"), str)
        or not ref["section"]
        or kind != KIND
        or owner != parent
    ):
        raise ValueError("Invalid spinor reference, version or basis")


def decode(raw, energies, occupations, *, nk, nao, bands, weights=None, electrons=None):
    """Validate both axes and charge before exposing a complex wavefunction."""
    e, f = energies, occupations
    if (
        min(nk, nao, bands) < 1
        or e.shape != (nk, bands)
        or f.shape != e.shape
        or raw.shape != (nk, bands, 2, nao, 2)
        or any(
            a.dtype.kind != "f" or a.dtype.itemsize != 8 or not np.isfinite(a).all()
            for a in (raw, e, f)
        )
        or f.min() < 0
        or f.max() > 1 + 1e-8
        or np.any((f > 0) & ~np.any(raw, axis=(2, 3, 4)))
    ):
        raise ValueError("Invalid Pauli spinors")
    if weights is not None:
        w = np.asarray(weights, dtype=float)
        if (
            w.shape != (nk,)
            or not np.isfinite(w).all()
            or w.min() < 0
            or abs(w.sum() - 1) > 1e-8
        ):
            raise ValueError("Invalid integration weights")
        if electrons is not None and (
            not np.isfinite(electrons) or abs(w @ f.sum(axis=1) - electrons) > 1e-6
        ):
            raise ValueError("Incorrect spinor electron count")
    return Spinors(raw[..., 0] + 1j * raw[..., 1], e, f)


def encode(parent, data, *, source, weights=None, electrons=None):
    """Return a parent link and three contiguous little-endian arrays for a QVF writer."""
    c = np.ascontiguousarray(data.coefficients, dtype="<c16")
    if c.ndim != 4 or c.shape[2] != 2 or not isinstance(parent, str) or not parent:
        raise ValueError("Expected a parent and [k,band,2,AO] spinor coefficients")
    raw = c.view("<f8").reshape(*c.shape, 2)
    e, f = (
        np.ascontiguousarray(a, dtype="<f8") for a in (data.energies, data.occupations)
    )
    decode(
        raw,
        e,
        f,
        nk=c.shape[0],
        bands=c.shape[1],
        nao=c.shape[3],
        weights=weights,
        electrons=electrons,
    )
    ref = {
        "section": parent + "_spinors",
        "version": 1,
        "basis": BASIS,
        "bands": c.shape[1],
        "source": source,
        "scalar_reference": True,
    }
    return ref, dict(zip(ROLES, (raw, e, f)))


def read(reader, parent):
    """Resolve the link from a reference Reader and verify each binary digest."""
    if reader.section(parent).kind != "wavefunction.bloch":
        raise ValueError("Spinors require a wavefunction.bloch parent")
    ref = reader.json(parent, "mo_metadata").get("x_spinor")
    if ref is None:
        return None
    if not isinstance(ref, dict) or not isinstance(ref.get("section"), str):
        raise TypeError("Missing linked spinors")
    section = reader.section(ref["section"])
    validate_link(parent, ref, section.kind, section.extra.get("x_parent"))
    basis = reader.json(parent, "basis")
    points = reader.json(parent, "kpoints")
    arrays = []
    for role in ROLES:
        tensor = reader.tensor(section.id, role)
        if tensor.dtype != "float64":
            raise ValueError("Expected float64 spinor payload")
        arrays.append(np.frombuffer(tensor.data, dtype="<f8").reshape(tensor.shape))
    return decode(
        *arrays,
        nk=len(points["kpoints"]),
        nao=basis["n_ao"],
        bands=ref["bands"],
        weights=points.get("weights"),
        electrons=basis.get("n_electrons"),
    )
