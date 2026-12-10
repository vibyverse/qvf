"""Surfaces sampled at points (spec § 5.20, vibyverse/qvf#49): the reference
writer's ``add_surface_points``, the ``surface.points`` members and ``meta``
payload, and the rules their definitions cannot express. The values are
synthetic."""
from __future__ import annotations

import math
import struct

import numpy as np
import pytest

from qvf import validate_qvf
from qvf import _surface
from qvf._kinds import KINDS, PAYLOAD_DEFS
from qvf.writer import QvfWriter

WATER = [{"symbol": "O", "position": [0.0, 0.0, 0.1173]},
         {"symbol": "H", "position": [0.0, 0.7572, -0.4692]},
         {"symbol": "H", "position": [0.0, -0.7572, -0.4692]}]
POINTS = np.array([[0.0, 0.0, 2.0], [0.0, 2.0, 0.0], [2.0, 0.0, 0.0],
                   [0.0, -2.0, 0.0]])
META = {"model": "cpcm", "charge_scaling": {"scaled": False},
        "atom_radii_angstrom": [1.824, 1.32, 1.32]}


def _writer() -> QvfWriter:
    w = QvfWriter("test", "1.0", auto_metadata=False)
    w.add_structure(WATER)
    return w


def test_kind_is_registered():
    assert "surface.points" in KINDS
    assert PAYLOAD_DEFS[("surface.points", "meta")] == "SurfacePointsMetaPayload"


def test_cavity_round_trip(tmp_path):
    w = _writer()
    w.add_surface_points(POINTS, structure_ref="structure",
                         areas_angstrom2=[12.5] * 4, atom_index=[0, 1, 0, 2],
                         charge=[0.01, -0.02, 0.0, 0.0105], meta=META)
    path = tmp_path / "s.qvf"
    w.write(str(path))
    report = validate_qvf(str(path))
    assert report["ok"], report["findings"]


@pytest.mark.parametrize("kwargs, needle", [
    (dict(areas_angstrom2=[12.5, 0.0, 12.5, 12.5]), "finite and positive"),
    (dict(areas_angstrom2=[12.5, 12.5, math.inf, 12.5]), "finite and positive"),
    (dict(atom_index=[0, 1, 3, 2]), "has 3 atoms"),
    (dict(charge=[0.0, 0.0, 0.0]), "points has 4 points"),
    (dict(meta={**META, "atom_radii_angstrom": [1.8]}), "atom_radii_angstrom"),
    (dict(structure_ref="nothing"), "names no structure"),
])
def test_writer_refuses(kwargs, needle):
    args = dict(structure_ref="structure", meta=META)
    args.update(kwargs)
    with pytest.raises(ValueError, match=needle):
        _writer().add_surface_points(POINTS, **args)


def test_values_reads_little_endian():
    raw = struct.pack("<3i", 0, -1, 2)
    assert _surface.values({"dtype": "int32"}, raw) == (0, -1, 2)
    assert _surface.values({"dtype": "float32"}, raw) is None


def test_member_errors_without_structure_skips_atom_rules():
    members = {"points": {"dtype": "float64", "shape": [2, 3]},
               "atom_index": {"dtype": "int32", "shape": [2]}}
    raws = {"atom_index": struct.pack("<2i", 0, 99)}
    assert _surface.member_errors("s", members, {}, raws, None) == []
    assert _surface.member_errors("s", members, {}, raws, 3)
