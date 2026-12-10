"""Magnetic properties (spec § 5.13, vibyverse/qvf#47): the reference
writer's ``add_magnetic_properties``, the strict ``properties.magnetic``
payload, the unit name ``e2_bohr2_per_me`` and the rules the payload
definition cannot express. The values are synthetic."""
from __future__ import annotations

import math

import pytest

from qvf import validate_qvf
from qvf._kinds import KINDS, PAYLOAD_DEFS, UNITS
from qvf.validate import _magnetizability_errors
from qvf.writer import QvfWriter

WATER = [{"symbol": "O", "position": [0.0, 0.0, 0.1173]},
         {"symbol": "H", "position": [0.0, 0.7572, -0.4692]},
         {"symbol": "H", "position": [0.0, -0.7572, -0.4692]}]
EXPLICIT = [[-3.012, 0.0, 0.0], [0.0, -2.841, 0.0], [0.0, 0.0, -2.953]]
RESPONSE = [[0.681, 0.0, 0.0], [0.0, 0.437, 0.0], [0.0, 0.0, 0.562]]
TOTAL = [[EXPLICIT[i][j] + RESPONSE[i][j] for j in range(3)] for i in range(3)]


def _writer() -> QvfWriter:
    w = QvfWriter("test", "1.0", auto_metadata=False)
    w.add_structure(WATER)
    return w


def test_kind_and_unit_are_registered():
    assert "properties.magnetic" in KINDS
    assert PAYLOAD_DEFS[("properties.magnetic", "properties")] == \
        "MagneticPropertiesPayload"
    assert UNITS[-1] == "e2_bohr2_per_me"


def test_unit_value_is_the_codata_2018_combination():
    e, a0, me = 1.602176634e-19, 5.29177210903e-11, 9.1093837015e-31
    assert math.isclose(e * e * a0 * a0 / me, 7.8910366008e-29, rel_tol=1e-10)


def test_giao_split_round_trip(tmp_path):
    w = _writer()
    w.add_magnetic_properties(TOTAL, gauge="giao", explicit=EXPLICIT,
                              response=RESPONSE, structure_ref="structure")
    path = tmp_path / "m.qvf"
    w.write(str(path))
    report = validate_qvf(str(path))
    assert report["ok"], report["findings"]
    block = w._sections[-1]
    assert block["structure_ref"] == "structure"


def test_common_origin_raw(tmp_path):
    raw = [row[:] for row in TOTAL]
    raw[1][0] += 3e-4                     # raw tensors may be asymmetric
    w = _writer()
    w.add_magnetic_properties(raw, gauge="common_origin", tensor_form="raw",
                              origin=[0.0, 0.0, 0.1])
    path = tmp_path / "m.qvf"
    w.write(str(path))
    assert validate_qvf(str(path))["ok"]


@pytest.mark.parametrize("kwargs, needle", [
    (dict(gauge="giao", diamagnetic=EXPLICIT, paramagnetic=RESPONSE),
     "explicit and response"),
    (dict(gauge="common_origin"), "origin"),
    (dict(gauge="giao", explicit=EXPLICIT), "pair"),
    (dict(gauge="london"), "unknown gauge"),
    (dict(gauge="giao", isotropic=-1.0), "isotropic"),
    (dict(gauge="giao", explicit=EXPLICIT, response=EXPLICIT), "sum"),
    (dict(gauge="giao", tensor_form="both"), "tensor_form"),
])
def test_writer_refuses(kwargs, needle):
    with pytest.raises(ValueError, match=needle):
        _writer().add_magnetic_properties(TOTAL, **kwargs)


def test_symmetrized_tensor_must_be_symmetric():
    t = [row[:] for row in TOTAL]
    t[0][1] = 0.01
    errors = _magnetizability_errors({"tensor": t, "tensor_form": "symmetrized"})
    assert errors and "symmetrized" in errors[0]
    assert _magnetizability_errors({"tensor": t, "tensor_form": "raw"}) == []


def test_tolerance_is_relative_to_the_largest_entry():
    t = [[x * 1000 for x in row] for row in TOTAL]
    iso = (t[0][0] + t[1][1] + t[2][2]) / 3 + 1e-3   # 1e-3 < 1e-6 * 2404
    assert _magnetizability_errors({"tensor": t, "isotropic": iso}) == []
