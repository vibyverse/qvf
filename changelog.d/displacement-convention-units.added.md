`vibrations` metadata may declare what its displacements are
(`displacement_convention`: mass weighting and normalization) and the masses
behind them (`atom_masses_amu`). The unit vocabulary gains
`angstrom4_per_amu`, `esu2_cm2_e-40` and `l_per_mol_cm`; the specification
states the unit of orbital amplitudes and the units to declare for Raman, ECD
and VCD intensities, and says that they are arbitrary when undeclared. No
`qvf_version` change: archives without the new fields keep their meaning.
