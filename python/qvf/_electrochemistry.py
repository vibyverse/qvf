"""The ``electrochemistry.series`` and ``electrochemistry.impedance`` payloads
(spec § 5.19): the rule that JSON Schema cannot express, and the check of a
payload against its definition that the writer runs.

Shared by the reference validator (:mod:`qvf.validate`) and the writer
(:meth:`qvf.QvfWriter.add_electrochemical_series`,
:meth:`qvf.QvfWriter.add_impedance_spectrum`), so that a payload the writer
accepts is one the validator accepts. The validator leaves types, required
keys, enumerations and the conditional requirements to
``$defs/ElectrochemistrySeriesPayload`` and
``$defs/ElectrochemistryImpedancePayload`` and adds :func:`payload_errors`.
The writer cannot rely on ``jsonschema`` being installed, so
:func:`definition_errors` evaluates those two definitions of the bundled
schema itself, for the JSON Schema keywords they use.

License: Apache-2.0.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Mapping

#: The member role that carries the payload of each electrochemistry kind.
ROLES = {"electrochemistry.series": "series",
         "electrochemistry.impedance": "impedance"}

#: The payload definition of each kind.
PAYLOAD_DEFS = {"electrochemistry.series": "ElectrochemistrySeriesPayload",
                "electrochemistry.impedance": "ElectrochemistryImpedancePayload"}

#: The unit each ``axis.quantity`` of a series fixes (spec § 5.19), as text.
AXIS_UNITS = {"potential": "V", "time": "s", "ph": "1", "scan_rate": "V/s",
              "concentration": "mol/L", "temperature": "K"}

#: The unit each ``value.quantity`` of a series fixes (spec § 5.19), as text.
VALUE_UNITS = {"current": "A", "current_density": "A/cm2",
               "current_per_mass": "A/g", "potential": "V",
               "capacitance": "F", "capacitance_per_area": "F/cm2",
               "capacitance_per_mass": "F/g"}

#: The unit each ``impedance.quantity`` of a spectrum fixes, as text.
IMPEDANCE_UNITS = {"impedance": "ohm", "area_specific_impedance": "ohm cm2"}


def _lengths(sid: str, payload: Any, what: str, first: str,
             others: tuple[str, ...]) -> list[str]:
    if not isinstance(payload, dict):
        return []
    lead = payload.get(first)
    if not isinstance(lead, list):
        return []
    errors = []
    for key in others:
        other = payload.get(key)
        if isinstance(other, list) and len(other) != len(lead):
            errors.append(
                f"section {sid!r}: {what} {key} has {len(other)} entries but "
                f"{first} has {len(lead)}; they must have the same length "
                f"(spec § 5.19)")
    return errors


def series_errors(sid: str, payload: Any) -> list[str]:
    """The equal-length rule of an ``electrochemistry.series`` ``series``
    payload: ``x``, ``y`` and, when present, ``uncertainties`` have one
    shared length."""
    return _lengths(sid, payload, "series", "x", ("y", "uncertainties"))


def impedance_errors(sid: str, payload: Any) -> list[str]:
    """The equal-length rule of an ``electrochemistry.impedance``
    ``impedance`` payload: ``frequencies_hz``, ``z_real`` and
    ``z_imaginary`` have one shared length."""
    return _lengths(sid, payload, "impedance", "frequencies_hz",
                    ("z_real", "z_imaginary"))


def payload_errors(kind: str, sid: str, payload: Any) -> list[str]:
    """The messages of every rule of § 5.19 that the ``kind`` payload breaks
    and that its payload definition cannot express."""
    if kind == "electrochemistry.series":
        return series_errors(sid, payload)
    if kind == "electrochemistry.impedance":
        return impedance_errors(sid, payload)
    return []


# -- the payload definitions, evaluated without jsonschema -----------------

_ANNOTATIONS = frozenset({"description", "patternProperties", "then", "else"})
_DEFS: dict[str, Any] = {}


def _defs() -> dict[str, Any]:
    if not _DEFS:
        from .validate import _SCHEMA_PATH

        with open(_SCHEMA_PATH, "r", encoding="utf-8") as fh:
            _DEFS.update(json.load(fh)["$defs"])
    return _DEFS


def _is_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _has_type(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "number":
        return _is_number(value)
    if name == "integer":
        return _is_number(value) and float(value).is_integer()
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    raise RuntimeError(f"unsupported JSON Schema type {name!r}")


def _same(a: Any, b: Any) -> bool:
    """JSON equality: ``True`` is not ``1``."""
    return type(a) is type(b) and a == b or (
        _is_number(a) and _is_number(b) and a == b)


def _errors(node: Any, value: Any, at: str) -> list[str]:
    """The ways ``value`` breaks the schema ``node``, each as
    ``"<location>: <reason>"``. Covers the keywords the electrochemistry
    definitions use and refuses any other, so that a later schema change
    cannot go unchecked."""
    out: list[str] = []
    for key, arg in node.items():
        if key in _ANNOTATIONS:
            continue
        if key == "$ref":
            out += _errors(_defs()[arg.rsplit("/", 1)[-1]], value, at)
        elif key == "type":
            names = [arg] if isinstance(arg, str) else arg
            if not any(_has_type(value, n) for n in names):
                out.append(f"{at}: must be {' or '.join(names)}, got {value!r}")
        elif key == "enum":
            if not any(_same(value, v) for v in arg):
                out.append(f"{at}: {value!r} is not one of "
                           f"{', '.join(map(str, arg))}")
        elif key == "const":
            if not _same(value, arg):
                out.append(f"{at}: must be {arg!r}, got {value!r}")
        elif key == "required":
            if isinstance(value, dict):
                out += [f"{at}: needs {name}" for name in arg
                        if name not in value]
        elif key == "properties":
            if isinstance(value, dict):
                for name, sub in arg.items():
                    if name in value:
                        out += _errors(sub, value[name], f"{at}.{name}")
        elif key == "additionalProperties":
            if arg is not False:
                raise RuntimeError("unsupported additionalProperties")
            if isinstance(value, dict):
                known = node.get("properties", {})
                unknown = [k for k in value if k not in known
                           and not str(k).startswith("x_")]
                if unknown:
                    out.append(f"{at}: unknown keys {unknown}; it takes "
                               f"{', '.join(known)} and x_ keys")
        elif key == "items":
            if isinstance(value, list):
                for n, item in enumerate(value):
                    out += _errors(arg, item, f"{at}[{n}]")
        elif key == "minItems":
            if isinstance(value, list) and len(value) < arg:
                out.append(f"{at}: needs at least {arg} entries")
        elif key == "minLength":
            if isinstance(value, str) and len(value) < arg:
                out.append(f"{at}: must be a non-empty string")
        elif key == "pattern":
            if isinstance(value, str) and not re.search(arg, value):
                out.append(f"{at}: {value!r} does not match {arg}")
        elif key == "minimum":
            if _is_number(value) and value < arg:
                out.append(f"{at}: must be at least {arg}, got {value!r}")
        elif key == "maximum":
            if _is_number(value) and value > arg:
                out.append(f"{at}: must be at most {arg}, got {value!r}")
        elif key == "exclusiveMinimum":
            if _is_number(value) and value <= arg:
                out.append(f"{at}: must be greater than {arg}, got {value!r}")
        elif key == "allOf":
            for sub in arg:
                out += _errors(sub, value, at)
        elif key == "anyOf":
            if all(_errors(sub, value, at) for sub in arg):
                out.append(f"{at}: none of the alternatives holds")
        elif key == "not":
            if not _errors(arg, value, at):
                out.append(f"{at}: carries something that is not allowed here")
        elif key == "if":
            branch = node.get("else" if _errors(arg, value, at) else "then")
            if branch is not None and _errors(branch, value, at):
                rule = node.get("description")
                out += ([f"{at}: {rule}"] if rule
                        else _errors(branch, value, at))
        else:
            raise RuntimeError(f"unsupported JSON Schema keyword {key!r}")
    return out


def definition_errors(kind: str, payload: Any) -> list[str]:
    """The ways ``payload`` breaks the payload definition of ``kind``
    (``$defs/ElectrochemistrySeriesPayload`` or
    ``$defs/ElectrochemistryImpedancePayload``). Empty when the payload
    satisfies it. Works with or without ``jsonschema``; the length rule is
    :func:`payload_errors`."""
    return _errors(_defs()[PAYLOAD_DEFS[kind]], payload, ROLES[kind])


def plain(value: Any, what: str) -> Any:
    """``value`` as plain JSON data: mappings as dicts, sequences as lists,
    NumPy scalars as Python numbers. Raises ``ValueError`` for anything
    else, and for a number that is not finite."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, Mapping):
        out = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{what}: key {key!r} must be a string")
            out[key] = plain(item, f"{what}.{key}")
        return out
    if isinstance(value, (list, tuple)):
        return [plain(item, f"{what}[{n}]") for n, item in enumerate(value)]
    if hasattr(value, "tolist"):                       # NumPy scalar or array
        return plain(value.tolist(), what)
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError(f"{what} must be finite, got {value!r}")
        return value
    raise ValueError(f"{what}: {value!r} is not JSON data")
