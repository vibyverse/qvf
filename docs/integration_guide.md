# Integrating QVF into your quantum-chemistry code

Write QVF archives from your own quantum-chemistry program. This guide shows the
two ways to do it, the mapping of your data, and the one contract you must get
right, so that programs such as **vibe-viewer** (the reference viewer) can read
the result sections they support.

QVF is **producer-neutral**: nothing about the format is specific to vibe-qc, and
any quantum-chemistry program can write `.qvf` files.

**You need:** the output or the in-memory data of your program, and a reference
writer (Python or C++) or your own implementation of the specification. These
documents have the details:

- the QVF specification (`spec/qvf-format-spec.md`): the exact byte-level contract
- the [library guide](library_guide.md): build, link and API details of the
  reference writers
- the [ORCA integration guide](orca_integration.md): a complete worked example for a
  production program

<a id="the-whole-idea-in-one-paragraph"></a>

## How a QVF archive is built

A `.qvf` file is a ZIP archive with a mandatory `manifest.json` plus typed
JSON or binary members, with one sha256 per member. A *section* groups one or more
members under a canonical kind (`structure`, `wavefunction.gto`, `spectra.ir`,
`bands`, …) or a vendor extension (`x_<vendor>.*`). A consumer reads only the
sections it understands and reports the rest. You can therefore write a subset
today and extend it later without breaking any consumer. Producing conforming QVF
takes a few dozen lines on top of a reference writer.

<a id="two-integration-models--pick-either"></a>

## Two integration models: pick either

**A. In-process.** Link the zero-dependency C++ library (`qvf::Writer`) into
your program, or `import` the Python writer. Write the archive at the end of a run
directly from your in-memory data structures. This is best when you own the source
code and want the richest output (grids, wavefunctions) without parsing it again.

**B. Post-processor.** A small standalone program reads the *existing* output of
your program (log file, binary wavefunction file, native JSON) and calls a writer.
Your core does not change. This is the fastest way to prototype and to support a
program that you do not build yourself.

Both can produce archives that conform to the same contract. Consumers support
different subsets of sections; check the capabilities of the consumer you have in
mind. Many teams start with a post-processor and later move the hot paths
in-process.

<a id="step-1--decide-what-to-emit"></a>

## Step 1: decide what to emit

Map the outputs of your program onto canonical section kinds. The table is sorted by
*category of data*, not by program. Find your data on the left and write the kind on
the right:

| Your data | QVF target | Notes |
|---|---|---|
| Geometry (Cartesians) | `structure` | positions in Å |
| Unit cell / PBC | `structure` (`lattice_vectors`, `pbc`) | row vectors, Å; `pbc` required, `dimensionality == sum(pbc)` |
| Basis set + molecular orbital (MO) coefficients | `wavefunction.gto` | **see Step 2** |
| Basis set + Bloch orbitals at several k-points (periodic) | `wavefunction.bloch` (provisional) | complex coefficients `[n_k, n_spin, n_mo, n_ao, 2]`, energies and occupations `[n_k, n_spin, n_mo]`, fractional k-points and weights; the basis set and its normalization as in Step 2 |
| Atomic charges (Mulliken, Löwdin, Hirshfeld, IAO, CM5, CHELPG, RESP, ESP, NBO, MBIS, Bader, DDEC), spin populations, valences, Fukui indices, atomic energies, volumes, NMR shieldings, magnetic moments, per-atom gradients | `atom_properties` | one member per role: float64 `[n_atoms]`, or `[n_atoms, 3]` for the vector roles; roles outside the list are `custom.<name>` and need a `meta` member (spec § 5.7) |
| Bond orders (Mayer / Wiberg) | `bond_orders` | quantitative per-pair table |
| Normal modes | `vibrations` | frequencies cm⁻¹; `hessian_ref` names the Hessian |
| Nuclear gradient / forces, stress | `forces` | store the gradient dE/dR in hartree/bohr (forces = −gradient); stress hartree/bohr³ |
| Cartesian Hessian | `hessian` | `[3N, 3N]`, hartree/bohr², index 3·atom + xyz |
| Excited states (TDDFT, CIS, ADC, EOM-CC): energies, oscillator / rotatory strengths, transition dipoles, orbital contributions | `excited_states` | one JSON table; excitation energies in eV, dipoles in atomic units; `wavefunction_ref` names the ground-state orbitals the contributions index |
| Natural transition orbitals | `wavefunction.gto` (two per state) | `orbital_kind: "nto"`, `nto_role` `hole` / `particle`, `state_ref` + `state_index`; occupations are the pair weights |
| Transition density on a grid | `volume.transition_density` | e/bohr³, bohr grid; `excited_states_ref` + `state_index` name the state |
| Orbital, density or spin density computed from a wavefunction | `volume.orbital`, `volume.density`, `volume.spin` | `wavefunction_ref` names the `wavefunction.gto` section, `mo_index` the 0-based coefficient row of an orbital, and `spin` its channel when the wavefunction is unrestricted (spec § 5.2) |
| Dipole (restated), quadrupole, octupole, polarizability, hyperpolarizability | `properties.electric` | one JSON member `properties`; dipole debye, quadrupole debye·Å (state `convention` and `traceless`), polarizabilities atomic units; a restated dipole must equal the root `dipole_moment` to 1e-6 debye (spec § 5.13) |
| Elastic constants | `properties.elastic` | symmetric 6 × 6 `stiffness`, Voigt order xx yy zz yz xz xy, GPa; optional `compliance` (1/GPa) and moduli with their `average` (voigt, reuss or hill) |
| Dielectric tensors, Born charges, piezoelectric tensor | `properties.dielectric` | `electronic` (3 × 3, required), `ionic`, `static` = electronic + ionic; `born_charges` one 3 × 3 per atom in e; `piezoelectric` 3 × 6 in C/m² |
| IR / Raman / UV-Vis / ECD / VCD | `spectra.*` | frequency + intensity |
| NMR / EPR | `spectra.nmr` / `spectra.epr` | object-shaped payload |
| SCF convergence trace | `scf_history` | per-iteration energy / error |
| Method / basis set / functional / energy / convergence | root `provenance` | also what produced it: `software[]` (`{name, version?, url?}`), `git_commit`, `n_threads` / `n_mpi_ranks` / `n_gpus`, `started_utc` / `finished_utc` (UTC, `…Z`); typed in spec § 3.2, checked by the writers |
| Total energy, components, energies by method | root `energies` | `{value, units}` in hartree; must agree with `provenance.scf_energy` |
| Dipole, thermochemistry, constraints | root metadata | |
| Density / orbital / ESP / RDG grids | `volume.*` | bohr grid |
| Laplacian of the density | `volume.laplacian` | e/bohr⁵ |
| Vector fields (density gradient, current density, electric field) | `volume.vector` | `[nx, ny, nz, 3]`, Cartesian components |
| Complex orbitals / Bloch functions on a grid | `volume.complex` | `[nx, ny, nz, 2]`, last axis `[re, im]` |
| Densities per frame, per time step or per state | `volume.series` | `[n, nx, ny, nz]` + `axis` (`time` / `frame` / `state` / `custom`); prefer it over `reaction.path` `frame_volumes` |
| Periodic grids (CHGCAR, periodic cube) | `volume.*` with `grid.periodic` | declare `includes_endpoint` (cube style `true`, CHGCAR style `false`); the grid must span the cell |
| Optimization / IRC frames | `trajectory`, `reaction.path` | coords in Å; per-frame `energies` (hartree) as a binary member for long runs |
| Molecular dynamics (NVE / NVT / NPT / NPH) | `trajectory` (`metadata.kind` `"md"`, `ensemble`, `timestep_fs`) | coords Å (float32 allowed with `metadata.precision`); per-frame cell `lattice` in **rows, Å** (the structure convention, not `reaction.path`'s columns in bohr) with `metadata.pbc`; `velocities` Å/fs; `gradient` = dE/dR in hartree/bohr (forces = −gradient); `times` fs; `energies` hartree; `cell_volumes` Å³; `temperatures` K |
| Bands / DOS / phonons / EOS / Fermi surface | `bands`, `dos.*`, `phonon_*`, `equation_of_state`, `fermi_surface` | periodic |
| Level-of-theory references | `citations` | BibTeX bytes |
| Verbatim input + full log/output | `run.record` | UTF-8 text; `program` field names your program |
| Declarative job request (pending archive) | `job.spec` | data, never code; pair with `provenance.run_status = "pending"`; typed `structure_ref`, `solvation`, `dispersion`, `relativistic`, `scf`, `geometry`, `resources` (hints), program keywords under `options` (spec § 5.9) |
| Anything with no canonical kind | `x_<vendor>.*` | **see Step 4** |

**Start small.** For most programs, the most valuable first step is `structure` +
`wavefunction.gto` + whatever spectra you calculate + root `provenance`. Add more
kinds one after the other. The format is designed for partial support; it is not a
limitation.

**Before you share an archive**, keep computer names out of root `provenance`
(`hostname` is deprecated, spec § 3.2, and the reference writers drop it by
default). The verbatim input, log and attachments of a `run.record` typically
contain absolute paths, user names and host names; see "Sharing and sanitisation"
in spec § 5.8.

**A pending archive and its provenance.** To hand a job to a runner, write the
input `structure`, a `job.spec` and `provenance.run_status = "pending"`:

- `structure_ref` in the `job.spec` names the structure to run. This matters as
  soon as the archive holds more than one `structure`.
- A `functional` or `basis` of `null` says that the method takes none
  (Hartree-Fock has no functional, GFN2-xTB no basis set). This is not the same as
  leaving the key out, which means the default of the program (§ 5.9).
- `resources` (`n_cores`, `memory_mb`, `walltime_s`) are hints, not requirements.
- Keywords of the program belong under `options`.

When the job has run, record in `provenance` what actually produced the result:

- `software`: your program and the libraries that shaped the numbers. Keep
  computer names out of `software[].url`.
- `git_commit`: your own revision, 7 to 64 hex characters
- `n_threads`, `n_mpi_ranks` and `n_gpus`
- `started_utc` and `finished_utc`, in UTC

```python
w.add_job_spec(job_type="periodic", method="rks", functional="pbe",
               basis="pob-tzvp-rev2", kpoints=[4, 4, 1], tasks=["optimize"],
               structure_ref="slab", dispersion="d3bj",
               scf={"convergence": 1e-8, "max_iterations": 100},
               resources={"n_cores": 16, "walltime_s": 86400})
w.set_provenance(run_status="converged", git_commit="9f2b6c1d4e7a", n_threads=8,
                 software=[{"name": "my-code", "version": "1.2.3"}],
                 started_utc="2026-10-07T12:00:00Z",
                 finished_utc="2026-10-07T12:07:31Z")
```

<a id="step-2--the-wavefunction-contract-the-one-thing-to-get-right"></a>

## Step 2: the wavefunction contract (the one thing to get right)

`wavefunction.gto` carries an atom-centered Gaussian basis set and the MO
coefficients (the equivalent of Molden or GBW). It is the single most error-prone
section, for one reason: **primitive normalization**.

QVF requires contraction coefficients that apply to **`N_i`-normalized**
primitives. `N_i` is the *axial* norm of spec Appendix A.1, one factor per
shell derived from the total `l`:

```
χ(r) = Σ_i c_i · φ_i(r),   φ_i = N_i · (monomial) · exp(−α_i r²),
N_i = (2 α_i / π)^{3/4} · (4 α_i)^{l/2} / √((2l−1)!!),   l = l_x + l_y + l_z
```

For spherical shells and the axial Cartesian components this coincides with
unit normalization. For mixed Cartesian components (`pure: false` shells) it
intentionally does not; read spec Appendix A.1 again before you write those.

Some integral-engine arrays store coefficients **pre-multiplied by `N_i`**.
If you copy those numbers verbatim, the norm is applied twice. If your source uses
exactly this convention, both reference writers can divide the norm out:

```python
w.add_wavefunction_gto(shells, mo_coefficients=C, energies=eps, occupations=occ,
                       coeffs_are_libint_normalized=True)   # divide by N_i on write
```

Do not select that flag only because of the name of a program or file format. In
particular, libcint uses a radial norm and separate angular factors, so a
PySCF export needs the full map described in the [adapter guide](adapters/pyscf.md).
Check the convention of the stored coefficients against the atomic orbital (AO)
values of the program.

Also get the **AO ordering** right:

- Spherical shells run `m = −l … +l`; Cartesian shells use libint lexicographic
  order. If your program orders AOs differently for a given `l`, transform the AO
  axis before you write.
- In the Python `[n_mo, n_ao]` coefficient array, the AO axis is the **column**
  axis. A source `[n_ao, n_mo]` array must also be transposed.
- Spherical components use the signs and scale in Appendix A.2: `p = (y,z,x)`, with
  no Condon-Shortley phase.
- Apply the same basis change to overlap and density matrices.

A correct diagonal of the overlap does not prove that the signs of the components
are correct; compare orbital values at points in space as well. The
[PySCF adapter guide](adapters/pyscf.md) gives a worked map.

**Write the overlap matrix, and let the validator verify it.** Pass the AO overlap
matrix that your integral code calculated for the basis set you wrote (the AOs as
written, after any division by `N_i`) as the optional `overlap` member:

```python
w.add_wavefunction_gto(shells, mo_coefficients=C, energies=eps, occupations=occ,
                       coeffs_are_libint_normalized=True,
                       overlap=S)                          # [n_ao, n_ao]
```

Producers **SHOULD** write it. Every reference validator then recomputes the
self-overlap of each AO from `basis.json` (spec Appendix A.1, *Verifying with
`overlap`*) and compares it with the diagonal of `S`. These errors fail with
`E_NORMALIZATION`: a wrong normalization flag, an AO order that is not
Appendix A.2, or a Cartesian `d_xy` normalized on its own (diagonal 1 instead of
1/3). It is the one check that finds a normalization error when you write the
archive and not later in a rendered orbital.

As a further check, evaluate the HOMO of H₂O/STO-3G on a grid and integrate |ψ|².
The result must be ≈ 1 per spin.

**Effective core potentials (ECPs) and the electron count.** If your basis set
replaces core electrons by an ECP, write each potential as a `basis.ecp` entry
(`center`, `n_core_electrons`, `label`, and the radial terms
`c r^(n−2) exp(−α r²)` of its local part and semi-local channels; spec § 5.3).
Also state `n_electrons`, the electrons that the wavefunction describes (`Σ Z − Σ
n_core_electrons − charge`). The occupations must sum to it, and
`provenance.n_electrons`, when you write it, must agree; validators check both.

The optional members `density_matrix` (or `density_matrix_alpha` +
`density_matrix_beta`) carry the one-particle density matrix, and
`symmetry_labels` the irreducible representation of each MO.

<a id="step-3--write-then-validate"></a>

## Step 3: write, then validate

Use a reference writer (Python or C++), or implement the producer contract
yourself from the spec (§ "Producer conformance"). In both cases, **validate every
archive you produce**, and make this a part of your CI. Use the toolkit version
that the producer pins, and
[record the identity of its validator and schema](cli.md#choose-and-record-the-validator):

```sh
python qvf_reader.py your_output.qvf     # non-zero exit on any problem
```

The validator checks sha256 integrity, the byte sizes of binary members, unique
ids, the resolution of cross-references, the rules for extensions, and the
wavefunction normalization against an `overlap` member. If `jsonschema` is
installed, it also checks full conformance against the bundled
`qvf_manifest.schema.json`.

A clean report confirms the checks performed on the archive. It does not
guarantee that every consumer can execute, display or preserve every section,
or establish scientific accuracy. The [family workflow](family_workflow.md)
shows a supported pending-job path and the current consumer limits.

## Periodic systems

- `wavefunction.gto` carries molecular orbitals and the **Γ-point (k = 0)**
  crystalline orbitals over the GTO basis set of the cell. Orbitals at several
  k-points (or one k-point other than Γ) go into **`wavefunction.bloch`** (spec
  § 5.3.1): the same `basis` payload, a `kpoints` payload (fractional
  reciprocal-lattice coordinates, integration weights summing to 1), complex
  `mo_coefficients` `[n_k, n_spin, n_mo, n_ao, 2]` and per-k `energies`
  (hartree) and `occupations`. The Bloch sum is
  φ_μk(r) = N^(−1/2) Σ_T e^{+ik·T} χ_μ(r − T); if your code uses the opposite
  phase sign, or puts the atom position into the phase, convert the
  coefficients before you write them. The kind is **provisional**: it was promoted
  before two producers supported it, and it becomes final when a second producer
  ships it. A periodic Gaussian program that adopts it would meet this need.
  k-resolved density matrices, spinor Bloch orbitals and non-Gaussian basis sets
  have no canonical kind yet; use a vendor section for those.
- Use `bands` (k-path eigenvalues), `dos.total` / `dos.projected`,
  `fermi_surface`, `phonon_bands` / `phonon_dos`, and `equation_of_state` for the
  usual periodic analyses. Densities and potentials go through `volume.*` grids.
- A grid that samples the cell declares `periodic` and `includes_endpoint`
  (spec § 5.2). Cube files repeat the first plane as the last
  (`includes_endpoint: true`, the default: `voxel_vectors[a] × (shape[a] − 1)`
  is lattice vector `a`); CHGCAR files do not (`includes_endpoint: false`:
  `voxel_vectors[a] × shape[a]` is). Write what your points are; the
  validator checks the span against the structure's cell, and consumers drop
  the duplicated plane when they tile a cube-style grid.
- The cell is stored in two conventions (`structure.lattice_vectors`: rows, Å;
  `reaction.path.lattice`: columns, bohr), so convert between them; see "Lattice
  conventions" in spec § 4.3 and the `Lattice` helper in the writer libraries.

## Several structures, several steps, and archive metadata

An archive may hold more than one `structure`, for example an ensemble, or the
start and end geometries of a workflow. These fields of a section say how it is
connected (spec § 4.1):

- `structure_ref`: the structure that the result belongs to
- `run_ref`: the `run.record` of the program run that produced it
- `group`: a free label (`"step 2: frequencies"`) that lets a viewer show related
  sections together

The validator rejects a reference that names a section of the wrong kind. The
`structure_ref` of a section takes precedence over the one inside a
`wavefunction.gto` `basis` payload, so keep the two equal. The writers set these
fields on a section that was already added, so no `add_*` call changes:

```python
w.annotate_section(rho, structure_ref=h2o, run_ref=run, group="water")
```

The optional root `metadata` block describes the archive itself: `title`,
`authors`, `license` (an SPDX identifier such as `"CC-BY-4.0"`), `doi`,
`keywords`, `derived_from`, and the `created_utc` / `uuid` pair that identifies
it (spec § 3.5). The reference writers add `created_utc` and a random `uuid` by
default. Pass `auto_metadata=False` (C++: `w.auto_metadata = false`) when you
need a manifest that is the same on every run, as for test fixtures. Leave out the
`email` and `affiliation` of authors unless the person asks for them, because
archives get shared.

## Suggesting how the file opens

The optional root `viewer_defaults` object carries hints for viewers (spec
§ 3.4):

- `auto_open` lists the sections to show first.
- `bookmarks` holds camera bookmarks.
- `camera` is the camera to open with (the camera of a bookmark).
- `crossfade` names two volume sections to blend (`{"a", "b", "blend"}`).
- Every other key is a section id. Its value suggests how that section is drawn:
  `isovalue`, `colormap`, `opacity` and `replication`; for a `volume.*` or
  `basis.ao` section also `render` and `transfer_function`; and for a `bands` or
  `dos.*` section also `energy_window`, the `[min, max]` range in eV relative to the
  Fermi level over which it is first plotted.

Hints are suggestions. A consumer may ignore any of them and never refuses an
archive because of a malformed one. A wrong hint therefore costs you the look you
wanted, not the archive.

This spin density opens as a volume, with a diverging palette and both lobes
visible:

```python
spin = w.add_volume("volume.spin", spin_density, origin, voxel_vectors,
                    section_id="spin")
w.set_viewer_defaults({
    spin: {
        "render": "volume",                  # "isosurface" is the default
        "transfer_function": {
            "range": [-0.02, 0.02],          # in the section's data units
            "color": [[-0.02, 0.23, 0.30, 0.75], [0.0, 0.95, 0.95, 0.95],
                      [0.02, 0.71, 0.02, 0.15]],                 # [x, r, g, b]
            "opacity": [[-0.02, 0.5], [-0.002, 0.0],
                        [0.002, 0.0], [0.02, 0.5]],              # [x, a]
            "colormap": "custom",            # draw these colour nodes as given
        },
    },
})
```

Without `"colormap": "custom"` the palette follows the section's `colormap`
hint. Never give a section the id `auto_open`, `bookmarks`, `camera` or
`crossfade`.

In an all-electron band structure, the core states would squeeze the valence region
into a few pixels. This one opens on the valence region, at a saved camera:

```python
bands = w.add_bands(kpath, eigenvalues)        # eigenvalues in eV
w.set_viewer_defaults({
    "camera": {"position": [0.0, -12.0, 4.0], "focal_point": [0.0, 0.0, 0.0],
               "view_up": [0.0, 0.0, 1.0], "view_angle": 30.0},
    bands: {"energy_window": [-15.0, 10.0]},   # eV relative to the Fermi level
})
```

## Several molecules, a reaction scheme and a picture

An archive can hold several species, such as the reactants and products of
a reaction:

- **Species:** the section object of each `structure` says which molecule it is,
  with its `charge`, `multiplicity`, `name`, `smiles`, `inchi` and `inchikey`. Its
  `label` is the compound number (spec § 5.1).
- **Scheme:** a `reaction.scheme` section relates the structures as the steps of a
  scheme (§ 5.14).
- **Picture:** a `preview` section carries a thumbnail that file managers show
  (§ 5.15).
- **Jobs:** several `job.spec` sections, each naming its structure, ask for one
  calculation per species. Each `run.record` names the job it ran with `job_ref`
  (§ 5.9).
- **Connectivity** belongs to one structure. Write it as the structure's own
  `bonds` member, or give a standalone `bonds` section the `structure_ref` of its
  structure (`add_bonds(pairs, structure_ref=...)`). Without one, a `bonds` section
  belongs to the first structure of the archive (§ 5.1).

The [library guide](library_guide.md#sketch-documents-species-schemes-pictures-and-job-sets)
shows the calls.

## Declaring the file type

A program that opens or saves `.qvf` files declares the type the same way as
every other (spec § 2.4): the extension `.qvf`, the media type
`application/vnd.vibe-qc.qvf+zip`, and on macOS the Uniform Type Identifier
`com.vibe-qc.qvf`. Copy the declarations in [`spec/file-type/`](../spec/file-type/)
unchanged: `qvf-uti.plist` holds the dictionary for `Info.plist`
(`UTImportedTypeDeclarations`, or `UTExportedTypeDeclarations` in the one
application that exports it) and `qvf-mime.xml` the shared-mime-info
definition for Linux desktops.

<a id="step-4--extending-qvf-for-code-specific-data"></a>

## Step 4: extending QVF for code-specific data

If your data has no canonical kind, do not force it into a kind that does not fit.
Use the **vendor namespace**: you define a kind `x_<yourcode>.<name>` and declare it
in the root `extensions` block:

```python
w.set_extensions({"x_yourcode": {"version": "1.0", "critical": False}})
w.add_vendor_section("x_yourcode.my_analysis", json_members={"...": ...},
                     critical=False)   # false: consumers may skip it and still open the file
```

Keep `critical: false` unless the section changes how the rest of the file must
be interpreted. When two independent programs write the same vendor kind with a
stable shape, it becomes a candidate for **promotion to a canonical kind** through
the lightweight registry process (spec § 5.7). That is exactly how EPR became
the canonical `spectra.epr` kind. This path is open to you if a payload that you
need is common enough to belong in the standard.

## Becoming an officially supported producer

The QVF project wants more producers:

1. **Write valid QVF** for your common outputs and validate it in your CI.
2. **Certify your program yourself** against the
   [conformance suite](../conformance/README.md). It is a language-agnostic set of
   frozen reference archives, expected decoded values and a runner. To certify a
   consumer, run the checks over the corpus. To certify a producer, write the same
   logical calculations with your program and check that they decode to the expected
   values. In this way you can *prove* that your program is a "conforming producer",
   and not only assert it.
3. **Get listed.** Once your program writes conforming archives, vibe-viewer can
   officially support your output. Contact the project: your program is then added
   to the list of supported producers and, if useful, gets a worked integration
   guide (like the [ORCA integration guide](orca_integration.md)).
4. **Promote what you need.** If you rely on a vendor kind, or if a canonical kind
   lacks a field, tell the project. The format grows with its producers.

Also contact the project if your program has a **native output format** that you want
vibe-viewer to read directly, in addition to QVF.

## Calling the writer from other languages

- **Python**: `from qvf import Writer, Reader, Editor`. Install the toolkit's
  `python/` directory or `qvf-writer[numpy,validate]` for numeric convenience
  operations and full JSON Schema checks. The core uses only the standard library
  and works without either extra. The existing imports `qvf_writer` and
  `qvf_reader` and the `qvf-validate` command remain available. If you copy the
  toolkit into your program, keep the entire `qvf` package and its schema; the
  top-level compatibility modules alone are not standalone implementations.
- **C++**: link the static library; `#include "qvf/qvf.hpp"`. Zero external
  dependencies, C++17.
- **C / Fortran / others**: use the bundled **C ABI** (`qvf/qvf_c.h`). It is a stable
  `extern "C"` interface over one opaque handle (`qvf_create`, `qvf_add_structure`,
  …, `qvf_write`, `qvf_destroy`), with nested payloads passed as JSON strings.
  Fortran calls it via `ISO_C_BINDING` `bind(C)` interfaces. See the library
  guide's "C and Fortran" section and `cpp/examples/write_h2o_c.c`.

## Worked examples

- [ORCA integration guide](orca_integration.md): GBW → wavefunction (with the
  normalization caveat), parsing of spectra, EPR, scalar properties.
- `python/examples/write_h2o.py` and `cpp/examples/write_h2o.cpp` in this toolkit
  use the reference writers. They are complete producers that you can run and copy
  from.

<a id="a-note-for-pyscf-style-python-codes"></a>

### PySCF and similar Python programs

Toolkit 0.7.0 includes `qvf.adapters.pyscf` (toolkit v0.6.0 does not). From
a checkout at the v0.7.0 tag or later, install it with
`python -m pip install 'python/[pyscf,validate]'`. One call to
`write_scf(mf, "result.qvf")` writes a molecular SCF or DFT result, including
orbitals, overlap, densities and populations. See the
[PySCF adapter guide](adapters/pyscf.md).
For closed-shell TDA/TDHF/TDDFT results, `write_td(td, "result.qvf")` adds
linked states, UV-visible sticks and, for singlet TDA, paired natural transition
orbitals (NTOs). It keeps the SCF reference distinct from the excitation method.

The adapter also shows why a producer based on libcint needs more than
`coeffs_are_libint_normalized=True`. libcint folds the radial norm
`gto_norm(l, α) = N_i · √(4π/(2l+1))`, not `N_i`, into its coefficients,
and its s and p functions and its spherical transform carry the matching
angular factor. Dividing by `N_i` alone therefore leaves every s and p AO and
every spherical AO off by a constant factor per `l`, and the spherical `p`
shell is still in PySCF's `x, y, z` order. Orbitals copied that way look
plausible but are wrong; the AO map of the adapter corrects both.
