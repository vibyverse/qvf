Two provisional kinds for powder diffraction, accepted as provisional by
the maintainer on 2026-12-09 (GOVERNANCE.md, record of that date, #38). `diffraction.powder`
carries one pattern as a series with a required `origin` (`measured` or
`calculated`), its radiation (wavelengths in Å and line ratios), an x axis
in 2θ, q or d, an intensity convention, raw or processed values with the
processing steps, optional per-point uncertainties, the source of a
measurement and the assumptions of a calculation. `diffraction.reflections`
carries the reflection table of a calculated pattern: Miller indices in a
stated cell basis (the cell of the structure its required `structure_ref`
names, or that cell transformed by a 3 × 3 matrix), d spacings, 2θ per
radiation line, multiplicities, |F|², Lorentz-polarization factors,
intensities, a group id for coincident reflections and an extinction flag.
The Python writer gains `add_powder_pattern` and `add_reflections`, C++ and
Rust the generated typed kinds `DiffractionPowder` and
`DiffractionReflections`; the four validators check that a pattern's arrays
have one length and that a row has one angle per radiation line. The corpus
gains three positive and 32 negative archives. No `qvf_version` change.
