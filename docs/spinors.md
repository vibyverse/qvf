# Optional Pauli spinors for wavefunction.bloch

This is a proposal for a noncritical extension, version 1. Readers can continue to display the
scalar reference independently. The core schema does not change.

The scalar parent's `mo_metadata.x_spinor` records version 1, basis `Cartesian Pauli up/down`, the
positive band count, `scalar_reference = true`, source and linked section ID. The linked
`x_cp2k.spinors` section names the parent in `x_parent`. It shares the ordered spatial AO
basis, lattice, coordinates, k points, normalized integration weights and gauge. A trajectory uses a
separate pair of sections for every electronic frame.

New archives use the noncritical `x_cp2k` namespace, version `1.0`. The reader and validator
also accept the earlier `x_vibyverse.spinors` kind with exactly the same payload and checks.
The writer emits only the new kind. No conversion of existing archives is required. Other
extension kinds retain their own namespaces.

The binary members use little-endian float64.

- `x_spinor_coefficients` has axes k point, band, spin, AO and complex part. Spin is ordered up then
  down, the +1 and −1 eigenstates of the Pauli matrix σ_z. The quantization axis is the
  Cartesian +z axis of the structure, independent of the lattice vectors and k point. The x
  and y spin axes follow the same right-handed Cartesian frame. Complex components are
  ordered real then imaginary.
- `x_spinor_energies` has axes k point and band. Energies are in hartree.
- `x_spinor_occupations` has the same two axes. Occupations range from zero to one before k
  weighting. The weighted sum must match the electron count when supplied.

Pass `qvf.spinors.Spinors(coefficients, energies, occupations)` as the optional spinors argument to
add_wavefunction_bloch. The Python coefficient array is complex with shape (nk, nbands, 2, nao). Use
`qvf.spinors.read(reader, parent_id)` to validate and reconstruct the arrays. An absent link returns
`None`. A malformed link or payload fails validation. The Python `qvf validate` command
performs these checks at levels `references` and `all` (the default), without NumPy.
The writer and array reader require NumPy. Checks cover links, tensor dimensions, finite
values, nonzero occupied states, occupations and weighted electron counts. Neither normalization
nor mutual orthogonality of spinor bands is checked. These require the AO overlap metric.
The scalar orbitals remain a separate reference. See `python/tests/test_spinors.py` for examples.
