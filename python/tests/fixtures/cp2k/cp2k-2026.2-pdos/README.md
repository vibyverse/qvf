# CP2K 2026.2 projected-DOS samples (cut)

Cut from real output of CP2K 2026.2 (source revision git:c92cc08) for the
`cp2k-pdos` importer (issue #41): the four `.pdos` files of one Γ-point,
closed-shell single point on the primitive cell of MOF-5 (106 atoms; kinds
Zn, O, C, H; PBE with GTH pseudopotentials, DZVP-MOLOPT-SR-GTH, orbital
transformation), printed with `&PRINT &DOS` (`NLUMO 20`) and its `&PDOS`
subsection. Each original file has four header lines and 254 states.

| File | Kind | Columns |
|---|---|---|
| `mof5-cut-k1-1.pdos` | Zn | `Total s p d f` |
| `mof5-cut-k2-1.pdos` | O | `Total s p d` |
| `mof5-cut-k3-1.pdos` | C | `Total s p d` |
| `mof5-cut-k4-1.pdos` | H | `Total s p` |

How they were cut: the four header lines and the rows of states 1 to 20 and
225 to 244 were kept; the rows of states 21 to 224 and 245 to 254 were
removed. The kept lines are unchanged, byte for byte, and the files were
renamed from `mof5-final-k*-1.pdos`. States 225 to 234 are the highest
occupied ones and 235 to 244 the lowest unoccupied ones, so the cut keeps
the gap and the state `E(HOCO)` names. The files name no machine, user or
path.

Layout of this version, as the files show it. Line 1 names the kind and
the iteration step. Line 2 is `# E(Fermi) = … a.u. = … eV`, line 3
`# E(HOCO)  = … a.u. = … eV`. Line 4 names the columns:
`MO Energy[a.u.] Occupation Total` and one column per shell. `Total` is the
sum of the row's shell columns, and the `Total` values of the four kinds
sum to 1 for every state, both to the printed eight decimals.

The numbers are not reference values.
