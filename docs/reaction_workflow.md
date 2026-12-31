# Reaction workflow interchange profile

This profile connects editable reaction drawings, pending calculations, accepted
and rejected results, and reaction analysis with **QVF format 1**. It reuses
the [format specification](../spec/qvf-format-spec.md) and existing extensions;
it does not introduce a schema revision. The [single-job procedure](family_workflow.md)
explains submission and retrieval. A supported field is not evidence that a
particular released program implements this entire profile.

## Compatibility and ownership

The Vibyverse programs currently pin toolkit **v0.6.0**. The canonical
`reaction.scheme.steps[].energies` contract is in toolkit 0.7.0; producers must not
write it under the v0.6.0 pin. Existing reports of vibe-sketcher use
`step.x_vibesketch.energies`. The reaction analysis of vibe-viewer uses
`step.x_vibeview.energies`. This object contains the terms and deltas in the shape
of the canonical contract, and the selection metadata described below. A reader
refuses competing representations on the same step instead of choosing one
silently. Move to the canonical field only after a QVF release contains it and the
consumer adopts that release explicitly.

This is the **28 October 2026 source integration agreement** between the owners of
QVF, vibe-qc, vibe-viewer, vibe-sketcher and vibe-scheduler. It is not a claim that
the pending fixes have shipped. The fix for the preparation of critical content and
the audit example are in toolkit 0.7.0, not v0.6.0. When the release owner qualifies
the programs, record the release that actually contains the changes and the evidence
from the component tests. Do not infer the capability of a release from this
document.

The owners of the programs maintain the semantics of execution and acceptance. QVF
owns the shared format, schema, registry and reference validator. vibe-scheduler
transports QVF and binds attempts; it does not infer scientific success.

The requirements of this profile are consumer checks beyond generic QVF
validation. If a profile version or required information is unsupported, the
operation that needs it must refuse it. The archive may still be opened for
read-only inspection if that limitation is stated.

## Information carried at each edge

| Information | Existing QVF carrier | Consumer obligation |
|---|---|---|
| Editable canvas | `x_vibesketch.document` and its original members; declared `x_vibesketch` extension | Preserve drawing bytes and species index through calculation; distinguish original drawing from optimized geometry. |
| Species and geometry | `structure`, chemical identity, `bonds`, `reaction.scheme` participants | Resolve species and structure IDs, explicit atom ordering/maps, roles and positive stoichiometry. Check charge and multiplicity against the authoritative job request. Positions are angstrom, not canvas coordinates. |
| Preparation | Document/stage members of vibe-sketcher and run attachments | Retain ETKDG version, seed, attempts, selected conformer, MMFF termination and warnings. A failed preparation cannot become an accepted parent. |
| Pending stage | `job.spec` with explicit `structure_ref`, `options`, `provenance.run_status=pending`; stage member of vibe-sketcher | Carry requested and resolved settings, stage/species identity, accepted parent result and geometry identity. Independent `job.spec` sections are not themselves a dependency graph. |
| Execution | `run.record` with `job_ref`, sequence, status, input, log, attachments | Preserve the request verbatim; record actual package/source/native identity and runtime settings. The runtime that vibe-scheduler selected is not proof of the runtime that executed. |
| Results | Separate result `structure`, `trajectory`, `forces`, `hessian`, `vibrations`, root `energies`; section `run_ref`/`structure_ref` | Retain full trajectories, same-surface Hessian settings and convergence evidence. Root energy selection must resolve the current result run and geometry. |
| Acceptance or rejection | Hash-bound stage acceptance of vibe-sketcher or selection review of vibe-viewer; original run verdict and attachments | Preserve rejected evidence and reasons. Acceptance is an explicit operation, not a translation of exit code or archive validity. |
| Reaction analysis | `reaction.scheme` and versioned energies extension below | Select one property from each accepted source, check method/state/geometry links, balance and coefficients; retain sources and reproduce the sum. |

For the molecular demonstration, the requested sequence is:

1. ETKDGv3/MMFF94
2. MACE-OFF23 medium optimization
3. PBE/def2-SVP optimization without dispersion
4. same-surface Hessian
5. TightPNO DLPNO-CCSD(T)/cc-pVDZ endpoint energy

Record the actual runtime identities. The final chemistry for the paper uses a
released vibe-qc **>=0.18,<0.19**, without requiring a particular patch. Do not
alter an environment that is in use, and do not substitute a new calculation for
retained failures.

The resolved settings include:

- **MACE:** model checkpoint hash, dtype/device and optimizer criteria
- **PBE:** explicit functional, basis set, dispersion, fitting/COSX, grid and SCF
  tolerances
- **Hessian:** displacement and stencil
- **DLPNO:** auxiliary basis set, frozen-core policy/count, numerical PNO
  thresholds, reference contract and actual triples algorithm

The label of a preset or mode alone is insufficient. The accepted Hessian as a
prerequisite and the PBE geometry as the parent of a correlated endpoint are
separate dependency edges.

Atom maps must survive independently of normalized SMILES. Stable drawing
atom IDs and mappings belong to the preserved document/atom extensions when
there is no canonical carrier. Reordering atoms requires an explicit verified
permutation, including hydrogens; a matching molecular formula is insufficient.

<a id="immutable-identities-and-evolving-containers"></a>

## Immutable identities and evolving archives

Use distinct identities for distinct objects:

1. **Archive SHA-256** hashes the exact bytes of the complete ZIP file at a
   recorded handoff. Keep that snapshot immutable. Repacking, accepting, adding a
   run or editing a drawing creates a different archive identity even if the
   geometry is unchanged. A UUID or `metadata.derived_from` is not a content
   checksum.
2. **Member SHA-256** hashes the exact uncompressed payload bytes named by a
   section/member descriptor. Check it before parsing. Record the owning
   archive, section ID and member role so that equal hashes cannot hide a wrong
   species or a wrong result link.
3. **Geometry identity** may use a producer's semantic digest, but must name
   that algorithm and serialization, units, atom order/identity and state.
   It is not interchangeable with the hash of the structure member or the archive.

The archive profile of vibe-qc records `run.record.x_input_archive_sha256` as the
digest of the immutable archive submitted to **that invocation**. A forced
rerun records the hash of the preceding result archive in the new run. Keep the
first run and its original pending hash. `attachment.input_manifest` and
`attachment.result_manifest` preserve the submitted and the generated manifest;
neither snapshot alone reconstructs the original ZIP bytes. Keep the original
submitted archive as a separate immutable artifact.

An accepted derivative refers to the hash of the original raw result and the
selected structure member. It must not claim that this hash identifies itself. The
consumer or the artifact record stores the hash of the derivative's own complete
file after finalization. The next pending archive refers to that accepted
derivative and keeps its acceptance evidence inside QVF. Separate JSON files with
geometry or acceptance may be caches only: consumers must reconstruct and verify
the scientific information from QVF and reject a conflicting cache.

The vendor section `vibesketch_document` of vibe-sketcher carries an `acceptance`
JSON member with these fields:

- `schema: "vibe-sketch.stage-acceptance/1"`
- `raw_result_sha256`
- the full stage `verdict` (including accepted/reasons/recipe/stage/species)
- `geometry: {section_id, member_path, member_sha256}` or null

The `start` of the stage member keeps `result_sha256` as the hash of the original
raw result. It adds `acceptance_artifact_sha256` for the accepted derivative, plus
`structure_ref` and `member_sha256`. Its existing `geometry_sha256` hashes the
bytes of the original geometry JSON cache and is explicitly labeled
`sha256-file-bytes`; it is not a canonical scientific geometry hash. A separate
`prerequisite` carries the Hessian artifact/raw-result hashes, stage and
acceptance.

In an accepted stage directory, `result.qvf` remains the original raw result and
`acceptance.qvf` is the derivative. A rejected `assessment.qvf` remains available
for inspection, and no `acceptance.qvf` is published. Consumers verify both archive
identities and cannot feed rejected derivatives to descendants. These are
versioned vendor payloads; the generic schema does not validate the semantics of
their scientific acceptance.

The `vq.campaign/1`, `vq.campaign-artifact/1` and attempt journal of vibe-scheduler
remain control records: node/output links, artifact hashes, and runtime and attempt
identities. They complement the scientific parent edges in QVF and never replace
them. A failed parent blocks only its descendants. A retry creates a new attempt
and preserves the original rejected result.

## Energy selection and reaction analysis

The SCF reference energy stays at `provenance.scf_energy`, with its reference
`provenance.method`. For a correlated endpoint, `energies.method` names
`dlpno-ccsd(t)` and `energies.total` is `{value, units: "hartree"}`. The components
keep the reference, CCSD correlation and triples contributions. In vibe-qc,
`components.correlation` includes CCSD correlation plus triples;
`x_reference`, `x_ccsd_correlation` and `x_triples` distinguish its pieces.
Do not add those pieces twice, and do not add a dispersion correction that was not
requested.

The open provenance fields `result_structure_ref` and `result_run_ref` in the
vibe-qc profile bind the current root energies to the generated result. The step
that finalizes the archive remaps them to the IDs of its preserved graph. A
consumer checks those links, the `job_ref` of the run, method/settings, charge,
multiplicity and selected geometry. A current run must not inherit stale root
energy or correlation metadata from a preceding stage. Its retained manifest
attachments keep historical values attributable to their own runs.

The fields `correlation_converged` and `correlation_settings` of vibe-qc and the
reference verdict carry evidence from the producer. They do not establish a minimum
or authorize an override of a failed reference. vibe-viewer additionally records an
explicit review that is bound to the source hash. A legacy result without a
correlated total is refused; neither the SCF energy nor an external JSON summary is
a fallback.

The v0.6-compatible `step.x_vibeview.energies` object of vibe-viewer contains:

- `version: 1`, `deltas.energy.value_eh`, and complete signed `terms` in the shape
  of the canonical contract. Terms name participant structures, selected absolute
  `energy_eh`, method/program/version/specification, source archive SHA-256,
  parser and exact property location, and a source `run_ref`.
- `x_vibeview.version: 1`, `quantity: "correlated_total"`, and
  `conversion.hartree_to_kj_mol: 2625.499639216`, with the definition
  `627.509474 kcal/mol per hartree × 4.184 kJ/kcal` recorded explicitly.
- `x_vibeview.selections`, keyed by participant structure ID, with the source
  structure ID, exact JSON property pointer (such as `/energies/total`),
  quantity, method and `review` containing status, source SHA-256 and note.
- A `run.record` attachment that contains each original source QVF archive. When
  the analysis is reopened, its hash, energy pointer, run/geometry linkage,
  settings, structures and derived value can be checked again without an external
  file.

Declare `extensions.x_vibeview = {"version": "1", "critical": false}`.
Generic readers may preserve this optional analysis without interpreting it;
an analysis operation must understand its version and reject ambiguity.
For this profile, the three energy representations (canonical, vibe-sketcher and
vibe-viewer) are mutually exclusive on a step.

For butadiene + ethene → cyclohexene, the coefficients are −1, −1, +1. Recompute
the weighted sum in hartree, then apply the recorded conversion constant.
Compare complete method definitions, but keep species-dependent frozen-core counts
and check their requested policy. Mixed methods, missing terms, duplicate
selections, wrong state/geometry, mismatched reviews and nonfinite values are
errors. This is electronic ΔE; thermal corrections, barriers and fictitious
connecting trajectories are outside this analysis.

## Reproducible checks and evidence

Record three separate outcomes: structural/checksum validation, tested
producer/consumer integration, and scientific acceptance. Full schema checks
must actually be available; `W_SCHEMA_SKIPPED` is not a full validation pass.
A structurally valid archive may be scientifically rejected or unsupported.

The read-only [audit example](../python/examples/audit_interchange.py) checks
strict validation, exact preservation of every input section declaration and
member byte, extension declarations, and whole-archive identities:

```sh
python python/examples/audit_interchange.py pending.qvf result.qvf > handoff.json
python python/examples/audit_interchange.py result.qvf reopened.qvf > reopen.json
```

Use an archive that vibe-sketcher actually produced and the result of a vibe-qc job
from vibe-scheduler. Inspect and analyze the result in vibe-viewer, then reopen and
save it in vibe-sketcher with its supported way to preserve the content. A
geometry-only conversion or an edit of the drawing intentionally fails the additive
audit: keep the original archive and label the derivative accurately. The audit
never asserts scientific validity, launches work or modifies inputs.

Reuse `conformance/corpus/reaction_scheme.qvf`, `reaction_scheme_energies.qvf`
and their existing negative counterparts for tests of role, reference, sum and
method. The canonical energies fixtures test toolkit 0.7.0, not the v0.6.0 pin.
`test_prepare_job.py` checks drawing preservation, corrupt payloads and
unsupported critical content. `test_interchange_audit.py` checks additive
handoffs and structurally valid lossy saves. Component tests additionally
must cover wrong species/geometry, missing accepted prerequisites, ambiguous
energy selection, changed source hashes and unsupported required settings.

Do not copy publication calculations into the format corpus. Read the actual
archives of the paper in place, record their real paths and hashes in external
evidence, and preserve both accepted and rejected originals. Synthetic
round-trip fixtures exercise interfaces only and must be labeled as such.
Only the owner of the paper replay launches the final integrated chemistry. The
release owner records which released versions contain the changes; a commit on main
or a passing synthetic test is not a released scientific demonstration.

## User procedure after component qualification

These commands are a reproducible procedure. They are not a record that the
complete publication replay has already run.

### 1. Prepare the scheme in vibe-sketcher

Draw or reopen the mapped butadiene/ethene/cyclohexene scheme, prepare
explicit-hydrogen conformers, and review termination, state and atom maps. Save the
native QVF archive and the selected staged recipe.

Record the actual component versions and hashes before launch. Check that their
released versions implement this profile, including the numerical fixes; do not
treat the minimum version range alone as qualification.

### 2. Compile the campaign

Compile the reviewed recipe into a new campaign directory with the
`campaign-compile` command of vibe-sketcher. `RECIPE` is the recipe. Use the
operator's existing runtime settings and the acknowledgment of the model license
where required.

```sh
vibe-sketcher campaign-compile reaction.qvf RECIPE --out campaign
vq campaign validate campaign/campaign.json
```

Inspect the generated pending QVF archives, the stage graph and the settings. Every
scientific dependency must read the accepted QVF archive and must not silently fall
back to a script, XYZ or JSON file.

### 3. Run the campaign

The replay owner launches the compiled campaign with the exact command that
vibe-sketcher prints, normally `vq campaign run campaign/campaign.json
campaign/run`. Record the attempts and the immutable retrieved artifacts.

Inspect the QVF acceptance or rejection of each stage and both Hessian stencils
before you accept the endpoint. A terminal state in vibe-scheduler does not waive
any scientific criterion. Preserve failures, and retry explicitly with a new
attempt instead of overwriting the original.

### 4. Build the analysis in vibe-viewer

Use `vibe-viewer reaction inspect ENDPOINT.qvf` for each endpoint. Review the
actual geometries, trajectories, modes, convergence, reference verdict and method.

Prepare `selections.json` with the exact scheme section/step and one endpoint per
structure ID. Each endpoint selects its path, result structure,
`quantity: "correlated_total"`, method, `property: "/energies/total"` and explicit
hash-bound review. The file contains selection controls, not replacement scientific
results. Then run these commands, with the step of the scheme for `STEP`:

```sh
vibe-viewer reaction build reaction.qvf selections.json -o analysis.qvf
vibe-viewer reaction export analysis.qvf --step STEP \
  --csv reaction.csv --figure endpoints.svg > analysis.json
vibe-viewer open analysis.qvf
```

### 5. Reopen the analysis and the drawing

Reopen the saved analysis in vibe-viewer to recompute it from its embedded sources.
The analysis is a new derivative that keeps whole original QVF archives in
attachments. It is not an additive update of their top-level sections. Check the
hashes of the embedded sources with the replay operation of the consumer.

Reopen the original native drawing in vibe-sketcher to edit it. An import of a
result or an analysis may offer only a conversion of the geometry. The supported
save guard of vibe-sketcher refuses to overwrite a file when it cannot keep data
from other programs, and requires Save As. Do not call that conversion a lossless
analysis round trip.

### Record the evidence

Use `audit_interchange.py` on additive updates from pending to result. Record
archive and member hashes, exact source/runtime identities, commands, limitations
and the containing releases together with the scientific review.
