# Synthetic interoperability checks

These checks use models constructed in the tests and public QVF corpus
vectors. Keep source collections, numerical extracts, logs, inventories
and private replay scripts outside this public repository. Use a minimal
synthetic case to demonstrate a format defect. Do not copy data into an
issue or a test, even as inline constants.

With NumPy, pytest and jsonschema installed, run from the project root.

```sh
PYTHONPATH=python python -m pytest -q conformance/book/test_*.py
```

- `test_collection.py` compares linked attempts before taking an energy
  difference. Its external selection describes rejected steps, a restart,
  frozen atoms and a force criterion without proposing new v1 fields.
- `test_science.py` separates partial output from a finished calculation,
  checks selective sampling and exercises orbital and derivative identities.
- `test_periodic.py` distinguishes a weighted mesh from a plotting path
  and checks orbital normalization and the sign of a periodic phase.

For optional exchange tests set PRODUCER_PYTHON and VIEWER_PYTHON to
absolute interpreter paths. The shifted mesh test also needs PySCF in
the QVF environment. Use a private temporary directory for pytest output
because independent producers can add machine metadata.

```sh
PYTHONPATH=python python -m pytest -q -rx conformance/book/exchange.py
```

The tests inspect job arguments without running a calculation. Only
specific known omissions in solvent forwarding and energy plotting are
expected failures. Use `--runxfail` for strict checks.
