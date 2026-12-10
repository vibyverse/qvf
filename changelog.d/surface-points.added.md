Accepted as provisional by the maintainer on 2026-12-10 (GOVERNANCE.md,
2026-12-10 record on surfaces sampled at points, #49): the provisional kind
`surface.points` carries a surface given as points with values per point,
for now the cavity of a continuum solvation model (CPCM, COSMO, SMD,
COSMO-RS). It requires `structure_ref`; its binary members are `points`
(Å, in the frame of the structure) and, per point, `areas_angstrom2`,
`atom_index`, `charge`, `charge_corrected`, `potential` (hartree / e),
`switching`, `weight` and `custom.<name>` values; its strict `meta` payload
states the purpose, the model, whether the charges include the scaling
function f(ε) (ORCA writes them unscaled), the solvent and ε, the charge
scheme, the atom radii and the reported totals. The two cavities of a
COSMO-RS job are two sections, each with its own structure and
`meta.component`; solvation energies stay in the root `energies` block.
Triangulated surfaces are left for later. The Python writer gains
`add_surface_points`, C++ and Rust the generated typed kind `SurfacePoints`,
C the entry point `qvf_writer_add_surface_points` with its Fortran binding;
the four validators check that every per-point member has the length of
`points`, that areas are finite and positive, that atom indices name atoms
of the structure, that the atom radii number its atoms and that custom
roles are described. The corpus gains one positive and 24 negative archives
with synthetic values. No `qvf_version` change.
