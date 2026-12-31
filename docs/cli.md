# QVF command line

Inspect, check, compare, convert and maintain QVF archives with the `qvf` command.
It uses the reference Python library.

Install it from the toolkit checkout with `pip install './python[validate]'`. The
`validate` extra enables the full JSON Schema checks. These commands do not need
NumPy. `python -m qvf` works identically, and the original
`qvf-validate [--json] FILE` stays available.

```sh
qvf info result.qvf
qvf validate result.qvf --json
qvf cat result.qvf
qvf cat result.qvf structure structure
qvf extract result.qvf rho data --output density.bin
qvf diff before.qvf after.qvf --atol 1e-8 --rtol 1e-6
qvf repack result.qvf --output compact.qvf --compression deflate
qvf schema > manifest.schema.json
qvf conformance conformance/corpus
```

- `info` displays section IDs and kinds, member roles and archive paths, formats,
  tensor shapes and uncompressed sizes. `--json` also includes compressed sizes. It
  reads only the manifest and the central directory.
- `cat` prints the manifest if you give no section and member. If you give both, it
  decodes that one JSON member.
- `extract` writes the exact bytes of one declared member to an explicit new file.
  This includes opaque logs, images and little-endian tensors. It checks sizes, CRC
  and SHA-256 before it publishes the file.

| Exit status | Meaning |
|---|---|
| **0** | Success, or the archives are equal |
| **1** | Failed validation, differing archives or failed conformance |
| **2** | Usage error or operational error |

**Output files must be new.** `extract`, `repack`, `scrub` and `prepare-job` refuse
existing paths, including the input and symlinks. They write a temporary file next
to the destination and publish it without replacing a destination that was created
in the meantime. A partially verified extraction or archive rewrite is discarded. No
command edits an input archive in place.

**Validation reports** include `validation_context`: the archive format and the
stated schema URI, the version of the reader or toolkit that ran, the ID and SHA-256
of the selected bundled schema, and whether schema checking ran. The URI in the
archive is informational; it does not select or download a schema.

Format version 1 is not toolkit release 0.1: compatible toolkit releases can carry
different schema additions. If one version rejects an archive that another accepts,
compare the producer's pinned validator and schema digest. An unsupported
archive format is an `E_VERSION` error. Other schema violations remain errors; they
are not presumed to be version mismatches.

A null `basis` or `functional` in `job.spec` means that the method does not take
this input. The current schema allows it. This does not allow null in arbitrary
typed fields. Format validation establishes neither numerical accuracy nor
electronic stability.

## Export xTB results (toolkit 0.7.0)

The `export-xtb` command packages molecular GFN0/1/2-xTB output as a new QVF
archive:

```sh
qvf export-xtb xtbout.json --geometry xtbopt.xyz --charge 0 \
  --trajectory xtbopt.log --wbo wbo -o result.qvf
```

Request the JSON output before you run xTB. The optional arguments `--molden` plus
`--spin`, `--modes` and the repeatable `--cube FILE KIND` add orbitals, normal modes
and scalar grids. The command validates the archive before it publishes it, and
refuses existing destinations. It neither runs xTB nor infers convergence. See the
[xTB exporter guide](adapters/xtb.md) for installation, accepted formats and data
that cannot be recovered from JSON alone.

`qvf run-xtb xtb-job.json --binary /opt/xtb/bin/xtb` runs a prepared serial bundle,
checks the evidence for the termination and convergence of xTB, and exports
`result.qvf`. The same guide describes the request contract and what happens after a
failure.

## Prepare one pending job (toolkit 0.6.0)

Turn an existing drawing of one species, or an imported geometry, into a pending
calculation request. The drawing, bonds and preview are kept:

```sh
qvf prepare-job drawing.qvf --output job.qvf --job-type molecular \
  --method rhf --task single_point --basis sto-3g --no-functional
qvf validate job.qvf --json
```

This command is included in toolkit 0.6.0. It requires `qvf-writer[validate]` for
the full validation of source and output. It does not need NumPy.

The options are:

- `--job-type`, `--method` and `--task` are required. The tasks are `single_point`,
  `optimize` or `hessian`.
- If you omit `--basis` or `--functional`, the field stays absent and the program
  that runs the job chooses.
- `--no-basis` and `--no-functional` write an explicit JSON null, which means that
  the method takes none. Each conflicts with the option that names a value.
- `--charge` and `--multiplicity` default to 0 and 1, as `job.spec` defines. They
  are never inferred from the geometry: a charged species or a radical requires
  matching explicit values.
- A periodic geometry requires `--job-type periodic`. The mesh of three integers
  `--kpoints N1 N2 N3` is optional.

The names of methods, basis sets and functionals depend on the program. Preparing a
request neither checks scientific suitability nor runs or submits a calculation.
This command does not cover arbitrary program options.

The source must contain exactly one non-empty structure. It may also contain bonds,
preview, citations and vendor sections. The command refuses existing jobs, runs,
other canonical sections, result metadata and calculation constraints. The root
provenance may contain charge, multiplicity, dimensionality and vendor keys; other
provenance about a calculation or its lifecycle is refused. Conflicting identity or
periodicity, invalid source bytes and incomplete schema validation fail before any
output is published. The command never selects a section for you, and it never drops
one silently.

Every original section and non-manifest member is preserved, including opaque vendor
documents and orphan entries. Their declared hashes stay unchanged. Superseded
manifests are consolidated. The new manifest adds one `job.spec`, sets the pending
lifecycle, and records a new UUID that is derived from the original UUID when
available. The JSON output reports the job and structure IDs and the validation
findings, including inherited warnings. The withdrawn legacy version-2 spelling is
read with its existing warning; the prepared archive always writes format version 1.

The equivalent API is `qvf.jobs.prepare_job(source, destination,
job_type="molecular", method="rhf", task="single_point", basis="sto-3g",
functional=None)`. See the [family workflow](family_workflow.md) for submission.

## Choose and record the validator

To test an archive against a producer's QVF pin, install that exact toolkit release
with the `validate` extra and run it in the intended Python environment.
`qvf_version: 1` identifies the archive format, not a toolkit release. The schema
`$id` also stays the same across compatible additions. Neither selects the validator
version. A compatibility check with a later toolkit is a separate result.

Record the source tag and commit, or the artifact hash of the installed
distribution, together with the toolkit version, the packaged schema hash and the
validation report. A development checkout can still report the previous toolkit
version, so the version string alone is insufficient. These commands show the
version, schema and findings:

```sh
python -m qvf --version
python -m qvf schema > validator.schema.json
python -c 'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path("validator.schema.json").read_bytes()).hexdigest())'
python -m qvf validate result.qvf --json
```

Use a new output path for `validator.schema.json`. `schema` prints the schema that
is bundled with the QVF package of that interpreter. Keep the original archive and
its hash unchanged while you investigate a failure. Confirm that the report has no
`W_SCHEMA_SKIPPED` before you claim full schema validation.

For example, since toolkit **0.3.0**, a `job.spec` `basis` or `functional` of `null`
means that the method takes none. Omission asks the program to choose, and an empty
string is a deprecated spelling of `null`. An older validator can reject these valid
fields. For the [frozen family interfaces](family_workflow.md), use **v0.6.0** and
retain the original scientific results. Do not invent a basis or functional, remove
fields or rerun a calculation to satisfy an older schema.

## Validation levels

`qvf validate FILE --level LEVEL` selects a cumulative stage. The library accepts
the same names in `qvf.validate.run(FILE, level="manifest")` and
`reader.validate(level="manifest")`.

| Level | Checks added |
|---|---|
| `container` | ZIP directory, duplicate and illegal paths, resource caps, presence of manifest; no entries decompressed |
| `manifest` | Manifest JSON/depth/schema, section IDs/kinds, declared member existence and size; only the manifest is read |
| `payloads` | Member CRC/SHA-256, binary sizes/dtypes, JSON parsing and payload schemas, run text UTF-8, preview signatures |
| `semantics` | Scientific consistency, shapes across members, units and normalization |
| `references` | Cross-section reference findings |
| `all` | All stages; the default, identical to the full reference validator |

The findings use the existing shared codes, with `severity`, `code`, `where` and
`message` in the `--json` output. `W_SCHEMA_SKIPPED` means that the optional JSON
Schema library was unavailable; it is not evidence that structural schema checks
passed.

The early stages avoid later reads and checks. A successful early stage does not
certify stages that have not run. Container-only reports have zero parsed sections.
The stage boundaries follow the C++ facade; JavaScript retains its full validation
entry point.

## Compare and repack

`diff` compares the logical manifest metadata and the contents of common members.

- These do not themselves cause a difference: ZIP compression, entry ordering,
  superseded manifests, orphans, and the transport paths, sizes and hashes of
  members.
- Section order, kinds, roles, dtypes and shapes are significant. The key order of
  JSON objects is immaterial.
- The checksums of the compared members are verified. Use `validate` to check an
  entire archive independently of a comparison.

Floating JSON numbers and tensor values use
`abs(a-b) <= max(atol, rtol * max(abs(a), abs(b)))`. Both tolerances are zero by
default. Integers, booleans and opaque bytes compare exactly. NaNs differ; equal
infinities compare equal.

`--ignore-metadata` excludes only the root `metadata` object (including UUID,
timestamps and authors). Source information and other root fields still count.
`--json` emits the verdict and the locations. `--max-differences N` limits the
reported locations, but does not stop the comparison or the checksum verification.
Binary comparisons use bounded chunks.

`repack` copies only the members that the current manifest references, and writes
one manifest. This removes orphan entries and old manifests. It preserves the
scientific content, source metadata and UUID. `--compression preserve` is the
default; `store` and `deflate` select a new ZIP method. Repacking is useful after
append-mode edits with the library, and `diff` can confirm that the logical content
is unchanged.

## Scrub for review

Remove or replace selected fields and text before you share an archive. Scrubbing
always reports the changes and requires either `--dry-run` or an explicit new
`--output`. The original archive remains available to undo or review the operation.
First inspect the proposed changes:

```sh
qvf scrub result.qvf --dry-run \
  --path-pattern '/scratch/example' --user-pattern 'user=example'
qvf scrub result.qvf --output shared.qvf \
  --path-pattern '/scratch/example' --user-pattern 'user=example'
qvf validate shared.qvf
```

The command removes the deprecated root `provenance.hostname` and the author fields
`email` and `affiliation`. The repeatable options `--path-pattern REGEX` and
`--user-pattern REGEX` select additional replacements in `run.record` commands, in
UTF-8 inputs, logs and attachments, and in string values of the `files` index. They
use Python regular expressions. There is no built-in list of people, paths or hosts.
The replacement is the literal `[redacted]` by default; `--replacement TEXT` changes
it. Pattern matches and removals are reported by location and count, and the matched
text is not repeated.

Text processing is bounded by the reader's JSON/text cap per member. Changed
payloads are staged on disk, which keeps memory bounded to one text member. Shared
payloads that would change are rejected, so that another section's data never
changes silently. The new archive has updated member sizes and hashes, one manifest,
no orphans, a new UUID and a `derived_from` link to the original UUID when
available. The `job.spec` payload bytes and the scientific sections are preserved.

The report lists skipped members, including non-UTF-8 attachments and run text for
which no patterns were selected. The scrub does not cover names in other fields,
section IDs, archive member paths, author names, arbitrary vendor payloads and
binary attachments. Review them before sharing. A scrub report does not certify that
an archive contains no personal information. This command does not alter the
repository's publication-scanner policy.

## Run a corpus

`qvf conformance DIRECTORY` runs the positive `*.expected.json` cases there, then
the siblings `negative/`, `legacy/` and `suite/` if present.

- `--negative DIRECTORY`, `--legacy DIRECTORY` and `--suite DIRECTORY` select
  explicit alternatives.
- `--no-negative` skips the negative and the automatic legacy cases, `--no-legacy`
  only the legacy cases, and `--no-suite` the [suite manifest
  cases](vibyverse_suite.md).

The Rust command runs the QVF corpora only and has no suite options. Corpus archives
must resolve within their selected directory. The corpus comes from the QVF source
release and is not bundled into the Python wheel. The installed command and
`conformance/run_conformance.py` share one runner and the same expected findings;
neither needs NumPy.

## Text conversion (toolkit 0.6.0)

`qvf convert INPUT --from xyz --to qvf -o OUTPUT` imports a geometry. Use
`--from qvf --to extxyz --section ID` to export a selected structure or trajectory.
The import and export of scalar cube files supports explicit choices for the kind
and the periodic endpoint.

- Toolkit 0.6.0 also supports static XSF geometry and scalar grids, plus
  single-model PDB geometry with explicit element columns and no alternate
  locations.
- Toolkit 0.7.0 adds bounded molecular Molden conversion, where imports require an
  explicit `--spin` interpretation, and PDB atom-site identity, alternate locations
  and model ensembles.

Every operation returns a conversion report and requires a new output path. See
[supported subsets and examples](converters.md).
