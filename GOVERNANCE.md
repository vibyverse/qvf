# QVF governance

QVF (the *Quantum Visualization Format*) is an **open standard** for
quantum-chemistry visualization and analysis data. This document describes how
the format is stewarded, versioned, and evolved, so that adopters can rely on it
as a stable, multi-vendor interchange format rather than a single code's captive
output.

## Origin and stewardship

QVF was **created by the [vibe-qc](https://vibe-qc.com) project** and is
**stewarded by it**. That origin is a matter of record, not something the format
hides: vibe-qc designed the container model, the section-kind vocabulary, and the
reference implementations, and it maintains the specification and the JSON
Schema.

Stewardship here means the vibe-qc maintainer is the current custodian of the
spec and registry — merging changes, cutting versions, and arbitrating the
vendor→canonical promotion process. It does **not** mean the format is
vibe-qc-specific:

- The **specification and reference implementations are Apache-2.0** (this
  toolkit), so anyone can implement a producer or consumer,
  including in a proprietary code, with no obligation back to vibe-qc.
- The format is **producer-neutral by design**: `source.program` names any code,
  and no canonical section kind is vibe-qc-specific. vibe-qc's own
  non-standard data lives under its `x_vibeqc.*` vendor namespace, exactly like
  any other adopter's.
- Governance decisions are made **in the open** (spec + schema + registry are
  public and versioned), and the process below is the same for everyone.

As independent adopters ship QVF, stewardship is intended to broaden — see
"Evolving the governance" below.

### QVF in the vibe-qc family

Within the family of programs the steward maintains — vibe-qc (the
calculations), vibe-viewer (the viewer), vibe-sketcher (the structure and reaction
sketcher), vibe-scheduler (the job queue) and this toolkit — **QVF is the standard
format**. Each program reads and writes it natively, and the programs exchange
data through it: what one saves, the others open, each for what it does.
vibe-viewer shows what vibe-sketcher and vibe-qc save, and vibe-sketcher draws the
molecules of a vibe-viewer or vibe-qc archive. Other formats (XYZ, PDB, CIF,
SDF, cube, Molden, KET, program inputs and outputs) remain welcome as imports
and exports beside it, never as the format the programs hand each other.

The family has no privilege in the format: its programs follow the same
specification and consumer rules (spec § 8) as every other producer and
consumer, put their own data in their vendor namespaces (`x_vibeqc`,
`x_vibesketch`), and bring a question the format does not answer to the
specification instead of agreeing on it privately. A gap one program meets in
another's archive is a bug of the program or a gap of the specification, and
is fixed where it belongs.

**This repository is the single source of the format** (decided 2026-10-15,
[decision](#2026-10-15--one-source-for-the-format-what-the-family-already-writes-and-reads-11)).
The specification, the JSON Schema, the registry and the reference
validators change only here. Each program of the family pins
one qvf release tag, in one place. Any copy it vendors, such as the schema or
spec text, is byte-identical to that tag's file, and the program's CI checks
it against a clone of the tag. No program keeps a derived or edited schema;
that includes the withdrawn `qvf_version` 2, which consumers read by spec
§ 3.1 rather than with a v2 schema of their own. A field a program needs is
proposed here first and released before the program writes it.

## What is under governance

1. The **specification** (`spec/qvf-format-spec.md`) and the machine-readable
   **JSON Schema** (`spec/qvf_manifest.schema.json`), which is the single source
   of truth for the manifest contract.
2. The **registry** (`registry.json`) of canonical section kinds and registered
   vendor namespaces.
3. The **versioning policy** and the **vendor→canonical promotion process**.

## Versioning policy

- `qvf_version` is an integer in every manifest. **v1 = `1`.** It changes only on
  a **breaking** change (a removed kind, a required-member change, an
  incompatible unit change). A consumer that only understands `qvf_version = 1`
  must refuse a file with a higher version.
- The format grows **additively within a major version**: new canonical kinds and
  new *optional* members may be added without bumping `qvf_version`. Consumers
  detect capability by supported-kind checking and the `extensions` block, not by
  a minor-version number.
- The schema `$id` carries the major version
  (`https://vibe-qc.org/spec/qvf/1/manifest.schema.json`).
- Changes to the format are recorded in the toolkit's [`CHANGELOG.md`](CHANGELOG.md)
  and reflected in `registry.json`.

## Version history and decisions

Governance decisions that affect the on-disk contract are recorded here, in the
open. Recording a mistake is part of the process working, not evidence against it.

### 2026-12-17: The JavaScript suite reader and a nesting limit (#52)

**Status.** Developed under the maintainer's approval of 2026-12-17 to
continue QVF for the suite (vibyverse/qvf#52). A companion contract of the
family like #50: no QVF kind, member, unit, finding code or `qvf_version`
changes.

**Decision.** `js/vibyverse_suite.cjs` is the second reference reader of
`vibyverse.suite/1`, for the Electron main processes, which vendor it
byte-identically like the Python reader. It is CommonJS because both main
processes `require` their modules, and an ES module can import it too. Where
the two readers could differ, the Python reader's behaviour is the contract
and a parity test holds the JavaScript one to it: member order as written in
the text (objects are parsed into ordered maps), unknown members reported by
code point order, path lengths counted in code points, Python's path joining
for the standard locations, and links followed as `os.path.realpath` does.
Writing the twin showed that Python's JSON parser decides deep nesting by its
own recursion limit, which differs between versions. Specification § 1 now
fixes a limit of 64 levels, which RFC 8259 § 9 permits; a manifest that nests
deeper is `not-json` in every reader. It only changes the code for documents
that were refused already, because a valid manifest nests four levels.

### 2026-12-17: The Vibyverse suite manifest (#50)

**Status.** Approved by the maintainer on 2026-12-17 for implementation in
this repository (vibyverse/qvf#50). The suite manifest is a companion
contract of the family, not part of the QVF format: no kind, member, unit,
finding code or `qvf_version` changes. It is kept here because QVF is the
family's exchange format and this repository already holds the contracts the
programs share and vendor byte-identically.

**Decision.** `vibyverse-suite.json` with schema `vibyverse.suite/1`
(`spec/vibyverse-suite-spec.md`, `spec/vibyverse_suite.schema.json`) and its
reference reader `python/vibyverse_suite.py`, which every program vendors
unchanged from the QVF tag it pins. Where the request left a choice, the
reading taken is the conservative one:

- The document is closed and the identifier carries only a major version: an
  unknown member is invalid, and any change, an optional member included, is
  a new major version, which readers of version 1 refuse. Additional
  components are admitted in the form of the four required ones, so a new
  program needs no new version.
- "Missing components" means one of the four programs is absent: a combined
  installation holds all four. A build with only some of them (a trial of
  the build) carries no manifest.
- Paths use `/` on every platform and are written in plain form: no `.` or
  `..` segment, no backslash, colon or control character. A path must exist
  and, with symbolic links followed, stay inside the root; the interpreter,
  commands and scheduler configuration are files, an application a file or a
  directory.
- The standard locations are searched in the order the request lists them
  (on macOS and Linux the system location first, on Windows the per-user
  one), and a refused candidate is passed over for the next.

### 2026-12-10: Surfaces sampled at points: solvation cavities (#49)

**Status.** Accepted as provisional by the maintainer on 2026-12-10 under
"Change process" (vibyverse/qvf#49). The maintainer's answer to "may I
implement qvf#43–#49 and record them as accepted provisional kinds for a
following qvf release?" was: "Yes, accept and implement". One new canonical
kind, `surface.points`, added directly because a reference consumer needs it
(vibe-viewer draws the cavity of a continuum solvation model coloured by the
screening charge density and its σ-profile) and no carrier exists: no
released kind holds points with per-point values (`atom_properties` is per
atom, `volume.*` are grids, dummy atoms in a `structure` break its formula,
and `x_orca` is reserved for ORCA itself). The kind is appended to
`registry.json` `canonical_kinds`, so no existing kind moves, with
`"status": "provisional"` in `promotions`. The open questions of the request
were settled by the proposer, conservatively and additively, and stay open
for the provisional period. No release carries the kind yet.

**Proposal.** `surface.points` (spec § 5.20). The section `structure_ref` is
required (the schema requires it; § 4.1 resolves it). Members:

- `points` (required, float64 [n_points, 3], Å, Cartesian in the frame of
  the structure; n_points is its leading dimension);
- per point, each optional and float64 [n_points]: `areas_angstrom2` (Å²),
  `charge` (e), `charge_corrected` (e), `potential` (hartree / e),
  `switching` and `weight` (dimensionless), and `custom.<name>` roles
  described in `meta.custom`; `atom_index` (int32 or int64 [n_points],
  0-based atoms of the structure);
- `meta` (required, JSON, `$defs/SurfacePointsMetaPayload`, strict):
  `purpose` (required: `solvation_cavity`, or `other` with `description`),
  `component` (`solute` or `solvent`), `surface_type` (`vdw`, `sas`, `ses`,
  `isodensity`, `other`, `x_`), `model` (`cpcm`, `cosmo`, `smd`, `cosmo_rs`,
  `iefpcm`, `ddcosmo`, `alpb`, `x_`; required for a cavity), `solvent`,
  `epsilon` (> 0, absent for a conductor reference), `charge_scheme`
  (`point`, `gaussian`), `charge_scaling` (`scaled` required, `factor`,
  `epsilon_function`; required for a cavity), `atom_radii_angstrom`,
  `total_area_angstrom2`, `volume_angstrom3`, `surface_charge_e`,
  `corrected_surface_charge_e` and `custom`.

Rules JSON Schema cannot express, checked by the Python, C++, JavaScript and
Rust validators (no finding code is added): every per-point member is
[n_points] (`E_MEMBER_MALFORMED`); every area is finite and positive
(`E_MEMBER_MALFORMED`); every `atom_index` names an atom of the section's
structure (`E_MEMBER_MALFORMED`); `meta.atom_radii_angstrom` has one entry
per atom of it (`E_PAYLOAD_SCHEMA`); every `custom.<name>` member has its
`meta.custom` entry (`E_MEMBER_MALFORMED`, as for `atom_properties`). A
missing `structure_ref` is `E_SCHEMA`, an unresolved one
`E_REF_UNRESOLVED`, by existing rules. **No `qvf_version` bump.**

**Decisions taken as proposer, and why.**

* *Name and scope (open question 1): `surface.points`, any point-sampled
  surface, with `meta.purpose`.* The geometry and the per-point values do
  not depend on solvation, and an electrostatic potential sampled on an
  isodensity surface has the same shape. Only `solvation_cavity` is
  specified now; `other` must describe itself. A solvation-only kind would
  need a second kind for the next such surface.
* *Positions in Å.* Every position in the frame of a structure is in Å in
  QVF (§ 4.3); bohr is used only for grid origins and voxel vectors. Areas
  in Å², the radii in Å. A converter of ORCA's `.cpcm` converts from bohr.
  Units are fixed by the member roles and field names, as for the other
  recent kinds; the vocabulary gains no name.
* *Triangle faces (open question 2): left for later.* A list of triangles
  over `points` would be the wrong model for the cases the request names:
  GEPOL tesserae have vertices of their own, distinct from the
  representative points that carry the charges, and a Hirshfeld or
  isodensity mesh carries values on its vertices but no segment areas or
  charges. Whether a mesh becomes a `faces` member of this kind or a kind
  of its own is better decided with a producer of meshes at hand; no
  producer of the request writes triangles.
* *σ (open question 3): no role.* σ = q / A follows from `charge` and
  `areas_angstrom2`; a stored copy could disagree with them.
* *Solvation energies (open question 4): in the root `energies`.* The
  dielectric energy is a contribution to the calculation's energy, which
  `energies.components.solvation` (§ 3.6) already names; finer terms (the
  outlying-charge correction) are `x_` components there. The surface
  section carries totals of the surface itself (area, volume, charge), not
  energies. A COSMO-RS solvent's energy belongs to another calculation and
  has no place in this archive's root; a later revision may add one.
* *Two cavities (open question 5): two sections with roles.* A COSMO-RS job
  writes one `surface.points` section per cavity, each with its own
  `structure_ref` (the solvent's own `structure` section) and
  `meta.component` (`solute` or `solvent`), tied by `group`. The released
  section field `component` stays a display hint and is not given a
  meaning.
* *Charge scaling is stated, not assumed.* `charge_scaling.scaled` is
  required for a cavity because producers differ: ORCA writes the charges
  unscaled by f(ε) (checked on real ORCA 7.0.0 and 6.1.1 `.cpcm` files, as
  the request states).
* *The sums are not checked by validators.* The request checked on real
  ORCA files that the charges sum to the printed surface charge, the areas
  to the header area, and the corrected charges to zero. A validator check
  would need a new warning code, and a producer's totals are its own; the
  spec says a producer SHOULD make them agree. Areas must be positive: a
  segment of zero or negative area has no σ.
* *Lebedev weight, switching function, Gaussian exponent.* `weight` and
  `switching` have roles because the request lists them for ORCA; the
  Gaussian exponent (`G_width`) has none, because its unit after
  conversion depends on the charge model, and is a `custom.` role meanwhile.
* *ORCA facts.* The `.cpcm` columns map to `points`, `areas_angstrom2`,
  `potential`, `charge`, `weight`, `switching` and `atom_index`;
  `.cpcm_corr` to `charge_corrected`; `.orcacosmo` holds both for a COSMO-RS
  cavity. These come from the request, which read real ORCA 7.0.0 and 6.1.1
  files of water CPCM, SMD and COSMO-RS jobs; the files are not public
  fixtures, so the corpus uses synthetic values, and no converter is part
  of this change.

**Open questions, kept for the provisional period.** (a) The name and the
vocabulary of `purpose`, `surface_type` and `model`. (b) Triangulated
surfaces and their vertex arrays. (c) A per-cavity energy for a solvent
cavity of COSMO-RS. (d) A role for the Gaussian exponent. (e) Whether the
sums should be checked, with which warning code. (f) Vector per-point
values (surface normals, field components).

**Compatibility.** Additive: a new kind, appended so no existing kind
moves; every archive valid before stays valid. Producers: the Python
`add_surface_points(points, structure_ref=, purpose=, areas_angstrom2=,
atom_index=, charge=, charge_corrected=, potential=, switching=, weight=,
custom=, model=, …)`, which refuses a section that breaks a rule; the
generated typed kind `SurfacePoints` in C++ and Rust, the generated C entry
point `qvf_writer_add_surface_points` with its Fortran binding, and the
JavaScript writer through `addSection`. The corpus gains
`surface_points_cavities.qvf` (synthetic values: a CPCM cavity of a single
atom and the two cavities of a COSMO-RS job) and 24 negative archives
named `surface_points_*`.

### 2026-12-10: Magnetic properties: the magnetizability (#47)

**Status.** Accepted as provisional by the maintainer on 2026-12-10 under
"Change process" (vibyverse/qvf#47). The maintainer's answer to "may I
implement qvf#43–#49 and record them as accepted provisional kinds for a
following qvf release?" was: "Yes, accept and implement". One new canonical
kind, `properties.magnetic`, and one new unit name, `e2_bohr2_per_me`, added
directly because a reference consumer needs them (vibe-viewer lists the
magnetizability of ORCA 7, Dalton, CFOUR and PySCF results and compares
archives) and no carrier exists. The kind is appended to `registry.json`
`canonical_kinds`, so no existing kind moves, with `"status": "provisional"`
in `promotions`; the unit name is appended to `$defs/UnitName` and the
table of spec § 4.3. The open questions of the request were settled by the
proposer, conservatively and additively, and stay open for the provisional
period. No release carries the kind yet.

**Proposal.** `properties.magnetic` (spec § 5.13), one strict JSON member
`properties` (`$defs/MagneticPropertiesPayload`) with the required block
`magnetizability` (`$defs/Magnetizability`, strict) and an optional `units`
object that may restate the fixed units:

- `tensor` (3 × 3, required), the total χ_ab = −∂²E/∂B_a∂B_b at B = 0;
  `tensor_form` (required): `raw` or `symmetrized`; `convention` (required,
  the single value `minus_d2e_db2`, which states the sign);
- `gauge` (required): `giao`, `common_origin`, `igauge`, `csgt` or an `x_`
  name; `origin` (a conventional name or a Vec3 in bohr), required for
  `common_origin`;
- two optional pairs of parts, at most one of them: `diamagnetic` and
  `paramagnetic` (not with `giao`), or `explicit` and `response`;
- `isotropic`, `principal_values` (ascending), `principal_axes` (rows the
  unit eigenvectors; only with `principal_values`).

The schema enforces the required fields, the pairs (`dependentRequired`),
one split at most, `origin` for `common_origin` and no dia/para split with
GIAOs. Three rules it cannot express are checked by the Python, C++,
JavaScript and Rust validators as `E_MEMBER_MALFORMED`, as the rules of the
other property kinds are, each within 1e-6 of the tensor's largest absolute
entry: a `symmetrized` tensor is symmetric; each pair sums to `tensor`;
`isotropic` is one third of the trace. No finding code is added. **No
`qvf_version` bump.**

**Decisions taken as proposer, and why.**

* *Unit (open question 1): a named unit.* The spec's unit rules allow a
  new name as an additive change (§ 9 item 7 lists missing magnetic units)
  and the property kinds name every fixed unit with a unit name, so the
  proposal adds `e2_bohr2_per_me`, the atomic unit e² a₀² / mₑ, rather than
  fixing the unit by field name (`tensor_au`, as `spectra.mossbauer` does)
  or converting to SI. Its SI value is stated exactly as the combination
  e² a₀² / mₑ = 7.8910366008 × 10⁻²⁹ J T⁻² (CODATA 2018, 1 J T⁻² =
  1 C² m² kg⁻¹), with the cgs molar conversion (≈ 4.7521 × 10⁻⁶ cm³ mol⁻¹
  per atomic unit) as a note for display. The name follows the compound
  rule except that `me`, the electron mass, is a constant rather than a unit
  name; spec § 4.3 records it as the second exception after
  `esu2_cm2_e-40`, and the spelling test admits it. Programs print the
  atomic unit, so producers convert nothing.
* *Which split (open question 2): fields named by what was computed.* With
  GIAOs, ORCA prints the explicit second-order and the first-order response
  terms and files them as `mag_DSO` and `mag_PSO`; that split is not the
  common-origin diamagnetic/paramagnetic one. Keeping dia/para with the
  gauge "stating their meaning" would let a converter claim a physical
  split it did not compute, so the two splits are separate fields:
  `explicit`/`response` for GIAO terms, `diamagnetic`/`paramagnetic` for a
  split with a fixed origin per orbital set, which the schema refuses with
  `giao`. **Unconfirmed**: that `mag_DSO + mag_PSO = mag_Tot` in an ORCA
  7.0.0 property file, the unit strings ORCA prints, what `mag_matrix`
  holds, and the gauge-origin statement. No ORCA 7.0.0 magnetizability file
  has been seen; the mapping is from the request (the manual), and the sum
  rule is the definition of a split. A converter checks it on real files.
  **Corrected on 2026-12-24** from a real ORCA 7.0.0 run (water, PBE/def2-SVP,
  #47): `mag_DSO` and `mag_PSO` are 1 × 3 contributions to the principal
  values, not tensors, and sum to `mag_Tot`; the columns of `orientation` are
  the principal axes; no unit string is written; the output states GIAO. They
  therefore do not fill `explicit` and `response`, and the specification no
  longer says so. Only this sentence changed: no field, rule or finding code
  did.
* *Raw or symmetric (open question 3): either, stated.* `tensor_form` says
  which the payload holds, and only a `symmetrized` tensor must be
  symmetric (an error rather than the warning the request suggested,
  because a symmetric part is symmetric by construction, and a raw tensor
  is exempt). Storing both forms in one payload is left open.
* *One kind for magnetic properties (open question 4).* The payload is
  strict and has one block now; the rotational g tensor and
  nucleus-independent shieldings would be further blocks of the same kind,
  each added additively. A generic named-tensor kind would carry no
  physics and was not taken.
* *`principal_values` ascending, axes orthonormal* are stated but not
  checked: a check would need a new warning code for a convention that
  consumers can recompute from the tensor.
* *No `frequency`*: ORCA, Dalton and CFOUR compute the static
  magnetizability; a frequency field is additive later.

**Open questions, kept for the provisional period.** (a) The ORCA 7.0.0
mapping above. (b) The unit name's spelling (`e2_bohr2_per_me` against,
say, `au_magnetizability`), and whether `j_per_t2` should be added for
experimental values. (c) Raw and symmetric tensors together. (d) Further
magnetic properties as blocks of this kind. (e) Checking principal values
and axes against the tensor.

**Compatibility.** Additive: a new kind and a new unit name, appended so no
existing kind or unit moves; every archive valid before stays valid.
Producers: the Python `add_magnetic_properties(tensor, gauge=,
tensor_form=, origin=, explicit=, response=, diamagnetic=, paramagnetic=,
isotropic=, principal_values=, principal_axes=, structure_ref=)`, which
refuses a payload that breaks a rule; the generated typed kind
`PropertiesMagnetic` in C++ and Rust, the generated C entry point
`qvf_writer_add_properties_magnetic` with its Fortran binding, and the
JavaScript writer through `addSection` and `addJson`. The corpus gains
`properties_magnetic.qvf` (synthetic values: a GIAO tensor with its
explicit and response terms and a raw common-origin tensor with its dia
and para parts) and 14 negative archives named `properties_magnetic_*`.

### 2026-12-10: Anharmonic vibrational data (VPT2) (#45)

**Status.** Accepted as provisional by the maintainer on 2026-12-10 under
"Change process" (vibyverse/qvf#45). The maintainer's answer to "may I
implement qvf#43–#49 and record them as accepted provisional kinds for a
following qvf release?" was: "Yes, accept and implement". This is an
extension of two released definitions with new *optional* fields, not a new
kind: `$defs/VibrationsMetadataPayload` gains `anharmonic` and
`$defs/SpectrumPeak.assignment` gains `modes`. The additions are accepted as
the text, schema, corpus and implementation on the branch describe them and
are provisional for the period in which the kinds of #43–#49 are: a later
revision may still change them additively. The open questions of the
request were settled by the proposer, conservatively and additively, as
below, and stay open for that period. No release carries the fields yet.

**Proposal.**

1. `anharmonic` (`$defs/VibrationsAnharmonic`, strict) in the typed-open
   `vibrations` `metadata` payload: `method` (required: `vpt2`, `gvpt2`,
   `vscf`, `vci` or an `x_` name) and at least one of `fundamentals`
   ((number or null)[n_modes], cm⁻¹), `constants` (the symmetric
   n_modes × n_modes matrix x_ij, cm⁻¹, null for a pair not treated),
   `bands` and `zpve` (`{value, units}`); optionally
   `fundamental_ir_intensities` ((number or null)[n_modes], km·mol⁻¹),
   `resonances` (`$defs/AnharmonicResonance`: `type` `fermi`,
   `darling_dennison` or `x_`; `modes`, two or more distinct indices) and
   `thresholds_cm` (the producer's thresholds by its own names, cm⁻¹).
   A band (`$defs/AnharmonicBand`, strict) is `modes` (required,
   `$defs/VibrationalQuantum`: `{mode_index, quanta ≥ 1}`),
   `wavenumber_cm` (required), `ir_intensity_km_mol` (number or null) and
   `label`. `frequencies` stays harmonic.
2. `assignment.modes` on a spectrum peak: the same `{mode_index, quanta}`
   list, so a peak of an IR or Raman spectrum names 2ν3 or ν1 + ν3. A peak
   carries `mode_index` or `modes`, not both (schema: `not` both required).
3. Rules that JSON Schema cannot express, checked by the Python, C++,
   JavaScript and Rust validators and reported as `E_PAYLOAD_SCHEMA` (no
   finding code is added), with n_modes the leading dimension of the
   section's `displacements` shape: `fundamentals` and
   `fundamental_ir_intensities` have n_modes entries; `constants` is
   n_modes × n_modes and symmetric (both `null`, or within
   1e-6 × max(1, |x_ij|, |x_ji|) cm⁻¹); a mode whose harmonic frequency is
   negative (imaginary) has a `null` fundamental; every band and resonance
   mode index is below n_modes; a band lists each mode once and has two or
   more quanta; a peak's `assignment.modes` lists each mode once. **No
   `qvf_version` bump.**

**Decisions taken as proposer, and why.**

* *Mode numbering (open question 1).* The format is defined in terms of the
  section's own modes: every index is 0-based in the order of
  `displacements`. A producer maps its own numbering. **The ORCA mapping is
  unconfirmed**: the request saw only an ORCA 6.1.1 output, which counts
  bands' modes from 0, and whether that count includes the six (five)
  translations and rotations that the `.hess` lists must be read off a real
  ORCA 7.0.0 VPT2 output and `.vpt2` file, which the request says are still
  needed. No converter is part of this change, so nothing depends on it yet.
* *The convention of the constants* is stated, E(v) = E₀ + Σ ω_i (v_i + ½)
  + Σ_{i≤j} x_ij (v_i + ½)(v_j + ½), with x_ij stored at both [i][j] and
  [j][i]. Programs differ by factors of ½ on the off-diagonal terms; a
  producer converts. Which convention ORCA prints is unconfirmed.
* *Rotational and vibration-rotation constants, centrifugal distortion,
  vibrationally averaged properties (open question 2)* are left out. They
  are properties of the molecule rather than of its modes, the use case of
  the request (fundamentals beside the harmonic modes, overtone and
  combination bands as sticks) does not need them, and they would need a
  rotational-constant unit and an axis convention of their own. A later
  additive block or property kind can carry them; the strict block refuses
  them meanwhile, so no unchecked spelling settles in.
* *ORCA's "eps" column (open question 3)* is not stored: its meaning (a
  molar absorption coefficient?) is unconfirmed without a real ORCA 7.0.0
  file, and the band's IR intensity in km·mol⁻¹ is the quantity the
  spectrum kinds already use. A field can be added once the column is
  known.
* *In `vibrations`, not a separate kind (open question 4).* The anharmonic
  values are per mode of one section and are read beside its harmonic
  frequencies; a separate kind would need a `vibrations_ref` and a rule
  tying its mode count to another section.
* *`null` entries.* A mode or pair the method did not treat is `null`,
  which differs from zero; an imaginary mode's fundamental must be `null`
  because VPT2 has no anharmonic fundamental for it.
* *`zpve` takes any energy unit* through `{value, units}`; VPT2 programs
  print it in cm⁻¹ or hartree. It is not compared with
  `energies.components.zpve`, which may be harmonic.
* *Whether a peak's modes exist is not checked*, as for `mode_index`: a
  spectrum does not name its `vibrations` section, and an archive may hold
  several.

**Open questions, kept for the provisional period.** (a) The ORCA mode
numbering and the convention of its x_ij (above). (b) The "eps" column.
(c) Rotational constants and averaged properties: a block here or a kind of
their own. (d) A typed list of resonance types beyond Fermi and
Darling-Dennison (Coriolis, 1-1). (e) Whether a band should also carry its
harmonic wavenumber and the variational mixing coefficients of a GVPT2
polyad. (f) Whether `mode_index` together with `modes` should be allowed
when they agree, instead of refused.

**Compatibility.** Additive: both definitions are typed-open, so an archive
valid before stays valid unless it already used the key `anharmonic` in a
`vibrations` payload, or `modes` in a peak assignment, with another shape;
no frozen positive, negative or legacy archive does. The Python writer's
`add_vibrations` and `add_spectrum` refuse a payload that breaks the rules;
the generated C++ and Rust typed records gain the fields. The corpus gains
`vibrations_anharmonic.qvf` (synthetic values: the bands follow from chosen
ω_i and x_ij by the term values above) and 22 negative archives named
`vibrations_anharmonic_*` and `spectrum_peak_*`.

### 2026-12-10: Spectrum sampling, line shapes and two-dimensional spectra (#44, #48)

**Status.** Accepted as provisional by the maintainer on 2026-12-10 under
"Change process" (vibyverse/qvf#44 and #48). Asked "may I implement
qvf#43–#49 and record them as accepted provisional kinds for a following
qvf release?", the maintainer answered: "Yes, accept and implement". Two
changes follow: optional fields of the released one-dimensional
`$defs/SpectrumPayload` with one unit name (#44), and one new kind,
`spectra.2d`, entered as provisional (#48). The open questions of both
requests stay open for the provisional period; this record settles them
as the proposer, conservatively and additively, and says how below. No
release carries the changes yet: producers write them once a toolkit
release includes them. **No `qvf_version` bump.**

**#44: what a one-dimensional spectrum's points are.**

1. `sampling` (optional): `lines` (each point a transition; `broadening`
   recommends a display line shape), `curve` (the points sample a
   continuous function; `broadening` is the line shape already applied,
   and a consumer must not broaden again) or `histogram` (the content of
   adjacent bins of one width centred at the x values; a consumer must not
   broaden). A curve or a histogram has at least two points (schema) with
   strictly monotonic x values, increasing or decreasing, and a
   histogram's steps are equal within a relative 1e-6 of the first. The
   validators check the order and the spacing as `E_PAYLOAD_SCHEMA`, as
   they check the one-length rule.
2. `broadening.type` gains `voigt` and `pseudo_voigt`, the names
   `profile.function` of `diffraction.powder` uses (§ 5.17). `voigt`
   requires `fwhm_gaussian` and `fwhm_lorentzian` (both > 0, allowed only
   for `voigt`), with `fwhm` optional and informative; `pseudo_voigt` is
   η L + (1 − η) G of one FWHM and requires `eta` (in [0, 1], allowed only
   for `pseudo_voigt`) and `fwhm`. Every width is a FWHM; the spec gives
   the conversions from a half width and from a Gaussian σ, and the
   Olivero-Longbothum approximation of the total Voigt width as
   information.
3. The unit name `angstrom2` (area, 1 Å² = 10⁻²⁰ m²), appended to the
   vocabulary of § 4.3, so a σ-profile can declare its y unit. Additive
   under § 9 item 10.

**#48: `spectra.2d`.** Binary members `x` (incident energy) and `y`
(emission energy or energy transfer), float64 [n], and `intensities`
float64 [n_x, n_y], row-major over (x, y); a strict JSON `metadata`
payload, `$defs/Spectrum2DPayload`: `x_axis` (`quantity`
`incident_energy`), `y_axis` (`quantity` `emission_energy` or
`energy_transfer`, the flag the request asks for), each with
`energy_shift_ev` and a strict `broadening` of the one-dimensional
vocabulary in eV; `intensity` (`arbitrary` or `normalized`); the optional
`technique` (`rixs`, `rxes`), `xray` (`$defs/XraySpectrumBlock` without its
`intensity`), `states_ref` and `temperature_k`. The section field
`component` is `total`, `direct` or `interference` (absent: `total`), and
the planes of one calculation share `group`. All energies are in eV, fixed
by the kind. Validators check the shape [len(x), len(y)] and that both axes
are finite and strictly monotonic (`E_MEMBER_MALFORMED`), and that
`states_ref` names an `excited_states` section (`E_REF_UNRESOLVED`).

**Cuts.** A one-dimensional section that is a cut through a plane names it
in an optional `cut` block of `SpectrumPayload`, `$defs/SpectrumCut`,
strict: `plane_ref` (a `spectra.2d` section, checked as
`E_REF_UNRESOLVED`), `fixed_axis` (`x` or `y`), `type` (`slice` at `at_ev`,
or `integrated` over the fixed axis, with an optional `range_ev`). A cut
along the emission energy is `spectra.xes`, along the incident energy
`spectra.xas`, along the energy transfer `spectra.generic` in eV; all are
`sampling: curve`.

**Decisions taken as the proposer, and why.** Each choice keeps today's
archives valid with their meaning and leaves the alternative open as a
later additive change.

* *Absent `sampling` (#44 question 1).* Not stated, for every kind, with no
  default. A default of `lines` for IR, Raman and VCD would assign a
  meaning to archives that never claimed one; some of them hold broadened
  envelopes. The spec says so explicitly, and producers should write the
  field.
* *Non-uniform histograms (question 2).* Not carried: a histogram's bins
  have one width, checked by the validators. `bin_edges` can be added
  later without changing a valid archive; allowing non-uniform bins now
  and forbidding them later could not.
* *Several y columns (question 3).* One section per column, sharing
  `group`, the section field `component` naming the column; the spec
  recommends `total`, `fc`, `ht`, `order_1`, `order_2`, `x`, `y`, `z` and
  leaves the field free text. No `series` field, so a consumer that knows
  one column per section reads every new archive.
* *Optical emission (question 4).* Fluorescence and phosphorescence go in
  `spectra.generic` with a label naming the process. A `uvvis.process`
  field would let an existing consumer, which ignores the field, draw an
  emission spectrum as absorption. A kind or field for emission is left
  for later.
* *Energy-dependent widths (question 5).* No width model and no
  `type: other`: such a curve is `sampling: curve` without widths (and may
  describe its model in an `x_` key), which already stops a second
  broadening.
* *σ-profiles (question 6).* `spectra.generic` with `sampling: histogram`,
  σ in `c_per_m2` (converted exactly from e/Å²), areas in `angstrom2`. No
  kind of its own, and no `e_per_angstrom2`, which the request names as a
  convenience only.
* *The line-shape fields are refused outside their type.* `fwhm_gaussian`,
  `fwhm_lorentzian` and `eta` were not defined before, so the restriction
  rejects no archive that used them with a meaning; the request proposes it
  for the two Voigt widths, and `eta` follows for symmetry.
* *Binary members for planes (#48 question 1).* As `scan.surface` and
  every other gridded member: planes hold 10⁴ to 10⁶ values.
* *Cuts (question 2).* Separate one-dimensional sections with the `cut`
  block, not a member of the plane: existing consumers of `spectra.xes`
  and `spectra.xas` read them unchanged. The per-state contributions of
  ORCA's cut files are further cut sections with labels; a
  `contributions` member is left for later.
* *Grids (question 3).* Non-uniform axes need nothing (they are stored
  explicitly); a plane against the emission energy and one against the
  energy transfer are two sections, each declaring its y quantity.
* *Name (question 4).* `spectra.2d`, as the task and the request propose;
  the x axis is fixed to the incident energy for now, so another use (2D
  IR, 2D electronic spectra) is an additive widening of the quantity
  enumerations.
* *Units fixed in eV, no `cm-1` declaration.* One unit per axis needs no
  declaration; a producer converts. A declared unit can be added later.
* *`intensity` without cross sections.* A RIXS cross section is doubly
  differential and its unit is not settled; `arbitrary` and `normalized`
  cover the producers named.
* *Group checks not added.* One plane per component in a group and
  total = direct + interference are SHOULD rules, not checked: a warning
  would need a new finding code, which is a separate decision.
* *No new finding code.* Every new rule reports an existing code.

**Unconfirmed (no real ORCA 7.0.0 file seen).** The mappings in § 5.4
follow the ORCA manual as quoted in the requests. Not confirmed: the header
line of an ESD `.spectrum` file with `UNIT NM` or `EV`; the column count
of headerless `orca_mapspc` `.dat` and `.stk` files for modes other than
ABS; the file names with several roots or laser energies; the `.sigmap`
layout of COSMO-RS σ-profiles; the column layout of the RIXS plane files
(x, y, I triples or a matrix); the header lines of the cut files; which
axis each integrated cut file integrates over; and the units printed with
the axis options. The format is defined without depending on any of them;
a converter confirms them on a real file before it writes these fields.

**Sources.** Voigt width approximation: J. J. Olivero, R. L. Longbothum,
*J. Quant. Spectrosc. Radiat. Transfer* **17**, 233 (1977),
doi:10.1016/0022-4073(77)90161-3. FWHM of a Gaussian, 2 √(2 ln 2) σ. The
ORCA manual sections on the ESD module, `orca_mapspc` and RIXS, as cited in
vibyverse/qvf#44 and #48.

**Compatibility.** Additive: every archive that was valid stays valid with
the same meaning (the new rules apply only to the new fields), and every
frozen positive, negative and legacy archive keeps its verdict. Readers
that do not know `spectra.2d` treat it by the unsupported-kind rules.
Producers: Python `add_spectrum` checks `sampling`, the line shapes and
`cut`, and gains `component` and `group`; `add_spectrum_2d(x, y,
intensities, y_quantity=, intensity=, component=, …)` writes a plane; the
generated typed kind `Spectra2D` in C++ and Rust, the generated C entry
point `qvf_writer_add_spectra_2d` and its Fortran binding; the
JavaScript writer through `addSection`, `addJson` and `addBinary`. The
generator of the typed C++ kinds now keeps the common section fields out
of a kind's own fields (only `spectra.2d` redefines one). Validators:
Python, C++, JavaScript and Rust. The corpus gains
`spectrum_sampling_vibronic.qvf`, `spectrum_sigma_profile.qvf`,
`spectra_2d_rixs_planes.qvf` and `spectra_2d_emission_axis.qvf` with
synthetic values, and the negative corpus 46 archives named
`spectrum_*` and `spectra_2d_*`, one per rule.

**Registry.** `spectra.2d` is appended to `canonical_kinds`, with
`"status": "provisional"` in `promotions`. The changes enter
`CHANGELOG.md` through their `changelog.d` fragment.

### 2026-12-10: Ghost atoms and named atom regions on `structure` (#43, #46)

**Status.** Accepted as provisional by the maintainer on 2026-12-10 under
"Change process" (vibyverse/qvf#43 and #46). Asked "may I implement
qvf#43–#49 and record them as accepted provisional kinds for a following
qvf release?", the maintainer answered: "Yes, accept and implement". Both
requests extend the released `structure` payload with optional fields, so
they were done together. The fields are accepted as the text, schema,
corpus and implementation of this change describe them, for a qvf release
after 0.9.2; they are provisional, so a later revision may still change
them additively. The open questions of the requests were settled by the
proposer, conservatively and additively, as recorded below; they stay open
for the provisional period.

**Decision.**

1. **Ghost atoms** (spec § 5.1, *Ghost atoms*; #43). `$defs/StructureAtom`
   gains the optional boolean `ghost`. A ghost atom keeps its `symbol` and
   `atomic_number` (they select its basis), contributes no nuclear charge
   and no electrons, and is left out of the electron count of
   `E_CHARGE_MULTIPLICITY`, the nuclear repulsion, the formula and the
   chemical identity (`charge`, `multiplicity`, `name`, the line
   notations). A consumer infers no bond to a ghost; explicit `bonds` to a
   ghost stay valid. A ghost stays an atom for every index (bonds, regions,
   per-atom properties, forces, basis centres).
2. **Named atom regions** (spec § 5.1, *Named atom regions*; #46, after the
   sketch of #33 item 6 in the 2026-12-09 electrochemistry record).
   `$defs/StructurePayload` gains the optional `regions`, at least one row
   of the new strict `$defs/StructureRegion` (keys beginning `x_` allowed):
   `name` (required, unique in the structure), `role` (required: `qm`,
   `qm2`, `mm`, `active`, `link`, `fragment`, the #33 roles `interface`,
   `site`, `adsorbate`, `lead`, `other`, or an `x_` name), `atoms`
   (required, at least one, unique 0-based indices), and the optional
   `label`, `charge`, `multiplicity` and `boundary_bonds` (pairs `[i, j]`,
   only on a `link` region, enforced by the schema). Regions may overlap;
   no atom is in two of the layers `qm`, `qm2` and `mm`.
3. **Energy-decomposition fragments** (spec § 5.16).
   `$defs/DecompositionFragment` gains the optional `region`, the name of a
   region of the section's structure; the fragment's `atoms` stay required
   and must equal the region's as a set.
4. **Validation.** Beyond the schema, the Python, C++, JavaScript and Rust
   validators check: the sum of atomic numbers without ghosts
   (`E_CHARGE_MULTIPLICITY`); region indices in `atoms` and
   `boundary_bonds` address atoms of the payload, names are unique, no atom
   is in two layers, a cut bond joins two different atoms and its second
   atom is one of its region's (`E_MEMBER_MALFORMED`); a fragment's
   `region` names a region (`E_REF_UNRESOLVED`, references level) whose
   atoms equal the fragment's (`E_MEMBER_MALFORMED`). Two new **warnings**
   (Appendix B, appended after `W_DOS_CHANNELS_EMPTY`):
   `W_REGION_LINK_BOUNDARY`, a cut bond whose first atom is in no `qm` or
   `qm2` region, and `W_REGION_ACTIVE_FROZEN`, an atom of an `active`
   region that the root `constraints.frozen_atoms` also lists, checked only
   in an archive with exactly one `structure` section. **No `qvf_version`
   bump.**

**Why a per-atom boolean, not an index list (#43).** The request offered a
per-atom boolean array or an integer index list `ghost_atoms`. The format
carries it as a per-atom field, `ghost` on each atom, which is that
boolean array stored with its atoms:

* it cannot fall out of step with its atom. A writer that reorders, adds or
  removes atoms, and does not know the field, keeps it on the right atom;
  an index list (or a parallel array) beside `atoms` would silently point
  at other atoms. The schema already makes this argument for `b_factor`
  against the section-level `b_factors`;
* it needs no length or index rule and so no further finding;
* the other per-atom properties (`hetero`, `occupancy`, `adp`,
  `disorder_group`) are atom fields, and #46 keeps ghosts a per-atom
  property rather than a region;
* ORCA's `ghostAtoms` is already per atom, so the mapping is direct; and a
  consumer that does not know the field reads a real atom, as before.

**The open questions of #46, settled by the proposer.**

1. *In the payload or beside `bonds`; trajectories and edits.* In the
   payload, as the #33 sketch has it: the indices address the payload's
   atoms and travel with them, and a writer that rewrites the atoms has the
   regions in front of it. A trajectory whose section names a structure
   with `structure_ref` has that structure's regions in every frame;
   regions that change along a trajectory are not provided. A writer that
   changes the number or order of atoms rewrites or drops `regions`, as for
   the site map of `structure.symmetry`.
2. *Link atoms.* Both descriptions, each in the structure where the atoms
   are: in a structure that holds the link atoms (ORCA's QM subsystem,
   `<base>_QM.xyz`) a `link` region lists them; in the whole system a
   `link` region lists the replaced atoms of the lower layer, and
   `boundary_bonds` the cut bonds, first atom on the quantum side. Link-atom
   positions are not stored in the whole system: they belong to the QM
   subsystem, written as a second structure. This is the smaller addition,
   and storing them later is additive.
3. *A fragment naming a region.* Yes, optionally, with `atoms` still
   required and equal to the region's, so that a reader that ignores
   `region` loses nothing and the two can never disagree.
4. *Layers of an embedded-cluster model* (IONIC-CRYSTAL-QMMM: point
   charges, capped ECPs). `x_` names for now, for example
   `x_orca.point_charges`; no role is added until a second producer shows
   the vocabulary.

**Other decisions made in the proposal, and why.**

* *Errors and warnings.* The fields are new, so their rules can be errors
  without rejecting any archive that validates today. The two warnings are
  the two rules the request asked to be warnings: an `active` atom that is
  also frozen, and a cut bond whose first atom is not quantum. The second
  accepts a `qm2` atom as well as a `qm` one, because a three-layer model
  also cuts bonds between `qm2` and `mm`.
* *Frozen atoms only with one structure.* Root blocks name no structure
  (§ 4.1, *The first structure*: the rule chooses what to show and changes
  no reference), so `constraints.frozen_atoms` is compared with the
  `active` regions only where its structure is unambiguous.
* *The layer rule across all regions.* Several regions may have one role
  (two `qm` islands, several `fragment` regions); the disjointness of
  layers holds between regions of different layer roles.
* *Charge and multiplicity of a region are informational.* A QM region's
  calculation usually includes link atoms that the whole system does not
  hold, so its electron count cannot be checked against the region's atoms
  without false errors.
* *Strict rows, at least one region, at least one atom.* An empty
  `regions` states nothing and is refused rather than allowed; relaxing it
  later is additive, tightening it would not be.
* *Cut-bond checks on `link` regions only.* `boundary_bonds` on another role
  is the schema's finding, so a validator without a schema engine does not
  report a second, derived defect.
* *An unresolved fragment `region` is `E_REF_UNRESOLVED`*, as the other
  names that point into another section's payload (`state_index`,
  `pair_index`) are.
* *No registry change.* This extends a canonical kind with optional fields
  (Change process: no `qvf_version` bump) and adds no kind; the registry
  lists kinds. The fields are marked provisional in the spec instead.

**Evidence and what is unconfirmed.** The facts about ORCA are those the
requests state and were not checked against an ORCA 7.0.0 output or manual
for this record: ghost atoms written `N:` or `N:(2)`, `orca_2json`'s
per-geometry `ghostAtoms` array, ZA 0 and mass 0 in the printed
coordinates; the `%qmmm` keywords `QMAtoms`, `QM2Atoms`, `ActiveAtoms`,
`OptRegion_FixedAtoms`, the PDB occupancy (1 QM, 0 MM, 2 QM2) and B-factor
(1 active) columns, the `<base>.pdb` and `<base>_QM.xyz` files, and the
IONIC-CRYSTAL-QMMM occupancy layers. The real ORCA 7.0.0 ghost files that
#43 names (in vibe-viewer's test data) were not read. #46 states that an
ORCA 7.0.0 QM/MM job is still needed to confirm the printed region lists
(numbered from 0), the stored `<base>.pdb` columns and the link atoms of
`<base>_QM.xyz`; that remains unconfirmed, and no file layout is defined
here. The corpus geometries are synthetic: water with a ghost hydroxyl and
Li⁺ beside a ghost NH₃ (the shape of the #43 job, not its coordinates),
ethanol with a water as a QM/MM system and its QM subsystem, and a water
dimer whose decomposition fragments name its regions.

**Compatibility.** Additive: every archive that was valid stays valid with
the same meaning, and every frozen positive, negative and legacy archive
keeps its verdict. Because the atom and payload objects are open, an
archive could already carry a `ghost` key on an atom or a `regions` key in
the payload with another meaning; such an archive would now be checked
against the new definitions. None is known to the proposer: the
reference writers and converters of this repository write neither key, and
#43 states that vibe-viewer imports ghosts as ordinary atoms and adds no
private field. Producers: the Python `add_structure` passes `ghost` through,
leaves ghosts out of its charge check and takes `regions=`, refusing the
error rules; the JavaScript `addStructure` does the same with the option
`regions`; the generated C++ and Rust typed models gain
`StructureAtom::ghost`, `StructureRegion`, `StructurePayload::regions` and
`DecompositionFragment::region`. Consumers: draw ghosts distinctly or hide
them; a consumer that ignores the fields reads real atoms and no regions.
Validator authors: `W_REGION_ACTIVE_FROZEN` and `W_REGION_LINK_BOUNDARY`
are appended after `W_DOS_CHANNELS_EMPTY`. The corpus gains
`structure_ghost_atoms.qvf`, `structure_qmmm_regions.qvf` and
`energy_decomposition_regions.qvf`, and 21 negative archives
(`structure_ghost_*`, `region_*`, `regions_empty`,
`energy_decomposition_fragment_region_*`), two of them warning-only.

**Registry.** No entry changes. The change enters `CHANGELOG.md` through
its `changelog.d` fragment.

**Questions for the maintainer** (open for the provisional period).
(a) The per-atom `ghost` field rather than an index list. (b) The role
vocabulary, and whether `other` should require a `label`. (c) Both
link-atom descriptions, and no link-atom positions in the whole system.
(d) Whether a region's `charge` and `multiplicity` should be checked
against its atoms where no link atoms are involved. (e) Whether
`W_REGION_ACTIVE_FROZEN` should also apply to the first structure of an
archive with several, and whether either warning should become an error.
(f) Whether `regions` and `ghost` should also exist on the atoms of a
trajectory's own `metadata`. (g) Whether `qm`, `qm2` and `mm` should, when
present, cover every atom.

### 2026-12-09: A `dos.projected` section without a channel (#42)

**Status.** Accepted by the maintainer on 2026-12-10 under "Change process"
(vibyverse/qvf#42), as the warning `W_DOS_CHANNELS_EMPTY` implemented on
`main` (the maintainer's answer: "Accept both", for this record and the
electrochemistry kinds). It adds a finding code, which is a public contract
change. The questions at the end of this record were not settled one by one
and stay open; changing the warning into an error would need a new decision.

**Finding.** Every reference validator accepted a `dos.projected` section
that carries no channel, without a finding. Checked on 2026-12-09 with the
Python, C++, JavaScript and Rust validators: a section with `channels: []`
beside two rows of `projections`, one with `projections` of shape `[0, 3]`,
and one of shape `[2, 0, 3]` were all valid with no finding.

**What the released text says.** The schema's `SectionDOSProjected` makes
`channels` an optional array with no `minItems`, and
`DOSProjectedProjections` bounds only the rank of `shape` (2 or 3); a
binary member's `shape` is a list of non-negative integers, so an extent of
0 is legal (spec § 4.2). Spec § 5.6 lists `channels` among the optional
section fields, says it holds "one label object per row of `projections`,
in row order", and that every item field is optional. Nothing in § 5.6 or
§ 6 requires a channel, and no validator compares the length of `channels`
with the channel axis. The text therefore does not require at least one
channel: an archive without one conforms to the released contract.

**Decision proposed.** A projected DOS without a channel holds no projected
data, and a validator now says so, as the new **warning**
`W_DOS_CHANNELS_EMPTY` (Appendix B): a `dos.projected` section whose
`channels` is an empty array, or whose `projections` has a channel axis of
length 0 (`[0, n_points]` or `[n_spin, 0, n_points]`). The finding points
at `/sections/i/channels` or at the `projections` member spec. The Python,
C++, JavaScript and Rust validators run it as a semantic check, with or
without the JSON Schema check. Spec § 5.6, § 6 and Appendix B state the
rule; § 6 now names it among the warnings. The negative corpus gains three
warning-only archives: `dos_projected_channels_empty.qvf`,
`dos_projected_no_channel_rows.qvf` and
`dos_projected_spin_no_channel_rows.qvf`. **No `qvf_version` bump**, no
schema or registry change, and no package version change.

**Why a warning and not an error.** The versioning policy lets the format
grow additively within a major version, and the compatibility commitments
keep a released kind's required members unchanged. The earlier records that
added an error to a released kind did so where the text already stated the
rule: the 2026-11-04 record on the data unit of a volume grid
(`E_UNIT_CONTRADICTED`) rests on § 4.3 calling the contradiction an error
before the check existed, and the 2026-10-07 hardening record rejected only
archives without a well-defined reading while keeping orphans valid as
warnings. Here the text sets no minimum, so an error would be a new
requirement on a released kind and would reject archives that validate
today. A warning reports the defect and changes no verdict, as
`W_ORPHAN_MEMBER` and `W_UNIT_UNKNOWN` do.

**Why a new code.** Appendix B gives a new check a new code; codes are
added, never renamed. No existing warning describes this, and
`E_MEMBER_MALFORMED` is an error.

**Compatibility.** Producers: an archive with channels, or with
`projections` and no `channels` field, is unchanged. An archive without a
channel stays valid and now carries one warning per defect. Consumers: no
change. Validator authors: `W_DOS_CHANNELS_EMPTY` is appended after
`E_SUM_RULE`, so the generated code order is unchanged for the earlier
codes. Every positive, negative and legacy corpus archive keeps its
verdict, and no positive or legacy archive produces the new warning.

**Registry.** No entry changes. The change enters `CHANGELOG.md` through
its `changelog.d` fragment.

**Questions for the maintainer.** (a) Whether the finding stays a warning,
or a projected DOS without a channel becomes an error (`minItems: 1` on
`channels` and a minimum extent on the channel axis). That would tighten a
released kind and needs the maintainer's view on whether such archives
ever had a meaningful reading. (b) Whether the code name and its scope
(both forms, one code) stand. (c) Whether a `channels` array whose length
differs from the channel axis of `projections` should be reported. § 5.6
describes one object per row, but no validator checks it and this record
does not add that check. (d) Whether the same rule should cover the
`channels` of `bands.kpath`, `dos.coop`, `dos.cohp` and `phonon_dos`,
which this record leaves alone.

### 2026-12-09: CP2K projected-DOS importer (#41)

The Unreleased Python converter gains `cp2k-pdos`, an importer for the
`.pdos` files of the CP2K print key FORCE_EVAL/DFT/PRINT/PDOS. It writes
existing kinds only: `dos.projected`, `dos.total`, `bands`, optionally a
copied `structure`, and `provenance.software` and `fermi_energy_ev`.

A `.pdos` file is a list of states (eigenvalue in hartree, occupation, one
projection weight per angular-momentum column), not a curve. The released
text decides what the importer may store. Spec § 5.6 defines the members
of `dos.projected` and `dos.total` as an `energies` grid `[n_points]` in
eV referenced to E_F at 0 and values in states/eV on that grid, and the
section fields `smearing` and `smearing_type` describe a broadening
applied to them; neither kind has a member for discrete states. The
importer therefore broadens each state with a normalised Gaussian. The
broadening is the importer's own, an explicit option (standard deviation
0.1 eV by default, grid spacing a fifth of it, range from the eigenvalues
plus five widths), and it is recorded in `smearing`, `smearing_type` and
the report. A state counts once per file row; closed-shell curves are not
doubled for spin.

The states themselves are kept where a released member holds them:
`bands` carries `eigenvalues` `[n_spin, n_k, n_bands]` in eV on the
absolute scale, `occupations` in electrons and fat-band `projections`
with `kpath.channels`, so the states are written as a `bands` section
with one k-point, values as printed. No member was added for this. The
k-point is not named because the files do not state it, and when the two
spin files list different numbers of states, which `bands` cannot hold,
the section is omitted and the report says so.

The policy of the earlier converters holds. Spin is read from `ALPHA_` or
`BETA_` in the file name, the only place CP2K states it. A channel has no
`atom` index: a kind's column sums over its atoms and an LDOS file counts
its atoms without naming them. Neither DOS kind requires a
`structure_ref` (spec § 4.1), so without a geometry source the archive has
no structure. Files of different runs are refused. For a spin-polarised
run whose files state two `E(Fermi)` values, the one energy zero the
kinds allow is the higher value, and the report gives both.

One gap is recorded, not filled: the format has no member for discrete
projected states of a calculation that is not described by k-points, nor
for spin channels with different state counts. Whether that needs a
member is a question for a later proposal, not for a converter.

This is an additive converter API, not a new on-disk contract. QVF v1, the
schema, registry, generated tables, validators, finding codes and
conformance corpus are unchanged; a toolkit release remains separate. The
importer is tested on unmodified CP2K 2024.1 files and, since a follow-up
of the same day, on files cut from a real CP2K 2026.2 run. That version
writes `E(Fermi)` on its own line, an `E(HOCO)` line and a `Total` column;
the importer reads both layouts by what the header lines say. `Total` is
the sum of a row's projections: it is checked and not stored. `E(HOCO)` is
reported and not stored, and the energy zero remains `E(Fermi)`, which is
what spec § 5.6 references the energies to. For 2026.2 no `COMPONENTS`,
`&LDOS` or spin-polarised file was available, so its naming of those is
not assumed. See the
[CP2K projected DOS](docs/converters.md#cp2k-projected-dos-pdos-files-unreleased)
section of the converter guide.

### 2026-12-09: Electrochemical series and impedance spectra

**Status.** Accepted as provisional by the maintainer on 2026-12-10 under
"Change process" (vibyverse/qvf#33; the maintainer's answer: "Accept both",
for this record and the `dos.projected` warning): two new canonical kinds,
added directly because a reference consumer needs them (vibe-viewer compares
calculated and measured electrochemistry and reads results only through
released QVF) and no carrier exists. The kinds are accepted as the text,
schema, corpus and implementation on `main` describe them. They stay
provisional, so a later revision may still change them under the usual
rules; the decisions below were not settled one by one and stay open for the
provisional period.

**Proposal.** Two kinds, each with one strict JSON member (spec § 5.19),
appended to `registry.json` `canonical_kinds` so that no existing kind
changes its position, with `"status": "provisional"` in `promotions`. The
section `structure_ref` is optional, by the existing mechanism.

1. **`electrochemistry.series`**, member `series`
   (`$defs/ElectrochemistrySeriesPayload`). Required: `origin` (`measured`
   or `calculated`), `axis`, `value`, `x`, `y`.
   - `axis`: `quantity` required (`potential` V, `time` s, `ph`,
     `scan_rate` V/s, `concentration` mol/L, `temperature` K); `species`,
     required for `concentration` and refused otherwise.
   - `value`: `quantity` required (`current` A, `current_density` A/cm²,
     `current_per_mass` A/g, `potential` V, `capacitance` F,
     `capacitance_per_area` F/cm², `capacitance_per_mass` F/g);
     `sign_convention` (`anodic_positive` or `cathodic_positive`), required
     for the three currents and refused otherwise; `potential_kind` (`peak`,
     `half_wave`, `formal`, `equilibrium`, `onset`, `other`), required for
     `potential` and refused otherwise; `definition`, required for `onset`
     and `other`; `normalization` (`$defs/ElectrochemistryNormalization`:
     `basis` required, `geometric_area`, `electrochemically_active_area` or
     `mass`; `area_cm2`, `mass_g`, `description`), required for the
     quantities per area (with an area basis) and per mass (with `mass`) and
     refused otherwise.
   - Optional: `uncertainties` (≥ 0), `technique` (`cyclic_voltammetry`,
     `linear_sweep_voltammetry`, `square_wave_voltammetry`,
     `differential_pulse_voltammetry`, `chronoamperometry`,
     `steady_state_polarization`, `other` with the then required
     `technique_label`), `reference`, `conditions`, `settings`,
     `processing`, `source`, `calculation`, `fits`.
   - `settings`: `scan_rate_v_per_s`, `frequency_hz`, `amplitude_v`,
     `step_potential_v` (each > 0 or `null`), `applied_potential_v` (number
     or `null`), `cycle` (≥ 1), `ir_compensation` (`state` required: `none`,
     `applied`, `unknown`; `fraction` 0 to 1; `resistance_ohm` ≥ 0).
2. **`electrochemistry.impedance`**, member `impedance`
   (`$defs/ElectrochemistryImpedancePayload`). Required: `origin`,
   `impedance` (`quantity` required, `impedance` in Ω or
   `area_specific_impedance` in Ω·cm² with the then required
   `normalization`; `imaginary_convention` required, `im_z` or
   `minus_im_z`), `frequencies_hz` (each > 0), `z_real`, `z_imaginary`.
   Optional: `perturbation` (`mode` required, `potentiostatic` or
   `galvanostatic`; `amplitude_v`, `amplitude_a`, each > 0 or `null`;
   `amplitude_convention` `peak`, `rms` or `peak_to_peak`; `dc_potential_v`,
   `dc_current_a`, number or `null`; `at_open_circuit`), `reference`,
   `conditions`, `processing`, `source`, `calculation`, `fits`.
3. Shared definitions, all strict:
   - `$defs/ElectrochemistryReference`: `electrode` required (`she`, `rhe`,
     `sce`, `ag_agcl`, `hg_hgo`, `hg_hg2so4`, `ferrocene`, `lithium`,
     `pseudo`, `two_electrode`, `other`); `filling_solution`; `label`,
     required for `pseudo` and `other`; `potential_vs_she_v`;
     `converted_from` (`electrode` required; `filling_solution`, `label`,
     `offset_v`, `ph`, `description`).
   - `$defs/ElectrochemistryConditions`, every field optional and nullable:
     `ph`, `temperature_k` (> 0), `electrolyte`,
     `electrolyte_concentration_mol_per_l` (≥ 0), `solvent`, `analyte`,
     `analyte_concentration_mol_per_l` (≥ 0), `working_electrode`,
     `counter_electrode`, `atmosphere`, `rotation_rate_rpm` (≥ 0).
   - `$defs/ElectrochemistryProcessing`: `state` required (`raw`,
     `processed`, `unknown`); `steps` (`type` required, eleven names;
     `description`), required for `processed` and refused otherwise.
   - `$defs/ElectrochemistrySource`: at least one of `doi`, `dataset`,
     `citation`, `description`; `locator`, `digitized`, `instrument`,
     `sample`, `measured_on`.
   - `$defs/ElectrochemistryCalculation`: `basis` required
     (`first_principles`, `model`, `fit`); `method`, `solvation`,
     `description`; `potential_reference` (`model` required:
     `absolute_potential` with the then required `absolute_potential_v`,
     `computational_hydrogen_electrode`, `reference_couple` with the then
     required `couple`, `other`; `description`).
   - `$defs/ElectrochemistryFit`: `model` (`linear`, `equivalent_circuit`,
     `other`), `origin` (`reported` or `producer`), `expression`,
     `parameters` (rows `name`, `value`, `unit`, all required;
     `uncertainty`, `fixed`, `description`) and `range` (`min`, `max`, each
     a number or `null`), all required; `circuit`, required for
     `equivalent_circuit` and refused otherwise; `r_squared`, `chi_squared`,
     `source`, `label`, `description`.
4. Conditional rules, all in the payload definitions: a measured payload
   requires `source` and `processing` (a series also `technique`, a
   spectrum `perturbation`) and refuses `calculation`; a calculated one
   requires `calculation`. `reference` is required when the axis or the
   value of a series is a potential or its `settings.applied_potential_v`
   is a number, and when a spectrum's `perturbation.dc_potential_v` is a
   number. A payload against `rhe` requires `conditions.ph` as a number, or
   `reference.converted_from`, or (a series) a pH axis. A sweep
   (`cyclic_voltammetry`, `linear_sweep_voltammetry`) requires
   `settings.scan_rate_v_per_s` unless the scan rate is the axis; a
   square-wave voltammogram `frequency_hz`, `amplitude_v` and
   `step_potential_v`; a chronoamperometry trace `applied_potential_v`; a
   potentiostatic spectrum `amplitude_v` and a galvanostatic one
   `amplitude_a`; each as a number or as `null`. A series whose value is a
   potential and whose calculation is from first principles requires
   `calculation.potential_reference`.
5. One rule that JSON Schema cannot express is checked by the four
   reference validators and reported as `E_PAYLOAD_SCHEMA`, as the length
   rules of spectra, powder patterns and pore size distributions are: `x`,
   `y` and `uncertainties` of a series have one length, and so have
   `frequencies_hz`, `z_real` and `z_imaginary` of a spectrum. No finding
   code is added. **No `qvf_version` bump.**

**The items of #33, one by one.**

1. *Measured or calculated identity, source, technique, treatment.*
   Included: `origin`, `source`, `technique`, `processing`, as above. "Digitized
   from a figure" is `source.digitized`; "fitted" is a `fits` entry, or
   `calculation.basis: fit` for a curve sampled from a fit. Transport series
   are not covered (item 8).
2. *Potential scale.* Included: `reference` with `filling_solution`, and
   `calculation.potential_reference` with the absolute potential used. The
   absolute potential is required only for the `absolute_potential` model,
   because the computational hydrogen electrode and a reference couple use
   none.
3. *Kind of potential.* Included as the required `value.potential_kind`. The
   issue names four kinds; `onset` and `other` are added, each with a
   required `definition`, so that a producer with another potential does not
   mislabel it as one of the four.
4. *Conditions and technique settings, unknown distinct from omitted.*
   Included. Unknown is JSON `null`; an absent field is not stated. The
   settings a technique needs are required keys whose value may be `null`.
   The frequency range of a spectrum is its `frequencies_hz`.
5. *Series axes with declared units; a fit apart from its points.*
   Included, with one difference: the units are fixed by the quantity and
   the field names and are not declared, as in the diffraction and pore
   kinds. x: potential, pH, scan rate, concentration, time and temperature;
   a frequency axis exists only in the impedance kind. y: current, current
   density, current per mass, potential (peak and the other kinds),
   capacitance and its two normalized forms; impedance in its own kind.
   Fits are `$defs/ElectrochemistryFit`.
6. *Named atom regions on `structure`.* **Deferred**, with the sketch below.
   `structure` is a released kind whose payload is open
   (`additionalProperties` is not false), so archives may already carry a
   root key of any name; the released format has per-atom biomolecule and
   crystallographic identity (spec § 5.1), fragments inside
   `energy_decomposition` (§ 5.16) and the vendor build recipe
   `x_vibeviewer.build_recipe`, but no named atom set. Adding one touches
   the released payload, needs an index rule and its finding code in four
   validators, and should be decided on its own.
   *Sketch:* an optional root key `regions` of `$defs/StructurePayload`,
   rows `name` (required, unique in the structure), `role` (required:
   `interface`, `site`, `adsorbate`, `lead`, `other`), `atoms` (required,
   unique 0-based indices into `atoms`), `label`; validators check that the
   indices address atoms and the names are unique. Regions may overlap. A
   consumer matches regions across archives by `name` and refuses a
   comparison when a name is missing on one side. Open: whether the key
   belongs in the `structure` payload or in an optional member beside
   `bonds`, how regions follow a trajectory or an edited structure, and
   whether `energy_decomposition` fragments should be able to name a region.
7. *Release of the #16 step `energies`.* Nothing to add: they are released
   (`$defs/ReactionStepEnergies`, in the toolkit releases since 0.7.0). The
   acceptance fixture stores its adsorption energy that way.
8. *Canonical transport kinds.* **Deferred**, with the sketch below. The
   promotion process asks for two independent producers with a stable
   member contract, or a maintainer decision. There is one producer, and
   what #33 asks for (a bias axis for T(E; V), the convention of the
   electrode chemical potentials under bias, a description of the
   electrodes) is not in what that producer writes, so the contract is not
   stable; it should be settled with the producer in a promotion of its
   own. The producer's payloads were read for this record (the transport
   output module of vibe-qc's Python package, at its `main` of
   2026-12-09): `x_vibeqc.transport.transmission`, member `transmission`,
   keys `schema_version`, `method` (`landauer`), `units` (`energy`
   `hartree`, `transmission` `dimensionless`), `energies`, `spin_channels`,
   `spin_degeneracy`, `transmission` (per channel), `eigenchannels`,
   `eta_hartree`, `fermi_level_hartree`; `x_vibeqc.transport.iv`, member
   `iv`, keys `schema_version`, `method`, `units` (`volt`, `ampere`,
   `siemens`, `kelvin`, `hartree`), `bias`, `current`,
   `differential_conductance`, `fermi_level_hartree`, `temperature_kelvin`,
   `spin_degeneracy`, `bias_model`.
   *Sketch:* `transport.transmission` with energies in eV relative to a
   stated reference, `transmission` as [bias][spin][energy] with an optional
   `biases_v` axis, `chemical_potentials` (left and right, and the
   convention: symmetric ±V/2 or one-sided), `broadening_ev`, the method
   and a required `origin`; `transport.iv` with `bias_v`, `current_a`,
   optional `differential_conductance_s`, `temperature_k`, `bias_model`
   (rigid shift or self-consistent per bias) and a reference to the
   transmission section it was integrated from; both with `structure_ref`
   and, once item 6 exists, the names of the lead regions. Units would
   again be fixed by field names, since the vocabulary has no volt, ampere
   or siemens, and vibe-qc's `units` object would go.

**Other decisions made in the proposal, and why.**

* *Two kinds, not three.* A voltammogram, a transient and a peak potential
  against the pH are all y against x with the same reference, conditions and
  source, so one `electrochemistry.series` with a typed axis and value
  carries them; a separate response kind would duplicate every shared rule.
  The complex impedance has another shape and its own conventions.
* *Units fixed by the quantity and by field names.* The vocabulary of spec
  § 4.3 names `hz` and `kelvin` but no volt, ampere, ohm, farad or siemens,
  and gains none; no payload has a `units` object. SI units without
  prefixes, except that areas are cm², masses g and concentrations mol/L,
  the units electrochemistry reports its normalized quantities in.
* *The sign of a current is required, both conventions are allowed.* The
  format does not convert data, and published data exist in both
  conventions. Producers should write the IUPAC one.
* *The sign of the imaginary part is required, both conventions are
  allowed.* Fixing the stored value to Z″ would make every digitized
  Nyquist plot a silent sign error waiting to happen.
* *The reference electrode is a closed list with `other`.* Eleven names;
  `pseudo`, `two_electrode` and `other` keep unusual cells expressible. NHE
  is written `she` with a label.
* *RHE needs the pH as a number.* `null` does not satisfy the rule: an RHE
  potential with an unknown pH cannot be placed.
* *`origin` has two values.* A curve sampled from a fit to measured data is
  `calculated` with `calculation.basis: fit`, so it cannot pass as an
  independent prediction.
* *No kinetics.* No Tafel slope, exchange current density, rate constant,
  transfer coefficient or electron count is a field. A producer that
  reports one writes a fit: its expression, its parameters with units and
  uncertainties, the range it was fitted over, and `fixed: true` for what
  was assumed. Fit parameter units are free text, the one place a unit is
  not fixed by a name.
* *The writer evaluates the payload definitions itself.* `jsonschema` is
  optional in Python, so `python/qvf/_electrochemistry.py` interprets the two
  definitions for the keywords they use and refuses any other keyword; a
  test compares its verdict with `jsonschema` on every corpus payload.
* *A separate source definition.* `$defs/ElectrochemistrySource` has the
  fields of `$defs/DiffractionSource`, which it does not reuse because that
  definition's text is about diffraction and is not this proposal's to
  change.

**Sources.** Sign convention of the current: E. R. Cohen *et al.*,
*Quantities, Units and Symbols in Physical Chemistry*, 3rd ed. (IUPAC and
RSC Publishing, 2007); J. M. Pingarrón *et al.*, *Pure Appl. Chem.* **92**,
641 (2020), doi:10.1515/pac-2018-0109. Impedance conventions: M. E. Orazem,
B. Tribollet, *Electrochemical Impedance Spectroscopy*, 2nd ed. (Wiley,
2017); A. Lasia, *Electrochemical Impedance Spectroscopy and its
Applications* (Springer, 2014). Absolute potential of the standard hydrogen
electrode: S. Trasatti, *Pure Appl. Chem.* **58**, 955 (1986),
doi:10.1351/pac198658070955. Computational hydrogen electrode:
J. K. Nørskov *et al.*, *J. Phys. Chem. B* **108**, 17886 (2004),
doi:10.1021/jp047349j. Circuit description code: B. A. Boukamp, *Solid State
Ionics* **20**, 31 (1986). The corpus models (the ideal wave of a
surface-confined couple, the Cottrell and Butler-Volmer equations, the
Randles circuit) are textbook forms (A. J. Bard, L. R. Faulkner,
*Electrochemical Methods*, 2nd ed., Wiley, 2001). **None of these was open
while this was written**: every citation and convention above is from the
proposer's knowledge and was not checked against a copy, including page
and DOI details. What was read: #33, vibe-viewer's audit (its
document on electrochemistry results) and its issue 209, and the vibe-qc
transport writer named above. The example study of #33 (Kumar, Weerawarna,
Alvarez, doi:10.1002/elan.202400191) was not read; the fixture takes only
the settings and the fitted line that #33 quotes, as the shape of synthetic
data, and names no DOI as its source.

**Open questions for the maintainer.**

(a) *One series kind or two.* `electrochemistry.series` as proposed, or a
response kind (current against potential or time) apart from a derived
kind (a quantity against a condition)?
(b) *Names.* The prefix `electrochemistry.`, the kinds and member roles,
`value`/`axis`, `potential_kind`, `sign_convention`, `imaginary_convention`
with `im_z` and `minus_im_z`, and the electrode names.
(c) *Units.* A/cm² and cm² as proposed, or SI A/m²; mol/L or mol/m³;
whether the vocabulary should gain volt, ampere, ohm, farad and siemens
(needed anyway if transport is promoted).
(d) *Both sign conventions,* for currents and for Z″, or one stored
convention that producers must convert to.
(e) *Unknown as `null`.* The first use of `null` for "unknown" across a
whole object; and whether technique settings should be required-nullable
as proposed or merely recommended.
(f) *An unknown reference electrode* is not expressible (`other` needs a
label); should `unknown` exist, given that such a series cannot be placed?
(g) *NHE as `she` with a label,* or its own name.
(h) *Potential kinds.* The four of #33 plus `onset` and `other`; whether a
measured `equilibrium` potential should be refused; whether a current
needs a kind too (peak, limiting, at a potential), which today is free
text in `value.definition`.
(i) *Fits.* Free-text `unit`, `expression` and `circuit`; a required
`range` with nullable bounds; no typed circuit elements; no link from a
fit to the indices of the points used.
(j) *Technique list,* closed with `other`; no settings rule for
differential pulse voltammetry.
(k) *A link from a calculated potential to its reaction step*
(`reaction.scheme` energies) is not proposed; it would need a reference
rule.
(l) *Provisional.* The kinds are entered as provisional (one consumer, no
producer beyond the reference writers). Confirm, or hold them out of
`canonical_kinds` until accepted.
(m) *Items 6 and 8,* deferred with the sketches above: accept the
deferral, and decide whether regions come before transport.
(n) *Not covered:* capacitance or admittance against frequency, per-point
uncertainties of an impedance, two varying conditions in one series,
binary members for long transients.
(o) *Not checked by a validator:* that a declared sign convention agrees
with the values; that potentials suit their reference; that a conversion
offset matches the electrodes and the pH; that a fit reproduces its points
or its range lies on the axis; the order of frequencies; Kramers-Kronig
consistency; that `area_cm2` or `mass_g` suits the basis.

**Compatibility.** Additive: every archive that was valid stays valid with
the same meaning, and every frozen positive, negative and legacy archive
keeps its verdict. Readers that do not know the kinds treat them by the
unsupported-kind rules. Producers: Python `add_electrochemical_series(x, y,
origin=, axis=, value=, …)` and `add_impedance_spectrum(frequencies_hz,
z_real, z_imaginary, origin=, impedance=, …)`; the generated typed kinds
`ElectrochemistrySeries` and `ElectrochemistryImpedance` in C++ and Rust;
the generated C entry points `qvf_writer_add_electrochemistry_series` and
`_impedance` with their Fortran bindings; the JavaScript writer through
`addSection` and `addJson`, which check the payload definitions.
Validators: Python, C++, JavaScript and Rust check the payload definitions
and the length rule. The corpus gains
`electrochemistry_voltammogram_measured.qvf`,
`electrochemistry_polarization_calculated.qvf`,
`electrochemistry_peak_potential_ph.qvf` (the acceptance fixture of #33)
and `electrochemistry_impedance.qvf`, whose values are synthetic
closed-form results, and the negative corpus 85 archives named
`electrochemistry_series_*` and `electrochemistry_impedance_*`, one per
rule.

### 2026-12-09: Pore analysis results

**Status.** Accepted as provisional by the maintainer on 2026-12-09 under
"Change process" (vibyverse/qvf#39): three new canonical kinds, added
directly because a reference consumer needs them (vibe-viewer shows supplied
pore diameters, pore networks, accessible volumes and areas and size
distributions next to the periodic structure, and so far can only show its
own estimate) and no carrier exists. The kinds are accepted as the text,
schema, corpus and implementation on `main` describe them. They stay
provisional (spec § 7.5), so the decisions below stand for now and the
questions at the end of this record remain open for the provisional period;
a change to any of them follows the rules for a provisional kind. No release
carries the kinds yet: producers write them once a toolkit release includes
them. The Sarkisov and Harrison reference, which the proposal cited from
memory, was checked against its DOI record on the day of acceptance.

**Proposal.** Three kinds, each with one strict JSON member (spec § 5.18)
and a section `structure_ref` that the schema requires, appended to
`registry.json` `canonical_kinds` so that no existing kind changes its
position, with `"status": "provisional"` in `promotions`.

1. Shared by the three payloads, all required: `probe`
   (`$defs/PoreProbe`: `radius_angstrom` required, ≥ 0; `name`), `radii`
   (`$defs/PoreRadii`: at least one of `set` and `table`; `source`, `doi`;
   `table` rows `symbol` and `radius_angstrom`, both required) and `method`
   (`$defs/PoreMethod`: `type` required, `grid`, `voronoi` or `monte_carlo`;
   `resolution_angstrom`, required for `grid`; `samples`, required for
   `monte_carlo`; `grid_shape`, `converged`, `program`, `description`).
   Optional in all three: `structure_sha256`, the `sha256` the manifest
   recorded for the `structure` member of the referenced section when the
   analysis ran.
2. **`pores.summary`**, member `summary` (`$defs/PoresSummaryPayload`): at
   least one of
   - `diameters`: `largest_included_angstrom`, `largest_free_angstrom`,
     `largest_included_along_free_path_angstrom` (at least one, each ≥ 0; an
     absent one was not determined and is not zero) and
     `uncertainty_angstrom`;
   - `volumes`, rows `$defs/PoreVolume`: `definition` (`geometric`,
     `probe_centre` or `probe_occupiable`), `region` (`accessible`,
     `non_accessible` or `total`) and `volume_angstrom3`, all required;
     `fraction` (of the cell, 0 to 1), `uncertainty_angstrom3`,
     `volume_cm3_per_g` with the `density_g_per_cm3` it then requires;
   - `surface_areas`, rows `$defs/PoreSurfaceArea`: `definition`
     (`probe_centre` or `connolly`), `region` and `area_angstrom2`, all
     required; `uncertainty_angstrom2`, `area_m2_per_cm3`, `area_m2_per_g`
     with the `density_g_per_cm3` it then requires;

   and optionally `cell_volume_angstrom3`.
3. **`pores.network`**, member `network` (`$defs/PoresNetworkPayload`):
   `nodes` (at least one) and `edges` (possibly empty) required, `systems`
   optional.
   - Node (`$defs/PoreNode`): `position_fractional` (three numbers, in the
     cell of the referenced structure) and `diameter_angstrom` required;
     `system` (0-based index into `systems`), `label`.
   - Edge (`$defs/PoreEdge`): `nodes` (two 0-based node indices) and `image`
     (three integers, the lattice translation of the second node,
     `$defs/LatticeImage` as for `bonds`) required;
     `window_diameter_angstrom`, required unless `unresolved` is true;
     `window_position_fractional`; `unresolved`.
   - System (`$defs/PoreSystem`): `dimensionality` (0 to 3) required;
     `windings`, `largest_included_angstrom`, `largest_free_angstrom`,
     `label`.
4. **`pores.size_distribution`**, member `distribution`
   (`$defs/PoresSizeDistributionPayload`): `convention`
   (`cumulative_volume`, `derivative` or `histogram`), `normalization`
   (`void_fraction`, `cell_fraction` or `volume_per_cell`),
   `diameters_angstrom` and `values` required; `bin_width_angstrom` required
   for a histogram and refused otherwise.
5. Four rules that JSON Schema cannot express are checked by the four
   reference validators and reported as `E_PAYLOAD_SCHEMA`, as the length
   rules of spectra and powder patterns are: an edge's node indices name
   rows of `nodes`; an edge from a node to itself has a non-zero `image`; a
   node's `system` names a row of `systems`; `diameters_angstrom` and
   `values` have one length. No finding code is added. A missing
   `structure_ref` is `E_SCHEMA`, an unresolved one `E_REF_UNRESOLVED`
   (spec § 4.1), both by existing rules. **No `qvf_version` bump.**

**Answers to the three questions of #39.** Each is answered from what the
released format already has, and each is a judgement the maintainer may
overturn (open questions (a) to (c)).

* *Probe surfaces: a volume or surface reference with a role, or ordinary
  volumetric data?* Ordinary volumetric data. The released format has no
  role vocabulary for volumes: the kind fixes what a volume holds, and
  `volume.generic` is "any other scalar field, named by the section
  `label`" with a grid `structure_ref` and a declared `units.data` (spec
  § 5.2). A distance or accessibility field already fits there, and a
  consumer contours it at the probe radius. No probe-surface kind, role name
  or reference from a pore section to a volume is added; spec § 5.18 says
  where such a field goes.
* *Radii table: reuse an existing per-element property mechanism?* There is
  none to reuse. `atom_properties` (spec § 5.7) is per atom, in binary
  members in the atom order of a structure, and nothing in the format is
  keyed by element. The table is therefore part of `$defs/PoreRadii`: rows
  of `symbol` and `radius_angstrom`, so the strict definition checks each
  row. Radii that differ between atoms of one element (force-field atom
  types) are not expressible; a per-atom `atom_properties` role would be the
  additive route.
* *Is `structure_ref` plus a fingerprint the right invalidation contract, or
  does an existing provenance field serve?* `structure_ref` plus a digest,
  and the digest is one the format already has. No provenance field
  identifies a geometry: `provenance` and `run_ref` describe the producing
  run. Every member spec, however, carries the `sha256` of its bytes (spec
  § 4.2), and `ReactionEnergySource.input_sha256` (spec § 5.14) is the
  precedent for recording a digest "so a stale value is detectable". The
  proposal records the `sha256` of the referenced section's `structure`
  member as `structure_sha256`. Any consumer can compare it with the
  manifest without a format-defined geometry hash, which would need a
  normative canonical form and floating-point rounding in four
  implementations. The cost is false alarms, never false assurance: any
  rewrite of the structure payload, even one that leaves the geometry
  alone, marks the results stale. The field is optional, the Python writer
  fills it by default, and validators do not compare it, because a stale
  result is a state a consumer reports, not a malformed archive.

**Other decisions made in the proposal, and why.**

* *Three kinds under a new `pores.` prefix, as #39 proposes.* A summary, a
  graph and a series have different shapes and are produced separately; an
  archive may hold several of each, one per probe.
* *Units fixed by the field names.* `_angstrom`, `_angstrom2`,
  `_angstrom3`, and for the derived values `_cm3_per_g`, `_m2_per_g`,
  `_m2_per_cm3` and `_g_per_cm3`. The vocabulary of spec § 4.3 has no name
  for Å² or Å³ and gains none; no payload has a `units` object. The unit of
  a distribution's `values` follows from `convention` and `normalization`,
  as the x unit of a powder pattern follows from its axis quantity.
* *Probe, radii and method are required in all three kinds.* A network or a
  distribution read without the summary must still say what it was computed
  with; #39 asks this of the distribution and the network's systems are
  meaningless without the probe.
* *Definitions are named, not implied.* "Accessible volume" means the
  probe-centre volume in some programs and the probe-occupiable volume in
  others, so each volume row names `definition` and, separately, `region`
  (reachable along a periodic path, isolated, or both). The same holds for
  areas. Rows rather than fixed keys let one summary hold several
  definitions.
* *The density stands beside each gravimetric value.* #39 asks that
  gravimetric values state the density used; the row that carries a
  `_per_g` value requires `density_g_per_cm3`. The volumetric area needs
  none.
* *A node has no accessibility flag.* #39 lists one; the proposal derives
  it from the node's system (`dimensionality` ≥ 1: accessible; 0: isolated
  cavity; no system: the probe does not fit), so no two fields can
  contradict each other.
* *`image` is required on every edge, also `[0, 0, 0]`.* #39 asks that a
  network edge without an image offset be refused. Unlike `bonds`, where an
  absent image means "unspecified" for compatibility, a new kind has no
  archives to protect.
* *Blocked edges stay, unresolved ones are flagged.* An edge whose window
  is smaller than the probe is data, not an omission; only an edge flagged
  `unresolved` may omit its window diameter.
* *`windings` instead of axis names.* A system's periodic directions are
  integer lattice translations, which also describe a channel along a
  diagonal.
* *The cumulative distribution is the volume in pores of diameter D or
  larger.* That is the function Gelb and Gubbins define and its negative
  derivative is the distribution; `normalization` is required because it
  fixes the unit.
* *`method.type` is a closed list of three.* #39 names grid, Voronoi and
  Monte Carlo; `description` and `x_` keys take the rest.

**Sources.** Largest included, largest free and included-along-free-path
sphere diameters, the Voronoi network, channels and inaccessible pockets:
T. F. Willems, C. H. Rycroft, M. Kazi, J. C. Meza, M. Haranczyk,
*Microporous Mesoporous Mater.* **149**, 134 (2012),
doi:10.1016/j.micromeso.2011.08.020. Accessible surface area, geometric pore
volume and the computed pore size distribution: L. Sarkisov, A. Harrison,
*Mol. Simul.* **37**, 1248 (2011), doi:10.1080/08927022.2011.592832.
Probe-centre and probe-occupiable volume: D. Ongari, P. G. Boyd,
S. Barthel, M. Witman, M. Haranczyk, B. Smit, *Langmuir* **33**, 14529
(2017), doi:10.1021/acs.langmuir.7b01682. Geometric pore size distribution:
L. D. Gelb, K. E. Gubbins, *Langmuir* **15**, 305 (1999),
doi:10.1021/la9808418. Probe (contact and reentrant) surface:
M. L. Connolly, *J. Appl. Crystallogr.* **16**, 548 (1983). Radii named in
the corpus: A. Bondi, *J. Phys. Chem.* **68**, 441 (1964),
doi:10.1021/j100785a001. The fields were checked against what vibe-viewer's
own grid estimate reports (its manual, "Inspect periodic pores and
accessible volume"): the three
diameters, probe-centre and probe-occupiable volumes, accessible and
non-accessible regions, areas per cell, per volume and per mass with the
density, components with dimensionality and windings, grid shape, spacing
and a convergence test. The papers were cited from the proposer's knowledge
of them and from that module's references; the text was not checked against
a copy of each paper.

**Open questions, kept for the provisional period.** The acceptance did not
settle these one by one.

(a) *Probe surfaces.* Is `volume.generic` with a label enough, or should a
sampled void field get a kind (`volume.pore_distance`), a recommended label,
or a `volume_ref` on the pore sections so a consumer can pair them?
(b) *Radii.* Rows per element as proposed, or an object keyed by symbol
(which makes duplicates impossible but is the first such map), or a
per-atom member for atom-typed radii?
(c) *Invalidation contract.* The byte digest of the structure member as
proposed (optional, compared by consumers only), or required, or checked by
validators (with which finding code and severity), or a format-defined
geometry fingerprint that survives a rewrite of the structure payload?
(d) *Names.* The prefix `pores.`, the kind `pores.size_distribution`, and
the member roles `summary`, `network` and `distribution`. The definition
names `probe_centre`, `probe_occupiable`, `geometric`, `connolly`, and
`region` with `accessible`, `non_accessible`, `total`.
(e) *Provisional.* The kinds are entered as provisional (one consumer,
vibe-viewer; no producer yet beyond the reference writers). Confirm, or hold
them out of `canonical_kinds` until accepted.
(f) *Node accessibility.* Derived from the system as proposed, or an
explicit per-node field as #39 lists.
(g) *Cumulative direction and conventions.* The proposal fixes the
cumulative distribution as the volume in pores of diameter D or larger.
Programs that report the complement, or a distribution against radius, must
convert. Is a `cumulative_direction` or a radius axis wanted instead?
(h) *Histogram bins.* One `bin_width_angstrom` for equal bins; unequal bins
would need edges.
(i) *Uncertainty.* One `uncertainty_angstrom` for the three diameters and
one per volume and area row, with `method.converged`; no per-node or
per-edge uncertainty, and no statement of whether a value is a bound or an
estimate beyond `method.description`.
(j) *Density.* Stated on each row that carries a gravimetric value, so one
summary can repeat it; a single root `density_g_per_cm3` would need a
cross-row rule.
(k) *Per-direction and per-system results.* Free-sphere diameters per
lattice direction and volumes per system (vibe-viewer reports both) have no
field; `systems` carries diameters only.
(l) *`method.type`.* Closed at three values; should `other` exist?
(m) *Reverse edges.* A producer "should not" list an edge twice in opposite
directions; validators do not check it.
(n) *Not checked by a validator:* that the structure is periodic; that
`structure_sha256` matches; that D_f ≤ D_if ≤ Dᵢ; that fractions, volumes
and the cell volume agree; that gravimetric and volumetric values follow
from the density; that the radii table covers the structure's elements and
lists each once; that positions are inside the cell; that a window passes
the probe exactly when its nodes share a system; that `windings` has rank
`dimensionality` and a cavity has none; that every system has a node; that
diameters ascend and a cumulative distribution does not increase; and
whether any value is physically consistent with the structure.

**Compatibility.** Additive: every archive that was valid stays valid with
the same meaning, and every frozen positive, negative and legacy archive
keeps its verdict. Readers that do not know the kinds treat them by the
unsupported-kind rules. Producers: Python `add_pore_summary(structure_ref=,
probe=, radii=, method=, diameters=, volumes=, surface_areas=, …)`,
`add_pore_network(nodes, edges, systems=, …)` and
`add_pore_size_distribution(diameters_angstrom, values, convention=,
normalization=, …)`, which record `structure_sha256` by default; the
generated typed kinds `PoresSummary`, `PoresNetwork` and
`PoresSizeDistribution` in C++ and Rust; the generated C entry points
`qvf_writer_add_pores_summary`, `_network` and `_size_distribution` with
their Fortran bindings; the JavaScript writer through `addSection` and
`addJson`, which check the payload definitions. Validators: Python, C++,
JavaScript and Rust check the payload definitions and the four rules. The
corpus gains `pores_channels_hexagonal.qvf` and
`pores_blocked_cavities.qvf`, whose values are synthetic closed-form results
of a hard-sphere model, and the negative corpus 53 archives named
`pores_summary_*`, `pores_network_*` and `pores_size_distribution_*`, one
per rule.

### 2026-12-09: Powder diffraction patterns and reflection tables

**Status.** Accepted as provisional by the maintainer on 2026-12-09 under
"Change process" (vibyverse/qvf#38): two new canonical kinds, added directly
because a reference consumer needs them (vibe-viewer compares a measured
with a calculated powder pattern and links a reflection table to the
crystal) and no carrier exists. The kinds are accepted as the text, schema,
corpus and implementation on `main` describe them. They stay provisional
(spec § 7.5), so the decisions below stand for now and the questions at the
end of this record remain open for the provisional period; a change to any
of them follows the rules for a provisional kind. No release carries the
kinds yet: producers write them once a toolkit release includes them.

**Proposal.** Two kinds, each with one strict JSON member (spec § 5.17),
appended to `registry.json` `canonical_kinds` so that no existing kind
changes its position, with `"status": "provisional"` in `promotions`.

1. **`diffraction.powder`**, member `pattern`
   (`$defs/DiffractionPowderPayload`): one pattern as a series. Required:
   `origin` (`measured` or `calculated`), `radiation`, `axis`, `intensity`,
   `x` and `intensities`. Optional: `uncertainties`, `processing`, `source`
   (required for `measured`), `calculation` (refused for `measured`) and
   `temperature_k`.
   - `axis.quantity` is `two_theta` (degrees), `q` (Å⁻¹, q = 4π sin θ / λ)
     or `d` (Å). A `two_theta` axis requires `radiation.lines`.
     `axis.zero_shift_deg` records a zero shift already applied, on a 2θ
     axis only.
   - `intensity.convention` is `counts`, `counts_per_second`, `normalized`
     or `arbitrary`; a normalized pattern names `normalization` (`maximum`
     or `area`) and may give `normalization_value` (1 when absent).
     `background_subtracted` is a boolean.
   - `processing.state` is `raw` or `processed`; a processed pattern lists
     its `steps` (`type` from a closed list with `other`, and a
     `description`), a raw one has none, is not normalized and has no
     background subtracted.
2. **`diffraction.reflections`**, member `reflections`
   (`$defs/DiffractionReflectionsPayload`): the reflection table of a
   calculated pattern. The section's `structure_ref` is required by the
   schema. Required in the payload: `basis`, `radiation` and `reflections`
   (at least one row). Optional: `calculation`, `d_min_angstrom`,
   `d_max_angstrom`.
   - `basis.cell` is `structure` (indices in the basis of the structure's
     `lattice_vectors`) or `transformed`, which requires the 3 × 3
     `transformation` P with (a′, b′, c′) = (a, b, c) P and
     (h′ k′ l′) = (h k l) P, the convention of *International Tables for
     Crystallography* A, ch. 1.5. A consumer must not read a transformed
     table in the structure's basis.
   - Each row (`$defs/DiffractionReflection`): `hkl` (three integers) and
     `d_angstrom` required; `two_theta_deg` (one entry per radiation line,
     `null` for a line that cannot reach the reflection), `multiplicity`,
     `equivalents`, `f_squared`, `lp_factor`, `intensity`, `group` (id of a
     set of coincident reflections) and `extinct` optional.
3. Shared definitions: `$defs/DiffractionRadiation` (`type` `xray`,
   `neutron` or `electron`; `lines` with `wavelength_angstrom`,
   `relative_intensity` and `label`; `polarization`;
   `monochromator_two_theta_deg`; `label`), `$defs/DiffractionSource`
   (`doi`, `locator`, `dataset`, `citation`, `description`, `digitized`,
   `instrument`, `sample`, `measured_on`; at least one of the first, third,
   fourth and fifth) and `$defs/DiffractionCalculation` (`theory`,
   `scattering_factors`, `anomalous_dispersion`, `displacement`,
   `b_overall_angstrom2`, `occupancy`, `lorentz_polarization`, `profile`
   with `function`, `eta` and `fwhm_deg` or `caglioti` `u`, `v`, `w`, and
   `corrections`). An absent calculation field means "not stated".
4. Two rules that JSON Schema cannot express are checked by the four
   reference validators and reported as `E_PAYLOAD_SCHEMA`, as the length
   rule of one-dimensional spectra is: `x`, `intensities` and
   `uncertainties` have one length, and a row's `two_theta_deg` has one
   entry per line of `radiation.lines`. No finding code is added. A missing
   `structure_ref` is `E_SCHEMA`, an unresolved one `E_REF_UNRESOLVED`
   (spec § 4.1), both by existing rules. **No `qvf_version` bump.**

**Decisions made in the proposal, and why.**

* *Two kinds under a new `diffraction.` prefix, not `spectra.*`.* A pattern
  is not a spectrum of the shared `SpectrumPayload`: its x axis has three
  quantities, the wavelength is part of its meaning, and it needs identity
  (`origin`), provenance and processing. The typed-open `SpectrumPayload`
  could not make any of that required.
* *Units fixed by the axis quantity and the field names.* The vocabulary of
  § 4.3 already names `degree`, `angstrom` and `angstrom-1`, so no name was
  added. One quantity has one unit, so the payloads have no `units` object
  and no `x_units`, as `spectra.mossbauer` and `spectra.epr` have none.
  Field names carry `_angstrom`, `_deg` and `_k`.
* *JSON, not binary members.* Spectra are JSON arrays today, and a
  laboratory pattern has 10³ to 10⁴ points. Rows of the reflection table are
  objects, so the strict payload definition checks every row and only one
  length rule is left to validators.
* *`radiation` is required in both kinds, its `lines` only with a 2θ axis.*
  Time-of-flight neutrons have no discrete wavelength; a pattern against q
  or d is complete without one.
* *`basis` is required even for the structure's own cell.* A table then
  cannot be silent about its basis, which is what the consumer's refusal
  rule needs.
* *`structure_ref` is required on a reflection table and only recommended
  on a pattern.* A measured pattern may stand alone; a calculated one may
  come from a model the archive does not hold.
* *Per-row `two_theta_deg` is per line; `lp_factor` and `intensity` refer to
  the first line.* The other lines follow from their angle and
  `relative_intensity`.
* *`extinct` is a property of the model.* It is true when |F|² vanishes,
  by symmetry or by accident, and is not a space-group assignment. A
  reflection outside the enumerated range is simply not listed.
* *Calculation assumptions are enumerations, with the tabulation as free
  text.* They describe what vibe-viewer's calculation does (Waasmaier-Kirfel
  neutral-atom factors, recorded occupancies and displacement parameters,
  Lorentz-polarization factor, pseudo-Voigt with constant or Caglioti
  width, Kα1/Kα2) without making that calculation the only one possible.
* *No refinement.* Nothing in the kinds claims indexing, phase
  identification or a Rietveld, Pawley or Le Bail fit (issue item 4).

**Sources.** Bragg's law and q = 4π sin θ / λ = 2π / d. Lorentz and
polarization factors: *International Tables for Crystallography*, vol. C,
ch. 6.2. Basis transformations: *International Tables for Crystallography*,
vol. A, ch. 1.5. Peak width: G. Caglioti, A. Paoletti, F. P. Ricci,
*Nucl. Instrum.* **3**, 223 (1958), doi:10.1016/0369-643X(58)90029-X.
X-ray form factors named in the example: D. Waasmaier, A. Kirfel,
*Acta Cryst.* A**51**, 416 (1995), doi:10.1107/S0108767394013292. Neutron
scattering lengths named in the corpus: V. F. Sears, *Neutron News* **3**,
26 (1992). The calculation fields follow the description of vibe-viewer's
pattern calculation (its manual, "Powder diffraction comparison").

**Open questions, kept for the provisional period.** The acceptance did not
settle these one by one.

(a) *Names.* `diffraction.powder` and `diffraction.reflections` as proposed
in #38, or under `spectra.`? The member roles `pattern` and `reflections`?
(b) *Provisional.* The kinds are entered as provisional (one producer,
vibe-viewer). Confirm, or hold them out of `canonical_kinds` until accepted.
(c) *Linking a table to its pattern.* Both name the structure, and `group`
(§ 4.1) can show them together, but no field says "this table belongs to
that pattern". An optional `pattern_ref` on the table would need a
reference rule in every validator; it is additive later.
(d) *Per-line intensities.* Should `intensity` and `lp_factor` be arrays per
radiation line like `two_theta_deg`? The proposal keeps them scalar, for
the first line.
(e) *`x_units` is not refused.* Strict payloads accept every key beginning
with `x_`, so a producer that writes `x_units` by analogy with spectra gets
a silent vendor key. The spec says the payload has no declared units; a
schema rule that refuses `x_units` and `y_units` here would be the first of
its kind.
(f) *Polarization.* `polarization` has `partial` without a fraction, and
the monochromator is one angle. Is a polarization fraction wanted now?
(g) *|F|² units.* Electrons² for X-rays and fm² for neutrons are fixed by
`radiation.type`, not declared; electrons have no stated unit.
(h) *Not checked by a validator:* that P is invertible, that the structure
is periodic in three dimensions, that d spacings, angles and multiplicities
follow from the cell, that `x` is ascending, that rows sharing a `group`
share a d spacing, that `equivalents` has `multiplicity` entries, and that
a normalized pattern has the stated maximum or area.
(i) *Sample provenance.* `source` has free-text `instrument` and `sample`.
A typed instrument geometry (Bragg-Brentano, Debye-Scherrer, transmission)
and sample displacement are left out.
(j) *Long patterns.* A synchrotron or two-dimensional data set would want
binary members; the kinds carry JSON only.
(k) *Measured reflection lists.* The table is that of a calculated pattern,
as #38 asks. Observed peak lists and indexed patterns have no carrier.
(l) *Electron diffraction.* `electron` is a radiation type, and `theory`
has `dynamical`, but nothing else is specific to it.

**Compatibility.** Additive: every archive that was valid stays valid with
the same meaning, and every frozen positive, negative and legacy archive
keeps its verdict. Readers that do not know the kinds treat them by the
unsupported-kind rules. Producers: Python `add_powder_pattern(x,
intensities, origin=, axis=, radiation=, intensity=, …)` and
`add_reflections(rows, structure_ref=, radiation=, basis=, …)`; the
generated typed kinds `DiffractionPowder` and `DiffractionReflections` in
C++ and Rust; the generated C entry points
`qvf_writer_add_diffraction_powder` and `_reflections` with their Fortran
bindings; the JavaScript writer through `addSection` and `addJson`, which
check the payload definitions. Validators: Python, C++, JavaScript and Rust
check the payload definitions and the two length rules. The corpus gains
`diffraction_powder_measured.qvf`, `diffraction_powder_comparison.qvf` and
`diffraction_neutron_transformed.qvf`, and the negative corpus 32 archives
named `diffraction_powder_*` and `diffraction_reflections_*`, one per rule.
### 2026-12-09: VASP and CP2K result importers (#37)

The Unreleased Python converter gains importers for VASP LOCPOT, ELFCAR,
OUTCAR and vasprun.xml and for CP2K cube files, XMOL trajectories and the
output log. They write existing kinds only: `structure`, `trajectory`,
`forces`, `vibrations`, `bands`, `dos.total`, `dos.projected`,
`volume.generic`, `volume.elf`, `run.record`, the root `energies` and
`provenance.software`. Energies convert from eV to hartree, forces to the
gradient in hartree/bohr, and the VASP stress in kB to hartree/bohr³ with
its sign flipped to the convention of spec § 5.10. LOCPOT and ELFCAR values
are stored as written, not divided by the cell volume, with their unit
declared (`ev`, `dimensionless`).

The policy of the earlier converters holds: bounded, explicit about what is
dropped, nothing inferred. Where the programs' documentation does not state
a convention, the quantity is not stored under a kind that would assert it,
and the report names it: a LOCPOT is not `volume.potential` (contributions
and sign unstated), a CP2K Hartree-potential cube is refused as
`volume.potential` (opposite sign per the CP2K manual), OUTCAR mode
eigenvectors carry no `displacement_convention`, the vasprun.xml `dynmat` is
not read, and vasprun.xml occupations are stored only when their scale is
confirmed against NELECT and the k-point weights. A CP2K log gives energy
and forces only for single-point run types, because for other run types it
does not print the geometry they belong to.

Two gaps are recorded, not filled. The format has no field for the hash of
a source file that is not embedded, so the SHA-256 is in the conversion
report, and embedding the file in a `run.record` is opt-in. `bands` has no
member for k-point weights and `trajectory` none for per-frame stress; both
are reported as not converted. The importers were written from the VASP
wiki and the CP2K manual and are tested with hand-written fixtures, not
program output; checks against real calculations remain open in #37.

This is an additive converter API, not a new on-disk contract. QVF v1, the
schema, registry, generated tables, validators, finding codes and
conformance corpus are unchanged; a toolkit release remains separate. See
the [VASP](docs/converters.md#vasp-results-locpot-elfcar-outcar-and-vasprunxml-unreleased)
and [CP2K](docs/converters.md#cp2k-results-cube-files-xyz-trajectories-and-the-output-unreleased)
sections of the converter guide.

### 2026-12-03: vibe-viewer build-recipe namespace

Register `x_vibeviewer` for vibe-viewer's non-critical
`x_vibeviewer.build_recipe` sections (vibe-viewer #247). Registration is
advisory under spec § 7.3 and records a producer before it ships; it does not
promote a kind or change the schema, writers or finding codes. The root
`extensions` declaration carries version `1`, the section's `structure_ref`
names the structure section the builder made, and its one JSON member
`recipe` is the builder's recipe object. The recipe's own `schema` field
(`vibeviewer.polymer-builder/1`, `vibeviewer.polymer-coating/1`) versions its
contents, which remain vibe-viewer's contract. The structure section stays
the geometry of record; generic consumers report the section as unsupported
and open the structure.

### 2026-11-30: Displacement conventions, and units of orbitals and Raman, ECD and VCD intensities

**Status.** Accepted by the maintainer on 2026-11-30 under "Change process",
with the readings at the end of this record settled as proposed. It is a
public contract change (new optional metadata fields, new unit names and
clarifications). Producers may write the new fields and names once a toolkit
release carries them.

**Decision.**

1. `vibrations` `metadata` gains the optional `displacement_convention`
   (`$defs/VibrationsDisplacementConvention`: `mass_weighted` and
   `normalization`, one of `unit_norm`, `unit_max_atom`, `mass_normalized` and
   `none`) and `atom_masses_amu`. `mass_weighted` with `mass_normalized` is
   refused.
2. The unit vocabulary gains `angstrom4_per_amu`, `esu2_cm2_e-40` and
   `l_per_mol_cm`.
3. § 4.3 gives `volume.orbital.data` its unit, bohr^(−3/2), as Appendix A implies
   for `wavefunction.gto`, and leaves the normalization to the producer.
4. § 5.4 names the `y_units` producers should declare for Raman, ECD and VCD
   line strengths and broadened spectra. Undeclared intensities of these kinds are arbitrary.

**Why the convention has no default.** Archives in circulation do not agree.
Of the archives examined on 2026-11-30, vibe-qc writes Cartesian displacements scaled so
that the largest atomic displacement is 1, the corpus `forces_hessian.qvf`
has unit-norm rows and the corpus `vibrations.qvf` follows no normalization. A
default would change the meaning of some of them, which v1 does not allow.

**Not changed.** The reaction-path lattice stays columns in bohr (V2-05), the
spectrum key `frequencies` keeps its name (V2-06), and no unit is imposed on
existing Raman, ECD or VCD archives.

**Compatibility.** Archives without the new fields are unchanged. A toolkit
0.8.2 validator ignores the new metadata keys (the payload is typed-open) and
reports the three unit names as unknown, so producers write them once a
release carries them. A `displacement_convention` of another shape under
that key, which no known producer writes, becomes `E_PAYLOAD_SCHEMA`.

**Readings, settled as proposed.** (a) The declared normalization is not checked
against the stored values; a semantic check would need a new finding code.
(b) `volume.orbital` is not added to the kinds whose `grid.units.data`
`E_UNIT_CONTRADICTED` covers, since the vocabulary still has no
name for an orbital amplitude; the field fixes its unit. (c) The name
`esu2_cm2_e-40` is the one exception to the spelling rule of the vocabulary.

### 2026-11-28: Displacement parameters and disorder groups of atom sites

**Status.** Made at the maintainer's direction of 2026-11-28 to make the QVF
changes that vibe-viewer's crystal-structure preparation waits for; it
completes reading (c) of the site-map decision below. The consumer request
came from vibe-viewer (CIF import keeping displacement tensors, ordering
disorder as a chosen model). Readings (a) to (d) are proposed and open to the
maintainer's review. It is additive.

**Decision.**
1. **Displacement parameters** (spec § 5.1, *Crystallographic atom sites*).
   `$defs/StructureAtom` gains the optional `adp` (`$defs/AtomDisplacement`):
   `type` (`Uiso`, `Uani`, `Biso`, `Bani`, after CIF core
   `_atom_site.ADP_type`), `iso` (U_iso / B_iso, or U(equiv) of an
   anisotropic atom), `aniso` (six components in the CIF order 11, 22, 33,
   12, 13, 23) and `frame` (`crystal`, the CIF U^ij convention on the crystal
   axes, or `cartesian`). All values in Å², B = 8π²U.
2. **Disorder** (same section). `$defs/StructureAtom` gains the optional
   strings `disorder_assembly` and `disorder_group` (CIF core
   `_atom_site.disorder_assembly`, `_atom_site.disorder_group`), kept as
   recorded. An assembly requires a group; a model picks one group per
   assembly. Neither field filters atoms.
3. Validators check, beyond the schema, that an anisotropic tensor is
   positive definite and that the `crystal` frame has a structure periodic
   along all three axes (`E_MEMBER_MALFORMED`). No finding code is added.
4. **Symmetry-aware ordering needs no further field.** With the site map
   (`atom_sites`: site, operation, translation of every atom) and
   `operations`, a consumer can compute orbits, the action of the group on a
   supercell's sites and so the number of symmetry-distinct arrangements;
   that is computation, not data the format must carry.

**Evidence.** A positive archive with all four types, both frames, a
methyl group in two orientations (assembly A, groups 1 and 2), a Mg/Mn site
(assembly B) and a water disordered about a special position (group `-1`);
six negative archives (a tensor that is not positive definite, the crystal
frame on a molecule, an anisotropic type without frame, an isotropic type
with components, an assembly without group, the `.` placeholder). The
Python CIF converter imports and exports the fields, rotating each copy's
tensor with its operation.

**Readings for the maintainer.**
- (a) The fields are per atom, not per site of the site map: a consumer
  needs each copy's own tensor (it differs by orientation) and grouping
  without resolving the map, and the fields survive a structure that has no
  map. A producer that writes the map writes the copies consistently.
- (b) Disorder codes are strings, as in the CIF dictionary (type `Word`),
  so `"-1"` keeps its minus prefix and non-numeric codes survive; a consumer
  that needs numbers parses them.
- (c) `Uovl`, `Umpe` and `Bovl` are not carried; `betaani` is converted to
  `Uani` by the producer. Standard uncertainties of the components are not
  carried.
- (d) `b_factor` keeps its existing meaning; with `adp` present it is a
  displacement value, and `adp` is authoritative.

**Compatibility.** Additive: one new `$defs` entry and three new optional
fields of `$defs/StructureAtom`. No `qvf_version` change; existing archives
keep their meaning and validity.

### 2026-11-28: Periodic bond images and the symmetry site map

**Status.** Made at the maintainer's direction of 2026-11-28, which asked
for the format change that vibe-viewer's crystal editing waits for to be
made in QVF directly. The consumer request came from vibe-viewer (CIF
symmetry expansion, image-aware picking and bond editing). Readings (a) to
(c) below are proposed and open to the maintainer's review. It is additive.

**Decision.**
1. **Bond images** (spec § 5.1, *Periodic bond images*). The pairs of
   `bonds` (`$defs/BondsPayload`, also a `structure` section's `bonds`
   member) and of `bond_orders` gain the optional integer triple `image`
   (`$defs/LatticeImage`): the bond joins atom `i` to atom `j` translated by
   that lattice vector. Absent means unspecified, so a reader may infer the
   image as before; `[0, 0, 0]` means the same cell. An image needs a
   periodic structure and is 0 along aperiodic axes; `i == j` needs a
   nonzero image; `(i, j, n)` and `(j, i, -n)` are one bond and may not both
   be written.
2. **Site map** (spec § 5.7, `structure.symmetry`, *Site map*). The
   symmetry payload gains `sites` (the deposited sites: `position`, `label`),
   `atom_sites` (per atom: `site`, `operation`, `translation`, so that
   x_atom = R x_site + t + n), `site_tolerance` (default 0.01 Å) and
   `source` (`deposited` or `detected`). A writer that changes positions,
   the cell or the atom count rewrites or drops the map.
3. Validators check both (`E_MEMBER_MALFORMED`): image periodicity,
   self-bonds and duplicates after normalisation; the site map's indices,
   length, translations and generated positions. No finding code is added.

**Evidence.** Positive archives: a two-atom graphene cell bonded through
three images, a one-atom simple cubic cell bonded to its own images, a
molecule without images, a slab whose periodic axes do not lead; rutile
TiO2 (Ti on the special position 2a, O deposited outside the reference
cell), a P 1 21/n 1 setting in a skew monoclinic cell, and a C2v water
molecule in Cartesian coordinates. One negative archive per rule.

**Readings for the maintainer.**
- (a) Pairs without `image` are never compared, so an archive that repeats
  an unimaged pair stays valid, and a payload may mix imaged and unimaged
  pairs. Requiring every pair to carry an image once one does would be
  simpler for readers, but would tighten existing archives' writers.
- (b) The site map lives in `structure.symmetry` rather than on each atom,
  next to the operations it indexes, so that dropping the section drops a
  map that an edit made stale. Labels stay on `sites`; a producer may also
  keep them as `atom_name` on the atoms.
- (c) Anisotropic displacement tensors and disorder assemblies/groups,
  requested with the site map, are not part of this change; they are
  independent per-atom fields and can follow additively.

**Compatibility.** Additive: one new `$defs` entry and new optional fields
of three payloads. No `qvf_version` change; existing archives keep their
meaning and validity.

### 2026-11-17: `energy_decomposition` term vocabulary and producer mappings

**Status.** Released in toolkit 0.8.1 (2026-11-28), which the maintainer chose
to release on 2026-11-28, as the follow-up to vibyverse/qvf#32 that its review
asked for (vibyverse/qvf#36). It is additive: three names are added to a
vocabulary, and an informative documentation page is added. Producers may write
the three names with a toolkit release that carries them. The readings (a) to
(c) at the end of this record remain open: the release adds no fragment type
and no further vocabulary names, so the cases they discuss stay `x_` names.

**Decision.**
1. The term vocabulary of § 5.16 gains `kinetic`, `coulomb` and `residual`.
   - ADF and BAND both split the Pauli, steric and orbital terms into kinetic,
     Coulomb and exchange–correlation parts.
   - ADF prints a numerical remainder ("Residu") that its total sum rule needs.
   - These three were the only `x_` names that more than one program, or a
     general scheme, needed.
2. § 5.16 says what `interaction` is for a local energy decomposition without
   monomer calculations: the sum of the inter-fragment energies, which excludes
   the electronic preparation. The producer says so in `notes` or adds the
   `preparation` terms.
3. `docs/energy_decomposition_producers.md` (informative) maps the output of
   ADF, BAND, ORCA (EDA-NOCV and LED), Psi4 (SAPT0 and F-SAPT), CP2K (ALMO-EDA)
   and vibe-qc onto the kind.

**Evidence.** These real outputs were converted and validated, every declared
sum rule included:
- ADF 2026.1: water dimer, water trimer, and ethane with a spin-flipped fragment.
- BAND 2026.1: four systems.
- ORCA 6.1.1:
  - EDA-NOCV of the water dimer and ethane;
  - DLPNO-CCSD(T) LED of the water dimer and the cyclic trimer.
- Psi4 1.9.1: SAPT0 and F-SAPT of the water dimer.
- CP2K 2023.1: ALMO-EDA of the water dimer and trimer.
- vibe-qc: seven archives.

The mappings found two producer details. Neither needs a format change:
- ORCA prints its Pauli energy without ΔE⁰(XC). § 5.16's `pauli` is the sum,
  written with the two printed values as parts.
- In the open-shell spin-flip case, ORCA 6.1.1's printed terms miss its own
  bond energy by 5.9·10⁻⁵ hartree. A declared sum rule with a tolerance makes
  that visible instead of hiding it.

**Readings for the maintainer.**
- (a) F-SAPT "link" fragments are the electrons of a bond, not a set of atoms.
  They are written as the bond's atom pair with an `x_` note. A fragment type
  (atoms or link) would express them exactly.
- (b) CP2K's ALMO analysis does not split frozen and polarization. The combined
  term stays an `x_` name.
- (c) The SAPT corrections (Elst10, Ind20,r, Disp20, …) stay `x_` names, being
  specific to one scheme.

**Compatibility.** Additive: three enumeration values and documentation. No
`qvf_version` change.

### 2026-11-14: Energy decomposition analysis (`energy_decomposition`)

**Status.** Accepted by the maintainer on 2026-11-14 as a provisional
canonical kind under "Change process" (vibyverse/qvf#32), which adds a new
canonical kind directly when a clear ecosystem need exists and a reference
consumer will render it. It is promoted provisionally from the first-party
`x_vibeqc.peda` section (§ 7.5). Readings (a) to (c) at the end of this
record are settled as proposed, and the maintainer decided reading (d). It
is a public contract change, released in toolkit 0.8.0; producers may write
the kind with a toolkit release that carries it. Energy decomposition analyses
are produced by ADF, BAND, ORCA, Q-Chem, Psi4, CP2K, GAMESS and vibe-qc, and
had no canonical carrier: vibe-qc wrote them as a vendor section that no
other program could read. vibe-viewer is the reference consumer. The kind
stays provisional until a second producer ships it.

**Decision.** One canonical kind, `energy_decomposition`, appended to the end of
`registry.json` `canonical_kinds`, with one strict JSON member
`decomposition` (`$defs/EnergyDecompositionPayload`, spec § 5.16), and four optional section
fields on `volume.difference` (spec § 5.2).

1. **General across schemes.** `scheme` names the partition family from a
   closed vocabulary (`ziegler-rauk`, `lmo-eda`, `gks-eda`,
   `kitaura-morokuma`, `almo-eda`, `sapt`, `led`, `many-body`) or an `x_`
   name; `variant` is the producer's own name. Every scheme writes the same
   three things: the fragments, the terms with what each belongs to, and the
   additivities the scheme guarantees.
2. **Fragments.** At least two disjoint interacting fragments, which need not
   cover every atom (an environment), with charge, multiplicity,
   `spin_flip` (electron-sharing bonds), `basis` (`own` or `supersystem`,
   i.e. counterpoise) and a reference energy. Sub-fragments name their
   parent and subdivide it, for functional-group partitions (F-SAPT).
3. **Terms.** Each term has a `name` from a vocabulary of nineteen names or
   an `x_` name, an energy, and optionally `fragments` (absent: the whole
   interaction; one: a per-fragment term such as preparation; two: a pair
   term; more: n-body), `directed` (an ordered donor-acceptor pair),
   `spin`, `parent` (the term it is a part of) and `order`. The key
   (`name`, `fragments`, `spin`, `parent`) is unique, and exactly one term is
   the whole-system interaction.
4. **Sum rules are declared, not assumed.** Schemes differ in what adds up to
   what, so a producer states each additivity (`total`, `parts`,
   `tolerance`, default 1e-6 hartree) and validators check it, reporting
   the new code `E_SUM_RULE`. A consumer must not add terms that no rule
   relates.
5. **Energies** are `{value, units}` objects in an energy unit, as in the root
   `energies` block (§ 3.6); hartree is recommended, and a producer may keep
   the unit it prints. Any other unit is `E_UNIT_CONTRADICTED`.
6. **Orbital pairs.** An optional NOCV or COVP table: index per spin
   channel, eigenvalue with an explicit `eigenvalue_convention` (`per_spin`
   as ADF and BAND print it, or `spin_summed`), energy, donor and acceptor
   fragments, per-k eigenvalues and energies of a periodic decomposition,
   and `density_ref`. The orbitals themselves are not part of the kind yet; a
   later additive revision may add them as an optional member.
7. **Densities.** NOCV deformation densities, the orbital-relaxation density
   and the interaction density stay `volume.difference` sections, which name
   their decomposition with `decomposition_ref`, `decomposition_role`, `pair_index` and
   `pair_spin`; validators resolve both directions (`E_REF_UNRESOLVED`).
8. **Periodic decompositions** give their k-points as a
   `$defs/BlochKpointsPayload` (the representation of `wavefunction.bloch`),
   an optional Monkhorst–Pack `mesh`, and `orbital_pairs_gamma_only` for
   codes that compute NOCVs at Γ only.

**Evidence.** Real outputs mapped onto the payload and validated: BAND
pEDA-NOCV (H2O on h-BN, CO on MgO(001), H2O on H-terminated Si(001) at Γ and
on a 5×3 k-mesh), including BAND's kinetic, electrostatic and
exchange–correlation split of the steric and orbital terms as sub-terms with
sum rules at the printed precision; vibe-qc pEDA-NOCV with deformation
densities (H2O on h-BN with own and ghost fragment bases, the water dimer in
three cells); and vibe-qc molecular LMO-EDA and Kitaura–Morokuma of one water
dimer as two `energy_decomposition` sections of one archive. Sample runs of ADF (EDA-NOCV of a
water dimer, a water trimer and ethane from spin-flipped methyl radicals),
ORCA 6.1 (EDA-NOCV and DLPNO-CCSD(T) LED), Psi4 1.9 (SAPT0, F-SAPT) and CP2K
2026.1 (ALMO-EDA) are being mapped the same way. The corpus has one positive
archive per scheme shape and one negative archive per rule.

**Readings.** (a) The kind is named `energy_decomposition` rather than the
acronym `eda`, so that its name reads for people who do not know the method;
the section fields of `volume.difference` follow as `decomposition_ref` and
`decomposition_role`. (b) The per-k orbital-pair arrays stay in the JSON
payload: their size is pairs × k-points numbers, small next to any volume.
(c) A shared fragment model (named atom groups that counterpoise,
charge-transfer analysis, QM/MM regions and viewers could also name) was
considered and deferred: the fragments stay inside the payload. If such a
model is added later, each decomposition fragment can gain an optional
reference to a shared group, which is an additive change. (d) An unknown
`scheme` that is not an `x_` name stays a schema error (`E_PAYLOAD_SCHEMA`),
by maintainer decision of 2026-11-14. A producer with a new partition writes
an `x_` name until the vocabulary gains it, so it need not wait for a
registry change. The proposer's alternative, a warning, was not adopted.

**Compatibility.** Additive: a new kind and four new optional section
fields of an existing kind. No `qvf_version` change; consumers that do not
know `energy_decomposition` list it as unsupported, as for any new kind.

### 2026-11-05: X-ray absorption and emission and Mössbauer spectra

**Status.** Accepted by the maintainer on 2026-11-05 under "Change
process" (vibyverse/qvf#19), which adds a new canonical kind directly when a
clear ecosystem need exists and a reference consumer will render it, with
the readings at the end of this record settled as proposed. It is a public
contract change. Format review P13 named `spectra.xas` and
`spectra.mossbauer` as kinds added on demand, and its coverage matrix lists
"Mössbauer, XAS/XES, other spectroscopies" as having no canonical carrier.
Producers may write the three kinds once a toolkit release carries them.

**Decision.** Three canonical kinds, each with the one JSON member
`spectrum` (spec § 5.4), appended to the end of `registry.json`
`canonical_kinds` so that no existing kind changes its position.

1. **`spectra.xas`** (X-ray absorption) and **`spectra.xes`** (X-ray
   emission) are one-dimensional spectra on the shared
   `$defs/SpectrumPayload`. § 4.3 gives their x axis in eV. Every existing
   one-dimensional rule applies unchanged: one length for `frequencies`,
   `intensities` and `x`, `x_units`/`y_units`/`broadening.units` as unit
   names, and `states_ref` with `peaks[].assignment.state_index` resolved
   against an `excited_states` section.
2. `SpectrumPayload` gains the optional block **`xray`**
   (`$defs/XraySpectrumBlock`, strict with `x_` keys): `edge` (required,
   IUPAC notation `K`, `L1` to `L3`, `M1` to `M5`, `N1` to `N7`, `O1` to
   `O5` and the unresolved pairs `L2,3`, `M2,3`, `M4,5`, `N2,3`, `N4,5`,
   `N6,7`, `O2,3`, `O4,5`), `element`, `atom_indices` (distinct atom
   indices), `core_orbital` (`1s`, `2p`, `2p3/2`), `line` (XES, free text
   such as `Kβ2,5`), `intensity` (`oscillator_strength`,
   `cross_section_mb`, `normalized`, `arbitrary`) and `energy_shift_ev`.
   The peak `assignment` gains `atom_index`. Producers SHOULD write `xray`
   in the two X-ray kinds.
3. Two schema rules tie `y_units` to `xray.intensity`: cross sections
   (megabarn) carry no `y_units`, and the other three quantities declare
   `dimensionless` when they declare anything. A contradiction is
   `E_PAYLOAD_SCHEMA`.
4. **`spectra.mossbauer`** has the strict payload
   `$defs/MossbauerSpectrumPayload`: `isotope` (`57Fe` when absent),
   `reference`, `temperature_k`, `calibration` (`alpha`, `c` required,
   `beta`, `label`, for δ = alpha (ρ(0) − c) + beta) and `sites` (at least
   one), each site `$defs/MossbauerSite` with `atom_index` (required),
   `symbol`, `label`, `isomer_shift_mm_s`, `quadrupole_splitting_mm_s`,
   `asymmetry` (0 to 1), `efg_au` (3 × 3), `contact_density_au` (> 0),
   `hyperfine_field_t`, `linewidth_mm_s` (> 0) and `population` (0 to 1).

No finding code is added and no handwritten validator rule is new: the
payload definitions carry the checks, and the reference validators already
key their one-dimensional rules on the payload definition. Two places that
listed the one-dimensional kinds by name (the C++ reader's `states_ref`
collection and the C++ writer's unit check) now include the X-ray kinds.
**No `qvf_version` bump.**

**Sources.** The field set is the intersection of what these programs and
methods print, so that each can be written without a vendor field:

* ORCA 6 manual, the sections on X-ray absorption and emission spectra
  and on Mössbauer parameters (`%tddft` with `OrbWin` or `XASLoc`,
  DFT/ROCIS, `%eprnmr` with `rho` and `fgrad`): per transition an energy and an oscillator
  strength split into electric dipole, magnetic dipole and quadrupole
  parts. S. DeBeer George, T. Petrenko, F. Neese, *J. Phys. Chem. A*
  **112**, 12936 (2008), TDDFT Fe K pre-edges. N. Lee, T. Petrenko,
  U. Bergmann, F. Neese, S. DeBeer, *J. Am. Chem. Soc.* **132**, 9715
  (2010), Kβ valence-to-core XES from ground-state orbitals.
  M. Roemelt, D. Maganas, S. DeBeer, F. Neese, *J. Chem. Phys.* **138**,
  204101 (2013), DFT/ROCIS L edges.
* Q-Chem 6 (E. Epifanovsky et al., *J. Chem. Phys.* **155**, 084801
  (2021)): TDDFT with a restricted excitation window
  (N. A. Besley, F. A. Asmuruf, *Phys. Chem. Chem. Phys.* **12**, 12024
  (2010)), CVS-ADC (J. Wenzel, M. Wormit, A. Dreuw, *J. Comput. Chem.*
  **35**, 1900 (2014)) and ΔSCF core states with MOM
  (N. A. Besley, A. T. B. Gilbert, P. M. W. Gill, *J. Chem. Phys.* **130**,
  124308 (2009)).
* PySCF (Q. Sun et al., *J. Chem. Phys.* **153**, 024109 (2020)): TDDFT on
  a restricted occupied window and ΔSCF with `scf.addons.mom_occ`, with
  energies in hartree, which `x_units: "hartree"` declares.
* Review: P. Norman, A. Dreuw, *Chem. Rev.* **118**, 7208 (2018).
  Notation: R. Jenkins, R. Manne, R. Robin, C. Senemaud, *X-Ray
  Spectrom.* **20**, 149 (1991), IUPAC X-ray notation.
* Mössbauer: F. Neese, *Inorg. Chim. Acta* **337**, 181 (2002) and
  M. Römelt, S. Ye, F. Neese, *Inorg. Chem.* **48**, 784 (2009), the linear
  isomer-shift calibration against ρ(0). P. Gütlich, E. Bill,
  A. X. Trautwein, *Mössbauer Spectroscopy and Transition Metal Chemistry*
  (Springer, 2011), the parameters, sign conventions and units.

**Units the vocabulary cannot name.** The § 4.3 vocabulary, with the
compound names of vibyverse/qvf#11 (accepted the same day, record below),
has no area (megabarn), velocity (mm/s), magnetic flux density (tesla) or
EFG unit (E_h / (e bohr²), which would be `hartree_per_e_bohr2`). The
decision uses only names already in the vocabulary and adds none: cross sections are
stated through `xray.intensity: cross_section_mb` with `y_units` absent,
and the Mössbauer payload fixes its units by field name, as `spectra.epr`
does with MHz, so it has no `units` object. The contact density is
`e_per_bohr3`, now a name, but it is fixed by its field name as well, so
that the payload has one convention. The #11 spelling rule cannot form a
name for mm/s, because `mm` is not a unit name, so `megabarn`, `mm_per_s`
and `tesla` would be new base names. Adding them later is additive, and
the field names stay valid. Spec § 9 gains item 10 for this gap.

**Readings to confirm.** (a) `xray` is SHOULD, not REQUIRED, in the X-ray
kinds. Requiring it needs a second payload definition, which every
reference validator would have to recognize as one-dimensional. SHOULD
keeps the shared payload and its rules intact. (b) Adding the typed `xray`
key and `assignment.atom_index` to the typed-open `SpectrumPayload` would
reject an existing archive that already used those names with another
type. No producer or corpus archive does, and `raman` and `uvvis` were
added the same way. (c) ORCA's multipole split of the oscillator strength
is not carried, and `intensities` holds the total. A later block such as
`xray.components` is additive. (d) XPS binding energies get no kind and
use `spectra.generic` with `x_units: "ev"`. (e) Not checked by a
validator: atom indices against the structure (as for NMR and EPR), the
sum of the populations, δ against `calibration`, and ΔE_Q and η against
`efg_au`. (f) `quadrupole_splitting_mm_s` and `hyperfine_field_t` may be
signed. (g) The registry `promotions` entries are ordinary entries, as for the
other kinds added directly.

**Compatibility.** Every archive that was valid stays valid with the same
meaning, and every frozen positive, negative and legacy archive keeps its
verdict. Readers that do not know the three kinds treat them per the
unsupported-kind rules. Producers: Python `add_xray_spectrum(kind, energies,
intensities, edge=, …)` and `add_mossbauer(sites, …)`, and `add_spectrum`
accepts the three kinds. C++: the generated typed kinds `SpectraXAS`,
`SpectraXES`, `SpectraMossbauer` with `XraySpectrumBlock` and
`MossbauerSite`, and `add_spectrum` with a JSON payload. The C ABI gains
the generated `qvf_writer_add_spectra_xas`, `_xes` and `_mossbauer`
entry points. The corpus gains `spectra_xas_tddft.qvf`,
`spectra_xas_dscf.qvf` and `spectra_mossbauer.qvf`, and the negative corpus
`xas_edge_label`, `xas_xray_unknown_key`, `xas_cross_section_y_units`,
`xes_oscillator_strength_y_units`, `xes_length_mismatch`,
`xas_state_index_unresolved`, `mossbauer_asymmetry_range`,
`mossbauer_unitless_key` and `mossbauer_no_sites`.

### 2026-11-04: Volumes name their wavefunction and orbital

**Status.** Accepted by the maintainer on 2026-11-05 under "Change
process" (extend a canonical kind with optional fields, vibyverse/qvf#17),
with the names and rules below settled as proposed. It is a public
contract change. Producers may write the new fields once a toolkit release
carries them.

**Decision.** Spec § 5.2 gains the subsection *Volumes of a
wavefunction*. (1) `volume.density`, `volume.spin` and `volume.orbital`
may carry the optional section field `wavefunction_ref`, the `id` of the
`wavefunction.gto` section (§ 5.3) the field was computed from. (2)
`volume.orbital` may also carry `mo_index`, an integer ≥ 0, the 0-based row
of the orbital in that section's coefficient member, which requires
`wavefunction_ref`, and `spin`, `"alpha"` or `"beta"`, which requires
`mo_index` and names `mo_coefficients_alpha` or `mo_coefficients_beta`.
`spin` is present exactly when the referenced section carries the α and β
coefficients of an unrestricted wavefunction and absent when it carries
`mo_coefficients`. (3) Natural transition orbitals need no further field:
when the referenced section is an NTO section, `mo_index` is the index of
the pair of a hole and a particle orbital, and that section's `mo_metadata` already states
the role (`nto_role`) and the state (`state_ref`, `state_index`). (4)
Validators check that `wavefunction_ref` names a `wavefunction.gto`
section, that `mo_index` is a row of the member it selects (read from the
manifest `shape`), and that `spin` is present exactly when needed. Each
violation is `E_REF_UNRESOLVED` at the section field. The schema states the
two dependencies as `dependentRequired`, so a `mo_index` without
`wavefunction_ref` or a `spin` without `mo_index` is `E_SCHEMA`. No new
finding code, member, kind or unit. (5) The conformance corpus gains
`volume_wavefunction_ref.qvf` (an RHF and a UHF triplet wavefunction and one
NTO pair of H2, with a density, a spin density and six orbital volumes), and
the negative corpus `volume_wavefunction_ref_wrong_kind.qvf`,
`volume_orbital_mo_index_out_of_range.qvf`, `volume_orbital_spin_missing.qvf`,
`volume_orbital_spin_restricted.qvf` and
`volume_orbital_mo_index_without_ref.qvf`. (6) Writers: Python
`add_volume(..., wavefunction_ref=, mo_index=, spin=)` and C++
`QvfWriter::link_volume_wavefunction(volume_id, wavefunction_ref, mo_index,
spin)` refuse a reference, row or spin that the added wavefunction does not
support. The PySCF grid exporter (`add_density_grid`, `add_orbital_grid`)
writes the fields and keeps writing the wavefunction id as `group`. **No
`qvf_version` bump.**

**Background.** The PySCF grid exporter (WP-62) found the gap. A viewer
that shows an orbital volume needs the orbital's energy, occupation and
symmetry label to label the plot and to match it with the orbital list, and
for an unrestricted wavefunction it needs to know which spin channel the row
belongs to. QVF v1 had no field for either. The exporter wrote the
wavefunction id as `group`, which § 4.1 defines as a display label without
meaning, and the row only in the section id and `label`, which carry no
meaning either (§ 4.1, *Section ids carry no meaning*).

**Alternatives considered.**

* *A generic § 4.1 field on every section.* Rejected for now. Only a few
  kinds are computed from one wavefunction, and a generic field would need a
  stated meaning for spectra, bands or trajectories. Widening the field to
  more kinds later is additive.
* *Fields in the grid payload.* Rejected. `$defs/VolumeGridPayload` is
  strict and shared with `basis.ao` and the `volume_grid` of
  `reaction.path`, and it is an archive member: a reader would have to
  inflate and parse a member to learn a link that the manifest can state.
  The precedent, `excited_states_ref` and `state_index` of
  `volume.transition_density`, is at section level.
* *Reusing `group`, `component` or `label`.* Rejected. They are free text
  that a validator cannot resolve, and giving them meaning would change the
  reading of archives already written.
* *One nested object, such as `orbital: {wavefunction_ref, row, spin}`.*
  Rejected. No section field of QVF is a nested reference object, and flat
  fields follow `excited_states_ref` / `state_index` and the
  `wavefunction_ref` of `excited_states` (§ 5.12).
* *A 1-based index, or the names `mo`, `mo_row` or `orbital_index`.* Rows of
  a coefficient member are 0-based wherever QVF names them (`from_mo` and
  `to_mo` of § 5.12), so `mo_index` is 0-based too. It differs from
  `state_index`, which holds a 1-based `index` value and not a position. The
  spec says so where it defines the field. The name is open to revision.
* *`spin` always optional, or always required.* An optional `spin` leaves
  the row of an unrestricted wavefunction ambiguous. A required `spin` would
  add a redundant field to every restricted orbital. A `spin` on a one-set
  wavefunction is rejected rather than ignored, because it signals a
  producer that assumed another spin layout. The values `"alpha"` and
  `"beta"` are those of a contribution's `spin` (§ 5.12).
* *NTO fields on the volume (`nto_role`, a pair index).* Rejected. The
  referenced section states both, and a copy on the volume could disagree
  with it.
* *Finding codes.* All violations are `E_REF_UNRESOLVED`, as for a
  `state_index` that names no state and for a missing or ambiguous NTO
  partner: the triple (`wavefunction_ref`, `mo_index`, `spin`) is one
  reference to an orbital row, and it either resolves or it does not.
  `E_MEMBER_MALFORMED` describes member payloads, and these are section
  fields.

**Deferred.** `wavefunction.bloch` and `volume.complex` (a k-resolved
orbital would also need a k-point index), and the other volume kinds that
may be computed from a wavefunction, such as `volume.elf`,
`volume.potential` and `volume.laplacian`. Each is an additive extension of
the same field. `volume.transition_density` already reaches its
wavefunction through `excited_states_ref` and the `wavefunction_ref` of the
`excited_states` section, and `volume.difference` through its operands.

**Compatibility.** Strictly additive. Every archive that was valid stays
valid: the fields are optional, and the `Section` schema already accepted
unknown section keys, so no existing archive gains a finding unless it
already carried a key named `wavefunction_ref`, `mo_index` or `spin` on one
of the three kinds with another meaning, which no known producer wrote (the
PySCF exporter on main wrote `group` only). Older toolkits see the fields
only in new archives, as unknown optional section fields: the v1 schema and
validators before this change accept such an archive without a finding and
do not check the references (checked: the schema and the Python validator
of main report nothing for `volume_wavefunction_ref.qvf`). A consumer that
ignores the fields behaves as before, and `group` is still written by the
PySCF exporter. Writers gain optional parameters and one C++ method, and
the generated typed C++ kinds gain `VolumeDensityFields`,
`VolumeSpinFields` and `VolumeOrbitalFields`. The `registry.json` kind
list does not change, because no kind is added or promoted.

### 2026-11-04: The data unit of a volume grid checked per kind

**Status.** Accepted by the maintainer on 2026-11-05 under "Change
process" (vibyverse/qvf#20), with the finding code (`E_UNIT_CONTRADICTED`, a
new error), the scope (five kinds) and the readings at the end of this record
settled as proposed. It is a public contract change.

**Decision.** Reading (b) of the compound unit names record left one fixed
unit unchecked: the grid payload (`$defs/VolumeGridPayload`) serves every
`volume.*` kind, so the schema cannot fix `grid.units.data` per kind. A
semantic check now does. Where spec § 4.3 and § 5.2 fix the unit of `data`
and the vocabulary names it, a grid `units.data` that is another unit name
contradicts the table and is the new error **`E_UNIT_CONTRADICTED`**
(Appendix B):

| Kind | Fixed `units.data` |
|---|---|
| `volume.density` | `e_per_bohr3` |
| `volume.transition_density` | `e_per_bohr3` |
| `volume.potential` | `hartree_per_e` |
| `volume.rdg` | `dimensionless` |
| `volume.laplacian` | `e_per_bohr5` |

The Python, C++, JavaScript and Rust validators run it as a semantic check,
with or without the JSON Schema check. `volume.orbital` (an amplitude in
bohr^(−3/2), which has no unit name), `volume.difference` (the unit of its
operands) and the kinds § 5.2 leaves open (`volume.spin`, `volume.elf`,
`volume.generic`, `volume.vector`, `volume.complex`, `volume.series`) are
not checked. Spec § 4.3 ("Declared units"), § 6 and Appendix B state the
rule. The negative corpus gains `unit_grid_data_contradicts_kind.qvf` (a
`volume.density` grid that declares `hartree_per_e`). **No `qvf_version`
bump**, no schema or registry change, and no package version change.

**Why a new code.** Appendix B gives a new check a new code; codes are added,
never renamed. `E_PAYLOAD_SCHEMA` reports a payload against its `$defs`
definition, and the definition is not what this archive violates, so a
validator without a schema engine would otherwise emit a schema code while
it reports `W_SCHEMA_SKIPPED`. `W_UNIT_UNKNOWN` is about strings outside the
vocabulary. A warning was rejected because § 4.3 already calls the
contradiction an error, and a later upgrade would need a second code.

**Rationale for no bump.** The check encodes a rule § 4.3 stated before
("another name there contradicts the table"), as the `const` entries of the
2026-10-08 and 2026-11-04 records did for keys the schema can reach. An
archive it rejects already contradicted § 4.3. Every corpus, negative and
legacy archive keeps its verdict (`conformance/run_conformance.py` and the
C++, JavaScript and Rust runners), and the positive corpus archives that
declare a grid `data` unit declare the fixed one.

**Compatibility.** Producers: an archive that declares the fixed unit, or
none, is unchanged. An archive that declares another unit name for one of
the five kinds validated before and is now rejected. Its values were never
in that unit by the table, so a consumer that honoured the declaration read
them wrong; the fix is to drop or correct the declaration. Consumers: no
change. Validator authors: `E_UNIT_CONTRADICTED` is a new code, appended
after `E_NORMALIZATION` so that the generated code order is unchanged for the
earlier codes. Writers: the Python `add_volume` and the C++ writer check
declared units against the schema's fixed units, which do not include
`units.data`, so they still write such a grid. Teaching them the table
of kinds is a separate writer change.

**Registry.** No entry changes. The change enters `CHANGELOG.md` through its
`changelog.d` fragment.

**Readings to confirm.** (a) Only a unit name contradicts. A string outside
the vocabulary is `W_UNIT_UNKNOWN` (and `E_PAYLOAD_SCHEMA` with a schema
engine) and not also `E_UNIT_CONTRADICTED`, so one defect gives one semantic
finding; `unit_compound_unknown.qvf` keeps its expectations. (b)
`volume.transition_density` and `volume.rdg` are included because § 4.3
fixes their units as well, beyond the three kinds the earlier bullet named.
(c) The table of kinds lives in each validator beside the volume shape
table; it is not generated, because the schema does not hold it. (d) The
finding points at the grid member spec, like the other grid findings.

### 2026-11-04: Compound unit names in the unit vocabulary

**Status.** Accepted by the maintainer on 2026-11-04 under "Change
process" (vibyverse/qvf#11), with the readings at the end of this record
settled as proposed. It is a public contract change. Producers may write the
new names once a toolkit release carries them.

**Decision.** The unit vocabulary of spec § 4.3 and
`$defs/UnitName` gains twenty **compound unit names**, appended after
`dimensionless` so that the 25 names of the 2026-10-08 record keep their
order, their C++ enumerators and their meaning:

| Unit name | Quantity | Fields that are fixed in it or commonly take it |
|---|---|---|
| `angstrom-1` | reciprocal length | `fermi_surface.mesh.reciprocal_lattice` |
| `gpa-1` | compliance | `properties.elastic` `compliance` |
| `angstrom_per_fs` | velocity | `trajectory` / `reaction.path` `velocities` |
| `hartree_per_bohr` | force, energy gradient | `trajectory` / `reaction.path` `gradient`, `atom_properties` `force_eh_bohr`, `job.spec` `convergence` |
| `hartree_per_bohr2` | force constant | `hessian.matrix` |
| `hartree_per_bohr3` | stress, energy density | `forces.stress`, QTAIM energy densities |
| `ev_per_angstrom` | force, energy gradient | custom `atom_properties` roles of producers that work in eV and Å |
| `hartree_per_e` | electric potential | `volume.potential` |
| `hartree_per_e_bohr` | electric field | `volume.vector` electric fields |
| `e_per_bohr3` | charge density | `volume.density`, `volume.transition_density`, QTAIM `rho` |
| `e_per_bohr4` | density gradient | `volume.vector` density gradients |
| `e_per_bohr5` | density Laplacian | `volume.laplacian`, QTAIM `laplacian` |
| `e_bohr` | dipole moment, atomic units | `excited_states` `transition_dipole`, atomic dipoles |
| `e_bohr2` | quadrupole moment, atomic units | atomic quadrupoles |
| `debye_angstrom` | quadrupole moment | `properties.electric` `quadrupole` |
| `debye_angstrom2` | octupole moment | `properties.electric` `octupole` |
| `e2_bohr2_per_hartree` | polarizability, atomic units | `properties.electric` `polarizability` |
| `e3_bohr3_per_hartree2` | first hyperpolarizability, atomic units | `properties.electric` `hyperpolarizability` |
| `c_per_m2` | piezoelectric stress coefficient | `properties.dielectric` `piezoelectric` |
| `states_per_ev` | density of states | `dos.total` `dos`, `dos.projected` `projections` |

Spec § 4.3 gives each its SI value from the constants the table already uses
(CODATA 2018 for a₀, E_h and amu, and the exact SI values of e, c and h), for
example E_h / a₀ = 8.2387234983 × 10⁻⁸ N and e a₀ = 8.4783536255 × 10⁻³⁰ C m.
The payload definitions fix the new names where § 4.3 or § 5 already fixes
the unit, as `const` entries of their `units` objects: trajectory and
reaction path `velocities` and `gradient`, Fermi `reciprocal_lattice`,
`excited_states` `transition_dipole`, the four electric multipole and
response fields, the elastic `compliance` and the dielectric `piezoelectric`.
Spec § 5.2, § 5.5, § 5.6, § 5.7, § 5.12, § 5.13 and § 9 item 7 now name
these units instead of saying the vocabulary cannot. The corpus gains
`units_compound_molecular.qvf` and `units_compound_periodic.qvf`, the
negative corpus `unit_compound_unknown.qvf` (`e_per_angstrom3`, a spelling
the rule allows but the list does not hold) and
`unit_compound_contradicts_fixed.qvf` (a compliance declared `gpa`).
**No `qvf_version` bump**, and no package version change.

**Inventory.** Every field of § 4.3 and of the payload tables whose unit had
no name was listed. A field is named when its unit is fixed and a payload
`units` object can restate it, or when a payload leaves the unit open (QTAIM
point fields, a grid's `data`, a `volume.series` axis, custom
`atom_properties` roles) and the unit is the one producers write. Left
without a name, and still fixed by their tables: the atomic unit of a
magnetic dipole (e ħ / mₑ), the 10⁻⁴⁰ cgs rotatory strength (its unit is in
its field name), the Bohr magneton, an orbital amplitude (bohr^(−3/2)), the
mass weighted Hessian, Gaussian exponents (bohr⁻²) and ECP coefficients,
which no `units` object declares, and an atomic unit of velocity
(bohr per atomic time unit), which no field is stored in. The derivative
units of `forces` and `hessian` are declared through `units.energy` and
`units.length` (`$defs/DerivativeUnits`) and stay as they are, so force constants
in eV and Å such as `ev_per_angstrom2` are not added.

**Why a closed list and not a unit grammar.** The inventory needs twenty
names, all products and quotients of units QVF already names, and all
three validators compare strings against one generated table. A grammar
would make every consumer parse, normalise and compare expressions
(`hartree/bohr`, `Eh/a0`, `hartree bohr^-1`), would admit units no field
holds, and would give two spellings to one unit, the D12 problem the
vocabulary was created to solve. The names therefore follow a **spelling
rule** that § 4.3 states (unit names joined with `_`, the denominator after
one `_per_`, a power as a trailing digit, a lone reciprocal as `-1`, which
are the patterns of `kcal_per_mol`, `bohr3` and `cm-1`), but the rule is not
a grammar: a consumer must not parse a name, and a string the rule could produce but
the list does not hold is not a unit name. A later revision can add names
the same way. A grammar remains possible if an inventory ever needs open
composition, and would be a separate decision.

**Rationale for no bump.** Appending names to an enum is the additive case of
"Change process": no member, kind or default unit changes, nothing becomes
required, and every archive the reference writers emitted before and every
frozen corpus, negative and legacy archive validates with the verdict it had
(`conformance/run_conformance.py`, the C++ and JavaScript runners). The new `const`
entries constrain keys that could previously hold any unit name, but no
earlier unit name equals the unit the table fixes for them, so any earlier
declaration of those keys already contradicted § 4.3 ("a declared unit that
contradicts it is an error"). They encode an existing rule, as the
2026-10-08 record did for `origin` and `coords`.

**Compatibility.** Archives that use none of the new names are unchanged for
every reader. Format version 1 identifies the archive format, not a toolkit
release (`docs/cli.md`, "Choose and record the validator"), and does not promise that an older
toolkit accepts a later optional addition. An archive that writes a new
name is read by an older toolkit as follows: a validator that runs the JSON
Schema (the Python reference with `jsonschema`, and the C++ and JavaScript
references by default) reports `E_PAYLOAD_SCHEMA` and `W_UNIT_UNKNOWN` and
rejects the archive. The Python reference validator on main before this change rejects
`units_compound_molecular.qvf` with 12 errors and 10 warnings and
`units_compound_periodic.qvf` with 2 and 2. A validator without a schema
engine accepts it with `W_UNIT_UNKNOWN`, and the values themselves are in
the units § 4.3 always fixed, so a reader that ignores declarations reads
them correctly. Producers: write the new names only once the consumers you
target pin a qvf release that has them (see "QVF in the vibe-qc family").
Writers: the Python and C++ writers accept the names through the generated
tables and still refuse an unknown name or a contradicted fixed unit.
Library authors: the C++ `Unit` enum gains twenty enumerators after
`Unit::Dimensionless` and `kUnitCount` becomes 45, and the generated typed
`units` records of the trajectory, reaction path, Fermi mesh, excited states
and the three property payloads gain optional fields, so code that
initialises those aggregates by position must be updated. `convert()` in
Python, C++ and JavaScript still handles only lengths and energies.

**Registry.** `registry.json` registers kinds and namespaces, not units, so
the change touches no registry entry and promotes nothing there. It enters
`CHANGELOG.md` through its `changelog.d` fragment.

**Readings settled at acceptance.** (a) The `const` entries above stay. They
narrow keys that the schema used to accept with any unit name, but only
where every earlier name already contradicted § 4.3. (b) A grid `units.data`
is not fixed per kind, because one grid payload serves every `volume.*`
kind. A `volume.density` grid that declares `hartree_per_e` contradicts
§ 4.3, and no v1 validator detects it yet. A semantic check per kind can be
added later as an additive validator rule. (c) The spellings stay:
`states_per_ev` (not `per_ev`, so the name says what is counted),
`c_per_m2` (the SI symbol in lower case, as in `gpa` and `hz`) and
`angstrom` in compounds, while the volume keeps its earlier name `a3`.
(d) `ev_per_angstrom` stays. Custom `atom_properties` roles have no fixed
unit, and producers that work in eV and Å should not have to convert to
declare them. Fields with a fixed unit still take `hartree_per_bohr`.

### 2026-11-04: The overlap of Γ-point `wavefunction.gto` orbitals

**Status.** Accepted by the maintainer under "Change process" as a
clarification of normative text (vibyverse/qvf#12).

**Decision.** Spec § 5.3 gains the subsection *Γ-point orbitals of
a periodic structure* under *AO overlap and density matrices*, and Appendix
A.1 one sentence. For a `wavefunction.gto` section whose structure has a
periodic axis: (1) `overlap` is the AO overlap `⟨χ_μ|χ_ν⟩` without lattice
images, as § 5.3 already defines it, and its diagonal is checked against
Appendix A.1 unchanged. (2) The orbitals are expanded in the Γ-point Bloch
sums of the AOs (§ 5.3.1 with k = 0 and N = 1), their orthonormality and
the electron count `tr(P S)` refer to the lattice-summed overlap
`S_Γ = Σ_T ⟨χ_μ(r)|χ_ν(r − T)⟩`, and Mulliken-type populations use `S_Γ`.
Consumers build `S_Γ` from `basis`, `lattice_vectors` and `pbc`, and **MUST
NOT** report the non-orthonormality of such orbitals in `overlap` as a defect.
No member, kind, unit, finding code or validator rule changes. **No
`qvf_version` bump.**

**Rationale.** The PySCF Γ-point exporter (vibyverse/qvf#9) found the gap.
§ 5.3 said that `tr(P S)` is the number of electrons, which is true only in
`S_Γ`. For diamond in GTH-SZV/GTH-Pade (2-atom cell, 15³ mesh, RHF),
`tr(P S_Γ)` is 8.000 and `tr(P S)` with the AO overlap is 9.62. The canonical
orbitals are orthonormal in `S_Γ` to 7e-11 and deviate from orthonormality
in `S` by up to 3.0. A producer that wrote `S_Γ` as `overlap` to make `tr(P S)` hold fails
`E_NORMALIZATION`: the `S_Γ` diagonal is 2.37 for the carbon s function and
0.50 for each p function. Both readings of § 5.3 were defensible, and the
clarification picks the one the definition of `overlap` and the validators
already imply. `S_Γ` is also the S(k) of `wavefunction.bloch` (§ 5.3.1) at
Γ, so the Γ-only and the k-resolved kinds now state the same metric.

**Compatibility.** Every archive that is valid stays valid, and every
finding stays as it is: no validator, schema or corpus change. An archive
whose `overlap` is `S_Γ` with non-negligible images already fails
`E_NORMALIZATION`. One whose images are too small to change the diagonal at
1e-6 still passes, and its off-diagonal deviation from `⟨χ_μ|χ_ν⟩` is as
small as those images. Molecular sections are unaffected, since `S_Γ` is
`overlap` without a periodic axis. A consumer that evaluated a periodic
Γ-point orbital from the in-cell AOs alone, without images, was already
outside "Γ-point crystalline orbitals" and sees a difference wherever the
images contribute.

**Deferred: a member for `S_Γ`.** The maintainer decided not to add one for
now. An optional `wavefunction.gto` member, for example `overlap_lattice`
(float64 `[n_ao, n_ao]`, allowed only with a periodic axis), would let a
validator check `Σ C̄ S_Γ C = 1` and `tr(P S_Γ) = n_electrons` from the
archive alone. That whole-matrix check would also catch an `m` permutation
or a sign flip within a spherical shell, and a wrong `lattice_vectors` or
`pbc`, none of which the A.1 diagonal sees. A later proposal has to settle
which `orbital_kind` values must be orthonormal (`custom` and NBO sets may
not be), the tolerance, whether the same check applies to molecular
`overlap`, and whether a second Γ-point producer should exist first. Adding
the member then is the additive case.

### 2026-10-30 — Typed secondary-structure range ends and classes (#28)

**Decision.** `$defs/BiomoleculeSecondaryStructure` gains the optional typed
fields `start_insertion_code` and `end_insertion_code`, `helix_class` (the PDB
helix class 1-10, `helix` ranges only), and `sheet_id` and `strand` (`sheet`
ranges only). Spec § 5.1 (*Secondary-structure ranges*) makes each range end a
residue by the (`chain`, seq, insertion code) key of #18, and lets a range name
an end that the structure does not contain. Added **under v1**: every field is
optional, the additive case, so there is no `qvf_version` bump.

**Rationale.** A range bounded by `start_seq` and `end_seq` alone cannot start
at residue 10A once residues 10 and 10A are distinct (#18). The schema already
asked consumers to prefer supplied ranges because a producer knows alpha from
pi from 3-10 helices, but gave that knowledge no field. The PDB converter
(WP-48) maps `HELIX`/`SHEET` records losslessly apart from strand sense and
registration.

**Compatibility.** An archive without the fields reads as before, and a
consumer that ignores them reads each range by chain and numbers. vibe-view
reads only `type`, `chain`, `start_seq` and `end_seq`, so the fields are safe
for it. Strand sense and registration remain unrepresented. Consumers pin a
qvf release before writing the fields.

### 2026-10-26 — Explicit real-solid-harmonic signs (#24)

**Decision.** Appendix A.2 now states the real-solid-harmonic convention
already used by the reference producers: `m = −l … +l`, sine for negative
`m`, cosine for positive `m`, no Condon–Shortley phase, and the axial
Cartesian normalization of A.1. A general formula and the five `d`
polynomials specify both signs and scale. The literature references are
Helgaker, Jørgensen and Olsen, eqs. 6.4.19–6.4.21 and 6.4.47–6.4.50, and
Schlegel and Frisch (1995), cited in A.2.

**Rationale.** The PySCF adapter acceptance (#23) exposed an omission in
the prose: ordering and overlap diagonals alone cannot distinguish a
flipped spherical component. Its independent orbital evaluator checks
the real-solid-harmonic convention through `l = 5`; the accepted PySCF
2.14.0 and vibe-qc comparison agrees in AO density to about `1e-8`,
including a basis with `f` shells. The clarification describes that
existing implementation practice, rather than choosing new phases.

**Compatibility.** No archive changes meaning, and no format-version,
schema, registry, writer, validator finding code or corpus change is
needed. `E_NORMALIZATION` retains its diagonal-only scope. The frozen
family remains on toolkit v0.6.0; this clarification is included in the
next compatible toolkit release.

### 2026-10-23 — `reaction.scheme` step energies (#16)

**Decision.** The reserved step key `energies` of `reaction.scheme` is
specified as `$defs/ReactionStepEnergies`, version 1: `deltas` (`energy`,
`enthalpy`, `gibbs_free_energy`, each `value_eh` with optional `kcal_mol`),
one `temperature_k` / `pressure_atm` for thermal quantities, and one term per
reactant and product carrying its signed coefficient, absolute values in
hartree, the complete method (program, version, specification without
resources) and its source run: a `run.record` section (`run_ref`), a parsed
output file (`source`: basename, SHA-256, parser version, input digest and
the line or key of each value), or both. Validators check that the terms
match the participants with the signed coefficients, that each delta is the
sum of its terms and its kcal/mol value the CODATA 2018 conversion, that the
methods agree, that a resonance step has none, and that `run_ref` names a
`run.record` (spec § 5.14, *Reaction energies*). Added **under v1**: the key
was reserved and rejected, so no existing archive changes meaning and there
is no `qvf_version` bump.

**Rationale.** vibe-sketch#28 computes balanced reaction deltas from
explicitly selected runs and carried them under `x_vibesketch.energies` until
a canonical shape existed. The proposal in qvf#16 is adopted with the
format's own naming (`_eh` values as in the root thermochemistry block,
section references instead of producer species ids) and with every term kept
in the archive, so a consumer can recompute and audit a delta. Atom/charge
balance, staleness and isotope masses stay producer obligations: a validator
cannot see the producer's run selection. `version` makes a later incompatible
shape detectable; a consumer ignores a version it does not know.

**Compatibility.** Archives without `energies` are unaffected. The negative
archive `reaction_scheme_energies_reserved` keeps its bytes and its
`E_PAYLOAD_SCHEMA` verdict: its ad-hoc object is not the new shape. A
producer adopts the key after pinning a qvf release that contains it and
stops writing its vendor copy then.

### 2026-10-23 — Typed biomolecular atom-site identity (#18)

**Decision.** `$defs/StructureAtom` gains the optional typed fields
`insertion_code`, `alt_loc`, `occupancy` (0 to 1) and `hetero`, and
`$defs/BiomoleculeResidue` gains an optional `insertion_code`. Spec § 5.1
(*Biomolecular atom identity*) makes (`chain_id`, `residue_seq`,
`insertion_code`) the residue key within one structure payload, treats atoms
of one residue that share `atom_name` and differ in `alt_loc` as alternate
positions of one site, keeps every alternate location as its own atom, and
leaves one payload one model. Added **under v1**: every field is optional,
the additive case, so there is no `qvf_version` bump.

**Rationale.** vibe-view#127 imports PDB/PDBx models in which residues 10 and
10A of one chain merged under generic grouping, and alternate conformers had
no portable carrier. Consumer-specific metadata would have kept the data but
not the contract. Occupancy is informational, never a filter, so no producer
or consumer silently picks a conformer.

**Compatibility.** An archive without the fields reads as before: one
conformer, residues keyed by chain and number. Coordinate ensembles keep
their rule that every frame describes the same ordered atoms. The bounded PDB
converter still refuses alternate locations and does not write the new
fields; its scope is unchanged. Consumers pin a qvf release before writing
them.

### 2026-10-22 — Bounded molecular Molden conversion (WP-48)

The Unreleased Python converter maps real molecular s/p/sp/d Molden orbitals
to existing `structure` and `wavefunction.gto` payloads. Appendix A remains
the AO normalization and ordering authority. Import requires an explicit
restricted, restricted-open or unrestricted interpretation; it does not infer
electron count, charge, multiplicity, orbital kind or calculation provenance.
Export reports losses and preserves orbital values while normalizing its
contractions. Unsupported dialects and representations fail before an output
is published. See the [supported subset](docs/converters.md#molecular-molden-orbitals-unreleased).

This is an additive converter API, not a new on-disk contract. QVF v1, the
schema, registry, generated tables, C/C++ writer contract, validator findings
and conformance corpus are unchanged. Python converter and independent PySCF
checks cover the new behavior; a toolkit release remains separate.

### 2026-10-16 — Static XSF conversion (WP-48)

The Unreleased Python converter maps static XSF primitive geometry and scalar
fields into existing structure/volume members. XSF grid coordinates convert
from angstrom to canonical bohr; scalar values are reordered without
resampling. Structural periodicity comes from XSF, while field periodicity
requires a caller assertion checked against the cell. Inclusive XSF boundary
samples are retained. Periodic grids with omitted endpoints are refused on
export instead of synthesizing values. Unsupported records fail closed and
conversion losses are reported. This toolkit API addition does not change
format version 1, schema, registry, validators or finding codes.

### 2026-10-16 — Toolkit 0.5.0 compatibility

Toolkit 0.5.0 packages the additive C++/C/Python APIs, optional Fortran
bindings, CLI and converters recorded below. Format version 1, schema identity,
canonical kinds and validator finding codes remain unchanged. The advisory
`x_ascent` namespace is included. The distribution remains `qvf-writer` with
legacy imports available; NumPy array APIs use the explicit `numpy` extra.
Consumers continue to pin a release and vendor exact files from that tag.
This release does not authorize media-type registration or schema hosting changes.

### 2026-10-15 — Optional Fortran binding (WP-45)

The Unreleased toolkit adds an optional Fortran layer over existing ABI 1.
Generated raw interfaces preserve the C signatures and ownership rules;
convenience writers copy column-major inputs into the existing canonical
row-major layouts without changing units or scientific meaning. This is a
source/API addition. Format version 1, schema, registry, validators, finding
codes and generated contract tables are unchanged. Compiler/platform release
coverage remains separate from the focused development checks.

### 2026-10-15 — Native library adoption (WP-49)

The Unreleased toolkit adds pkg-config metadata and explicit CMake test/example
options. Embedded builds default to the library alone; standalone development
retains its existing checks. Installation metadata propagates existing language
and shared-library requirements and supports relocation with relative install
paths. This is a packaging change: ABI 1, format version 1, validators and
generated contract tables are unchanged. Package registry publication remains
separate from this source change.

### 2026-10-15 — Initial text converters (WP-48)

The Python toolkit gains explicit cube and XYZ/extXYZ conversions using
existing canonical structure, trajectory and scalar volume members. This is
an API addition, not an on-disk contract change. Structure/trajectory lengths
are angstrom; cube atoms convert from bohr while grid vectors remain bohr.
Periodic cube imports require an explicit user choice and use the existing
endpoint span rule; grid values are not resampled. No physical quantity,
charge, multiplicity, job or scientific result is inferred. Unsupported
input properties are refused; known conversion omissions are reported.
Exports select an unambiguous section and preserve the original archive.
The broader converter package remains in progress; these APIs are Unreleased.

### 2026-10-15 — ASCENT dataset namespace (#13)

Register `x_ascent` for ASCENT's non-critical `x_ascent.dataset` sections.
Registration is advisory under spec § 7.3 and records an existing producer;
it does not promote a kind or change the schema, writers or finding codes.
The root `extensions` declaration carries version `1`. Ordered `records`
batches and `metadata` retain ASCENT's task/reference semantics, original
units and provenance. Canonical `structure` sections carry geometries and
molecular identity; task spin labels and dataset-wide properties are not
reinterpreted as molecular multiplicities or an archive SCF energy.
Generic consumers report the private section as unsupported and can still
open its structures. The private payload remains the producer's contract.

### 2026-10-15 — Complete additive C ABI (WP-44)

The C binding exposes the established writer, reader, validator and editor
facades through opaque handles. ABI 1 preserves every existing C signature;
new constructors return status and an output handle. Fixed-layout tensor
inputs carry explicit dtype, shape, byte order and byte length. Nested
payloads remain JSON strings, and generated named entries cover every
canonical registry kind. Periodic structures use the existing row-vector
lattice and per-axis `pbc` contract. No format field or finding code changes.

Errors use fixed handle-owned storage; constructor/path errors use thread-local
storage. C++ exceptions are caught at the boundary. Borrowed strings, arrays,
callbacks and separately owned editor writer handles have documented lifetimes.
Shared builds export the API with ABI version 1; the toolkit version continues
to follow `VERSION`. Incompatible layouts require new types/functions or a
future ABI version. This completes the binding direction already specified in
WP-44, with no new maintainer-owned format decision.

### 2026-10-15 — Typed C++ writing and editing (WP-42)

The additive `Writer` facade shares the existing `QvfWriter` streaming
backend; the compatibility API remains supported. Canonical kind classes
and nested payload records derive from the normative schema and registry.
They use the Reader's `from_section` protocol, preserve open payload fields,
and distinguish absent fields from explicit null. `TensorView` borrows
contiguous producer storage and converts endian/dtype in bounded chunks;
typed reads return owning tensors. Schema checking at write time complements
the complete archive validator rather than asserting cross-section semantics.

Editor append/removal follows the established update lifecycle. Atomic
replacement is an explicit option: work in a private sibling directory and
rename only a completed archive, preserving the original on abort or rename
failure. Repack streams live members to remove superseded entries. These are
library API additions; the on-disk format, schema, registry and finding-code
contract are unchanged. Native verification covers every canonical kind's
typed round trip, callback/memory member equality, conversion boundaries,
update rollback and Python validation of edited/repacked output.

### 2026-10-15 — C++ Reader and validation facades (WP-43)

The additive `qvf::Reader` API uses the existing lossless manifest model,
`Tensor` / `DType` and ZIP container. Payload access is lazy; streaming
callbacks receive borrowed little-endian chunks and must discard partial
results on a final integrity failure. CRC-32 remains mandatory, including
when the caller disables SHA-256 verification. `get<K>` delegates to the
kind's `from_section` decoder; canonical kind classes belong to WP-42.

Validation levels are cumulative. Container and Manifest stages avoid
reading payload bytes that belong to later stages. Full validation reuses
the existing validator and remains the default for both APIs. Reports use
the same finding codes and limits. The old `QvfReader` signatures remain
supported. This library API addition changes no on-disk contract, schema,
registry entry, or `qvf_version`.

### 2026-10-15 — Command-line archive interoperability (WP-47)

The Python distribution now exposes `qvf` inspection, validation, extraction,
comparison, repack, scrub, conformance and schema commands. Its validation
levels share the established reference checks and follow the C++ cumulative
stage boundaries; the default full report and existing finding codes remain
unchanged. The compatibility validator command and imports are retained.

This is a toolkit interface change, with no schema, registry or format-version
change. Output commands require new destinations. Scrub is an explicit,
reported transformation that retains the input, removes the deprecated hostname
and author contact fields, applies only caller-selected run-record patterns,
and reports skipped content. It preserves job specifications, rewrites member
hashes, drops orphan data and records a new archive UUID with derivation. Its
scope does not change publication-scanner policy or claim complete privacy
certification. NumPy and JSON Schema dependencies remain optional as before.

### 2026-10-15 — Python package and archive facades (WP-46)

The Python implementation now ships the `qvf` package in the existing
`qvf-writer` distribution, as the maintainer decided. The package API adds
streaming writes, lazy typed reads with a standard-library buffer path,
append editing, optional atomic commits and repacking. The top-level
`qvf_writer` and `qvf_reader` imports preserve their implementation module
identity and command-line behavior while emitting `DeprecationWarning`.
NumPy is an explicit optional extra for numeric convenience operations;
JSON Schema validation remains the `validate` extra. Schema and generated
kind tables are package data/source derived from the same normative inputs.

This is an additive toolkit API change. It introduces no archive fields,
finding codes, version rule or schema identity. Editors preserve job
specifications verbatim; binary sinks reject incomplete or oversized members
before a new manifest is committed. All existing semantic validation is
shared with the compatibility reader, avoiding a second set of format rules.

### 2026-10-15 — Distribution, schema identity and media-type preparation

The maintainer decided to keep the Python distribution name `qvf-writer`
for WP-46 and to preserve the top-level `qvf_writer` and `qvf_reader`
imports. The schema `$id` stays
`https://vibe-qc.org/spec/qvf/1/manifest.schema.json` pending hosting;
this decision does not claim that the URL is served. An IANA registration
[draft for `application/vnd.vibe-qc.qvf+zip`](docs/iana-media-type-registration.md)
is prepared for maintainer review. Submission is not authorized and the media type remains unregistered.

### 2026-10-15 — Unrestricted natural transition orbitals (#12)

The maintainer adopted the two-section proposal for an unrestricted state's
NTOs: one `wavefunction.gto` hole section and one particle section, each with
`spin: "unrestricted"`, `alpha` / `beta` metadata and corresponding
coefficient members. Rows pair within each spin, with equal counts and
equal nonnegative, descending squared singular-value weights. Alpha and
beta may have different counts; an empty spin channel is valid. The state's
`nto_ref` and the unique particle lookup are unchanged. No NTO convention
for restricted-open references is decided here.

Martin, *J. Chem. Phys.* **118**, 4775 (2003),
[doi:10.1063/1.1558471](https://doi.org/10.1063/1.1558471), equations 4–9,
describes the corresponding-orbital transformation and separately diagonal
spin components. For a normalized state, the weights of **both spins
together** sum to one. As Martin notes, full TDDFT/RPA de-excitation terms
can change that sum; the existing normalized-state qualification remains.
There is no normalization flag and validators do not demand a unit sum.

This is a clarification within v1 of the previously unspecified unrestricted
NTO case, using existing fields, not a new kind or version. The schema now
requires the canonical NTO state fields and transition-weight semantics
when `nto_role` is present. Deprecated metadata without `nto_role` retains
its v0.3.0 acceptance and is exempt from the new channel/pair checks; no
role is inferred from section order. Writers always emit canonical fields. Writers check channel row counts, finite nonnegative ordered
weights before mutation; validators resolve forward state/partner
references and check pair consistency. Missing or ambiguous partners and invalid
state references use `E_REF_UNRESOLVED`; spin, row and weight inconsistencies
use `E_MEMBER_MALFORMED`, at the NTO section's `members/mo_metadata`.
Restricted and deprecated legacy NTO shapes keep their existing acceptance.
All three implementations share positive and negative corpus cases, including
unequal spin counts, empty beta, a normalized combined sum, non-unit TDDFT
weights and malformed pairs. No registry kind is promoted.

### 2026-10-15 — One source for the format; what the family already writes and reads (#11)

**Background.** By 2026-10-14 the programs of the vibe-qc family held four
schema copies that disagreed: vibe-qc vendored the schema of v0.1.0-docs.1 and
a `qvf_version` 2 schema derived from it, and vibe-view vendored the schema of
v0.2.0 and a frozen v2 schema. vibe-qc wrote four kinds of data that the 0.2.0
validator rejects: run against 2,000 archives written by vibe-qc 0.15–0.17,
`validate_qvf` failed 463 of them (23 %), for a `job.spec` `functional` of
`null` (336 archives), a `job.spec` `basis` of `""` (143), the `mo_metadata`
keys `excitation_index` and `excitation_energy_ev` of natural transition
orbitals (116), and `iao_charges` and `localization_reference_basis` of
localized orbitals (60); an archive may have several. vibe-view meanwhile read
three `viewer_defaults` hints the specification did not record (#6), and the
format could not say which structure a standalone `bonds` section belongs to
(#4). qvf's own text also disagreed about version 2: spec § 3.1 and the three
validators read a v2 archive as the current v1, while `spec/legacy/README.md`
and `registry.json` called the frozen v2 schema "a strict superset of v1",
which holds only against v0.1.0. Toolkit 0.3.0 merges the drift into the
format, and the family takes the format from here only. Every change is
additive under v1.

1. **qvf is the single source** (see "QVF in the vibe-qc family" above). The
   specification, schema, registry and reference validators change only in
   this repository. A family program (vibe-qc, vibe-view, vibe-sketch,
   vibe-queue) pins one qvf release tag in one place; any copy it vendors is
   byte-identical to that tag's file and checked in its CI against a clone of
   the tag; no program keeps a derived or edited schema, the v2 rule
   included. A field a program needs is proposed here first and released
   before the program writes it.
2. **`localization_reference_basis`** (spec § 5.3), a new optional
   `MoMetadataPayload` field: the non-empty name of the minimal reference
   basis of free-atom AOs the intrinsic atomic orbitals were built from. IAOs
   are constructed from the occupied orbitals and such a minimal basis, and
   the IAOs, IAO charges and IBOs depend on the choice (G. Knizia, *J. Chem.
   Theory Comput.* **2013**, 9, 4834, which compares MINAO with Huzinaga's
   MINI and ANO-RCC functions); a producer names it beside
   `localization_method`, as vibe-qc does with `"mini"`.
3. **Three deprecated `mo_metadata` keys** (spec § 5.3), valid so that
   existing archives keep validating, annotated `"deprecated": true` in the
   schema as `provenance.hostname` and the legacy unit spellings were:
   `iao_charges` (canonical carrier: the `atom_properties` member
   `iao_charge`), `excitation_index` (canonical: `state_index` with
   `state_ref`) and `excitation_energy_ev` (canonical: the
   `excitation_energy` of that state in the `excited_states` section).
   Producers SHOULD NOT write them. `MoMetadataPayload` stays strict for every
   other key.
4. **`null` for a `job.spec` `functional` or `basis`** (spec § 5.9): the
   method takes none (Hartree–Fock has no functional, a semiempirical or
   tight-binding method no basis set), distinct from an absent key, which
   leaves the choice to the engine like an absent `method`. The empty string
   is a deprecated spelling of `null` (vibe-qc 0.15.136–0.17.15 wrote
   `basis: ""`); the schema's `anyOf` marks that branch `deprecated`.
5. **The `viewer_defaults` hints `energy_window`, `camera` and `crossfade`**
   (spec § 3.4, #6), settled as conservatively as `render` and
   `transfer_function` were (#5, 2026-10-07): recorded in the specification
   with the shapes and rules of vibe-view's parser, and not typed by the
   schema, so that a malformed hint never fails schema conformance and no
   consumer refuses a file over one. `energy_window` is a per-section key of
   `bands` and `dos.*` sections: `[min, max]` in eV relative to the Fermi
   level, `max > min`; consumers MAY accept vibe-view's object forms. `camera`
   and `crossfade` sit at the top level, in the key space of section ids, so
   both are **reserved as section ids** beside `auto_open` and `bookmarks`
   (`E_RESERVED_ID`), and the schema lists them as `viewer_defaults` members
   without constraining their values. `camera` has the shape of
   `$defs/Camera`, the camera of a bookmark, which is what vibe-view applies
   (it also tolerates a camera with less); `crossfade` is `{a, b, blend}`
   with `blend` from 0 (`a` alone) to 1 (`b` alone), default 0.5, and a
   consumer reads a missing or malformed `blend` as 0.5. Validators report no
   finding for any of the three hints.
6. **`structure_ref` on a standalone `bonds` section** (spec § 5.1, #4), the
   generic section field of § 4.1 given its meaning for `bonds`: present, the
   indices address the atoms of the `structure` section it names; absent, the
   bonds belong to the archive's first structure (§ 4.1, 2026-10-14).
   Producers that write several structures SHOULD set it. Validators resolve
   it like every section-level `structure_ref` (`E_REF_UNRESOLVED`) and check
   each pair's `i` and `j` against the atom count of the named structure
   (`E_MEMBER_MALFORMED`). A section without `structure_ref`, and a
   structure's own `bonds` member, are not counted, so no archive that
   validated before fails now unless it already named a structure its bonds
   do not fit. The Python and C++ writers' `add_bonds` take `structure_ref`.
7. **`x_vibesketch` in `registry.json`** describes what vibe-sketch writes
   since it moved its picture to the canonical `preview` kind: the JSON
   members `document`, `species` and `sdf`, and no vendor `preview` or
   `thumbnail`.
8. **One rule for the withdrawn `qvf_version` 2.** Spec § 3.1 stands: a v2
   archive is validated against the current v1 schema and reported as
   `W_VERSION_WITHDRAWN`. `spec/legacy/README.md` and the registry's
   `version_decisions` now say what the frozen file is: qvf 0.1.0's v1 schema
   with `qvf_version` 1 or 2, kept so that its `$id` resolves, used by no
   validator and no superset of the current v1 schema. Its bytes are
   unchanged.

**Warnings.** A deprecated key or spelling produces no finding, as
`provenance.hostname` and the legacy unit spellings do not: all three
validators accept it silently, and the schema's `deprecated` annotation and
the specification carry the advice to producers.

**Rationale for no bump.** Every change adds an optional field, accepts a
value that was rejected, records a hint, or reserves two ids. No member, kind,
default or unit changes. The verdicts that change: the 463 archives above, and
any archive with `null` or deprecated spellings, become valid; an archive
with a section whose id is `camera` or `crossfade`, or with a standalone
`bonds` section whose `structure_ref` names a structure its indices do not
fit, becomes invalid, as the new meaning requires. Neither occurs among the
2,000 archives.

**Compatibility.** Producers: additive; vibe-qc moves to the canonical
carriers (`iao_charge`, `state_index`, `null`) and keeps
`localization_reference_basis`. Consumers: read `null` as "none", `""` as
`null`, prefer the canonical carrier of a deprecated key, and apply
`bonds.structure_ref`. The family re-vendors the 0.3.0 schema and drops its
own v2 schemas. Validator authors: Python, C++ and JavaScript implement the
rules with the codes and locations of Appendix B. Conformance: five archives
join the corpus (`wavefunction_localized.qvf`, `job_set_methods.qvf`,
`deprecated_spellings.qvf`, `bonds_structure_ref.qvf`, `viewer_hints.qvf`)
and six the negative corpus.

### 2026-10-14 — Section ids carry no meaning; the first structure

**Decision.** A section id names a section and nothing more; `structure` is a
conventional id, not a role, and a consumer **MUST** find sections by kind and
reference (spec § 4.1). When a consumer shows one structure, or needs one for
an operation that names none, it uses the archive's **first structure**: the
first `structure` section that `viewer_defaults.auto_open` lists, else the
first `structure` section in `sections` order; it **SHOULD** offer the others.
Spec § 8.2 adds the consumer rule. **No `qvf_version` bump**: a
clarification.

**Background.** The specification never said which of several structures a
consumer shows, and a consumer took the section named `structure`. A
vibe-sketch document names its species `structure_<species id>`, as the
conformance archives `multi_structure.qvf`, `reaction_scheme.qvf` and
`job_set.qvf` name theirs, so that consumer showed nothing. Choosing by kind
and order needs nothing new from producers, and `auto_open` already existed for
a producer that wants another structure first.

**Compatibility.** Every archive keeps its meaning. A producer that relied on
the id `structure` being shown first keeps that behaviour when that section
comes first or is listed in `auto_open`. Consumers that looked a structure up
by id must change.

### 2026-10-14 — Sketch documents: chemical identity, `reaction.scheme`, `preview`, job sets

**Background.** vibe-sketch, the structure and reaction sketcher of the
vibe-qc family, saves its documents as QVF. A document holds several species,
the reactions that relate them, the calculations to run on them and a picture;
the drawing itself is Ketcher's KET. Until now the format had a place for
none of it except the 3-D structures, so the sketcher wrote everything into a
vendor section, `x_vibesketch.document`, and a reader that does not know
vibe-sketch saw a heap of unrelated molecules. An earlier question, whether a
*result* archive may carry the sketch that produced it as an attachment, is
superseded: the sketch is now the document, and results join it. The
decisions below give the portable parts of a sketch canonical carriers. Each
is additive under v1.

1. **`x_vibesketch` is registered; there is no canonical kind for 2-D
   drawings.** `registry.json` lists the namespace (owner vibe-sketch). An
   editable drawing has no producer-neutral representation (KET, CDXML and
   molfile 2-D coordinates are each one program's model) and one producer,
   so a canonical kind would freeze one program's format. The drawing stays
   in the vendor section; what it means goes into the canonical carriers of
   decisions 2, 3 and 5, so that every reader gets the chemistry and the
   picture and only the editing program needs the drawing. Spec § 9 records
   the gap.
2. **Chemical identity on `structure` sections** (spec § 5.1). Optional
   section fields `charge`, `multiplicity`, `name`, `smiles`, `inchi` and
   `inchikey`; the generic `label` is the species' compound label (`"1"`,
   `"3a"`). They sit on the section object, beside the biomolecule metadata,
   so a program lists the molecules of an archive, or searches archives by
   InChIKey, from the manifest alone. Absent means not stated, never
   neutral; a single-structure archive may still state charge and
   multiplicity in `provenance`, as before, and then the two **MUST** agree
   (`E_ROOT_INCONSISTENT`). The job's own charge stays the `job.spec`'s,
   authoritative for the calculation and allowed to differ (a vertical
   ionization). Validators check that a stated charge and multiplicity are
   possible for the atoms — a non-negative electron count, and unpaired
   electrons no more than it and of its parity — with the new error
   `E_CHARGE_MULTIPLICITY`. They do not compare line notations with atoms,
   which needs a cheminformatics toolkit; the spec says the identifiers
   describe the atoms and imply no atom order. Only the new fields are
   checked, so no existing archive changes verdict (a `job.spec` with an
   impossible default multiplicity, for example, stays unchecked).
3. **`reaction.scheme`, a canonical kind** (spec § 5.14), added directly by
   maintainer decision (Change process: a clear ecosystem need and a
   reference consumer). One strict JSON payload: `steps` in reading order,
   each with an `id`, `reactants` and `products` (at least one each),
   optional `reagents` (species drawn at the arrow), `arrow` (`forward`, the
   default, `equilibrium`, `retrosynthetic`, `resonance`), `conditions` (the
   text at the arrow, one entry per line), `yield_percent` (0–100) and
   `yield_text` (as printed). A participant is
   `{structure_ref, coefficient?}` naming a `structure` section; the
   coefficient makes the step a balanced equation, which reaction energies
   will need. **Roles are chemical, not positional**: `reactants` are
   consumed in the forward direction whatever the arrow, so the target of a
   retrosynthetic step is among its `products` and a producer that records
   the drawing by arrow side swaps the two for such a step; a quantity of a
   step is then always products minus reactants. The step key `energies` is
   **reserved** for reaction energies, to be specified when a producer
   computes them; until then it is a schema error and producers use `x_`
   keys. Conditions stay text: structured temperature, time or solvent
   fields are additive later. A species without a 3-D structure cannot be a
   participant in v1. Validators resolve every `structure_ref`
   (`E_REF_UNRESOLVED`) and reject duplicate step ids and a structure
   repeated within a role (`E_MEMBER_MALFORMED`).
4. **Job sets** (spec § 5.8, § 5.9). An archive **MAY** carry several
   `job.spec` sections; each is an independent job. `structure_ref` on
   `job.spec` already existed twice — the generic section field of § 4.1 and
   the payload field of § 5.9 — and a job without one in an archive of
   several structures was already ambiguous and refused; the section-level
   field is now the preferred carrier, because a consumer reads it from the
   manifest, and the reference writer writes both. What was missing is the
   link from a run to its job: `run.record` gains `job_ref` (resolved to a
   `job.spec` by validators) and `run_status` (`running`, `converged`,
   `failed`). A job is pending until a run record names it, result sections
   carry `run_ref` and `structure_ref`, and `provenance.run_status`
   summarises the set (`pending`, `running`, then `converged` or `failed`).
   Jobs do not depend on each other; a sequence within one job stays its
   `tasks` list. A single-job archive reads exactly as before.
5. **`preview`, a canonical kind, and the member field `media_type`** (spec
   § 4.2, § 5.15), added directly by maintainer decision. Every member spec
   may carry `media_type`, the IANA media type of its bytes; it describes and
   never changes how a member is read. A `preview` section has a required
   raster `thumbnail` (`image/png` or `image/jpeg`) and an optional `image`
   (`image/svg+xml`, PNG or JPEG), both opaque members whose `media_type` is
   required, so a file manager reads the type from the manifest and never
   sniffs. The archive's picture is the thumbnail of the first `preview`
   section; its longest side should be 256–1024 px and the member at most
   1 MiB. SVG must be self-contained and inert (no external resources, no
   scripts), and consumers must render it without running scripts or
   fetching anything. A fixed entry name such as an office document's
   `Thumbnails/thumbnail.png` was rejected: QVF names every member from the
   manifest (§ 2), and a thumbnail extractor reads a stored manifest as
   cheaply as a fixed entry. Vendor sections may now carry opaque members too,
   which is how vibe-sketch can store a PNG without pretending it is a
   `uint8` array. Validators check the bytes against the media type
   (`E_MEMBER_MALFORMED`, `E_UTF8`).
6. **One media type and one macOS UTI** (spec § 2.4). `.qvf` is
   `application/vnd.vibe-qc.qvf+zip` — the IANA vendor tree, named for the
   steward, with the registered `+zip` suffix — and
   `com.vibe-qc.qvf` on macOS, conforming to `public.zip-archive` and
   `public.content`. `registry.json` carries the values under `file_type`, and
   `spec/file-type/` the declarations every application copies unchanged:
   the UTI dictionary for `Info.plist` and the freedesktop.org
   shared-mime-info XML. One application of the family exports the UTI and
   the others import the identical declaration. The media type is not yet
   registered with IANA; registration is a follow-up for the steward and
   changes nothing in the files.
7. **Reference writer API** (informative; no format change). Python
   `add_*` methods all take `label=`; `add_structure` takes the identity
   fields; `add_reaction_scheme`, `add_preview` and `opaque_members=` are new.
   `remove_section` removes a section, and removing and adding under the same
   id replaces it; `open_for_update` takes an archive's path or bytes, and a
   member whose default path the archive already holds gets a fresh one,
   since an update never rewrites an entry (§ 2.3). `repack=True` on `write`
   and `to_bytes` drops superseded entries, which a program that saves the
   same document repeatedly needs.
8. **Three inconsistencies.** (a) The `Extensions` schema description said
   keys come "without x_" while the pattern required the prefix; it was
   corrected on 2026-10-07 (keys carry `x_`, as spec § 7.4 and the corpus
   do), after the 0.1.0 release that vibe-sketch pins. (b) The schema called
   itself "(v1.1)" while `qvf_version` is `const 1`; the label was removed in
   the same revision, since v1 has no minor version. (c) The validators
   rejected `qvf_version: 2` with `E_VERSION` while spec § 3.1 and
   `registry.json` (`readable_versions: [1, 2]`) told consumers to accept it;
   the conformance README recorded this as a decision pending. **Decided:** a
   validator reads `2` as `1` for every check, the JSON Schema check
   included, and reports the new warning `W_VERSION_WITHDRAWN`, so such an
   archive is valid and the warning still records that its producer wrote a
   version producers must not write. A validator answers whether an archive
   can be read correctly, and this one can. The schema keeps
   `qvf_version: const 1`, the producer contract; `E_VERSION` remains for
   every other value; a tool that updates such an archive writes `1`. The
   legacy corpus expects the warning.

**Rationale for no bump.** Every change adds an optional field, a canonical
kind or a warning, or relaxes a recommendation (`SHOULD carry exactly one
job.spec`). No existing member, kind, default or unit changes. Every archive
that validated before validates unchanged; the one archive whose verdict
changes, the legacy `qvf_version: 2` archive, goes from invalid to valid with
a warning.

**Compatibility.** Producers: additive. vibe-sketch can keep its vendor
section and add the canonical carriers: identity on each `structure_<species
id>` section, one `reaction.scheme`, one `preview` (its PNG and SVG move from
the vendor `preview` member), and job sets with `job_ref` when it writes
calculations; the one-species archives it writes for vibe-view keep charge
and multiplicity in `provenance` and may add them to the structure, equal.
Consumers that do not know the new kinds list them as unsupported, as for
any kind; a consumer that reads charge and multiplicity should prefer the
structure's and fall back to `provenance` for a single-structure archive.
Validator authors: the rules above; Python, C++ and JavaScript implement them
with the codes of Appendix B. Conformance: `reaction_scheme.qvf` and
`job_set.qvf` join the corpus, ten archives the negative corpus.

### 2026-10-08 — `wavefunction.bloch`: k-resolved Bloch orbitals, promoted provisionally

**Decision.** A canonical kind **`wavefunction.bloch`** (spec § 5.3.1)
carries the k-resolved crystalline orbitals of a periodic system over an
atom-centred Gaussian basis. Its members: `basis`, the `wavefunction.gto`
payload (`$defs/BasisPayload`, unchanged); `kpoints`, strict
`$defs/BlochKpointsPayload` (`kpoints` in fractional reciprocal-lattice
coordinates, required; optional `weights` summing to 1 within 1e-6, `labels`,
`mesh`, `shift`, `time_reversal`, `units`); `mo_metadata`, strict
`$defs/BlochMoMetadataPayload` (`spin` `restricted` or `unrestricted`,
`n_spin`, `n_mo`, `n_ao`, `complex` (always `true`) and `k_point_convention`
(`fractional`) required; `orbital_kind`, `n_mo_per_k`, `fermi_energy` and
`units` optional); `mo_coefficients`, float64 `[n_k, n_spin, n_mo, n_ao, 2]`
with the last axis (real, imaginary); `energies`, float64 `[n_k, n_spin,
n_mo]` in hartree; `occupations`, float64 `[n_k, n_spin, n_mo]`, electrons per
orbital at each k-point. The spec states the Bloch sum
φ_μk(r) = N^(−1/2) Σ_T e^{+ik·T} χ_μ(r − T), with k fractional
(k·T = 2π k·n), the phase e^{+ik·T} without the atomic position, and the AO
order and primitive normalization of Appendix A. The three reference
validators check that the member shapes agree with each other and with
`mo_metadata` and `basis.n_ao`, that the weights sum to 1 and the `labels`
and `n_mo_per_k` have one entry per k-point, and that the section's structure
(the section-level `structure_ref`, else `basis.structure_ref`) is a
`structure` section with at least one periodic axis, reporting
`E_MEMBER_MALFORMED` and, for an unresolved `basis.structure_ref`,
`E_REF_UNRESOLVED`; no finding code is added. When an archive also carries
`bands` at the same k-points, the band energies **SHOULD** agree with
`energies`; nothing checks that. The conformance corpus gains `bloch.qvf`, the
negative corpus `bloch_weights_sum.qvf`,
`bloch_coefficients_trailing_axis.qvf`, `bloch_occupations_shape.qvf` and
`bloch_structure_molecular.qvf`. **No `qvf_version` bump.**

**Promoted ahead of the threshold, and provisional.** The kind is the shape of
the vendor section `x_vibeqc.bloch_wavefunction`, which one producer
(vibe-qc) writes. The promotion rules ask for two independent producers; the
maintainer promoted it before a second one ships (format review P15, decision
5), as `spectra.epr` was, so that periodic Gaussian codes (CP2K, CRYSTAL, a
PySCF-PBC adapter) have a canonical target instead of each inventing a vendor
layout. Its `registry.json` `promotions` entry says
`"from": "x_vibeqc.bloch_wavefunction"` and `"status": "provisional"`. A
provisional kind is canonical in every respect: producers may emit it,
validators check it, consumers may rely on it, and any revision it needs
before it becomes final is additive, as for every canonical kind. It becomes
final, and the status is removed, when a second independent producer ships
it. The other open promotion criterion is a reference consumer: vibe-view
renders `wavefunction.gto` orbitals at Γ with a lattice sum and refuses other
k-points because the older metadata had no declared k convention, which this
kind now declares.

**Vendor mapping.** The vendor section's restricted coefficient payload
(`schema_version` 1.0) maps onto the kind with the same numbers and the same
conventions, so the producer can switch kinds without a data change:

| `x_vibeqc.bloch_wavefunction` | `wavefunction.bloch` |
|---|---|
| member `basis` (`structure_ref`, `pure`, `n_ao`, `shells`; coefficients on `N_i`-normalized primitives) | member `basis`, unchanged |
| binary member `kpoints` float64 `[n_k, 3]` and `blocks[k].k_point`, with `k_point_units: "fractional_reciprocal"` | `kpoints.kpoints`, with `mo_metadata.k_point_convention: "fractional"` |
| `blocks[k].k_weight` | `kpoints.weights[k]` |
| `blocks[k].k_index`, `n_kpoints` | the position along axis 0, and its length |
| per-k members `mo_coefficients_k<k>`, float64 `[n_mo_k, n_ao, 2]`, MO-major, with `coefficient_encoding: "complex_split_last_axis"` and `coefficient_components: ["real", "imag"]` | `mo_coefficients[k, 0]`, with `mo_metadata.complex: true` |
| per-k members `mo_energies_k<k>`, float64 `[n_mo_k]`, hartree | `energies[k, 0]` |
| per-k members `occupations_k<k>`, float64 `[n_mo_k]` | `occupations[k, 0]` |
| `blocks[k].n_mo`, which may differ between k-points | `n_mo`, the largest of them, and `mo_metadata.n_mo_per_k[k]`; the rows beyond it are zero padding |
| `n_ao`, `blocks[k].n_ao` | `mo_metadata.n_ao` |
| `spin: "restricted"`, `orbital_kind` | `spin`, `n_spin: 1`, `orbital_kind` |
| `schema_version`, `restart_kind` | not needed; a producer may keep them as `x_` keys of `mo_metadata` |

The vendor writer's Bloch phase is the e^{+ik·T} of the spec, its k-points are
fractional (wrapped to [−1/2, 1/2)), and it divides engine coefficients by
`N_i` as for `wavefunction.gto`. New in the canonical kind: a second spin
channel, `labels`, `mesh`, `shift`, `time_reversal` and `fermi_energy`. Not
carried: the vendor's spin-density restart payload (`schema_version` 1.1,
`restart_kind: "spin_density_bloch_kpoints"`, members
`density_alpha_k<k>` and `density_beta_k<k>`, float64 `[n_ao, n_ao, 2]`),
which holds AO density matrices and no orbitals; it stays in the vendor
namespace until k-resolved density matrices get a canonical form. Two choices
go beyond the sketch of P15: `n_mo_per_k`, without which the vendor's
per-k-point orbital counts (canonical orthogonalisation removes a different
number of near-linear-dependent combinations at each k) could not be carried
without loss, and the k-point axis ahead of the spin axis, which keeps the
vendor's per-k blocks contiguous and differs from the leading spin axis of
§ 5.6 on purpose.

**Rationale for no bump.** A new canonical kind with new payload definitions
is the additive case of "Change process": no existing member, kind, default
or unit changes, and every archive that validated before validates unchanged.

**Compatibility.** Producers: purely additive. The reference writers gain
Python `add_wavefunction_bloch` (which shares the shell normalization of
`add_wavefunction_gto` through a helper), C++ `WavefunctionBloch` and
`add_wavefunction_bloch`, and the C ABI `qvf_add_wavefunction_bloch`; the C
ABI still writes molecular structures only, so a C caller cannot yet write
the periodic structure the kind needs. Consumers that do not support the kind
treat it per the unsupported-kind rules. A consumer that evaluates the
orbitals **MUST** use the stated Bloch sum and **MUST NOT** assume a gauge.
Validator authors: the rules above, with existing codes.
### 2026-10-08 — Property kinds: `properties.electric`, `properties.elastic`, `properties.dielectric`

**Decision.** Three canonical kinds, added directly (spec § 5.13, "Property
kinds"), each with one required JSON member `properties` whose payload is
**strict** (only the listed keys and `x_` keys, in every nested object).
(1) **`properties.electric`** (`$defs/ElectricPropertiesPayload`): `origin` (a
conventional name or a 3-vector in bohr, as `dipole_moment.origin`), `dipole`
(`vector`, `total`, `units`; **debye**), `quadrupole` (`matrix`, `traceless`
and `convention` `buckingham` or `cartesian`, all required; **debye·Å**),
`octupole` (`tensor`, 27 numbers in row-major `[3, 3, 3]`, optional
`convention`; **debye·Å²**), `polarizability` (`matrix`, `frequency_ev`,
`isotropic`; **atomic units**), `hyperpolarizability` (`tensor`,
`frequencies_ev`; **atomic units**) and `units`; at least one of the five
blocks is required. The root `dipole_moment` stays the canonical place for a
bare dipole. When both it and an electric `dipole` are present they **MUST**
agree within 1e-6 debye (`vector` with `vector_debye`, `total` with
`total_debye`); a validator reports a disagreement as the existing code
**`E_ROOT_INCONSISTENT`**, located at the section's `properties` member.
(2) **`properties.elastic`** (`$defs/ElasticPropertiesPayload`): `stiffness`
(6 × 6, Voigt order xx yy zz yz xz xy, **GPa**, required), `compliance`
(6 × 6, **GPa⁻¹**), `bulk_modulus_gpa`, `shear_modulus_gpa`,
`youngs_modulus_gpa`, `poisson_ratio`, `average` (`voigt`, `reuss`, `hill`)
and `units`. Both matrices **MUST** be symmetric: entries `[I][J]` and `[J][I]`
differ by at most 1e-6 times the largest absolute entry. (3)
**`properties.dielectric`** (`$defs/DielectricPropertiesPayload`):
`electronic` (3 × 3, required), `ionic`, `static` (3 × 3, dimensionless),
`born_charges` (one 3 × 3 per atom, **e**), `piezoelectric` (3 × 6, **C/m²**)
and `units`. When `electronic`, `ionic` and `static` are all present, `static`
**MUST** equal `electronic` + `ionic` entry by entry within 1e-6, and
`born_charges` **MUST** have one tensor per atom of the section's structure
(the section-level `structure_ref`, else the archive's only `structure`) when
that resolves. The elastic and dielectric violations are
**`E_MEMBER_MALFORMED`**. Spec § 4.3 gains unit rows for the fields, § 6 and
Appendix B gain the rules, and the schema gains the three section branches,
the three payload definitions and the shape helpers `Matrix3x3`, `Matrix3x6`,
`Matrix6x6` and `Tensor3x3x3`. The conformance corpus gains
`properties_molecular.qvf` and `properties_periodic.qvf`, the negative corpus
`elastic_not_symmetric.qvf`, `dielectric_static_mismatch.qvf`,
`dielectric_born_atom_count.qvf` and `electric_dipole_inconsistent.qvf`. **No
`qvf_version` bump.**

**Background.** Format review P14 named `properties.elastic` and
`properties.dielectric` as demand-driven kinds and P17 `properties.electric`,
so that a periodic-systems code had no schema-valid place for its stiffness
matrix, dielectric response or Born charges, and no code could carry a
quadrupole or a polarizability beside the dipole of the root block.

**Rationale.** All three kinds are added directly by maintainer decision under
the change process ("clear ecosystem need exists and a reference consumer will
render it"), as `forces` and `hessian` were, and are noted in `registry.json`.
A new kind with a payload that is strict from the start is the additive case:
nothing that was valid becomes invalid, because no valid archive carried these
kinds before. Strictness can be loosened later without a break; the reverse
could not.

**Units that the vocabulary cannot name.** The `units` object of each payload
declares only the fields whose unit has a name in § 4.3 (the dipole, `origin`,
the stiffness and moduli, Poisson's ratio, the dielectric tensors and the Born
charges), and a declaration only restates the fixed unit. The quadrupole
(debye·Å), octupole (debye·Å²), polarizabilities (atomic units), compliance
(GPa⁻¹) and piezoelectric tensor (C/m²) are in compound units that the
vocabulary does not name (spec § 9, item 7), so they are fixed by § 5.13 alone
and cannot be declared. This follows the earlier record on the unit
vocabulary.

**Readings to confirm.** (a) `E_ROOT_INCONSISTENT`, defined for two root
blocks, now also covers a section that restates a root block; the code is not
renamed and Appendix B says so. (b) The tolerances differ by quantity: matrix
symmetry is relative to the largest entry (so a zero beside a 1e-9 entry is
not an error), while `static` against `electronic + ionic` and the dipole are
absolute (1e-6, a dimensionless number and debye). (c) P17 names a
quadrupole convention and a traceless flag but not their definitions; § 5.13
defines `buckingham` as ½ Σ q (3 r_a r_b − r² δ_ab), which is always
traceless, and `cartesian` as Σ q r_a r_b, with its trace removed when
`traceless` is true. The octupole gets the same `convention` pair, an
addition to P17's sketch, with `cartesian` as its default, and its unit
(debye·Å²) is the one P17 left open. (d) `average` is optional and says "not
stated" when absent; a producer SHOULD give it whenever it writes a modulus.
(e) The piezoelectric tensor is the relaxed-ion stress tensor. (f) Two
consistency rules are not checked: `polarizability.isotropic` against
one third of the trace, and `dipole.total` against the length of
`dipole.vector`. (g) The section is numbered § 5.13 so that § 5.12 stays free
for work in parallel; a later renumbering is a documentation change.

**Compatibility.** Producers: purely additive. The reference writers gain
Python `add_electric_properties(properties)`, `add_elastic_properties(stiffness,
compliance=, moduli=, average=, units=)` and `add_dielectric_properties(
electronic, ionic=, static=, born_charges=, piezoelectric=, units=)`, C++
`add_electric_properties`, `add_elastic_properties` and
`add_dielectric_properties` (each takes the payload as JSON and checks it), and
the C ABI `qvf_add_electric_properties_json`,
`qvf_add_elastic_properties_json` and `qvf_add_dielectric_properties_json`.
Consumers that do not support the kinds treat them per the unsupported-kind
rules. Validator authors: add the three kinds, the three payload definitions
and the rules of § 6; no code is added.
### 2026-10-08 — `volume.vector`, `volume.complex`, `volume.series` and `volume.laplacian`; periodic grid semantics

**Decision.** Two additions under v1. (1) The volume grid payload
(`$defs/VolumeGridPayload`, spec § 5.2) gains three optional fields:
**`periodic`** (three booleans, absent `[false, false, false]`),
**`includes_endpoint`** (boolean, absent `true`) and **`structure_ref`**. Along
an axis `a` that `periodic` marks, the grid samples exactly one period of the
cell of its structure (the section-level `structure_ref`, else the grid's,
else the archive's only `structure`): with `includes_endpoint` true, the
cube-file convention, the last plane repeats the first and
`voxel_vectors[a] × (shape[a] − 1)` is lattice vector `a`; with it false, the
CHGCAR convention, `voxel_vectors[a] × shape[a]` is. A consumer that tiles or
wraps a periodic grid **MUST** drop the duplicated plane when
`includes_endpoint` is true. Spec § 5.2 is rewritten around a precise
statement of the point positions and a one-axis, four-point worked example of
both conventions. All three reference validators check, with
`E_MEMBER_MALFORMED` at the `grid` member, that a periodic axis is periodic in
the structure (`pbc[a]`) and that its span equals the lattice row converted
to bohr within 10⁻⁶ relative, and report a grid `structure_ref` that names no
`structure` section as `E_REF_UNRESOLVED`. (2) Four canonical kinds:
**`volume.vector`** (`data` float32/64 `[nx, ny, nz, 3]`, Cartesian
components, `$defs/Volume4DVectorBinary`), **`volume.complex`**
(`[nx, ny, nz, 2]`, last axis `[re, im]`, `$defs/Volume4DComplexBinary`),
**`volume.series`** (`[n, nx, ny, nz]` with a required strict `axis` member,
`$defs/VolumeSeriesAxisPayload`: `kind` `time` / `frame` / `state` / `custom`,
`values` one per slab, `units`, `labels`, `trajectory_ref`) and
**`volume.laplacian`** (∇²ρ, `[nx, ny, nz]`, in e/bohr⁵, a unit § 4.3 now
fixes in prose because the vocabulary has no name for it). Validators check
the rank and trailing axis of each new kind and a series axis against its
slabs (`E_MEMBER_MALFORMED`), and resolve `axis.trajectory_ref` to a
`trajectory` or `reaction.path` section (`E_REF_UNRESOLVED`); a series axis
`units` that is not a unit name is `W_UNIT_UNKNOWN`. The `frame_volumes` +
`volume_grid` members of `reaction.path` are documented (§ 5.5) as the older
form of a `volume.series` with a `frame` axis naming the path; producers
**SHOULD** prefer `volume.series`, and both stay valid. The conformance corpus
gains `volume_periodic.qvf`, `volume_vector.qvf`, `volume_complex.qvf`,
`volume_series.qvf` and `volume_laplacian.qvf`; the negative corpus
`volume_periodic_span.qvf`, `volume_endpoint_count.qvf`,
`volume_series_axis_length.qvf` and `volume_vector_trailing_axis.qvf`. **No
`qvf_version` bump.**

**Background: a silent interoperability bug.** Format review P11. A grid that
samples a periodic cell is written in one of two conventions that agree on
every point position and disagree on what a period is. Gaussian cube files
include the endpoint: n points with the last one the image of the first, so
n − 1 steps per period. VASP CHGCAR files do not: n distinct points per
period. Both are in wide use, and nothing in the numbers of a grid says which
one it is, because the voxel vectors give the positions either way. A
consumer that guesses wrong renders without an error message: it tiles a
cube-style grid with a doubled plane at every cell boundary and a period one
step too long, or drops a real plane of a CHGCAR-style grid; a converter that
reads one convention and writes the other shifts every point. QVF v1 said
nothing about it. `includes_endpoint` makes the convention explicit, and the
span check, which needs nothing but the grid and the structure's cell, turns
a mislabelled grid from a silently wrong picture into a validation error.
The new kinds give a canonical home to fields that producers wrote as
`volume.generic` or not at all: density gradients and other vector fields,
complex orbitals and Bloch functions, and fields along a trajectory, in time
or by state, of which `reaction.path` `frame_volumes` covered only the first.

**Rationale.** The four kinds are added directly by maintainer decision
under the change process ("clear ecosystem need exists and a reference
consumer will render it"), as `run.record`, `job.spec`, `forces` and
`hessian` were, and are noted in `registry.json`. New optional payload
fields, new canonical kinds and validator rules that only constrain the new
fields are the additive case: every archive that was valid stays valid,
because no grid declared `periodic` before this record and every rule of
spec § 5.2 is conditional on it or on a new kind. `includes_endpoint`
defaults to `true`, the cube-file convention, as P11 specifies; it matters
only on a periodic axis, and no grid declared one before this record, so the
default changes the meaning of no existing archive.

**Readings to confirm.** The brief (P11) leaves three details open, settled
here and open to revision by the maintainer before the next release. First,
the span check is applied to every grid payload, the `volume_grid` of a
`reaction.path` included, whenever the grid declares a periodic axis and its
structure resolves; a variable-cell path whose volumes cannot share one cell
should therefore not declare `periodic`. Second, a series `trajectory_ref` is
resolved whatever the axis `kind`, not only for `frame` axes, because an
unresolvable reference is an error wherever QVF allows one; and `labels` is
held to one entry per slab like `values`. Third, the span is compared as a
vector (the norm of the difference against 10⁻⁶ of the lattice vector's
length), not as a length, so a step of the right length in the wrong
direction is an error.

**Compatibility.** Producers: purely additive. Writers gain Python
`add_volume(..., periodic=, includes_endpoint=, structure_ref=, axis=)`,
which takes 4-D data for `volume.vector`, `volume.complex` (or a complex 3-D
array) and `volume.series` and checks the rank per kind; C++ `Grid::periodic`,
`Grid::includes_endpoint` and `Grid::structure_ref`, `add_volume` for the new
kinds and `add_volume_series(grid, data, axis, ...)`; and the C ABI's first
generic volume entry points, `qvf_add_volume(w, kind, grid_json, dtype, rank,
shape, data, label)` and `qvf_add_volume_series`. The writers do not check
the span; the validators do. Consumers that do not support a new kind treat
it per the unsupported-kind rules; a consumer that tiles periodic grids
**MUST** honour `includes_endpoint`. Validator authors: no new finding code;
the new rules report `E_MEMBER_MALFORMED`, `E_REF_UNRESOLVED` and
`W_UNIT_UNKNOWN`, and the lattice conversion is the factor
`f = 1.8897261246` of spec § 4.3.
### 2026-10-08 — Wavefunction extensions: ECPs, two-component layout, overlap and density matrices; normalization checkable

**Decision.** `wavefunction.gto` (spec § 5.3) gains, under v1: (1) a full
specification of the **effective core potentials** whose shape the payload
definitions reserved. `basis.ecp[]` replaces `n_core_electrons` electrons of
one atom; each radial function of `projectors` is
`U(r) = Σ_i c_i r^(n_i − 2) exp(−α_i r²)` (r in bohr, U in hartree, the
conventional semi-local form, `powers` holding the `n_i`), and the new
optional `local` flag (default `false`) marks the local part, which acts on
every angular momentum and carries the highest `l` of its centre; every other
radial function multiplies the projector onto its `l`, holding
`U_l − U_L` as the Gaussian, Molpro and NWChem tabulations do. (2)
`basis.n_electrons` is the number of electrons the wavefunction describes,
`Σ Z − Σ n_core_electrons − charge`; it **MUST** equal the sum of the
occupations over both spin channels (within 1e-6, unless
`occupation_semantics` is `transition_weight`) and `provenance.n_electrons`
when both are present. (3) The **spin layouts**: `restricted_open` uses the
single-set shape; `generalized` uses it too, with the AO axis of
`mo_coefficients` doubled in the spinor layout `[α AOs…, β AOs…]`, and
requires `complex: true`; `complex: true` means that every coefficient member
has a trailing `[re, im]` axis of 2, and its absence that none has.
`symmetry_labels` has one entry per MO. (4) Optional binary members
**`overlap`** (the AO overlap matrix of the AOs as `basis` defines them) and
**`density_matrix`**, or **`density_matrix_alpha`** + **`density_matrix_beta`**
(one-particle density matrices in the AO basis), all float64
`[n_ao, n_ao]` (`$defs/WavefunctionAoMatrix`); the density members follow the
coefficient members. (5) **Normalization becomes checkable**: when `overlap`
is present, a validator recomputes from the `basis` payload the self-overlap of each
AO (Appendix A.1, *Verifying with `overlap`*: `S_axial` of its shell for a
spherical component, `S_axial · (2l_x−1)!!(2l_y−1)!!(2l_z−1)!! / (2l−1)!!` for
a Cartesian one) and compares it with the stored diagonal at a relative
tolerance of 1e-6; a disagreement is the new finding code
**`E_NORMALIZATION`**. Producers **SHOULD** write `overlap`. The other rules
are reported as `E_MEMBER_MALFORMED`, and the `provenance` disagreement as
`E_ROOT_INCONSISTENT`. All three reference validators (Python, C++,
JavaScript) implement every check. The conformance corpus gains
`wavefunction_ecp.qvf` and `wavefunction_overlap.qvf`, the negative corpus
`wavefunction_normalization.qvf`, `wavefunction_n_electrons.qvf` and
`wavefunction_complex_rank2.qvf`. **No `qvf_version` bump.**

**Background.** Format review P09. The schema allowed `[n_mo, n_ao, 2]`
coefficients and the payload definitions named `ecp`, `n_electrons`, the
grown `spin` enum and `complex`, but the record of 2026-10-07 left the radial
convention of `powers`, the layout of a `generalized` wavefunction and the
electron count unspecified, so an ECP archive could not be evaluated and its
electron count was ambiguous. Independently, the primitive normalization of
Appendix A.1 was the format's most error-prone contract and could not be
checked from an archive: the reference producer's own readers once applied a
per-component Cartesian correction that nothing caught (record of
2026-08-05, spec § 9). The overlap matrix, which every producer's integral
code already has, turns that contract into a number a validator compares.

**Rationale for no bump.** The additions are optional members and an optional
payload key; the reserved fields keep their shapes. Two rules can fail an
archive that validated before: a `generalized` `mo_metadata` without
`complex: true` (the schema now requires it, `E_PAYLOAD_SCHEMA`) and a
coefficient member whose rank contradicts `complex`. Neither layout was
specified before, so no conforming archive could rely on them, and no
reference writer or corpus archive emits either; the same holds for a
`symmetry_labels` of the wrong length and an `n_electrons` that contradicts
the occupations. This is the additive case of "Change process".

**Readings to confirm.** `n_ao` for the shape checks is counted from the
shells, falling back to the declared `n_ao` only when the shells cannot be
read; the electron-count tolerance is absolute (1e-6 electrons) and the
normalization tolerance relative (1e-6). The normalization check reads the
diagonal only, so it cannot see a permutation of `m` within a spherical shell;
an off-diagonal check would need the real-solid-harmonic phase convention,
which Appendix A.2 does not yet fix. `generalized` requires `complex: true` as
P09 proposed, so a real two-component wavefunction is written with a zero
imaginary part. The density members are real; for complex orbitals they hold
the real part of the Hermitian density matrix, all the electron density
needs. All are open to revision by the maintainer before the next release.

**Compatibility.** Producers: purely additive. Python `add_wavefunction_gto`
gains `spin`, `ecp`, `n_electrons`, `symmetry_labels`, `overlap`,
`density_matrix`, `density_matrix_alpha`, `density_matrix_beta` and
`complex_coefficients`, and now refuses coefficient matrices whose AO extent
is not the basis's; C++ `WavefunctionGTO` gains the matching fields and
`QvfWriter` `set_wavefunction_overlap` and `set_wavefunction_ecp`; the C ABI
gains `qvf_add_wavefunction_gto_unrestricted`,
`qvf_set_wavefunction_overlap` and `qvf_set_wavefunction_ecp_json`.
Consumers: a consumer that evaluates ECP integrals may now do so; a consumer
that counts electrons uses `Z − n_core_electrons` for an ECP atom. Validator
authors: `E_NORMALIZATION` is a new code; codes are added, never renamed.
### 2026-10-08 — `excited_states` and `volume.transition_density` canonical kinds; natural transition orbitals; spectra name states

**Decision.** Four additions under v1. (1) A canonical kind
**`excited_states`** (spec § 5.12): one JSON member `states`
(`$defs/ExcitedStatesPayload`, strict) holding the states of one excited-state
calculation in ascending order of a unique `index` (integer ≥ 1). Each state
(`$defs/ExcitedState`) requires `index` and `excitation_energy`, a
`{value, units}` object that producers **SHOULD** write in `ev`, and may carry
`total_energy` (**SHOULD** be `hartree`), `multiplicity`, `symmetry`,
`oscillator_strength` (dimensionless), `rotatory_strength_cgs` (10⁻⁴⁰ esu²·cm²),
`transition_dipole` and `transition_magnetic_dipole` (atomic units),
`contributions` (`{from_mo, to_mo, spin?, weight}`, rows of the reference
wavefunction's coefficient member), `nto_ref` and `density_ref`; an optional
strict `meta` carries `method`, `reference_state`, `n_states`, `tda`,
`spin_flip` and a `units` declaration. The section may carry the field
`wavefunction_ref`, the `wavefunction.gto` of the reference state. (2) A
canonical kind **`volume.transition_density`** (spec § 5.2): the transition
density of one excitation in e/bohr³ with the members of `volume.density` and
the optional section fields `excited_states_ref` and `state_index` (which
requires `excited_states_ref`). (3) **Natural transition orbitals** (spec
§ 5.3) are two `wavefunction.gto` sections per state, hole and particle, with
`orbital_kind: "nto"`, `occupation_semantics: "transition_weight"`, the
`excited_states` id in `state_ref`, and two new optional `mo_metadata` fields,
`state_index` and `nto_role` (`"hole"` or `"particle"`); row k of the two
sections is the k-th pair and `occupations` are the pair weights. A state's
`nto_ref` names the hole section. (4) A one-dimensional spectrum payload may
carry **`states_ref`**, the `excited_states` section whose `index` values its
peaks' `assignment.state_index` are. Validators report repeated or
descending indices, an `n_states` that differs from the number of states and
a contribution whose `from_mo` or `to_mo` is not a row of the reference
wavefunction (read from the manifest `shape`) as `E_MEMBER_MALFORMED`, and a
`wavefunction_ref`, `nto_ref`, `density_ref`, `states_ref` or
`excited_states_ref` that names no section of the right kind, or a
`state_index` that names no state, as `E_REF_UNRESOLVED`; `meta.units` joins
the unit-name rule (`W_UNIT_UNKNOWN`). The conformance corpus gains
`tddft.qvf`, the negative corpus `excited_states_index_duplicate.qvf`,
`excited_states_nto_ref_wrong_kind.qvf` and
`excited_states_to_mo_out_of_range.qvf`. **No `qvf_version` bump.**

**Background.** Format review P08, and the NTO and transition-density parts
of P09 and P11: an archive could carry a UV-Vis spectrum but not the states it
is made of, so a viewer could neither list the transitions nor draw the
orbitals and densities that explain them. `MoMetadataPayload` already had
`orbital_kind: "nto"` and a `state_ref` whose meaning was left open, and
`SpectrumPayload` an `assignment.state_index` numbered "as the producer
numbers its states"; this record gives both a target.

**Rationale.** Both kinds are added directly by maintainer decision under the
change process ("clear ecosystem need exists and a reference consumer will
render it"), as `forces` and `hessian` were, and are noted in `registry.json`.
New kinds, new optional fields of `mo_metadata`, of a spectrum payload and of
a section, and new rules about them are the additive case: no member or unit
changes and nothing that was valid becomes invalid, except a typed-open
spectrum payload that already carried a key named `states_ref` naming no
`excited_states` section, which no known producer wrote. Finding codes are
reused, none is added.

**Choices made here, open to revision by the maintainer before the next
release.** *Hole and particle NTOs are two sections*, not two halves of one
coefficient matrix, so each is an ordinary `wavefunction.gto` that existing
consumers render; the price is that `nto_ref`, a single string, names the hole
section and the particle section is found through its `mo_metadata`.
*`occupations` of an NTO section are the pair weights* λₖ, the eigenvalues of
T Tᵀ (the squares of the singular values of the transition density matrix),
which sum to 1 for a normalized state and are what programs print as NTO
occupations. *The transition density's integer field is `state_index`*, not
`state_ref`: every other `*_ref` in QVF is a string section id, and
`mo_metadata.state_ref` is the `excited_states` id, so the integer takes the
name the peaks and `mo_metadata` already use. *Units with no unit name*: the
vocabulary of spec § 4.3 has no name for the 10⁻⁴⁰ cgs rotatory strength nor
for atomic units of the dipoles, so those fields have fixed units, carried in
the field name for the rotatory strength, and are not declared in
`meta.units`.

**Compatibility.** Producers: purely additive. The reference writers gain
Python `add_excited_states(states, *, meta=, wavefunction_ref=, section_id=)`,
`add_volume("volume.transition_density", ..., excited_states_ref=,
state_index=)` and `add_wavefunction_gto(..., state_ref=, state_index=,
nto_role=)`; C++ `add_excited_states(states, meta, wavefunction_ref,
section_id)`, `add_volume_transition_density` and the `WavefunctionGTO` fields
`state_ref`, `state_index` and `nto_role`; and the C ABI
`qvf_add_excited_states_json`. `add_spectrum` refuses a `states_ref` that
names no `excited_states` section already added. Consumers that do not
support the kinds treat them per the unsupported-kind rules. Validator
authors: the new rules use the existing codes `E_MEMBER_MALFORMED` and
`E_REF_UNRESOLVED`.
### 2026-10-08 — Typed `provenance` fields; typed `job.spec` fields; `structure_ref` resolved

**Decision.** Two additions under v1, both optional. (1) The root
`provenance` block (spec § 3.2) stays open and gains seven typed fields:
`software` (an array of `$defs/ProvenanceSoftware`, strict: `name` required,
`version`, `url`, and `x_` vendor keys), `git_commit` (7 to 64 hexadecimal
characters, the producer's own revision), `n_threads` and `n_mpi_ranks`
(integers ≥ 1), `n_gpus` (an integer ≥ 0), and `started_utc` and
`finished_utc` (ISO 8601 UTC, the pattern of the `metadata` time stamps).
`wall_seconds` keeps its name; no `walltime_s` is added to `provenance`.
Spec § 3.2 replaces the prose list of recognised fields by a table with type,
unit and meaning for every field, and states that `provenance.n_electrons`,
when present, **MUST** agree with `basis.n_electrons` of a `wavefunction.gto`
section. (2) `$defs/JobSpecPayload` (spec § 5.9) gains `structure_ref` (the
`structure` section to run), `dispersion` and `relativistic` (strings) and
four objects, each a strict `$defs` entry with `x_` vendor keys allowed:
`solvation` (`model` required, `solvent`, `epsilon` > 0), `scf`
(`convergence` > 0, `max_iterations` ≥ 1, `guess`, `damping`), `geometry`
(`convergence` > 0, `max_steps` ≥ 1, `coordinates` of `cartesian`,
`internal` or `redundant`) and `resources` (`n_cores` ≥ 1, `memory_mb` ≥ 1,
`walltime_s` > 0). The payload root stays open and engine keywords stay under
`options`. `resources` are hints, not requirements; what a run used is
recorded in `provenance`. Validators resolve the payload's `structure_ref` to
a section of kind `structure` and report any other value as the existing
`E_REF_UNRESOLVED` (no new finding code); all three reference validators do.
The conformance corpus gains `job_spec_full.qvf` and `provenance_full.qvf`,
and the negative corpus `job_spec_structure_ref_wrong_kind.qvf`,
`provenance_git_commit_not_hex.qvf` and `provenance_started_utc_not_utc.qvf`.
The frozen `job_spec.qvf` is untouched. **No `qvf_version` bump.**

**Background.** Format review P18. Provenance said which method produced an
energy but not which code, which revision, on how many threads or ranks, or
when, so two archives of the same calculation could not be told apart or
reproduced; and a `job.spec` could request a method and a basis but not the
things a runner needs next (a dispersion correction, solvation, SCF and
optimisation settings, resources), which then went untyped into `options`
where no two codes agreed on the key names. The `hostname` part of P18 was
settled earlier (2026-10-07).

**Rationale for no bump.** Every addition is an optional field of an open
object (`provenance`, the `job.spec` payload root) or a new strict object
that nothing carried before, so every archive that validated before still
validates; the only archives newly rejected are those that already carried
one of the new key names with a value outside the new type, and no reference
writer and no corpus archive did. Nothing becomes required, no unit or default
changes, and no kind is added: the additive case of "Change process".

**Readings to confirm.** The brief fixes types and ranges but not meaning, so
the spec states these readings, which the maintainer may revise before the
next release. `scf.convergence` is the convergence threshold of the SCF
energy change in hartree, and `geometry.convergence` the threshold of the
largest Cartesian gradient component in hartree/bohr; an engine that
converges on another measure maps them to its nearest criterion. Without a
unit a bare number would not be portable. `n_threads` counts threads per
process, so the total is `n_mpi_ranks` × `n_threads`.
`provenance.n_electrons` is defined as the number of electrons the
calculation treats explicitly, the same quantity as `basis.n_electrons`
(valence electrons only when an ECP replaces the core), which makes the
agreement rule hold for ECP calculations too. A `job.spec` without
`structure_ref` runs on the archive's only `structure`; with several and none
named the job is ambiguous and a runner **MUST** refuse it. A section-level
`structure_ref` on the `job.spec` section takes precedence over the payload's,
as for the `basis` payload (spec § 4.1). The typed blocks are strict rather
than open so that an engine keyword cannot hide in them. The `provenance` of a
`pending` archive, when it has any of the new fields, describes the step that
prepared the job. `git_commit` accepts either case of hexadecimal digit, as
git prints lowercase but does not require it of a producer's copy.

**Compatibility.** Producers: additive, except that an archive which already
carries one of the new key names with a value outside its type, such as a
`software` string or `n_threads: 0`, no longer validates. Python `set_provenance(**fields)`
and C++ `set_provenance(Json)` (and so `qvf_set_provenance_json`) check the
typed fields and refuse a wrong value before anything changes, where they
accepted anything before; the C++ call now also rejects a provenance that is
not a JSON object, and parses a raw fragment even with `allow_hostname`.
Python `add_job_spec` gains `structure_ref`, `solvation`, `dispersion`,
`relativistic`, `scf`, `geometry` and `resources`; C++ `add_job_spec(Json)`
checks the same fields; the C ABI gains `qvf_add_job_spec_json(w, spec_json)`
for the whole payload and `qvf_add_job_spec` is unchanged. A writer accepts a
`structure_ref` to a section added later and refuses one that already names a
section of another kind. Consumers that ignore the new fields are unaffected.
Validator authors: a `job.spec` payload's `structure_ref` is checked with
`E_REF_UNRESOLVED` at the `spec` member, and the typed fields are checked by
the JSON Schema (`E_SCHEMA` for `provenance`, `E_PAYLOAD_SCHEMA` for the
payload), so a validator without a schema engine does not see them; Appendix B
lists the new case.

### 2026-10-08 — Member `size`; updating an archive in place; the last `manifest.json` wins; root `byte_order`

**Decision.** Three container rules under v1. (1) Every member spec
(`$defs/JsonMember`, `BinaryMember`, `OpaqueBinaryMember`,
`CitationsReferences`) gains an optional **`size`** (`$defs/MemberSize`, an
integer ≥ 0): the uncompressed byte count of the stored member, which **MUST**
equal the uncompressed size the ZIP central directory records for its entry
(spec § 4.2). Producers **SHOULD** write it, and both reference writers now
write it for every member. Validators compare it with the central directory
before reading the member and report a disagreement with the existing code
**`E_BINARY_SIZE`**, whose Appendix B meaning is widened to cover it; a `size`
that is not a non-negative integer is `E_MEMBER_MALFORMED`. (2) A new spec
**§ 2.3, "Updating an archive in place"**, fixes how an archive is appended
to: an update **MAY** append entries, **MUST** write a new `manifest.json` as
the last entry, and **MUST NOT** reuse the name of an existing entry other
than `manifest.json`. The previous manifest and every entry the new manifest
no longer references are superseded orphans, which consumers **MUST** ignore
and validators report as **`W_ORPHAN_MEMBER`**. A consumer **MUST** read the
`manifest.json` whose central-directory record comes last. Repacking removes
the orphans; `metadata.modified_utc` **SHOULD** be set; `run.record.sequence`
orders the run records of successive updates; `provenance.run_status` moves
per § 3.2. (3) An optional root **`byte_order`** with `const: "little"` (spec
§ 2.2, § 3.1) declares what every v1 archive already is; any other value
fails the JSON Schema (`E_SCHEMA`), and consumers **SHOULD** refuse it. The
reference writers emit `"byte_order": "little"`. The conformance corpus gains
`updated_in_place.qvf` (two `manifest.json` entries, one orphaned member,
`modified_utc`; it validates with two warnings) and `size_declared.qvf`, the
negative corpus `member_size_mismatch.qvf` and `byte_order_big.qvf`. **No
`qvf_version` bump.**

**Background.** Format review P19 and P20. Spec § 2.1 already called orphans
"the expected by-product of updating an archive in place" (2026-10-07
record), but nothing said how an update is made, which manifest a consumer
reads afterwards, or what becomes of the previous one, and the `job.spec`
lifecycle (§ 5.9) and live checkpoints rely on exactly that. Appending is the
standard way to change a ZIP archive without rewriting it: the new entries go
where the old central directory began, and a new central directory lists
everything. The manifest is the only entry an update has to replace under the
same name, because consumers find it by name. Member sizes were available only
from the ZIP central directory, so a consumer that holds just the manifest
could not plan a read, and nothing cross-checked the manifest against the
container. The byte order was stated only in prose.

**The `manifest.json` duplicate exception clarifies the 2026-10-07 rule.**
That record made duplicate entry names an error because readers disagree on
which copy wins. For `manifest.json` this record removes the disagreement by
fixing the winner: the last central-directory record, which is also what
Python's `zipfile` and the C++ and JavaScript reference readers already
resolve a duplicated name to, and which a reader that walks the local headers
in order also meets last, because an update writes its manifest last.
Validators therefore report `E_ZIP_DUPLICATE_ENTRY` for any duplicated name
except `manifest.json`, and `W_ORPHAN_MEMBER` for each superseded copy of it.
Every other duplicate stays an error; an update writes a changed member under
a new name instead.

**Rationale for no bump.** All three are the additive case of "Change
process": `size` and `byte_order` are optional fields that no archive
carried, and § 2.3 specifies a use of the container the format already
tolerated (orphans have been valid since the 2026-10-07 record). The only
archives whose verdict changes are those with several `manifest.json`
entries, which were rejected before and are now valid with warnings; none of
the reference writers produced one, and every frozen corpus archive validates
unchanged. Moving the byte order into the dtype names (`<f8`), which would
describe each member, changes the dtype vocabulary every consumer validates
and stays a v2 candidate (format review V2-01).

**Compatibility.** Producers: write `size` when you can (the reference
writers do), write `byte_order` as `"little"` or not at all, and follow § 2.3
when you append; repack to drop the orphans before publishing an archive if
you prefer it without them. Consumers: read the last `manifest.json`, ignore
entries the manifest does not reference, and, if you rely on `size`, check it
against the central directory first. The Python, C++ and JavaScript readers
now open an archive with superseded manifests (they used to refuse it as
ambiguous), refuse a `byte_order` other than `"little"` and a member whose
`size` disagrees with its entry. Validator authors: no new code; the meanings
of `E_ZIP_DUPLICATE_ENTRY`, `W_ORPHAN_MEMBER`, `E_BINARY_SIZE` and
`E_MEMBER_MALFORMED` are widened in Appendix B. A conformance runner must
accept a positive archive that validates with warnings.

### 2026-10-08 — Trajectory extensions: a cell in the structure convention, velocities, gradient, times, binary energies, float32 MD coordinates

**Decision.** A `trajectory` section gains seven optional binary members,
each float64 and in the frame order of `coords` (spec § 5.5): **`lattice`**,
`[3, 3]` (one cell) or `[n_frames, 3, 3]` (one cell per frame), in the
**structure convention**, rows in Å; **`velocities`**, `[n_frames, n_atoms, 3]`
in Å/fs; **`gradient`**, `[n_frames, n_atoms, 3]`, the energy gradient dE/dR in
hartree/bohr, so the forces are its negative, as for the `forces` kind;
**`times`**, `[n_frames]` in fs; **`energies`**, `[n_frames]` in hartree, the
binary form of `metadata.energies`; **`cell_volumes`**, `[n_frames]` in Å³; and
**`temperatures`**, `[n_frames]` in kelvin. A `reaction.path` gains the four
shared members `velocities`, `gradient`, `times` and `energies` and keeps its
own `lattice` (columns, bohr). `coords` **MAY** be float32 when
`metadata.precision` is `"float32"`: the schema's `TrajectoryCoords` dtype
widens from `float64` to `float64 | float32`, and `precision`, which already
had to agree with the dtype, now has a consequence. The metadata gains
`ensemble` (`nve`, `nvt`, `npt`, `nph`, `custom`) and `timestep_fs` (frame `k`
is at `k × timestep_fs` when `times` is absent); `kind` keeps its enum, with
`scan` covering relaxed scans; and `pbc` becomes **REQUIRED** when a trajectory
carries `lattice`, a `true` entry requiring `lattice`, mirroring § 5.1. The
fixed units of the new members are encoded in the metadata `units`
definitions (`times` and `timestep_fs` `fs`; for a trajectory `lattice`
`angstrom`, `cell_volumes` `a3`, `temperatures` `kelvin`). Validators (Python,
C++, JavaScript) check, with `E_MEMBER_MALFORMED`: the extents of every
per-frame member against `coords`, float32 `coords` without `precision`
`"float32"` (or a `precision` naming the other dtype), binary `energies` that
differ from `metadata.energies` by more than 1e-10 hartree, and a trajectory
`lattice` without `pbc` or a periodic `pbc` without `lattice`. The writers gain
Python `add_trajectory(..., lattice=, velocities=, gradient=, times=,
energies=, cell_volumes=, temperatures=, precision=, units=)` and
`add_reaction_path(..., velocities=, gradient=, times=, energies=)`, C++
`TrajectoryExtras` with the `add_trajectory` and `add_reaction_path`
overloads that take it and the `Lattice` / `std::vector<Lattice>` trajectory
overloads, and the C ABI `qvf_add_trajectory`, the generic trajectory entry
it lacked. The conformance corpus gains `md_periodic.qvf`, and the negative
corpus `trajectory_lattice_without_pbc.qvf`,
`trajectory_float32_without_precision.qvf`,
`trajectory_velocities_frame_count.qvf` and
`trajectory_energies_disagree.qvf`. **No `qvf_version` bump.**

**Background.** Format review P12 and D06: `trajectory` carried coordinates
and a JSON list of energies, so a periodic molecular-dynamics run had nowhere
to put its cell, velocities, forces or time axis, and long runs paid for
float64 positions and JSON energies they did not need. `reaction.path` already
had a cell, but in a convention of its own.

**`trajectory.lattice` adopts the structure convention.** Two conventions for
a periodic cell existed (spec § 4.3, "Lattice conventions"):
`structure.lattice_vectors` (rows, Å) and `reaction.path.lattice` (columns,
bohr). Units are frozen within v1, so the second cannot change, but a new
carrier may choose: `trajectory.lattice` takes the structure convention, so
that the frame-0 cell of a trajectory equals the `lattice_vectors` of its
structure element for element, and new carriers converge on one layout as
D06 proposed. § 4.3 now states the three carriers side by side and is the one
place that states both conventions; a validator reads each lattice in its own
convention and never compares or converts one against another. Unifying
`reaction.path.lattice` remains a v2 ledger item (V2-05).

**The gradient, not the forces.** P12 sketches a per-frame `forces` member in
Eh/bohr. Codes disagree on the sign of what they call forces, and the
`forces` kind (2026-10-08 record above) already settled the question by
storing the gradient. The per-frame member follows it and is named
`gradient`, for what it stores, so that the sign cannot be misread.

**Rationale for no bump.** Every member is optional, the new metadata fields
are optional, and widening the dtype of `coords` accepts more. The two rules
that can turn a previously accepted archive into a rejected one restate what
the format already meant: `precision` was already required to agree with the
dtype of `coords`, and a trajectory had no cell before this record, so no
archive carried `lattice` without `pbc`. No reference writer and no frozen
corpus archive is affected: all of them validate unchanged.

**Compatibility.** Producers: purely additive; a producer that writes float32
coordinates must set `metadata.precision`, which the reference writers do.
The Python `add_reaction_path` and C++ `add_reaction_path` keep float64
coordinates and refuse a metadata `precision` of `"float32"`; the reference
writers check every rule above before writing. Consumers: read
`trajectory.lattice` as rows in Å (never as `reaction.path.lattice`), negate
`gradient` to draw forces, and take the time of frame `k` from `times`, else
`k × timestep_fs`; a consumer that does not understand a member ignores it.
Schema users: the trajectory and reaction-path metadata definitions now share
`$defs/TrajectoryMetadataCommon`, so that each can fix the unit of its own
`lattice`; `TrajectoryMetadataPayload` keeps its name and meaning. Validator
authors: no new finding code; `E_MEMBER_MALFORMED` covers the new rules
(Appendix B).

**Two readings to confirm.** The brief left the code of the `pbc` rule open;
it is reported as `E_MEMBER_MALFORMED` at the `metadata` member, like the
other trajectory rules, rather than as `E_STRUCTURE_PERIODICITY`, whose name
and rule (§ 5.1) belong to the `structure` payload. Second, the precision rule
applies to `reaction.path` too, because the two kinds share `TrajectoryCoords`
and the metadata `precision` field. Both readings are open to revision by the
maintainer before the next release.

### 2026-10-08 — A unit vocabulary; typed `units` declarations; legacy spellings accepted

**Decision.** QVF names units with a controlled vocabulary of 25 **unit
names** (spec § 4.3, "Unit names"): `angstrom`, `bohr`, `hartree`, `ev`,
`kcal_per_mol`, `kj_per_mol`, `cm-1`, `nm`, `debye`, `mhz`, `hz`, `ppm`,
`km_per_mol`, `a3`, `bohr3`, `gpa`, `fs`, `ps`, `kelvin`, `atm`, `e`, `amu`,
`radian`, `degree` and `dimensionless`, each with its quantity and its
definition (CODATA 2018 where a measured constant enters). The schema carries
the list as `$defs/UnitName`, the single source of truth that the spec table,
the Python `qvf_units` module, the C++ header `cpp/include/qvf/units.hpp`
and the JavaScript reader repeat and are tested against. Every payload
`units` object (the
volume grid, which gains one, the trajectory, reaction-path and scan
metadata, `kpath`, DOS `meta`, Fermi `mesh`, `qpath`, phonon `meta` and
QTAIM), the 1-D spectrum's `x_units`, `y_units` and `broadening.units`, and
the `units` of a `{value, units}` object are typed as unit names. A
declaration of a unit that § 4.3 fixes may only restate it, which the
payload definitions encode as `const` values (a grid `units.origin` is
`bohr`, a trajectory `units.coords` is `angstrom`). Spec § 4.3, "Declared
units", states the semantics: producers MAY declare units, a declaration is
not a conversion, consumers MUST honour a declared unit, a contradiction of a
fixed unit is an error, and an unknown unit string is the new warning
`W_UNIT_UNKNOWN`, reported by all three reference validators. The conformance
corpus gains `units_declared.qvf`, the negative corpus `unit_unknown.qvf` and
`unit_contradicts_fixed.qvf`. **No `qvf_version` bump.**

**Background.** `ValueWithUnits.units` was free text, so `"Eh"`, `"hartree"`
and `"Hartree"` were all valid and all different to a consumer
(`docs/format_review.md` D12), and the optional `units` objects added by the
payload definitions said in their descriptions that their vocabulary was not
yet fixed (P02). The list names units the format already uses; it changes no
unit of § 4.3, so a payload that declares nothing means what it meant.

**Legacy spellings.** The reference writers wrote `"Eh"` and `"eV"` in
`provenance.scf_energy` and `provenance.fermi_energy`, and frozen corpus
archives carry them. `ValueWithUnits.units` therefore accepts one of two
disjoint enums, `oneOf` `UnitName` and `$defs/LegacyUnitName` (`Eh`, `eV`,
`Hartree`, annotated `deprecated`), and only there: consumers MUST read a
legacy spelling as `hartree` or `ev`, producers SHOULD write the unit name,
and the reference writers now do. `hartree` itself is a unit name, not a
legacy spelling, so the two enums stay disjoint as `oneOf` requires. The
older free-text keys (`unit` of a scan axis, `reaction_coordinate_unit`,
`energy_unit`, …) stay free text, because frozen archives carry spellings
such as `"rad"` there.

**Unknown units: a warning that the schema makes an error.** The unit-name
rule is a semantic check every validator runs, with or without a JSON Schema
engine, and on its own it is a warning, so a validator without one (the C++
and JavaScript references) accepts such an archive with `W_UNIT_UNKNOWN`. The
same strings are typed by the schema, so a validator that runs it also
reports `E_SCHEMA` or `E_PAYLOAD_SCHEMA` and rejects the archive; the negative
corpus records both, and the runners hold the schema-only code only against
a validator that ran the schema, as for the other payload archives.

**Rationale for no bump.** Typing a field that was free text, and naming the
units the format already uses, is additive in the sense of "Change process":
no member, kind or default unit changes, nothing becomes required, and every
archive the reference writers emitted before and every frozen corpus archive
validates unchanged.

**Compatibility.** Producers: a payload `units` value outside the vocabulary,
which the schema used to accept, now fails validation with
`E_PAYLOAD_SCHEMA` (in `provenance`, `E_SCHEMA`); no reference writer and no
corpus archive wrote one. The vocabulary has no name yet for compound units
such as e·bohr⁻³, Å⁻¹ or states·eV⁻¹, so fields in those units (QTAIM `rho`,
for example) cannot be declared until a later additive revision adds names
(spec § 9). Writers: Python `add_volume`, `add_trajectory` and
`add_scan_surface` gain `units=`, and `add_topology_qtaim(units=)` and
`add_spectrum(x_units=, y_units=)` now check their names; C++ gains
`Grid::units` and `Spectrum::x_units` / `y_units`, and checks a `units`
object in JSON metadata; all of them refuse an unknown name or a
contradicted fixed unit and convert nothing. `set_provenance(scf_energy_eh=,
fermi_energy_ev=)` writes `hartree` and `ev`. Consumers: read declared units,
and map a legacy spelling to its unit name. Validator authors: add
`W_UNIT_UNKNOWN` (Appendix B); codes are added, never renamed.

### 2026-10-08 — Root `energies` block; `forces` and `hessian` canonical kinds

**Decision.** Three additions under v1. (1) An optional root block
**`energies`** (spec § 3.6, `$defs/Energies`, strict): `total` (required, the
energy of the archive's primary result), `method`, `components` (twelve named
contributions such as `nuclear_repulsion`, `exchange_correlation`,
`dispersion` and `zpve`, plus `x_` keys) and `by_method` (the energy by
further methods), every energy a `{value, units}` object that producers
**SHOULD** write in `hartree`. Where the manifest states one energy twice the
statements **MUST** agree within 1e-8 hartree: an energy of `energies` stated
for the method `provenance.method` names agrees with `provenance.scf_energy`,
and `components.zpve` with `thermochemistry.zpve_eh`. Validators report a
disagreement with the new finding code **`E_ROOT_INCONSISTENT`** ("two root
blocks state different values for the same quantity"). (2) A canonical kind
**`forces`** (spec § 5.10): `gradient`, float64 `[n_atoms, 3]` in hartree/bohr,
which is the energy **gradient**, so the forces are its negative; an optional
`stress`, float64 `[3, 3]` in hartree/bohr³ for periodic systems; an optional
strict `meta` (`$defs/ForcesMetaPayload`). (3) A canonical kind **`hessian`**
(spec § 5.11): `matrix`, the symmetric Cartesian Hessian, float64 `[3N, 3N]`
in hartree/bohr² with index 3·atom + xyz, and an optional strict `meta`
(`$defs/HessianMetaPayload`: `mass_weighted`, `projected`, `atom_masses_amu`,
which a mass-weighted matrix requires). `vibrations` gains the optional
section field `hessian_ref`. Validators check the gradient, stress and matrix
shapes, and the atom count against the section's structure (the section-level
`structure_ref`, else `meta.structure_ref`, else the archive's only
`structure`) with `E_MEMBER_MALFORMED`, and resolve `meta.structure_ref` and
`hessian_ref` with `E_REF_UNRESOLVED`. The conformance corpus gains
`forces_hessian.qvf`, and the negative corpus `forces_atom_count.qvf`,
`hessian_not_square.qvf` and `energies_inconsistent.qvf`. **No
`qvf_version` bump.**

**Background.** Format review P05, P06 and P07: an archive could carry a
wavefunction and a spectrum but not the energy of the calculation beyond
`provenance.scf_energy`, nor the gradient or the Hessian, which every
optimisation and frequency calculation produces and which a viewer draws as
force arrows or turns into normal modes. Gradient sign conventions differ
between codes; fixing the stored quantity as the gradient, with the force its
negative, removes the ambiguity rather than leaving it to a flag.

**Rationale.** Both kinds are added directly by maintainer decision under the
change process ("clear ecosystem need exists and a reference consumer will
render it"), as `run.record` and `job.spec` were, and are noted in
`registry.json`. A new root block, new canonical kinds, a new optional section
field and a new finding code are all the additive case: nothing that was valid
becomes invalid, except an archive that carries the new `energies` block
inconsistently, which no archive did before this record.

**Two readings to confirm.** P05 compares `provenance.scf_energy` with "the
`by_method` entry of `provenance.method`", which presumes that
`provenance.method` names the method of `scf_energy`. Spec § 3.6 states that
reading, so for a calculation beyond SCF `provenance.method` names the SCF
reference and the final method is named by the new optional
`energies.method`. That field, not in P05's sketch, is what makes "`total`
is the SCF energy" checkable: `total` is compared only when `energies.method`
is the provenance method. Second, when neither the section nor `meta` names a
structure, a `forces` or `hessian` section belongs to the archive's only
`structure` section; with several structures and no reference, no atom count
is checked. Both readings are open to revision by the maintainer before the
next release.

**Compatibility.** Producers: purely additive. The reference writers gain
Python `set_energies`, `add_forces`, `add_hessian` and `add_vibrations(...,
hessian_ref=)`, C++ `set_energies`, `add_forces`, `add_hessian` and a trailing
`hessian_ref` argument of `add_vibrations`, and the C ABI
`qvf_set_energies_json`, `qvf_add_forces` and `qvf_add_hessian`. Consumers
that do not support the kinds treat them per the unsupported-kind rules; a
consumer drawing forces **MUST** negate the stored gradient. Validator
authors: `E_ROOT_INCONSISTENT` is a new code; the comparison converts
`hartree` (and `Eh`, `Ha`), `ev`, `kcal_per_mol` and `kj_per_mol` to hartree
and skips other units. The forces and Hessian `units` objects may only
restate `hartree` and `bohr`.

### 2026-10-07 — `atom_properties`: more scalar roles, vector roles, and custom roles with a `meta` description

**Decision.** `atom_properties` keeps one role list, held by
`$defs/SectionAtomProperties` and mirrored verbatim by the spec's § 5 table,
a new role table in § 5.7, both reference writers and the C ABI. The list
grows from five roles to 24. Seventeen are new scalar roles, float64
`[n_atoms]`: the charges `cm5_charge`, `chelpg_charge`, `resp_charge`,
`esp_charge`, `nbo_charge`, `mbis_charge`, `bader_charge` and `ddec_charge`,
and `valence`, `bonded_valence`, `fukui_plus`, `fukui_minus`, `fukui_zero`,
`dual_descriptor`, `atomic_energy_eh`, `atomic_volume_bohr3` and
`nmr_shielding_iso_ppm`. Two are vector roles, float64 `[n_atoms, 3]`
(`$defs/AtomVectorBinary`): `magnetic_moment` and `force_eh_bohr`. The § 5.7
table gives each role's quantity, unit and convention: a `*_charge` is a net
charge in `e`, positive for electron loss; `spin_population` is an electron
count, α minus β; the Fukui functions are dimensionless condensed
differences of atomic populations and `dual_descriptor` is `fukui_plus` −
`fukui_minus`; `magnetic_moment` is in μB, a collinear producer putting the
moment on the quantisation axis; `force_eh_bohr` is the energy gradient in
hartree/bohr, not the force (force = −gradient), and the `forces` kind is
authoritative when both are present. A role named `custom.<name>` (`<name>`
is `[A-Za-z0-9_]+`) is also valid, scalar or vector, and only together with a
JSON member `meta` (`$defs/AtomPropertiesMetaPayload`, strict) that maps each
custom role to `{units, description, kind}`, `kind` being `scalar` or
`vector`. The schema requires `meta` whenever a custom role is present and a
role besides `meta`; validators report a `custom.*` member without an entry
in `meta` as `E_MEMBER_MALFORMED`, the existing code, in Python, C++ and
JavaScript, with or without a JSON Schema engine. Python
`add_atom_properties` takes every role by keyword plus `custom=` and `meta=`.
C++ gains `add_atom_vector_property` and `set_atom_properties_meta`, and its
map overload and `add_atom_property` take the enlarged scalar list and scalar
custom roles; the C ABI gains `qvf_add_atom_vector_property` and
`qvf_set_atom_properties_meta_json`, and `qvf_add_atom_property` takes the
enlarged scalar list and scalar custom roles. The conformance corpus gains
`atom_properties_extended.qvf` and four negative archives. **No
`qvf_version` bump.**

**Background.** Five roles covered three charge schemes and the spin
population, so a producer with CM5, CHELPG, RESP or Bader charges, reactivity
indices, NMR shieldings or magnetic moments had no schema-valid place for
them, and no per-atom vector existed at all (`docs/format_review.md` P10).
Each addition would have needed a revision of the format. The `custom.<name>`
escape lets a producer ship a quantity at once, and the required `meta` entry
keeps it self-describing: a consumer that does not know the role can still
show its `description` and `units`.

**Rationale for no bump.** New optional members are the additive case in
"Change process". The five roles keep their names, shapes and meaning, and
every archive that was valid stays valid: a member the closed `members`
object did not allow could not appear in a conforming archive before, so no
conforming archive changes meaning. A consumer that does not know a new role
ignores it, as it does any member it does not understand.

**Compatibility.** Producers: nothing changes for a valid archive; a writer
that adds a role the list lacks uses `custom.<name>` and a `meta` entry.
Validator authors: a `custom.*` member without an object entry named like it
in `meta` is now an error, and so is a section with a custom role and no
`meta` member (a schema error as well); a vector role of another shape, and a
role outside the list that is not `custom.<name>`, were schema errors already
and stay so. The writers check what they write: both reject roles of
different lengths, vector roles that are not `[n_atoms, 3]`, and custom roles
without a well-formed entry, before anything is written; the Python writer
derives `kind` from the array and rejects one that disagrees. Two points are
left open for the maintainers. First, the spec requires `kind` to agree with
the member's `shape`, but no validator checks it. Second, the role
`force_eh_bohr` carries a gradient although its name says force; the name is
the one P10 fixed, and § 5.7 states the sign convention instead.

### 2026-10-07 — Root `metadata` block; section `structure_ref`, `run_ref` and `group`

**Decision.** The manifest gains two optional additions. First, a root
object **`metadata`** (`$defs/Metadata`, new spec **§ 3.5**) that describes
the archive itself: `title`, `description`, `created_utc`, `modified_utc`,
`uuid`, `authors` (`$defs/MetadataAuthor`: a required `name`, and `orcid`,
`affiliation`, `email`), `license` (an SPDX identifier recommended), `doi`,
`keywords`, `derived_from` (uuids or DOIs) and `tags`. The block and the
author object are strict: another key is an error unless it begins with `x_`.
The two time stamps must be ISO 8601 UTC ending in `Z`, and `uuid` an RFC 4122
UUID in lowercase 8-4-4-4-12 form; the schema checks both (`E_SCHEMA`).
`email` and `affiliation` are personal data, which producers SHOULD NOT emit
by default. Second, every section object may carry **`structure_ref`** (the
`structure` section it describes), **`run_ref`** (the `run.record` of the run
that produced it) and **`group`** (a free display label) (spec § 4.1). Both
reference validators report a `structure_ref` that does not name a
`structure` section, or a `run_ref` that does not name a `run.record`, as
`E_REF_UNRESOLVED`, and now also report a `reaction.waypoints`
`trajectory_ref` that names a section of another kind, which spec § 6 already
forbade but no validator checked. No finding code is added. The kind-specific
references (`operand_a` / `operand_b`, `trajectory_ref`, and the
`structure_ref` of a `wavefunction.gto` `basis` payload) stay. The conformance
corpus gains `multi_structure.qvf`, and the negative corpus
`structure_ref_wrong_kind.qvf`, `run_ref_unresolved.qvf`,
`trajectory_ref_wrong_kind.qvf` and `metadata_uuid_invalid.qvf`. **No
`qvf_version` bump.**

**Background.** Several structures in one archive were legal but ambiguous
(format review P04): only the `basis` payload of a wavefunction named its
structure, so a consumer guessed from section order which geometry a volume
or spectrum belonged to, and a multi-step archive could not say which run
produced which result. An archive also had no title, licence, authorship or
identity of its own (P03), which publication, citation and provenance
tracking (`derived_from`) need.

**Precedence rule.** When a section carries a `structure_ref` and one of its
payloads carries one too, **the section's takes precedence**: a consumer reads
the payload's atom indices against the structure the section names (spec
§ 4.1, § 8.2). The section object is in the manifest, so the rule needs no
member to be opened, and it is one rule for every kind, including payload
references that later revisions may add. Producers SHOULD keep the two equal;
a disagreement is not a validation finding.

**Automatic metadata in the reference writers.** The Python writer
(`QvfWriter(..., auto_metadata=True)`), the C++ writer (the public field
`QvfWriter::auto_metadata`, default `true`) and therefore the C ABI add
`created_utc` and a random version-4 `uuid` to every archive unless the caller
set them, as spec § 3.5 recommends; both values are made once per writer. The
manifests the writers produce therefore differ from run to run. The positive
conformance generator turns the default off, so the frozen archives keep their
manifests, and `multi_structure.qvf` sets fixed values explicitly; no test
compares regenerated archives byte for byte.

**Rationale for no bump.** An optional root member and optional section fields
are the additive case in "Change process". No valid archive carried a root
`metadata` key, because the root object is closed. The section object was
open, so an archive could already carry a `structure_ref`, `run_ref` or
`group` key with a meaning of its own; none of the reference writers, the
conformance corpus or the reference producer does. A `trajectory_ref` that
names a non-trajectory section was already invalid by § 6.

**Compatibility.** Producers: nothing changes for an archive that does not
use the new fields. Consumers MAY ignore `metadata` and `group`, and MUST
apply the precedence rule. A consumer that validates manifests against a
vendored copy of the schema must update that copy: the root object is closed,
so an older copy rejects a `metadata` block with `E_SCHEMA`, and archives from
the updated reference writers carry one by default. A producer that must stay
readable by such a consumer in the meantime can turn the automatic metadata
off. Writers: Python `set_metadata(**fields)` checks every field and
`annotate_section(section_id, structure_ref=, run_ref=, group=, label=)`
refuses a reference to a missing section or one of the wrong kind; C++
`set_metadata(Json)`, `set_section_field(id, key, value)` and
`annotate_section(id, structure_ref, run_ref, group)`; C ABI
`qvf_set_metadata_json` and `qvf_annotate_section`. No `add_*` signature
changed.

### 2026-10-07 — Payload schemas for the spectra and analysis members; provisional QTAIM position unit

**Decision.** The JSON payloads of the spectra and analysis kinds are
specified by schema definitions, and validators check each member against the
definition for its section kind and role: `$defs/SpectrumPayload` (the
`spectrum` member of `spectra.ir`, `.raman`, `.uvvis`, `.ecd`, `.vcd` and
`.generic`), `$defs/NmrSpectrumPayload` and `$defs/EprSpectrumPayload`
(`spectra.nmr`, `spectra.epr`), `$defs/BondsPayload` (the `bonds` section and
the optional `bonds` member of `structure`), `$defs/BondOrdersPayload`,
`$defs/ScfHistoryPayload` (`scf_history.iterations`), `$defs/QtaimPayload`
(`topology.qtaim.critical_points`) and `$defs/SymmetryPayload`
(`structure.symmetry.data`). Each has a strictness level, defined in spec
§ 5.4: **strict** for `bonds`, `bond_orders` and `scf_history` (no unlisted
keys except `x_`-prefixed extensions), **typed-open** for the 1-D spectrum,
and **permissive** for NMR, EPR, QTAIM and symmetry. Spec § 5.4 and § 5.7 now
describe each payload in a table. The 1-D spectrum gains optional `x_units`,
`y_units`, an `x` alias of `frequencies`, `peaks`, `broadening`,
`temperature_k`, and the `raman` and `uvvis` blocks; `frequencies` keeps its
name and carries the x axis in the kind's § 4.3 unit unless `x_units`
declares another, and `frequencies`, `intensities` and `x` must have one
length. `topology.qtaim` gains an optional `units` object: positions are in
the unit `units.position` declares, and in **ångström when it is absent**. The
conformance corpus gains `spectra_all.qvf`, `nmr.qvf`, `qtaim.qvf` and
`symmetry.qvf`, and the negative corpus three payload archives. **No
`qvf_version` bump.**

**Background.** Only the `structure` and `job.spec` payloads had definitions;
every other JSON member payload was prose (format review D07), so two
producers could diverge without a validator noticing. The x values of a
spectrum are called `frequencies` even where they are energies (D18), and
QTAIM positions had no declared unit (D05). The typed fields are the ones the
reference writers, the conformance corpus, and the reference producer and
consumer already use. Where the reference producer writes a field under a
second name, that name is typed as well: `atom_pair` on a QTAIM point and
`atoms` / `path` on a bond path, and `space_group_number` /
`space_group_symbol` beside `spacegroup_number` / `international` in a
symmetry payload, where both spellings must agree when both are present.
Choosing one spelling is left to the revision that tightens the permissive
payloads.

**QTAIM position unit: provisional.** The unit is maintainer decision 2 in
`docs/format_review.md` and has not been taken. Until it is, the default is
ångström: the unit of the `structure` whose atoms the points overlay, and the
unit the reference producer already writes. Changing a default unit later
would be an incompatible unit change under the versioning policy above, so
producers **SHOULD** declare `units.position` now; an archive that does means
the same thing whichever default the decision fixes.

**Rationale for no bump.** Typing content that was already allowed, and
adding optional fields, is the additive case in "Change process". Nothing
becomes required that the documented shapes did not already carry, and every
archive the reference writers emit and every corpus archive validates
unchanged.

**Compatibility.** Producers: archives that follow the documented shapes are
unaffected. Payloads that were malformed but accepted now fail validation
with `E_PAYLOAD_SCHEMA`: a QTAIM point whose `type` is not `bcp`, `rcp`, `ccp`
or `ncp`, a spectrum whose arrays differ in length, a non-integer atom index,
an unlisted key in a strict payload. Extension keys in a strict payload need
the `x_` prefix. Consumers **MUST NOT** read spectrum values in the kind's
default unit when `x_units` declares another, and **MUST** read QTAIM
positions in a declared `units.position`. Validator authors: the equal-length
rule of a 1-D spectrum cannot be expressed in JSON Schema and is checked
directly; the reference Python validator does so with or without a schema
engine. The C++ reference validator has no schema engine and, as before,
reports `W_SCHEMA_SKIPPED` instead of `E_PAYLOAD_SCHEMA`; the conformance
runners therefore require the code only from a validator that ran the schema
check. The Python writer's `add_spectrum` refuses arrays of different lengths
and accepts `x_units`, `y_units`, `peaks` and `broadening`;
`add_topology_qtaim` accepts `units`.

### 2026-10-07 — Payload definitions for the geometry and wavefunction members

**Decision.** The schema gains payload definitions for the JSON members that
carry geometry and wavefunction data, and spec § 6 now requires every JSON
member whose section kind and role have a payload definition to conform to
it. The new definitions are `VolumeGridPayload` (the `grid` member of the
eight `volume.*` kinds and of `basis.ao`, and the `volume_grid` member of
`reaction.path`), `BasisPayload` and `MoMetadataPayload` (`wavefunction.gto`),
`TrajectoryMetadataPayload`, `ReactionPathMetadataPayload`,
`ReactionWaypointsPayload`, `ScanSurfaceMetadataPayload` and
`VibrationsMetadataPayload`, with the item definitions they use. Spec § 5.2,
§ 5.3 and § 5.5 describe each payload in a table, and § 5 names two
strictness levels. **Strict** payloads (`grid`, `basis`, `mo_metadata`,
`waypoints`) accept only their listed keys plus keys beginning with `x_`;
**typed-open** payloads (the trajectory, reaction, scan and vibration
`metadata`) type their listed keys and accept any other. The Python reference
validator reports a violation as `E_PAYLOAD_SCHEMA`; the C++ validator has no
JSON Schema engine and is unchanged. **No `qvf_version` bump.**

**Background.** Only the `structure` and `job.spec` payloads had definitions.
Every other JSON member was described in prose, so two producers could
disagree on a key's name, type or unit without any validator noticing. That
was the largest gap between "documented" and "checkable" in v1
(`docs/format_review.md` D07, proposal P01).

**What was accepted, and why.** Every payload the reference writers emit
conforms unchanged, and so does every existing corpus archive. Keys that producers and the vibe-view consumer already use are
accepted as optional typed fields rather than by loosening a definition: the
`atoms` object list beside `symbols`, flat scan-axis labels
(`axis_a_label`, `coordinate_a_label`, `coordinate_a_unit`, …), and in
`mo_metadata` the `occupation_semantics`, `coefficient_encoding` /
`coefficient_components`, per-channel `symmetry_labels`, and the
localized-orbital descriptors. `mo_metadata.n_mo` is optional because a
producer in use omits it. Fields that later proposals need are named now,
with their shapes: `basis.ecp` and `basis.n_electrons`, the grown `spin` and
`orbital_kind` enums, `complex`, `symmetry_labels` and `state_ref` (P09), and
trajectory `kind`, `pbc` and `precision` (P12). The radial convention of the
ECP `powers`, the coefficient layout of a `generalized` wavefunction, and the
target of `state_ref` are not yet specified. New per-mode vibration fields
carry fixed units: km·mol⁻¹ for `ir_intensities`, Å⁴·amu⁻¹ for
`raman_activities`, amu for `reduced_masses` and mdyn·Å⁻¹ for
`force_constants`. An imaginary mode is written as a negative frequency.

**Rationale for no bump.** Adding definitions for members that already exist
is additive: no member, kind or unit changes, and nothing becomes required
that the spec did not already describe as carried. The reference writers'
output and every archive in the corpus are valid before and after.

**Compatibility.** Validator authors: the payloads were previously
unconstrained, so a *malformed* value that used to pass validation now fails
it. Examples are a grid `shape` with two entries, a negative basis exponent,
an unrestricted `mo_metadata` without `alpha` and `beta`, a waypoint `kind`
outside the five listed values, and an unknown key in a strict payload. The
equal length of a shell's `exponents` and `coefficients` is required but is a
semantic rule the schema cannot check. Producers: a strict payload may carry
private additions only under keys beginning with `x_`. A single-set
`mo_metadata` must carry `energies` and `occupations`, which the spec always
listed as carried; the reference writers write zeros when no orbital energies
are known. Consumers: nothing changes; payloads that validated before mean
what they meant.

### 2026-10-07 — Phonon optional members, one `atom_properties` role list, DOS section fields named

**Decision.** Three places where the schema, the spec and the reference
writers disagreed now agree, additively. `phonon_bands` gains an **optional**
binary member `eigenvectors`, float64 `[n_q, n_modes, n_atoms, 3]` when real or
`[n_q, n_modes, n_atoms, 3, 2]` when complex (last axis `[re, im]`, as for
complex `wavefunction.gto` coefficients), and `phonon_dos` an **optional**
binary member `projected`, float64 `[n_channels, n_points]`, whose rows a
`channels` array in the `meta` member labels (spec § 5.6). `atom_properties`
has one role list, `mulliken_charge`, `loewdin_charge`, `hirshfeld_charge`,
`iao_charge` and `spin_population`, held by `$defs/SectionAtomProperties` and
mirrored verbatim by the spec's § 5 table and § 5.7, both reference writers
and the C ABI. The fields `dos.total` and `dos.projected` carry on the section
object, `n_spin`, `smearing`, `smearing_type`, `fermi_energy_ev`,
`n_electrons` and, on `dos.projected`, `channels`, are named as optional typed
properties of `$defs/SectionDOSTotal` and `$defs/SectionDOSProjected` and
documented in § 5.6. The conformance corpus gains `phonons.qvf` and
`atom_properties_all.qvf`. **No `qvf_version` bump.**

**Background.** `add_phonon_bands(eigenvectors=…)` and
`add_phonon_dos(projected=…)` in both reference writers wrote members that the
closed `members` objects of the two phonon kinds did not allow, so every
archive that used them failed schema validation (`docs/format_review.md` D03).
The lists of `atom_properties` roles disagreed: three in § 5.7, four in the
§ 5 table, five in the schema, and three in the writers and the C ABI (D02). Both
writers emitted the DOS fields, but they rode the open section object unnamed,
so their types were not part of the contract (D08).

**Rationale for no bump.** New optional members and newly named optional
fields are the additive case in "Change process". The two phonon members could
not appear in a schema-valid archive before, so no conforming archive changes
meaning, and `hirshfeld_charge` and `iao_charge` were already in the schema;
the spec and the writers now say what the schema already accepted.

**The section object stays open.** Naming the DOS fields does not close it: an
unnamed field on a `dos.*` section still validates. Whether each `Section`
branch becomes closed once its peer fields are named is decision 3 in
`docs/format_review.md` and remains open.

**Compatibility.** Producers: nothing changes for an archive that was valid.
Validator authors: the DOS fields were unconstrained, so a *malformed* value
that used to pass now fails, such as `n_spin: 3`, a negative `smearing`, or a
`channels` item whose `spin` is not 0 or 1. Neither reference writer emitted
one. The writers now check what they write: both reject phonon eigenvectors or
a projected phonon DOS of the wrong rank, trailing axes, dtype or extent, and
`atom_properties` roles of different lengths, before anything is written.
Python `add_atom_properties` gains `hirshfeld_charge=` and `iao_charge=`; the
C++ writer gains an overload taking a map from role to values and
`add_atom_property`; the C ABI gains `qvf_add_atom_property`. v1 does not fix
the normalization or mass weighting of phonon eigenvectors; the member stores
them as the producer computed them.

### 2026-10-07 — Payload definitions for the periodic kinds and the run-record `files` index; spin axis on projections

**Decision.** The schema defines the payloads of eight JSON members, and a
validator with a JSON Schema engine checks each member against its definition
(`E_PAYLOAD_SCHEMA`): `bands.kpath` (`$defs/KpathPayload`, with
`$defs/KpathSegment`), `fermi_surface.mesh` (`$defs/FermiMeshPayload`),
`phonon_bands.qpath` (`$defs/QpathPayload`), `equation_of_state.fit`
(`$defs/EosFitPayload`, whose `model` is one of `birch_murnaghan`,
`murnaghan`, `vinet`, `poirier_tarantola`, `polynomial`) and `run.record.files`
(`$defs/RunRecordFilesPayload`) are **strict**: only the listed fields plus
vendor keys beginning `x_`. The `meta` of `dos.coop` / `dos.cohp`
(`$defs/DosMetaPayload`) and of `phonon_dos` (`$defs/PhononMetaPayload`) are
**typed-open**: the listed fields are typed and further keys are allowed.
Projection channels share `$defs/DosChannel` (`atom`, `l`, `m`, `spin`, and a
required `label`; open). Spin-resolved projections carry spin as a leading
axis: `bands.projections` may be `[n_spin, n_k, n_bands, n_channels]` and
`dos.projected.projections` `[n_spin, n_channels, n_points]`; the existing
lower-rank shapes stay legal and mean `n_spin = 1`. `bands` gains an optional
`occupations` member, float64 `[n_spin, n_k, n_bands]`. Both reference
validators report a `bands` section whose `projections` or `occupations`
disagree in shape with its `eigenvalues` as `E_MEMBER_MALFORMED`. Spec § 5.6
is rewritten around per-member payload tables with a *Spin axis* rule, and
§ 5.8 gains a table for the `files` index. **No `qvf_version` bump.**

**Background.** These payloads were prose only (D07 in the format review), so
two producers could name the same field differently and no validator would
notice. The reference consumer already read keys the format never named:
`kpath.labels`, `segments`, `channels` and `title`, the Fermi mesh's
`lattice_vectors` and `band_indices`, the COOP/COHP `pair_labels`, and the
`files` entries' `description` and `truncated`. Band and DOS projections had
no spin axis (D04): eigenvalues were `[n_spin, n_k, n_bands]`, but fat-band
weights could not say which spin they belonged to, and producers already wrote
`[n_spin, n_channels, n_points]` DOS projections that the format did not
describe.

**Rationale for no bump.** Every change is additive: a new optional member,
new optional fields, definitions for members that already existed, and new
legal shapes beside the old ones. The definitions were written against what
the reference writers, the reference producer and the conformance corpus
emit, so all of those archives validate with their bytes unchanged. Where
producers write one quantity under two names (`fermi` and `fermi_energy_ev`
in `kpath`, `shape` and `nk1`/`nk2`/`nk3` in the Fermi mesh), both names are
recorded with the rule that they agree, rather than one being made invalid.
No field becomes required except `model` in an EOS `fit` and `label` in a
channel object, which every known producer writes.

**Compatibility.** Producers: nothing changes for an archive that already
matches the tables; new archives **SHOULD** use the spin axis whenever
`eigenvalues` have two spin channels. Consumers: read a lower-rank projection
as `n_spin = 1`, and a string in `kpath.channels` as a channel with that
`label`. Validator authors: the eight members were unconstrained, so a
malformed payload that used to pass now fails, as in the 2026-07-26 decision
below — the realistic cases are an EOS `model` outside the five forms, a key
outside a strict table, and a `files` entry with a field other than
`filename`, `description`, `media_type` and `truncated`. `bands.projections`
must now be float64, as the reference writers always wrote it. A validator
without a JSON Schema engine (the C++ reference validator) checks the shapes
but not the payloads, so a negative-corpus expectation of `E_SCHEMA` or
`E_PAYLOAD_SCHEMA` binds only a validator that runs the schema. The reference
writers (Python and C++ `add_bands`, `add_dos_projected`) accept both ranks
and an `occupations` argument and refuse shapes that disagree; the C ABI is
unchanged. The channel object is open, so the `atom_index` and `symbol` keys
some producers write on `dos.projected` channels stay valid; whether
`atom_index` or `atom` is the name to standardise is left to the record that
types those channels.

### 2026-10-09 — Constant arrays and ZIP integrity

**Decision.** Remove compression ratio from the default validity limits in
§ 6.1. Keep the absolute per-entry, total, JSON-size and JSON-depth caps, and
reject streams that do not inflate to their recorded size or match their ZIP
CRC-32. Python, C++ and JavaScript agree. The reference APIs retain an explicit
positive `max_ratio` as a stricter application policy; its default is now `0`
(disabled), and `E_COMPRESSION_RATIO` keeps that meaning for callers opting in.
The negative corpus's `compression_ratio` case tests only that opt-in policy;
`entry_size_understated`, `member_too_large`, `total_too_large`, and the two CRC
cases retain the mandatory malformed-input and resource-limit coverage.

**Correction to the 2026-10-07 rationale.** Its assertion that no reference-writer
archive is affected was incorrect: a valid 64³ float64 zero spin-density grid
compresses beyond 1000:1 and was rejected. Raising the ratio threshold does not
bound decompression better than the absolute and declared-size limits. The
C++ container reader already checks CRC-32 for both STORE and DEFLATE members;
new corpus controls cover members without an optional SHA-256. No
`qvf_version` bump: valid archives become readable while existing corrupt-input
rejection remains enforced.

### 2026-10-07 — Validation hardened for untrusted archives; stable finding codes

**Decision.** Spec § 2.1 and § 6 now state the rules a validator needs to read
untrusted input safely, and both reference validators enforce them. These are
**errors**: duplicate ZIP entry names; member paths (manifest `path` values
and ZIP entry names) containing a backslash or NUL, beginning with `/` or a
drive letter, or with a `..` segment; archives over the resource caps
(per-member and total uncompressed size, compression ratio, JSON size, and
JSON nesting depth); and a section whose `id` is `auto_open` or `bookmarks`,
the two reserved `viewer_defaults` keys. ZIP entries that no member references
("orphans") are **warnings**. Every finding carries a stable code listed in the
new informative **Appendix B** (`E_…` errors, `W_…` warnings), shared by the
Python and C++ reference validators, and the conformance suite gains a
negative corpus (`conformance/negative/`) with one must-fail archive per rule.
**No `qvf_version` bump.**

**Background.** The reference validators parsed untrusted archives without
checking for duplicate entry names (ZIP readers disagree on which copy wins),
Windows-style or absolute paths that escape an extraction directory, JSON
nested deeply enough to exhaust a recursive parser, or archives that inflate
far beyond their size on disk. `viewer_defaults` keys its per-section hints by
section id in the same object that holds `auto_open` and `bookmarks`, so a
section with either id was ambiguous. Findings were free-text strings that
tools could only match by substring, and the two reference validators did not
share a vocabulary.

**Rationale for no bump.** These rules clarify and harden validation
semantics; they do not change the format. The only archives newly rejected are
malformed ones: an archive with duplicate entries or an escaping path never
had a single well-defined reading, a reserved-id section was already
ambiguous, and the reference caps sit far above what producers write (the
8 GiB per-member cap was already the § 2.1 recommendation). Orphans stay
valid, so an archive updated in place keeps validating. The schema is
unchanged, and no archive the reference writers produce is affected; the
writers now also refuse the reserved ids and the newly forbidden paths.

**Resource caps are SHOULD values.** A validator reports an exceeded cap as an
error, and **SHOULD** use the reference values: 8 GiB per entry, 64 GiB in
total, a ratio of 1000 (STORE entries and entries under 1 MiB exempt),
256 MiB per JSON document, and nesting depth 64. Producers **SHOULD** stay
within them so their archives validate everywhere.

**Compatibility.** Producers: nothing changes for a conforming archive.
Consumers **SHOULD** refuse duplicate entry names and apply the caps before
decompressing or parsing. Validator authors **SHOULD** emit the Appendix B
codes; a code is never renamed or reused. The Python `validate_qvf()` keeps its
`errors` / `warnings` string lists (each now prefixed `CODE: `) and adds a
`findings` list; the C++ reader keeps `validate()` and adds
`validate_findings()`. `qvf_version: 2` is still reported as an error
(`E_VERSION`): producers **MUST NOT** emit it, while consumers may still open
such archives per the 2026-07-10 decision below.

### 2026-10-07 — `viewer_defaults` hints `render` and `transfer_function` recorded (spec only)

**Decision.** Spec **§ 3.4** describes `viewer_defaults`: the members
`auto_open` and `bookmarks`, which are reserved and may not be used as section
ids, and the per-section hint object with its keys. It records two keys a
consumer already read but the format never named: **`render`**
(`"isosurface"` or `"volume"`) and **`transfer_function`** (a `range`, `color`
and `opacity` nodes, optional `preset` and `colormap`), with the rules a
consumer cleans a function by. It
states the consumer rule for every hint: a consumer MAY ignore a hint, MUST
ignore one it does not understand, and MUST NOT refuse a file because a hint
is malformed. The change is **spec only**; `$defs/ViewerHint` is unchanged.
**No `qvf_version` bump.**

**Background.** vibe-view's volume mode reads both keys, and its manual
documented them "ahead of the specification", so a producer had only a
consumer's manual to go by and a second consumer could not learn the keys from
the format. The recorded shapes and rules are those of vibe-view's shipped
parser. Where the proposal's prose differed, the parser was followed: a
`transfer_function` whose `colormap` is not `"custom"`, including one with no
`colormap`, takes its palette from the section's `colormap` hint.

**Rationale for spec only.** `ViewerHint` is open
(`additionalProperties: true`), so both keys already validate and no archive
changes. Typing them in the schema would turn a malformed hint into a schema
error, and a schema error is fatal in the Python reference validator and in a
consumer that validates the manifest before opening, as vibe-view does. That is
the opposite of the consumer rule, and stricter than the parser the keys come
from, which forgives a capitalised `render` and drops a bad node rather than
the function. An unchanged schema also means no copy of it has to be
re-vendored downstream.

**Rationale for no bump.** Recording optional keys of an open object is the
additive case in "Change process"; nothing becomes required and no existing
archive changes meaning.

**Compatibility.** Purely additive. The four schema-typed keys (`isovalue`,
`colormap`, `opacity`, `replication`) keep their types, so a malformed value of
one of them still fails schema conformance and remains a producer error; under
the consumer rule a consumer nonetheless opens such a file and ignores the
hint. The hint object is defined independently of where it is keyed, so its
keys keep their meaning if a later major version moves per-section hints under
a sub-object of their own. Three further keys the same consumer reads, a
per-section `energy_window` and a top-level `camera` and `crossfade`, remain
unrecorded and are left to a follow-up change (recorded on 2026-10-15).

### 2026-10-07 — `provenance.hostname` deprecated; sharing and sanitisation guidance

**Decision.** The recognized provenance field `hostname` is **deprecated**
(spec § 3.2): producers SHOULD NOT emit it, consumers MUST ignore it for any
purpose other than display and MUST NOT rely on it, and it may be removed in a
future major version. The schema keeps the property, now annotated
`"deprecated": true`, and the `provenance` object stays open. The reference
writers drop a `hostname` key by default — Python `set_provenance(...,
allow_hostname=True)` and C++ `set_provenance(prov, /*allow_hostname=*/true)`
opt back in; the C ABI has no opt-in. Spec § 5.8 gains a "Sharing and
sanitisation" paragraph: the verbatim members of a `run.record` commonly carry
absolute paths, user names, and host names, sanitising them before an archive
is shared is the producer's or user's responsibility, and producers SHOULD
offer a way to suppress or redact such content. **No `qvf_version` bump.**

**Rationale.** QVF archives are meant to be shared, and a recognized
`hostname` field invited producers to write private operational detail into
every file, against the format's purpose and this repository's own
public-safety policy. The `run.record` guidance replaces a one-sentence
reminder with an explicit allocation of responsibility and names the intended
toolkit mechanism, a `scrub` operation with a reviewable report, which is
planned separately and changes nothing in the format.

**Compatibility.** Deprecating an optional field is additive: nothing becomes
invalid. Archives that already carry `hostname` still validate, and the field
remains listed so they stay interpretable. Producer-visible changes: the
reference writers now omit the key unless asked, and because
`qvf_set_provenance_json` must parse its string to find the key, malformed JSON
passed to it is now reported as an error instead of being written verbatim.

### 2026-08-05 — `basis.ao` Cartesian components named by `cartesian_powers`

**Decision.** `ao_metadata` gains an **optional** `cartesian_powers`
(`[l_x, l_y, l_z]`), present if and only if the AO is a component of a
Cartesian (`pure: false`) shell. `angular_momentum` keeps its shape and stays
REQUIRED; its second element is a magnetic quantum number **only** when
`cartesian_powers` is absent. Specified in spec **Appendix A.3**.
**No `qvf_version` bump.**

**Background.** `basis.ao` names one component of one shell, and the two
shell kinds of Appendix A.2 need different names. Only the spherical one was
specified. The reference producer derived `m` as *in-shell index* − `l`,
which is the A.2 spherical ordering and is simply undefined for a Cartesian
shell: it has `(l+1)(l+2)/2` components, not `2l+1`, so the subtraction ran
past `+l` and a Cartesian d shell was labelled `m = −2 … +3` across its six
components. Every value was schema-valid, so nothing caught it.

**Rationale for no bump.** A new optional member is the additive case in
"Change process" above. `angular_momentum`'s **required-ness and shape are
unchanged**, so no required-member change occurs and the compatibility
commitment below is not engaged. Element 0 (`l`) was and remains meaningful
for both shell kinds, so a v1 consumer reading only `l` is unaffected. No
conforming archive changes: `cartesian_powers` can appear only where the old
contract had no correct value to emit.

**Rationale for a separate member over widening `angular_momentum`.**
`[l, l_x, l_y, l_z]` would have overloaded one field with two meanings
distinguished by length, so an un-updated consumer reading element 1 as `m`
would keep getting a plausible-looking number (`[2,0,0]` → `m = 2`). A
distinct key makes the Cartesian case *detectable* rather than
indistinguishable, which is the property the old contract lacked.

**Compatibility.** Purely additive for producers; a spherical-only producer
emits exactly the bytes it did before. Consumers **MUST NOT** read
`angular_momentum[1]` as `m` when `cartesian_powers` is present. Validator
authors: the member is optional, so no existing archive is invalidated.

### 2026-07-26 — biomolecule metadata schema'd on `structure` (no v3)

**Decision.** The optional biomolecule fields on the `structure` section object
— `chains`, `residues`, `secondary_structure`, and the new `b_factors` — are
**schema'd** as optional properties of `$defs/SectionStructure`, with
`$defs/BiomoleculeResidue` and `$defs/BiomoleculeSecondaryStructure` giving
their item shapes, and `$defs/StructureAtom` gaining an optional per-atom
`b_factor`. Spec § 5.1 gains a normative precedence rule: a consumer that can
also derive residues / chains / secondary structure itself MUST prefer the
producer-supplied values, and per-atom `b_factor` wins over the section-level
`b_factors` array. Added **under v1** — every field is optional, which is the
additive case, so there is **no `qvf_version` bump**.

**Rationale.** vibe-view's cross-repo Ask 1 requested a
a separate `qvf_version: 3` manifest schema for these fields (and for the streaming
`run_status` / `checkpoint` / `partial` fields, which landed additively on
2026-07-02 and 2026-07-25). That request predates the versioning policy above
and the 2026-07-10 withdrawal of `qvf_version: 2` below, which settled exactly
this question: an optional member must not bump the major version, because the
specification requires a v1-only consumer to refuse a higher version, so a bump
would break conforming third-party consumers for a field they were free to
ignore. The three earlier fields already shipped unschema'd, riding the open
Section object; naming them in the schema is what turns "the writer happens to
emit this" into a contract two implementations can be held to, and it is what
Ask 1 actually needed.

**Compatibility.** Purely additive for producers. Note for validator authors:
the fields were previously unconstrained, so a *malformed* value that used to
pass validation now fails it — a `secondary_structure` range with a `type`
outside `helix`/`sheet`/`coil` being the realistic case. No known producer
emitted one; the reference producer now drops such a range rather than writing
it.

### 2026-07-25 — `job.spec` canonical kind + `run_status` lifecycle (executable archives)

**Decision.** A new canonical kind **`job.spec`** (spec § 5.9) carries a
declarative specification of the calculation an archive requests — `job_type`,
`method`, `basis`, `functional`, `charge`, `multiplicity`, `kpoints`, `tasks`,
and open engine-specific `options` — as a JSON member schema'd by
`$defs/JobSpecPayload`. In the same decision, `provenance.run_status` is
formalized in spec § 3.2 with the value set `pending | running | converged |
failed`, adding `pending` for archives that describe a job not yet run. Both
are added **under v1** — a new canonical kind and a newly recognized optional
provenance field are the additive case, so there is **no `qvf_version` bump**.

**Rationale.** With `run.record` (2026-07-24) an archive records what *ran*;
without a request counterpart it cannot describe what *should run*, so a
calculation's lifecycle could not live in one file. `job.spec` completes the
container model: structure + job.spec + `run_status: "pending"` in, results +
run.record + `run_status: "converged"/"failed"` out — the same archive updated
in place. The payload is deliberately declarative data, never code: a runner
reconstructs the job from typed fields, and the spec explicitly forbids
executing `run.record.input` as a side effect of opening or running an
archive, keeping "open a file" and "run untrusted code" apart. Added directly
per the change process ("clear ecosystem need exists and a reference consumer
will render it") as a maintainer decision, noted in `registry.json`.

**Compatibility.** Purely additive. Consumers that do not support the kind
treat it per the standard unsupported-kind rules. `run_status` values
`running` / `converged` / `failed` were already emitted by the reference
producer's live checkpointer under the open `provenance` object; `pending` is
new, and the schema now names the recognized value set.

### 2026-07-24 — `run.record` canonical kind added (self-contained archives)

**Decision.** A new canonical kind **`run.record`** (spec § 5.8) carries the
verbatim input of a program invocation, its full log/output, and auxiliary
attachments, plus a required `program` section field naming the code that ran.
Added **under v1** — a new canonical kind is the additive case, so there is
**no `qvf_version` bump**.

**Rationale.** A QVF archive already carries a calculation's results; without
the input and log it is not a self-contained record of the calculation. The
kind is producer-neutral by construction: `program` is independent of the root
`source.program`, so a converter (e.g. an ORCA-output packer) can record
faithfully which code the input belongs to. Added directly per the change
process ("clear ecosystem need exists and a reference consumer will render
it") as a maintainer decision, noted in `registry.json`.

**Compatibility.** Purely additive. Consumers that do not support the kind
treat it per the standard unsupported-kind rules; the opaque-bytes member
shape (no `dtype`/`shape`) follows the existing `citations.references`
precedent, so generic member handling is unaffected.

### 2026-07-10 — `qvf_version: 2` withdrawn (periodic `reaction.path`)

**Decision.** The `qvf_version: 2` bump is **withdrawn**. `reaction.path` gains an
optional `lattice` member under **v1**; a periodic reaction path is detected by
that member's *presence*, not by a version number.

**Background.** vibe-qc v0.10.0–v0.15.x stamped `qvf_version: 2` on any archive
containing a periodic `reaction.path`. The entire schema-visible difference from
v1 was one **optional** member (`lattice`); a companion `dim` field lives inside
a `JsonMember` payload and is not schema-visible at all.

**Rationale.** Under the versioning policy above, an optional member is the
*additive* case and must not bump `qvf_version`. The bump also created a real
interoperability break: the specification requires a v1-only consumer to refuse
any archive with a higher major version, so conforming third-party consumers were
obliged to reject archives the reference producer routinely wrote. Finally, a
major version is the format's scarcest signal — `qvf_version: 2` must mean "a v1
consumer genuinely cannot read this" — and spending the format's first bump on a
backward-compatible optional field would have permanently muddied that meaning.

**Compatibility.** Archives stamped `qvf_version: 2` exist in the wild (shipped
from v0.10.0 onward). They are v1-compatible. Therefore:

- Producers **MUST NOT** emit `qvf_version: 2`.
- Consumers **SHOULD** accept `qvf_version: 2` and treat it as `1`, for at least
  one minor line. This is a deprecation, not a deletion.
- [`spec/legacy/qvf_manifest_v2.schema.json`](spec/legacy/qvf_manifest_v2.schema.json)
  is retained as a frozen generated artifact so anything resolving its `$id`
  continues to validate (it was then a strict superset of v1; it is not of
  the v1 schema as it has grown since, and no validator uses it: see the
  2026-10-15 decision).

### 2026-07-10 — `structure` payload schema'd; `pbc` required when periodic

**Decision.** The `structure` member's JSON payload is now specified, as
`$defs/StructurePayload`. `pbc` is **REQUIRED** whenever `lattice_vectors` is
non-null, and `dimensionality` is optional and derived, with the invariant
`dimensionality == sum(pbc)`. **No `qvf_version` bump.**

**Background.** `pbc`, `lattice_vectors`, and `dimensionality` were prose-only,
and the prose made `dimensionality` a `MAY` on the *section object* while the
reference producer wrote it into the *payload*. A consumer could not assert that
a structure was a 2-D slab, only infer it — and inferring wrong renders a slab
inside a vacuum box.

**Rationale for no bump.** Absent `pbc` had no defined meaning; a periodic
archive that omitted it was already unrenderable. Every known producer emits it,
and every archive in the conformance corpus validates unchanged. This is the
*clarification* case in "Change process" above, not a required-member change.

**The periodic axes are deliberately not required to be the leading ones.**
`pbc = [true, false, true]` — a slab whose normal lies along *y* — is
conforming. Ordering the periodic axes first is an internal convention of one
producer (vibe-qc's periodic-system code); making it normative would have forced other
producers to permute their lattice, against the producer neutrality asserted at
the top of this document. It survives in the spec as an informative note
describing the legacy `dimensionality`-without-`pbc` fallback.

**Compatibility.** `dimensionality` moved from the section object to the
payload. Archives carrying it in the old position remain fully interpretable,
because `pbc` — which every such archive also carries — is what a consumer
reads. A consumer **MUST NOT** read `dimensionality` off the section object.

## The registry

`registry.json` is the machine-readable list of:

- **Canonical kinds** — the section kinds defined in the spec + schema. A drift
  test keeps this list in lock-step with the schema's `Section` branches, so the
  registry can never claim a kind the schema doesn't define (or vice versa).
- **Reserved names** — planning names not yet portable contracts.
- **Vendor namespaces** — registered `x_<vendor>.*` prefixes, their owner, and
  purpose. Registration is advisory (any code may use its own `x_<vendor>.*`
  without asking), but registering avoids collisions and signals intent to
  standardize.
- **Promotions** — vendor kinds that have become canonical.

## Change process

Anyone may propose a change by opening an issue or merge request against the
repository:

- **Register a vendor namespace** — add a row to `registry.json`
  (`vendor_namespaces`). Lightweight; no design review needed, it just records
  who is using which prefix.
- **Extend a canonical kind** (a new *optional* member) — a spec + schema change,
  reviewed for backward compatibility. No `qvf_version` bump.
- **Add a new canonical kind** — via the promotion process below, or directly
  when a clear ecosystem need exists and a reference consumer will render it.
- **Report a spec issue / ambiguity** — an issue; clarifications land in the spec
  without a version bump.

The maintainer reviews and merges. Decisions that affect the contract are
recorded in [`CHANGELOG.md`](CHANGELOG.md) and the registry.

## Vendor → canonical promotion

The path from an experimental `x_<vendor>.*` section to a standard kind
(spec § 5.7 / § 7.5):

1. The kind is used in production by **at least two independent producers** for
   at least one release cycle.
2. Its member contract is **stable** across those producers.
3. A spec + schema + validator change adds the canonical kind, and **at least one
   reference consumer** renders it.

This threshold is what makes a promotion *earned* by real interoperability rather
than declared. (The maintainer may promote ahead of the two-producer threshold
when a canonical target is needed to seed adoption — as was done for
`spectra.epr` and `wavefunction.bloch` — but such promotions are noted as
maintainer decisions in `registry.json`. A kind promoted before a second
producer ships it carries `"status": "provisional"` in its `promotions` entry
until one does; it is canonical in every respect, and any revision it needs
meanwhile is additive.)

## Compatibility commitments

- No canonical kind is **removed** or has its **required members changed** without
  a major `qvf_version` bump.
- A consumer may always **safely ignore** vendor (`x_<vendor>.*`) sections it does
  not understand, unless they are flagged `critical: true` (in which case a
  consumer that cannot support them must refuse to open the file, by design).
- Units and numeric conventions (spec § 3) are stable within a major version.

## Getting involved / becoming a supported producer

1. Emit valid QVF for your code's outputs and **self-certify** against the
   [conformance suite](conformance/README.md).
2. Register your vendor namespace in `registry.json` if you ship non-standard
   data.
3. Reach out — once your code emits conforming archives, it can be listed as a
   supported producer and its native format considered for direct
   [vibe-viewer](https://vibe-qc.com) support. See
   [`docs/integration_guide.md`](docs/integration_guide.md).

## Evolving the governance

The current model is maintainer-led because there is, so far, one reference
producer/consumer ecosystem. It is explicitly designed to broaden as the format
is adopted:

- As **independent producers** ship QVF, they earn a say in the promotion process
  (a promotion requires their real-world use, per the threshold above).
- If and when adoption warrants it, the spec + registry can move to a
  **vendor-neutral hosting home** with a small steering group of adopters. The
  standard is open regardless of where it is hosted — the Apache-2.0 license, the
  public schema, and this governance document travel with it — and vibe-qc's
  origin and stewardship remain acknowledged.

That is a decision for the maintainer and the adopter community to make together,
not a prerequisite for adopting QVF today.
