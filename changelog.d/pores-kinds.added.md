Accepted as provisional by the maintainer on 2026-12-09 (GOVERNANCE.md,
record of that date on pore analysis results, #39): three provisional kinds for the results of a
geometric pore analysis of a periodic structure, each with a required
`structure_ref`, the probe radius, the atomic radii (a named set or the table
per element), the method (`grid`, `voronoi` or `monte_carlo` with its
resolution or sample count) and an optional `structure_sha256` by which a
reader tells that the structure has changed since. `pores.summary` carries
the largest included, largest free and included-along-free-path sphere
diameters (an absent one is not zero), pore volumes and surface areas per
cell, each row naming its definition and region, with optional gravimetric
values that state the density used. `pores.network` carries nodes with a
fractional position and an included-sphere diameter, edges with two node
indices, the lattice image of the second node, the limiting window diameter
and a flag for an unresolved window, and pore systems with their
dimensionality (0 for an isolated cavity). `pores.size_distribution` carries
pore diameters against values in a required convention (`cumulative_volume`,
`derivative` or `histogram` with its bin width) and normalization. Units are
fixed by the field names. The Python writer gains `add_pore_summary`,
`add_pore_network` and `add_pore_size_distribution`, C++ and Rust the
generated typed kinds `PoresSummary`, `PoresNetwork` and
`PoresSizeDistribution`; the four validators check that edge and system
indices exist, that an edge from a node to itself leaves the cell and that a
distribution's arrays have one length. The corpus gains two positive and 53
negative archives with synthetic values. No `qvf_version` change.
