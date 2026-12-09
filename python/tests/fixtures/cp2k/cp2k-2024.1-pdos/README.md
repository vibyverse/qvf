# CP2K 2024.1 projected-DOS samples

Real output of CP2K 2024.1 (source revision fa8404d), run on 9 December 2026
for the `cp2k-pdos` importer (issue #41). Every file here is unmodified: the
`.pdos` files as CP2K wrote them and the inputs as they were run. The
output logs are not included; a `.pdos` file names no machine, user or path.

| Files | Run |
|---|---|
| `Si-pdos.inp`, `Si-pdos-k1-1.pdos` | Two-atom silicon in its primitive fcc cell, Γ point, PBE with GTH pseudopotentials, Fermi-Dirac smearing; `&PDOS` with `NLUMO 4`: one file for the kind, columns `s p d` |
| `Si-pdos-comp.inp`, `Si-pdos-comp-k1-1.pdos` | The same run with `COMPONENTS`: columns `s py pz px d-2 … d+2` |
| `Si-ldos.inp`, `Si-ldos-k1-1.pdos`, `Si-ldos-list1-1.pdos` | The same with an `&LDOS` section for atom 1 (`LIST 1`, `COMPONENTS`): the kind file and one file for the list |
| `O2-triplet-pdos.inp`, `O2-triplet-pdos-ALPHA_k1-1.pdos`, `O2-triplet-pdos-BETA_k1-1.pdos` | Triplet O2 in an 8 Å box without periodicity, `UKS`, orbital transformation, `NLUMO 4`, `COMPONENTS`: one file per spin, 11 α and 9 β states |

Layout, as these files show it. Line 1 names the kind (`for atomic kind Si`)
or the list (`for list 1 of 1 atoms`), the iteration step and `E(Fermi)` in
a.u.; line 2 names the columns; each further line is one state: its number,
its eigenvalue in a.u., its occupation and one projection per column. The
spin is in the file name only (`ALPHA_`, `BETA_`), and so are the kind
number (`k1`) and the list number (`list1`). The projections of one state
over all columns of all kinds sum to 1. The two spin files of the O2 run
state different `E(Fermi)` values, each the highest occupied eigenvalue of
its spin.

The numbers are not reference values: the basis and cutoff are small and
the runs were made to obtain the file layouts.
