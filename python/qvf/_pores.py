"""Rules of the ``pores.network`` and ``pores.size_distribution`` payloads
that JSON Schema cannot express (spec § 5.18).

Shared by the reference validator (:mod:`qvf.validate`) and the writer
(:meth:`qvf.QvfWriter.add_pore_network`,
:meth:`qvf.QvfWriter.add_pore_size_distribution`), so that a payload the
writer accepts is one the validator accepts. Types, required keys,
enumerations and the conditional requirements are left to
``$defs/PoresSummaryPayload``, ``$defs/PoresNetworkPayload`` and
``$defs/PoresSizeDistributionPayload``; ``pores.summary`` has no rule beyond
its payload definition.

License: Apache-2.0.
"""
from __future__ import annotations

from typing import Any

#: The member role that carries the payload of each pore kind.
ROLES = {"pores.summary": "summary", "pores.network": "network",
         "pores.size_distribution": "distribution"}


def _integer(value: Any) -> bool:
    """A JSON integer (not ``2.0``, not a bool)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _index(value: Any) -> bool:
    return _integer(value) and value >= 0


def network_errors(sid: str, payload: Any) -> list[str]:
    """The index rules of a ``pores.network`` ``network`` payload: every node
    index of an edge names a row of ``nodes``, an edge from a node to itself
    has a non-zero ``image``, and every ``system`` of a node names a row of
    ``systems``."""
    if not isinstance(payload, dict):
        return []
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return []                 # missing nodes are the schema's finding
    n_nodes = len(nodes)
    systems = payload.get("systems")
    n_systems = len(systems) if isinstance(systems, list) else 0
    errors = []
    for k, node in enumerate(nodes):
        system = node.get("system") if isinstance(node, dict) else None
        if _index(system) and system >= n_systems:
            errors.append(
                f"section {sid!r}: nodes[{k}].system is {system} but systems "
                f"has {n_systems} entries (spec § 5.18)")
    edges = payload.get("edges")
    for k, edge in enumerate(edges if isinstance(edges, list) else []):
        pair = edge.get("nodes") if isinstance(edge, dict) else None
        if not isinstance(pair, list):
            continue
        in_range = True
        for v in pair:
            if _index(v) and v >= n_nodes:
                in_range = False
                errors.append(
                    f"section {sid!r}: edges[{k}].nodes names node {v} but "
                    f"nodes has {n_nodes} entries (spec § 5.18)")
        image = edge.get("image")
        if (in_range and len(pair) == 2 and _index(pair[0])
                and pair[0] == pair[1] and isinstance(image, list)
                and len(image) == 3
                and all(_integer(v) and v == 0 for v in image)):
            errors.append(
                f"section {sid!r}: edges[{k}] joins node {pair[0]} to itself "
                f"with image [0, 0, 0]; an edge from a node to itself ends at "
                f"another periodic image (spec § 5.18)")
    return errors


def size_distribution_errors(sid: str, payload: Any) -> list[str]:
    """The equal-length rule of a ``pores.size_distribution``
    ``distribution`` payload: ``diameters_angstrom`` and ``values`` have one
    shared length."""
    if not isinstance(payload, dict):
        return []
    x = payload.get("diameters_angstrom")
    y = payload.get("values")
    if isinstance(x, list) and isinstance(y, list) and len(x) != len(y):
        return [f"section {sid!r}: distribution values has {len(y)} entries "
                f"but diameters_angstrom has {len(x)}; they must have the same "
                f"length (spec § 5.18)"]
    return []


def payload_errors(kind: str, sid: str, payload: Any) -> list[str]:
    """The messages of every rule of § 5.18 that the ``kind`` payload breaks
    and that its payload definition cannot express."""
    if kind == "pores.network":
        return network_errors(sid, payload)
    if kind == "pores.size_distribution":
        return size_distribution_errors(sid, payload)
    return []
