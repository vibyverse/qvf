"""Pauli spinor checks for the standard-library validator and NumPy reader."""

import math
import struct
from itertools import islice

KIND = "x_cp2k.spinors"
# Early archives used a suite-wide name for the same version-1 payload.
KINDS = (KIND, "x_vibyverse.spinors")
BASIS = "Cartesian Pauli up/down"
ROLES = ("x_spinor_coefficients", "x_spinor_energies", "x_spinor_occupations")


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
        or kind not in KINDS
        or owner != parent
    ):
        raise ValueError("Invalid spinor reference, version or basis")


def check_charge(totals, weights, electrons):
    if weights is None:
        return
    if (
        len(weights) != len(totals)
        or not all(
            type(w) in (float, int) and math.isfinite(w) and w >= 0 for w in weights
        )
        or abs(math.fsum(weights) - 1) > 1e-8
    ):
        raise ValueError("Invalid integration weights for spinors")
    if electrons is not None and (
        not math.isfinite(electrons)
        or abs(math.fsum(w * n for w, n in zip(weights, totals)) - electrons) > 1e-6
    ):
        raise ValueError("Incorrect spinor electron count")


def summarize(members, raws):
    """Check one child's size-checked buffers. Keep only per-k totals for forward links."""
    if any(
        role not in raws or members[role].get("dtype") != "float64" for role in ROLES
    ):
        raise ValueError("Expected three float64 spinor tensors")
    shape, energies, occupations = (members[role].get("shape", []) for role in ROLES)
    if (
        len(shape) != 5
        or min(shape) < 1
        or shape[2::2] != [2, 2]
        or energies != shape[:2]
        or occupations != energies
    ):
        raise ValueError("Invalid spinor tensor shape")
    nk, bands, _, nao, _ = shape

    def numbers(role):
        for (value,) in struct.iter_unpack("<d", raws[role]):
            if not math.isfinite(value):
                raise ValueError("Non-finite spinor payload")
            yield value

    coeff, energy, occ = map(numbers, ROLES)
    totals = []
    for _ in range(nk):
        total = 0.0
        for _ in range(bands):
            next(energy)
            f = next(occ)
            # Consume all coefficients, including empty states, to check finiteness.
            nonzero = max(map(abs, islice(coeff, 4 * nao))) > 0
            if not 0 <= f <= 1 + 1e-8 or (f > 0 and not nonzero):
                raise ValueError("Invalid spinor occupation or empty occupied state")
            total += f
        totals.append(total)
    return nao, bands, totals


def check_parent(parent, ref, basis, points, children):
    target = ref.get("section") if isinstance(ref, dict) else None
    if not isinstance(target, str) or target not in children:
        raise ValueError("Missing linked spinor section")
    kind, owner, summary = children[target]
    validate_link(parent, ref, kind, owner)
    if summary is None:
        return  # The child has already reported a malformed tensor.
    nao, bands, totals = summary
    if (
        not isinstance(basis, dict)
        or not isinstance(points, dict)
        or not isinstance(points.get("kpoints"), list)
        or len(points["kpoints"]) != len(totals)
        or basis.get("n_ao") != nao
        or ref["bands"] != bands
    ):
        raise ValueError("Spinor dimensions disagree with the Bloch parent")
    check_charge(totals, points.get("weights"), basis.get("n_electrons"))
