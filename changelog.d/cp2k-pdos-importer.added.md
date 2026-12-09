`qvf convert --from cp2k-pdos` (#41): the `.pdos` files of one CP2K run
(`&PRINT &PDOS`: one file per kind, `COMPONENTS`, `&LDOS` lists, ALPHA and
BETA files) become a `dos.projected` and a `dos.total` section. The files
list states with projection weights and both kinds are curves on an
energy grid, so each state is broadened with a normalised Gaussian
(`--broadening`, standard deviation in eV, default 0.1; `--energy-step`),
recorded as `smearing` and `smearing_type` and in the report. The states
are also kept as written in a `bands` section with one k-point, unless
the two spin files list different numbers of states (`--no-states` omits
it). `--structure` with `--structure-from` adds the geometry from a CP2K
cube, trajectory or log or from a QVF; without it the archive has no
structure. Files of different runs are refused with the reason. Python:
`qvf.convert.import_cp2k_pdos`. `qvf convert` now takes several input
files for this format. Both header layouts are read: that of CP2K 2024.1
and that of CP2K 2026.2, which puts `E(Fermi)` on a line of its own, adds
an `E(HOCO)` line and a `Total` column. `Total` is checked to be the sum
of the row's projections and is not a channel; `E(HOCO)` is reported and
the energy zero stays `E(Fermi)`. Tested on unmodified CP2K 2024.1 files
and on files cut from a real CP2K 2026.2 run. No format, schema or
validator change.
