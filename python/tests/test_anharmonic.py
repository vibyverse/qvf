"""Anharmonic vibrational data (spec § 5.4, § 5.5, vibyverse/qvf#45): the
``anharmonic`` block of a ``vibrations`` ``metadata`` payload, a spectrum
peak's ``assignment.modes``, and the rules their definitions cannot express.
The values are synthetic."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from qvf import validate_qvf
from qvf import _anharmonic
from qvf.writer import QvfWriter

WATER = [{"symbol": "O", "position": [0.0, 0.0, 0.1173]},
         {"symbol": "H", "position": [0.0, 0.7572, -0.4692]},
         {"symbol": "H", "position": [0.0, -0.7572, -0.4692]}]
DISP = np.full((3, 3, 3), 0.1)
META = {"frequencies": [1648.0, 3832.0, 3943.0],
        "anharmonic": {
            "method": "vpt2",
            "fundamentals": [1591.6, 3655.9, 3755.8],
            "fundamental_ir_intensities": [69.5, 3.1, None],
            "constants": [[-16.8, -17.0, -19.2],
                          [-17.0, -42.6, -165.0],
                          [-19.2, -165.0, -46.4]],
            "zpve": {"value": 4614.4, "units": "cm-1"},
            "bands": [{"modes": [{"mode_index": 0, "quanta": 2}],
                       "wavenumber_cm": 3149.6, "label": "2ν1"},
                      {"modes": [{"mode_index": 0, "quanta": 1},
                                 {"mode_index": 2, "quanta": 1}],
                       "wavenumber_cm": 5328.2,
                       "ir_intensity_km_mol": 4.1}],
            "resonances": [{"type": "fermi", "modes": [1, 0]}],
            "thresholds_cm": {"FermiThreshold": 200.0}}}


def _archive(tmp_path, meta, peaks=None):
    w = QvfWriter("test", "1.0", auto_metadata=False)
    w.add_structure(WATER)
    w.add_vibrations(meta, DISP)
    if peaks is not None:
        w.add_spectrum("spectra.ir", frequencies=[1591.6, 3149.6],
                       intensities=[69.5, 0.9], peaks=peaks)
    path = tmp_path / "a.qvf"
    w.write(str(path))
    return path


def test_valid_block_and_peaks(tmp_path):
    peaks = [{"x": 1591.6, "assignment": {"mode_index": 0}},
             {"x": 3149.6, "assignment": {"modes": [{"mode_index": 0,
                                                     "quanta": 2}]}}]
    report = validate_qvf(str(_archive(tmp_path, META, peaks)))
    assert report["ok"], report["findings"]


def test_imaginary_mode_with_null_fundamental(tmp_path):
    meta = copy.deepcopy(META)
    meta["frequencies"][0] = -412.0
    meta["anharmonic"]["fundamentals"][0] = None
    report = validate_qvf(str(_archive(tmp_path, meta)))
    assert report["ok"], report["findings"]


@pytest.mark.parametrize("edit, needle", [
    (lambda b: b["fundamentals"].pop(), "has 2 entries"),
    (lambda b: b["constants"][2].__setitem__(1, -150.0), "not symmetric"),
    (lambda b: b["constants"][1].__setitem__(2, None), "not symmetric"),
    (lambda b: b.update(constants=[[1.0]]), "square"),
    (lambda b: b["bands"][0]["modes"][0].update(quanta=1), "quantum in all"),
    (lambda b: b["bands"][1]["modes"][1].update(mode_index=0), "more than once"),
    (lambda b: b["bands"][1]["modes"][1].update(mode_index=7), "names mode 7"),
    (lambda b: b["resonances"][0].update(modes=[1, 4]), "names mode 4"),
])
def test_rules(edit, needle):
    meta = copy.deepcopy(META)
    edit(meta["anharmonic"])
    errors = _anharmonic.anharmonic_errors("v", meta, 3)
    assert any(needle in e for e in errors), errors
    with pytest.raises(ValueError, match="spec § 5.5"):
        QvfWriter("t", "1").add_vibrations(meta, DISP)


def test_symmetry_tolerance_is_relative():
    meta = copy.deepcopy(META)
    meta["anharmonic"]["constants"][2][1] = -165.0 * (1 + 5e-7)
    assert _anharmonic.anharmonic_errors("v", meta, 3) == []


def test_unknown_mode_count_skips_count_rules():
    meta = copy.deepcopy(META)
    meta["anharmonic"]["fundamentals"].append(1.0)
    assert _anharmonic.anharmonic_errors("v", meta, None) == []


def test_imaginary_fundamental_refused():
    meta = copy.deepcopy(META)
    meta["frequencies"][0] = -412.0
    assert any("imaginary" in e
               for e in _anharmonic.anharmonic_errors("v", meta, 3))


def test_peak_rules():
    w = QvfWriter("t", "1")
    with pytest.raises(ValueError, match="more than once"):
        w.add_spectrum("spectra.ir", frequencies=[1.0], intensities=[1.0],
                       peaks=[{"x": 1.0, "assignment": {"modes": [
                           {"mode_index": 1, "quanta": 1},
                           {"mode_index": 1, "quanta": 1}]}}])
    with pytest.raises(ValueError, match="both"):
        w.add_spectrum("spectra.ir", frequencies=[1.0], intensities=[1.0],
                       peaks=[{"x": 1.0, "assignment": {
                           "mode_index": 1,
                           "modes": [{"mode_index": 1, "quanta": 2}]}}])

