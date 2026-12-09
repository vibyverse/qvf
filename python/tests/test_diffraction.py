"""Powder diffraction (spec § 5.17, vibyverse/qvf#38): the reference writer's
builders ``add_powder_pattern`` and ``add_reflections``, the strict payloads
of ``diffraction.powder`` and ``diffraction.reflections``, and the two length
rules their definitions cannot express."""
from __future__ import annotations

import hashlib
import json
import zipfile

import pytest

from qvf import validate_qvf
from qvf import _diffraction
from qvf._kinds import KINDS, PAYLOAD_DEFS, UNITS
from qvf.writer import QvfWriter

A = 4.0495
AL = [{"symbol": "Al", "position": [A * x, A * y, A * z]}
      for x, y, z in ((0, 0, 0), (0, .5, .5), (.5, 0, .5), (.5, .5, 0))]
CU = {"type": "xray", "label": "Cu Kα",
      "lines": [{"wavelength_angstrom": 1.5406, "label": "Kα1"},
                {"wavelength_angstrom": 1.5444, "relative_intensity": 0.5}]}
X, Y = [38.4, 38.5, 38.6], [120.0, 960.0, 150.0]
SOURCE = {"doi": "10.5555/example.1", "locator": "Figure 2a"}
ROWS = [
    {"hkl": [1, 1, 1], "d_angstrom": 2.33798, "two_theta_deg": [38.4735, 38.5722],
     "multiplicity": 8, "f_squared": 2704.0, "lp_factor": 15.737, "intensity": 340428.0},
    {"hkl": [5, 1, 1], "d_angstrom": 0.779327, "two_theta_deg": [162.5421, None],
     "multiplicity": 24, "group": 0},
    {"hkl": [3, 3, 3], "d_angstrom": 0.779327, "two_theta_deg": [162.5421, None],
     "multiplicity": 8, "group": 0},
    {"hkl": [1, 0, 0], "d_angstrom": 4.0495, "two_theta_deg": [21.9314, 21.9861],
     "multiplicity": 6, "f_squared": 0.0, "extinct": True},
]
PRIMITIVE = [[0.0, 0.5, 0.5], [0.5, 0.0, 0.5], [0.5, 0.5, 0.0]]


def _writer() -> QvfWriter:
    w = QvfWriter("test", "1.0", auto_metadata=False)
    w.add_structure(AL, pbc=[True, True, True],
                    lattice_vectors=[[A, 0, 0], [0, A, 0], [0, 0, A]])
    return w


def _measured(w: QvfWriter, **kwargs) -> str:
    args = dict(origin="measured", axis="two_theta", radiation=CU,
                intensity="counts", source=SOURCE)
    args.update(kwargs)
    return w.add_powder_pattern(X, Y, **args)


def _codes(path) -> set[str]:
    return {f["code"] for f in validate_qvf(str(path))["findings"]}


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
    assert "diffraction.powder" in KINDS
    assert "diffraction.reflections" in KINDS
    assert (PAYLOAD_DEFS[("diffraction.powder", "pattern")]
            == "DiffractionPowderPayload")
    assert (PAYLOAD_DEFS[("diffraction.reflections", "reflections")]
            == "DiffractionReflectionsPayload")
    # The units the axis quantities fix are names of the vocabulary (§ 4.3).
    assert set(_diffraction.AXIS_UNITS) == {"two_theta", "q", "d"}
    assert set(_diffraction.AXIS_UNITS.values()) <= set(UNITS)


def test_measured_and_calculated_round_trip(tmp_path):
    w = _writer()
    _measured(w, uncertainties=[11.0, 31.0, 12.2], processing="raw",
              temperature_k=295.0, structure_ref="structure",
              label="measured", section_id="measured")
    calculation = {
        "theory": "kinematic",
        "scattering_factors": {"source": "Waasmaier & Kirfel (1995)",
                               "doi": "10.1107/S0108767394013292",
                               "charge_state": "neutral"},
        "anomalous_dispersion": "none", "displacement": "recorded",
        "occupancy": "recorded", "lorentz_polarization": "applied",
        "profile": {"function": "pseudo_voigt", "eta": 0.5,
                    "caglioti": {"u": 0.01, "v": -0.005, "w": 0.005}},
        "corrections": {"absorption": "none", "preferred_orientation": "none",
                        "extinction": "none"}}
    w.add_powder_pattern(
        [2.59, 2.60, 2.61], [3.0, 100.0, 4.0], origin="calculated", axis="q",
        radiation=CU, intensity={"convention": "normalized",
                                 "normalization": "maximum",
                                 "normalization_value": 100.0},
        calculation=calculation, structure_ref="structure",
        section_id="calculated")
    w.add_reflections(ROWS, structure_ref="structure", radiation=CU,
                      calculation={"displacement": "overall",
                                   "b_overall_angstrom2": 0.8},
                      d_min_angstrom=0.77, d_max_angstrom=5.0,
                      section_id="table")
    path = tmp_path / "d.qvf"
    w.write(str(path))
    report = validate_qvf(str(path))
    assert report["ok"] and not report["findings"], report["findings"]
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("manifest.json"))
        measured = json.loads(z.read("measured/pattern.json"))
        calculated = json.loads(z.read("calculated/pattern.json"))
        table = json.loads(z.read("table/reflections.json"))
    by_id = {s["id"]: s for s in manifest["sections"]}
    assert by_id["measured"]["kind"] == "diffraction.powder"
    assert by_id["table"]["structure_ref"] == "structure"
    assert measured["origin"] == "measured"
    assert measured["axis"] == {"quantity": "two_theta"}
    assert measured["intensity"] == {"convention": "counts"}
    assert measured["processing"] == {"state": "raw"}
    assert measured["radiation"]["lines"][1]["relative_intensity"] == 0.5
    assert measured["uncertainties"] == [11.0, 31.0, 12.2]
    assert measured["source"] == SOURCE and "calculation" not in measured
    assert calculated["calculation"] == calculation
    assert table["basis"] == {"cell": "structure"}
    assert table["reflections"][1]["two_theta_deg"] == [162.5421, None]
    assert table["reflections"][1]["group"] == table["reflections"][2]["group"]
    assert table["reflections"][3]["extinct"] is True


def test_neutron_against_d_and_transformed_basis(tmp_path):
    w = _writer()
    w.add_powder_pattern([1.0, 1.5, 2.0], [1.0, 2.0, 3.0], origin="calculated",
                         axis="d", radiation={"type": "neutron"},
                         intensity="arbitrary")
    w.add_reflections(
        [{"hkl": [1, 1, 0], "d_angstrom": 2.02475, "multiplicity": 6}],
        structure_ref="structure", radiation={"type": "neutron"},
        basis={"cell": "transformed", "transformation": PRIMITIVE,
               "label": "primitive"})
    path = tmp_path / "n.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]
    with zipfile.ZipFile(path) as z:
        table = json.loads(z.read("diffraction_reflections/reflections.json"))
    assert table["basis"]["transformation"] == PRIMITIVE


@pytest.mark.parametrize("kwargs, message", [
    ({"origin": "simulated"}, "measured' or 'calculated"),
    ({"radiation": {"type": "xray"}}, "two_theta axis needs"),
    ({"radiation": {"type": "gamma"}}, "not one of"),
    ({"radiation": {"type": "xray", "wavelength": 1.54}}, "unknown keys"),
    ({"radiation": {"type": "xray", "lines": []}}, "non-empty"),
    ({"radiation": {"type": "xray",
                    "lines": [{"wavelength_angstrom": 0.0}]}}, "positive"),
    ({"axis": "theta"}, "not one of"),
    ({"axis": {"quantity": "q", "zero_shift_deg": 0.1}}, "two_theta axis"),
    ({"intensity": "cps"}, "not one of"),
    ({"intensity": "normalized"}, "names its normalization"),
    ({"intensity": {"convention": "counts", "normalization": "area"}},
     "'normalized' convention only"),
    ({"source": None}, "needs its source"),
    ({"source": {"locator": "Figure 2a"}}, "at least one of"),
    ({"source": {"doi": "https://doi.org/10.5555/x"}}, "resolver prefix"),
    ({"source": {"description": "x", "measured_on": "1 Dec 2026"}},
     "YYYY-MM-DD"),
    ({"calculation": {"theory": "kinematic"}}, "carries no calculation"),
    ({"processing": "processed"}, "lists its steps"),
    ({"processing": {"state": "raw", "steps": [{"type": "scaling"}]}},
     "lists its steps"),
    ({"processing": {"state": "processed", "steps": [{"type": "magic"}]}},
     "not one of"),
    ({"processing": "raw",
      "intensity": {"convention": "counts", "background_subtracted": True}},
     "raw values"),
    ({"uncertainties": [1.0, 2.0]}, "same length"),
    ({"uncertainties": [1.0, -2.0, 1.0]}, ">= 0"),
    ({"temperature_k": 0.0}, "positive"),
    ({"structure_ref": "crystal"}, "must name an existing"),
])
def test_powder_builder_refuses(kwargs, message):
    with pytest.raises(ValueError, match=message):
        _measured(_writer(), **kwargs)


def test_powder_builder_refuses_series():
    w = _writer()
    with pytest.raises(ValueError, match="same length"):
        w.add_powder_pattern(X, Y[:2], origin="calculated", axis="two_theta",
                             radiation=CU, intensity="arbitrary")
    with pytest.raises(ValueError, match="non-empty"):
        w.add_powder_pattern([], [], origin="calculated", axis="two_theta",
                             radiation=CU, intensity="arbitrary")
    for calculation, message in (
            ({"displacement": "overall"}, "b_overall_angstrom2"),
            ({"b_overall_angstrom2": 0.5}, "b_overall_angstrom2"),
            ({"profile": {"eta": 0.5}}, "needs function"),
            ({"profile": {"function": "pseudo_voigt", "eta": 1.5}}, "at most 1"),
            ({"profile": {"function": "gaussian", "fwhm_deg": 0.1,
                          "caglioti": {"u": 0, "v": 0, "w": 0.01}}}, "not both"),
            ({"profile": {"function": "gaussian",
                          "caglioti": {"u": 0, "v": 0}}}, "needs w"),
            ({"scattering_factors": {"charge_state": "neutral"}}, "needs source"),
            ({"corrections": {"absorption": "yes"}}, "not one of"),
            ({"temperature": 300}, "unknown keys")):
        with pytest.raises(ValueError, match=message):
            w.add_powder_pattern(X, Y, origin="calculated", axis="two_theta",
                                 radiation=CU, intensity="arbitrary",
                                 calculation=calculation)


@pytest.mark.parametrize("rows, kwargs, message", [
    ([], {}, "non-empty"),
    ([{"d_angstrom": 2.3}], {}, "needs hkl"),
    ([{"hkl": [1, 1, 1]}], {}, "needs d_angstrom"),
    ([{"hkl": [1, 1], "d_angstrom": 2.3}], {}, "three integers"),
    ([{"hkl": [0.5, 1, 1], "d_angstrom": 2.3}], {}, "three integers"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 0.0}], {}, "positive"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "two_theta": 38.4}], {},
     "unknown keys"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "two_theta_deg": [38.4]}], {},
     "one angle per line"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "two_theta_deg": [38.4, 190.0]}],
     {}, "at most 180"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "multiplicity": 0}], {}, ">= 1"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "group": -1}], {}, ">= 0"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "extinct": "yes"}], {}, "boolean"),
    ([{"hkl": [1, 1, 1], "d_angstrom": 2.3, "equivalents": [[1, 1]]}], {},
     "three integers"),
    (ROWS, {"structure_ref": "crystal"}, "must name an existing"),
    (ROWS, {"basis": "transformed"}, "gives its transformation"),
    (ROWS, {"basis": {"cell": "structure", "transformation": PRIMITIVE}},
     "gives its transformation"),
    (ROWS, {"basis": {"cell": "transformed",
                      "transformation": [[1, 0, 0], [0, 1, 0], [1, 1, 0]]}},
     "invertible"),
    (ROWS, {"basis": "conventional"}, "not one of"),
    (ROWS, {"d_min_angstrom": -1.0}, "positive"),
])
def test_reflections_builder_refuses(rows, kwargs, message):
    args = dict(structure_ref="structure", radiation=CU)
    args.update(kwargs)
    with pytest.raises(ValueError, match=message):
        _writer().add_reflections(rows, **args)


def test_reflections_need_a_structure():
    w = QvfWriter("test", "1.0", auto_metadata=False)
    with pytest.raises(ValueError, match="must name an existing"):
        w.add_reflections(ROWS, structure_ref="structure", radiation=CU)
    with pytest.raises(TypeError):
        _writer().add_reflections(ROWS, radiation=CU)   # structure_ref is required


@pytest.mark.parametrize("edit", [
    lambda p: p.pop("origin"),
    lambda p: p.pop("radiation"),
    lambda p: p.pop("axis"),
    lambda p: p.pop("intensity"),
    lambda p: p["radiation"].pop("lines"),           # 2θ without the wavelength
    lambda p: p["axis"].__setitem__("quantity", "theta"),
    lambda p: p["intensity"].__setitem__("convention", "cps"),
    lambda p: p["intensity"].__setitem__("convention", "normalized"),
    lambda p: p.pop("source"),                       # measured without source
    lambda p: p.__setitem__("source", {"sample": "Al"}),
    lambda p: p.__setitem__("calculation", {"theory": "kinematic"}),
    lambda p: p.__setitem__("processing", {"state": "processed"}),
    lambda p: p.__setitem__("units", {"x": "degree"}),
    lambda p: p["radiation"]["lines"][0].__setitem__("wavelength", 1.54),
])
def test_powder_payload_is_strict(tmp_path, edit):
    w = _writer()
    _measured(w)
    good, bad = tmp_path / "good.qvf", tmp_path / "bad.qvf"
    w.write(str(good))
    assert validate_qvf(str(good))["ok"]
    _rewrite(good, bad, "diffraction_powder", "pattern", edit)
    assert _codes(bad) == {"E_PAYLOAD_SCHEMA"}


@pytest.mark.parametrize("edit", [
    lambda p: p.pop("basis"),
    lambda p: p.pop("radiation"),
    lambda p: p.__setitem__("reflections", []),
    lambda p: p["basis"].__setitem__("cell", "transformed"),
    lambda p: p["basis"].__setitem__("transformation", PRIMITIVE),
    lambda p: p["reflections"][0].__setitem__("hkl", [1, 1]),
    lambda p: p["reflections"][0].__setitem__("hkl", [1, 1, 1.5]),
    lambda p: p["reflections"][0].pop("d_angstrom"),
    lambda p: p["reflections"][0].__setitem__("fsq", 1.0),
    lambda p: p["reflections"][0].__setitem__("group", "a"),
])
def test_reflections_payload_is_strict(tmp_path, edit):
    w = _writer()
    w.add_reflections(ROWS, structure_ref="structure", radiation=CU)
    good, bad = tmp_path / "good.qvf", tmp_path / "bad.qvf"
    w.write(str(good))
    assert validate_qvf(str(good))["ok"]
    _rewrite(good, bad, "diffraction_reflections", "reflections", edit)
    assert _codes(bad) == {"E_PAYLOAD_SCHEMA"}


def test_x_keys_allowed(tmp_path):
    w = _writer()
    _measured(w, radiation=dict(CU, x_anode="Cu"),
              source=dict(SOURCE, x_scan_id="demo"))
    w.add_reflections([dict(ROWS[0], x_fwhm_deg=0.1)],
                      structure_ref="structure", radiation=CU)
    path = tmp_path / "x.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]


def test_length_rules(tmp_path):
    w = _writer()
    _measured(w, uncertainties=[1.0, 2.0, 3.0])
    w.add_reflections(ROWS, structure_ref="structure", radiation=CU)
    good = tmp_path / "good.qvf"
    w.write(str(good))
    for name, sid, role, edit, text in (
            ("y", "diffraction_powder", "pattern",
             lambda p: p["intensities"].pop(), "intensities has 2 entries"),
            ("u", "diffraction_powder", "pattern",
             lambda p: p["uncertainties"].append(4.0),
             "uncertainties has 4 entries"),
            ("a", "diffraction_reflections", "reflections",
             lambda p: p["reflections"][0]["two_theta_deg"].pop(),
             "one angle per line"),
            ("n", "diffraction_reflections", "reflections",
             lambda p: p["radiation"].pop("lines"), "radiation.lines has 0")):
        bad = tmp_path / f"{name}.qvf"
        _rewrite(good, bad, sid, role, edit)
        findings = validate_qvf(str(bad))["findings"]
        assert {f["code"] for f in findings} == {"E_PAYLOAD_SCHEMA"}
        assert any(text in f["message"] for f in findings), findings
    # The rules are semantic: they hold without the schema check too.
    assert _diffraction.payload_errors(
        "diffraction.powder", "s", {"x": [1, 2], "intensities": [1]})
    assert not _diffraction.payload_errors(
        "diffraction.reflections", "s",
        {"radiation": {"type": "neutron"},
         "reflections": [{"hkl": [1, 1, 1], "d_angstrom": 2.3}]})


def test_reflections_structure_ref_is_checked(tmp_path):
    w = _writer()
    w.add_reflections(ROWS, structure_ref="structure", radiation=CU)
    good = tmp_path / "good.qvf"
    w.write(str(good))
    missing, dangling = tmp_path / "missing.qvf", tmp_path / "dangling.qvf"
    _rewrite(good, missing, "diffraction_reflections", "reflections",
             section_edit=lambda s: s.pop("structure_ref"))
    assert _codes(missing) == {"E_SCHEMA"}
    _rewrite(good, dangling, "diffraction_reflections", "reflections",
             section_edit=lambda s: s.__setitem__("structure_ref", "crystal"))
    assert _codes(dangling) == {"E_REF_UNRESOLVED"}
