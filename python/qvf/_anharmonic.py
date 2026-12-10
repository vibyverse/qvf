"""Rules of the anharmonic block of a ``vibrations`` ``metadata`` payload
and of a spectrum peak's ``assignment.modes`` that JSON Schema cannot
express (spec § 5.4, § 5.5).

Shared by the reference validator (:mod:`qvf.validate`) and the writer
(:meth:`qvf.QvfWriter.add_vibrations`), so that a payload the writer accepts
is one the validator accepts. Types, required keys and enumerations are left
to ``$defs/VibrationsAnharmonic``, ``$defs/AnharmonicBand``,
``$defs/AnharmonicResonance`` and ``$defs/VibrationalQuantum``.

License: Apache-2.0.
"""
from __future__ import annotations

import math
from typing import Any, Optional

#: Relative tolerance of the symmetry of the anharmonic constants: x_ij and
#: x_ji agree within 1e-6 times max(1, |x_ij|, |x_ji|) cm⁻¹.
SYMMETRY_TOLERANCE = 1e-6


def _index(value: Any) -> bool:
    """A JSON integer ≥ 0 (not ``2.0``, not a bool)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _quanta_errors(where: str, modes: Any, n_modes: Optional[int],
                   minimum_total: int) -> list[str]:
    """Each mode of a list of ``{mode_index, quanta}`` names a mode of the
    section (when ``n_modes`` is known), each mode at most once, and the
    quanta add up to at least ``minimum_total``."""
    if not isinstance(modes, list):
        return []
    errors = []
    seen: set[int] = set()
    total = 0
    complete = True
    for q in modes:
        mode = q.get("mode_index") if isinstance(q, dict) else None
        quanta = q.get("quanta") if isinstance(q, dict) else None
        if not _index(mode) or not _index(quanta):
            complete = False
            continue                      # the schema reports it
        if n_modes is not None and mode >= n_modes:
            errors.append(f"{where} names mode {mode} but the section has "
                          f"{n_modes} modes (spec § 5.5)")
        if mode in seen:
            errors.append(f"{where} lists mode {mode} more than once; each "
                          f"mode appears once with its number of quanta "
                          f"(spec § 5.5)")
        seen.add(mode)
        total += quanta
    if complete and modes and total < minimum_total:
        errors.append(f"{where} has {total} quantum in all; an overtone or "
                      f"combination band has two or more (spec § 5.5)")
    return errors


def anharmonic_errors(sid: str, payload: Any,
                      n_modes: Optional[int]) -> list[str]:
    """The rules of the ``anharmonic`` block of a ``vibrations`` ``metadata``
    payload. ``n_modes`` is the leading dimension of the section's
    ``displacements``, or None when it is not known; the rules that need it
    are then skipped."""
    if not isinstance(payload, dict):
        return []
    block = payload.get("anharmonic")
    if not isinstance(block, dict):
        return []
    sec = f"section {sid!r}: anharmonic"
    errors: list[str] = []
    for key in ("fundamentals", "fundamental_ir_intensities"):
        values = block.get(key)
        if (n_modes is not None and isinstance(values, list)
                and len(values) != n_modes):
            errors.append(f"{sec}.{key} has {len(values)} entries but the "
                          f"section has {n_modes} modes; there is one per "
                          f"mode (spec § 5.5)")
    fundamentals = block.get("fundamentals")
    frequencies = payload.get("frequencies")
    if isinstance(fundamentals, list) and isinstance(frequencies, list):
        for k, (harmonic, value) in enumerate(zip(frequencies, fundamentals)):
            if _number(harmonic) and harmonic < 0 and value is not None:
                errors.append(f"{sec}.fundamentals[{k}] is {value!r} but "
                              f"mode {k} is imaginary; its fundamental is "
                              f"null (spec § 5.5)")
    constants = block.get("constants")
    if isinstance(constants, list):
        rows = [r for r in constants if isinstance(r, list)]
        square = (len(rows) == len(constants)
                  and all(len(r) == len(constants) for r in rows))
        if not square or (n_modes is not None and len(constants) != n_modes):
            shape = (f"{len(constants)} rows" if not square
                     else f"{len(constants)} x {len(constants)}")
            want = n_modes if n_modes is not None else "n_modes"
            errors.append(f"{sec}.constants is {shape}; it is a square "
                          f"{want} x {want} matrix, one row and column per "
                          f"mode (spec § 5.5)")
        else:
            bad = _asymmetry(constants)
            if bad is not None:
                i, j = bad
                errors.append(f"{sec}.constants is not symmetric: entry "
                              f"({i}, {j}) is {constants[i][j]!r} but entry "
                              f"({j}, {i}) is {constants[j][i]!r} (spec § 5.5)")
    bands = block.get("bands")
    for k, band in enumerate(bands if isinstance(bands, list) else []):
        if isinstance(band, dict):
            errors.extend(_quanta_errors(f"{sec}.bands[{k}].modes",
                                         band.get("modes"), n_modes, 2))
    resonances = block.get("resonances")
    for k, res in enumerate(resonances if isinstance(resonances, list) else []):
        modes = res.get("modes") if isinstance(res, dict) else None
        if n_modes is None or not isinstance(modes, list):
            continue
        for mode in modes:
            if _index(mode) and mode >= n_modes:
                errors.append(f"{sec}.resonances[{k}].modes names mode "
                              f"{mode} but the section has {n_modes} modes "
                              f"(spec § 5.5)")
    return errors


def _asymmetry(matrix: list) -> Optional[tuple[int, int]]:
    """The first ``(i, j)``, i < j, whose entries differ: one null and the
    other not, or two numbers further apart than the tolerance."""
    n = len(matrix)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = matrix[i][j], matrix[j][i]
            if a is None and b is None:
                continue
            if a is None or b is None:
                return i, j
            if not (_number(a) and _number(b)):
                continue                  # the schema reports it
            if abs(a - b) > SYMMETRY_TOLERANCE * max(1.0, abs(a), abs(b)):
                return i, j
    return None


def peak_errors(sid: str, payload: Any) -> list[str]:
    """A spectrum peak's ``assignment.modes`` lists each mode once (spec
    § 5.4). Whether the modes exist is not checked: a spectrum names no
    ``vibrations`` section, as for ``assignment.mode_index``."""
    if not isinstance(payload, dict) or not isinstance(payload.get("peaks"), list):
        return []
    errors = []
    for k, peak in enumerate(payload["peaks"]):
        assignment = peak.get("assignment") if isinstance(peak, dict) else None
        if isinstance(assignment, dict):
            errors.extend(_quanta_errors(
                f"section {sid!r}: spectrum peaks[{k}].assignment.modes",
                assignment.get("modes"), None, 1))
    return errors
