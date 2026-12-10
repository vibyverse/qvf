Accepted as provisional by the maintainer on 2026-12-10 (GOVERNANCE.md,
2026-12-09 record on electrochemical series and impedance spectra, #33): two provisional kinds
for electrochemical results. `electrochemistry.series` carries one series
with a required `origin` (`measured` or `calculated`): a current, current
density, potential or capacitance against the potential, time, pH, scan
rate, a concentration or the temperature. A current declares its sign
convention (`anodic_positive`, the IUPAC convention, or `cathodic_positive`),
a normalized quantity names its area or mass, and a potential states its
kind (`peak`, `half_wave`, `formal`, `equilibrium`, `onset`, `other`). Any
potential requires the reference electrode, with its filling solution when
known; the reversible hydrogen electrode requires the pH or the record of
the conversion. Conditions and technique settings may be `null` for
unknown, which differs from absent. `electrochemistry.impedance` carries one
impedance spectrum: frequencies in Hz, the real and imaginary parts in Ω or
Ω·cm², and the declared sign of the imaginary part (`im_z` or `minus_im_z`).
Both carry the source and processing of a measurement, what a calculation
was calculated from, and fits (a line, an equivalent circuit) kept apart
from the points; neither has a field for kinetics. Units are fixed by the
quantities and field names. The Python writer gains
`add_electrochemical_series` and `add_impedance_spectrum`, C++ and Rust the
generated typed kinds `ElectrochemistrySeries` and
`ElectrochemistryImpedance`; the four validators check that the arrays of a
payload have one length. The corpus gains four positive and 85 negative
archives with synthetic values. Canonical transport kinds and named atom
regions on `structure` are not part of this change; the record sketches
both. No `qvf_version` change.
