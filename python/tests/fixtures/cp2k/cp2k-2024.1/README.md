# CP2K 2024.1 output samples

Real output of CP2K 2024.1 (source revision fa8404d), run on 9 December 2026
for the `cp2k-out`, `cp2k-xyz` and `cp2k-cube` importers (issue #37). The
other files in `fixtures/cp2k` are synthetic; these are not.

| File | Run |
|---|---|
| `H2O-ef.inp`, `H2O-ef.out` | Water in a 6 Å cubic cell, `RUN_TYPE ENERGY_FORCE`, `PRINT_LEVEL MEDIUM`, PBE with GTH pseudopotentials, analytical stress |
| `H2O-geo.inp`, `H2O-geo-pos-1.xyz` | The same system, `RUN_TYPE GEO_OPT`, five steps |
| `H2O-md.inp`, `H2O-md-pos-1.xyz` | The same system, `RUN_TYPE MD`, NVE, ten steps of 0.5 fs |
| `Si-cubes.inp`, `Si-cubes-ELECTRON_DENSITY-1_0.cube` | Two-atom silicon in its primitive fcc cell, `E_DENSITY_CUBE` written with a stride |

The trajectory and cube files and the inputs are unmodified. In
`H2O-ef.out` nine lines that named the machine were changed, and nothing
else: the values of `PROGRAM STARTED ON`, `PROGRAM STARTED BY`, `PROGRAM
PROCESS ID` (twice), `PROGRAM STARTED IN`, `PROGRAM RAN ON`, `PROGRAM RAN
BY`, `PROGRAM STOPPED IN` and `CP2K| Data directory path` read `removed`.

The numbers are not reference values: the basis and cutoff are small and
the runs were made to obtain the file layouts.
