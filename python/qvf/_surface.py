"""Rules of a ``surface.points`` section that its member and payload
definitions cannot express (spec § 5.20).

Shared by the reference validator (:mod:`qvf.validate`) and the writer
(:meth:`qvf.QvfWriter.add_surface_points`), so that a section the writer
accepts is one the validator accepts. Dtypes, ranks, required members and the
``meta`` payload are left to ``$defs/SectionSurfacePoints`` and
``$defs/SurfacePointsMetaPayload``.

License: Apache-2.0.
"""
from __future__ import annotations

import math
import struct
from typing import Any, Optional

KIND = "surface.points"
#: The per-point roles besides ``points`` and ``custom.<name>``.
SCALAR_ROLES = ("areas_angstrom2", "charge", "charge_corrected", "potential",
                "switching", "weight")
INDEX_ROLE = "atom_index"
#: The binary members whose values a validator reads.
VALUE_ROLES = ("areas_angstrom2", INDEX_ROLE)
_FORMATS = {"float64": ("d", 8), "int32": ("i", 4), "int64": ("q", 8)}


def _shape(member: Any) -> Optional[list]:
    shape = member.get("shape") if isinstance(member, dict) else None
    if isinstance(shape, list) and all(
            isinstance(d, int) and not isinstance(d, bool) and d >= 0
            for d in shape):
        return shape
    return None


def n_points(members: Any) -> Optional[int]:
    """The leading dimension of ``points`` when its shape is ``[n, 3]``."""
    shape = _shape(members.get("points")) if isinstance(members, dict) else None
    return shape[0] if shape is not None and len(shape) == 2 and shape[1] == 3 else None


def values(member: Any, raw: Optional[bytes]) -> Optional[tuple]:
    """The little-endian values of a binary member, or None when its dtype is
    not one of float64, int32, int64 or the byte count does not match."""
    if raw is None or not isinstance(member, dict):
        return None
    fmt = _FORMATS.get(member.get("dtype"))
    if fmt is None or len(raw) % fmt[1]:
        return None
    return struct.unpack(f"<{len(raw) // fmt[1]}{fmt[0]}", raw)


def member_errors(sid: str, members: Any, meta: Any, raws: dict,
                  n_atoms: Optional[int]) -> list[tuple[str, str, str]]:
    """``(role, code, message)`` for every rule a ``surface.points`` section
    breaks: per-point members of one dimension and the length of ``points``,
    finite positive areas, atom indices of the structure (``n_atoms``, None
    when it does not resolve), one atom radius per atom, and a ``meta.custom``
    entry for every ``custom.<name>`` member. ``raws`` maps the roles of
    :data:`VALUE_ROLES` to their bytes."""
    if not isinstance(members, dict):
        return []
    sec = f"section {sid!r}: "
    errors: list[tuple[str, str, str]] = []
    n = n_points(members)
    for role, member in members.items():
        if role in ("points", "meta"):
            continue
        if role not in SCALAR_ROLES and role != INDEX_ROLE \
                and not role.startswith("custom."):
            continue                      # the schema reports an unknown role
        shape = _shape(member)
        if n is not None and shape is not None and shape != [n]:
            errors.append((role, "E_MEMBER_MALFORMED",
                           sec + f"{role} has shape {shape} but points has "
                                 f"{n} points; a per-point member is [{n}] "
                                 f"(spec § 5.20)"))
    area_member = members.get("areas_angstrom2")
    areas = values(area_member, raws.get("areas_angstrom2"))
    if areas is not None and area_member.get("dtype") == "float64":
        bad = next((k for k, a in enumerate(areas)
                    if not (math.isfinite(a) and a > 0)), None)
        if bad is not None:
            errors.append(("areas_angstrom2", "E_MEMBER_MALFORMED",
                           sec + f"areas_angstrom2[{bad}] is {areas[bad]!r}; "
                                 f"every segment area is finite and positive "
                                 f"(spec § 5.20)"))
    index_member = members.get(INDEX_ROLE)
    index = values(index_member, raws.get(INDEX_ROLE))
    if (index is not None and n_atoms is not None
            and index_member.get("dtype") in ("int32", "int64")):
        bad = next((k for k, a in enumerate(index)
                    if not 0 <= a < n_atoms), None)
        if bad is not None:
            errors.append((INDEX_ROLE, "E_MEMBER_MALFORMED",
                           sec + f"atom_index[{bad}] is {index[bad]} but the "
                                 f"structure has {n_atoms} atoms (spec § 5.20)"))
    custom = meta.get("custom") if isinstance(meta, dict) else None
    for role in members:
        if isinstance(role, str) and role.startswith("custom.") and not (
                isinstance(custom, dict) and isinstance(custom.get(role), dict)):
            errors.append((role, "E_MEMBER_MALFORMED",
                           sec + f"member {role!r} has no entry in "
                                 f"meta.custom (spec § 5.20)"))
    radii = meta.get("atom_radii_angstrom") if isinstance(meta, dict) else None
    if isinstance(radii, list) and n_atoms is not None and len(radii) != n_atoms:
        errors.append(("meta", "E_PAYLOAD_SCHEMA",
                       sec + f"meta.atom_radii_angstrom has {len(radii)} "
                             f"entries but the structure has {n_atoms} atoms "
                             f"(spec § 5.20)"))
    return errors
