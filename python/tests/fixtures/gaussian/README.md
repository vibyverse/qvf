# Formatted checkpoint written by Gaussian 16 (cut down)

`Mo4OCl4-sp-cut.fchk` is cut from a formatted checkpoint written by
Gaussian 16 (`ES64L-G16RevA.03`): the [MoOCl4]2- anion, RB3LYP single point
with a general basis and effective core potentials on Mo and Cl. It is the
only fchk fixture of this repository that a Gaussian program wrote; the
others are synthetic (`python/tests/fchk_fixtures/`) or PySCF exports made
in the tests.

It tests two things in `test_convert_fchk.py` (#40): Gaussian 16 writes the
label `Force Field` twice (once with the atom data, once with the ONIOM
layer data, both `I 0`), which must not refuse the file; and the file has
ECPs (`Nuclear charges` below the atomic numbers and fourteen `ECP-`
fields), which the import refuses with that reason.

## Source and changes

Source: the cclib project, https://github.com/cclib/cclib, file
`data/FChk/basicGaussian16/Mo4OCl4-sp.fchk` at commit
`1ed6fb7b7d0b95f2767c12071e22841e18bb845e`
(SHA-256 of the original `db0e52ae589e9ab9c6284acdfd33fc76e0d0b051fdb6713211fbd9b16b6bd0e7`).

Removed, each as a whole field (header line and values), to bring the file
from 165 kB to 21 kB: `ILSW`, `RLSW`, `Alpha MO coefficients`,
`Orthonormal basis`, `Total SCF Density`, `ClPar Read BitMap`,
`ClPar Default BitMap`, `ClPar Int Params` and `ClPar Real Params`. Nothing
else was changed: the title and method lines, the other 104 fields, their
order and their values are those of the original. Without its orbitals and
density the file is not a complete wavefunction; it serves the parser and
the refusal only. It holds no path, host or user name.

## License

cclib is distributed under the BSD 3-Clause License:

```
BSD 3-Clause License

Copyright (c) 2024, the cclib development team
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the copyright holder nor the names of its
  contributors may be used to endorse or promote products derived from
  this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
