"""Explicit electrons and per-iteration evidence in the Python writers."""
import io

import numpy as np
import pytest

from qvf import Reader, Writer
from qvf.writer import QvfWriter


def add_ecp(w):
    # LiH with two replaced lithium core electrons.
    shells = [{"center": i, "l": 0, "exponents": [1.], "coefficients": [1.]} for i in range(2)]
    return w.add_wavefunction_gto(shells, mo_coefficients=np.eye(2), occupations=[2., 0.],
                                  ecp=[{"center": 0, "n_core_electrons": 2}], n_electrons=2)


@pytest.mark.parametrize("root_first", [False, True])
@pytest.mark.parametrize("stream", [False, True])
def test_explicit_count(tmp_path, stream, root_first):
    path = tmp_path / "lih.qvf"
    w = Writer(path, "example", "1") if stream else QvfWriter("example", "1")
    w.add_structure([{"symbol": "Li", "position": [0., 0., 0.]},
                     {"symbol": "H", "position": [0., 0., 1.6]}])
    if root_first:
        w.set_provenance(n_electrons=4)
        with pytest.raises(ValueError, match="provenance.n_electrons"):
            add_ecp(w)
        w.set_provenance(n_electrons=2)
        add_ecp(w)
    else:
        add_ecp(w)
        with pytest.raises(ValueError, match="provenance.n_electrons"):
            w.set_provenance(n_electrons=4)
        assert "provenance" not in w.build_manifest()
        w.set_provenance(n_electrons=2)
    if stream:
        w.finish()
    else:
        w.write(path)
    with Reader(path) as r:
        assert r.validate()["ok"]
        assert r.raw_manifest["provenance"]["n_electrons"] == 2


def test_removed_basis():
    w = QvfWriter("example", "1")
    w.add_structure([{"symbol": "Li", "position": [0., 0., 0.]},
                     {"symbol": "H", "position": [0., 0., 1.6]}])
    w.remove_section(add_ecp(w))
    w.set_provenance(n_electrons=4)


@pytest.mark.parametrize("bad", [{"iter": 0}, {"energy_eh": -1.}, {"iter": -1, "energy_eh": -1.},
                                  {"iter": True, "energy_eh": -1.}, {"iter": 0, "energy_eh": False},
                                  {"iter": 1, "energy_eh": -1., "grad_max": .03},
                                  {"iter": 1, "energy_eh": -1., "diis_error": float("inf")}])
def test_history_rejects_bad_record_before_emission(bad):
    with Writer(io.BytesIO(), "example", "1") as w:
        with pytest.raises(ValueError, match="scf_history"):
            w.add_scf_history([{"iter": 0, "energy_eh": -1.}, bad])
        w.add_scf_history([{"iter": 0, "energy_eh": -1.}])


@pytest.mark.parametrize("outcome", [None, False, True])
def test_history_diagnostics(tmp_path, outcome):
    path = tmp_path / "history.qvf"
    rows = [{"iter": 0, "energy_eh": -1., "x_example_grad_max": .03},
            {"iter": 5, "energy_eh": -1.1, "delta_e": -.1, "x_example_diis": False}]
    with Writer(path, "example", "1") as w:
        with pytest.raises(ValueError, match="converged"):
            w.add_scf_history(rows, converged=1)
        w.add_scf_history(rows, converged=outcome)
    with Reader(path) as r:
        assert r.validate()["ok"]
        payload = r.json("scf_history", "iterations")
        assert payload["iterations"] == rows
        assert ("converged" in payload) == (outcome is not None)
        assert payload.get("converged") is outcome
