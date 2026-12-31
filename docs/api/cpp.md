# C++ and C API reference

Look up the declarations of the public headers in
[`cpp/include/qvf/`](../../cpp/include/qvf/). Doxygen generates this reference from
[`cpp/Doxyfile`](../../cpp/Doxyfile) when the site is built:

**[Open the C++ and C API reference](cpp-reference/index.html)**

It covers:

- the C++ library: `qvf::Writer`, `qvf::Reader`, `qvf::Editor`, the typed manifest
  model, validation, units and the generated typed kinds
- the C ABI 1 header [`qvf_c.h`](../../cpp/include/qvf/qvf_c.h)

The headers document their declarations with plain comments. An input filter
(`scripts/doxygen_filter.py`) passes them to Doxygen without changing a header.

The [library guide](../library_guide.md) shows how the C++ pieces fit together, and
the [C ABI guide](../c_api.md) covers the C functions and their ownership rules.
Where a comment is shorter than the [specification](../../spec/qvf-format-spec.md),
the specification is normative.
