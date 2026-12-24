"""Small synthetic coordinate and energy blocks for different CP2K backends."""

import pytest
from qvf.convert import import_cp2k_out
from qvf.validate import run


def convert(tmp_path, method, rows, energy):
    log = tmp_path / "source.out"
    out = tmp_path / "output.qvf"
    log.write_text(f""" CP2K| version string: CP2K version 2026.2
 GLOBAL| Run type ENERGY
 MODULE {method}: ATOMIC COORDINATES IN ANGSTROM

   Atom Kind {"Name" if method == "FIST" else "Element"} X Y Z Z(eff) Mass
{rows}

{energy}
""")
    result = import_cp2k_out(log, out)
    assert run(out)["ok"]
    return result


@pytest.mark.parametrize("kind", ["O", "_QM_O"])
def test_fist_rows(tmp_path, kind):
    result = convert(
        tmp_path,
        "FIST",
        f" 1 1 {kind} 0.1 0.2 0.3 ******** 16.0\n 2 2 H 0 0 0 0.4 1.0",
        " ENERGY| Total FORCE_EVAL ( FIST ) energy [hartree] -0.5",
    )
    assert result["energy_hartree"] == -0.5


@pytest.mark.parametrize(("label", "mass"), [("HO", 1.008), ("CA", 12.011), ("H", 0)])
def test_fist_rejects_kind_mass_mismatch(tmp_path, label, mass):
    with pytest.raises(ValueError, match="FIST.*mass"):
        convert(tmp_path, "FIST", f" 1 1 {label} 0 0 0 0 {mass}", "")


@pytest.mark.parametrize(
    ("label", "mass"), [("Ho", 164.93), ("CA", 40.078), ("_QM_H", 2.014)]
)
def test_fist_accepts_element_and_isotope_masses(tmp_path, label, mass):
    result = convert(
        tmp_path,
        "FIST",
        f" 1 1 {label} 0 0 0 0 {mass}",
        " ENERGY| Total FORCE_EVAL ( FIST ) energy [hartree] -0.5",
    )
    assert result["energy_hartree"] == -0.5


def test_reject_out_of_order_fist(tmp_path):
    with pytest.raises(ValueError, match="ordered atom indices"):
        convert(tmp_path, "FIST", " 2 1 O 0.1 0.2 0.3 0.0 16.0", "")


def test_sirius_keeps_total_energy(tmp_path):
    result = convert(
        tmp_path,
        "PWDFT/SIRIUS",
        " 1 1 Si 14 0.1 0.2 0.3 4.0 28.0",
        """ ENERGY| Total FORCE_EVAL ( SIRIUS ) energy [hartree] -4.25
 ENERGY| Total FORCE_EVAL ( SIRIUS ) gap [eV] 0.3
 ENERGY| Total FORCE_EVAL ( SIRIUS ) free energy [hartree] -4.3""",
    )
    assert result["energy_hartree"] == -4.25
    assert result["blocks_not_converted"] == ["SIRIUS free energy", "SIRIUS gap"]


def test_do_not_silently_truncate_fist(tmp_path):
    with pytest.raises(ValueError, match="Malformed"):
        convert(
            tmp_path,
            "FIST",
            " 1 1 O 0.1 0.2 0.3 0.0 16.0\n 2 2 bad_label 0 0 0 0 1.0",
            "",
        )


def test_qmmm_does_not_assign_qm_populations_to_all_atoms(tmp_path):
    result = convert(
        tmp_path,
        "FIST",
        " 1 1 O 0 0 0 0 16.0\n 2 2 _QM_H 0 0 1 0 1.0",
        """ Mulliken Population Analysis

 # Atom Element Kind Atomic population Net charge
 1 H 1 1.1 -0.1
 # Total charge

 ENERGY| Total FORCE_EVAL ( QMMM ) energy [hartree] -4.25""",
    )
    assert result["energy_hartree"] == -4.25
    assert result["populations_omitted"] is True
    assert "QM/MM Mulliken" in result["blocks_not_converted"]
    assert "atom_properties" not in result["sections"]
