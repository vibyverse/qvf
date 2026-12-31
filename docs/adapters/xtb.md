# xTB results to QVF

Convert the output files of a completed **molecular GFN0/1/2-xTB** calculation into a
new, validated QVF archive. Use the command `qvf export-xtb` or the Python function
`qvf.adapters.xtb.write_xtb`. The exporter does not run a calculation.

**You need:** toolkit 0.7.0 of `qvf-writer` or later (toolkit v0.6.0 does not include
the exporter) and the output files of one xTB run. The export itself does not need
xTB, NumPy or a viewer. Install from a source checkout at the v0.7.0 tag or later:

```sh
python -m pip install './python[validate]'
```

## Prepare the calculation

Request xTB's machine-readable output in `xcontrol`:

```text
$write
  json=true
$end
```

For example, run an optimization in a fresh calculation directory:

```sh
xtb molecule.xyz --gfn 2 --chrg 0 --uhf 0 --input xcontrol --opt --molden --wbo
```

Use the matching final geometry, JSON and optional result files from that same run.
The exporter does not search a directory for output files: explicit paths prevent it
from accidentally collecting stale results. The
[property documentation of xTB](https://xtb-docs.readthedocs.io/en/latest/properties.html)
describes how to request JSON, Molden and cube files. xTB, not the exporter, must
produce the quantities that you request.

## Export

```sh
qvf export-xtb xtbout.json --geometry xtbopt.xyz --charge 0 \
  --trajectory xtbopt.log --wbo wbo \
  --molden molden.input --spin restricted -o optimisation.qvf
qvf validate optimisation.qvf
```

**Geometry.** The geometry can also be a molecular Turbomole `coord` file, including
`xtbopt.coord` when the input used that format. Bare `$coord` coordinates are bohr;
`$coord angs` coordinates are angstrom. `$chrg` and `$spin` on their header lines are
kept. The exporter rejects fractional coordinates, periodic cells, fixed-atom markers,
references to external files and other coord data groups; it does not drop them
silently. An XYZ file must contain exactly one molecular result geometry. Use
`--trajectory` for the frames of an optimization.

**Output.** The output file must not exist. The exporter validates a temporary archive
and writes the output file only after the validation succeeds. A failed import does not
leave a partial output or replace an existing file. The JSON report lists the imported
sections, limitations, omitted JSON fields, and the findings of the converter and the
validator.

**Hessians and volumes.** For a Hessian calculation, export `xtbout.json` with the
matching geometry and add `--modes g98.out`. For the density or another scalar volume,
add one or more explicit pairs of file and quantity:

```sh
qvf export-xtb xtbout.json --geometry molecule.xyz --charge 0 \
  --modes g98.out --cube density.cub volume.density -o frequencies.qvf
```

Pass these options only if that calculation generated the files. With the cube
quantity, you assert what the file contains; the exporter does not infer units or
physical meaning from a file name. FOD can be carried as `volume.generic`; it is not
relabeled as the total electron density.

## What is preserved

| xTB data | QVF representation |
|---|---|
| Final XYZ or molecular coord | `structure`, angstrom coordinates |
| JSON total energy | Root `energies` and `provenance.scf_energy`, hartree |
| Method/version | Provenance; `source` identifies the exporter |
| Partial charges | `atom_properties.mulliken_charge` for GFN1/2; GFN0's different charge model is labeled `custom.xtb_charge` |
| JSON molecular dipole | Root dipole vector and magnitude in debye |
| `wbo` | Wiberg `bond_orders`, atom indices converted from one-based to zero-based |
| `xtbopt.log` XYZ frames | `trajectory`, angstrom coordinates and hartree frame energies |
| JSON orbital energies/occupations | `provenance.x_xtb`, energies converted from eV to hartree; no orbitals are invented from levels alone |
| Explicit Molden file | `wavefunction.gto` using the existing [Molden conversion contract](../converters.md); explicit spin, real molecular s/p/d subset |
| JSON IR/Raman data | `spectra.ir` / `spectra.raman` and vibrational properties in provenance |
| xTB-generated `g98.out` | `vibrations` with reference geometry and normal-mode displacements |
| Explicit scalar cubes | The requested `volume.*` kind using the existing cube converter |

**Charge and spin.** The electron count in the JSON file is xTB's **valence** count. It
is recorded as `provenance.x_xtb.valence_electrons`, and it is never subtracted from
nuclear charges to invent a molecular charge. Give `--charge` or use a coord file with
`$chrg`; otherwise the charge remains unstated. The multiplicity is one plus the
unpaired-electron count in the JSON file, or an explicit `--multiplicity` when that
field is absent. Contradictory counts, spin, charge sums or array lengths, duplicate
JSON keys and nonfinite mapped values are errors.

**Normal modes.** They follow xTB's `g98fake2` output; the exporter is not a general
Gaussian parser. xTB omits modes with an absolute frequency of at most 0.1 cm⁻¹ from
that file and rounds displacements to two decimals. The exporter matches the remaining
mode frequencies against the JSON file, keeps that precision and selects the
corresponding JSON intensities and masses. It ignores dummy zero force constants and
Raman activities in `g98.out`. Without `--modes`, frequency data and spectra remain
available, but there is no animated `vibrations` section. The exporter does not
diagonalize a Hessian or normalize modes.

**Orbital conventions.** The adapter removes the primitive normalization that xTB's
`printmold` writer already includes. It also reverses the phases of odd angular
momenta: xTB uses atom-minus-point coordinates, whereas QVF uses point-minus-atom
coordinates. These corrections are specific to xTB; the generic Molden conversion is
unchanged. The order and scaling of the Cartesian d components follow the existing
converter. See [xTB's writer](https://github.com/grimme-lab/xtb/blob/v6.7.1/src/printmold.f90)
and [density evaluator](https://github.com/grimme-lab/xtb/blob/v6.7.1/src/cube.f90).

**Labels and display.** Molden orbitals keep the orbital-kind label `custom` by
default, because the file alone does not distinguish canonical from transformed
orbitals. With `--canonical-orbitals` (Python: `canonical_orbitals=True`) you
explicitly assert untransformed canonical xTB orbitals, and consumers can label them as
canonical. The [runner](#run-xtb-and-export-the-result) described below establishes
that origin automatically.

The custom charges of GFN0 have a labeled table in the current development source of
vibe-viewer; older consumers may not display custom properties. Arrays that are only in
the provenance may not have a display of their own. All mapped kinds use existing
QVF v1 definitions; no change of the schema or of a consumer's pinned version is
needed.

**Matching files.** The final geometry and energy of the trajectory must match the
selected geometry and JSON file. The geometries in Molden, cube and mode files must
match the selected geometry and atom order within 0.00002 angstrom (to allow for
rounding in text output). The JSON file and `wbo` contain no coordinates: matching
dimensions cannot prove that they came from the same run. You must make sure of that
yourself.

**Convergence and privacy.** Convergence remains unstated unless you give
`--run-status converged` or `--run-status failed` from independent evidence of the run.
A successful conversion does not mean that the result is scientifically acceptable. The
exporter does not copy the command line, parameter paths, file names, arbitrary JSON
values or logs into the archive. The report lists the names of unmapped JSON fields.
Atomic multipoles and thermochemical totals currently remain unmapped.

**Out of scope.** The current adapter does not cover periodic GFN-FF, g-xTB, PTB,
dynamics or scan ensembles whose last frame is not the selected result, unrestricted
formats beyond the Molden converter's contract, or native binary restarts.

## Python API

```python
from qvf.adapters.xtb import write_xtb

report = write_xtb(
    "xtbout.json", "xtbopt.xyz", "optimisation.qvf",
    charge=0, trajectory="xtbopt.log", wbo="wbo",
    molden="molden.input", spin="restricted",
)
print(report["sections"])
```

Paths are passed through the API; no subprocess is started. Optional arguments have
the same meanings as the matching command-line options.

<a id="run-and-export-a-queue-payload"></a>

## Run xTB and export the result

The development source also provides `qvf run-xtb` and `qvf.adapters.xtb_run.run_xtb`.
Unlike the file exporter, this command runs the xTB binary that you name. It is intended
as the serial command inside a local queue job; it does not submit or schedule work
itself:

```sh
qvf run-xtb xtb-job.json --binary /opt/xtb/bin/xtb
```

The request file is in the same directory as `coord` and `xcontrol`. `xcontrol` must
request JSON and any selected density output. vibe-viewer creates all three files. The
request has this form:

```json
{
  "version": 1,
  "method": "GFN2-xTB",
  "task": "optimization",
  "charge": 0,
  "multiplicity": 1,
  "outputs": {"orbitals": true, "bond_orders": true, "density": false},
  "frozen_atoms": []
}
```

Tasks are `single_point`, `optimization` and `frequencies`. `frozen_atoms` is an
optional list of zero-based atom indices, valid only for an optimization; the
corresponding `$fix` input must also be present. The runner checks that every saved
trajectory frame and the final geometry keep those coordinates within 0.00002
angstrom, and refuses the result if they do not. In xTB 6.7.1, use `$opt` /
`engine=fire` for fixed Cartesian atoms; the default ANC optimizer can move them. The
viewer selects FIRE for these jobs.

The runner creates a new `xtb-results/` directory and never reuses one. It sets the
OMP, OpenBLAS and MKL threads to one. It streams the xTB log and saves it as
`xtb-results/xtb.out`. A successful run requires:

- a zero exit code
- the exact normal-termination message
- absence of `NOT_CONVERGED`
- for an optimization, the file `.xtboptok`
- the requested output files, which must pass the checks of the exporter

Only then does the runner write `result.qvf` beside the request, with converged
provenance and canonical orbital labels. After a failure, it keeps the diagnostic
files and returns a nonzero exit status; it does not write a success archive. It
refuses to start if `result.qvf` or `xtb-results` exists.

xTB must have its own parameters installed. In particular, the checked xTB 6.7.1
runtime required the external file `param_gfn0-xtb.txt` for GFN0; the exporter does not
download or substitute it. The display of GFN0 custom charges, periodic GFN-FF, g-xTB
and deployment of a runtime on remote hosts remain separate concerns.

## What was tested

Real xTB 6.7.1 jobs through `vq` covered neutral, ionic and radical results,
optimization, fixed atoms, Hessians, GFN0/GFN1 and sulfur d orbitals. The density read
back from the archive was compared with xTB cubes at sampled grid points.

xTB cubes use a quantized exponential lookup and screening, so they are not an
exact-value reference for the viewer's analytic Gaussian evaluator. Matching the lookup
and disabling density-matrix screening reduced the maximum sampled differences to below
0.000025 atomic units for the checked GFN2 cases. This is limited evidence for the
integration. It is not a chemistry benchmark or an exhaustive test of the elements.

## Next

- [Command line](../cli.md): the `qvf` command
- [Converters](../converters.md): Molden, cube and other formats
