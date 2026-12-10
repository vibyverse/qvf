"""Pore analysis (spec § 5.18, vibyverse/qvf#39): the reference writer's
builders ``add_pore_summary``, ``add_pore_network`` and
``add_pore_size_distribution``, the strict payloads of ``pores.summary``,
``pores.network`` and ``pores.size_distribution``, and the rules their
definitions cannot express. The values are synthetic."""
from __future__ import annotations

import hashlib
import json
import zipfile

import pytest

from qvf import validate_qvf
from qvf import _pores
from qvf._kinds import KINDS, PAYLOAD_DEFS, UNITS
from qvf.writer import QvfWriter

A, C = 10.0, 8.0
AR = [{"symbol": "Ar", "position": [0.0, 0.0, 0.0]}]
LATTICE = [[A, 0.0, 0.0], [-A / 2, A * 3 ** 0.5 / 2, 0.0], [0.0, 0.0, C]]
RADII = {"set": "Bondi", "table": [{"symbol": "Ar", "radius_angstrom": 1.88}]}
SETTINGS = dict(structure_ref="structure", probe=1.82, radii=RADII,
                method="voronoi")
DIAMETERS = {"largest_included_angstrom": 10.2876,
             "largest_free_angstrom": 9.0462,
             "largest_included_along_free_path_angstrom": 10.2876}
NODES = [{"position_fractional": [1 / 3, 2 / 3, 0.5],
          "diameter_angstrom": 10.2876, "system": 0},
         {"position_fractional": [2 / 3, 1 / 3, 0.5],
          "diameter_angstrom": 10.2876, "system": 0}]
EDGES = [{"nodes": [0, 1], "image": [0, 0, 0], "window_diameter_angstrom": 9.0462},
         {"nodes": [0, 1], "image": [-1, 0, 0], "window_diameter_angstrom": 9.0462},
         {"nodes": [0, 1], "image": [0, 1, 0], "window_diameter_angstrom": 9.0462,
          "window_position_fractional": [0.5, 1.0, 0.5]},
         {"nodes": [0, 0], "image": [0, 0, 1], "window_diameter_angstrom": 7.787},
         {"nodes": [1, 1], "image": [0, 0, 1], "unresolved": True}]
SYSTEMS = [{"dimensionality": 3,
            "windings": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}]
D, V = [7.8, 8.6, 9.4], [1.0, 0.6, 0.2]


def _writer() -> QvfWriter:
    w = QvfWriter("test", "1.0", auto_metadata=False)
    w.add_structure(AR, pbc=[True, True, True], lattice_vectors=LATTICE)
    return w


def _summary(w: QvfWriter, **kwargs) -> str:
    args = dict(SETTINGS, diameters=DIAMETERS)
    args.update(kwargs)
    return w.add_pore_summary(**args)


def _network(w: QvfWriter, nodes=NODES, edges=EDGES, **kwargs) -> str:
    args = dict(SETTINGS, systems=SYSTEMS)
    args.update(kwargs)
    return w.add_pore_network(nodes, edges, **args)


def _distribution(w: QvfWriter, d=D, v=V, **kwargs) -> str:
    args = dict(SETTINGS, convention="cumulative_volume",
                normalization="void_fraction")
    args.update(kwargs)
    return w.add_pore_size_distribution(d, v, **args)


def _all(tmp_path):
    w = _writer()
    _summary(w)
    _network(w)
    _distribution(w)
    good = tmp_path / "good.qvf"
    w.write(str(good))
    assert validate_qvf(str(good))["ok"], validate_qvf(str(good))["findings"]
    return good


def _codes(path) -> set[str]:
    return {f["code"] for f in validate_qvf(str(path))["findings"]}


def _payload(path, sid, role):
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        sec = next(s for s in manifest["sections"] if s["id"] == sid)
        return sec, json.loads(zf.read(sec["members"][role]["path"]))


def _rewrite(src, dst, sid, role, edit=None, section_edit=None):
    """Copy ``src`` to ``dst`` with section ``sid``'s ``role`` payload or its
    section object edited, and the member's sha256 and size updated."""
    with zipfile.ZipFile(src) as zin:
        manifest = json.loads(zin.read("manifest.json"))
        sec = next(s for s in manifest["sections"] if s["id"] == sid)
        member = sec["members"][role]
        payload = json.loads(zin.read(member["path"]))
        if edit is not None:
            edit(payload)
        if section_edit is not None:
            section_edit(sec)
        data_new = json.dumps(payload).encode()
        member["sha256"] = hashlib.sha256(data_new).hexdigest()
        if "size" in member:
            member["size"] = len(data_new)
        with zipfile.ZipFile(dst, "w") as zout:
            for info in zin.infolist():
                if info.filename == "manifest.json":
                    continue
                zout.writestr(info.filename, data_new
                              if info.filename == member["path"]
                              else zin.read(info.filename))
            zout.writestr("manifest.json", json.dumps(manifest))


def test_kinds_and_payload_definitions():
    for kind, role, name in (
            ("pores.summary", "summary", "PoresSummaryPayload"),
            ("pores.network", "network", "PoresNetworkPayload"),
            ("pores.size_distribution", "distribution",
             "PoresSizeDistributionPayload")):
        assert kind in KINDS
        assert PAYLOAD_DEFS[(kind, role)] == name
        assert _pores.ROLES[kind] == role
    # Units are fixed by the field names: the pore kinds add no unit name
    # (`angstrom2` came later, for σ-profiles, spec § 5.4).
    assert "angstrom" in UNITS


def test_round_trip_and_structure_digest(tmp_path):
    w = _writer()
    _summary(
        w, probe={"radius_angstrom": 1.82, "name": "N2"},
        method={"type": "grid", "resolution_angstrom": 0.2,
                "grid_shape": [50, 50, 40], "converged": True},
        cell_volume_angstrom3=692.8203,
        volumes=[{"definition": "probe_centre", "region": "accessible",
                  "volume_angstrom3": 480.6478, "fraction": 0.693755,
                  "volume_cm3_per_g": 7.2456, "density_g_per_cm3": 0.095748}],
        surface_areas=[{"definition": "connolly", "region": "total",
                        "area_angstrom2": 44.4146, "area_m2_per_cm3": 641.07}],
        label="summary")
    _network(w, structure_sha256=None)
    _distribution(w, convention="histogram", bin_width_angstrom=0.8,
                  normalization="volume_per_cell",
                  radii={"table": {"Ar": 1.88}}, structure_sha256="0" * 64)
    path = tmp_path / "pores.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"], validate_qvf(str(path))["findings"]
    structure, _ = _payload(path, "structure", "structure")
    sec, summary = _payload(path, "pores_summary", "summary")
    assert sec["structure_ref"] == "structure" and sec["label"] == "summary"
    # "current" (the default) is the digest of the structure member.
    assert summary["structure_sha256"] == structure["members"]["structure"]["sha256"]
    assert summary["probe"] == {"radius_angstrom": 1.82, "name": "N2"}
    assert summary["method"]["grid_shape"] == [50, 50, 40]
    assert summary["diameters"] == DIAMETERS
    assert summary["volumes"][0]["density_g_per_cm3"] == 0.095748
    _, network = _payload(path, "pores_network", "network")
    assert "structure_sha256" not in network
    assert network["edges"][1]["image"] == [-1, 0, 0]
    assert network["edges"][4] == {"nodes": [1, 1], "image": [0, 0, 1],
                                   "unresolved": True}
    assert network["systems"][0]["dimensionality"] == 3
    _, dist = _payload(path, "pores_size_distribution", "distribution")
    assert dist["structure_sha256"] == "0" * 64
    assert dist["radii"] == {"table": [{"symbol": "Ar", "radius_angstrom": 1.88}]}
    assert (dist["convention"], dist["bin_width_angstrom"]) == ("histogram", 0.8)
    assert dist["diameters_angstrom"] == D and dist["values"] == V


def test_absent_results_stay_absent(tmp_path):
    w = _writer()
    _summary(w, diameters={"largest_included_angstrom": 5.744})
    _network(w, nodes=[{"position_fractional": [0.5, 0.5, 0.5],
                        "diameter_angstrom": 3.0}], edges=[], systems=None)
    path = tmp_path / "partial.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"], validate_qvf(str(path))["findings"]
    _, summary = _payload(path, "pores_summary", "summary")
    assert summary["diameters"] == {"largest_included_angstrom": 5.744}
    assert "volumes" not in summary and "surface_areas" not in summary
    _, network = _payload(path, "pores_network", "network")
    assert network["edges"] == [] and "systems" not in network


@pytest.mark.parametrize("kwargs, message", [
    (dict(structure_ref="nowhere"), "must name an existing 'structure'"),
    (dict(probe={"name": "N2"}), "needs radius_angstrom"),
    (dict(probe=-1.0), "radius_angstrom"),
    (dict(radii={"source": "default"}), "names its set"),
    (dict(radii={"table": [{"symbol": "Ar"}]}), "needs radius_angstrom"),
    (dict(radii={"set": "Bondi", "doi": "https://doi.org/10.1/x"}), "DOI"),
    (dict(method="delaunay"), "is not one of"),
    (dict(method="grid"), "resolution_angstrom"),
    (dict(method="monte_carlo"), "samples"),
    (dict(method={"type": "grid", "resolution_angstrom": 0.0}), "positive"),
    (dict(diameters=None), "at least one of"),
    (dict(diameters={"uncertainty_angstrom": 0.1}), "at least one diameter"),
    (dict(diameters={"largest_free_angstrom": -1.0}), ">= 0"),
    (dict(diameters={"largest_free": 9.0}), "unknown keys"),
    (dict(volumes=[{"definition": "probe_centre", "region": "accessible"}]),
     "needs volume_angstrom3"),
    (dict(volumes=[{"definition": "helium", "region": "accessible",
                    "volume_angstrom3": 1.0}]), "is not one of"),
    (dict(volumes=[{"definition": "geometric", "region": "total",
                    "volume_angstrom3": 1.0, "fraction": 69.0}]), "at most 1"),
    (dict(volumes=[{"definition": "geometric", "region": "total",
                    "volume_angstrom3": 1.0, "volume_cm3_per_g": 7.0}]),
     "density_g_per_cm3"),
    (dict(surface_areas=[{"definition": "probe_centre", "region": "total",
                          "area_angstrom2": 1.0, "area_m2_per_g": 7.0}]),
     "density_g_per_cm3"),
    (dict(surface_areas=[]), "non-empty"),
    (dict(structure_sha256="abc"), "64 lowercase hex"),
    (dict(cell_volume_angstrom3=0.0), "positive"),
])
def test_summary_builder_refuses(kwargs, message):
    w = _writer()
    with pytest.raises(ValueError, match=message):
        _summary(w, **kwargs)
    assert len(w.build_manifest()["sections"]) == 1


def _edge(**changes):
    edges = [dict(e) for e in EDGES]
    edges[0].update(changes)
    return edges


@pytest.mark.parametrize("nodes, edges, kwargs, message", [
    ([], EDGES, {}, "non-empty"),
    ([{"diameter_angstrom": 1.0}], [], {}, "needs position_fractional"),
    ([{"position_fractional": [0, 0], "diameter_angstrom": 1.0}], [], {},
     "three numbers"),
    ([{"position_fractional": [0, 0, 0], "diameter_angstrom": -1.0}], [], {},
     ">= 0"),
    (NODES, [{"nodes": [0, 1], "window_diameter_angstrom": 9.0}], {},
     "needs image"),
    (NODES, _edge(image=[0, 0]), {}, "3 integers"),
    (NODES, _edge(image=[0.5, 0, 0]), {}, "3 integers"),
    (NODES, _edge(nodes=[0]), {}, "2 integers"),
    (NODES, _edge(nodes=[0, 2]), {}, "names node 2"),
    (NODES, _edge(nodes=[0, 0]), {}, "to itself"),
    (NODES, [{"nodes": [0, 1], "image": [0, 0, 0]}], {}, "unless it is"),
    (NODES, _edge(window_diameter_angstrom=-1.0), {}, ">= 0"),
    (NODES, _edge(diameter=9.0), {}, "unknown keys"),
    (NODES, EDGES, dict(systems=None), "systems has 0 entries"),
    (NODES, EDGES, dict(systems=[{"label": "a"}]), "needs dimensionality"),
    (NODES, EDGES, dict(systems=[{"dimensionality": 4}]), "0 to 3"),
    (NODES, EDGES, dict(systems=[{"dimensionality": 1,
                                  "windings": [[0, 0]]}]), "3 integers"),
])
def test_network_builder_refuses(nodes, edges, kwargs, message):
    w = _writer()
    with pytest.raises(ValueError, match=message):
        _network(w, nodes, edges, **kwargs)
    assert len(w.build_manifest()["sections"]) == 1


@pytest.mark.parametrize("d, v, kwargs, message", [
    (D, V, dict(convention="cumulative"), "is not one of"),
    (D, V, dict(normalization="percent"), "is not one of"),
    (D, V, dict(convention="histogram"), "bin_width_angstrom"),
    (D, V, dict(bin_width_angstrom=0.8), "bin_width_angstrom"),
    (D, V, dict(convention="histogram", bin_width_angstrom=0.0), "positive"),
    (D, V[:2], {}, "same length"),
    ([], [], {}, "non-empty"),
    ([-1.0, 8.6, 9.4], V, {}, ">= 0"),
    (D, [1.0, -0.6, 0.2], {}, ">= 0"),
])
def test_size_distribution_builder_refuses(d, v, kwargs, message):
    w = _writer()
    with pytest.raises(ValueError, match=message):
        _distribution(w, d, v, **kwargs)
    assert len(w.build_manifest()["sections"]) == 1


@pytest.mark.parametrize("sid, role, edit", [
    ("pores_summary", "summary", lambda p: p.pop("probe")),
    ("pores_summary", "summary", lambda p: p["probe"].pop("radius_angstrom")),
    ("pores_summary", "summary", lambda p: p.pop("radii")),
    ("pores_summary", "summary", lambda p: p["radii"].pop("set") and p["radii"].pop("table")),
    ("pores_summary", "summary", lambda p: p.pop("method")),
    ("pores_summary", "summary", lambda p: p.__setitem__("method", {"type": "grid"})),
    ("pores_summary", "summary", lambda p: p.pop("diameters")),
    ("pores_summary", "summary",
     lambda p: p["diameters"].__setitem__("largest_free_angstrom", -1.0)),
    ("pores_summary", "summary", lambda p: p["diameters"].__setitem__("di", 1.0)),
    ("pores_summary", "summary", lambda p: p.__setitem__("units", {"diameters": "angstrom"})),
    ("pores_summary", "summary", lambda p: p.__setitem__("structure_sha256", "abc")),
    ("pores_summary", "summary",
     lambda p: p.__setitem__("volumes", [{"definition": "geometric", "region": "total",
                                          "volume_angstrom3": 1.0, "volume_cm3_per_g": 2.0}])),
    ("pores_network", "network", lambda p: p.pop("nodes")),
    ("pores_network", "network", lambda p: p.pop("edges")),
    ("pores_network", "network", lambda p: p["edges"][0].pop("image")),
    ("pores_network", "network", lambda p: p["edges"][0].__setitem__("image", [0, 0, 0.5])),
    ("pores_network", "network", lambda p: p["edges"][0].__setitem__("nodes", [0, 1, 1])),
    ("pores_network", "network", lambda p: p["edges"][0].pop("window_diameter_angstrom")),
    ("pores_network", "network", lambda p: p["edges"][4].__setitem__("unresolved", False)),
    ("pores_network", "network", lambda p: p["nodes"][0].__setitem__("accessible", True)),
    ("pores_network", "network", lambda p: p["systems"][0].__setitem__("dimensionality", 4)),
    ("pores_network", "network", lambda p: p["systems"][0].__setitem__("dimensionality", -1)),
    ("pores_size_distribution", "distribution", lambda p: p.pop("convention")),
    ("pores_size_distribution", "distribution", lambda p: p.pop("normalization")),
    ("pores_size_distribution", "distribution",
     lambda p: p.__setitem__("convention", "histogram")),
    ("pores_size_distribution", "distribution",
     lambda p: p.__setitem__("bin_width_angstrom", 0.8)),
    ("pores_size_distribution", "distribution",
     lambda p: p.__setitem__("diameters_angstrom", [-7.8, 8.6, 9.4])),
    ("pores_size_distribution", "distribution", lambda p: p.__setitem__("x_units", None) or p.__setitem__("y", 1)),
])
def test_payloads_are_strict(tmp_path, sid, role, edit):
    good, bad = _all(tmp_path), tmp_path / "bad.qvf"
    _rewrite(good, bad, sid, role, edit)
    assert _codes(bad) == {"E_PAYLOAD_SCHEMA"}


def test_x_keys_allowed(tmp_path):
    w = _writer()
    _summary(w, probe={"radius_angstrom": 1.82, "x_kinetic_diameter": 3.64},
             diameters=dict(DIAMETERS, x_unresolved=["largest_free"]))
    _network(w, nodes=[dict(n, x_voronoi_id=k) for k, n in enumerate(NODES)])
    path = tmp_path / "x.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]


def test_index_and_length_rules(tmp_path):
    good = _all(tmp_path)
    for name, sid, role, edit, text in (
            ("edge", "pores_network", "network",
             lambda p: p["edges"][0].__setitem__("nodes", [0, 2]),
             "edges[0].nodes names node 2 but nodes has 2"),
            ("self", "pores_network", "network",
             lambda p: p["edges"][3].__setitem__("image", [0, 0, 0]),
             "joins node 0 to itself"),
            ("system", "pores_network", "network",
             lambda p: p["nodes"][1].__setitem__("system", 1),
             "nodes[1].system is 1 but systems has 1"),
            ("nosys", "pores_network", "network",
             lambda p: p.pop("systems"), "systems has 0 entries"),
            ("length", "pores_size_distribution", "distribution",
             lambda p: p["values"].pop(),
             "values has 2 entries but diameters_angstrom has 3")):
        bad = tmp_path / f"{name}.qvf"
        _rewrite(good, bad, sid, role, edit)
        findings = validate_qvf(str(bad))["findings"]
        assert {f["code"] for f in findings} == {"E_PAYLOAD_SCHEMA"}
        assert any(text in f["message"] for f in findings), findings
        assert all(f["where"].endswith(f"/members/{role}") for f in findings)
    # The rules are semantic: they hold without the schema check too.
    assert _pores.payload_errors(
        "pores.size_distribution", "s",
        {"diameters_angstrom": [1, 2], "values": [1]})
    assert not _pores.payload_errors(
        "pores.network", "s",
        {"nodes": [{}], "edges": [{"nodes": [0, 0], "image": [1, 0, 0]}]})
    assert not _pores.payload_errors("pores.summary", "s", {})


def test_structure_ref_is_required_and_checked(tmp_path):
    good = _all(tmp_path)
    for sid, role in _pores.ROLES.items():
        sid = sid.replace(".", "_")
        missing, dangling = tmp_path / "missing.qvf", tmp_path / "dangling.qvf"
        _rewrite(good, missing, sid, role,
                 section_edit=lambda s: s.pop("structure_ref"))
        assert _codes(missing) == {"E_SCHEMA"}
        _rewrite(good, dangling, sid, role,
                 section_edit=lambda s: s.__setitem__("structure_ref", "framework"))
        assert _codes(dangling) == {"E_REF_UNRESOLVED"}


def test_stale_digest_is_a_consumer_matter(tmp_path):
    """A ``structure_sha256`` that no longer matches the structure member is
    what a consumer looks for; the archive itself stays valid."""
    w = _writer()
    _summary(w, structure_sha256="f" * 64)
    path = tmp_path / "stale.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]
    structure, _ = _payload(path, "structure", "structure")
    _, summary = _payload(path, "pores_summary", "summary")
    assert summary["structure_sha256"] != structure["members"]["structure"]["sha256"]
