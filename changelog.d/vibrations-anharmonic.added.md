Accepted as provisional by the maintainer on 2026-12-10 (GOVERNANCE.md,
2026-12-10 record on anharmonic vibrational data, #45): a `vibrations`
`metadata` payload may carry an `anharmonic` block (`method`: `vpt2`,
`gvpt2`, `vscf`, `vci` or an `x_` name) with the anharmonic fundamental and
its IR intensity per mode beside the harmonic `frequencies`, the symmetric
matrix of anharmonic constants x_ij, the anharmonic zero-point energy,
overtone and combination bands as quanta per mode, the resonances treated
and the producer's thresholds. Mode indices are those of the section's
`displacements`. A spectrum peak's `assignment` may name an overtone or
combination band with `modes`, a list of `{mode_index, quanta}`, instead of
`mode_index`. The four validators check array lengths against the mode
count, the symmetry of the constants, null fundamentals for imaginary modes
and the band and resonance mode indices. The corpus gains one positive and
22 negative archives with synthetic values. Rotational constants and ORCA's
"eps" column are not part of this change. No `qvf_version` change.
