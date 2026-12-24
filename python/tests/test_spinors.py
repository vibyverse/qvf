"""Public Pauli spinor profile and scalar compatibility."""

import numpy as np
import pytest
from qvf.reader import Reader
from qvf.spinors import Spinors, encode, read, validate_link
from qvf.writer import Writer


def states():
    c = np.eye(2, dtype=complex).reshape(1, 2, 2, 1)
    c[0, 1, 1, 0] = 1j
    return Spinors(c, np.array([[-0.8, -0.5]]), np.ones((1, 2)))


def test_complex_spinors_round_trip(tmp_path):
    path = tmp_path / "pauli.qvf"
    data = states()
    with Writer(path, "example", "1") as writer:
        writer.add_structure(
            [{"symbol": "He", "atomic_number": 2, "position": [0.0, 0.0, 0.0]}],
            pbc=[True] * 3,
            lattice_vectors=(np.eye(3) * 8).tolist(),
        )
        sid = writer.add_wavefunction_bloch(
            [{"center": 0, "l": 0, "exponents": [1.0], "coefficients": [1.0]}],
            [[0, 0, 0]],
            np.ones((1, 1, 1, 1), complex),
            np.zeros((1, 1, 1)),
            np.full((1, 1, 1), 2.0),
            weights=[1.0],
            n_electrons=2,
            spinors=data,
        )
    with Reader(path) as reader:
        assert reader.tensor(sid, "energies").shape == (1, 1, 1)
        result = read(reader, sid)
        np.testing.assert_array_equal(result.coefficients, data.coefficients)
        np.testing.assert_array_equal(result.energies, data.energies)
        np.testing.assert_array_equal(result.occupations, data.occupations)
    from qvf.validate import run

    assert run(path)["ok"]


def test_reject_charge_link_and_axis_errors():
    data = states()
    ref, _ = encode("wf", data, source="example")
    with pytest.raises(ValueError, match="reference"):
        validate_link("wf", ref, "x_vibyverse.spinors", "other")
    with pytest.raises(ValueError, match="electron count"):
        encode("wf", data, source="example", weights=[1], electrons=1)
    data.occupations[0, 0] = 1.25
    with pytest.raises(ValueError, match="Invalid Pauli"):
        encode("wf", data, source="example")
