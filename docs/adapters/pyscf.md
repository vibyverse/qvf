# PySCF adapter

Write PySCF results as QVF archives with `qvf.adapters.pyscf`. The adapter covers
molecular SCF/DFT and excited-state results, and periodic SCF/DFT results at the
Γ point and on sampled k-points.

**You need:** toolkit 0.7.0 or later, PySCF 2.14 or later, and NumPy. Toolkit v0.6.0
does not include the adapter; the Python package `qvf-writer` includes it from
version 0.7.0. For a first calculation that you can run, and for checks of an
installed package, follow the
[PySCF-to-QVF tutorial](../tutorials/pyscf-to-qvf.md).

From a checkout at the v0.7.0 tag or later, install the optional dependency and the
validator support:

```sh
pip install -e 'python/[pyscf,validate]'  # PySCF 2.14 or later, and NumPy
```

`import qvf.adapters.pyscf` works without PySCF. If you then call an export
function, it raises an `ImportError` that names the extra. Helpers that only
express conventions, such as `real_solid_harmonics`, do not need PySCF.

The adapter is the second independent producer of `wavefunction.gto` beside
vibe-qc. It uses only existing QVF v1 kinds and members, so the format does not
change.

## SCF example

```python
from pyscf import dft, gto, scf
from qvf import Reader, validate_qvf
from qvf.adapters.pyscf import write_scf

mol = gto.M(atom="O 0 0 0.1173; H 0 0.7572 -0.4692; H 0 -0.7572 -0.4692",
            basis="def2-svp")
mf = dft.RKS(mol, xc="pbe0").run()
write_scf(mf, "water.qvf")
assert validate_qvf("water.qvf")["findings"] == []

oh = gto.M(atom="O 0 0 0; H 0 0 0.97", basis="def2-svp", spin=1, cart=True)
write_scf(scf.UHF(oh).run(), "oh-uhf-cartesian.qvf")

with Reader("water.qvf") as reader:
    wf = reader.get("wf")
    C = wf.coefficients().numpy()              # [n_mo, n_ao], QVF AO order
    S = reader.tensor("wf", "overlap").numpy()
    print(abs(C @ S @ C.T).max())              # orthonormal orbitals
```

To add the sections to a writer that you already have, use `add_scf(writer, mf)`.
You can also call the single steps `add_structure`, `add_wavefunction`,
`add_populations`, `add_job_spec` and `set_scf_provenance`. The
[Python API reference](../api/python.md) lists their options.

## What is written

| PySCF | QVF |
|---|---|
| `mf.mol` geometry, `charge`, `spin` | `structure` (positions in Å from the bohr coordinates of the calculation, `charge`, `multiplicity = spin + 1`) |
| `RHF`/`RKS`, `ROHF`/`ROKS`, `UHF`/`UKS` orbitals | `wavefunction.gto`, `spin` `restricted`, `restricted_open` or `unrestricted` |
| AO basis (`mol.cart` false or true) | `basis` payload, `pure` true or false, on `N_i`-normalized primitives |
| `mo_coeff`, `mo_energy`, `mo_occ` | coefficients and `mo_metadata` (energies in hartree, occupations; point-group labels with `symmetry=True`) |
| `mol.intor('int1e_ovlp')` | `overlap`, in the QVF AO basis |
| `mf.make_rdm1()` | `density_matrix`, or `density_matrix_alpha` and `density_matrix_beta` |
| ECP (`mol._ecpbas`) | `basis.ecp` entries with `n_core_electrons`, the ECP name and the scalar `projectors` ([below](#effective-core-potentials)). `ecp_projectors=False` writes the name and core count only |
| Mulliken and Löwdin analysis | `atom_properties`: `mulliken_charge`, `loewdin_charge`; open shells add `spin_population` (Mulliken α − β) |
| method, `xc`, basis name | `job.spec` (`functional` is `null` for Hartree-Fock), `provenance` |
| `e_tot`, `energy_nuc()` | `provenance.scf_energy`, root `energies` (`total`, `nuclear_repulsion`, `electronic`) |

The source program and version are those of PySCF. An SCF that has not converged is
written with `scf_converged: false` and `run_status: "failed"`.

The charges are computed from the density and overlap in the archive. For a
spherical basis, the QVF AOs are PySCF's AOs up to their order, so the values are
PySCF's own. For a Cartesian basis, the Löwdin partition uses the AO normalization
of Appendix A.1 (axial components of unit norm).

## Excited states, spectra and NTOs

`write_td(td, path)` writes a completed molecular response calculation beside its
SCF reference. `add_td(writer, td)` adds the same sections to an open writer. Both
accept closed-shell RHF/RKS and open-shell UHF/UKS references. They use the existing
QVF kinds `excited_states`, `spectra.uvvis` and `wavefunction.gto`; there is no new
schema or archive version.

```python
from pyscf import dft, gto
from qvf import Reader
from qvf.adapters.pyscf import write_td

mol = gto.M(atom="H 0 0 0; H 0 0 0.74", basis="6-31g", verbose=0)
mf = dft.RKS(mol, xc="pbe0").run()
tda = mf.TDA().run(nstates=2)
ids = write_td(tda, "h2-tda.qvf")

with Reader("h2-tda.qvf") as reader:
    assert reader.validate()["ok"]
    payload = reader.json(ids["excited_states"], "states")
    for state in payload["states"]:
        print(state["index"], state["excitation_energy"], state["oscillator_strength"])
    hole_meta = reader.json(ids["nto_holes"][0], "mo_metadata")
    assert hole_meta["occupation_semantics"] == "transition_weight"

full = mf.TDDFT().run(nstates=2)
full_ids = write_td(full, "h2-tddft.qvf")
assert len(full_ids["nto_holes"]) == len(full.e)
with Reader("h2-tddft.qvf") as reader:
    assert reader.validate()["ok"]
    weights = reader.json(full_ids["nto_holes"][0], "mo_metadata")["occupations"]
    print(sum(weights))  # full-response weights are not rescaled to sum to one
```

| Source result | State table and UV-visible sticks | Paired NTOs |
|---|---|---|
| Singlet RHF/RKS TDA | Yes; RHF TDA is labeled `cis`, RKS TDA `tddft` with `tda: true` | Written by default |
| Singlet TDHF/TDDFT, including pure-functional Casida response | Yes; `tda: false` | Written by default, retaining X and Y |
| Triplet response from a closed-shell RHF/RKS reference | Yes; multiplicity 3, with PySCF's zero electric transition strengths | Written by default as α/β spin-orbital channels |
| UHF/UKS TDA, TDHF/TDDFT and Casida response | Yes; contributions carry `spin`, no `multiplicity` | Written by default as α/β channels |
| Restricted-open reference, spin-flip, complex or periodic response | Refused | Refused |
| Solvent response or direct-RPA variants | Refused | Refused |

The state table keeps the root order of the source and numbers it from 1.
Excitation energies are converted from hartree to eV with QVF's conversion
constant. The total energy of a state is the SCF total plus its vertical
excitation. Transition dipoles are in atomic units, and oscillator strengths use
the length gauge.

Every occupied-to-virtual contribution is included with its normalized `X²−Y²`
weight; negative terms are kept. If orbitals are frozen, a mask maps these
contributions back to rows of the **full** reference wavefunction. This also works
when frozen virtual orbitals make that map non-contiguous. The peaks of the
spectrum refer to the same state indices.

Root `provenance`, `energies` and the optional `job.spec` describe the **SCF
reference**. The response method and the TDA flag belong to the excited-state
metadata. The reference job is not a complete request to repeat the response
calculation; `job_spec=False` omits it.

The export does not run SCF or response iterations, and it does not alter the
molecule, orbitals, energies or X/Y arrays. It requires a converged reference and
converged roots, real finite data, and PySCF's original normalization
`Σ(X²−Y²) = 1/2`. `write_td` rejects invalid source results before it opens its
target.

**Singlet TDA.** The adapter factorizes the normalized transition matrix
`X / ||X||` by singular value decomposition (SVD). The squared singular values are
the pair weights. The hole and particle sections have corresponding rows, identical
descending weights, `state_ref` / `state_index` and zero orbital energies. The AO
map and the overlap are those of the reference. A pair reconstructs the source
transition in the occupied/virtual space, including its relative signs. See
R. L. Martin, *J. Chem. Phys.* **118**, 4775-4777 (2003),
[doi:10.1063/1.1558471](https://doi.org/10.1063/1.1558471), eqs. 4-10,
and spec § 5.3.

**Singlet full response.** Here the matrix is `T = sqrt(2) * (X + Y)`, in PySCF's
restricted convention. Both amplitudes contribute, and the squared singular-value
weights keep their original sum `2 * sum((X + Y)**2)`. That sum can be below or
above one. Do not rescale it, and do not interpret the weights as electron
occupations or normalized percentages. QVF already allows non-unit weights for full
response (spec § 5.3), so this needs no new field or validator rule.

This is the spin-adapted **spatial charge-transition** convention. It represents
the real, spin-independent Hermitian transition properties. For a real symmetric
one-electron operator `O`, the pair contraction is
`sqrt(2) * sum_k(sqrt(weight_k) * <hole_k|O|particle_k>)`. In particular, it
reconstructs PySCF's length-gauge transition dipole
`2 * sum_ia((X+Y)_ia * O_ia)`. It does not keep the separate X/Y blocks that
anti-Hermitian operators need, such as the velocity-gauge momentum operator, and it
does not define an excited-state difference density. The SVD of X+Y is described by
J. M. Herbert, *Density-functional theory for electronic excited states*,
in *Theoretical and Computational Photochemistry* (2023), eq. 3.51,
[doi:10.1016/B978-0-323-91738-4.00005-1](https://doi.org/10.1016/B978-0-323-91738-4.00005-1).

The factor `sqrt(2)` converts PySCF's half-normalized restricted amplitudes to the
adapter's spatial convention. The normalized treatment of TDA results does not
change. The NTO signs within each pair keep the phase of the source transition.

The adapter does **not** call `get_nto` of PySCF 2.14. That helper normalizes the
stored X array in place and ignores Y in full TDHF/TDDFT. `ntos=False` omits the
NTOs; `ntos=None` and `ntos=True` write them for every supported result.
Restricted-open and spin-flip response remain unsupported.

**Triplet NTOs.** A restricted triplet result is the `M_S = 0` component. Its
spin-orbital amplitudes are `X` (and `Y`) for α and `−X` (and `−Y`) for β. The
charge transition `α + β` therefore cancels, and a restricted NTO pair cannot
represent it. The adapter writes the existing unrestricted NTO layout of
spec § 5.3 instead: still two sections per state, with `spin: "unrestricted"`,
while the reference wavefunction stays restricted.

Each spin channel holds the spin-orbital transition `T / sqrt(2)`. `T` is the matrix
used for singlets above: `X / ||X||` for TDA, `sqrt(2) * (X + Y)` for full response.
The α and β channels have the same hole orbitals and weights, and the β particle
orbitals carry the opposite sign. Both spins together sum to one for TDA and to
`2 * sum((X + Y)**2)` for full response, the same sums as for singlets.

The α minus β contraction of a real one-electron operator is its spin (`S_z`)
transition property. The α plus β contraction, the charge transition, is zero, which
matches PySCF's zero triplet transition dipole. This mapping uses existing fields,
without a new field or validator rule.

**Unrestricted (UHF/UKS) response.** PySCF stores each root as
`((X_α, X_β), (Y_α, Y_β))`, normalized so that `Σ(X² − Y²) = 1` over both spins,
with separate occupied and virtual spaces for each spin. Every contribution carries
`spin` and indexes rows of `mo_coefficients_alpha` or `mo_coefficients_beta` in the
reference; the weights are normalized over both spins. Unrestricted response states
are not spin eigenfunctions, so `multiplicity` is omitted and not guessed from the
reference.

The NTOs use the unrestricted layout of spec § 5.3. Each spin channel holds the
transition of that spin: `X_s` for TDA, and `X_s + Y_s` without scaling for full
response. This is the same convention per channel as for the triplet channels above.
Both spins together sum to one for TDA and to `Σ(X + Y)²` for full response. A
channel with an empty occupied or virtual space (the β channel of a hydrogen atom,
for example) is written with zero rows. The α plus β contraction of the pairs
reproduces PySCF's length-gauge transition dipole.

A UHF solution that breaks a spatial symmetry can have a zero-frequency root, for
example the rotation of the hole in linear OH (²Π). Its X and Y are both large and
nearly cancel in `X² − Y²`, so its full-response NTO weights can sum to several
hundred. The adapter exports such a root as PySCF gives it. If you do not want it,
drop it from the source result. Restricted-open (ROHF/ROKS) references are refused,
because the spec does not define their NTOs.

**Section IDs.** The returned IDs include the `add_scf` entries plus
`excited_states`, `spectrum`, `nto_holes` and `nto_particles`. The last two are
ordered lists, and they are empty when the NTOs are omitted. `states_id`,
`spectrum_id` and `nto_prefix` set the IDs of the response sections. The options of
`add_scf` set the IDs of the reference and its optional sections. All references use
the IDs that you select.

These functions are part of toolkit 0.7.0. The output uses existing v0.6.0 schema
fields, but what a consumer displays still depends on the application; see the
[family workflow](../family_workflow.md). Frozen consumer pins stay v0.6.0.

## Periodic Γ-point calculations

`write_scf` and `add_scf` also accept a periodic mean-field object of a
`pbc.gto.Cell` at the Γ point: `pbc.scf.RHF`, `pbc.scf.UHF`, `pbc.dft.RKS` and
`pbc.dft.UKS`, with real orbitals. The archive uses the existing definitions of
`structure` (spec § 5.1) and `wavefunction.gto` (spec § 5.3), so the format does not
change.

```python
from pyscf.pbc import gto, scf
from qvf import validate_qvf
from qvf.adapters.pyscf import write_scf

cell = gto.M(atom="C 0 0 0; C 0.8917 0.8917 0.8917",
             a="0 1.7834 1.7834; 1.7834 0 1.7834; 1.7834 1.7834 0",
             basis="gth-szv", pseudo="gth-pade", mesh=[15, 15, 15])
mf = scf.RHF(cell).run()
write_scf(mf, "diamond-gamma.qvf")
assert validate_qvf("diamond-gamma.qvf")["findings"] == []
```

| PySCF | QVF |
|---|---|
| `cell.lattice_vectors()` (bohr, rows) | `structure.lattice_vectors`, rows in Å through `Lattice` and the format's bohr factor |
| `cell.dimension` | `pbc`: the first `dimension` axes are periodic, as PySCF treats them |
| atom positions | Cartesian positions in Å, as for a molecule, not wrapped into the cell |
| `mf.kpt` (zero) | `mo_metadata.k_point` `[0, 0, 0]` |
| orbitals, AO map | as for a molecule (Appendix A), one AO set per cell |
| `cell.intor('int1e_ovlp')` | `overlap`: the AO overlap of spec § 5.3, without images |
| `mf.make_rdm1()` | `density_matrix`, or the α and β densities |
| GTH pseudopotential | `basis.ecp` entries with `n_core_electrons` and the potential name as `label`, also for a zero core (H) |
| `mf.energy_nuc()` | `energies.components.nuclear_repulsion`: the Ewald energy of the point nuclei per cell |
| request | `job.spec` with `job_type: "periodic"`, `kpoints: [1, 1, 1]` and `options` `mesh`, `integrals` (`fftdf`, `gdf`, …), `pseudo` and `exxdiv` |

**The overlap and the Γ metric.** Spec § 5.3 defines `overlap` as `⟨χ_μ|χ_ν⟩` of the
contracted AOs, and validators check its diagonal against Appendix A.1
(`E_NORMALIZATION`). The adapter therefore writes the AO overlap of one cell without
its images.

The Γ-point orbitals are Bloch sums at k = 0 (spec § 5.3.1 with N = 1). They are
orthonormal in the lattice-summed overlap `S_Γ[μ, ν] = Σ_T ⟨χ_μ(r)|χ_ν(r − T)⟩`,
which is PySCF's `cell.pbc_intor('int1e_ovlp')`. Its diagonal exceeds one wherever an
AO overlaps its own images; it is 2.37 for the diffuse carbon s function of GTH-SZV
in diamond. Writing it as `overlap` would therefore fail the Appendix A.1 check.

A consumer that needs `Cᵀ S_Γ C = 1`, the electron count `tr(P S_Γ)` or a population
builds `S_Γ` from the basis and the lattice. With the stored `overlap`, `tr(P S)` is
not the electron count of a cell. The Mulliken and Löwdin charges in
`atom_properties` are computed with `S_Γ`, so they equal PySCF's periodic Mulliken
analysis.

**Pseudopotentials.** A GTH pseudopotential has a local part with polynomial
prefactors and separable nonlocal projectors. This is not the semi-local form of the
spec's `projectors`, so the adapter records only the core count and the name. Such
an entry cannot be evaluated: rebuild the potential by name in a program that has
it. `n_electrons` is the valence count: the sum of the atomic numbers, minus the core
counts, minus the charge. The populations use the effective nuclear charges
`Z − n_core_electrons`.

**Energies.** `energies.total` and `provenance.scf_energy` are `mf.e_tot`. They
include the exchange-divergence (Madelung) correction that `exxdiv` selects for HF
and hybrid functionals. `nuclear_repulsion` is PySCF's Ewald energy per cell of the
point nuclei with their effective charges, in a neutralizing background for a charged
cell. `electronic` is the rest.

**Refused.** The adapter refuses:

- a nonzero `kpt`; use the k-point class with `kpts=[kpt]`, see
  [k-point sampled periodic calculations](#k-point-sampled-periodic-calculations)
- complex orbitals
- periodic ROHF, ROKS and GHF
- a cell of dimension zero
- periodic response
- grids of a cell (`add_density_grid`, `add_orbital_grid`, `molecular_grid`), which
  would need lattice-summed AOs

Space-group symmetry labels are not written.

## k-point sampled periodic calculations

`write_scf` and `add_scf` write `pbc.scf.KRHF`, `pbc.scf.KUHF`, `pbc.dft.KRKS` and
`pbc.dft.KUKS` results on a Monkhorst-Pack, shifted or explicit k-point mesh. The
archive has a periodic `structure` and a `wavefunction.bloch` section (spec § 5.3.1,
provisional). `add_bloch_wavefunction` adds only that section, and
`add_wavefunction` forwards a k-point object to it. The format does not change.

```python
from pyscf.pbc import gto, scf
from qvf import validate_qvf
from qvf.adapters.pyscf import write_scf

cell = gto.M(atom="C 0 0 0; C 0.8917 0.8917 0.8917",
             a="0 1.7834 1.7834; 1.7834 0 1.7834; 1.7834 1.7834 0",
             basis="gth-szv", pseudo="gth-pade", mesh=[15, 15, 15])
mf = scf.KRHF(cell, kpts=cell.make_kpts([2, 2, 2])).run()
write_scf(mf, "diamond-k222.qvf")
assert validate_qvf("diamond-k222.qvf")["findings"] == []
```

| PySCF | QVF |
|---|---|
| cell, lattice, `dimension` | `structure`, as for Γ, with the `multiplicity` of one cell (below) |
| `mf.kpts` (absolute, bohr⁻¹) | `kpoints.kpoints` in fractional reciprocal-lattice coordinates, `k_i = k · a_i / (2π)` (`fractional_kpoints`, inverse `absolute_kpoints`) |
| equal k weights of `KSCF` | `kpoints.weights`, `1/n_k` each |
| uniform mesh, Γ-centered or shifted (`make_kpts(..., scaled_center=...)`, `with_gamma_point=False`) | `kpoints.mesh` and `kpoints.shift` (shift omitted for a Γ-centered mesh, `kpoint_mesh` detects both). An explicit list that is no mesh has neither |
| `mo_coeff[k]` (complex) | `mo_coefficients[k, s]`, (real, imaginary) on the last axis, through the same AO map |
| `mo_energy[k]`, `mo_occ[k]` | `energies[k, s]` (hartree) and `occupations[k, s]` (unweighted, 0 to 2 or 0 to 1) |
| orbital count varying with k | `mo_metadata.n_mo_per_k` with zero padding |
| GTH pseudopotential, `nelectron` | `basis.ecp` (name and core count) and `basis.n_electrons` of one cell |
| request | `job.spec` with `job_type: "periodic"`, `kpoints` the mesh, `options.kpoint_shift` for a shifted mesh, `options.kpoints_fractional` for a list that is no mesh, and the Γ options |
| `e_tot`, `energy_nuc()` | root `energies` and `provenance` per cell, as for Γ |

**Bloch phase convention.** Spec § 5.3.1 defines
`φ_μk(r) = N^(−1/2) Σ_T e^{+ik·T} χ_μ(r − T)` with the phase independent of
the atomic position, and `S_μν(k) = Σ_T e^{ik·T} ⟨χ_μ(r)|χ_ν(r − T)⟩`. PySCF
uses the same Bloch functions per cell, so its `mo_coeff` are written as they
are.

The tests check this numerically. They build S(k) from the archive's basis and
lattice with the spec's phase, from molecular overlaps between the cell and its
images. It equals `cell.pbc_intor('int1e_ovlp', kpts=mf.kpts)` to 1e-9 at every k.
The opposite sign and a phase `e^{ik·(T + R_ν − R_μ)}` differ by more than 1e-2
wherever S(k) is complex. Quadrature over the cell with the Appendix A AO evaluator
agrees to 1e-4.

**Overlap.** QVF v1 has no member for S(k). A consumer builds it from `basis`,
`lattice_vectors` and `pbc`, as for `S_Γ`. The stored orbitals satisfy
`C(k)ᴴ S(k) C(k) = 1` at every k and spin. `Σ_k w_k tr(P(k) S(k))` with
`P(k) = Σ_m n_km C_km C_kmᴴ` is `basis.n_electrons`.

**Spin.** PySCF's KUHF reads `cell.spin` as the spin of the whole k-point supercell,
so `cell.spin = 2` on two k-points is one unpaired electron per cell. The
multiplicities in `structure`, `job.spec` and `provenance` are those of one cell,
`(n_α − n_β) / n_k + 1`. A spin that is not an integer per cell is refused.

**Not written.** `wavefunction.bloch` has no density member, so `density=True` is
refused. The adapter writes no AO populations for k-point results, so
`populations=True` and `add_populations` are refused. By default, both are left out.

The adapter also refuses:

- KROHF, KROKS and KGHF, because the kind has no restricted open-shell or
  generalized form
- k-point symmetry-adapted objects (`space_group_symmetry=True`), whose orbitals
  cover only the irreducible wedge
- k-points with a component along a non-periodic axis
- α and β orbital counts that differ at one k-point

**Checks.** `python/tests/test_adapter_pyscf_kpoints.py` runs diamond KRHF on
a 2 × 2 × 2 Γ-centered mesh, diamond KRKS (PBE) on 3 × 1 × 1, H₂ KUHF on an
explicit list of three k-points, and a hydrogen-atom KUKS on a 2 × 1 × 1 mesh
shifted by 0.1. Each archive validates with no findings. In addition to the S(k),
orthonormality and electron-count checks above:

- The k-points round-trip between PySCF's absolute and the spec's fractional
  coordinates to 1e-12 through the archive's own lattice.
- A cell rebuilt from the archive reproduces `e_tot` to 1e-8 hartree from densities
  built from the stored coefficients.

A one-point `KRHF` at Γ is written as `wavefunction.bloch` with `mesh` `[1, 1, 1]`.
The Γ-point and molecular archives are unchanged.

## Effective core potentials

Every atom with an effective core potential (ECP) gets a `basis.ecp` entry (spec
[§ 5.3](../../spec/qvf-format-spec.md#effective-core-potentials)). The entry holds
the core count, the ECP name as `label` and, by default, the radial functions of the
potential as `projectors`, so a consumer can evaluate the potential from the archive.
`write_scf(mf, path, ecp_projectors=False)` writes only the label and the core count,
as earlier versions of the adapter did. `add_scf`, `add_wavefunction`, `add_td` and
`write_td` accept this option too.

The projectors are read from `mol._ecpbas` and `mol._env`, not from the library
file. These arrays are the input of the `ECPscalar` integrals that built the core
Hamiltonian (`gto.mole.make_ecp_env`). The projectors therefore hold exactly the
potential of the calculation, also for an ECP given inline. The PySCF conventions map
onto the spec without conversion:

| PySCF | QVF | Source |
|---|---|---|
| `ANG_OF = -1` | the local part, `local: true`, `l` one above the highest semi-local `l` of the center (0 without channels) | `make_ecp_env`, spec § 5.3 |
| `RADI_POWER = n` (the `rorder` index of `mol._ecp`) | `powers` entry `n` of `c r^(n−2) exp(−α r²)` | NWChem ECP format (NWChem documentation, "Effective Core Potentials"), kept by `gto.basis.parse_nwchem.parse_ecp` |
| `ANG_OF = l ≥ 0`: `V = U_L + Σ_l \|l⟩ U_l ⟨l\|` | the semi-local channel, which already is `U_l − U_L` | Gaussian/NWChem/Molpro tabulation (the def2 tables contain `−U_L` in every channel) |
| exponents, coefficients | bohr⁻², hartree · bohr^(2−n) | atomic units of the basis-set libraries |
| `SO_TYPE_OF = 1` | not written, and the entry carries `x_pyscf_spin_orbit_omitted: true` | `ECPscalar` contains no spin-orbit term |

Some potentials have no local part, for example Stuttgart RSC for Ag, whose `U_L` is
empty. They are written without a `local: true` function, which the spec reads as
`U_L = 0`. The terms of one channel appear in PySCF's integral order: by radial
power, then by decreasing exponent.

Spin-orbit ECP terms (CRENBL, for example) enter only the spin-orbit integrals of a
two-component or GHF calculation, which the adapter refuses. The scalar mean field
that the adapter writes never used them, so the written projectors are still the
complete potential of that calculation. The marker `x_pyscf_spin_orbit_omitted`
records that the named ECP has more.

## Densities and orbitals on a grid

`add_density_grid` and `add_orbital_grid` evaluate the SCF result on a regular grid
and add it as volume sections (spec § 5.2). Add the SCF sections first, because the
volumes refer to them:

```python
import pyscf
from pyscf import gto, scf
from qvf import Writer, validate_qvf
from qvf.adapters.pyscf import add_density_grid, add_orbital_grid, add_scf

mol = gto.M(atom="O 0 0 0; H 0 0 0.97", basis="def2-svp", spin=1)
mf = scf.UHF(mol).run()
with Writer("oh-grid.qvf", program="PySCF", version=pyscf.__version__) as writer:
    add_scf(writer, mf)
    add_density_grid(writer, mf)                     # density and spin density
    add_orbital_grid(writer, mf, ["homo", "lumo"])   # alpha set
    add_orbital_grid(writer, mf, ["homo"], spin="beta")
assert validate_qvf("oh-grid.qvf")["findings"] == []
```

| Function | QVF kind | Holds | Unit |
|---|---|---|---|
| `add_density_grid` | `volume.density` | ρ(r) of `mf.make_rdm1()`, both spins | e/bohr³ |
| `add_density_grid` (open shell) | `volume.spin` | ρ_α − ρ_β | e/bohr³ |
| `add_orbital_grid` | `volume.orbital`, one per orbital | ψ_i(r), PySCF's sign | bohr^(−3/2) |

`volume.spin` is written by default for UHF, UKS, ROHF and ROKS references;
`spin=False` omits it. It is never written for RHF or RKS, where `spin=True` raises
an error.

`add_orbital_grid` takes 0-based orbital rows, which are the rows of the coefficient
member of `wavefunction.gto`, or the names `"homo"` and `"lumo"`. For an unrestricted
reference, select the set with `spin="alpha"` or `"beta"`. Section IDs are
`mo_<row>`, or `mo_<spin>_<row>` for an unrestricted set. The labels name the row, the
spin and HOMO or LUMO.

**Grid.** By default, `molecular_grid(mol)` builds an axis-aligned box that
reaches `DEFAULT_GRID_MARGIN_BOHR = 4.0` bohr beyond the outermost nuclei on
every side, sampled with `DEFAULT_GRID_SPACING_BOHR = 0.2` bohr steps. The
box edge is rounded up to whole steps and centered on the nuclei. You can change it:

- `spacing=` and `margin=` change the step and the margin.
- `shape=[nx, ny, nz]` samples the box exactly as PySCF's
  `tools.cubegen.Cube(mol, nx, ny, nz, margin=...)` does: the origin is at the lower
  corner, with `shape[a] − 1` steps across each edge.
- `grid={"origin": ..., "voxel_vectors": ..., "shape": ...}` in bohr gives any other
  grid, including one with non-orthogonal voxel vectors. These are the fields of the
  grid payload.

Point `(i, j, k)` is `origin + i·v_0 + j·v_1 + k·v_2`, stored in row-major
`[i][j][k]` order. The grids are finite boxes, so `periodic` and
`includes_endpoint` are not written.

**Evaluation.** Values come from `pyscf.dft.numint.eval_ao` and `eval_rho`
(orbitals as `ao @ C`) in blocks of `chunk` points. The default block holds
2²³ AO values (64 MiB), so memory does not grow with the grid. All orbitals
of one call share one AO evaluation. Data are stored as float32, the default of the
format, or as float64 with `dtype="float64"`.

**Links.** Every volume carries `structure_ref` at section and grid level. The option
`wavefunction_ref` gives the ID of the wavefunction. Its default is `"wf"`, and that
section must already be in the writer. The ID is written in two places:

- as the section field `wavefunction_ref` (§ 5.2, *Volumes of a wavefunction*)
- as the section `group` (§ 4.1), so viewers that group by it keep working

Pass `wavefunction_ref=None` to write neither.

Each `volume.orbital` also names its coefficient row as `mo_index` and, for an
unrestricted reference, its channel as `spin` (`"alpha"` or `"beta"`). A viewer reads
the orbital's energy and occupation from that row of the wavefunction's
`mo_metadata`. The section fields are an additive format change (see
`GOVERNANCE.md`, 2026-11-04), and older toolkits ignore them.

**Integration accuracy.** For an all-electron density, the grid sum `Σ f(r) ΔV` is a
check, not an accurate quadrature. A uniform grid aliases the tight core primitives
(α up to 2266 bohr⁻² for O in def2-SVP), and the error changes sign with the offset
of the grid from the nuclei. Measured with a 4 bohr margin:

| System | Spacing / bohr | ∫ρ − N / e | ∫(ρ_α − ρ_β) − 2S | ∫ψ²_HOMO − 1 |
|---|---|---|---|---|
| H₂O RHF/def2-SVP | 0.10 | −0.015 | | −1.0e-4 |
| H₂O RHF/def2-SVP | 0.15 | −0.015 | | −7.5e-5 |
| H₂O RHF/def2-SVP | 0.20 | −0.061 | | −1.3e-4 |
| H₂O RHF/def2-SVP | 0.30 | −0.71 | | +1.5e-3 |
| OH UHF/def2-SVP | 0.15 | +0.012 | −1.4e-5 | −5.9e-5 |
| OH UHF/def2-SVP | 0.20 | −0.22 | −3.9e-4 | +1.6e-6 |

The density error is about twice that of the O 1s orbital. Valence orbitals and the
spin density are smooth and converge to about 1e-4 at 0.2 bohr. For diffuse virtual
orbitals, the box is the limit instead: the def2-SVP LUMO of water loses 2 % outside
a 4 bohr margin and 12 % outside 3 bohr. Without a tight core, the sum converges in
the spacing, and only the box limits it: H₂ RHF and H₃ UHF in def2-SVP integrate to
within 5e-5 e with 0.25 bohr steps and a 6 bohr margin, against 2e-3 to 9e-3 e with a
4 bohr margin.

Use 0.1 to 0.15 bohr for the quantitative integration of a density with heavy-atom
cores, and a margin of 6 bohr or more for diffuse orbitals.

## Transition densities of excited states

`write_td(td, path, transition_densities=True)` also writes the spin-summed
transition density ρ₀ₙ(r) of every state as a `volume.transition_density` section
(spec § 5.2), in e/bohr³, on one grid shared by all states. Each section carries
`excited_states_ref` and `state_index`, and the `density_ref` of the state names the
section.

The default is `False`, because grids are large. Instead of `True` you can pass a
dict. It sets the grid options of `add_density_grid` (`grid`, `spacing`, `shape`,
`margin`, `dtype`, `chunk`) and the `prefix` of the section IDs (default `tdens`,
which gives `tdens_1`, `tdens_2`, ...).

```python
ids = write_td(full, "h2-tddft-densities.qvf",
               transition_densities={"spacing": 0.25, "dtype": "float32"})
print(ids["transition_densities"])  # one section id per state
```

The AO matrix of ρ₀ₙ is `2 (X + Y)` in the MO basis for a restricted singlet and
`Σ_s (X_s + Y_s)` for UHF/UKS, in PySCF's own normalization. Its first moment is
therefore exactly PySCF's length-gauge transition dipole, sign included, and it
integrates to zero. In terms of the stored NTO pairs,
ρ₀ₙ(r) = c Σ_k √λ_k h_k(r) p_k(r), with c = √2 for a restricted singlet and c = 1
summed over both spin channels for UHF/UKS.

The spin-summed transition density of a restricted triplet (M_S = 0) vanishes
identically. The option is therefore refused for triplet results; their NTOs carry
the spin transition instead.

As for the other grids, QVF v1 has no field linking a volume to its wavefunction, so
the ID of the reference `wavefunction.gto` is written as the section `group`.

## How the AO conventions map

There are three places where a PySCF archive could silently disagree with another
producer (spec
[Appendix A](../../spec/qvf-format-spec.md#appendix-a-ao-ordering-primitive-normalization-and-component-naming)):
primitive normalization, the order and phases in a shell, and general contractions.

**Primitive normalization (A.1).** libcint stores each contraction coefficient
multiplied by the radial norm `gto_norm(l, α)` and the contraction norm. It gives its
Cartesian s and p functions the common factors `1/(2√π)` and `√(3/(4π))`. The adapter
takes the stored coefficient (`mol.bas_ctr_coeff(ib) * gto.gto_norm(l, α)`), applies
that factor, divides by the Appendix A.1 `N_i`, and scales the contraction to a unit
axial self-overlap. Because `gto_norm(l, α) = N_i · √(4π/(2l+1))` for every exponent,
the result is PySCF's own contraction on `N_i`-normalized primitives.

A PySCF Cartesian AO with `l ≥ 2` has the norm `√(4π/(2l+1))` (its `d_xx` has
self-overlap 4π/5). In the archive it is divided by that norm, so `⟨xx|xx⟩ = 1` and
`⟨xy|xy⟩ = 1/3`, exactly as Appendix A.1 requires.

**In-shell order and phases (A.2).** PySCF's spherical `p` shell is `x, y, z` and is
permuted to `m = −1, 0, +1` (`y, z, x`). For `l ≥ 2` the spec's harmonics are the
conventional real solid harmonics: `cos(mφ)` for `m > 0`, `sin(|m|φ)` for `m < 0`, no
Condon-Shortley phase, each normalized like the axial `x^l` (Helgaker, Jørgensen and
Olsen, eqs. 6.4.47-6.4.50; the convention of libint).

The adapter does not assume that PySCF uses them. It solves for the map from PySCF's
`gto.cart2sph(l)` table onto `real_solid_harmonics(l)`, refuses a basis whose map is
not exact, and writes the coefficients through that map. With PySCF 2.14 the table is
`√((2l+1)/(4π))` times the same harmonics in the same `m = −l … +l` order, so the map
is the identity for every `l ≥ 2`. Cartesian shells use libint's lexicographic order
in both programs.

**General contractions.** A PySCF shell with several contracted functions (the
s shells of cc-pVDZ, for example) becomes one QVF shell per function, in PySCF's AO
order. Primitives with a zero coefficient in that function are left out.

All matrices are transformed with one block-diagonal AO map `T`
(`qvf.adapters.pyscf.ao_map(mol)`): `C_qvf = T C`, `P_qvf = T P Tᵀ` and
`S_qvf = T⁻ᵀ S T⁻¹`. The orbitals are therefore PySCF's orbitals, sign
included, and `C S Cᵀ = 1` holds in the archive.

## Checks

**SCF results.** `python/tests/test_adapter_pyscf.py` (skipped without PySCF) writes
water RHF and RKS (PBE0, B3LYP) in def2-SVP and cc-pVDZ, spherical and Cartesian, and
the OH radical in UHF, UKS and ROHF. Every archive validates with no finding,
`E_NORMALIZATION` included. `C S Cᵀ = 1`, the populations add up to the electron
count, and the stored densities equal PySCF's. An AO evaluator written from
Appendix A alone, with SciPy's spherical harmonics, reproduces every PySCF orbital on
random points. This also catches a sign or order error inside a spherical shell,
which the overlap diagonal cannot see. Candidate CI installs PySCF 2.14.0 on GitHub's
Python 3.14 job so that these tests run; the Python 3.9 job keeps PySCF optional.

**Comparison with vibe-qc.** `scripts/pyscf_cross_producer.py REFERENCE.qvf` rebuilds
the molecule of any `wavefunction.gto` archive in PySCF, writes it with the adapter
and compares the SCF energy and the AO density matrix in the QVF AO convention. The
comparison used vibe-qc archives (libint) of water RHF/def2-SVP, formaldehyde
RHF/def2-TZVP (with f shells) and the OH radical UHF/6-31G\*. The energies agree to
3e-12 hartree and the densities to `max |ΔP|` ≈ 1e-8, the SCF convergence level. The
OH comparison starts PySCF from the reference density, because the UHF π hole has two
solutions of the same energy.

**ECP projectors.** `python/tests/test_adapter_pyscf_ecp.py` checks them against PySCF
in three independent ways:

- The archive's radial functions equal those evaluated from `gto.basis.load_ecp`,
  channel by channel, for def2 (Stuttgart-Köln ECP28MWB on I), LANL2DZ (with `r⁻²` and
  `r⁻¹` terms), Stuttgart large-core I, Stuttgart RSC Ag and CRENBL (with spin-orbit
  terms).
- Adaptive radial quadrature of the archive's potential reproduces the one-center
  `ECPscalar` integrals of s, p, d and f primitives to 1e-10 relative. This fixes the
  `r^(n−2)` power and shows that a channel acts in addition to the local part.
- A molecule rebuilt in PySCF from the archive's `basis` payload alone (shells and
  ECP) reproduces the `ECPscalar` matrix to 5e-14 and the RHF energy to 2e-13 hartree
  for HI in def2-SVP, I₂ in LANL2DZ, AgH in def2-SVP with the Stuttgart RSC ECP and HI
  in CRENBL.

Every archive validates with no finding. The NTO bases of the response sections carry
the same entries, and `ecp_projectors=False` keeps the entries with only a label.

**Response of closed-shell references.** `python/tests/test_adapter_pyscf_td.py`
checks the response conversion separately: RHF/RKS TDA and full response, the Casida
class, triplet state tables and NTOs, spherical/Cartesian bases, rectangular NTO
spaces and frozen MO indices. It reads every archive back and checks validation,
energies, transition properties and references. It reconstructs the TDA or
full-response transition and the length-gauge moments from the stored NTOs, and
verifies that the source arrays are unchanged. Controls with an explicit Y catch
X-only, X−Y and unit-normalized mappings; the cases keep weights both above and below
a unit sum. Triplet NTO channels are compared with the α and β amplitudes of PySCF's
independent spin-orbital UHF response of the same closed-shell reference, for TDA and
TDHF.

**Unrestricted response.** `python/tests/test_adapter_pyscf_utd.py` covers UHF and UKS
(PBE0) TDA and full response, pure-functional Casida response, a Cartesian basis, a
frozen core and the empty β channel of a hydrogen atom on the NH₂ radical. It checks
every contribution with a spin label, rebuilds the transition of each channel from the
archive orbitals and overlap alone, and reproduces PySCF's transition dipoles from the
pairs. A closed-shell UHF TDA of water is compared with the restricted singlet result:
each channel carries half of the restricted weights.

**Transition densities.** `python/tests/test_adapter_pyscf_tdens.py` writes transition
densities for RHF TDA and TDHF (water) and UHF TDA and TDHF (NH₂). At sampled points
the stored values equal the density rebuilt from the archive's own NTO pairs through
the Appendix A evaluator (relative 1e-8). On the 0.3 bohr test grid, the integral is
within 1 % of ∫|ρ₀ₙ| and the first moment within 0.01 |μ| + 0.001 au of PySCF's
transition dipole. The measured values are 0.55 % and 0.0013 au, limited by the
quadrature of the tight O 1s functions.

Triplet results, unknown options, ROHF references and malformed amplitudes are refused
before the target is opened. Error cases include unconverged roots and X amplitudes
changed by PySCF's NTO helper. These are conversion checks, not a new claim about the
scientific accuracy of either program.

**Grids.** `python/tests/test_adapter_pyscf_grid.py` checks the grid output for water
RHF (spherical) and RKS (Cartesian) and the OH radical in UHF and ROHF on 0.15 bohr
grids. Every archive validates with no finding. The density, the spin density and the
HOMO, LUMO, lowest and β HOMO orbitals integrate within the bounds above. On sampled
points, including the densest ones near the nuclei, the stored values equal, to
float32 precision, ρ, ρ_α − ρ_β and ψ evaluated from the archive's own `basis`, density
matrices and coefficients with the Appendix A evaluator of `test_adapter_pyscf.py`.

With `shape` and `margin`, the points equal `tools.cubegen.Cube.get_coords()` to
1e-12 bohr, and the values equal `cubegen.density` and `cubegen.orbital`. The written
cube file, imported through `qvf.convert.import_cube`, has the archive's grid. A skewed
explicit grid and a small `chunk` give the same values.

**Γ-point results.** `python/tests/test_adapter_pyscf_pbc.py` checks diamond (two-atom
primitive cell, RHF and RKS/PBE) and a hydrogen atom in a 4 Å cubic box (UHF and UKS),
all with GTH-SZV, GTH-Pade and a 15³ mesh, in about 30 s. Every archive validates with
no finding. In addition:

- The lattice vectors and the fractional coordinates round-trip to 1e-12 bohr.
- `S_Γ` is computed twice: by quadrature over the cell of the lattice-summed AOs from
  the Appendix A evaluator, and by PySCF from a cell rebuilt from the archive alone
  (the structure, the basis shells, the pseudopotential labels and the mesh). The two
  agree to 2e-11 for diamond and 1e-7 for the hydrogen box. With either, the stored
  orbitals satisfy `C S_Γ Cᵀ = 1` and `tr(P S_Γ) = N`.
- The stored `overlap` equals the AO overlap without images, with unit diagonal.
- An Ewald sum written in the test reproduces `nuclear_repulsion` to 1e-13 hartree, and
  `total = electronic + nuclear_repulsion`.
- The rebuilt cell reproduces `e_tot` from the stored density to 1e-8 hartree and by a
  fresh SCF to 1e-7 hartree (observed: 2e-15).
- The charges equal PySCF's Mulliken analysis with `S_Γ`.

## Not yet covered

Planned for later: restricted-open and spin-flip response, and populations and
densities of k-point sampled calculations.

These are not mapped either:

- GTH projectors (only named, see [Periodic Γ-point calculations](#periodic-γ-point-calculations))
- spin-orbit ECP terms (omitted, see [Effective core potentials](#effective-core-potentials))
- solvent models (refused)
- GHF and relativistic two-component wavefunctions (refused)
- ghost atoms (refused)

## Next

- [From a PySCF calculation to a validated QVF archive](../tutorials/pyscf-to-qvf.md)
- [Python API reference](../api/python.md)
