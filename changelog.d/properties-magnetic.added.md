Accepted as provisional by the maintainer on 2026-12-10 (GOVERNANCE.md,
2026-12-10 record on magnetic properties, #47): the provisional kind
`properties.magnetic` carries the static magnetizability χ = −∂²E/∂B² of the
system in one strict payload: the total 3 × 3 tensor, stated as `raw` or
`symmetrized`, the gauge (`giao`, `common_origin` with its origin, `igauge`,
`csgt`), the sign convention, the isotropic value, the principal values and
axes, and optional parts named by what was computed: `explicit` and
`response` for the terms of a GIAO calculation (ORCA's mag_DSO and mag_PSO),
`diamagnetic` and `paramagnetic` for a split with a fixed gauge origin. The
unit vocabulary gains `e2_bohr2_per_me`, the atomic unit of magnetizability
e² a₀² / mₑ = 7.8910366008 × 10⁻²⁹ J T⁻². The Python writer gains
`add_magnetic_properties`, C++ and Rust the generated typed kind
`PropertiesMagnetic`, C the entry point `qvf_writer_add_properties_magnetic`
with its Fortran binding; the four validators check that a symmetrized
tensor is symmetric, that the parts sum to the tensor and that the
isotropic value is a third of the trace. The corpus gains one positive and
14 negative archives with synthetic values. No `qvf_version` change.
