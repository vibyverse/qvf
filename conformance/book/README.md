# Introduction to Quantum Chemistry · archive qualification

[Requirements](requirements.csv) joins the three volumes to the [chapter inventory](inventory.csv)
by volume and chapter. [Reference values](observables.json) join on series and case
name. The [coverage and adoption guide](../../docs/book_interoperability.md)
explains the evidence limits. These are additional scientific checks. They do
not impose textbook chemistry on another producer.

## Scope and refresh

The source snapshot is edition repository commit `e5a8ae4`. The inventory
counts tracked QVF paths once each, including supplements and repeated files
under distinct paths. Ignore untracked build outputs. For the calculation
index only, count every file by suffix after checking its SHA-256. A dash
means no indexed series or chapter supplement. Diagnostic QVFs with a
volume and chapter are counted separately under `diagnostics`. Other unindexed material is
grouped by top-level directory. A missing count means zero in this census.
Each kind or provenance key counts archives containing it, regardless of
section multiplicity. `producer=` counts source.version, `format=` counts
qvf_version. The Python validator at 0b0aba7 used schema blob b73889c4.
A producer version equal to a toolkit version need not identify the toolkit.

Run in the QVF checkout with Python 3.11+, NumPy, jsonschema and pytest.
The public checks require no original files. The optional checks additionally
use ASE and an existing source checkout selected through BOOK_ROOT.

```sh
export PYTHONPATH=python
python -m pytest -q conformance/book/test_*.py
python conformance/book/inventory.py "$BOOK_ROOT" | diff -u conformance/book/inventory.csv -
python -m pytest -q conformance/book/replay.py
```

For the independent consumer, set LIH to a temporary output path outside
both repositories and VIEWER_PYTHON to the Viewer interpreter.

```sh
PYTHONPATH=python:conformance/book python -c 'import os, test_science as t; t.write_lih(os.environ["LIH"])'
PYTHONPATH= "$VIEWER_PYTHON" conformance/book/viewer.py "$BOOK_ROOT" "$LIH"
```

### Cross-project replay

Use a QVF interpreter with PySCF, NumPy, pytest and jsonschema. Set
PRODUCER_PYTHON to the vibe-qc interpreter, VIEWER_PYTHON to the Viewer
interpreter and BOOK_ROOT to the existing book checkout. Use absolute
paths. Each subprocess imports its own installed libraries.

```sh
PYTHONPATH=python python -m pytest -q -rx conformance/book/exchange.py
```

The tests use temporary synthetic inputs and selected numerical arrays
from the book. Keep the output private
because producer metadata can identify the host. The tests inspect rerun
arguments without executing a job. In particular, `test_periodic_request`
passes a 2 × 3 × 4 mesh through job preparation to the periodic runner. The shifted mesh uses
synthetic orthonormal orbitals in a PySCF KUHF object. PySCF evaluates
the atomic orbitals at five points. Viewer independently evaluates all
eight k, spin and band combinations on the matching grid. The comparison
includes the two-cell normalization and the complex phase at both ends.

The companion check requires producer support for #2987. It passes
temporary numerical extracts of both Fe geometries through the link
checker with reversed storage order. Only the in-memory test supplies
a hypothetical Γ label. Source archives remain unchanged.

Use a producer with the fixes for #2091 and #2116 to run
`test_producer_evidence`. This passes a two-electron LiH model and two
iteration records through the producer, reference reader and Viewer.
The installed 0.19.15 predates those fixes. To check a newer producer
against the typed solvent request and electron counts, run

```sh
PYTHONPATH=python python -m pytest -q --runxfail conformance/book/exchange.py -k 'attempt or rerun or producer_evidence'
```

Two known omissions have dedicated expected failures. A missing solvent
argument or missing plotted binary energy alone triggers that result.
Other read failures and numerical mismatches fail normally. Add
`--runxfail` for strict adoption checks. A corrected runtime must pass
both cases before claiming support.

On refresh, review count changes, chapter joins, source versions, failures
and private strings before replacing the CSV. Keep old diagnostic values
identifiable. Compare numerical projections to the originals with replay.py.
Publish only the selected numbers, element and method labels and expected
section names. Never copy logs, whole inputs or raw book archives here.

## Fixture contract

The 21 JSON entries are numerical projections of vibe-qc 0.19.15 v1
archives. `sections` lists the original kinds. All 21 must pass full
validation and repack without modifying the manifest or any member bytes,
including vendor data. The optional replay checks this and the recorded
SCF energies in hartree. A null stability value means absent. The
stability strings reproduce producer claims, independent of review.
No guarantee extends to an untested consumer.

| Cases | Scientific check and independent evidence |
|---|---|
| water, water_pbe | RHF and PBE at their own bases. Compare SCF totals with source provenance. Do not compare these as a matched basis pair. |
| CH2_uhf, OH_uhf, O2_uhf | Alpha then beta electron occupations and spin expectation. CH₂ also has an independent repeat. |
| h2_R0.80_rhf, h2_R3.00_rhf | A stable and an unstable restricted reference can both validate. |
| water_freq, ch2o_hf_tda | Frequencies in inverse cm. Each raw line holds eV, oscillator strength and length dipole in atomic units. Recompute the strength before broadening. |
| dimer_gas, dimer_water, cp_* | Solvent and ghost-basis comparisons. Job identity is checked against the input sidecars. Keep corrected and uncorrected subtractions separate. |
| neb_pt_F | Nine ordered image energies in hartree. The maximum is an image, with no saddle verification implied. |
| si1–3, lih_rhf_k222 | Unweighted occupations and eigenvalues in hartree per k. LiH additionally keeps the cell in Å, fractional reciprocal points, basis and real/imaginary coefficient pairs. The writer projects these to provisional Bloch v1. Viewer checks both layouts. |
| test_full_mesh_identity, test_silicon_requests | Check all 17 silicon meshes against the TOML requests. Compare fractional coordinates modulo reciprocal translations and reject duplicate samples. |
| test_chain_reference, test_chain_curves, test_chain_viewer | Compare the analytical two-site bands and integrated DOS with both original CSV files. Viewer reads the path and the Fermi-relative grid separately. |
| test_correlation_ledger, test_correlation_programs | Match 98 archived energy totals by digest. Check eight printed hydrogen CI and MP2 points and both water spin components. |
| test_counterpoise_centres | Compare ordered coordinates and basis elements across the complex and fragments. Use separate nuclear counts for the two complementary ghost masks. |
| test_bloch_metric | Analytic s/p Gaussian overlaps with positive lattice phase. Compare spin and band axes, reject paths as meshes and distinguish finite cutoff normalization from convergence. |
| test_retained_steps | A digest-linked external selection records the rejected step and repeated restart. Compare free gradients with the stop criterion. |
| test_matched_collection, test_swapped_reference | Synthetic water and slab attempts. Require digest, role, series, exit, settings, geometry and cell agreement before subtraction. |
| test_slab_energy | Replay internal and free energies for both Fe sites. Compare the companion GTO density against every restart block independently for each spin. |
| test_historical_conflicts | Check all 25 ECP count errors against cores and occupations. Write only the 34 iteration rows of the five rejected histories into scratch projections with namespaced diagnostics. Check four cyclic cell and energy conventions. |
| test_midpoint, test_adsorption | Signed fragment samples and two console subtractions are scalar evidence only. No original archive is claimed for a lost endpoint. |
| test_diagnostic_digests, test_stability_trials, test_broken_symmetry, test_stability_viewer | Verify 288 diagnostic digests. Check the restricted verdicts, both unrestricted starts, orbital overlap, spin populations and fixed-correction estimates. Viewer uses the complementary virtual projection. |
| test_slab_refinements, test_local_derivative | Project the five independent slab optimizations into temporary trajectories. Compare free gradients with central differences at the same endpoint. Keep cutoff crossings and changes of reference visible. |
| test_gradients, test_sampling | Replay archived ASE trajectories, water CSV and methanol XYZ. Generated trajectory projections must validate and retain numerical associations through extXYZ. |
| test_partial_optimization, test_selective_md | Synthetic qvf-conformance/1 v1, trajectory only. Read back status, gradients or nonuniform times. A failed job validates, its truncated container fails. |
| test_metric, test_compatibility | Reuse the frozen overlap and negative/legacy vectors with their adjacent expected files. Require the withdrawn-version warning, wrong-size, missing-manifest and byte-order errors. |

Class numbers in requirements.csv denote specification (1), schema or
registry (2), reference implementation (3), reader/writer (4), producer
(5), interpretation (6), insufficient validation (7), migration (8),
documentation/adoption (9), historical loss (10) and existing capability
requiring qualification (11). Multiple causes can coexist. An issue number
is a QVF tracking link, including umbrella #1. Application defects stay in
their own trackers. Milestones next and phase4 mean Next toolkit - adoption
readiness and Ecosystem adoption - Phase 4. Pending means the **first
verified release for the particular scientific check** is unknown. A
source commit, a program version or the presence of a schema field
cannot establish that release.
