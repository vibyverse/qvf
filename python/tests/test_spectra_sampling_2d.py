"""Spectrum sampling, line shapes and two-dimensional spectra (spec § 5.4,
vibyverse/qvf#44 and #48): ``sampling``, the ``voigt`` and ``pseudo_voigt``
line shapes and the ``cut`` block of one-dimensional spectra, the unit name
``angstrom2``, the kind ``spectra.2d`` and its builder ``add_spectrum_2d``,
and the rules their definitions cannot express. The values are synthetic."""
from __future__ import annotations

import glob
import json
import math
import os
import struct
import zipfile

import numpy as np
import pytest

from qvf import validate_qvf
from qvf import _spectra
from qvf._kinds import KINDS, PAYLOAD_DEFS, UNITS
from qvf.validate import Level
from qvf.writer import QvfWriter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
X = [706.0, 707.0, 708.0]
Y = [0.0, 1.0, 2.0, 3.0]
GRID = [[0.1, 0.2, 0.1, 0.0], [0.3, 0.9, 0.4, 0.1], [0.1, 0.3, 0.2, 0.0]]


def _writer() -> QvfWriter:
    return QvfWriter("test", "1.0", auto_metadata=False)


def _codes(path) -> list[str]:
    return sorted({f["code"] for f in validate_qvf(str(path))["findings"]})


def _plane(w: QvfWriter, **kwargs) -> str:
    args = dict(y_quantity="energy_transfer", intensity="arbitrary",
                component="total", section_id="plane")
    args.update(kwargs)
    return w.add_spectrum_2d(X, Y, np.array(GRID), **args)


# --- tables -------------------------------------------------------------------

def test_kind_unit_and_payload_tables():
    assert "spectra.2d" in KINDS
    assert PAYLOAD_DEFS[("spectra.2d", "metadata")] == "Spectrum2DPayload"
    assert UNITS.index("angstrom2") == 48  # appended after the 48 released names
    with open(os.path.join(ROOT, "registry.json"), encoding="utf-8") as fh:
        registry = json.load(fh)
    kinds = registry["canonical_kinds"]
    assert kinds.index("spectra.2d") == kinds.index("electrochemistry.impedance") + 1
    promo = next(p for p in registry["promotions"] if p["kind"] == "spectra.2d")
    assert promo["status"] == "provisional"


# --- sampling and line shapes -------------------------------------------------

@pytest.mark.parametrize("values, problem", [
    ([1.0, 2.0, 3.0], False), ([3.0, 2.0, 1.0], False), ([1.0], False),
    ([1.0, 2.0, 2.0], True), ([1.0, 3.0, 2.0], True), ([3.0, 1.0, 2.0], True),
])
def test_monotonic_problem(values, problem):
    assert (_spectra.monotonic_problem(values) is not None) is problem


def test_histogram_spacing_tolerance():
    assert _spectra.spacing_problem([0.0, 1.0, 2.0 + 5e-7]) is None
    assert _spectra.spacing_problem([0.0, 1.0, 2.0 + 5e-6]) is not None
    assert _spectra.spacing_problem([3.0, 2.0, 1.0, 0.0]) is None


def test_curve_histogram_and_lines_round_trip(tmp_path):
    w = _writer()
    w.add_spectrum("spectra.uvvis", payload={
        "frequencies": [400.0, 410.0, 420.0], "intensities": [0.1, 0.9, 0.2],
        "x_units": "nm", "sampling": "curve",
        "broadening": {"type": "voigt", "fwhm_gaussian": 8.0,
                       "fwhm_lorentzian": 4.0, "fwhm": 10.1}},
        section_id="curve", component="total", group="abs")
    w.add_spectrum("spectra.generic", payload={
        "frequencies": [0.016, 0.0, -0.016], "intensities": [1.0, 3.0, 2.0],
        "x_units": "c_per_m2", "y_units": "angstrom2",
        "sampling": "histogram"}, section_id="sigma")
    w.add_spectrum("spectra.ir", payload={
        "frequencies": [3756.0, 1595.0, 3657.0], "intensities": [4.0, 67.0, 4.0],
        "sampling": "lines",
        "broadening": {"type": "pseudo_voigt", "fwhm": 20.0, "eta": 0.4}},
        section_id="sticks")
    path = tmp_path / "s.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    curve = next(s for s in manifest["sections"] if s["id"] == "curve")
    assert curve["component"] == "total" and curve["group"] == "abs"


def test_absent_sampling_keeps_its_meaning(tmp_path):
    """An archive without sampling is valid whatever the order of its
    points: the field is not stated, and no rule applies."""
    w = _writer()
    w.add_spectrum("spectra.uvvis", frequencies=[3.0, 1.0, 2.0, 2.0],
                   intensities=[0.1, 0.2, 0.3, 0.4],
                   broadening={"type": "gaussian", "fwhm": 0.3})
    path = tmp_path / "s.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]


@pytest.mark.parametrize("payload, needle", [
    ({"sampling": "envelope"}, "sampling"),
    ({"sampling": "curve", "frequencies": [1.0], "intensities": [1.0]},
     "two points"),
    ({"sampling": "curve", "frequencies": [1.0, 3.0, 2.0]}, "monotonic"),
    ({"sampling": "histogram", "frequencies": [1.0, 2.0, 4.0]}, "one width"),
    ({"broadening": {"type": "voigt", "fwhm_gaussian": 1.0}}, "voigt"),
    ({"broadening": {"type": "pseudo_voigt", "fwhm": 1.0}}, "eta"),
    ({"broadening": {"type": "gaussian", "fwhm": 1.0, "eta": 0.5}}, "eta"),
    ({"broadening": {"type": "lorentzian", "fwhm_lorentzian": 1.0}},
     "voigt broadening only"),
    ({"broadening": {"type": "pseudo_voigt", "fwhm": 1.0, "eta": 2.0}},
     "eta"),
    ({"cut": {"plane_ref": "nowhere", "fixed_axis": "x", "type": "slice",
              "at_ev": 1.0}}, "spectra.2d"),
    ({"cut": {"plane_ref": "plane", "fixed_axis": "x", "type": "slice"}},
     "at_ev"),
])
def test_writer_refuses(payload, needle):
    w = _writer()
    _plane(w)
    body = {"frequencies": [1.0, 2.0, 3.0], "intensities": [0.0, 1.0, 0.0]}
    body.update(payload)
    with pytest.raises(ValueError, match=needle):
        w.add_spectrum("spectra.generic", payload=body)


def _payload_archive(tmp_path, payload: dict, kind="spectra.uvvis") -> str:
    """An archive with one 1-D spectrum, written without the writer's checks."""
    data = json.dumps(payload).encode()
    manifest = {"qvf_version": 1,
                "source": {"program": "t", "version": "1", "calculation": "c"},
                "sections": [{"id": "s", "kind": kind, "members": {"spectrum": {
                    "path": "s.json", "format": "json",
                    "sha256": __import__("hashlib").sha256(data).hexdigest()}}}]}
    path = tmp_path / "a.qvf"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("s.json", data)
        zf.writestr("manifest.json", json.dumps(manifest))
    return str(path)


@pytest.mark.parametrize("freqs, sampling, ok", [
    ([1.0, 2.0, 3.0], "curve", True),
    ([3.0, 2.0, 1.0], "histogram", True),
    ([1.0, 2.0, 2.0], "curve", False),
    ([1.0, 2.0, 4.0], "histogram", False),
    ([1.0, 3.0, 2.0], "lines", True),
])
def test_validator_sampling_rules_without_schema_engine(tmp_path, freqs,
                                                         sampling, ok,
                                                         monkeypatch):
    """The order and spacing rules run with or without jsonschema."""
    import qvf.validate as v
    monkeypatch.setattr(v, "_load_payload_validator", lambda defname: None)
    monkeypatch.setattr(v, "_load_schema_validator", lambda: None)
    path = _payload_archive(tmp_path, {"frequencies": freqs,
                                       "intensities": [0.0] * len(freqs),
                                       "sampling": sampling})
    codes = [c for c in _codes(path) if c.startswith("E_")]
    assert (codes == []) is ok, codes
    if not ok:
        assert codes == ["E_PAYLOAD_SCHEMA"]


# --- spectra.2d -----------------------------------------------------------------

def test_plane_round_trip(tmp_path):
    w = _writer()
    _plane(w, x_broadening={"type": "lorentzian", "fwhm": 0.4},
           y_broadening={"type": "voigt", "fwhm_gaussian": 0.3,
                         "fwhm_lorentzian": 0.2},
           x_shift_ev=-2.5, technique="rixs", group="rixs",
           xray={"edge": "L3", "element": "Fe"})
    w.add_spectrum("spectra.generic", payload={
        "frequencies": Y, "intensities": GRID[1], "x_units": "ev",
        "sampling": "curve",
        "cut": {"plane_ref": "plane", "fixed_axis": "x", "type": "slice",
                "at_ev": 707.0}}, section_id="cut", group="rixs")
    path = tmp_path / "p.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        plane = manifest["sections"][0]
        assert plane["kind"] == "spectra.2d" and plane["component"] == "total"
        assert plane["members"]["intensities"]["shape"] == [3, 4]
        meta = json.loads(zf.read(plane["members"]["metadata"]["path"]))
        raw = zf.read(plane["members"]["intensities"]["path"])
    assert meta["y_axis"]["quantity"] == "energy_transfer"
    assert meta["x_axis"]["energy_shift_ev"] == -2.5
    values = struct.unpack("<12d", raw)
    assert values[1 * 4 + 1] == 0.9            # row-major over (x, y)


@pytest.mark.parametrize("kwargs, needle", [
    ({"y_quantity": "incident_energy"}, "y_quantity"),
    ({"intensity": "counts"}, "intensity"),
    ({"component": "resonant"}, "component"),
    ({"technique": "2dir"}, "technique"),
    ({"x_broadening": {"type": "voigt", "fwhm": 0.3}}, "voigt"),
    ({"y_broadening": {"type": "gaussian", "fwhm": 0.3, "units": "ev"}},
     "unknown keys"),
    ({"xray": {"edge": "L3", "intensity": "arbitrary"}}, "intensity"),
    ({"states_ref": "nowhere"}, "excited_states"),
])
def test_add_spectrum_2d_refuses(kwargs, needle):
    with pytest.raises(ValueError, match=needle):
        _plane(_writer(), **kwargs)


@pytest.mark.parametrize("x, y, grid, needle", [
    ([706.0, 708.0, 707.0], Y, GRID, "monotonic"),
    (X, [0.0, 1.0, math.nan, 3.0], GRID, "finite"),
    (X, Y, [row[:3] for row in GRID], "shape"),
])
def test_add_spectrum_2d_refuses_grids(x, y, grid, needle):
    with pytest.raises(ValueError, match=needle):
        _writer().add_spectrum_2d(x, y, np.array(grid),
                                  y_quantity="emission_energy",
                                  intensity="normalized")


def test_plane_errors_helper():
    members = {"x": {"shape": [3]}, "y": {"shape": [4]},
               "intensities": {"shape": [4, 3]}}
    errors = _spectra.plane_errors("p", members, {"x": [1.0, 2.0, 3.0],
                                                  "y": [1.0, 1.0, 2.0, 3.0]})
    assert [role for role, _ in errors] == ["intensities", "y"]


def test_plane_rules_by_level():
    """The shape and axis rules are semantic; the references wait for the
    references level."""
    neg = os.path.join(ROOT, "conformance", "negative")
    shape = os.path.join(neg, "spectra_2d_intensities_shape_mismatch.qvf")
    ref = os.path.join(neg, "spectra_2d_states_ref_unresolved.qvf")
    assert validate_qvf(shape, level=Level.Payloads)["ok"]
    assert not validate_qvf(shape, level=Level.Semantics)["ok"]
    assert validate_qvf(ref, level=Level.Semantics)["ok"]
    assert not validate_qvf(ref, level=Level.References)["ok"]


# --- the corpus -----------------------------------------------------------------

def test_corpus_archives_validate():
    names = ["spectrum_sampling_vibronic", "spectrum_sigma_profile",
             "spectra_2d_rixs_planes", "spectra_2d_emission_axis"]
    for name in names:
        path = os.path.join(ROOT, "conformance", "corpus", f"{name}.qvf")
        report = validate_qvf(path)
        assert report["ok"], (name, report["findings"])
        assert not report["warnings"], name


def test_negative_archives_report_their_codes():
    pattern = os.path.join(ROOT, "conformance", "negative", "spectr*.qvf")
    paths = [p for p in sorted(glob.glob(pattern))
             if os.path.basename(p).startswith(("spectrum_", "spectra_2d_"))]
    assert len(paths) >= 46
    for path in paths:
        with open(path[:-4] + ".expected.json", encoding="utf-8") as fh:
            want = sorted({e["code"] for e in json.load(fh)["expect"]})
        assert _codes(path) == want, os.path.basename(path)
