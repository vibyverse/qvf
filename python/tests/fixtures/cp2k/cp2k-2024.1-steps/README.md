# CP2K 2024.1 output samples: steps, DCD and a LOW log

Real output of CP2K 2024.1, run on 23 December 2026 with the inputs of
`../cp2k-2026.2` for the CP2K importers (issue #37): the optimization reports
of this version have another layout.

| Files | Run |
|---|---|
| `water-geo.inp`, `.out`, `water-geo-pos-1.xyz` | Water, `GEO_OPT` |
| `ef-low.inp`, `.out` | Water, `ENERGY_FORCE` at `PRINT_LEVEL LOW` |
| `si-npt-dcd.inp`, `si-npt-dcd-pos-1.dcd`, `si-npt-dcd-1.cell` | Two-atom silicon, `MD` with `ENSEMBLE NPT_F`, `FORMAT DCD` |

In the `.out` files the lines that named the machine read `removed` (as in
`../cp2k-2024.1`), and in the `.dcd` file the second header remark (user, host
and date) reads `REMARK removed`. Nothing else was changed. The numbers are not
reference values.
