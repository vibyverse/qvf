"""Ghost atoms and named atom regions of a structure (spec § 5.1, qvf#43, #46).

A ghost atom keeps its element but carries no nuclear charge: the electron
count of ``charge`` and ``multiplicity`` leaves it out. ``regions`` names atom
sets with roles; a validator checks indices, names, layers and cut bonds, warns
about an active atom that ``constraints.frozen_atoms`` also lists, and resolves
the region an ``energy_decomposition`` fragment names.
"""
import hashlib
import io
import json
import zipfile

import pytest

from qvf import QvfWriter, _regions
from qvf.validate import Level, run as _run

WATER_OH = [
    {"symbol": "O", "atomic_number": 8, "position": [0.0, 0.0, 0.117]},
    {"symbol": "H", "atomic_number": 1, "position": [0.0, 0.757, -0.469]},
    {"symbol": "H", "atomic_number": 1, "position": [0.0, -0.757, -0.469]},
    {"symbol": "O", "atomic_number": 8, "position": [0.0, 0.0, 2.9], "ghost": True},
    {"symbol": "H", "atomic_number": 1, "position": [0.0, 0.0, 3.87], "ghost": True},
]

DIMER = [
    {"symbol": s, "atomic_number": z, "position": p} for s, z, p in [
        ("O", 8, [0.0, 0.0, 0.0]), ("H", 1, [0.0, 0.0, 0.96]),
        ("H", 1, [0.0, 0.929, -0.24]), ("O", 8, [0.0, 0.0, 2.95]),
        ("H", 1, [0.0, 0.759, 3.538]), ("H", 1, [0.0, -0.759, 3.538])]]

QM = {"name": "QM", "role": "qm", "atoms": [0, 1, 2]}
MM = {"name": "MM", "role": "mm", "atoms": [3, 4, 5]}


def archive(structures, *, constraints=None, sections=()):
    """A ZIP built by hand, so that payloads the writer refuses can be
    validated: ``structures`` is a list of (id, payload, section fields)."""
    manifest = {"qvf_version": 1,
                "source": {"program": "test", "version": "0", "calculation": "regions"},
                "sections": []}
    if constraints is not None:
        manifest["constraints"] = constraints
    files = {}
    for sid, payload, extra in list(structures) + list(sections):
        kind = extra.pop("kind", "structure")
        role = extra.pop("role", "structure")
        path = f"{sid}/{role}.json"
        data = json.dumps(payload).encode()
        files[path] = data
        manifest["sections"].append({"id": sid, "kind": kind, **extra, "members": {
            role: {"path": path, "format": "json",
                   "sha256": hashlib.sha256(data).hexdigest()}}})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, data in files.items():
            zf.writestr(path, data)
        zf.writestr("manifest.json", json.dumps(manifest))
    return buf.getvalue()


def run(source, **kwargs):
    """Validate an archive given as bytes, or a path."""
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    return _run(source, **kwargs)


def codes(report, severity=None):
    return sorted(f["code"] for f in report["findings"]
                  if severity is None or f["severity"] == severity)


# --- ghost atoms -------------------------------------------------------------

@pytest.mark.parametrize("charge, multiplicity, ok", [
    (0, 1, True),      # 10 electrons without the ghosts: a singlet
    (0, 2, False),     # a doublet needs an odd count; 19 with the ghosts
    (-1, 2, True),     # 11 electrons
    (11, None, False),  # -1 electrons; Z sums to 19 with the ghosts
])
def test_ghosts_are_left_out_of_the_electron_count(charge, multiplicity, ok):
    extra = {"charge": charge}
    if multiplicity is not None:
        extra["multiplicity"] = multiplicity
    report = run(archive([("s", {"atoms": WATER_OH}, extra)]))
    assert report["ok"] is ok
    assert codes(report) == ([] if ok else ["E_CHARGE_MULTIPLICITY"])


def test_sum_z_needs_valid_atomic_numbers_of_ghosts_too():
    assert _regions.sum_z(WATER_OH) == 10
    bad = WATER_OH[:3] + [dict(WATER_OH[3], atomic_number=-1)]
    assert _regions.sum_z(bad) is None
    assert _regions.sum_z([dict(WATER_OH[3], ghost=False)]) == 8


def test_writer_passes_ghost_through_and_checks_charge_without_it(tmp_path):
    w = QvfWriter("test", "0", "ghosts", auto_metadata=False)
    w.add_structure(WATER_OH, charge=0, multiplicity=1)
    path = tmp_path / "ghost.qvf"
    w.write(str(path))
    with zipfile.ZipFile(path) as zf:
        payload = json.loads(zf.read("structure/structure.json"))
    assert [a.get("ghost") for a in payload["atoms"]] == [None, None, None, True, True]
    assert payload["atoms"][3]["atomic_number"] == 8
    assert run(str(path))["findings"] == []
    with pytest.raises(ValueError, match="multiplicity"):
        QvfWriter("test", "0", "ghosts").add_structure(WATER_OH, charge=0, multiplicity=2)


def test_ghost_must_be_boolean():
    atoms = WATER_OH[:3] + [dict(WATER_OH[3], ghost=1)]
    report = run(archive([("s", {"atoms": atoms}, {})]))
    assert codes(report) == ["E_PAYLOAD_SCHEMA"]


# --- region rules ------------------------------------------------------------

def link(**fields):
    out = {"name": "link", "role": "link", "atoms": [3], "boundary_bonds": [[1, 3]]}
    out.update(fields)
    return out


@pytest.mark.parametrize("regions, expected", [
    ([QM, MM], []),
    ([QM, MM, link()], []),
    ([QM, dict(MM, atoms=[3, 6])], ["E_MEMBER_MALFORMED"]),
    ([QM, dict(MM, name="QM")], ["E_MEMBER_MALFORMED"]),
    ([QM, dict(MM, atoms=[2, 3])], ["E_MEMBER_MALFORMED"]),
    ([QM, {"name": "QM2", "role": "qm2", "atoms": [2]}], ["E_MEMBER_MALFORMED"]),
    ([QM, {"name": "QM b", "role": "qm", "atoms": [2]}], []),       # one layer, two regions
    ([QM, {"name": "active", "role": "active", "atoms": [0, 1, 2, 3]}], []),  # overlap allowed
    ([QM, MM, link(boundary_bonds=[[1, 9]])], ["E_MEMBER_MALFORMED"]),
    ([QM, MM, link(boundary_bonds=[[3, 3]])], ["E_MEMBER_MALFORMED"]),
    ([QM, MM, link(boundary_bonds=[[1, 4]])], ["E_MEMBER_MALFORMED"]),
    ([MM, link()], ["W_REGION_LINK_BOUNDARY"]),
    ([{"name": "QM2", "role": "qm2", "atoms": [0, 1, 2]}, MM, link()], []),
    # A QM subsystem's link region lists its link atoms, without cut bonds.
    ([{"name": "QM", "role": "qm", "atoms": [0, 1, 2, 3, 4, 5]},
      {"name": "link", "role": "link", "atoms": [5]}], []),
])
def test_region_findings(regions, expected):
    found = _regions.payload_findings({"atoms": DIMER, "regions": regions})
    assert sorted(code for code, _ in found) == expected
    report = run(archive([("s", {"atoms": DIMER, "regions": regions}, {})]))
    assert codes(report) == expected
    assert report["ok"] is not any(c.startswith("E_") for c in expected)


@pytest.mark.parametrize("region", [
    {"name": "QM", "role": "quantum", "atoms": [0]},
    {"name": "QM", "role": "qm", "atoms": []},
    {"name": "QM", "role": "qm", "atoms": [0, 0]},
    {"name": "", "role": "qm", "atoms": [0]},
    {"role": "qm", "atoms": [0]},
    {"name": "QM", "role": "qm", "atoms": [0], "multiplicity": 0},
    {"name": "QM", "role": "qm", "atoms": [0], "method": "pbe"},
    {"name": "QM", "role": "qm", "atoms": [0], "boundary_bonds": [[0, 3]]},
    {"name": "link", "role": "link", "atoms": [3], "boundary_bonds": [[0, 3, 4]]},
])
def test_schema_refuses_malformed_rows(region):
    report = run(archive([("s", {"atoms": DIMER, "regions": [region]}, {})]))
    assert "E_PAYLOAD_SCHEMA" in codes(report)


def test_schema_accepts_vendor_roles_and_keys():
    region = {"name": "pc", "role": "x_orca.point_charges", "atoms": [3, 4, 5],
              "x_orca": {"layer": 0}}
    assert run(archive([("s", {"atoms": DIMER, "regions": [region]}, {})]))["findings"] == []


def test_regions_must_not_be_empty():
    report = run(archive([("s", {"atoms": DIMER, "regions": []}, {})]))
    assert codes(report) == ["E_PAYLOAD_SCHEMA"]


def test_writer_writes_and_checks_regions(tmp_path):
    w = QvfWriter("test", "0", "regions", auto_metadata=False)
    w.add_structure(DIMER, regions=[QM, MM, link()])
    path = tmp_path / "regions.qvf"
    w.write(str(path))
    assert run(str(path))["findings"] == []
    with pytest.raises(ValueError, match="one layer"):
        QvfWriter("test", "0", "x").add_structure(DIMER, regions=[QM, dict(MM, atoms=[2])])


# --- active regions and frozen atoms -----------------------------------------

def test_active_and_frozen_overlap_is_a_warning():
    regions = [{"name": "active", "role": "active", "atoms": [0, 1, 2, 3]}]
    report = run(archive([("s", {"atoms": DIMER, "regions": regions}, {})],
                         constraints={"frozen_atoms": [3, 4, 5]}))
    assert report["ok"] is True
    assert [(f["code"], f["where"]) for f in report["findings"]] == [
        ("W_REGION_ACTIVE_FROZEN", "/constraints/frozen_atoms")]
    # Complements: no finding.
    report = run(archive([("s", {"atoms": DIMER, "regions": regions}, {})],
                         constraints={"frozen_atoms": [4, 5]}))
    assert report["findings"] == []


def test_active_and_frozen_are_not_compared_with_two_structures():
    regions = [{"name": "active", "role": "active", "atoms": [0, 1, 2, 3]}]
    report = run(archive([("a", {"atoms": DIMER, "regions": regions}, {}),
                          ("b", {"atoms": DIMER}, {})],
                         constraints={"frozen_atoms": [3]}))
    assert report["findings"] == []


# --- energy_decomposition fragments that name a region -----------------------

def eda(fragments):
    e = lambda v: {"value": v, "units": "hartree"}  # noqa: E731
    return {"scheme": "ziegler-rauk", "fragments": fragments,
            "terms": [{"name": "interaction", "energy": e(-0.01)},
                      {"name": "electrostatic", "energy": e(-0.01)}],
            "sum_rules": [{"total": 0, "parts": [1]}]}


FRAGMENT_REGIONS = [{"name": "A", "role": "fragment", "atoms": [0, 1, 2]},
                    {"name": "B", "role": "fragment", "atoms": [3, 4, 5]}]


@pytest.mark.parametrize("fragments, expected", [
    ([{"label": "a", "atoms": [0, 1, 2], "region": "A"},
      {"label": "b", "atoms": [5, 4, 3], "region": "B"}], []),
    ([{"label": "a", "atoms": [0, 1, 2], "region": "A"},
      {"label": "b", "atoms": [3, 4, 5], "region": "C"}], ["E_REF_UNRESOLVED"]),
    ([{"label": "a", "atoms": [0, 1], "region": "A"},
      {"label": "b", "atoms": [3, 4, 5], "region": "B"}], ["E_MEMBER_MALFORMED"]),
    ([{"label": "a", "atoms": [0, 1, 2]}, {"label": "b", "atoms": [3, 4, 5]}], []),
])
def test_fragment_regions(fragments, expected):
    data = archive([("structure", {"atoms": DIMER, "regions": FRAGMENT_REGIONS}, {})],
                   sections=[("eda", eda(fragments),
                              {"kind": "energy_decomposition", "role": "decomposition"})])
    assert codes(run(data)) == expected
    # Below the references level an unresolved name is not reported.
    semantics = codes(run(data, level=Level.Semantics))
    assert semantics == [c for c in expected if c != "E_REF_UNRESOLVED"]


def test_fragment_region_without_regions_is_unresolved():
    data = archive([("structure", {"atoms": DIMER}, {})],
                   sections=[("eda", eda([{"label": "a", "atoms": [0, 1, 2], "region": "A"},
                                          {"label": "b", "atoms": [3, 4, 5]}]),
                              {"kind": "energy_decomposition", "role": "decomposition"})])
    assert codes(run(data)) == ["E_REF_UNRESOLVED"]
