# Troubleshooting

Find the cause of a problem with the installation, a rejected archive or a missing
display.

Start with the version and the full report:

```sh
python -m qvf --version
python -m qvf validate FILE --json
```

`FILE` is your archive. Each finding has a code. Codes that start with `E_` are errors:
the archive is not valid. Codes that start with `W_` are warnings: the archive stays
valid. The specification lists
[all codes](../spec/qvf-format-spec.md#appendix-b-validation-finding-codes-informative).

## Installation

- **The shell does not find `qvf`:** Activate the environment in which you installed
  the package, or run `python -m qvf`.
- **`This numeric convenience needs NumPy; install qvf-writer[numpy]`:** Install the
  package with the extra `numpy`; see [Options](installation.md#options).
- **`W_SCHEMA_SKIPPED`: `jsonschema not installed`:** Install the package with the
  extra `validate`. Without it, only the semantic checks run.
- **`qvf_writer is deprecated; use qvf.writer`, or the same for `qvf_reader`:** The
  old import still works. Use the `qvf` package in new code; see the [library
  guide](library_guide.md#python-package-api).
- **A development checkout reports the version of the last release:** This is
  expected. Record the commit as well; see [Choose and record the
  validator](cli.md#choose-and-record-the-validator).

## Archives

- **`E_ZIP_UNREADABLE`:** Check the path. The file is missing, is not a ZIP archive
  or is damaged. Copy it again from its source.
- **`E_SHA256_MISMATCH`:** Compare with the original file from the program that wrote
  it. Do not repair an accepted archive by silently changing its hash.
- **`E_REF_UNRESOLVED`:** Check section IDs, kinds and state indices; add the
  referenced section.
- **`E_NORMALIZATION`:** Check primitive coefficients, AO ordering and the overlap
  convention in Appendix A.
- **`W_ORPHAN_MEMBER`:** The archive contains a file that its manifest does not use.
  This is expected after an update in place. `qvf repack` writes a new archive
  without such files; see [Command line](cli.md).
- **An older validator rejects a field that the producer's pinned version accepts:**
  Run the pinned validator and record the identity of both. Do not change source data
  to fit the older schema.

A valid archive is not proof of a correct calculation. Validation cannot establish
scientific correctness.

## Commands

- **`output already exists`:** Give a new output path. These commands do not replace
  files.
- **Exit status 1:** The archive is not valid, two archives differ, or a conformance
  case failed.
- **Exit status 2:** The command was used incorrectly or could not run. Read the
  message.

## Display and calculations

- **Valid archive, but no display or an unsupported job:** Check that consumer's
  supported kinds and operations; a valid format alone does not promise support.
- **A drawing or a result is missing after an export from another program:** Keep the
  original archive. Not every program preserves every section; see the [family
  workflow](family_workflow.md).

## Report a problem

Open an issue in the [QVF repository](https://github.com/vibyverse/qvf/issues) with the
version, the command and the full report. Attach an archive only if it may become
public: archives can contain paths, user names and host names. `qvf scrub` removes some
of these; see [Command line](cli.md). Report a security problem as described in
[Security](../SECURITY.md).
