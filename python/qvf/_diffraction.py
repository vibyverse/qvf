"""Rules of the ``diffraction.powder`` and ``diffraction.reflections`` payloads
that JSON Schema cannot express (spec § 5.17).

Shared by the reference validator (:mod:`qvf.validate`) and the writer
(:meth:`qvf.QvfWriter.add_powder_pattern`,
:meth:`qvf.QvfWriter.add_reflections`), so that a payload the writer accepts is
one the validator accepts. Types, required keys, enumerations and the
conditional requirements are left to ``$defs/DiffractionPowderPayload`` and
``$defs/DiffractionReflectionsPayload``.

License: Apache-2.0.
"""
from __future__ import annotations

from typing import Any

#: The unit each ``axis.quantity`` of a powder pattern fixes (spec § 5.17),
#: as a unit name of spec § 4.3.
AXIS_UNITS = {"two_theta": "degree", "q": "angstrom-1", "d": "angstrom"}


def powder_errors(sid: str, payload: Any) -> list[str]:
    """The equal-length rule of a ``diffraction.powder`` ``pattern`` payload:
    ``x``, ``intensities`` and, when present, ``uncertainties`` have one
    shared length."""
    if not isinstance(payload, dict):
        return []
    x = payload.get("x")
    if not isinstance(x, list):
        return []
    errors = []
    for key in ("intensities", "uncertainties"):
        other = payload.get(key)
        if isinstance(other, list) and len(other) != len(x):
            errors.append(
                f"section {sid!r}: pattern {key} has {len(other)} entries but "
                f"x has {len(x)}; they must have the same length (spec § 5.17)")
    return errors


def reflections_errors(sid: str, payload: Any) -> list[str]:
    """The per-line rule of a ``diffraction.reflections`` ``reflections``
    payload: a row's ``two_theta_deg`` has one entry per line of
    ``radiation.lines`` (none without lines)."""
    if not isinstance(payload, dict):
        return []
    rows = payload.get("reflections")
    if not isinstance(rows, list):
        return []
    radiation = payload.get("radiation")
    if not isinstance(radiation, dict):
        return []                 # a missing radiation is the schema's finding
    lines = radiation.get("lines")
    n_lines = len(lines) if isinstance(lines, list) else 0
    errors = []
    for k, row in enumerate(rows):
        angles = row.get("two_theta_deg") if isinstance(row, dict) else None
        if isinstance(angles, list) and len(angles) != n_lines:
            errors.append(
                f"section {sid!r}: reflections[{k}].two_theta_deg has "
                f"{len(angles)} entries but radiation.lines has {n_lines}; "
                f"there is one angle per line (spec § 5.17)")
    return errors


def payload_errors(kind: str, sid: str, payload: Any) -> list[str]:
    """The messages of every rule of § 5.17 that the ``kind`` payload breaks
    and that its payload definition cannot express."""
    if kind == "diffraction.powder":
        return powder_errors(sid, payload)
    if kind == "diffraction.reflections":
        return reflections_errors(sid, payload)
    return []
