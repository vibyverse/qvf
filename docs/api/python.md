# Python API reference

Look up the public classes and functions of the `qvf` package.
[mkdocstrings](https://mkdocstrings.github.io/) generates this page from the
docstrings in [`python/qvf/`](../../python/qvf/). It reads the sources statically
and does not import the package. The [library
guide](../library_guide.md#python-package-api) explains how the pieces fit together.
Where a docstring is shorter than the
[specification](../../spec/qvf-format-spec.md), the specification is normative.

`import qvf` exposes `Writer`, `Reader`, `Editor`, `Tensor`, `Limits`, `Manifest`,
`Section`, `MemberSpec`, `Source`, `Lattice`, `GridSpec`, `validate`,
`validate_qvf`, `FINDING_CODES`, `QvfWriter`, `QvfReader` and `__version__`. Each is
documented below under the module that defines it. Names that start with an
underscore are internal and not listed.

The optional PySCF adapter, `qvf.adapters.pyscf` (the `pyscf` extra), follows the
package modules; the [PySCF adapter guide](../adapters/pyscf.md) shows how to use
it. It is part of the 0.7.0 package and is not part of the v0.6.0 package.

::: qvf.writer

::: qvf.reader

::: qvf.kinds

::: qvf.editor

::: qvf.model

::: qvf.validate

::: qvf.units

::: qvf.convert

::: qvf.jobs

::: qvf.operations

::: qvf.conformance

::: qvf.adapters.pyscf

The xTB exporter uses only the standard library. The [xTB guide](../adapters/xtb.md)
describes it. It is available from the development source.

::: qvf.adapters.xtb

::: qvf.adapters.xtb_run

## Compatibility writer

`QvfWriter` is the original writer. It remains supported. You can also import it as
`qvf.QvfWriter` and through the `qvf_writer` compatibility module.

::: qvf._legacy_writer.QvfWriter
