"""Counterpoise fragments must keep their basis centres and nuclear charges."""
import numpy as np
import pytest

from qvf import Reader, Writer, convert
from qvf.jobs import prepare_job


ATOMS = [{"symbol": "He", "position": [0., 0., 0.]},
         {"symbol": "H", "position": [1., 0., 0.], "ghost": True}]


def test_prepare_ghost_fragment(tmp_path):
    source, job = tmp_path / "fragment.qvf", tmp_path / "job.qvf"
    with Writer(source, "example", "1") as writer:
        writer.add_structure(ATOMS)
    options = dict(job_type="molecular", method="rhf", task="single_point")
    prepare_job(source, job, **options)
    with Reader(job) as reader:
        assert reader.validate()["ok"]
        ghost = reader.json("structure", "structure")["atoms"][1]
        assert ghost["ghost"] and ghost["symbol"] == "H" and ghost["atomic_number"] == 1
    with pytest.raises(ValueError, match="impossible with 2 electrons"):
        prepare_job(source, tmp_path / "bad.qvf", multiplicity=2, **options)


@pytest.fixture(scope="module")
def fragment(tmp_path_factory):
    path = tmp_path_factory.mktemp("counterpoise") / "fragment.qvf"
    with Writer(path, "example", "1") as w:
        w.add_structure(ATOMS)
        w.add_structure(ATOMS[:1], section_id="real")
        w.add_density(np.ones((2, 2, 2)), [0., 0., 0.], np.eye(3), structure_ref="structure")
        w.add_wavefunction_gto(
            [{"center": i, "l": 0, "exponents": [1.], "coefficients": [1.]} for i in range(2)],
            mo_coefficients=np.eye(2), occupations=[2., 0.])
        w.add_section({"id": "frames", "kind": "trajectory", "structure_ref": "structure"})
        w.add_json("frames", "metadata", {"symbols": ["He", "H"]})
        w.add_binary("frames", "coords", np.zeros((1, 2, 3)), "float64", [1, 2, 3])
    return path


@pytest.mark.parametrize("fmt", ["pdb", "mmcif", "xyz", "xsf", "cif", "aims", "espresso_in",
                                 "poscar", "cube", "chgcar", "molden", "fchk"])
def test_text_export_refuses_ghost(fragment, tmp_path, fmt):
    output = tmp_path / "converted"
    kwargs = {} if fmt in {"cube", "chgcar", "fchk", "molden"} else {"section": "structure"}
    with pytest.raises(ValueError, match="ghost atoms"):
        getattr(convert, "export_" + fmt)(fragment, output, **kwargs)
    assert not output.exists()


def test_export_respects_reference(fragment, tmp_path):
    with pytest.raises(ValueError, match="ghost atoms"):
        convert.export_xyz(fragment, tmp_path / "bad.xyz", section="frames", extended=False)
    output = tmp_path / "real.xyz"
    convert.export_xyz(fragment, output, section="real")
    assert output.read_text().splitlines()[-1].startswith("He ")
