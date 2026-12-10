"""Write MoOCl4-ecp.fchk: a formatted checkpoint with ECPs, written for qvf.

Run from the repository root with PySCF installed:

    python python/tests/fixtures/gaussian/generate_ecp.py

The data come from a PySCF calculation run by this script: the [MoOCl4]2-
anion in a C4v geometry chosen here (Mo=O 1.70 A, Mo-Cl 2.40 A, O-Mo-Cl
104 degrees), closed-shell B3LYP single point with the LANL2DZ basis and the
LANL2DZ effective core potentials on Mo and Cl. The fields are written in
the documented fchk layout (Gaussian formchk documentation,
https://gaussian.com/formchk/) with the field-line helpers of
fchk_fixtures/generate.py, in the order a Gaussian 16 checkpoint uses, and
with the label "Force Field" twice, as Gaussian 16 writes it: once with the
atom data and once with the ONIOM layer data.

The fourteen ECP- fields carry PySCF's ECP terms in a layout chosen here from
the field names; formchk does not document them and no qvf reader interprets
them. They are there so that the import refuses the file for its ECPs.

The script then checks the file without the ECP markers: imported by qvf, its
orbitals must equal PySCF's AO evaluation of the same orbitals, and be
orthonormal in the archive overlap.
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
import tempfile

import numpy as np
from pyscf import dft, gto, lib

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
sys.path.insert(0, str(TESTS))
from fchk_fixtures.generate import header, integers, reals  # noqa: E402

OUTPUT = HERE / "MoOCl4-ecp.fchk"
BOHR_PER_ANGSTROM = 1 / 0.52917721092


def geometry():
    """[MoOCl4]2- in C4v, in angstrom: Mo at the origin, O on +z."""
    angle = math.radians(104.0); r = 2.40
    atoms = [("Mo", (0.0, 0.0, 0.0)), ("O", (0.0, 0.0, 1.70))]
    for k in range(4):
        phi = k * math.pi / 2
        atoms.append(("Cl", (r * math.sin(angle) * math.cos(phi), r * math.sin(angle) * math.sin(phi),
                             r * math.cos(angle))))
    return atoms


def gaussian_order(l):
    """PySCF spherical AO index for each Gaussian AO of a shell of angular momentum l.

    PySCF orders pure functions m = -l .. l (p as x, y, z); Gaussian orders
    them m = 0, +1, -1, +2, -2, ... (p as x, y, z).
    """
    if l < 2:
        return list(range(2 * l + 1))
    return [l] + [l + s * k for k in range(1, l + 1) for s in (1, -1)]


def shells(mol):
    """Gaussian shells (type, atom 1-based, exponents, coefficients) and the AO permutation."""
    out = []; permutation = []; offset = 0
    for ib in range(mol.nbas):
        l = mol.bas_angular(ib); exponents = mol.bas_exp(ib).tolist()
        coefficients = mol.bas_ctr_coeff(ib)          # normalized primitives
        for column in range(coefficients.shape[1]):   # general contractions as separate shells
            shell_type = l if l < 2 else -l
            out.append((shell_type, mol.bas_atom(ib) + 1, exponents, coefficients[:, column].tolist()))
            permutation += [offset + i for i in gaussian_order(l)]
            offset += 2 * l + 1
    assert offset == mol.nao_nr()
    return out, permutation


def ecp_fields(mol):
    """The ECP- fields: per atom and per projector block, PySCF's ECP terms.

    Blocks per atom follow the Gaussian input order: the local part first,
    then the semi-local s, p, ... parts. Each term is a power n (r^(n-2)), a
    coefficient and an exponent; CLP2 (spin-orbit coefficients) is zero.
    """
    natoms = mol.natm; ecp = []
    for ia in range(natoms):
        symbol = mol.atom_symbol(ia)
        ecp.append(mol._ecp.get(symbol))
    lmax = [max(l for l, _ in e[1]) + 1 if e else 0 for e in ecp]   # local channel = lmax
    width = max(lmax) + 1
    first = [0] * (natoms * width); last = [0] * (natoms * width)
    powers = []; coefficients = []; exponents = []
    for ia, e in enumerate(ecp):
        if not e:
            continue
        blocks = {l: terms for l, terms in e[1]}
        order = [-1] + list(range(lmax[ia]))
        for b, l in enumerate(order):
            start = len(powers) + 1
            for power, pairs in enumerate(blocks.get(l, [])):
                for exponent, coefficient in pairs:
                    powers.append(power); coefficients.append(coefficient); exponents.append(exponent)
            if len(powers) >= start:
                first[ia * width + b] = start; last[ia * width + b] = len(powers)
    per_atom = [sum(1 for k in range(natoms * width) if k // width == ia and first[k])
                for ia in range(natoms)]
    terms = [sum(last[ia * width + b] - first[ia * width + b] + 1 for b in range(width) if first[ia * width + b])
             for ia in range(natoms)]
    lines = [header("ECP-MxAtEC", "I", value=sum(1 for e in ecp if e)),
             header("ECP-MaxLECP", "I", value=max(lmax)),
             header("ECP-MaxAtL", "I", value=max(per_atom)),
             header("ECP-MxTECP", "I", value=max(terms)),
             header("ECP-LenNCZ", "I", value=len(powers))]
    lines += integers("ECP-KFirst", first)
    lines += integers("ECP-KLast", last)
    lines += integers("ECP-LMax", lmax)
    lines += integers("ECP-LPSkip", [0 if e else 1 for e in ecp])
    lines += reals("ECP-RNFroz", [float(e[0]) if e else 0.0 for e in ecp])
    lines += integers("ECP-NLP", powers)
    lines += reals("ECP-CLP1", coefficients)
    lines += reals("ECP-CLP2", [0.0] * len(powers))
    lines += reals("ECP-ZLP", exponents)
    return lines


def text(name, values):
    out = [header(name, "C", len(values))]
    out += ["".join(f"{v:<12}" for v in values[k:k + 5]) for k in range(0, len(values), 5)]
    return out


def calculation():
    lib.num_threads(1)
    mol = gto.M(atom=geometry(), unit="Angstrom", charge=-2, spin=0, cart=False, verbose=0,
                basis="lanl2dz", ecp={"Mo": "lanl2dz", "Cl": "lanl2dz"})
    mf = dft.RKS(mol); mf.xc = "b3lyp"; mf.conv_tol = 1e-10; mf.run()
    assert mf.converged
    return mol, mf


def build(mol, mf):
    basis, permutation = shells(mol)
    nao = mol.nao_nr(); nmo = mf.mo_coeff.shape[1]
    n_alpha, n_beta = mol.nelec
    numbers = [int(mol.atom_charge(ia) + mol.atom_nelec_core(ia)) for ia in range(mol.natm)]
    charges = [float(mol.atom_charge(ia)) for ia in range(mol.natm)]
    symbols = [mol.atom_symbol(ia) for ia in range(mol.natm)]
    coords = mol.atom_coords().ravel().tolist()                # bohr
    c = mf.mo_coeff[permutation, :]                            # Gaussian AO order
    dm = mf.make_rdm1()[np.ix_(permutation, permutation)]
    mulliken = mf.mulliken_pop(verbose=0)[1].tolist()
    dipole = mf.dip_moment(unit="au", verbose=0).tolist()

    lines = ["[MoOCl4]2- RB3LYP/LANL2DZ single point with ECPs, written for qvf",
             f"{'SP':<10}{'RB3LYP':<30}{'Gen':<30}".rstrip()]
    lines.append(header("Number of atoms", "I", value=mol.natm))
    lines += text("Full Title", ["[MoOCl4]2- R", "B3LYP/LANL2D", "Z with ECPs"])
    lines += text("Route", ["#P RB3LYP/Ge", "n Pseudo=Rea", "d"])
    for key, value in (("Charge", mol.charge), ("Multiplicity", mol.spin + 1),
                       ("Number of electrons", mol.nelectron), ("Number of alpha electrons", n_alpha),
                       ("Number of beta electrons", n_beta), ("Number of basis functions", nao),
                       ("Number of independent functions", nmo)):
        lines.append(header(key, "I", value=value))
    lines += integers("Atomic numbers", numbers)
    lines += reals("Nuclear charges", charges)
    lines += reals("Current cartesian coordinates", coords)
    lines.append(header("Force Field", "I", value=0))          # first occurrence: atom data
    lines += text("Atom Types", symbols)
    lines.append(header("Number of contracted shells", "I", value=len(basis)))
    lines.append(header("Number of primitive shells", "I", value=sum(len(s[2]) for s in basis)))
    lines.append(header("Pure/Cartesian d shells", "I", value=0))
    lines.append(header("Pure/Cartesian f shells", "I", value=0))
    lines.append(header("Highest angular momentum", "I", value=max(abs(s[0]) for s in basis)))
    lines.append(header("Largest degree of contraction", "I", value=max(len(s[2]) for s in basis)))
    lines += integers("Shell types", [s[0] for s in basis])
    lines += integers("Number of primitives per shell", [len(s[2]) for s in basis])
    lines += integers("Shell to atom map", [s[1] for s in basis])
    lines += reals("Primitive exponents", [e for s in basis for e in s[2]])
    lines += reals("Contraction coefficients", [v for s in basis for v in s[3]])
    lines += reals("Coordinates of each shell", [v for s in basis for v in coords[3 * s[1] - 3:3 * s[1]]])
    lines += ecp_fields(mol)
    lines.append(header("SCF Energy", "R", value=float(mf.e_tot)))
    lines.append(header("Total Energy", "R", value=float(mf.e_tot)))
    lines += reals("Alpha Orbital Energies", mf.mo_energy.tolist())
    lines += reals("Alpha MO coefficients", c.T.ravel().tolist())
    lines += reals("Total SCF Density", [dm[i, j] for i in range(nao) for j in range(i + 1)])
    lines += reals("Mulliken Charges", mulliken)
    lines += integers("ONIOM Charges", [mol.charge] + [0] * 15)
    lines += integers("ONIOM Multiplicities", [mol.spin + 1] + [0] * 15)
    lines += integers("Atom Layers", [1] * mol.natm)
    lines += integers("Atom Modifiers", [0] * mol.natm)
    lines.append(header("Force Field", "I", value=0))          # second occurrence: ONIOM layer data
    lines += text("Atom Modified Types", symbols)
    lines += reals("Dipole Moment", dipole)
    return "\n".join(lines) + "\n"


def check(mol, mf, path):
    """Import the file without its ECP markers and compare with PySCF's own AOs."""
    sys.path.insert(0, str(TESTS.parent))
    from qvf import Reader
    from qvf.convert import import_fchk
    from test_convert_fchk import random_points, without_ecp
    from test_convert_molden import qvf_orbitals
    with tempfile.TemporaryDirectory() as tmp:
        plain = Path(tmp) / "plain.fchk"; plain.write_text(without_ecp(path.read_text()))
        archive = Path(tmp) / "plain.qvf"; import_fchk(plain, archive)
        points = random_points(np, mol.atom_coords(), seed=5)
        actual = qvf_orbitals(archive, points)[0]
        np.testing.assert_allclose(actual, mol.eval_gto("GTOval_sph", points) @ mf.mo_coeff, rtol=1e-6, atol=1e-7)
        with Reader(archive) as reader:
            s = np.array(reader.tensor("wavefunction", "overlap").tolist())
            c = np.array(reader.tensor("wavefunction", "mo_coefficients").tolist())
        np.testing.assert_allclose(c @ s @ c.T, np.eye(len(c)), atol=2e-7)


def main():
    mol, mf = calculation()
    OUTPUT.write_text(build(mol, mf), encoding="ascii")
    check(mol, mf, OUTPUT)
    print(f"{OUTPUT.name}: E = {mf.e_tot:.10f}, {mol.nao_nr()} basis functions, checked")


if __name__ == "__main__":
    main()
