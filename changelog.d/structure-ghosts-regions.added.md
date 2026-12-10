Accepted as provisional by the maintainer on 2026-12-10 (GOVERNANCE.md,
2026-12-10 record on ghost atoms and named atom regions, #43 and #46): two
additive fields of the `structure` payload. A structure atom may carry
`ghost: true`: a ghost atom keeps its element and its basis functions, but
has no nuclear charge and no electrons, so the electron count of `charge`
and `multiplicity` (`E_CHARGE_MULTIPLICITY`) leaves it out, and a consumer
infers no bond to it and leaves it out of the formula. The payload may carry
`regions`: named atom sets with a role (`qm`, `qm2`, `mm`, `active`, `link`,
`fragment`, the interface roles `interface`, `site`, `adsorbate`, `lead`,
`other`, or an `x_` name), optional `label`, `charge` and `multiplicity`,
and, for a `link` region of a whole system, the cut bonds in
`boundary_bonds`. The four validators check that region indices address
atoms, that names are unique, that no atom is in two of the layers `qm`,
`qm2` and `mm`, and the cut bonds (`E_MEMBER_MALFORMED`); they warn about a
cut bond that does not start in a quantum region (`W_REGION_LINK_BOUNDARY`)
and, in an archive with one structure, about an `active` atom that
`constraints.frozen_atoms` also lists (`W_REGION_ACTIVE_FROZEN`). An
`energy_decomposition` fragment may name a region with `region`; its atoms
must then equal the region's. The Python and JavaScript writers pass `ghost`
through and take `regions`; C++ and Rust gain the generated typed fields.
The corpus gains three positive and 21 negative archives with synthetic
geometries. No `qvf_version` change.
