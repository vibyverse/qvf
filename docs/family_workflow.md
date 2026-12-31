<a id="a-qvf-job-across-the-vibe-family"></a>

# Run a QVF job with the Vibyverse programs

Put a calculation request into a QVF archive, send it with vibe-scheduler to a
vibe-qc runtime, fetch the result, and open it in vibe-viewer. One `.qvf` archive
carries the request and the results.

**You need:** the QVF toolkit, vibe-scheduler with a registered vibe-qc runtime on
a configured host, and vibe-viewer. For the part about drawings you also need
vibe-sketcher.

**You get:** an archive with the results. vibe-viewer opens the resulting structure
and the results that it supports.

A drawing from vibe-sketcher is another use of the same format. Its export is not
automatically a calculation that can run.

## Versions and scope

This workflow uses the QVF **v0.6.0 toolkit** and **format version 1**. The
[specification](../spec/qvf-format-spec.md) defines the archive contract, and each
consumer implements a subset of it. Conformance does not imply that every consumer
can execute, display or preserve every section.

The [reaction workflow profile](reaction_workflow.md) defines the requirements for a
continuous scientific exchange, the explicit selection of energies and the immutable
hashes of the parents. It distinguishes the contracts in the current source
from capability that is released and scientifically demonstrated.

The frozen interfaces of vibe-qc 0.18, vibe-sketcher 0.6, vibe-viewer 3.0 and
vibe-scheduler 1.0 use the **bytes of the v0.6.0 tag**, including its schema. They
do not use the current development tree of the toolkit or the minimum version of an
optional dependency. Keep those pinned versions when you test these
releases. Later additions to the toolkit need their own compatible release, and
each consumer must adopt it explicitly.

The optional `prepare-job` step below requires toolkit v0.6.0. The existing
writer example also works with v0.5.0.

## Check the packaged QVF runtime

For each packaged platform, compare the bundled QVF version and the SHA256 of its
source archive with the chosen release, and also with the version pinned in the
source and in CI. vibe-sketcher 0.6 requires QVF 0.6: a package that bundles 0.5
cannot save a native QVF document, even when its source checkout tests with 0.6.
Updating a cache does not change the version that the runtime lock of the package
selects.

Use the consumer's existing check of the installed runtime. It saves and reopens a
native QVF document and compares the complete document, including drawing, species,
geometry and recipe. Record the actual package and runtime identities with that
result. Reuse accepted checks for unchanged inputs. A corrected package goes
through its existing release procedure. Record archive validity, installed
compatibility and scientific acceptance separately.

<a id="install-the-relevant-components"></a>

## Install the programs

The Python distribution is still named `qvf-writer`. It supplies the `qvf` package
and the compatible imports `qvf_writer` and `qvf_reader`. From a QVF checkout at
the v0.6.0 tag, install it into the Python environment that will run the example:

```sh
python -m pip install './python[numpy,validate]'
```

The example uses the older NumPy array API. The extra `validate` adds JSON Schema
checks to the reference validator. This installation from source does not depend on
whether the release is already available on a package index or mirror.

Use your normal managed installation for vibe-qc, and install and configure
vibe-scheduler on the computer from which you submit. The option `--program NAME`
of vibe-scheduler must name a registered vibe-qc runtime. `NAME` and `HOST` below
are placeholders for that configuration.

The core installation of vibe-viewer can inspect QVF metadata and structures. The
interactive `vibe-viewer open` command also needs its `viewer` extra. To import
into vibe-sketcher, you need its chemistry dependencies and `qvf-writer` in its own
Python environment; its installer supports an explicit path to a QVF checkout.
These programs need not share a Python environment.

The toolkit supplies the unified **`qvf`** command and keeps **`qvf-validate`**.
Use `qvf info job.qvf` to inspect an archive and `qvf validate job.qvf` for
reference validation.

## Write and inspect a pending job

Save
[write_pending_job.py](../python/examples/write_pending_job.py) in your working
directory, or use its `python/examples/` path in a checkout that includes it:

```sh
python write_pending_job.py job.qvf
qvf-validate --json job.qvf
vibe-viewer info job.qvf
```

[The example](../python/examples/write_pending_job.py) writes an illustrative
H2 geometry in angstrom and requests an RHF/STO-3G single point. It performs
no calculation and refuses to overwrite an existing output. The archive has
exactly one `structure`, one `job.spec` that refers to it, and
`provenance.run_status = "pending"`. The explicit `functional: null` says that
Hartree-Fock takes no density functional; without the field, the choice would be
left to the program. There are no calculated energies or orbitals yet.

For a read-only check in the vibe-qc environment:

```python
from vibeqc.qvf_job import load_job_container

job = load_job_container("job.qvf")
assert job.run_status == "pending"
assert job.spec["method"] == "rhf"
assert len(job.structure["atoms"]) == 2
```

`load_job_container` reads the request and verifies the hashes of the input
members. It does not run the job and does not replace the reference validator. It
imports the installed vibe-qc runtime, so a missing or incompatible native library
can prevent this read-only check. Restore a usable managed runtime before you claim
that the check with the vibe-qc reader passed. `qvf validate` remains available
independently.

The development runner of vibe-qc has these limits:

- It requires **exactly one job.spec**.
- It resolves the `structure_ref` of that section, or the reference in the payload
  when the section has none. A job with neither reference requires exactly one
  structure; otherwise the runner refuses the ambiguity.
- Its supported task names are `single_point`, `optimize` and `hessian`.
- It does not currently execute several jobs, although QVF itself permits job sets.

Older runtimes require exactly one structure even when a reference is present.

## Submit, follow and fetch

These commands execute the requested calculation through the configured
runtime. Record the job ID that the submission prints, and use it for `JOBID`:

```sh
vq submit HOST job.qvf --program NAME
vq status HOST JOBID --json
vq fetch HOST JOBID --name job.qvf -o results/
```

**Submission.** vibe-scheduler recognizes the single-file payload and selects the
managed `vibeqc run` entry point. Do not pass `--python` or `--branch` here. Its
request parser recognizes the shape of the payload; it does not validate the
scientific request in the archive. On its hosts, the development version of
vibe-scheduler uses the launcher that it resolves from the verified pin of the
target runtime. It refuses a missing launcher or a conflicting configured wrapper
before it stages the input. No extra wrapper is needed when the runtime registry
supplies that launcher.

The optional `--vibeqc-preflight` executes the configured command. It is not a
read-only validation of the archive. Your site can require a pinned runtime;
`--expected-sha FULL_SHA` requests an explicit source identity at submission and
dispatch.

**Execution.** The `job.spec` is declarative data. Neither vibe-scheduler nor this
workflow executes a stored `run.record.input` as a script. The producer updates
the working archive with results and a sequenced `run.record`.

**Status.** Read `qvf_lifecycle` in the JSON status. `done` requires both a
terminal job in vibe-scheduler and a terminal QVF status with a complete, sequenced
record of input and log. `chemistry_failed` distinguishes a recorded failed
calculation from `queue_process_failed`. A job process that exits with zero is not
sufficient on its own.

**Structures.** When development runtimes of vibe-qc add results, they preserve an
explicitly referenced input structure, the original job specification and the
drawing members. The result geometry is separate and is selected through
`viewer_defaults`. vibe-viewer can display it, while vibe-sketcher reopens the
original canvas. Earlier vibe-qc runtimes may discard the drawing when they
finalize the archive, so use a runtime that contains the container-preservation
fix for this round trip. A legacy job without a structure reference keeps one
geometry and stores the submitted geometry in its run record.

**Fetch.** Fetch after the job has completed. A fetch of only the artifact
preserves the bytes of the archive and leaves out the extra files of
vibe-scheduler. If you repeat it, it accepts an identical file and refuses to
overwrite a different result.

Check and open the result:

```sh
qvf-validate --json results/job.qvf
vibe-viewer open results/job.qvf
```

A clean validation report establishes the checks performed. It does not establish
scientific accuracy or the availability of every visualization.

To run the calculation again on purpose, submit the result with `--qvf-force`. This
appends another sequenced run record. Use a new directory to fetch the new result:

```sh
vq submit HOST results/job.qvf --program NAME --qvf-force
vq fetch HOST NEW_JOBID --name job.qvf -o rerun-results/
```

## Correlated results and campaign acceptance

A correlated calculation can keep `provenance.method: "rhf"` and
`provenance.scf_energy` for its reference while the executed `job.spec` requests
`dlpno-ccsd(t)`. The SCF verdict and convergence of the reference describe that
reference. They do not establish the convergence or the total energy of the
correlated method. Preserve these fields and the hash of the original archive.

The campaign stage reader of vibe-sketcher 0.6 supports the existing
`run.record` attachment layout of the vibe-qc producer: `attachment.structured`
carries the program-specific `dlpno_ccsd_done` event. The reader checks:

- the unique latest successful run and its `job_ref`
- identical job and input bytes, verified by their hashes
- the hash of the structured member
- a single converged matching event
- the requested triples mode
- a finite `e_total` in hartree

It refuses a conflicting root total or a malformed structured member. The retained
event describes the actual triples algorithm; the label of a requested mode alone
does not establish that algorithm. This attachment is existing program output, not
a new canonical energy kind.

Reading a total does not accept the calculation. Preserve the original raw
rejection of the reference and its hash. If an explicit operator review is
permitted, it lives in a separate immutable continuation together with its
evidence. It must not change the original verdict, calculation, protocol or
artifact identities.

The campaign path consumes verified, accepted stage artifacts. The generic
`import-result` path for documents instead requires a recorded job or run
submission; it does not replace campaign import or reporting. An incomplete or
unreviewed campaign remains ineligible for an accepted reaction-energy report.

The frozen campaign export of vibe-sketcher keeps its report in the
`x_vibesketch.energies` extension of each reaction step. v0.6.0 allows that layout.
The canonical step field `energies` in toolkit 0.7.0 is outside this pinned
version.

Keep the source identity at each layer:

- the Git revision of the executed runtime
- the digest of the campaign or source directory
- the digests of the artifact manifest and the result file
- the member digests
- the digests of the parent geometry and result

The `source_identity` of a correlation event is not the Git revision of the
runtime. An input structure and a result structure keep distinct IDs and hashes
even when their coordinates agree to numerical precision. Resolve the
`structure_ref` of the job and the `run_ref` of the result; do not replace either
with whichever structure is last.

The normal energy summaries of vibe-viewer 3.0 read the SCF or reference energy
beside its provenance method; they do not select a correlated total from a
structured attachment. vibe-scheduler 1.0 verifies the identities of transport and
lifecycle, not scientific acceptance. Its released campaign execution also does not
include the later opt-in mapping for the recovery of retained runtimes. Keep these
limits separate from archive validity and from later fixes in the consumers. None
of them requires a change of the QVF v1 schema or a rewrite of accepted artifacts.

<a id="open-the-geometry-in-vibe-sketch"></a>

## Open the geometry in vibe-sketcher

A QVF archive from another program contributes molecular structures and supported
reaction-scheme content to a drawing. Keep the original result archive and write a
separate archive for the drawing:

```python
from pathlib import Path
from vibesketcher.document.qvf import from_qvf, to_qvf

imported = from_qvf(Path("results/job.qvf").read_bytes())
for warning in imported.warnings:
    print(warning)
Path("drawing.qvf").write_bytes(to_qvf(imported.document, preview=False))
```

Use a current `vibesketcher` source installation for this example. Older
installations expose the same API through the deprecated `vibesketch` import;
the archive extension name `x_vibesketch.document` remains unchanged.

This converts geometry and document. It is **not a lossless archive update**. Job
specifications, run logs, wavefunctions, other result sections and vendor sections
from other programs may be absent from the new archive. An existing
`x_vibesketch.document` is the program's own representation of the document;
generic QVF readers can still read the canonical structures that it exports.

A document from vibe-sketcher may contain several species and jobs, and `to_qvf`
does not mark it as pending. The queue submission API of vibe-sketcher currently
writes input files for the calculating program. Do not send a general document
directly to the single-job runner of vibe-qc. Select one molecular geometry, and
then do one of these:

- Construct an explicit pending job with the writer pattern above.
- Use the helper below.
- Use the supported submission of input files from vibe-sketcher.

Periodic structures are outside the molecular drawing scope of vibe-sketcher.

### Preserve a one-species drawing when preparing a job (toolkit 0.6.0)

The toolkit can add an explicit request to an export from vibe-sketcher with
exactly one structure and no existing jobs, or to the output of a converter that
contains only a geometry:

```sh
qvf prepare-job drawing.qvf --output job.qvf --job-type molecular \
  --method rhf --task single_point --basis sto-3g --no-functional
qvf validate job.qvf --json
```

To get a drawing to start from, run
[write_sketch_drawing.py](../python/examples/write_sketch_drawing.py) in an
environment that has vibe-sketcher, its chemistry dependencies and the development
QVF toolkit. Then use the commands above:

```sh
python python/examples/write_sketch_drawing.py drawing.qvf
```

The example exports a real one-species document of vibe-sketcher with a 2D H-H
drawing, an explicitly supplied illustrative 3D geometry, bonds and the vendor
document of vibe-sketcher. It creates no job or preview and refuses to overwrite a
file. The `prepare-job` step adds the explicit scientific request. Canvas positions
are drawing coordinates; the separate conformer supplies the coordinates in
angstrom for the calculation.

Install the `validate` extra of the development toolkit. The helper needs no
NumPy. It preserves the original structure, bonds, previews, vendor document bytes
and declared hashes, and adds one job linked to that structure. It publishes a new
archive only after full validation. It does not run or submit a calculation: use
the normal `vq submit` step above with a runtime that supports the chosen method.

A retained drawing does not require a result viewer to render it, or to certify
that its displayed coordinates describe a later optimized structure. When you open this prepared archive in vibe-sketcher, it restores the preserved original
document. The added canonical `job.spec` does not edit the document's own job list.
Keep the prepared archive when you save a new drawing, because a new export from
vibe-sketcher can omit the request or later calculation results.

Specify `--charge` and `--multiplicity` for a charged species or radical. Their
defaults for the job are 0 and 1, and the helper refuses a conflict with the
identity of the structure. If you omit the basis set or the functional, the choice
is left to the program, while `--no-basis` and `--no-functional` explicitly say
that the method takes none. The helper refuses multiple structures, existing jobs,
runs or results, and unsupported source content, without dropping sections. See
[command details and refusal rules](cli.md#prepare-one-pending-job-toolkit-060).

The example's reference validation, the request load in vibe-qc, the structure
read in vibe-viewer and the geometry round trip in vibe-sketcher are format and
integration checks. They make no claim that a quantum-chemistry calculation has
been validated.

<a id="importing-other-formats-with-toolkit-060"></a>

## Import other formats with toolkit 0.6.0

The [text converters](converters.md) bring these into canonical QVF sections:
XYZ/extXYZ structures and trajectories, scalar cube fields, static XSF geometries
and grids, and single-model PDB geometries. They create new, validated archives
and report the limits of the conversion.

An imported geometry has no job request. Use the explicit pending-job pattern above
or the `prepare-job` helper before you submit it to vibe-qc through vibe-scheduler.
Keep result archives when you export a selected geometry or grid to a text format.
