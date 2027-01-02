# Convert common files through QVF

The `qvf.convert` Python API and `qvf convert` command started in
toolkit **0.5.0**; XSF and PDB geometry joined in **0.6.0**. Toolkit **0.7.0**
adds the Molden, core-CIF, mmCIF, POSCAR, CHGCAR, Quantum
ESPRESSO and FHI-aims subsets below. They use the standard library;
NumPy is optional. Install the `validate` extra for JSON Schema checks as well
as the always-on reference checks.

Every conversion writes a new file, refuses an existing destination and
returns a JSON-compatible report. QVF imports pass the reference validator
before the completed file is published. Exports validate their QVF input and
verify member hashes. Keep the original: text exports select geometry, a
grid or orbitals, not a complete calculation. The report lists unselected
sections and explains the metadata that the text format cannot carry. This is not a
lossless archive edit; use `qvf repack` or `Editor` for that.

For counterpoise calculations, keep fragments with ghost centres in QVF.
A ghost retains its element and basis functions but contributes no nuclear
charge. The Python text exporters refuse a selected geometry containing
ghosts because their output subsets cannot preserve that distinction.
This includes the structure referenced by a grid, wavefunction or
trajectory. Other structures in the same archive remain exportable.
`prepare_job` keeps the ghost centres in place and checks charge and
multiplicity using the real atoms.

## XYZ and geometry-only extended XYZ

```sh
qvf convert molecule.xyz --from xyz --to qvf -o molecule.qvf
qvf convert molecule.qvf --from qvf --to extxyz -o molecule-export.xyz
qvf convert frames.xyz --from extxyz --to qvf -o trajectory.qvf
qvf convert trajectory.qvf --from qvf --to extxyz --section trajectory -o frames-export.xyz
```

Coordinates are angstrom. One frame becomes a canonical `structure`; several
frames also become a `trajectory` referring to the first structure. Atom
count, symbol order and per-axis periodicity must stay constant. Cells may
vary by frame. No molecular charge, multiplicity, energy, job or calculation
status is inferred. A geometry import alone is not a runnable queue job;
add an explicit request as described in the [family workflow](family_workflow.md).

extXYZ `Properties` is read as `name:type:count` triplets (types `S`, `R`,
`I`, `L`) and must include `species:S:1` and `pos:R:3`, in any order. Optional
`Lattice` has nine quoted, space-separated row-vector components in angstrom,
and optional `pbc` has three booleans. With a cell and no `pbc`, all axes are
periodic; with neither, all are nonperiodic. This follows the [extXYZ
conventions](https://github.com/libAtoms/extxyz#reading-aseatomsatoms-from-this-format).

The usual calculator results are kept (toolkit 0.7.0, #39), converted from the
ASE units extXYZ uses to atomic units:

* the header `energy` (eV) becomes, for one frame, the root
  `energies.total` (hartree), and for several frames, the trajectory metadata
  `energies` when every frame has one;
* the `forces:R:3` column (eV/Å) becomes the energy gradient (hartree/bohr,
  negated): for one frame a `forces` section for the structure, and for
  several frames the trajectory `gradient` member when every frame has
  forces;
* the header `stress` (nine values, eV/Å³, the ASE sign convention) becomes
  that section's `stress` (hartree/bohr³) for one periodic frame.

A `Z:I:1` column must agree with the species. Other per-atom columns, such
as `tags` or `magmoms`, and other header keys, such as `config_type`, are
parsed and reported in `omitted`, not refused or stored. So are energies or
forces that only some frames carry, and the stress of a trajectory. Plain XYZ
comments are counted as omitted, not copied into archive metadata.
Unknown/ghost symbols, nonfinite values and degenerate periodic cells are
refused. Plain XYZ export refuses cells or periodicity; extXYZ retains them.
extXYZ export also writes `energy`, a `forces` column and `stress` in eV
units: for a structure, from the root energies when it is the archive's
first structure and from the one `forces` section assigned to it; for a
trajectory, from the binary `energies` member (or `metadata.energies` when
absent) and the negative of the `gradient` member. ASE reads
them back with the same values.

For conversions that use the first structure, the first structure listed
in `viewer_defaults.auto_open` takes priority. If the list names no
structure, the converter uses the first structure in section order.
This affects root energy in extXYZ, standalone connectivity in PDB and
frozen atoms in POSCAR, FHI-aims and Quantum ESPRESSO. An explicit
`structure_ref` takes precedence. Selecting a structure for export does
not reassign a forces section.

For trajectories the converter uses the extXYZ header key `time_fs` for
frame times in femtoseconds. Explicit `times` take precedence over the
frame interval `timestep_fs`. Import requires a value on every frame of a
multi-frame file. A partial series or a unitless `Time` key is reported
as omitted. The converter never infers an integration step from saved times.

An archive with more than one structure/trajectory candidate requires
`--section ID`, including an imported multi-frame archive. This avoids
silently exporting its initial structure in place of its full trajectory.

## Scalar Gaussian cube

```sh
qvf convert density.cube --from cube --to qvf --kind volume.density -o density.qvf
qvf convert density.qvf --from qvf --to cube --section volume -o density-export.cube
```

The supported cube subset has a positive atom count, positive grid counts,
one scalar per voxel, bohr atom/origin/voxel coordinates and X/Y/Z loop order
(Z fastest). Fortran `D` exponents are accepted. Grid vectors can be skewed.
The implementation follows the scalar layout used by
[ASE's cube reader/writer](https://docs.ase-lib.org/_modules/ase/io/cube.html).
Atom positions convert to QVF angstrom; grid coordinates remain bohr and
scalar values are unchanged. The two comment lines and atom-charge column
are reported as omitted. A cube's atom-charge column is not assumed to be a
population analysis. Cube export writes that column as zero.

Cube does not reliably specify the field's physical meaning or periodicity.
The default is `volume.generic` and a nonperiodic structure. `--kind` is an
explicit assertion that the values already use the selected canonical
kind's units; it does not rescale the data. Multi-orbital cubes, multiple
values per voxel, negative grid counts and nonstandard loop orders are
refused rather than guessed.

For a known periodic grid, declare the axes explicitly:

```sh
qvf convert cell.cube --from cube --to qvf --periodic true true true -o cell.qvf
```

The default QVF cube endpoint convention is `includes_endpoint: true`: the
cell row is the voxel vector times `n - 1`. Add `--no-endpoint` for grids that
span the cell in `n` steps. No slab is dropped or duplicated. Export retains
voxel values and vectors verbatim and reports kind, periodic flags and the
endpoint choice, which must be supplied again on import because cube cannot
carry those QVF declarations. Never infer a crystal cell just from a cube's
bounding box.

## Static XSF geometry and scalar grids (toolkit 0.6.0)

```sh
qvf convert crystal.xsf --from xsf --to qvf -o crystal.qvf
qvf convert field.xsf --from xsf --to qvf --kind volume.density --periodic true true true -o field.qvf
qvf convert field.qvf --from qvf --to xsf --section volume -o field-export.xsf
```

The static subset follows the [XCrySDen XSF specification](https://web.mit.edu/xcrysden_v1.5.60/www/XCRYSDEN/doc/XSF.html).
It accepts one primitive geometry (`PRIMVEC`/`PRIMCOORD`) with `CRYSTAL`,
`SLAB` or `POLYMER`, or a molecular `ATOMS` geometry, optionally preceded by
`MOLECULE`. Periodic structure axes must be the leading cell axes (three,
two or one respectively); the converter never permutes axes. Atom identities
may be symbols or atomic numbers. Positions and cell rows remain angstrom.
Atom rows may carry forces (`Fx Fy Fz` in hartree/Å, the XSF convention) on
every row or none; they become a `forces` section whose gradient is in
hartree/bohr (negated). Structure export writes the forces of the one
`forces` section assigned to the structure back, and ASE reads them with the
same values. `CONVVEC` and `CONVCOORD` (the conventional cell) are accepted,
checked and reported in `conventional_cell_omitted`; the primitive geometry
is the one imported.

Every named scalar `DATAGRID_3D`, in one or several `BEGIN_BLOCK_DATAGRID_3D`
blocks, becomes its own volume section (`volume`, `volume_2`, …) labelled
`<block>/<grid>`; `--kind` and `--periodic` apply to all of them, and the
report's `grids` lists them. Grid origin and
spanning vectors convert from angstrom to bohr. Each voxel row is its span
divided by `n - 1`, so both boundary planes remain present. Values move from
XSF's X-fastest order to QVF's Z-fastest order without changing samples.
No plane is added, removed or resampled. Grid shape needs at least two
points per axis. A periodic QVF grid without endpoint planes is refused on
export; it must first be explicitly transformed by the caller.

A periodic structure does not prove that a particular scalar field repeats.
Import defaults to a finite grid, even with `CRYSTAL`; `--periodic` explicitly
asserts the **field's** repeating axes, which must match the structure axes
and cell spans. The default kind is `volume.generic`. `--kind` asserts the
values already use that kind's canonical units, with no scalar rescaling.
Export reports kind and field periodicity because XSF cannot encode those
QVF declarations; supply them again when reimporting. On nonperiodic axes,
QVF's endpoint flag has no effect; XSF always retains the sampled extent.

Animation (`ANIMSTEPS`), 2D and band grids, empty grid blocks, degenerate
boxes and unknown records are refused. Comments between sections are
reported as omitted. A nonperiodic
structure with a cell cannot be exported by this molecular subset. As with
other converters, a file containing both a structure and a grid requires
`--section` on export. No charge, multiplicity or job is inferred.

## PDB structures (toolkit 0.6.0, atom-site identity 0.7.0)

```sh
qvf convert molecule.pdb --from pdb --to qvf -o structure.qvf
qvf convert crystal.pdb --from pdb --to qvf --expand-symmetry -o crystal.qvf
qvf convert virus.pdb --from pdb --to qvf --expand-ncs -o virus.qvf
qvf convert structure.qvf --from qvf --to pdb -o structure-export.pdb
```

This bounded subset follows the [wwPDB coordinate records](https://www.wwpdb.org/documentation/file-format-content/format33/sect9.html)
and [fixed-column conventions](https://www.wwpdb.org/documentation/file-format-content/format33/sect1.html).
Import reads `ATOM` and `HETATM` records in source order: explicit elements
(columns 77–78) and Cartesian angstrom coordinates (columns 31–54,
`Real(8.3)`). Names such as `CA` never determine the element. ASCII records,
unique positive decimal serials within a model and recognized element
symbols are required; isotope labels such as `D`, hybrid-36 serials or
residue numbers, and missing elements are refused.

Toolkit 0.6.0 kept only elements and coordinates and refused alternate
locations and ensembles. Toolkit 0.7.0 also keeps each atom's
atom-site identity in the typed fields of spec § 5.1 (*Biomolecular atom
identity*):

| PDB columns | Per-atom field |
|---|---|
| 13–16 | `atom_name` |
| 17 | `alt_loc` |
| 18–20 | `residue_name` |
| 22 | `chain_id` |
| 23–26 | `residue_seq` (signed decimal) |
| 27 | `insertion_code` |
| 55–60 | `occupancy` (0 to 1; outside is refused) |
| 61–66 | `b_factor` |
| `ATOM` / `HETATM` | `hetero` (`false` / `true`) |

`HELIX` and `SHEET` records become the section's `secondary_structure` ranges
(spec § 5.1, *Secondary-structure ranges*), in file order: `helix` ranges with
their `helix_class` (columns 39–40, 1–10) and `sheet` ranges with `sheet_id`
(columns 12–14) and `strand` (columns 8–10). Each end keeps its insertion code
as `start_insertion_code` / `end_insertion_code`, so a helix from 10A starts at
10A. A range must start and end on one chain. A range whose end is not among
the imported residues, such as a disordered loop, is kept as written; the
report counts these in `secondary_structure_unresolved`. Helix identifiers,
comments and lengths, and strand sense and registration, are not kept.

`CONECT` records become the structure section's own `bonds` member
(`$defs/BondsPayload`, spec § 5.1): each distinct pair of bonded atoms is one
bond, as 0-based atom positions, sorted. PDB defines no bond order, so
`order` stays absent (meaning 1). A pair listed again from the same atom, a
convention some tools use for multiple bonds, is counted in
`conect_repeated_listings` and not read as an order. A `CONECT` that names a
serial with no atom, or bonds an atom to itself, refuses the import. The
obsolete hydrogen-bond and salt-bridge columns 32–61 are counted in
`conect_hydrogen_bond_fields_omitted`. In an ensemble written as one structure
per model, serials resolve within each model, and a serial missing from any
model refuses the import. In the structure-plus-trajectory case the bonds sit
on the structure, which names every frame's atoms.

`SSBOND` and `LINK` records add their bonds to the same member, merged with
the `CONECT` pairs, again without an order. Which record listed a bond is not
kept; the report's `ssbond` and `link` give each record count, the distinct
bonds it resolved to, and how many of those `CONECT` also lists. Atoms
resolve by atom-site identity: chain, residue number, insertion code, residue
name and atom name, with `SSBOND` naming the `SG` atom of each cysteine. A
blank alternate location names every alternate of the atom, and a given one
names that alternate, or the atom if it has no alternates; alternates bond
only to the same alternate or to an atom without alternates, so a disulfide
between two two-conformer cysteines is two bonds, A–A and B–B. An atom that
is absent or ambiguous, a self-bond, or two ends with no common alternate
refuses the import. A bond pair cannot point to a periodic image, so a record
whose symmetry operator is not `1555` (blank means `1555`) is skipped and
counted, with its operators, in `symmetry_mate_bonds_skipped`. Serial
numbers and the distance column are not kept. Ensembles resolve the records
within each model, as for `CONECT`.

A `CRYST1` cell makes the structure periodic: `lattice_vectors` in the PDB
standard orientation (a along x, b in the xy-plane, c completing a
right-handed cell) and `pbc` `[true, true, true]`. A `structure.symmetry`
section (`symmetry`, or `symmetry_<section>` per model) names the structure
and records the CRYST1 space group as `space_group_symbol`. PDB coordinates
are usually the asymmetric unit: symmetry mates are **not** generated, and the
report's `cell` says so and gives Z. The wwPDB placeholder
`1.000 1.000 1.000 90.00 90.00 90.00 P 1` (Z 1 or blank), written by NMR,
cryo-EM and model files, means no cell: the structure stays nonperiodic and
`placeholder_cell` is true. `SCALE1`–`SCALE3`, when present, must equal the
standard orthogonalization of the cell (relative tolerance 1e-4) with zero
translation. A different matrix puts the coordinates in another frame, so it
refuses the import, as do SCALE records without CRYST1, a second CRYST1, or
angles that describe no cell. In an ensemble every model gets the cell; the
structure-plus-trajectory case also writes a per-frame `lattice` member.

Each `REMARK 350` biomolecule becomes its own nonperiodic `structure` section,
`assembly_<n>`, labelled `Biological assembly <n>`; the deposited structure is
left unchanged. QVF has no field for assembly operators, so the assembly is
written out: every `BIOMT` operator of an `APPLY THE FOLLOWING TO CHAINS`
block (with its `AND CHAINS` continuations) is applied to the atoms of those
chains, block by block and operator by operator, with coordinates rounded to
1e-6 Å. A copy under an identity operator keeps its chain id; any other copy
is named `<chain>-<BIOMT serial>`, such as `A-2`, so each atom's origin stays
readable and residues stay distinct. Atom-site identity is copied, bonds are
copied when both atoms are in the same copy, and secondary-structure ranges
are copied to the renamed chains. Assemblies are built from the first model
of an ensemble. The report's `assemblies` gives each section, its atom count
and its copies with chains and the 3×4 operator `[R | t]`; the operators are
not stored in the archive. An operator that is not a proper rotation, a
missing `BIOMT` row, a chain with no atoms, or a chain copied twice under one
name refuses the import. Other `REMARK 350` lines, such as how the unit was
determined, are not kept.

`MTRIX` records (non-crystallographic symmetry) are counted in the report's
`mtrix`. With `iGiven` 1 the copy is already in the file. When a copy is not
given, the file holds only part of the asymmetric unit: the structure stays
as deposited, NCS copies are not generated, no assembly is built, and
`assemblies_not_built` says why. An `MTRIX` operator that is not a proper
rotation, or whose rows disagree on `iGiven`, refuses the import.

Generating the missing copies is opt-in: `import_pdb(..., expand_ncs=True)`
or `--expand-ncs`. Each `MTRIX` operator whose copy is not given (skipping an
identity) is applied to the deposited atoms of the first model,
x′ = R x + t. The deposited atoms followed by the copies form a new
`structure` section, `asymmetric_unit`, labelled
`Asymmetric unit (MTRIX copies generated)`, with the deposited cell and its
own `structure.symmetry` section; the deposited structure is unchanged.
Copied chains are named `<chain>-<MTRIX serial>`, and bonds and
secondary-structure ranges are copied with them. `REMARK 350` assemblies
and the opt-in unit-cell expansion are then built from this completed
asymmetric unit instead of being blocked. Assemblies still apply their
`BIOMT` operators only to the chains `REMARK 350` lists. The report's
`ncs_expansion` gives the section, its atom count and each operator. The
copies agree with gemmi's `expand_ncs`.

Crystal symmetry expansion is opt-in: `import_pdb(..., expand_symmetry=True)`
or `qvf convert --from pdb --to qvf --expand-symmetry`. It adds a periodic
`structure` section, `unit_cell`, labelled `Unit cell (<group> expanded)`,
with the deposited lattice and every copy of the first model under the
space group's operators, plus a `structure.symmetry` section
`symmetry_unit_cell` recording `P 1`; the deposited structure is unchanged.
Each copy is shifted by whole lattice vectors so its fractional centre lies
in [0, 1), so molecules stay intact. The operators come from a built-in Hall
symbol parser (Hall, 1981) and cover the 65 chiral space groups under their
wwPDB names, with the settings `I 1 2 1`, `A 1 2 1`, the other axis orders of
`P 2 2 21` and `P 21 21 2`, `H 3`/`H 3 2` (hexagonal axes) and `R 3`/`R 3 2`
(rhombohedral axes), and the short `P 2`, `P 21`, `C 2` and `I 2`. Every
table entry is checked against gemmi. Copy 1 is the identity and keeps its
chains; copy *n* is named `<chain>-<n>` (`-<n>` for a blank chain). Identity,
bonds within each copy and secondary-structure ranges are copied. A copy of
an atom that lands within 0.1 Å of an earlier copy of the same atom, modulo
the lattice (an atom on a symmetry element), is merged and counted in
`special_position_atoms_merged`; a bond to it is kept when the two copies
coincide in place and otherwise counted in `bonds_dropped`. The report's
`symmetry_expansion` gives the group, Hall symbol, operator and atom counts.
Expansion is refused without a real `CRYST1` cell, for a space group outside
the table, and when an `MTRIX` copy is not given unless `expand_ncs`
generates it first. A large cell can hold
hundreds of thousands of atoms: 5,000 atoms in `F 41 3 2` (96 operators)
take about 30 s and 21 MB.

A blank column is left absent, never written as a placeholder. When every
atom has a residue name and number, the section also lists `chains` (first
appearance order, blank chain ids excluded) and `residues` in file order,
keyed by (chain, residue number, insertion code). So residues 10 and 10A are
two residues, and a site whose alternate locations carry different residue
names is one. Every alternate location is its own atom with its own
occupancy. Nothing is selected or dropped by `alt_loc` or occupancy; select a
conformer in the consumer, as a view.

One `MODEL`/`ENDMDL` block, or none, gives one `structure`. A multi-model
ensemble is imported whole. When every model has the same ordered atoms with
the same per-atom metadata, model 1 is the `structure` and a `trajectory`
(`structure_ref: "structure"`) holds every model's coordinates, with the model
serials in its metadata `model_serials`. Otherwise each model is its own
`structure` section, `model_<serial>`, labelled `MODEL <serial>`. A `NUMMDL`
record must agree with the model count, and atoms outside `MODEL`/`ENDMDL`
are refused once models are used.

The report gives the sections written, the model serials, the number of
alternate-location atoms, whether residues were listed, counts of omitted
metadata records, atom-charge fields, and the secondary-structure ranges.
Every model's structure section carries the same ranges. Standard metadata
such as `ORIGX`, `SEQRES`, `CISPEP` and other `REMARK` records is counted but
not interpreted, and unknown records fail. No crystal symmetry expansion
(unless requested), NCS copy, bond order, protonation, charge, multiplicity or job is inferred. Atom serials, segment identifiers and atom charges are not kept.
Keep the original PDB for crystallographic and deposition information.

Export selects one structure, with `--section` required if a trajectory or
another structure is also present; for an imported ensemble, export one
model at a time. Trajectories are refused. A structure periodic on all three
axes is exported with `CRYST1` and `SCALE1`–`SCALE3` when its lattice is in
the PDB standard orientation (off-diagonal upper entries within 1e-4 Å, a
positive diagonal). The space group comes from a `structure.symmetry` section
assigned to it, else `P 1`. The report gives the space group and the largest
cell rounding error. A rotated lattice, partial periodicity, or a cell
without periodicity is refused; coordinates are never rotated, and extXYZ
remains the export for those. When every
atom has `atom_name`, `residue_name` and `residue_seq`, export writes the
identity back: `HETATM` for atoms marked `hetero` (otherwise `ATOM`), the
standard atom-name alignment, chain, insertion code, alternate location, and
occupancy and temperature factor, left blank where the archive records none.
The section's `helix` and `sheet` ranges become `HELIX` and `SHEET` records
before the atoms, with residue names taken from the atoms (blank for an end
the structure does not contain). Strand 1 gets sense 0 and other strands a
blank sense; a sheet range without `sheet_id` becomes its own one-strand
sheet. `coil` ranges have no PDB record and are counted in
`coil_ranges_omitted`.

Both forms of export write the structure's bonds as `CONECT` records after
the atoms. The bonds are the structure's own `bonds` member plus every
`bonds` section that § 5.1 assigns to it. Each bond is listed from both
atoms, four partners per record, by sequential serial. Bond orders are not
written: the report counts orders other than 1 in `bond_orders_not_written`,
and the remark says `CONECT, NO BOND ORDERS`. A bond whose atom index is
outside the structure is refused. With atom-site identity, export also writes
a bond between different residues as `SSBOND` when it joins the `SG` atoms
of two cysteines (one record per residue pair, so the two conformer bonds
of a disulfide become one record) and as `LINK`, with alternate locations,
when another such bond involves a hetero atom. Both come before the atoms,
with operators `1555` and the bond distance as the length; the report counts
them in `ssbond_records` and `link_records`. Peptide and other bonds between
standard residues stay `CONECT` only. gemmi reads both back as connections.
It writes up to 99,999 atoms with sequential serials. Values that do not fit
their columns are refused rather than truncated: names over four characters,
residue names over three, multi-character chain ids (so an assembly with
copied chains such as `A-2` is refused; export it to extXYZ instead), or
residue numbers outside −999..9999. `REMARK 350` is not written. Importing that file again reproduces the structure
payload and its `chains`/`residues`. A structure without that identity is
written as before: up to 9,999 synthetic `HETATM` records, one `UNL` residue
per atom, element-based names, occupancy 1.00 and temperature factor 0.00.
These are placeholders, not biological or experimental metadata. Coordinates
round to 0.001 angstrom, and the report gives the maximum rounding error and
whether atom-site identity was written. Neither output is a deposition-ready
PDB.

## Crystal CIF structures (toolkit 0.7.0)

```bash
qvf convert crystal.cif --from cif --to qvf -o crystal.qvf
qvf convert several.cif --from cif --to qvf --block rutile -o rutile.qvf
qvf convert crystal.qvf --from qvf --to cif -o crystal-p1.cif
```

Import reads core crystallographic CIF 1.1, the small-molecule and inorganic
dialect: the syntax with comments, quoted values and semicolon text fields,
data blocks and loops. `save_` frames and `global_` blocks are refused, and
mmCIF (PDBx) categories are not interpreted. One data block is imported: the
only one with an `_atom_site_label` loop, or the one named by `block=` /
`--block` (case-insensitive, without `data_`). Several candidates without a
choice refuse the import.

The block needs the six `_cell_length_*` / `_cell_angle_*` values and an
atom-site loop with `_atom_site_label`, `_atom_site_type_symbol` and
`_atom_site_fract_x`/`y`/`z`; sites given only in Cartesian coordinates are
refused. A number's standard uncertainty, as in `4.5937(3)`, is dropped. The
element comes from `_atom_site_type_symbol` with any charge stripped (`Fe3+`
is Fe, counted in `charges_omitted`); a missing or non-element type symbol
refuses the import, because no element is guessed from labels. The label
becomes the atom's `atom_name`, `_atom_site_occupancy` its `occupancy` (in
(0, 1]; partial sites are counted in `partial_occupancy_sites`), and
`_atom_site_B_iso_or_equiv`, or 8π² × `_atom_site_U_iso_or_equiv`, its
`b_factor`. Every site is imported; disordered alternatives are not resolved.

Displacement parameters and disorder groups become the atom's `adp`,
`disorder_assembly` and `disorder_group` (spec § 5.1, *Crystallographic atom
sites*). A site with a row in the `_atom_site_aniso_label` loop
(`_atom_site_aniso_U_11` … `U_23`, else `B_11` … `B_23`) and no isotropic
`_atom_site_adp_type` gets `Uani` (or `Bani`) in the CIF `crystal` frame,
with `_atom_site_U_iso_or_equiv` as its `iso`; any other site with an
isotropic value gets `Uiso`, or `Biso` when only `_atom_site_B_iso_or_equiv`
is given or the type says so. Each symmetry copy carries the tensor of its
own orientation, N⁻¹ R N U N Rᵀ N⁻¹. A tensor that is not positive definite
falls back to the isotropic value, and a value that is not positive is
dropped; both are counted in `displacement_parameters_dropped`.
`_atom_site_disorder_group` and `_atom_site_disorder_assembly` are kept as
written, `.` and `?` meaning none; an assembly without a group is not kept.
The report counts `anisotropic_sites` and `disordered_sites`.

The structure is the whole unit cell. The symmetry operations come from
`_space_group_symop_operation_xyz` (or the older `_symmetry_equiv_pos_as_xyz`).
They must be distinct, include `x,y,z` and form a group. Otherwise they come
from `_space_group_name_Hall` (or `_symmetry_space_group_name_Hall`) through
the built-in Hall-symbol parser, which reproduces gemmi's operators for all
564 settings in its table. Without either, only a group named `P 1` (or
number 1) is accepted. Each operation is applied to each fractional site and
the result is wrapped into [0, 1). An image within 0.1 Å (minimum image) of
an earlier image of the same site, a site on a special position, is merged and
counted in `special_position_atoms_merged`. Different sites at one place are
kept. The lattice is in the standard orientation (a along x, b in the
xy-plane) with `pbc` `[true, true, true]`, and Cartesian positions are rounded
to 1e-6 Å. A `structure.symmetry` section `symmetry` keeps the space-group
symbol, number and Hall symbol the block gives. The report gives the block,
the operator count and source (`listed`, `hall` or `p1`), the atom count and
the number of other tags not read (`unused_tags`). Bonds, geometry tables
and experimental metadata are not kept.

Export writes one structure periodic on all three axes as a P 1 CIF: the
cell lengths and angles (6 decimals), the identity operation and fractional
coordinates (8 decimals) for every atom, with `_atom_site_occupancy` and
`_atom_site_B_iso_or_equiv` columns when any atom has them (`?` where one
does not). Atoms with `adp` add `_atom_site_U_iso_or_equiv` and
`_atom_site_adp_type` columns and, for anisotropic atoms, an
`_atom_site_aniso_U_*` loop: everything is written as U, as the IUCr
recommends, and a `cartesian` tensor is turned into the CIF frame,
U = N⁻¹ A⁻¹ U_cart A⁻ᵀ N⁻¹. `_atom_site_disorder_assembly` and
`_atom_site_disorder_group` columns follow when any atom has them (`.` where
one does not). Labels are the atoms' `atom_name` values when they are unique and
CIF-safe, else element plus a running number (`Ti1`, `O1`, …); the report
says which. Any lattice orientation is accepted, but a reader places the cell
in its own standard orientation, so Cartesian coordinates may come back
rotated; the report gives the largest coordinate rounding error. A
structure without full periodicity is refused. gemmi reads the export back,
and importing it again reproduces the positions.

## mmCIF (PDBx) structures (toolkit 0.7.0)

```bash
qvf convert 1abc.cif --from mmcif --to qvf -o 1abc.qvf
qvf convert 1abc.qvf --from qvf --to mmcif -o 1abc-export.cif
```

Import reads one mmCIF data block with an `_atom_site` category: the only
one, or the one named by `block=` / `--block`. It uses the CIF syntax rules
of the core-CIF import. Each `_atom_site` row becomes an atom with the PDB
atom-site identity of spec § 5.1. The author columns are preferred, as in
PDB files: `auth_atom_id`, `auth_comp_id`, `auth_seq_id` and `auth_asym_id`,
falling back to the `label_*` columns. With them come `pdbx_PDB_ins_code`,
`label_alt_id`, `occupancy`, `B_iso_or_equiv` and `hetero` from `group_PDB`.
The element comes only from `type_symbol`, and positions from
`Cartn_x`/`y`/`z`. Rows are grouped by `pdbx_PDB_model_num` and follow the
PDB ensemble rules: one structure, a structure plus a `trajectory` when every
model has the same atoms and metadata, or one `model_<n>` section per model.
`_cell` with `_symmetry.space_group_name_H-M` (or
`_space_group.name_H-M_alt`) becomes the periodic cell and
`structure.symmetry` section exactly as `CRYST1` does, including the
placeholder rule. `_struct_conf` helices (`HELX_*`) and `_struct_sheet_range`
strands become `secondary_structure` ranges with insertion codes, helix
class, sheet id and strand number; other `_struct_conf` types, such as turns,
are counted. `_struct_conn` `disulf`, `covale` and `metalc` connections become
bonds resolved like `SSBOND` and `LINK`. `hydrog` rows are counted in
`hydrogen_bonds_omitted`, and connections to a symmetry mate (an operator
other than `1_555`) in `symmetry_mate_bonds_skipped`. Assemblies
(`pdbx_struct_assembly_gen`), entities, label numbering and the rest of the
dictionary are not interpreted. A gemmi-written mmCIF of a PDB file imports
to the same structure, residues and symmetry as the PDB import of that file.

Export writes one structure as an `_atom_site` loop. The label columns repeat
the author identity, ids are sequential, the model number is 1, and Cartesian
coordinates have 4 decimals. A structure periodic on all three axes, with its
lattice in PDB orientation, also gets `_cell` and
`_symmetry.space_group_name_H-M` (from its `structure.symmetry`, else
`P 1`). Values are quoted as CIF requires. Unlike PDB, there is no limit on
chain-id length or atom count, so an assembly with copied chains such as
`A-2` can be exported. Bonds and secondary structure are not written. gemmi
reads the export back, and importing it again reproduces the structure.

## VASP POSCAR/CONTCAR structures (toolkit 0.7.0)

```bash
qvf convert POSCAR --from poscar --to qvf -o cell.qvf
qvf convert POSCAR-vasp4 --from poscar --to qvf --species Ga N -o cell.qvf
qvf convert cell.qvf --from qvf --to poscar -o POSCAR.out
```

Import reads one VASP POSCAR or CONTCAR as a periodic `structure`
(`pbc` `[true, true, true]`), labelled with the comment line. The scale line
is one factor, a negative value giving the cell volume in Å³, or three
per-axis factors (VASP 6); the lattice rows, and Cartesian positions, are
multiplied by it. Elements come from the VASP 5 species line, where POTCAR
labels such as `Ga_d` or `Si/1a2b` reduce to their element. A VASP 4 file,
with counts only, needs `species=` / `--species`, one element per count; it is
never guessed from the comment. A species line that disagrees with
`species=` refuses the import. Positions are Direct (fractional) unless the
mode line starts with C or K (Cartesian), as in VASP. Trailing labels on a
position line are ignored.

`Selective dynamics` flags have no per-axis QVF field. An atom fixed on all
three axes (`F F F`) goes into the root `constraints.frozen_atoms` (spec
§ 3.3), which optimizers read; an atom fixed on only some axes is counted in
`partially_fixed_atoms_omitted` and not stored. A CONTCAR's velocity block,
with or without a coordinate-mode line, must have a row of three numbers per
atom. It is reported in `velocities_omitted` and not stored. A
`Lattice velocities and vectors` block is reported too, and the
predictor-corrector lines after the velocities are counted. Any other
content after the positions refuses the import, as do zero or missing
counts, a zero scale, linearly dependent lattice vectors, malformed flags and
too few position lines. Magnetic moments, charge and the job are not
inferred.

Export writes one structure periodic on all three axes in VASP 5 layout:
the section label (or id) as comment, scale `1.0`, the archive's lattice
rows unrotated, and Direct coordinates with 10 decimals in archive order.
The species and count lines have one entry per consecutive run of an
element, so `Si O Si` is written as three runs rather than reordered. When
the archive's root `constraints.frozen_atoms` applies, because the exported
structure is the archive's first, the file gets `Selective dynamics` with
`F F F` for those atoms and `T T T` for the rest. Constraints that cannot be
written are listed in `constraints_not_written`. The report gives the
species runs and the largest coordinate rounding error. ASE reads the export
back with the same cell, positions and fixed atoms, and ASE-written POSCAR
files import to the same structure.

## VASP CHGCAR charge densities (toolkit 0.7.0)

```bash
qvf convert CHGCAR --from chgcar --to qvf -o density.qvf
qvf convert density.qvf --from qvf --to chgcar -o CHGCAR.out
```

CHGCAR, CHG, AECCAR0/1/2 and PARCHG share one layout, and all import the
same way. The POSCAR head becomes the periodic `structure` under the POSCAR
rules above, including `species=` / `--species` for a VASP 4 head and
`frozen_atoms` from Selective dynamics. Each grid follows a line with its
three point counts; its values are ρ·V_cell (V in Å³), x fastest. The first
grid becomes the `volume.density` section `density` in e/bohr³ (divided by
the cell volume in bohr³). Its grid is periodic on all three axes, starts at
the origin and has `includes_endpoint` false, so `voxel_vectors[a]` is
lattice vector a over `shape[a]` (spec § 5.2). A spin-polarized file has a
second grid, the magnetization density ρ↑ − ρ↓, which becomes the
`volume.spin` section `magnetization` in the same unit. A noncollinear file
has three more grids (mx, my, mz), which become one `volume.vector` section
`magnetization` of shape `[nx, ny, nz, 3]`. Any other number of grids, grids
of different shapes, or too few values refuse the import. PAW augmentation
occupancies and per-atom moment lines between grids are skipped and counted
in `lines_skipped`. The report gives the spin case, the cell volume, the
integrated electron count (`electrons`, the mean of ρ·V over the grid) and
the integrated magnetization. Grids are limited to five million points.

Export selects one `volume.density` whose grid spans its periodic structure
CHGCAR-style: periodic on all three axes, origin at 0, `includes_endpoint`
false and `voxel_vectors[a] × shape[a]` equal to lattice vector a. Other
grids are refused. The structure is written as in the POSCAR export, then
the density as ρ·V_cell, five values per line. A single `volume.spin` or
`volume.vector` section on the identical grid is appended as the
magnetization; with several candidates none is written, and the report
lists them. No augmentation occupancies are written, so the file is for
analysis and visualization tools, not a VASP restart. ASE's
`VaspChargeDensity` reads the export back with the same densities, and
ASE-written CHGCAR files import to the same grid.

## Quantum ESPRESSO pw.x structures and results (toolkit 0.7.0)

```bash
qvf convert si.pwi --from espresso-in --to qvf -o si.qvf
qvf convert si.qvf --from qvf --to espresso-in -o si-export.pwi
qvf convert data-file-schema.xml --from espresso-xml --to qvf -o si-result.qvf
qvf convert rho.cube --from espresso-cube --to qvf -o rho.qvf
qvf convert rho.filplot --from espresso-filplot --to qvf -o rho.qvf
```

**pw.x input.** Import reads the cell and atoms of one pw.x input as a
`structure` periodic on all three axes, labelled with the `&CONTROL` title
when one is given. Namelists follow Fortran namelist syntax: `key = value`
pairs separated by commas or line breaks, `!` comments, quoted strings
(which may contain `/`), logicals and reals with `d` exponents. Any other
namelist syntax refuses the import, as does a key given twice. Only
`&SYSTEM` is interpreted.

The cell comes from `ibrav` as in INPUT_PW. With `ibrav = 0` it is the
`CELL_PARAMETERS` card in `alat`, `bohr` or `angstrom`. Without a unit the
deprecated pw.x rule applies: `alat` when `celldm(1)` or `A` is given, else
`bohr`, and the report sets `cell_units_defaulted`. As in pw.x, `bohr` or
`angstrom` vectors next to `celldm(1)` or `A` give the lattice parameter
twice and are refused, and then alat is the length of the first vector.
Every other Bravais index of INPUT_PW is built from its documented
vectors: `1, 2, 3, -3, 4, 5, -5, 6, 7, 8, 9, -9, 91, 10, 11, 12, -12, 13, -13`
and `14`, using the current (QE 6.4.1 and later) axes of `-13`. The parameters
are `celldm(1..6)` with `celldm(1)` in bohr, or `A`, `B`, `C` in Å with
`cosAB`, `cosAC`, `cosBC` mapped to celldm as pw.x does: all three for 14,
`cosAC` for `-12` and `-13`, `cosAB` otherwise (the rhombohedral angle for
`5` and `-5`). Both sets together, missing or nonpositive lengths, cosines
with magnitude 1 or more and angles that describe no cell are refused.

**Space-group input.** With `space_group` (the ITA number, 1 to 230) in
`&SYSTEM` and `ATOMIC_POSITIONS crystal_sg`, each position line is one
inequivalent site in crystal coordinates of the conventional cell, and the
import writes every atom of the conventional unit cell. The operators come
from the Hall symbol of the selected setting (`ita_hall` in
`qvf/_spacegroups.py`, the same parser the CIF and PDB imports use), and
the report gives it as `hall`. `uniqueb = .true.` selects unique axis b for
monoclinic groups. The default `.false.` selects unique axis c with cell
choice 1 for primitive groups and the B-centred cell (ITA cell choice 2,
the lattice of `ibrav = 13`) for centred groups. `origin_choice = 2`
selects the second ITA origin where there is one. For R groups,
`rhombohedral = .true.` (the default) reads the sites on rhombohedral axes
and `.false.` on hexagonal axes, where the cell is the triple hexagonal
cell. The cell parameters follow the celldm (or `A`, `B`, `C`, `cosAB`,
`cosAC`, `cosBC`) convention of the conventional lattice: `ibrav = 14`
for triclinic, `12` (unique c, `cosAB`) or `-12` (unique b, `cosAC`) for
monoclinic, `8`, `6`, `4` and `1` for orthorhombic, tetragonal, hexagonal
and trigonal, and cubic groups, and `5` for R groups on rhombohedral axes.
`CELL_PARAMETERS` and an `ibrav` are not used. A given `ibrav`, and a
`uniqueb`, `origin_choice` or `rhombohedral` that does not apply to the
group, are listed in `settings_ignored`. Images of a site within 0.01 Å of
each other are one atom (`special_position_images_merged`), images of two
sites that overlap are refused, and a frozen site freezes all its images.
Wyckoff labels such as `Na 4a` or `O 8c 0.25` are refused: give the site as
x y z. pw.x itself reduces a centred cell to the primitive cell of its
`ibrav`, so a centred group imports with the centring multiplicity times
the atoms that pw.x reports, in the same crystal.

`ATOMIC_POSITIONS` is read in `alat`, `bohr`, `angstrom` or `crystal`
(fractional). Without a unit, pw.x's default `alat` applies and the report
sets `positions_units_defaulted`. A coordinate may be an arithmetic
expression with `+ - * / ^` and parentheses, such as `1/3`, evaluated without
`eval`. Elements come from the `ATOMIC_SPECIES` labels: a one or two letter
element symbol, in any case, followed by nothing or by a character that is
not a letter, so `Fe1`, `Fe_up` and `O-d` are Fe, Fe and O. The report maps
every label to its element. An atom whose three `if_pos` flags are `0` goes
into the root `constraints.frozen_atoms`. An atom fixed on only some axes is
counted in `partially_fixed_atoms_omitted`. Other cards, such as
`K_POINTS`, are listed in `cards_omitted`. Masses, pseudopotentials,
magnetization, charge and calculation settings are not stored.

Lengths in bohr are converted with the QVF constant (1 Å = 1.8897261246
bohr, as the CHGCAR import uses), not pw.x's CODATA 2006 value. The two
differ by 3·10⁻⁹ relative. `A` and `angstrom` input is used directly, with
no detour through bohr.

Export writes one structure periodic on all three axes as a pw.x input with
`&CONTROL` (the title is the section label), `&SYSTEM` with `ibrav = 0`,
`nat` and `ntyp`, an empty `&ELECTRONS`, one `ATOMIC_SPECIES` entry per
element and `CELL_PARAMETERS` and `ATOMIC_POSITIONS` in Å with 15 decimals in
archive order. Each species has mass `0.0`, which pw.x replaces by its
tabulated atomic weight (`pos_iosys` in `PW/src/input.f90`), and the
pseudopotential placeholder `<element>.UPF`. Add
`ecutwfc`, the real pseudopotentials and `K_POINTS` before running pw.x.
Frozen atoms get `if_pos` `0 0 0`, the others `1 1 1`, under the same
first-structure rule as the POSCAR export.

**pw.x XML data file.** Import reads `data-file-schema.xml` (the
`qes:espresso` document, in hartree atomic units). The structure is the
final `output/atomic_structure`: the cell vectors `a1`, `a2`, `a3` in bohr
and `atomic_positions` in bohr, or `crystal_positions`. Wyckoff positions
are refused. `input/free_positions` gives frozen atoms as for `if_pos`.
`output/total_energy/etot` becomes the root `energies.total` in hartree.
`output/forces` (hartree/bohr) becomes the `forces` section's gradient, the
negative of the forces (spec § 5.10). `output/stress` (hartree/bohr³) is
stored with its sign flipped: pw.x writes the negative of (1/V) ∂E/∂ε, positive
under compression, and QVF stores (1/V) ∂E/∂ε. A stress that is not symmetric is
refused, and a stress without forces is reported, not stored. When
`convergence_info/scf_conv/convergence_achieved` is false, energy, forces
and stress are omitted and `results_omitted_unconverged` is set. The report
gives the SCF and optimization convergence, `exit_status`, the functional,
the energy and the `output` elements that were not read, such as
`band_structure`. A DOCTYPE or entity declaration refuses the file.

**pp.x cube files.** With `output_format = 6`, pp.x writes a Gaussian cube
in bohr whose voxel vectors are the cell vectors over the FFT grid size, so
the last plane is not the first plane repeated. Import reads it with the
cube reader as a grid periodic on all three axes with `includes_endpoint`
false, so `voxel_vectors[a] × shape[a]` is lattice vector a (spec § 5.2), and
the structure's cell follows from it. Values are stored as written. For
`plot_num = 0` they are the charge density in e/bohr³, so the default kind
is `volume.density` and the report's `integral` (mean value times the cell
volume in bohr³) is the electron count. The cube does not record
`plot_num`: assert another scalar kind with `kind=` / `--kind`, for example
`volume.spin` for `plot_num = 6`. The valence charges in the atom lines are
counted in `nonzero_atom_charges_omitted`. Use `--to cube` for the reverse
direction.

**pp.x filplot files.** The intermediate file that pp.x writes as `filplot`
(INPUT_PP) holds the records of `plot_io` in `Modules/plot_io.f90`: a title,
the FFT dimensions `nr1x nr2x nr3x nr1 nr2 nr3` with `nat` and `ntyp`,
`ibrav` and `celldm(1..6)`, the three lattice vectors in alat for
`ibrav = 0`, `gcutm dual ecutwfc plot_num`, one line per species (index,
label, valence charge) and per atom (index, position in alat, species), and
the values, x fastest over the padded dimensions `nr1x` and `nr2x`. The
module docstring of `qvf/_espresso.py` gives the Fortran formats. `celldm(1)`
is in bohr. For `ibrav` other than 0 the cell is that Bravais lattice of
`celldm`, built as for pw.x input. The import writes the structure, labelled
with the title, and one grid of `nr1 × nr2 × nr3` points without the padding,
periodic on all three axes with `includes_endpoint` false, so
`voxel_vectors[a] × shape[a]` is lattice vector a, and declares the unit as
`grid.units.data`. The file has no version marker, so a header that does not
fit these records is refused, as is a value count other than
`nr1x × nr2x × nr3`. Values such as `1.25-120`, where Fortran drops the E
of a three-digit exponent, are read.

The kind and unit follow from `plot_num`. pp.x writes densities in
e/bohr³, kept as written, and potentials in Ry as the potential energy of an
electron. A potential that is electrostatic is stored as the electrostatic
potential in hartree/e, which is −V/2 for V in Ry (1 Ry = 1/2 hartree, and
an electron carries charge −e). Other potentials are stored as the
electron potential energy in hartree, V/2.

| `plot_num` | Field | Kind | Stored value | `units.data` |
|---|---|---|---|---|
| 0 | charge density | `volume.density` | as written | `e_per_bohr3` |
| 1 | V_bare + V_H + V_xc | `volume.generic` | V/2 | `hartree` |
| 2 | local ionic V_bare | `volume.generic` | V/2 | `hartree` |
| 6 | spin polarization ρ↑ − ρ↓ | `volume.spin` | as written | `e_per_bohr3` |
| 8 | ELF | `volume.elf` | as written | `dimensionless` |
| 9 | ρ minus superposed atomic densities | `volume.difference` | as written | `e_per_bohr3` |
| 11 | V_bare + V_H | `volume.potential` | −V/2 | `hartree_per_e` |
| 12 | sawtooth field potential | `volume.potential` | −V/2 | `hartree_per_e` |
| 17, 21 | all-electron (valence) density, PAW | `volume.density` | as written | `e_per_bohr3` |
| 19 | reduced density gradient | `volume.rdg` | as written | `dimensionless` |
| other | | `volume.generic` | as written | none |

The report gives `plot_num`, the kind, `factor` (the multiplier applied),
the unit, the FFT dimensions, `gcutm`, `dual`, `ecutwfc_ry`, the valence
charges that are not stored and, for a density, the `integral` in
electrons. V_bare is the local part of the pseudopotential, which is not a
Coulomb potential inside the cores, so the plot_num 11 potential is the
electrostatic potential only outside them.

ASE's `read_espresso_in` reads the same `ibrav = 0` inputs, and the export, to
the same cell and positions (to 10⁻¹⁰ relative once its CODATA 2006 bohr is
rescaled), and inputs written by ASE import to the same structure. ASE
supports no other `ibrav`. The tests check every Bravais index against its
conventional cell: the conventional vectors are integer combinations of the
imported vectors with the centring multiplicity as determinant, and the
volume is the conventional volume over that multiplicity. ASE's cube reader
reads pp.x-style cubes to the same cell and values.

ASE's `read_espresso_in` refuses `crystal_sg` positions, so the
space-group tests compare with `ase.spacegroup.crystal` instead: on the
same sites, space group and setting it gives the same atom count, cell and
positions modulo the lattice for every setting ASE tabulates (unique axis b
only). The CIF import of the same cell, sites and Hall symbol gives the same
atoms. With spglib installed, the Hall symbol of every pw.x setting (274 of
them) matches spglib's symmetry database, and spglib finds the space group
back from the expanded atoms of three general sites. The filplot fixtures
are written by `scripts/gen_espresso_fixtures.py` (standard library only,
`--check` for freshness) together with the pp.x cube of the same data, and
the filplot import matches the espresso-cube import of that cube in cell,
atoms, grid and values (times the factor of the table, to the cube's five
significant digits).

## FHI-aims geometry.in structures (toolkit 0.7.0)

```bash
qvf convert geometry.in --from aims --to qvf -o cell.qvf
qvf convert cell.qvf --from qvf --to aims -o geometry.in.out
```

Import reads one FHI-aims `geometry.in` in Å. Three `lattice_vector` lines
make a `structure` periodic on all three axes. With none it is a molecule.
One or two lattice vectors, or linearly dependent ones, are refused. `atom`
lines are Cartesian, `atom_frac` lines fractional (they need the lattice),
and the two may be mixed. Elements come from the species names under the
pw.x label rule, so `N_tight` is N. An atom with `constrain_relaxation
.true.`, or with `x`, `y` and `z` constrained, goes into the root
`constraints.frozen_atoms`. An atom constrained on only some axes is counted
in `partially_fixed_atoms_omitted`. Per-atom `initial_moment`,
`initial_charge` and `velocity` lines, `empty` sites (basis functions
without a nucleus), and symmetry, Hessian, field and multipole keywords are
counted in `keywords_omitted` and not stored. Any other keyword, including
`pseudocore`, refuses the import. `#` starts a comment.

Export writes one structure periodic on all three axes, or a molecule, as
the section label in a comment, `lattice_vector` rows and Cartesian `atom`
lines in Å with 15 decimals in archive order, species named by element.
Frozen atoms get `constrain_relaxation .true.`. A structure periodic on only
some axes is refused, because FHI-aims takes no or three lattice vectors.
ASE's FHI-aims reader reads the same inputs and the export to the same cell,
positions and fixed atoms (to 10⁻¹⁰ relative), and files ASE writes, with
Cartesian or fractional atoms, import to the same structure.

<a id="molecular-molden-orbitals-unreleased"></a>

## Molecular Molden orbitals (toolkit 0.7.0)

```sh
qvf convert orbitals.molden --from molden --to qvf --spin restricted -o orbitals.qvf
qvf convert orbitals.qvf --from qvf --to molden --section wavefunction -o orbitals-export.molden
```

This subset follows the [Molden format description](https://www.theochem.ru.nl/molden/molden_format.html)
for molecular geometry, atom-centered Gaussian contractions and real orbitals.
It supports `s`, `p`, combined `sp`, `d`, `f` and `g` shells, each spherical
or Cartesian. The default is Cartesian; `[5D]` and `[5D7F]` make d and f
spherical, `[5D10F]` makes d spherical and keeps f Cartesian, `[7F]` makes f
spherical, and `[9G]` / `[15G]` make g spherical or Cartesian (toolkit 0.7.0,
#41 for f and g). Conflicting flags are refused. Spherical components in
Molden order (m = 0, +1, −1, …, +l, −l) map to QVF's m = −l … +l without sign
changes. Cartesian components in Molden's `10F`/`15G` orders map to QVF's
lexicographic order, rescaled from Molden's unit-normalized components to
QVF's axial normalization (Appendix A.1).
Atoms need sequential indices and matching element/nuclear-charge values.
Coordinates require `AU` or `Angs`; basis exponents and orbital energies use
atomic units. Every orbital needs `Sym`, `Ene`, `Spin`, `Occup` and one real
coefficient for every AO. Sparse or repeated AO indices are refused.

Import requires `--spin restricted`, `restricted_open` or `unrestricted`.
An Alpha-only file cannot distinguish the first two; the caller must choose.
Unrestricted import requires both Alpha and Beta sets and occupations in
0–1; a single set uses 0–2. The resulting `structure` and `wavefunction.gto`
use existing QVF v1 members. Orbital kind is `custom`: Molden does not prove
that orbitals are canonical, localized or natural. No method, charge,
multiplicity, electron count or job is inferred.

The normalized-AO convention is checked independently with
[PySCF's Molden reader/writer](https://pyscf.org/_modules/pyscf/tools/molden.html).
Input contractions must have squared norm within `1e-5` of one; small text
rounding drift is normalized and the original norms are reported. Ordering
and Cartesian component scaling convert to QVF Appendix A. Export normalizes
contractions and compensates MO coefficients so orbital values are preserved;
it does not orthogonalize orbitals or claim a wavefunction is physically valid.
Export writes coordinates in bohr to avoid a second angstrom conversion.

ECP/core sections, ghosts, Slater functions, h and higher shells, complex or
spinor coefficients, periodic geometry, transition-weight occupations and
unknown sections are refused. Non-unit shell scale factors are refused, and
unnormalized input contractions are refused unless an explicit producer
dialect (below) accounts for them.
Export requires a basis for every atom, contiguous shells per atom and one
convention each for d, f and g, and writes the matching flags. PySCF-written
f and g files give the same orbital values at off-axis points after import
and after export. More than one wavefunction requires `--section`.

### Molden dialects (toolkit 0.7.0)

Programs that write Molden files deviate from the format description in
documented ways. Import never guesses the producer from orbital norms or the
title: name it with `dialect=` (Python) or `--molden-dialect` (CLI). The
default is `standard`. Each dialect maps the written values onto standard
Molden before the Appendix A conversion above, and the report records it.
The ORCA, Turbomole, CFOUR and Psi4 rules are the documented corrections in
[IOData](https://github.com/theochem/iodata) 1.0.1 (`iodata/formats/molden.py`).
In this table N_i is the Appendix A.1 primitive norm and Π is
(2l_x−1)!!·(2l_y−1)!!·(2l_z−1)!! for one Cartesian component.

| Dialect | Producers | Written values, mapped back on import |
|---|---|---|
| `standard` | Molden format description, PySCF `tools.molden`, Psi4 1.4 and later, Molpro, Multiwfn | Normalized contractions, unit-normalized AOs, Molden phases. Squared contraction norms must be within 1e-5 of one. |
| `renormalize` | Any producer with unnormalized contractions and standard AOs | Every contraction is rescaled to unit norm, as the Molden program does when it reads a file. Norms are reported. |
| `orca` | ORCA `orca_2mkl -molden` | Each contraction coefficient is multiplied by the norm of the Cartesian primitive (0,0,0), (1,0,0), (1,1,0), (1,1,1) or (2,1,1) for s, p, d, f, g. The spherical f and g components m = ±3 and g components m = ±4 have the opposite sign. Cartesian d, f and g shells are refused. |
| `turbomole` | Turbomole `tm2molden` | Cartesian d, f and g contraction coefficients are divided by √3, √15 and √105. |
| `cfour` | CFOUR up to 2.1 | Cartesian d, f and g MO coefficients are multiplied by 1/√Π. |
| `psi4-1.3` | Psi4 up to 1.3.2 | Cartesian d, f and g MO coefficients are multiplied by √((2l−1)!!/Π), so they refer to axially normalized AOs. |
| `xtb` | xTB `printmold` (used by `qvf export-xtb`) | Contraction coefficients include N_i, and odd-l MO coefficients have the opposite sign (xTB evaluates R_atom − r). |

After the mapping, the squared contraction norm check applies to every
dialect except `renormalize`, so a wrong dialect choice is refused when the
norms disagree. A refusal names the contraction and its norm, and suggests
`orca` when the title names ORCA. Psi4 1.0 and earlier, which multiplied
primitive norms into the contraction coefficients, has no dialect.

These text forms are accepted in every dialect:

| Item | Accepted forms |
|---|---|
| Header | `[Molden Format]` in any letter case, followed by optional `[Title]` text |
| Units | `[Atoms] AU`, `Angs`, `(AU)` or `(Angs)` in any letter case |
| Atom labels | An element symbol in any case, optionally followed by a tag such as `O1` or `HE12` (Molpro style). The atomic number must match the element |
| Angular flags | `[5D]`, `[5D7F]`, `[5D10F]`, `[7F]`, `[9G]`, and `[6D]`, `[10F]`, `[15G]`, alone or combined, before or after `[GTO]`, one per line, in any letter case. Absent flags mean Cartesian |
| `[GTO]` | Atom lines `n 0` or `n`, with or without blank lines between atoms and at the end, shell scale `1.00`, `1.0` or absent |
| Numbers | Fortran exponents with `D` or `d`, as in `0.2000D+01`, everywhere |
| `[MO]` | `Sym=`, `Ene=`, `Spin=` and `Occup=` in any order and letter case, each once per orbital. `Sym` labels are kept as written (`1a1`, `1.1`, `a'`). Occupations may be fractional |

These inputs are refused with a message saying what QVF cannot represent:

- negative occupations (for example natural-orbital occupations from a
  correlated calculation) and occupations above 2 (restricted) or 1
  (unrestricted), with no clipping,
- nuclear charges that differ from the element (ECP effective cores, ghosts,
  point charges),
- `[core]` and `[Pseudo]` sections, whose ECP parameters are not in the file,
- missing `Sym`, `Ene`, `Spin` or `Occup` keys and sparse coefficient lists,
- h and higher shells, Slater functions and unknown sections.

Import reports omitted comments/title text. Export reports its selected spin,
contraction norms, omitted sections/members and generated `A` symmetry labels
when labels were absent. It retains geometry, basis, real coefficients,
energies, occupations and labels; QVF identities, bonds, method metadata,
jobs and overlap/density matrices are not retained. Supply the reported spin
on reimport and keep the original archive.

## Gaussian formatted checkpoint files (toolkit 0.7.0)

```sh
qvf convert water.fchk --from fchk --to qvf -o water.qvf
qvf convert water.qvf --from qvf --to fchk --section wf -o water-export.fchk
```

```python
from qvf.convert import import_fchk, export_fchk

report = import_fchk("water.fchk", "water.qvf")
report = export_fchk("water.qvf", "water-export.fchk")
```

The file layout follows Gaussian's
[formchk documentation](https://gaussian.com/formchk/): a title line, a
line with the job type, method and basis name, then named fields. A field
header gives the name, the type `I` (integer) or `R` (real) and either one
value or `N=` and a count, followed by the values. Text (`C`, `H`) and
logical (`L`) fields are skipped and listed in the report. Reals may use `D`
exponents and the Fortran form without `E` for a three digit exponent.

**Repeated labels.** Gaussian 16 writes some labels more than once: a
checkpoint has `Force Field` once with the atom data and once with the ONIOM
layer data. The formchk documentation does not say which occurrence counts,
so the import keeps the first one and lists the label in `repeated_fields`
of the report. A repeated label that the import does not read never refuses
the file, whatever the later occurrence holds. A label that the import reads
(the table below and the counts it checks) may repeat only with the same
type and values; with different content the file is refused and the error
names the label.

| fchk field | QVF |
|---|---|
| `Atomic numbers`, `Current cartesian coordinates` (bohr) | `structure` atoms, positions in Å |
| `Charge`, `Multiplicity`, `Number of electrons` | root `provenance` `charge`, `multiplicity`, `n_electrons`, and `basis.n_electrons` |
| `Shell types`, `Number of primitives per shell`, `Shell to atom map`, `Primitive exponents`, `Contraction coefficients`, `P(S=P) Contraction coefficients` | `wavefunction.gto` `basis` |
| `Alpha MO coefficients`, `Alpha Orbital Energies` and the Beta pair | `mo_coefficients`, or `mo_coefficients_alpha` and `mo_coefficients_beta`, and the `mo_metadata` energies |
| `Total SCF Density`, `Spin SCF Density` | `density_matrix`, or `density_matrix_alpha` and `density_matrix_beta` |
| `Total Energy` | root `energies.total`, with the method of the second line in lowercase |
| `Mulliken Charges` | an `atom_properties` section with `mulliken_charge` |
| basis name of the second line | `provenance.basis` |

**Shells.** Shell type 0 is s, 1 is p, `-1` is SP, a positive type l ≥ 2 is
a Cartesian shell and a negative type `-l` a pure (spherical) one, up to
l = 7. An SP shell becomes an s and a p shell on the same exponents. The
`Pure/Cartesian d shells` and `Pure/Cartesian f shells` flags (0 pure,
1 Cartesian, the f flag for f and higher) must agree with the signs. The AO
order within a shell maps onto Appendix A.2:

| Shell | Gaussian order | QVF order |
|---|---|---|
| p | x, y, z | y, z, x when the file has pure shells (s and p then carry `pure: true`), else x, y, z |
| pure, l ≥ 2 | m = 0, +1, −1, +2, −2, …, +l, −l | m = −l, …, +l |
| Cartesian d | xx, yy, zz, xy, xz, yz | xx, xy, xz, yy, yz, zz |
| Cartesian f | xxx, yyy, zzz, xyy, xxy, xxz, xzz, yzz, yyz, xyz | xxx, xxy, xxz, xyy, xyz, xzz, yyy, yyz, yzz, zzz |
| Cartesian g and higher | the reverse of the QVF order: zzzz, yzzz, yyzz, …, xxxx | xxxx, xxxy, …, zzzz |

**Normalization.** Every Gaussian basis function is normalized.
Contraction coefficients refer to normalized primitives, and a squared
contraction norm must be within 1e-5 of one: an unnormalized contraction is
ambiguous and refused. Text rounding drift is normalized away and the norms
are reported. Each Cartesian component is normalized on its own, so the
Gaussian d_xy is √3 times the QVF d_xy of Appendix A.1, f_xyy is √5 and
f_xyz √15 times the QVF function. MO coefficients and density matrices are
divided by these factors. Pure functions are the real solid harmonics of
Schlegel and Frisch, *Int. J. Quantum Chem.* **54**, 83 (1995), the
convention of Appendix A.2, so no signs change. These conventions are the
ones [IOData](https://github.com/theochem/iodata) 1.0.1 documents for fchk
(`iodata/formats/fchk.py`, `CONVENTIONS`, with L2 normalized primitives).
No IOData, cclib or Gaussian code is used.

**Spin and occupations.** fchk stores no occupations. A file with
`Beta MO coefficients` is `unrestricted`. Otherwise equal alpha and beta
electron counts give `restricted`, and unequal counts `restricted_open`
(ROHF). Occupations follow the file's orbital order: the first
`Number of beta electrons` orbitals hold two electrons in a single set, the
next ones up to `Number of alpha electrons` one. When the file has a
`Total SCF Density`, the import checks that these occupations reproduce it
within 1e-5 of its largest element and refuses the file otherwise (an SCF
that did not occupy the lowest orbitals). The report gives the deviation.
Orbital kind is `custom`: the file does not say whether its orbitals are
canonical. A `Spin SCF Density` of a single set has no QVF member, and an
unrestricted `Total SCF Density` without the spin density cannot be split:
both are reported as omitted.

**Overlap.** The import computes the AO overlap from the basis (Obara and
Saika recursion, standard library only) and writes the `overlap` member, so
the validator checks its diagonal against Appendix A.1 (`E_NORMALIZATION`).
`import_fchk(..., overlap=False)` skips it for a very large basis: the
pure Python cost grows with the square of the number of shells.

**Refused on import.** Effective core potentials (`Nuclear charges` below the
atomic numbers, or `ECP-` fields), ghost and dummy atoms, shells away from
their atom, l > 7, and counts, charge, multiplicity or electrons that
disagree. The ECP refusal says so: the `ECP-` arrays are not converted to
`basis.ecp`, and valence orbitals without it would be evaluated wrongly. For
such a calculation, write the orbitals or the density as cube files
(Gaussian's `cubegen`) and convert those with `--from cube`, or open the
checkpoint in a program with its own fchk reader, such as vibe-viewer. Other
numeric fields (gradients, Hessians, post SCF densities, an
`SCF Energy` that differs from `Total Energy`), the title and the job type
are listed in the report and not imported.

**Export** writes one molecular `wavefunction.gto` section with real
`restricted`, `restricted_open` or `unrestricted` orbitals and no ECP.
Because fchk has no occupations, the occupations must be integral and in
aufbau order in the row order (2, then 1, then 0 for a single set, 1 then 0
per spin channel), and both channels need the same number of orbitals.
Charge and multiplicity are derived from them and checked against
`provenance` and `basis.n_electrons`. Shells are grouped by atom (stable
order), as Gaussian writes them and as cclib expects. Each shell type carries
its own `pure` flag, with one convention for d shells and one for f and
higher. Contractions are written normalized and the MO coefficients
compensate, so orbital values are preserved. The SCF densities come from the
archive's density members or, without them, from the orbitals and
occupations (`density_source` in the report). A `restricted_open` spin
density is built from the singly occupied orbitals. `Total Energy` comes from
root `energies.total`, `SCF Energy` from `provenance.scf_energy` and
`Mulliken Charges` from a single `atom_properties` section with
`mulliken_charge` for the structure. Array values use Gaussian's E16.8 fields
(9 significant digits), scalars keep full precision. The second line names
the method and basis from `energies` or `provenance`, or `unknown`. Symmetry
labels, orbital kind, the overlap, identities, bonds and jobs are not
retained, and the report lists the omitted sections and members.

**Independent checks.** Gaussian was not run, and no file written by
Gaussian is used. `python/tests/fixtures/gaussian/MoOCl4-ecp.fchk` is
written for qvf by `generate_ecp.py` beside it from a PySCF calculation with
ECPs, with the fields in Gaussian 16's order and `Force Field` twice as
Gaussian 16 writes it (its README says how and what differs from a Gaussian
file); it tests the repeated label and the ECP refusal. The orbital conventions are tested on synthetic
and PySCF-exported files only. `python/tests/fchk_fixtures/generate.py` writes synthetic files
from the documented layout without the converter: RHF with SP and pure d, f
and g shells, UHF with Cartesian d, f and g shells, and ROHF with pure d and
Cartesian f (`5D 10F`). The tests compare orbital values at random points
with a direct evaluation of Gaussian's documented AOs, and the MO overlap
C S Cᵀ with IOData's own reading and overlap of the same file. PySCF 2.14.0
RHF, UHF and ROHF calculations, spherical and Cartesian up to g shells, are
exported and read back by cclib 1.8.1 (s to f shells, cclib's limit), by
IOData 1.0.1 (orthonormal orbitals in its overlap) and by the importer,
whose orbitals match PySCF's AO evaluation and satisfy C S Cᵀ = 1 with the
archive overlap, which agrees with PySCF's. Every archive validates with no
findings. Remaining: ECPs, natural orbitals and post SCF densities.

## VASP results: LOCPOT, ELFCAR, OUTCAR and vasprun.xml

```bash
qvf convert LOCPOT --from vasp-locpot --to qvf -o locpot.qvf
qvf convert ELFCAR --from vasp-elfcar --to qvf -o elf.qvf
qvf convert OUTCAR --from vasp-outcar --to qvf -o run.qvf
qvf convert vasprun.xml --from vasprun --to qvf -o run.qvf --embed-source
```

These four importers have no export. They are written from the VASP wiki
(pages LOCPOT, ELFCAR, CHGCAR, ISIF, Vasprun.xml and
Phonons_from_finite_differences) and from the labels the files carry. The
test fixtures are hand-written, not VASP output. The OUTCAR and vasprun.xml
importers were compared with ASE 3.30.0 on about 1700 files of real VASP 6
calculations: energies, forces, cells, positions and stresses agree. LOCPOT,
ELFCAR and the vibrational modes were not checked against real output. Every report has a
`source` entry with the base name, size and SHA-256 of the file, and names
what was not converted.

**LOCPOT and ELFCAR.** Both have the CHGCAR layout, and their POSCAR head
becomes the periodic `structure` under the POSCAR rules, including
`species=` / `--species`. Unlike CHGCAR, the values are **not** multiplied
by the cell volume, so they are stored exactly as written, x fastest
reordered to the QVF order, on a periodic grid without the endpoint.

| File | Grids | Stored as | Unit (`grid.units.data`) |
|---|---|---|---|
| LOCPOT | 1 | `volume.generic` `potential` | `ev` |
| LOCPOT, ISPIN = 2 | 2: spin up, spin down | `volume.generic` `potential_up`, `potential_down` | `ev` |
| LOCPOT, noncollinear | 4: scalar, then three field components | `volume.generic` `potential` (first grid); the others are counted in `grids_omitted` | `ev` |
| ELFCAR | 1 | `volume.elf` `elf` | `dimensionless` |
| ELFCAR, ISPIN = 2 | 2: ELF-up, ELF-down | `volume.elf` `elf_up`, `elf_down` | `dimensionless` |

A LOCPOT is not stored as `volume.potential`: that kind is the electrostatic
potential in hartree/e, and the file says neither which contributions it
holds (LVTOT, LVHAR, WRT_POTENTIAL) nor its sign convention. Neither file
states the VASP version, so `provenance.software` names VASP without one.
Other grid counts refuse the import. The report gives the minimum, maximum
and mean of each stored grid.

**OUTCAR.** Import reads the blocks whose headings state their content:

| OUTCAR | QVF | Conversion |
|---|---|---|
| `VRHFIN =El:` lines and `ions per type`; without the POTCAR text, the `POTCAR:  PAW_PBE El ...` lines | element of each atom | — |
| `direct lattice vectors`, last block before a position table | `structure.lattice_vectors`, `trajectory.lattice` | Å |
| `POSITION ... TOTAL-FORCE (eV/Angst)` | positions; `forces.gradient`, `trajectory.gradient` | Å; −F in hartree/bohr |
| `FORCE on cell =-STRESS`, the `in kB` line (`XX YY ZZ XY YZ ZX`) | `forces.stress` of the last step | −σ in hartree/bohr³ (1 kB = 10⁸ Pa) |
| `free  energy   TOTEN` of each ionic step | root `energies.total`, `trajectory` energies | eV to hartree |
| last `E-fermi` | `provenance.fermi_energy` | eV |
| first line `vasp.<version>` | `provenance.software` | — |
| `Eigenvectors and eigenvalues of the dynamical matrix` | `vibrations` | cm⁻¹; `f/i` modes negative |

VASP prints the stress as the negative strain derivative of the energy,
positive for a compressed cell (wiki, ISIF); QVF stores (1/V) ∂E/∂ε, so the
sign flips and the QVF pressure −tr σ/3 equals VASP's `external pressure`.
An ionic step is a position table followed by its free energy. The last
complete step is the `structure` with the root energy and the `forces`
section; two or more steps also become a `trajectory` (without a `kind`:
the OUTCAR blocks read here do not say whether the run was a relaxation or
molecular dynamics). A position table without a following free energy is an
interrupted step and is dropped (`incomplete_last_step_omitted`). The mode
eigenvectors are stored as printed, with the positions of the block as the
reference geometry. `displacement_convention` is not written: the wiki calls
them normalized Cartesian eigenvectors without stating the mass weighting.

Not converted: the energy without entropy and energy(σ→0), electronic steps,
per-step stress (the trajectory has no member for it), band energies and
occupations, magnetization and charges, Selective dynamics (not in the
file), the block `Eigenvectors after division by SQRT(mass)`, Born charges,
dielectric, elastic and piezoelectric tensors. Blocks of this list that the
file contains are named in `blocks_not_converted`.

**vasprun.xml.** Import reads the elements by name:

| vasprun.xml | QVF | Conversion |
|---|---|---|
| `generator` `version` | `provenance.software` | — |
| `atominfo` atoms | element of each atom | — |
| each `calculation`: `structure` basis and fractional positions | `structure` (last step), `trajectory` | Å |
| `varray` `forces` | `forces.gradient`, `trajectory.gradient` | −F in hartree/bohr |
| `varray` `stress` (kB) | `forces.stress` of the last step | −σ in hartree/bohr³ |
| `energy` `e_fr_energy` | root `energies.total`, `trajectory` energies | eV to hartree |
| `initialpos` `selective`, all three `F` | `constraints.frozen_atoms` | — |
| IBRION 0; 1, 2 or 3 | `trajectory` kind `md` (with POTIM as `timestep_fs`); `optimization` | — |
| `eigenvalues` (fields `eigene`, `occ`) and `kpointlist` | `bands`: `eigenvalues` `[n_spin, n_k, n_bands]`, `kpath.kpoints` | eV, absolute |
| `occ` | `bands.occupations` | electrons per state, see below |
| `dos` `efermi` | `kpath.fermi`, `fermi_energy_ev`, `provenance.fermi_energy` | eV |
| `dos` `total` (fields `energy`, `total`, `integrated`) | `dos.total` | energies minus E_F; states/eV |
| `dos` `partial` | `dos.projected`, one channel per ion and field | energies minus E_F; states/eV |

The free energy `e_fr_energy` is the root energy; `e_wo_entrp` and
`e_0_energy` are in the report (`energies_ev`) only. With an external pressure
(`PSTRESS`), VASP writes the enthalpy as `e_fr_energy`: the importer subtracts
PSTRESS times the volume of each step and reports `pstress_kb`; `energies_ev`
keeps the numbers of the file. The two halves of a stress tensor differ by
numerical noise, up to 0.64 kB in the runs tried. The symmetric part is stored
and the largest difference reported (`stress_asymmetry_kb`); a tensor whose
halves differ by more than 1 kB plus 1 % of its largest element is refused. The eigenvalues are
those of the k-points of the calculation, in file order, so the `bands`
section is a path only when the calculation sampled one; `kpointlist` is
taken as fractional reciprocal coordinates. The wiki does not state the
scale of `occ`, so the importer checks it: with the k-point weights w,
Σ w·occ equal to NELECT/2 for one non-spinor spin channel means that a
filled state is written as 1, and the occupations are doubled to the QVF
convention of 0 to 2; equal to NELECT they are stored as written. When the
sum matches neither, or NELECT or the weights are missing, no occupations
are stored. The report gives `occupation_sum` and `occupation_factor`.
LNONCOLLINEAR sets `kpath.spinor`. Partial-DOS fields `s`, `p`, `d`, `f`,
`py`, `pz`, `px`, `dxy`, `dyz`, `dz2`, `dxz` and `x2-y2` set the channel's
`l` and `m` (spec Appendix A.2); any other field keeps its label only.
A noncollinear run has four spin sets: the density of states and its x, y and
z magnetization. The first is stored, for the total and the partial DOS; the
report gives the largest value left out (`dos_magnetization_omitted_max`). A
partial DOS whose spin sets otherwise differ in number from the total DOS is
not stored (`projected_dos_omitted`).

Not converted: k-point weights (no field in `bands`), the integrated DOS,
electronic steps, the dynamical matrix (`dynmat`: the wiki documents
neither its units nor its sign; use the OUTCAR), projected eigenvalues,
dielectric data, magnetization, INCAR and POTCAR details, and a `finalpos`
that differs from the last ionic step (`finalpos_differs_from_last_step`).
`elements_not_converted` names the elements of the file that were not read.
A last `calculation` without an energy is dropped as interrupted.

**The source file.** The archive names the source program and version in
`provenance.software`. The released format has no field for the hash of a
source file that is not in the archive, so the SHA-256 is in the report.
`embed_source=True` / `--embed-source` (OUTCAR, vasprun.xml and the CP2K
output) stores the file verbatim as the `log` member of a `run.record`
section with `program`, `program_version` and its base name in the `files`
index; the member's `sha256` in the manifest is then the hash of the source
file. Output files can name machines and directories: read the sharing
guidance of spec § 5.8 before passing such an archive on.

## CP2K results: cube files, XYZ trajectories and the output (Unreleased)

```bash
qvf convert run-ELECTRON_DENSITY-1_0.cube --from cp2k-cube --to qvf -o density.qvf --kind volume.density
qvf convert run-pos-1.xyz --from cp2k-xyz --to qvf -o trajectory.qvf
qvf convert run-pos-1.xyz --from cp2k-xyz --to qvf -o npt.qvf --log run.out \
    --cell run-1.cell --cell-from cp2k-cell --energies run-1.ener \
    --forces run-frc-1.xyz --velocities run-vel-1.xyz
qvf convert run-pos-1.dcd --from cp2k-dcd --to qvf -o md.qvf --structure run.inp \
    --structure-from cp2k-inp --log run.out
qvf convert run.out --from cp2k-out --to qvf -o run.qvf
qvf convert run.bs --from cp2k-bs --to qvf -o bands.qvf --structure run.out --structure-from cp2k-out
qvf convert run.inp --from cp2k-inp --to qvf -o structure.qvf
qvf convert run-RESTART.wfn --from cp2k-wfn --to qvf -o orbitals.qvf --input-file run.inp \
    --basis-file BASIS_MOLOPT
```

Import only, written from the CP2K manual (print keys E_DENSITY_CUBE,
V_HARTREE_CUBE, ELF_CUBE, MOTION/PRINT/TRAJECTORY, FORCE_EVAL/PRINT/FORCES)
and documentation. The importers are tested on hand-written files and on
real output of CP2K 2024.1: a single-point log at `PRINT_LEVEL MEDIUM`, an
optimization and an MD trajectory, and a density cube written with a stride
(`python/tests/fixtures/cp2k/cp2k-2024.1`), and on real output of CP2K
2026.2: single points with stress and populations (restricted and
unrestricted), a vibrational analysis, band structures, an MD run with its
energy file, an optimization with its restart file, a variable-cell run in
XMOL, DCD and aligned DCD format, IR and Raman intensities, wavefunction
restart files, and two silicon cells that fix the sign of the printed stress
(`python/tests/fixtures/cp2k/cp2k-2026.2`). The same inputs were also run
with CP2K 2024.1 and at `PRINT_LEVEL` LOW, MEDIUM, HIGH and DEBUG (2026.2) or
LOW, MEDIUM and HIGH (2024.1), and convert alike. Other versions are not
covered, and the layout of the output log is not specified by the
manual: check a conversion against the numbers in its files. A log written
at `PRINT_LEVEL LOW` prints no coordinates; it needs a geometry source
(`--structure run.inp --structure-from cp2k-inp`), or convert the run's
`*-pos-1.xyz` trajectory with the log as `--log`.

**Cube.** A CP2K cube samples the whole cell without a repeated end plane,
also when written with STRIDE, so the cell is each voxel vector times its
point count. The import is the scalar cube import with that cell kept: the
structure and the grid are periodic on all three axes and
`includes_endpoint` is false. The file does not state the periodicity, so
`periodic=False` / `--periodic false false false` stores a finite box and
no cell instead. Values are stored as written under the `kind` the caller
asserts (default `volume.generic`); CP2K writes atomic units, so an
E_DENSITY_CUBE is e/bohr³ for `volume.density`. `volume.potential` is
refused: the manual states that a V_HARTREE_CUBE has the opposite sign of
the physical potential, and the importer changes no values. The report
gives the two title lines, the cell and the grid integral (the electron
count of a density).

**XYZ trajectory.** `*-pos-1.xyz` in the default XMOL format: each frame is
an atom count, a comment line `i = N, E = energy` or
`i = N, time = t, E = energy`, and one `element x y z` line per atom. Any
other comment line, a further column or a frame with different atoms
refuses the import. Positions are taken as Å (the default UNIT of the print
key; the file does not state it), E as hartree and the time as fs.

| File | QVF |
|---|---|
| frames | `trajectory.coords` (Å); the last frame is the `structure` |
| `E` | `trajectory` energies and the root `energies.total` of the last frame, hartree |
| `time` | `trajectory.times` (fs) and kind `md` |

The file has no cell, so without further files the frames are non-periodic
(`cell_omitted`). The run's other files add what they hold:

| Option | File | Adds |
|---|---|---|
| `--cell`, `--cell-from cp2k-cell` | `<project>-1.cell` (MOTION/PRINT/CELL) | each frame's own cell, by step (`trajectory.lattice`) |
| `--cell`, `--cell-from cp2k-out` or `cp2k-inp` | log, input or restart file | one fixed cell; refused for CELL_OPT and NPT runs, whose cell changes |
| `--log` | output log | below |
| `--energies` | `<project>-1.ener` (MD) | `temperatures` (K), after each frame's time and potential energy are checked |
| `--forces` | `<project>-frc-1.xyz` | `gradient` of every frame (−F; file in hartree/bohr) |
| `--velocities` | `<project>-vel-1.xyz` | `velocities` (Å/fs; file in bohr per atomic time unit) |

Each step may occur only once in the cell file. For a timed trajectory the
cell and energy times must match the trajectory within 0.0006 fs. This
allows three-decimal times rounded at a half step of the last digit, even
when DCD times are computed from the binary time step. The printed volume must agree
with the absolute determinant of the three cell vectors to a relative
tolerance of 1e-8. Extra cell steps are allowed.

A cell file states no periodicity: it is taken from the log, else as
periodic on all three axes. **The log** (`--log`) of the same run gives the
CP2K version; the kind (`optimization` or `md`), ensemble and time step; the
fixed cell of a GEO_OPT, NVE or NVT run; the temperatures when there is no
energy file; and, for an optimization, the convergence values of each step as
`x_cp2k_optimization` in the trajectory metadata: `steps`, `max_step` and
`rms_step` (bohr), `max_gradient` and `rms_gradient` (hartree/bohr),
`pressure_bar` for a cell optimization, their `_limit`s and `completed`. Both
layouts are read, `OPT| Maximum gradient` (CP2K 2025 on) and
` Max. gradient =` (to 2024). Each frame is matched to the energy evaluation
that printed its total energy (10⁻⁹ hartree, in file order; a line search
evaluates more geometries than the trajectory keeps). Forces printed at every
step then become the trajectory's gradient, and the populations of the last
frame `atom_properties`. When a frame has no match, `log_frames_unmatched`
says so and none of that is stored. Kinetic and conserved energies are not
stored. Step numbers are in the report only.

**DCD trajectory.** `cp2k-dcd` reads FORMAT DCD and DCD_ALIGNED_CELL: single
precision positions (Å) and per frame a, b, c, α, β, γ. The file names no
elements, so `--structure` (usually the input) is required and also gives the
periodicity. It has no energies; `--log` or `--energies` add them, and the
options above apply. A right-angled cell lies along the axes. For another
cell the file does not state its orientation: positions of FORMAT DCD are in
the run's own axes, so the cell comes from the structure when it is constant
and from `--cell run-1.cell --cell-from cp2k-cell` when it changes, after the
lengths and angles are compared. `--aligned-cell` declares FORMAT
DCD_ALIGNED_CELL, which rotates every frame to a along x and b in the xy
plane; the log's forces are not rotated and are left out. The file does not
say which of the two formats it has.

**Output log.** The importer reads these lines and nothing else:

| Log | QVF | Unit |
|---|---|---|
| `CP2K\| version string` | `provenance.software` | — |
| first `CELL\| Vector a/b/c [angstrom]` with `CELL\| Periodicity` | `structure.lattice_vectors`, `pbc` | Å |
| first `ATOMIC COORDINATES IN angstrom` table | `structure` atoms | Å |
| last `ENERGY\| Total FORCE_EVAL ( … ) energy` in `(a.u.)`, `[a.u.]` or `[hartree]` | root `energies.total` | hartree |
| last `ATOMIC FORCES in [a.u.]` table, or `FORCES\| Atomic forces [hartree/bohr]` (CP2K 2026) | `forces.gradient` | −F, hartree/bohr |
| last `STRESS\| Analytical` or `Numerical stress tensor [unit]` (bar, kbar, GPa, MPa, Pa, atm) | `forces.stress`, negated | hartree/bohr³ |
| last `Mulliken Population Analysis` table: net charge, and the spin moment of an unrestricted run | `atom_properties.mulliken_charge`, `spin_population` | e |
| last `Hirshfeld Charges` table: net charge | `atom_properties.hirshfeld_charge` | e |
| `Dipole moment [Debye]` of a non-periodic run | root `dipole_moment` | D |
| `VIB\|` normal modes of a VIBRATIONAL_ANALYSIS (below) | `vibrations` | cm⁻¹, amu, mdyn/Å |

The energy, forces, stress, charges and dipole are stored only for
`GLOBAL| Run type` ENERGY or ENERGY_FORCE with no `SCF run NOT converged`
line. **Stress sign.** CP2K prints the pressure-sign tensor: positive when
the cell is compressed. Two-atom silicon at a = 5.20 Å prints a ⅓ trace of
+2.1 × 10⁵ bar and at 5.80 Å −1.0 × 10⁵ bar (CP2K 2026.2, fixtures
`si-compressed` and `si-expanded`). QVF stores the stress σ, its negative;
it is written with the forces and only for a cell periodic on all three
axes, as for VASP. **Populations.** Restricted tables give a population and a
net charge, unrestricted ones the two spin populations, the net charge and
the spin moment; the Mulliken spin moment is the `spin_population` (the
Hirshfeld one is in the file only). **Dipole.** In a periodic cell the dipole
depends on the origin, so it is reported (`dipole_omitted_periodic`) and not
stored. **Vibrations.** For RUN_TYPE VIBRATIONAL_ANALYSIS the `NORMAL MODES -
CARTESIAN DISPLACEMENTS` block gives the frequencies (cm⁻¹, an imaginary mode
negative), the reduced masses (`Red.Masses (a.u.)`, amu) and the force
constants (`Frc consts (a.u.)`, hartree/bohr², stored in mdyn/Å: a water
bend of 1585 cm⁻¹ and 1.083 amu prints 0.1030, which is 4π²c²ν̃²μ = 1.603
mdyn/Å). The displacements are stored as the log prints them, to two
decimals and with no declared convention; `MOLDEN_VIB` writes the same modes
with six decimals. They belong to the input geometry, which is the
structure, and the energy is that of `Minimum Structure - Energy and Forces`.
IR intensities (`IR int (KM/Mole)`) and Raman activities (`Raman
(A^4/amu)`) are stored as `ir_intensities` and `raman_activities`. Their units
were checked on CP2K 2026.2: water's IR values (70.3, 19.5, 96.6 km/mol)
follow from the finite-difference dipoles in the same log with 42.2561 km/mol
per (D/Å)²/amu, and H₂'s Raman activity from its polarizabilities as
45a′² + 7γ′². In a periodic cell the IR values need the Berry-phase dipole
(`&MOMENTS` `PERIODIC T`): with `PERIODIC F` an atom near the cell boundary
makes the dipole jump and the intensity meaningless, which the log does not
reveal, so the report marks them (`intensities_of_a_periodic_cell`). A value
too large for the format prints as asterisks and leaves that list out;
depolarization ratios are not stored (`mode_values_not_stored`). For an optimization or
molecular dynamics the log does not print the geometry its energies belong
to, so only the input geometry is stored (`results_omitted_run_type`);
convert the trajectory with this log as `--log` for the steps. A cell without a
`CELL| Periodicity` line is reported (`cell_angstrom`) but not stored, and
the structure is then non-periodic. A total energy in another unit, or
coordinates not in Å, refuse the import.

Not converted: Löwdin populations (`blocks_not_converted`) and SCF details.
Extended-XYZ trajectories are not read by `cp2k-xyz`; they import with
`--from extxyz`.

**Band structure.** `cp2k-bs` reads the file of
FORCE_EVAL/DFT/PRINT/BAND_STRUCTURE: per k-point set a `# Set N: S special
points, K k-points, B bands` line, the special points with their labels, and
per point and spin a `# Point i Spin s: kx ky kz weight` line followed by one
`band energy[eV] occupation` row per band. All sets form one `bands` path in
file order: k-points as fractional reciprocal-lattice coordinates, a point
that equals a special point carries its label, consecutive special points
bound the `segments`, and each set after the first starts a new segment (a
jump). Energies (eV) and occupations are stored per spin; the weights are in
the file only. The file holds no geometry and no Fermi level: `structure` /
`--structure` with `--structure-from` (as for `cp2k-pdos`) adds the
structure, and a `cp2k-out` log also gives its last `Fermi energy:` line
(hartree) as `kpath.fermi`. Sets with different band counts or spins, a
missing heading and a point count other than the announced one refuse the
import.

**Wavefunction restart.** `cp2k-wfn` reads `<project>-RESTART.wfn`, the
binary file CP2K restarts its orbitals from (`write_mo_set_low` in CP2K's
`src/qs_mo_io.F`): the shells of each atom, and per spin the orbital
energies, occupations and coefficients over spherical functions in the order
atom, set, shell, m = −l…l, which is QVF's. It holds neither geometry nor
basis functions. `--input-file` names the run's input, or its `-1.restart`
file when the atoms moved; `--basis-file` the basis set library (repeat it for
several), by default the `BASIS_SET_FILE_NAME` of the input beside it or in
`$CP2K_DATA_DIR`. The library's shells must be those the file was written
with. The archive has `wavefunction.gto` with the contractions normalized;
for a periodic cell these are Γ-point orbitals over lattice-summed functions
(spec § 5.3). A potential named `…-qN` gives each atom's core count (`ecp`).
The coefficients agree with CP2K's own Molden export of the same runs to
2 × 10⁻⁶, up to the sign of each orbital. K-point (`.kp`) and RTP restart
files, ghost atoms and inline `&BASIS` sections are refused.

**Input and restart files.** `cp2k-inp` reads the geometry of a CP2K input or
of a `-1.restart` file, which has the same syntax: the `&COORD` and `&CELL`
of the first `&FORCE_EVAL` with a `&SUBSYS`. A `&COORD` row is a kind and x,
y, z; the kind's element is its `&KIND` `ELEMENT`, else the leading letters
of its name, as CP2K takes it. `SCALED` coordinates are fractional in the
cell and `UNIT` (angstrom, bohr, nm, pm) scales Cartesian ones. The cell is
`A`/`B`/`C` or `ABC` with `ALPHA_BETA_GAMMA` (a along x, b in the xy plane,
as CP2K builds it), each with an optional `[unit]` prefix, and `PERIODIC`
(default XYZ) sets the periodic axes. `&DFT` `CHARGE` and `MULTIPLICITY` go
to the provenance. Preprocessor directives (`@INCLUDE`, `@SET`, `$var`),
`COORD_FILE_NAME`, `CELL_FILE_NAME` and `MULTIPLE_UNIT_CELL` other than 1 1 1
are refused; the method, basis, velocities and other sections are not
stored.

## CP2K projected DOS: `.pdos` files (Unreleased)

```bash
qvf convert run-k1-1.pdos run-k2-1.pdos --from cp2k-pdos --to qvf -o pdos.qvf
qvf convert run-ALPHA_k1-1.pdos run-BETA_k1-1.pdos --from cp2k-pdos --to qvf -o pdos.qvf
qvf convert run-k1-1.pdos run-list1-1.pdos --from cp2k-pdos --to qvf -o pdos.qvf \
    --structure run-ELECTRON_DENSITY-1_0.cube --structure-from cp2k-cube --broadening 0.2
```

Import only (#41). The files are those of the print key
FORCE_EVAL/DFT/PRINT/PDOS of the
[CP2K 2024.1 manual](https://manual.cp2k.org/cp2k-2024_1-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/PDOS.html):
one file per atomic kind, further virtual states with `NLUMO`, one column
per angular-momentum component instead of one per shell with `COMPONENTS`,
and one more file per `&LDOS` section, whose `LIST` selects atoms. In
CP2K 2026.2 the section is
[FORCE_EVAL/DFT/PRINT/DOS/PDOS](https://manual.cp2k.org/cp2k-2026_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/DOS/PDOS.html).

Two versions are covered, each on real files:

| CP2K | Tested on | Fixtures |
|---|---|---|
| 2024.1 | a closed-shell Γ-point run with and without `COMPONENTS`, an `&LDOS` list, a spin-polarised molecule | `python/tests/fixtures/cp2k/cp2k-2024.1-pdos`, unmodified |
| 2026.2 | a closed-shell Γ-point run with four kinds, one column per shell | `python/tests/fixtures/cp2k/cp2k-2026.2-pdos`, cut from the real files |

For 2026.2 no `COMPONENTS`, `&LDOS` or spin-polarised file was available.
Whether that version names the component columns, the list files or the
spin files as 2024.1 does is therefore not known here and not assumed: a
component label the importer does not know becomes a channel with its
label only, and spin is still read from `ALPHA_` / `BETA_` in the file
name, so spin files named otherwise are refused, not misread. Other
versions are not covered. The layout is recognised by what the header
lines say, and a header in neither form below is refused with a message
that names both.

**What a file holds.** Each line after the header is one state: its
number, its eigenvalue in a.u. (hartree), its occupation, and one
projection per column (`s p d …`, or `s py pz px d-2 … d+2 …` with
`COMPONENTS`). The projections of a state over all columns of all kinds sum
to 1. The spin of a file is in its name only: `…-ALPHA_k1-1.pdos` and
`…-BETA_k1-1.pdos`. The header has one of two forms:

| | CP2K 2024.1 | CP2K 2026.2 |
|---|---|---|
| line 1 | kind (`for atomic kind Si`) or list (`for list 1 of 1 atoms`), iteration step, `E(Fermi) = … a.u.` | kind or list and iteration step |
| line 2 | columns: `MO Eigenvalue [a.u.] Occupation`, then the projections | `# E(Fermi) = … a.u. = … eV` |
| line 3 | first state | `# E(HOCO)  = … a.u. = … eV` |
| line 4 | | columns: `MO Energy[a.u.] Occupation Total`, then the projections |

**`Total` and `E(HOCO)` (CP2K 2026.2).** `Total` is the sum of the row's
projection columns, that is the weight of the state on the atoms of the
kind. The importer checks this for every state to the printed eight
decimals and refuses a file where it fails; `Total` is not a channel
(`columns_not_converted`). The report gives the range over the states of
the sum of the kind files' `Total` values (`kind_totals_sum`); it is 1 when
every kind of the run is given. `E(HOCO)` is the highest eigenvalue with a
non-zero occupation: the manual page does not define it, the CP2K source
(`src/qs_pdos.F`) computes it that way, and the report says whether it
holds in the files (`hoco_is_highest_occupied_eigenvalue`). In the tested
run it equals `E(Fermi)`. They can differ, for instance with smearing,
where `E(Fermi)` is the chemical potential. The energy zero is always
`E(Fermi)`, because the DOS kinds reference their energies to the Fermi
energy (spec § 5.6); `E(HOCO)` is in the report only
(`hoco_energy_hartree`). The eV values of the two header lines are checked
against the a.u. values and not used: the importer converts with its own
hartree-to-eV factor, which differs from CP2K's in the sixth decimal.

**Why the curves are broadened.** A `.pdos` file is a list of states with
weights. `dos.projected` and `dos.total` are curves: `energies` is an
energy grid in eV referenced to the Fermi energy at 0, and `projections`
and `dos` are in states/eV on that grid (spec § 5.6). Neither kind has a
member for discrete states, so the importer broadens: every state becomes
a normalised Gaussian at its eigenvalue, weighted by its projection. The
broadening is the importer's, not CP2K's, and it is stated in three
places: the section fields `smearing` (the width, eV) and `smearing_type`
(`gaussian`), and the report.

| Setting | Default | Meaning |
|---|---|---|
| `broadening` / `--broadening` | 0.1 eV | Standard deviation of the Gaussian |
| `step` / `--energy-step` | a fifth of the width | Spacing of the energy grid, eV; not larger than the width |
| grid range | from the files | Lowest to highest eigenvalue, extended by five widths on each side; each Gaussian is cut at five widths |

With these values the integral of a channel over the grid equals the sum
of its column to within 1e-6 of it. A state counts once per file row: the
curves of a closed-shell file are not doubled for spin.

**The states as written.** `bands` can hold the states without broadening
(`eigenvalues` `[n_spin, n_k, n_bands]` in eV on the absolute scale,
`occupations` in electrons, `projections` as weights per channel), so the
importer also writes a `bands` section `states` with one k-point:
eigenvalues times the hartree in eV, occupations and projections exactly
as printed, and the channels in `kpath.channels`. The k-point is not named,
because the files do not state it. `bands` needs one state count for both
spins; when the ALPHA and BETA files list different numbers of states the
section is not written and the report says so (`raw_states`).
`states=False` / `--no-states` omits it.

| File | QVF | Unit |
|---|---|---|
| eigenvalue − `E(Fermi)` | `dos_projected.energies`, `dos_total.energies` (grid) | eV |
| projection columns, broadened | `dos_projected.projections` `[n_spin, n_channels, n_points]` | states/eV |
| one unit weight per state, broadened | `dos_total.dos` `[n_spin, n_points]` | states/eV |
| `E(Fermi)` | section `fermi_energy_ev`, `provenance.fermi_energy_ev`, `kpath.fermi` | eV |
| eigenvalue, occupation, projections | `states` (`bands`): `eigenvalues`, `occupations`, `projections` | eV, electrons, — |

**Channels.** One per column of each file, in the order of the files:
`label` is the kind or list and the column (`Si pz`, `list 1 (1 atom) s`),
`l` the angular momentum and, for a component, `m` in the order of spec
Appendix A.2 (`py pz px` are m = −1, 0, 1; `d-2 … d+2` are m = −2 … 2).
`x_cp2k_kind` repeats the kind name; `x_cp2k_list` and `x_cp2k_list_atoms`
give the list number and its atom count. No channel has an `atom` index: a
kind's column sums over the atoms of that kind, and the file of a list
states how many atoms it has, not which. A column label the importer does
not know becomes a channel with its label only and is named in
`columns_without_angular_momentum`. Spin is the leading axis of the
members (α first), not a channel field.

**One run per call.** Give every file of the run: all kinds, any lists,
and both spin files. The importer refuses files that do not belong
together, with the reason: a different iteration step or header layout;
within one spin, a different number of states, different eigenvalues,
occupations, `E(Fermi)` or `E(HOCO)`; a kind or list given twice; names with and without `ALPHA_` /
`BETA_`; one spin without the other; spin files with different kinds or
columns.

**Fermi energy of a spin-polarised run.** The two spin files can state
different `E(Fermi)` values (in the tested run each is the highest
occupied eigenvalue of its spin). The energy axis has one zero, and the
importer takes the higher value; the report gives both
(`fermi_energy_hartree`) and says which was used (`fermi_reference`).

**Structure.** The files hold no geometry, and neither DOS kind requires a
`structure_ref`, so by default the archive has no structure
(`structure_omitted`). `structure` with `structure_format` (`--structure`,
`--structure-from`) names a geometry source of the same run: a CP2K cube,
XYZ trajectory or output log as the importers above read them, or a QVF
with exactly one structure. Its structure is copied and the sections refer
to it. The importer cannot check that the geometry belongs to the run.

Not converted: the state numbers (the states keep their order), the
`Total` column and `E(HOCO)` of a CP2K 2026.2 file, the
occupations when the `states` section is not written, the atoms of an LDOS
list, the CP2K version (the files do not state it), and the files of an
`&R_LDOS` section. The report lists each source file with its SHA-256.

## Python API and limits

```python
from qvf.convert import import_xyz, export_xyz, import_cube, export_cube
# Since toolkit 0.6.0:
from qvf.convert import import_xsf, export_xsf, import_pdb, export_pdb
# Since toolkit 0.7.0:
from qvf.convert import import_molden, export_molden, import_cif, export_cif
from qvf.convert import import_poscar, export_poscar, import_chgcar, export_chgcar
from qvf.convert import import_mmcif, export_mmcif
from qvf.convert import import_espresso_in, export_espresso_in, import_espresso_xml
from qvf.convert import import_espresso_cube, import_espresso_filplot
from qvf.convert import import_aims, export_aims
# Unreleased:
from qvf.convert import import_locpot, import_elfcar, import_outcar, import_vasprun
from qvf.convert import import_cp2k_cube, import_cp2k_xyz, import_cp2k_out
from qvf.convert import import_cp2k_pdos

report = import_xyz("molecule.xyz", "molecule.qvf")
report = export_xyz("molecule.qvf", "geometry.xyz", extended=True)
report = import_cube("field.cube", "field.qvf", kind="volume.generic")
report = export_cube("field.qvf", "field-export.cube", section="volume")
report = import_molden("orbitals.molden", "orbitals.qvf", spin="restricted")
report = import_molden("orca.molden", "orca.qvf", spin="restricted", dialect="orca")
```

Import text is capped at 64 MiB. Geometry/grid importers limit coordinate/scalar
values to five million; Molden limits coefficient matrices to five million
entries and contractions to 512 primitives each.
These initial converters parse bounded inputs in memory; they are not a
replacement for the streaming QVF reader/writer for large datasets. QVF
reader limits also apply on export. Remaining WP-48 work: Molden h shells,
ECP sections and natural-orbital occupations outside 0 to 2, XSF animation,
bonds to symmetry mates, centrosymmetric space groups in the PDB expansion,
mmCIF assemblies, writing `REMARK 350` back, QE `space_group` input and pp.x
`filplot` files. No QVF schema, canonical kind or finding code changes.
