# Optional Pauli spinors for wavefunction.bloch

This is a proposal for a noncritical extension, version 1. Readers can continue to display the
scalar reference independently. The core schema does not change.

The scalar parent's `mo_metadata.x_spinor` records version 1, basis `Cartesian Pauli up/down`, the
positive band count, `scalar_reference = true`, source and linked section ID. The linked
`x_vibyverse.spinors` section names the parent in `x_parent`. It shares the ordered spatial AO
basis, lattice, coordinates, k points, normalized integration weights and gauge. A trajectory uses a
separate pair of sections for every electronic frame.

The binary members use little-endian float64.

- `x_spinor_coefficients` has axes k point, band, spin, AO and complex part. Spin is ordered up then
  down. Complex components are ordered real then imaginary.
- `x_spinor_energies` has axes k point and band. Energies are in hartree.
- `x_spinor_occupations` has the same two axes. Occupations range from zero to one before k
  weighting. The weighted sum must match the electron count when supplied.

Pass `qvf.spinors.Spinors(coefficients, energies, occupations)` as the optional spinors argument to
add_wavefunction_bloch. The Python coefficient array is complex with shape (nk, nbands, 2, nao). Use
`qvf.spinors.read(reader, parent_id)` to validate and reconstruct the arrays. An absent link returns
None. A malformed link or payload fails validation. See python/tests/test_spinors.py for an
executable example and rejection cases. The extension requires NumPy. Scalar reference orbitals are
not spinor orbitals.
