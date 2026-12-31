# From a PySCF calculation to a validated QVF archive

Run a small molecular Hartree-Fock calculation with PySCF, export its geometry
and wavefunction to a QVF archive, and check the archive.

**You need:** Python 3.11 to 3.13 on Linux or macOS, with a compatible PySCF wheel.
The QVF reader and writer support Python 3.9 and later, but PySCF has its own
platform and Python requirements. You do not need vibe-qc.

**You get:** the validated archive `h2.qvf`. PySCF does the calculation; QVF stores
and validates the result.

## Install in a fresh environment

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
```

The adapter is part of toolkit 0.7.0 and later. The Python package `qvf-writer` has
the version of the toolkit, 0.12.4 for the latest release. **Before the
publication on PyPI**, install it from the tagged source:

```sh
python -m pip install "qvf-writer[pyscf,validate] @ git+https://github.com/vibyverse/qvf.git@v0.12.4#subdirectory=python"
```

**After the publication**, the equivalent command will be:

```sh
python -m pip install "qvf-writer[pyscf,validate]==0.12.4"
```

The fixed version makes this example reproducible. Toolkit v0.6.0 is older than the
adapter, so that tag does not contain this example. The extra `pyscf` installs PySCF
and NumPy. The extra `validate` enables the full JSON Schema checks; the semantic
checks always run.

## Run the example

Save [pyscf_to_qvf.py](../../python/examples/pyscf_to_qvf.py) in your working
directory, then run it. The source distribution contains it too.

```sh
python pyscf_to_qvf.py h2.qvf
qvf info h2.qvf
qvf validate h2.qvf
qvf-validate h2.qvf
```

The script defines H₂ with a bond of 0.74 Å and the STO-3G basis set, and runs
restricted Hartree-Fock with one thread. It refuses a result that has not
converged. It exports with:

```python
from qvf.adapters.pyscf import write_scf

# mf is the completed PySCF SCF object.
ids = write_scf(mf, "h2.qvf")
```

The script never overwrites an existing file. For a second run, choose another
output file name.

You should see:

```text
qvf-writer 0.12.4
RHF/STO-3G total energy: -1.1167593074 hartree
MO coefficient shape: (2, 2) (orbitals, AOs)
Maximum orbital orthonormality error: ...
Validation: PASS (zero findings); wrote h2.qvf
```

Tiny floating-point differences are normal. The energy is illustrative for this
method, basis set and geometry. It is not a high-accuracy reference for H₂.

The script reads the archive back instead of trusting that the file was written. It
compares the stored energy with the calculation to 1e-12 hartree and checks
`C @ S @ C.T` against the identity to 1e-10. The rows of the coefficients are
molecular orbitals, and the columns are QVF atomic orbitals.

## Inspect and reuse the result

```python
from qvf import Reader

with Reader("h2.qvf") as reader:
    print(reader.raw_manifest["provenance"])
    coefficients = reader.get("wf").coefficients().numpy()
    metadata = reader.json("wf", "mo_metadata")
    print(metadata)
```

The archive contains the geometry, basis set, orbital coefficients, energies and
occupations, overlap and density matrices, population analyses, a job specification
and the PySCF provenance. It uses the AO order and normalization of QVF, which the
adapter documents. Do not compare raw coefficients with PySCF arrays without that
mapping. A viewer that supports QVF can open this archive; which fields it shows
depends on its version.

## Limits

This example covers molecular RHF. It does not establish support for periodic or
complex wavefunctions.

## Next

- [PySCF adapter](../adapters/pyscf.md): DFT, open shells, excited states and NTOs
- Cite PySCF for the calculation and QVF for the archive format. The citation data
  of QVF are in [CITATION.cff](../../CITATION.cff).
