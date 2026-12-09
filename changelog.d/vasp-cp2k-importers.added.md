`qvf convert` importers for VASP and CP2K results (#37): `vasp-locpot`
(local potential in eV as written, `volume.generic`), `vasp-elfcar`
(`volume.elf`), `vasp-outcar` and `vasprun` (ionic steps as structure,
trajectory, free energy, forces and stress; OUTCAR vibrational modes;
vasprun.xml eigenvalues as `bands` and the total and projected DOS),
`cp2k-cube` (a cube with the cell its grid spans), `cp2k-xyz` (XMOL
trajectory with energies and times) and `cp2k-out` (geometry, cell, total
energy and forces of a single-point log). Python:
`qvf.convert.import_locpot`, `import_elfcar`, `import_outcar`,
`import_vasprun`, `import_cp2k_cube`, `import_cp2k_xyz`, `import_cp2k_out`.
`--embed-source` stores an OUTCAR, vasprun.xml or CP2K output verbatim in a
`run.record`. Each report names what was not converted. The VASP fixtures
are hand-written from the program's documentation, not program output.
The CP2K importers are also tested on real CP2K 2024.1 output (a
single-point log, an optimization and an MD trajectory, a density cube
written with a stride). A CP2K log written at `PRINT_LEVEL LOW` holds no
geometry and is refused with that reason. No format, schema or validator
change.
