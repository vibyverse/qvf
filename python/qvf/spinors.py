"""Optional Pauli spinor profile for wavefunction.bloch, version 1 (NumPy extra)."""

from dataclasses import dataclass

import numpy as np

from ._spinor_profile import BASIS, KIND, KINDS, ROLES, check_charge, validate_link

__all__ = [
    "BASIS",
    "KIND",
    "KINDS",
    "ROLES",
    "Spinors",
    "decode",
    "encode",
    "read",
    "validate_link",
]


@dataclass(frozen=True)
class Spinors:
    """Complex coefficients [k, band, spin, AO], energies in Ha and unweighted occupations."""

    coefficients: np.ndarray
    energies: np.ndarray
    occupations: np.ndarray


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
        if w.shape != (nk,):
            raise ValueError("Invalid integration weights for spinors")
        check_charge(f.sum(axis=1), w.tolist(), electrons)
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
    section = reader.section(parent)
    if section is None or section.kind != "wavefunction.bloch":
        raise ValueError("Spinors require a wavefunction.bloch parent")
    meta = reader.json(parent, "mo_metadata")
    if "x_spinor" not in meta:
        return None
    ref = meta["x_spinor"]
    target = ref.get("section") if isinstance(ref, dict) else None
    section = reader.section(target) if isinstance(target, str) else None
    if section is None:
        raise ValueError("Missing linked spinor section")
    validate_link(parent, ref, section.kind, section.extra.get("x_parent"))
    basis = reader.json(parent, "basis")
    points = reader.json(parent, "kpoints")
    arrays = []
    for role in ROLES:
        try:
            tensor = reader.tensor(section.id, role)
        except (KeyError, TypeError) as exc:
            raise ValueError(f"Missing or invalid spinor tensor {role}") from exc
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
