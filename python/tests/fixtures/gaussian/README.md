# Formatted checkpoint with ECPs, written for qvf

`MoOCl4-ecp.fchk` is a formatted checkpoint written for this repository by
`generate_ecp.py` (in this directory) from a PySCF calculation: the
[MoOCl4]2- anion in a C4v geometry chosen by the script, closed-shell B3LYP
single point with the LANL2DZ basis and the LANL2DZ effective core
potentials on Mo and Cl (63 basis functions, 52 valence electrons). No program of
Gaussian, Inc. wrote it, and it contains no data from a Gaussian output or
from another project's test files. It is part of this repository and is
licensed under the repository's Apache-2.0 license; no third-party notice
applies.

It replaces `Mo4OCl4-sp-cut.fchk`, a cut-down Gaussian 16 checkpoint taken
from the cclib test data (BSD 3-Clause), which was removed by maintainer
decision of 2026-12-10 before any release shipped it.

## What it tests

`test_convert_fchk.py` (#40) uses it for two behaviours of a Gaussian 16
checkpoint:

- the label `Force Field` occurs twice, as Gaussian 16 writes it (`I 0`
  once with the atom data and once with the ONIOM layer data); the import
  must not refuse the file for that and reports the label in
  `repeated_fields`;
- the file has ECPs (`Nuclear charges` below the atomic numbers and fourteen
  `ECP-` fields), which the import refuses with that reason and the cube
  route.

It also holds a complete wavefunction (basis, orbital energies, MO
coefficients, SCF density, Mulliken charges, energy, dipole). A second test
removes the ECP markers and imports it: the orbitals are orthonormal in the
archive overlap and the density holds the 52 valence electrons.

## How it was made

    python python/tests/fixtures/gaussian/generate_ecp.py

with PySCF 2.15.0 and NumPy 2.5.5. The script runs the calculation and writes the
fields in the documented fchk layout (https://gaussian.com/formchk/), in
the order of a Gaussian 16 checkpoint, using the field-line helpers of
`python/tests/fchk_fixtures/generate.py`. PySCF's spherical AOs are put in
Gaussian's order (m = 0, +1, -1, +2, -2). It then checks the file without
its ECP markers: imported by qvf, its orbital values agree with PySCF's own
AO evaluation of the same orbitals. Re-running it on another platform or
PySCF version may change the last digits and the orbital phases; the tests
do not depend on them.

Differences from a file Gaussian writes, by intent:

- Gaussian 16 writes over a hundred fields; this file has the ones the
  import reads, the text fields it skips (`Full Title`, `Route`,
  `Atom Types`, `Atom Modified Types`), the fourteen `ECP-` fields and the
  ONIOM block around the second `Force Field`. It has no `Gaussian Version`
  field, since Gaussian did not write it.
- formchk does not document the `ECP-` fields. Here they carry PySCF's ECP
  terms in a layout chosen from the field names (per atom: `ECP-LMax`,
  `ECP-LPSkip`, `ECP-RNFroz`; per term: power `ECP-NLP`, coefficient
  `ECP-CLP1`, exponent `ECP-ZLP`, zero `ECP-CLP2`; first and last term of each
  projector block in `ECP-KFirst`, `ECP-KLast`; dimensions in the scalars).
  They are not claimed to match Gaussian's encoding, and no qvf reader
  interprets them; they mark the file as having ECPs.

The file holds no path, host or user name.
