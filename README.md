<!-- attribution -->

_Created and maintained by Dr. Michael F. Peintinger._

<a id="qvf--a-standalone-archive-format-and-toolkit"></a>

# QVF

Store a structure, a calculation request and the results of a quantum-chemistry
calculation in one file that other programs can read. **QVF** (`.qvf`, *Quantum
Visualization Format*) is an archive format based on ZIP, with a toolkit to write,
read, edit and validate it.

One archive holds structures, job requests, scalar fields, spectra, bands,
trajectories, wavefunctions, provenance and viewer hints, and a program can read any
part of it directly. It replaces a scatter of Cube, XYZ, Molden, XSF, log and
program-specific sidecar files.

**Any** quantum-chemistry program can write valid `.qvf` archives with this toolkit,
without vibe-qc. Among the Vibyverse programs (vibe-qc, vibe-viewer, vibe-sketcher and
vibe-scheduler), QVF is the standard format that they read, write and hand to each
other; see [Governance](GOVERNANCE.md#qvf-in-the-vibe-qc-family). The license is
**Apache-2.0** (see `LICENSE`), so proprietary and open-source programs can both link
to the toolkit.

## Where to start

- **Installation:** [Install QVF](docs/installation.md) for Python, the command line, C++,
  C, Fortran, JavaScript and Rust.
- **First archive:** [Getting started](docs/getting_started.md) installs a tagged
  source, writes, reads and validates an archive, and prepares a calculation request.
- **Existing application:** the [integration guide](docs/integration_guide.md).
- **What each program supports and keeps:** the
  [family workflow](docs/family_workflow.md).
- **Problems:** [Troubleshooting](docs/troubleshooting.md).
- **Citation and license:** [How to cite](docs/citing.md) and [License](docs/license.md).

## Version

The latest tagged toolkit, **0.12.4**, implements **QVF v1** (`qvf_version = 1`). It
includes:

- streaming C++ and Python APIs, the complete C ABI, optional Fortran bindings, a Rust
  crate and a JavaScript writer
- one command line, and converters for cube, XYZ, XSF, PDB, CIF, mmCIF, VASP, Quantum
  ESPRESSO, FHI-aims, Molden and Gaussian fchk
- the PySCF adapter, and job preparation that keeps drawings
- local Conan packaging and a vcpkg overlay port

The [release notes](CHANGELOG.md) track changes of the toolkit separately from the
archive format. For example, 0.12.0 added a JavaScript reader for the suite manifest,
and 0.12.1 corrected the setup and workflow guides. Both read QVF v1. The
`qvf_version` of an archive identifies only the format. To reproduce a calculation,
check which toolkit version the application pins.

<a id="whats-in-here"></a>

## Contents of the repository

| Path | What it is |
|------|-----------|
| [`spec/qvf-format-spec.md`](spec/qvf-format-spec.md) | The standalone, normative QVF format specification. |
| [`spec/qvf_manifest.schema.json`](spec/qvf_manifest.schema.json) | The machine-readable JSON Schema for `manifest.json` (single source of truth). |
| [`spec/vibyverse-suite-spec.md`](spec/vibyverse-suite-spec.md), [`spec/vibyverse_suite.schema.json`](spec/vibyverse_suite.schema.json) | The manifest of a combined Vibyverse installation (`vibyverse.suite/1`) and its JSON Schema. |
| [`spec/file-type/`](spec/file-type/) | The `.qvf` file-type declarations every program copies: the macOS UTI (`com.vibe-qc.qvf`) and the freedesktop.org media type (`application/vnd.vibe-qc.qvf+zip`). |
| [`python/qvf/`](python/qvf/) | Python streaming **writer**, lazy typed **reader**, **editor** and **validator**. The core uses the standard library; NumPy is optional. |
| [`python/qvf_writer.py`](python/qvf_writer.py), [`python/qvf_reader.py`](python/qvf_reader.py) | Compatible top-level imports for existing applications. |
| [`python/vibyverse_suite.py`](python/vibyverse_suite.py) | The reference reader that finds and validates a Vibyverse installation. Each program vendors it unchanged ([guide](docs/vibyverse_suite.md)). |
| [`js/vibyverse_suite.cjs`](js/vibyverse_suite.cjs) | The same reader for Node and the Electron main process, with the same verdicts. The desktop programs vendor it unchanged ([guide](docs/vibyverse_suite.md#the-javascript-reader)). |
| [`cpp/`](cpp/) | Zero-dependency C++17 streaming writer, lazy reader, validator and editor. Existing `qvf::QvfWriter` calls remain supported. |
| [`cpp/include/qvf/qvf_c.h`](cpp/include/qvf/qvf_c.h) | C ABI 1 for all canonical kinds, reading, validation and editing; static or shared-library builds. |
| [`docs/kinds.md`](docs/kinds.md) | Generated kind catalog: members, fields, payloads, fixed units and a corpus example for every canonical kind. |
| [`docs/library_guide.md`](docs/library_guide.md) | How to build, link and call both writers. |
| [`docs/family_workflow.md`](docs/family_workflow.md) | A job that you can run across vibe-qc, vibe-scheduler, vibe-viewer and vibe-sketcher, with the limits of each consumer and a portable example. |
| [`docs/orca_integration.md`](docs/orca_integration.md) | Worked mapping from a program's data (GBW-style wavefunction, spectra, properties) onto QVF sections. |
| [`GOVERNANCE.md`](GOVERNANCE.md) + [`registry.json`](registry.json) | How QVF is stewarded, versioned and developed, as an open standard created and stewarded by vibe-qc. The registry lists the canonical kinds and the vendor namespaces. |
| [`conformance/`](conformance/) | Golden corpus and runner, so that any producer or consumer can certify itself. |
| [`ROADMAP.md`](ROADMAP.md) | Plan in phases for the format and the library, and the entry point to the planning documents below. |
| [`docs/format_review.md`](docs/format_review.md) | Coverage matrix, defects, additive proposals, and the v2 ledger. |
| [`docs/library_design.md`](docs/library_design.md) | Target architecture of libqvf: container, model, validation, facades, bindings. |
| [`docs/work_packages.md`](docs/work_packages.md) | Implementation briefs (WP-nn) with a Definition of Done. |

<a id="60-second-python-example"></a>

## Python example

Install from the tagged source. You need Python 3.9 or later and Git. The package is
not on PyPI yet; this is planned. The distribution is named `qvf-writer`, and the import
and the command are named `qvf`.

```sh
python -m pip install "qvf-writer[numpy,validate] @ git+https://github.com/vibyverse/qvf.git@v0.12.4#subdirectory=python"
```

From an existing checkout, use `python -m pip install './python[numpy,validate]'`.
That installs the source you checked out. This example uses the streaming API and an
illustrative geometry; it does not claim a completed calculation.

```python
from qvf import Reader, Writer

with Writer("h2o.qvf", program="example", version="1.0",
            calculation="water geometry") as writer:
    writer.add_structure([
        {"symbol": "O", "position": [0.0, 0.0, 0.1173], "atomic_number": 8},
        {"symbol": "H", "position": [0.0, 0.7572, -0.4692], "atomic_number": 1},
        {"symbol": "H", "position": [0.0, -0.7572, -0.4692], "atomic_number": 1},
    ])

with Reader("h2o.qvf") as reader:
    assert reader.validate()["ok"]
    print(reader.json("structure", "structure")["atoms"])
```

<a id="60-second-c-example"></a>

## C++ example

```cpp
#include "qvf/qvf.hpp"

int main() {
    qvf::QvfWriter w({"my-code", "1.2.3", "h2o/rhf/sto-3g"});
    w.add_structure({
        {"O", 8, {0.0, 0.0, 0.1173}},
        {"H", 1, {0.0, 0.7572, -0.4692}},
        {"H", 1, {0.0, -0.7572, -0.4692}},
    });
    qvf::Spectrum ir;
    ir.frequencies = {1595.0, 3657.0, 3756.0};
    ir.intensities = {67.0, 5.0, 42.0};
    w.add_spectrum("spectra.ir", ir);
    w.write("h2o.qvf");
}
```

Build it:

```sh
cmake -S cpp -B build && cmake --build build
./build/write_h2o
```

You can also skip the build and vendor the **single header** `cpp/qvf_single.hpp`
(STB style): put `#define QVF_IMPLEMENTATION` in one `.cpp` file and `#include` the
header. C, Fortran, Rust and Julia can use the stable **C ABI** in
`cpp/include/qvf/qvf_c.h`. See the [library guide](docs/library_guide.md).

<a id="design-principles-why-qvf-looks-the-way-it-does"></a>

## Design principles

1. **One shareable file:** a calculation travels as one `.qvf` file.
2. **Random access:** a consumer reads only the members it needs. A viewer that shows
   only the structure never loads a density grid of 500 MB.
3. **Typed payloads:** every member declares its format, dtype, shape and a sha256
   checksum.
4. **Stable vocabulary:** common data uses canonical section kinds (`structure`,
   `volume.density`, `bands`, `spectra.ir`, …).
5. **Partial support:** a consumer can support a subset of the kinds and still open the
   file. Unknown vendor sections are reported and never misinterpreted.
6. **Producer neutrality:** `source.program` names any program. The core kinds are not
   specific to vibe-qc.

## Conformance

Run the bundled validator on every archive you write:

```sh
python -m qvf validate h2o.qvf --json  # non-zero exit on error
```

Every finding has a stable code (`E_SHA256_MISMATCH`, `W_ORPHAN_MEMBER`, …) from
Appendix B of the specification. The Python, C++ and JavaScript validators share these
codes. The [`conformance/`](conformance/) suite certifies both directions: a golden
corpus that every consumer must decode, and a negative corpus with one archive per
validation rule, which every validator must reject with the expected code.

A conforming producer must satisfy the checklist in
[`spec/qvf-format-spec.md`](spec/qvf-format-spec.md) § "Producer conformance".

<a id="vibyverse-names"></a>

## Names and compatibility

The other programs are now named **vibe-viewer**, **vibe-sketcher** and
**vibe-scheduler**. Their former names (vibe-view, vibe-sketch and vibe-queue) are
deprecated. QVF and vibe-qc keep their names, and the command of vibe-scheduler remains
`vq`. Package names, Python imports and the identifiers in archives and schemas are
unchanged. Examples that use `vibe-view` or `vibe-sketch` rely on the compatible command
aliases; updated installations also provide `vibe-viewer` and `vibe-sketcher`. The
website of all programs is [Vibyverse](https://vibyverse.com).

## Reference consumer

The reference GPU viewer for `.qvf` is **vibe-viewer**, one of the Vibyverse programs.
Use the reference validators of QVF to check the format contract. Viewers and runners
support different subsets of the sections; the
[family workflow](docs/family_workflow.md) shows the supported path for a single job and
the current limits of each consumer.

## Local source archives

Run `scripts/make_archive.sh` from a clean, committed, standalone Git checkout. You need
Git and Python 3. The archive contains only the committed tree. Untracked files, caches
and the Git history are never copied. The builder checks the committed schema and the
generated single header, and it fails if they are out of date. Then refresh and commit
them, and try again.

The archives stay in `dist/`, or in the directory you name with `--output-dir DIR`.
Publication uses separate operator tooling with a destination that is selected
explicitly.

## History

This repository begins at the commit below. Development before that point took place in
a private monorepo, which is retained privately; the history was deliberately not
transferred.

Copyright (c) 2026 Michael F. Peintinger and vibe-qc contributors.
