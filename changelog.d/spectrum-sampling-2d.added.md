Accepted as provisional by the maintainer (GOVERNANCE.md, 2026-12-10 record
on spectrum sampling, line shapes and two-dimensional spectra, #44 and #48).
One-dimensional spectra gain the optional `sampling` (`lines`, `curve` or
`histogram`), which says whether `broadening` is a recommendation or the
line shape already applied; an archive without it keeps its earlier
meaning. A curve or histogram has strictly monotonic x values, and a
histogram bins of one width. `broadening.type` gains `voigt` (with
`fwhm_gaussian` and `fwhm_lorentzian`) and `pseudo_voigt` (with `eta` and
`fwhm`), the names of the powder-diffraction profile. An optional `cut`
block names the plane a spectrum was cut from. The unit vocabulary gains
`angstrom2`, for σ-profiles carried as histograms in `spectra.generic`.
The new provisional kind `spectra.2d` carries a spectrum over two energy
axes, such as a RIXS plane: the incident energy and the emission energy or
energy transfer in eV as binary axes, the intensities as a float64
[n_x, n_y] grid, the line shape and shift applied along each axis, and the
plane (`total`, `direct` or `interference`) in the section field
`component`. The Python writer gains `add_spectrum_2d` and `component` and
`group` on `add_spectrum`; C++ and Rust the generated typed kind
`Spectra2D`; the four validators check the new rules. The corpus gains
four positive and 46 negative archives with synthetic values. The ORCA
file layouts the requests name are not confirmed against ORCA 7.0.0 output.
No `qvf_version` change.
