# CP2K 2026.2 output samples

Real output of CP2K 2026.2 (source revision c92cc08), run on 23 December 2026
for the CP2K importers (issue #37). Water and the OH radical in an 8 Å cubic
cell and two-atom silicon in its primitive fcc cell, PBE with
DZVP-MOLOPT-SR-GTH and GTH pseudopotentials, `PRINT_LEVEL MEDIUM`.

| Files | Run |
|---|---|
| `water-ef.inp`, `.out`, `water-ef-MOS-1_0.molden` | `ENERGY_FORCE`, analytical stress, Mulliken and Hirshfeld charges, `MO_MOLDEN` |
| `oh-uks-ef.inp`, `.out` | The OH radical, `UKS`, `MULTIPLICITY 2`, with `MOMENTS` |
| `water-vib.inp`, `.out`, `water-vib-VIBRATIONS-1.mol` | `VIBRATIONAL_ANALYSIS` with `MOLDEN_VIB` |
| `si-bands.inp`, `.out`, `.bs` | 3×3×3 k-points, analytical stress, `BAND_STRUCTURE` along Γ–X–L |
| `si-uks-bands.inp`, `si-uks-bands.bs` | The same with `UKS` and a second k-point set W–Γ |
| `si-compressed.inp`, `.out`; `si-expanded.inp`, `.out` | Silicon at a = 5.20 Å and 5.80 Å, for the sign of the printed stress |
| `water-md.inp`, `.out`, `water-md-pos-1.xyz`, `water-md-1.ener` | `MD`, NVE, five steps of 0.5 fs |
| `water-geo.inp`, `water-geo-pos-1.xyz`, `water-geo-1.restart` | `GEO_OPT` |

The inputs, trajectories, energy, band-structure and Molden files are
unmodified. In each `.out` file nine lines that named the machine were
changed, and nothing else: the values of `PROGRAM STARTED ON`, `PROGRAM
STARTED BY`, `PROGRAM PROCESS ID` (twice), `PROGRAM STARTED IN`, `PROGRAM RAN
ON`, `PROGRAM RAN BY`, `PROGRAM STOPPED IN` and `CP2K| Data directory path`
read `removed`. In `water-geo-1.restart` the `# current working dir` comment
reads `removed`.

The numbers are not reference values: the basis, cutoff and k-point mesh are
small, and the runs were made to obtain the file layouts.
