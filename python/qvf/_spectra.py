"""Rules of the spectrum payloads that JSON Schema cannot express (QVF spec § 5.4).

Shared by the validator and the reference writer:

* a one-dimensional spectrum with ``sampling`` ``curve`` or ``histogram`` has
  strictly monotonic ``frequencies`` (increasing or decreasing), and a
  histogram's bins have one width, within a relative ``HISTOGRAM_SPACING_RTOL``;
* the ``cut`` block of a one-dimensional spectrum names a ``spectra.2d``
  section;
* a ``spectra.2d`` section's ``intensities`` are ``[len(x), len(y)]``, its
  axes are strictly monotonic and finite, and the ``states_ref`` of its
  metadata names an ``excited_states`` section.

License: Apache-2.0.
"""

from __future__ import annotations

import math
from typing import Any, Optional, Sequence

#: Relative tolerance of the equal-width rule of a histogram (spec § 5.4).
HISTOGRAM_SPACING_RTOL = 1e-6

#: The kind a spectrum's ``cut.plane_ref`` names (spec § 5.4).
PLANE_KIND = "spectra.2d"


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _numbers(values: Any) -> Optional[list[float]]:
    """``values`` as a list of finite floats, or None when it is not one."""
    if not isinstance(values, (list, tuple)):
        return None
    if not all(_is_number(v) and math.isfinite(v) for v in values):
        return None
    return [float(v) for v in values]


def monotonic_problem(values: Sequence[float]) -> Optional[str]:
    """Why ``values`` is not strictly monotonic (increasing or decreasing),
    or None when it is. Fewer than two values are monotonic."""
    if len(values) < 2:
        return None
    rising = values[1] > values[0]
    for k in range(1, len(values)):
        step = values[k] - values[k - 1]
        if step == 0 or (step > 0) != rising:
            return (f"entries {k - 1} and {k} ({values[k - 1]!r}, "
                    f"{values[k]!r}) break the strictly "
                    f"{'increasing' if rising else 'decreasing'} order")
    return None


def spacing_problem(values: Sequence[float]) -> Optional[str]:
    """Why the steps of a strictly monotonic ``values`` are not one width
    within ``HISTOGRAM_SPACING_RTOL``, or None when they are."""
    if len(values) < 3:
        return None
    width = values[1] - values[0]
    for k in range(2, len(values)):
        step = values[k] - values[k - 1]
        if abs(step - width) > HISTOGRAM_SPACING_RTOL * abs(width):
            return (f"the step from entry {k - 1} to {k} is {step!r} but the "
                    f"first bin width is {width!r}")
    return None


def sampling_errors(sid: str, payload: Any) -> list[str]:
    """The ``sampling`` rules of a 1-D ``spectrum`` payload (spec § 5.4):
    the points of a curve or a histogram are strictly monotonic in x, and the
    bins of a histogram have one width. Types, the enumeration and the
    two-point minimum are left to the schema check."""
    if not isinstance(payload, dict):
        return []
    sampling = payload.get("sampling")
    if sampling not in ("curve", "histogram"):
        return []
    freqs = _numbers(payload.get("frequencies"))
    if freqs is None:
        return []
    sec = f"section {sid!r}: spectrum"
    problem = monotonic_problem(freqs)
    if problem is not None:
        return [f"{sec} with sampling {sampling!r} needs strictly monotonic "
                f"frequencies; {problem} (spec § 5.4)"]
    if sampling == "histogram":
        problem = spacing_problem(freqs)
        if problem is not None:
            return [f"{sec} with sampling 'histogram' needs bins of one "
                    f"width within a relative {HISTOGRAM_SPACING_RTOL:g}; "
                    f"{problem} (spec § 5.4)"]
    return []


def cut_errors(sid: str, payload: Any, kinds_by_id: dict[str, Any]) -> list[str]:
    """A 1-D spectrum's ``cut.plane_ref`` names a ``spectra.2d`` section
    (spec § 5.4). Returns messages for ``E_REF_UNRESOLVED``."""
    if not isinstance(payload, dict):
        return []
    cut = payload.get("cut")
    if not isinstance(cut, dict) or "plane_ref" not in cut:
        return []
    ref = cut["plane_ref"]
    if isinstance(ref, str) and kinds_by_id.get(ref) == PLANE_KIND:
        return []
    return [f"section {sid!r}: spectrum cut.plane_ref {ref!r} does not name "
            f"a {PLANE_KIND} section (spec § 5.4)"]


def plane_states_errors(sid: str, payload: Any,
                        kinds_by_id: dict[str, Any]) -> list[str]:
    """A ``spectra.2d`` metadata ``states_ref`` names an ``excited_states``
    section (spec § 5.4). Returns messages for ``E_REF_UNRESOLVED``."""
    if not isinstance(payload, dict) or "states_ref" not in payload:
        return []
    ref = payload["states_ref"]
    if isinstance(ref, str) and kinds_by_id.get(ref) == "excited_states":
        return []
    return [f"section {sid!r}: metadata states_ref {ref!r} does not name an "
            f"excited_states section (spec § 5.4)"]


def _shape(member: Any) -> Optional[list[int]]:
    if not isinstance(member, dict):
        return None
    shape = member.get("shape")
    if not isinstance(shape, list) or not all(
            isinstance(d, int) and not isinstance(d, bool) and d >= 0
            for d in shape):
        return None
    return shape


def plane_errors(sid: str, members: Any,
                 axes: dict[str, Optional[list[float]]]) -> list[tuple[str, str]]:
    """The shape and axis rules of a ``spectra.2d`` section (spec § 5.4).

    ``intensities`` is ``[n_x, n_y]`` with the extents of the members ``x``
    and ``y`` (ranks are left to the schema), and the values of each axis,
    given in ``axes`` by role (None when unread), are finite and strictly
    monotonic. Returns ``(role, message)`` pairs for ``E_MEMBER_MALFORMED``.
    """
    if not isinstance(members, dict):
        return []
    errors: list[tuple[str, str]] = []
    sec = f"section {sid!r}: "
    sx, sy = _shape(members.get("x")), _shape(members.get("y"))
    si = _shape(members.get("intensities"))
    if (sx is not None and sy is not None and si is not None
            and len(sx) == 1 and len(sy) == 1 and len(si) == 2
            and si != [sx[0], sy[0]]):
        errors.append(("intensities",
                       sec + f"intensities shape {si} is not [n_x, n_y] = "
                             f"{[sx[0], sy[0]]}, the lengths of x and y "
                             f"(spec § 5.4)"))
    for role in ("x", "y"):
        values = axes.get(role)
        if values is None:
            continue
        bad = next((k for k, v in enumerate(values) if not math.isfinite(v)),
                   None)
        if bad is not None:
            errors.append((role, sec + f"{role}[{bad}] is {values[bad]!r}; "
                                       f"the axis values are finite "
                                       f"(spec § 5.4)"))
            continue
        problem = monotonic_problem(values)
        if problem is not None:
            errors.append((role, sec + f"{role} is not strictly monotonic; "
                                       f"{problem} (spec § 5.4)"))
    return errors


#: The line shapes of a spectrum's ``broadening`` (spec § 5.4).
BROADENING_TYPES = ("none", "gaussian", "lorentzian", "voigt", "pseudo_voigt")


def broadening_problem(broadening: Any) -> Optional[str]:
    """Why ``broadening`` breaks the line-shape rules of spec § 5.4, or None.

    For the reference writer, which refuses what the schema refuses even
    without ``jsonschema``: ``type`` is one of ``BROADENING_TYPES``; widths
    are positive; ``voigt`` names ``fwhm_gaussian`` and ``fwhm_lorentzian``
    and only ``voigt`` has them; ``pseudo_voigt`` names ``eta`` in [0, 1] and
    ``fwhm`` and only ``pseudo_voigt`` has ``eta``."""
    if not isinstance(broadening, dict):
        return "broadening must be a mapping"
    kind = broadening.get("type")
    if kind not in BROADENING_TYPES:
        return (f"broadening type {kind!r} is not one of "
                f"{', '.join(BROADENING_TYPES)}")
    for key in ("fwhm", "fwhm_gaussian", "fwhm_lorentzian"):
        if key in broadening and not (_is_number(broadening[key])
                                      and broadening[key] > 0):
            return f"broadening {key} must be a number > 0"
    if "eta" in broadening and not (_is_number(broadening["eta"])
                                    and 0 <= broadening["eta"] <= 1):
        return "broadening eta must be a number in [0, 1]"
    voigt_widths = [k for k in ("fwhm_gaussian", "fwhm_lorentzian")
                    if k in broadening]
    if kind == "voigt" and len(voigt_widths) != 2:
        return "a voigt broadening needs fwhm_gaussian and fwhm_lorentzian"
    if kind != "voigt" and voigt_widths:
        return f"{voigt_widths[0]} belongs to a voigt broadening only"
    if kind == "pseudo_voigt" and not ("eta" in broadening
                                       and "fwhm" in broadening):
        return "a pseudo_voigt broadening needs eta and fwhm"
    if kind != "pseudo_voigt" and "eta" in broadening:
        return "eta belongs to a pseudo_voigt broadening only"
    return None
