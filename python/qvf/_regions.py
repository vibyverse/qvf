"""Ghost atoms and named atom regions of a ``structure`` payload (spec § 5.1).

The rules of *Ghost atoms* and *Named atom regions* that JSON Schema cannot
express. Shared by the validator (:mod:`qvf.validate`) and the writer
(:meth:`qvf.QvfWriter.add_structure`), so that a payload the writer accepts
is one the validator accepts. Standard library only.

License: Apache-2.0.
"""

from __future__ import annotations

from typing import Any, Optional

#: The layers of a multilayer model, which no atom may share.
LAYER_ROLES = ("qm", "qm2", "mm")
#: The quantum layers a cut bond starts from.
QUANTUM_ROLES = ("qm", "qm2")

SECTION = "spec § 5.1"


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_ghost(atom: Any) -> bool:
    """True for a ghost atom (``ghost: true``)."""
    return isinstance(atom, dict) and atom.get("ghost") is True


def sum_z(atoms: Any) -> Optional[int]:
    """Σ ``atomic_number`` over the atoms that are not ghosts, or None when
    ``atoms`` is not a list or an atomic number is not an integer ≥ 0. A
    ghost atom carries no nuclear charge (§ 5.1, *Ghost atoms*), but its
    atomic number must still be valid."""
    if not isinstance(atoms, list):
        return None
    total = 0
    for atom in atoms:
        z = atom.get("atomic_number") if isinstance(atom, dict) else None
        if not (_is_int(z) and z >= 0):
            return None
        if not is_ghost(atom):
            total += z
    return total


def region_atoms(region: Any) -> set[int]:
    """The integer entries of a region's ``atoms``; anything else is the
    schema check's finding."""
    atoms = region.get("atoms") if isinstance(region, dict) else None
    return {a for a in atoms if _is_int(a)} if isinstance(atoms, list) else set()


def payload_findings(payload: Any) -> list[tuple[str, str]]:
    """``(code, message)`` for every region rule a structure payload breaks.

    Errors, ``E_MEMBER_MALFORMED``: an index of a region's ``atoms`` or
    ``boundary_bonds`` that is not an atom of the payload, a repeated region
    name, an atom in regions of two of the roles ``qm``, ``qm2`` and ``mm``,
    a ``boundary_bonds`` pair of a ``link`` region that joins an atom to
    itself or whose second atom is not one of the region's atoms. Warning,
    ``W_REGION_LINK_BOUNDARY``: a pair whose first atom is in no ``qm`` or
    ``qm2`` region. Malformed rows and fields are the schema check's finding
    and are skipped here.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("regions"), list):
        return []
    atoms = payload.get("atoms")
    n_atoms = len(atoms) if isinstance(atoms, list) else None
    regions = payload["regions"]
    out: list[tuple[str, str]] = []

    def bad(msg: str) -> None:
        out.append(("E_MEMBER_MALFORMED", f"{msg} ({SECTION})"))

    seen: dict[str, int] = {}
    quantum: set[int] = set()
    layers: list[tuple[int, str, set[int]]] = []
    for k, region in enumerate(regions):
        if not isinstance(region, dict):
            continue
        name = region.get("name")
        if isinstance(name, str):
            if name in seen:
                bad(f"regions[{k}].name {name!r} repeats the name of regions[{seen[name]}]; "
                    f"region names are unique within a structure")
            else:
                seen[name] = k
        members = region_atoms(region)
        if n_atoms is not None:
            for a in sorted(members):
                if not 0 <= a < n_atoms:
                    bad(f"regions[{k}].atoms names atom {a}, but the structure has "
                        f"{n_atoms} atoms")
        role = region.get("role")
        if role in QUANTUM_ROLES:
            quantum |= members
        if role in LAYER_ROLES:
            for k2, role2, members2 in layers:
                shared = sorted(members & members2)
                if role2 != role and shared:
                    bad(f"regions[{k2}] ({role2}) and regions[{k}] ({role}) share atoms "
                        f"{shared}; an atom is in one layer of qm, qm2 and mm")
            layers.append((k, role, members))
    for k, region in enumerate(regions):
        # boundary_bonds on another role is the schema check's finding.
        if not isinstance(region, dict) or region.get("role") != "link":
            continue
        pairs = region.get("boundary_bonds")
        if not isinstance(pairs, list):
            continue
        members = region_atoms(region)
        for p, pair in enumerate(pairs):
            if not (isinstance(pair, list) and len(pair) == 2
                    and all(_is_int(x) for x in pair)):
                continue
            i, j = pair
            where = f"regions[{k}].boundary_bonds[{p}] [{i}, {j}]"
            outside = [x for x in (i, j) if n_atoms is not None and not 0 <= x < n_atoms]
            if outside:
                bad(f"{where} names atom {outside[0]}, but the structure has {n_atoms} atoms")
                continue
            if i == j:
                bad(f"{where} joins an atom to itself; a cut bond joins two atoms")
                continue
            if j not in members:
                bad(f"{where}: its second atom {j} is not one of the region's atoms, "
                    f"the atoms the link atoms replace")
            if i not in quantum:
                out.append(("W_REGION_LINK_BOUNDARY",
                            f"{where}: its first atom {i} is in no qm or qm2 region, so "
                            f"the quantum side of the cut bond is not stated ({SECTION})"))
    return out


def active_frozen(payload: Any, constraints: Any) -> list[int]:
    """The atoms of a structure payload's ``active`` regions that the root
    ``constraints.frozen_atoms`` also lists (spec § 3.3, § 5.1), sorted."""
    if not (isinstance(payload, dict) and isinstance(payload.get("regions"), list)
            and isinstance(constraints, dict)
            and isinstance(constraints.get("frozen_atoms"), list)):
        return []
    active: set[int] = set()
    for region in payload["regions"]:
        if isinstance(region, dict) and region.get("role") == "active":
            active |= region_atoms(region)
    frozen = {a for a in constraints["frozen_atoms"] if _is_int(a)}
    return sorted(active & frozen)


def fragment_region_findings(fragments: Any, structure: Any) -> list[tuple[str, str]]:
    """Fragments of an ``energy_decomposition`` payload that name a region
    (spec § 5.16): the region exists in ``structure``, the payload of the
    section's structure (``E_REF_UNRESOLVED``), and has the fragment's atoms
    (``E_MEMBER_MALFORMED``). Nothing is checked when ``structure`` is not
    an object (it was not read)."""
    if not isinstance(fragments, list) or not isinstance(structure, dict):
        return []
    regions: dict[str, Any] = {}
    if isinstance(structure.get("regions"), list):
        for region in structure["regions"]:
            if isinstance(region, dict) and isinstance(region.get("name"), str):
                regions.setdefault(region["name"], region)
    out: list[tuple[str, str]] = []
    for k, frag in enumerate(fragments):
        name = frag.get("region") if isinstance(frag, dict) else None
        if not isinstance(name, str):
            continue
        if name not in regions:
            out.append(("E_REF_UNRESOLVED",
                        f"fragments[{k}].region {name!r} names no region of the "
                        f"section's structure (spec § 5.16)"))
            continue
        atoms = frag.get("atoms")
        if not isinstance(atoms, list):
            continue
        mine = {a for a in atoms if _is_int(a)}
        theirs = region_atoms(regions[name])
        if mine != theirs:
            out.append(("E_MEMBER_MALFORMED",
                        f"fragments[{k}].atoms {sorted(mine)} differ from the atoms "
                        f"{sorted(theirs)} of region {name!r}, which it names "
                        f"(spec § 5.16)"))
    return out
