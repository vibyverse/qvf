# Install QVF

Install the QVF toolkit to read, write and check QVF archives from Python, from the
command line, or from your own C++, C, Fortran, JavaScript or Rust program.

## Ways to install

| You want to | Install |
|---|---|
| Use the `qvf` command or write Python scripts | The [Python package](#python-package-and-command-line) |
| Link QVF into a C++, C or Fortran program | The [C++ library](#c-library) |
| Read or write archives in Node or a browser | The [JavaScript package](#javascript-package) |
| Use QVF in a Rust program | The [Rust crate](#rust-crate) |

The released vibe-qc, vibe-viewer, vibe-sketcher and vibe-scheduler use their own
pinned version of QVF. You do not need this page to use them.

## What you need

| Part | Requirements |
|---|---|
| Python package | Python 3.9 or later, and Git to install from the tagged source |
| C++ library | CMake 3.16 or later and a C++17 compiler |
| Fortran modules | Also a Fortran compiler; see [Fortran](fortran.md#checked-compilers) |
| JavaScript package | Node 20 or later, or a current browser |
| Rust crate | Rust 1.88 or later |

No part needs a quantum-chemistry program. The toolkit is not yet on PyPI, npm,
crates.io, ConanCenter or the vcpkg registry, so you install it from the source on
[GitHub](https://github.com/vibyverse/qvf).

In the commands on this page, replace `X.Y.Z` with the number of a
[release](https://github.com/vibyverse/qvf/releases).
[Getting started](getting_started.md) has the same command with the number of the
latest release filled in.

## Python package and command line

Create an environment and install the package:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "qvf-writer[numpy,validate] @ git+https://github.com/vibyverse/qvf.git@vX.Y.Z#subdirectory=python"
```

In PowerShell on Windows, activate the environment with
`.venv\Scripts\Activate.ps1`.

The package is named `qvf-writer`. The import and the command are named `qvf`.

### Check the installation

```sh
python -m qvf --version
python -m pip check
```

The first command prints the number of the release. The second reports missing or
conflicting packages. To write and validate a first archive, continue with
[Getting started](getting_started.md#create-read-and-validate-an-archive).

### Options

The core of the package uses only the standard library of Python. The names in square
brackets add optional parts:

| Extra | Adds |
|---|---|
| `numpy` | Numerical writer helpers and array views |
| `validate` | The full JSON Schema checks. The semantic checks always run. |
| `pyscf` | [PySCF adapter](adapters/pyscf.md), from toolkit 0.7.0 |

PySCF has its own requirements for Python and the platform; see the
[PySCF tutorial](tutorials/pyscf-to-qvf.md).

## C++ library

Get the source of a release, then build and install the library:

```sh
git clone --depth 1 --branch vX.Y.Z https://github.com/vibyverse/qvf.git
cd qvf
cmake -S cpp -B build -DQVF_BUILD_TESTS=OFF -DQVF_BUILD_EXAMPLES=OFF \
  -DCMAKE_INSTALL_PREFIX="$PWD/install"
cmake --build build
cmake --install build
```

The library also has the C interface. To add the Fortran modules, set
`-DQVF_FORTRAN=ON`; see [Fortran](fortran.md). The
[library guide](library_guide.md#linking-into-your-project) shows how to link the
library, and how to use it without an installation: as a subdirectory, as a single
header, with CMake `FetchContent`, with Conan or with vcpkg.

## JavaScript package

Build the package in a checkout of the source:

```sh
cd js
npm ci
npm run build
```

Then install it in your project from its path, with `npm install PATH`, where `PATH`
is the `js` folder of the checkout. The
[description of the package](../js/README.md) has examples for Node and the browser.

## Rust crate

Build the crate in a checkout of the source:

```sh
cd rust
cargo build
```

The [description of the crate](../rust/README.md) covers its programming interface and
its own `qvf` command.

## Update

Install the package again with the number of the new release. For the C++ library, the
JavaScript package and the Rust crate, check out the tag of the new release and build
again.

Read the [changelog](../CHANGELOG.md) first. A new toolkit does not change the version
of the archive format by itself. If you exchange archives with a program that pins a
QVF version, keep the version that this program uses; see
[Choose and record the validator](cli.md#choose-and-record-the-validator).

## Remove

```sh
python -m pip uninstall qvf-writer
```

Your archives are not changed. For the C++ library, delete the folder that you gave as
`CMAKE_INSTALL_PREFIX`, if it contains nothing else.

## Next

- [Getting started](getting_started.md): write and check a first archive
- [Command line](cli.md)
- [Troubleshooting](troubleshooting.md)
