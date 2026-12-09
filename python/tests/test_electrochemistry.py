"""Electrochemistry (spec § 5.19, vibyverse/qvf#33): the reference writer's
builders ``add_electrochemical_series`` and ``add_impedance_spectrum``, the
strict payloads of ``electrochemistry.series`` and
``electrochemistry.impedance``, and the length rule their definitions cannot
express. The values are synthetic."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import zipfile

import pytest

from qvf import validate_qvf
from qvf import _electrochemistry as ec
from qvf._kinds import KINDS, PAYLOAD_DEFS, UNITS
from qvf.writer import QvfWriter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SOURCE = {"description": "synthetic test data"}
E = [0.2, 0.6, 1.0, 0.6, 0.2]
J = [1.0e-6, 5.7e-6, 1.0e-6, -5.7e-6, -1.0e-6]
DENSITY = {"quantity": "current_density", "sign_convention": "anodic_positive",
           "normalization": {"basis": "geometric_area", "area_cm2": 0.0707}}
F, ZR, ZI = [1000.0, 100.0, 10.0], [10.5, 40.0, 105.0], [8.0, 45.0, 20.0]
NYQUIST = {"quantity": "impedance", "imaginary_convention": "minus_im_z"}
CIRCUIT = {"model": "equivalent_circuit", "origin": "reported",
           "circuit": "R(CR)",
           "expression": "Z = R_s + R_ct / (1 + j w R_ct C_dl)",
           "parameters": [{"name": "R_ct", "value": 100.0, "unit": "ohm",
                           "uncertainty": 1.5},
                          {"name": "C_dl", "value": 2.0e-5, "unit": "F",
                           "fixed": True}],
           "range": {"min": 10.0, "max": None}}


def _writer() -> QvfWriter:
    w = QvfWriter("test", "1.0", auto_metadata=False)
    w.add_structure([{"symbol": "O", "position": [0.0, 0.0, 0.0]}])
    return w


def _cv(w: QvfWriter, x=E, y=J, **kwargs) -> str:
    args = dict(origin="measured", technique="cyclic_voltammetry",
                axis="potential", value=DENSITY, reference="rhe",
                conditions={"ph": 7.0, "temperature_k": None},
                settings={"scan_rate_v_per_s": 0.05}, processing="raw",
                source=SOURCE)
    args.update(kwargs)
    return w.add_electrochemical_series(x, y, **args)


def _eis(w: QvfWriter, f=F, zr=ZR, zi=ZI, **kwargs) -> str:
    args = dict(origin="measured", impedance=NYQUIST,
                perturbation={"mode": "potentiostatic", "amplitude_v": None},
                processing="raw", source=SOURCE)
    args.update(kwargs)
    return w.add_impedance_spectrum(f, zr, zi, **args)


def _both(tmp_path):
    w = _writer()
    _cv(w)
    _eis(w, fits=[CIRCUIT])
    path = tmp_path / "good.qvf"
    w.write(str(path))
    return path


def _payload(path, sid, role):
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        sec = next(s for s in manifest["sections"] if s["id"] == sid)
        return sec, json.loads(zf.read(sec["members"][role]["path"]))


def _rewrite(src, dst, sid, role, edit):
    """Copy ``src`` to ``dst`` with the payload of one member edited."""
    with zipfile.ZipFile(src) as zin:
        manifest = json.loads(zin.read("manifest.json"))
        sec = next(s for s in manifest["sections"] if s["id"] == sid)
        member = sec["members"][role]
        payload = json.loads(zin.read(member["path"]))
        edit(payload)
        data = json.dumps(payload).encode()
        member["sha256"] = hashlib.sha256(data).hexdigest()
        if "size" in member:
            member["size"] = len(data)
        with zipfile.ZipFile(dst, "w") as zout:
            for info in zin.infolist():
                if info.filename == "manifest.json":
                    continue
                zout.writestr(info.filename, data
                              if info.filename == member["path"]
                              else zin.read(info.filename))
            zout.writestr("manifest.json", json.dumps(manifest))


def test_kinds_and_payload_definitions():
    for kind, role, name in (
            ("electrochemistry.series", "series",
             "ElectrochemistrySeriesPayload"),
            ("electrochemistry.impedance", "impedance",
             "ElectrochemistryImpedancePayload")):
        assert kind in KINDS
        assert PAYLOAD_DEFS[(kind, role)] == name
        assert ec.ROLES[kind] == role
        assert ec.PAYLOAD_DEFS[kind] == name
    # Units are fixed by the quantities and the field names: the vocabulary
    # of § 4.3 gains no name for the volt, the ampere or the ohm.
    assert "hz" in UNITS and "kelvin" in UNITS
    assert not {"volt", "v", "ampere", "ohm"} & set(UNITS)
    defs = ec._defs()
    series, spectrum = (defs[n]["properties"] for n in ec.PAYLOAD_DEFS.values())
    assert set(ec.AXIS_UNITS) == set(
        series["axis"]["properties"]["quantity"]["enum"])
    assert set(ec.VALUE_UNITS) == set(
        series["value"]["properties"]["quantity"]["enum"])
    assert set(ec.IMPEDANCE_UNITS) == set(
        spectrum["impedance"]["properties"]["quantity"]["enum"])


def test_round_trip(tmp_path):
    path = _both(tmp_path)
    report = validate_qvf(str(path))
    assert report["ok"], report["findings"]
    sec, cv = _payload(path, "electrochemistry_series", "series")
    assert sec["kind"] == "electrochemistry.series"
    assert "structure_ref" not in sec
    assert cv["x"] == E and cv["y"] == J
    assert cv["axis"] == {"quantity": "potential"}
    assert cv["value"]["sign_convention"] == "anodic_positive"
    assert cv["reference"] == {"electrode": "rhe"}
    assert cv["processing"] == {"state": "raw"}
    # null says unknown and is kept; a condition that was not given is absent.
    assert cv["conditions"] == {"ph": 7.0, "temperature_k": None}
    assert "uncertainties" not in cv and "calculation" not in cv
    _, z = _payload(path, "electrochemistry_impedance", "impedance")
    assert z["z_imaginary"] == ZI           # stored as declared, not flipped
    assert z["impedance"]["imaginary_convention"] == "minus_im_z"
    assert z["perturbation"]["amplitude_v"] is None
    assert z["fits"][0]["range"] == {"min": 10.0, "max": None}
    assert z["fits"][0]["parameters"][1]["fixed"] is True


def test_calculated_series_and_structure_ref(tmp_path):
    w = _writer()
    w.add_electrochemical_series(
        [3.0, 7.0], [0.9225, 0.6859], origin="calculated", axis="ph",
        value={"quantity": "potential", "potential_kind": "equilibrium"},
        reference={"electrode": "she"},
        calculation={"basis": "first_principles",
                     "potential_reference": {"model": "absolute_potential",
                                             "absolute_potential_v": 4.44}},
        structure_ref="structure", label="E(pH)", section_id="eq")
    # The computational hydrogen electrode needs no absolute potential, and a
    # pH axis satisfies the RHE rule.
    w.add_electrochemical_series(
        [3.0, 7.0], [1.1, 1.1], origin="calculated", axis="ph",
        value={"quantity": "potential", "potential_kind": "equilibrium"},
        reference="rhe",
        calculation={"basis": "first_principles", "potential_reference": {
            "model": "computational_hydrogen_electrode"}},
        section_id="che")
    w.add_impedance_spectrum(
        F, ZR, [-v for v in ZI], origin="calculated",
        impedance={"quantity": "area_specific_impedance",
                   "imaginary_convention": "im_z",
                   "normalization": {"basis": "geometric_area",
                                     "area_cm2": 0.5}},
        calculation={"basis": "model", "method": "R(CR)"}, section_id="model")
    path = tmp_path / "calculated.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]
    sec, eq = _payload(path, "eq", "series")
    assert sec["structure_ref"] == "structure" and sec["label"] == "E(pH)"
    assert eq["calculation"]["potential_reference"]["absolute_potential_v"] == 4.44
    with pytest.raises(ValueError, match="structure_ref"):
        _cv(_writer(), structure_ref="electrode")


@pytest.mark.parametrize("why, kwargs", [
    ("reference electrode", dict(reference=None)),
    ("reversible hydrogen electrode", dict(conditions=None)),
    ("reversible hydrogen electrode", dict(conditions={"ph": None})),
    ("not one of she", dict(reference="nhe")),
    ("named by `label`", dict(reference={"electrode": "other"})),
    ("sign convention", dict(value={k: v for k, v in DENSITY.items()
                                    if k != "sign_convention"})),
    ("anodic_positive", dict(value=dict(DENSITY, sign_convention="iupac"))),
    ("names the area", dict(value={"quantity": "current_density",
                                   "sign_convention": "anodic_positive"})),
    ("names the area", dict(value=dict(DENSITY,
                                       normalization={"basis": "mass"}))),
    ("names its source", dict(source=None)),
    ("names its source", dict(processing=None)),
    ("names its source", dict(technique=None)),
    ("names its source", dict(calculation={"basis": "model"})),
    ("none of the alternatives", dict(source={"locator": "Figure 3b"})),
    ("scan rate", dict(settings=None)),
    ("number or null", dict(settings={"scan_rate_v_per_s": "unknown"})),
    ("greater than 0", dict(settings={"scan_rate_v_per_s": 0.0})),
    ("frequency, amplitude and step",
     dict(technique="square_wave_voltammetry",
          settings={"amplitude_v": 0.025, "step_potential_v": 0.004})),
    ("applied potential", dict(technique="chronoamperometry", axis="time")),
    ("technique_label", dict(technique="other")),
    ("name their steps", dict(processing="processed")),
    ("names its species", dict(axis="concentration")),
    ("not one of potential", dict(axis="frequency")),
    ("which potential it is",
     dict(axis="ph", value={"quantity": "potential"})),
    ("give their definition",
     dict(axis="ph", value={"quantity": "potential",
                            "potential_kind": "onset"})),
    ("unknown keys", dict(conditions={"ph": 7.0, "pH": 7.0})),
    ("needs expression", dict(fits=[{k: v for k, v in CIRCUIT.items()
                                     if k != "expression"}])),
    ("needs range", dict(fits=[{k: v for k, v in CIRCUIT.items()
                                if k != "range"}])),
    ("same length", dict(y=J[:4])),
    ("same length", dict(uncertainties=[1e-8, 1e-8])),
    ("at least 1", dict(x=[], y=[])),
    ("must be finite", dict(y=J[:4] + [float("nan")])),
    ("not JSON data", dict(conditions={"ph": object()})),
])
def test_writer_refuses_invalid_series(why, kwargs):
    with pytest.raises(ValueError, match=re.escape(why)):
        _cv(_writer(), **kwargs)


@pytest.mark.parametrize("why, kwargs", [
    ("needs imaginary_convention", dict(impedance={"quantity": "impedance"})),
    ("im_z, minus_im_z",
     dict(impedance=dict(NYQUIST, imaginary_convention="nyquist"))),
    ("greater than 0", dict(f=[1000.0, 100.0, 0.0])),
    ("greater than 0", dict(f=[1000.0, -100.0, 10.0])),
    ("same length", dict(zr=ZR[:2])),
    ("same length", dict(zi=ZI + [1.0])),
    ("names its source", dict(perturbation=None)),
    ("names its source", dict(source=None)),
    ("amplitude in volts", dict(perturbation={"mode": "potentiostatic"})),
    ("amplitude in ampere",
     dict(perturbation={"mode": "galvanostatic", "amplitude_v": 0.01})),
    ("reference electrode",
     dict(perturbation={"mode": "potentiostatic", "amplitude_v": 0.01,
                        "dc_potential_v": 0.25})),
    ("names its area",
     dict(impedance=dict(NYQUIST, quantity="area_specific_impedance"))),
    ("names its circuit", dict(fits=[{k: v for k, v in CIRCUIT.items()
                                      if k != "circuit"}])),
    ("needs unit", dict(fits=[dict(CIRCUIT, parameters=[
        {"name": "R_ct", "value": 100.0}])])),
    ("unknown keys", dict(impedance=dict(NYQUIST, capacitance=1e-5))),
])
def test_writer_refuses_invalid_spectrum(why, kwargs):
    with pytest.raises(ValueError, match=re.escape(why)):
        _eis(_writer(), **kwargs)


def test_nothing_is_written_when_refused(tmp_path):
    w = _writer()
    with pytest.raises(ValueError):
        _cv(w, reference=None)
    _cv(w)                                   # the id is still free
    path = tmp_path / "after.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]
    with pytest.raises(ValueError):
        _cv(w)                               # now it is taken


def test_length_rules(tmp_path):
    good = _both(tmp_path)
    for name, sid, role, edit, text in (
            ("y", "electrochemistry_series", "series",
             lambda p: p["y"].pop(), "series y has 4 entries but x has 5"),
            ("sigma", "electrochemistry_series", "series",
             lambda p: p.__setitem__("uncertainties", [1e-8]),
             "series uncertainties has 1 entries but x has 5"),
            ("real", "electrochemistry_impedance", "impedance",
             lambda p: p["z_real"].pop(),
             "impedance z_real has 2 entries but frequencies_hz has 3"),
            ("imaginary", "electrochemistry_impedance", "impedance",
             lambda p: p["z_imaginary"].append(1.0),
             "impedance z_imaginary has 4 entries but frequencies_hz has 3")):
        bad = tmp_path / f"{name}.qvf"
        _rewrite(good, bad, sid, role, edit)
        findings = validate_qvf(str(bad))["findings"]
        assert [f["code"] for f in findings] == ["E_PAYLOAD_SCHEMA"]
        assert text in findings[0]["message"], findings
        assert findings[0]["where"].endswith(f"/members/{role}")
    # The rule is semantic: it holds without the schema check too.
    assert ec.payload_errors("electrochemistry.series", "s",
                             {"x": [1, 2], "y": [1]})
    assert not ec.payload_errors("electrochemistry.series", "s",
                                 {"x": [1, 2], "y": [1, 2]})
    assert not ec.payload_errors("electrochemistry.impedance", "s", {})
    assert not ec.payload_errors("structure", "s", {"x": [1], "y": []})


def test_validator_reports_the_definition_rules(tmp_path):
    pytest.importorskip("jsonschema")
    good = _both(tmp_path)
    for name, sid, role, edit in (
            ("reference", "electrochemistry_series", "series",
             lambda p: p.pop("reference")),
            ("ph", "electrochemistry_series", "series",
             lambda p: p["conditions"].__setitem__("ph", None)),
            ("sign", "electrochemistry_series", "series",
             lambda p: p["value"].pop("sign_convention")),
            ("source", "electrochemistry_series", "series",
             lambda p: p.pop("source")),
            ("convention", "electrochemistry_impedance", "impedance",
             lambda p: p["impedance"].pop("imaginary_convention")),
            ("frequency", "electrochemistry_impedance", "impedance",
             lambda p: p["frequencies_hz"].__setitem__(0, 0.0)),
            ("key", "electrochemistry_impedance", "impedance",
             lambda p: p.__setitem__("tafel_slope", 0.118))):
        bad = tmp_path / f"{name}.qvf"
        _rewrite(good, bad, sid, role, edit)
        findings = validate_qvf(str(bad))["findings"]
        assert {f["code"] for f in findings} == {"E_PAYLOAD_SCHEMA"}, name
    # A vendor key is allowed at the root and in every listed object.
    ok = tmp_path / "vendor.qvf"
    _rewrite(good, ok, "electrochemistry_series", "series",
             lambda p: (p.__setitem__("x_lab", {"run": 7}),
                        p["value"].__setitem__("x_note", "first cycle")))
    assert validate_qvf(str(ok))["ok"]


def _corpus_payloads(directory):
    for path in sorted(glob.glob(os.path.join(
            ROOT, "conformance", directory, "electrochemistry_*.qvf"))):
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            for sec in manifest["sections"]:
                role = ec.ROLES.get(sec["kind"])
                if role is not None:
                    yield (os.path.basename(path), sec["kind"],
                           json.loads(zf.read(sec["members"][role]["path"])))


def test_writer_check_agrees_with_the_schema():
    """The writer's own evaluation of the two payload definitions gives the
    verdict of ``jsonschema`` on every corpus payload, valid and invalid."""
    jsonschema = pytest.importorskip("jsonschema")
    with open(os.path.join(ROOT, "spec", "qvf_manifest.schema.json"),
              encoding="utf-8") as fh:
        schema = json.load(fh)
    seen = {"corpus": 0, "negative": 0}
    for directory in seen:
        for name, kind, payload in _corpus_payloads(directory):
            checker = jsonschema.Draft202012Validator(
                {"$ref": f"#/$defs/{ec.PAYLOAD_DEFS[kind]}",
                 "$defs": schema["$defs"]})
            ours = ec.definition_errors(kind, payload)
            assert bool(ours) == (not checker.is_valid(payload)), (name, ours)
            lengths = ec.payload_errors(kind, "s", payload)
            assert bool(ours or lengths) == (directory == "negative"), name
            seen[directory] += 1
    assert seen["corpus"] >= 8 and seen["negative"] >= 80


def test_spec_examples_satisfy_the_definitions():
    with open(os.path.join(ROOT, "spec", "qvf-format-spec.md"),
              encoding="utf-8") as fh:
        text = fh.read()
    section = text[text.index("### 5.19 Electrochemistry"):
                   text.index("## 6. Validation semantics")]
    blocks = re.findall(r"```json\n(.*?)```", section, flags=re.S)
    assert len(blocks) == 2
    series = json.loads(blocks[0])
    assert ec.definition_errors("electrochemistry.series", series) == []
    fits = json.loads("{" + blocks[1] + "}")["fits"]
    w = _writer()
    _eis(w, fits=fits)
    _cv(w, [2.7, 4.5, 6.5, 9.0], series["y"], **{
        k: series[k] for k in ("origin", "technique", "axis", "value",
                               "reference", "conditions", "settings",
                               "processing", "source", "fits")})


def test_definition_check_refuses_unknown_keywords():
    """A schema keyword the writer's evaluation does not implement must not
    pass silently."""
    with pytest.raises(RuntimeError, match="unsupported"):
        ec._errors({"maxItems": 2}, [1, 2, 3], "x")
    assert ec._errors({"type": "integer"}, 2.0, "x") == []
    assert ec._errors({"type": "number"}, True, "x")
    assert ec._errors({"const": 1}, True, "x")
