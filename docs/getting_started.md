# Getting started with QVF

Write your first QVF archive, read it back, check it and turn it into a
calculation request. A QVF archive carries a geometry, calculation requests and
results in one file.

**You need:** Python 3.9 or later and Git. You do not need a quantum-chemistry
program.

**You get:** the archive `h2.qvf` with a hydrogen molecule, and `h2-job.qvf` with
a request for a calculation.

<a id="install-a-known-toolkit"></a>

## Install the toolkit

The latest release is **QVF toolkit v0.12.4**, which uses **format version 1**.
Install its tagged source:

```sh
python -m venv .venv
# POSIX shells; on Windows use .venv\Scripts\Activate.ps1 in PowerShell.
. .venv/bin/activate
python -m pip install "qvf-writer[numpy,validate] @ git+https://github.com/vibyverse/qvf.git@v0.12.4#subdirectory=python"
python -m qvf --version
```

The released baseline for vibe-qc 0.18, vibe-sketcher 0.6, vibe-viewer 3.0 and
vibe-scheduler 1.0 remains **v0.6.0**. To match it, use `@v0.6.0` in the same
command. Adopting 0.12.4 in these programs is a separate step.

The package is not on PyPI yet; this is planned. The distribution is named
`qvf-writer`, and the import and the command are named `qvf`. The core reader, the
editor and the raw-buffer writer use only the standard library. The extra `numpy`
adds numerical writer helpers and array views, and `validate` adds JSON Schema
checks.

If you already have a checkout, install it from the repository root:

```sh
python -m pip install './python[numpy,validate]'
git rev-parse HEAD
python -m qvf --version
```

Do not switch a shared checkout only to run an example. A development checkout
can report the previous release version although its code is newer. Record the
tag, the commit or the package hash together with the validation result; see
[Choose and record the validator](cli.md#choose-and-record-the-validator).

| Need | Use |
|---|---|
| Exchange between the released programs, job preparation, standard readers and writers | The consumer's pinned v0.6.0 toolkit |
| PySCF adapter, broader Molden conversion, new reaction-energy or biomolecular fields | Toolkit v0.7.0 or later and its [release notes](../CHANGELOG.md#070---2026-11-05); adopt in consumers only after they pin a compatible release |
| Energy decomposition analyses (`energy_decomposition`, provisional) | Toolkit v0.8.0 or later and its [release notes](../CHANGELOG.md#080---2026-11-15); the `kinetic`, `coulomb` and `residual` terms need v0.8.1 ([release notes](../CHANGELOG.md#081---2026-11-28)); adopt in consumers only after they pin a compatible release |
| Build or embed C++, C or Fortran | [Library guide](library_guide.md), [C ABI](c_api.md), [Fortran](fortran.md) |
| Inspect an archive in a browser or JavaScript application | [JavaScript reader](library_guide.md#javascript-reader) |

## Create, read and validate an archive

Save this as `example.py`. It writes an illustrative H₂ geometry with
coordinates in Å. It does not run a calculation, and it does not invent result
energies.

```python
from qvf import Reader, Writer

with Writer("h2.qvf", program="example", version="1.0",
            calculation="hydrogen geometry") as writer:
    writer.add_structure([
        {"symbol": "H", "atomic_number": 1, "position": [0.0, 0.0, 0.0]},
        {"symbol": "H", "atomic_number": 1, "position": [0.0, 0.0, 0.74]},
    ])

with Reader("h2.qvf") as reader:
    report = reader.validate()
    assert report["ok"], report
    atoms = reader.json("structure", "structure")["atoms"]
    assert len(atoms) == 2
    print(atoms)
```

Run it:

```sh
python example.py
```

It writes `h2.qvf` and prints the two atoms.

Look at the archive with the command line:

```sh
python -m qvf info h2.qvf
python -m qvf cat h2.qvf structure structure
python -m qvf validate h2.qvf --json
```

When the `with` block of the writer ends, it writes the manifest and closes the
archive. Keep the reader open while you use lazy section views. Opening a reader
checks the container; `validate()` also reads and checks the payloads.

A **section** has an ID and a kind. Its **members** hold the JSON or binary
payloads. Here `structure` is both the ID of the section and the role of its JSON
member. These are two separate names, and neither is a file name in the archive.

## Prepare a calculation request

Turn the same geometry into a pending request. The original members do not
change:

```sh
python -m qvf prepare-job h2.qvf --output h2-job.qvf --job-type molecular \
  --method rhf --task single_point --basis sto-3g --no-functional
python -m qvf validate h2-job.qvf --json
```

`--no-functional` records JSON null, because Hartree-Fock takes no density
functional. The charge defaults to 0 and the multiplicity to 1; give both for ions
and radicals. This step does not submit or run the request. The
[family workflow](family_workflow.md) covers submission, the return of results,
how drawings from vibe-sketcher are kept, inspection in vibe-viewer, and the limits
of transport with vibe-scheduler.

The command needs a new output path. Keep accepted source archives and their
hashes, and create a new file when you change a document. The library's `Writer`
creates its target and can replace an existing file. `Editor` updates an archive
in place on purpose; see [Python package API](library_guide.md#python-package-api).

<a id="add-results-deliberately"></a>

## Add results

- Choose existing kinds from the [kind catalog](kinds.md), and map the data of your
  program with the [integration guide](integration_guide.md).
- Set explicit structure and wavefunction references if an archive contains
  several geometries or orbital sets.
- Store the actual source program, method, basis set and convergence status. Keep an
  SCF reference separate from a correlated or excited-state result.
- For wavefunctions, check the primitive normalization, the AO order and the
  spherical signs in Appendix A. In the QVF coefficient array `[n_mo, n_ao]`, the AO
  indices are columns.

Validation cannot prove that the orbitals reproduce the values of a program, and
it cannot establish scientific correctness.

## If something goes wrong

| Finding or symptom | Next step |
|---|---|
| `E_SHA256_MISMATCH` | Compare with the original file from the program that wrote it. Do not repair an accepted archive by silently changing its hash. |
| `E_REF_UNRESOLVED` | Check section IDs, kinds and state indices; add the referenced section. |
| `E_NORMALIZATION` | Check primitive coefficients, AO ordering and the overlap convention in Appendix A. |
| Valid archive, but no display or an unsupported job | Check that consumer's supported kinds and operations; a valid format alone does not promise support. |
| An older validator rejects a field that the producer's pinned version accepts | Run the pinned validator and record the identity of both. Do not change source data to fit the older schema. |

## Next

- [From a PySCF calculation to a validated QVF archive](tutorials/pyscf-to-qvf.md)
- [Command line](cli.md): exit statuses, resource limits, comparison and archive
  maintenance with an explicit output
- [Specification](../spec/qvf-format-spec.md): the normative contract
