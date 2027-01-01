# QVF format specification (v1)

> **Status:** Normative. This document specifies the QVF v1 container format
> and its producer/consumer contract. The machine-readable contract is the
> JSON Schema `qvf_manifest.schema.json` (shipped alongside this file); where
> prose and schema disagree, **the schema wins**. This is a self-contained copy of the
> specification maintained by the vibe-qc project, distributed under Apache-2.0
> so that any code can implement a conforming producer or consumer.

QVF (`.qvf`, "Quantum Visualization Format") is a ZIP-based container for
quantum-chemistry visualization and analysis data. It keeps one calculation's
structure, scalar fields, spectra, bands, trajectories, wavefunctions,
provenance, and viewer hints in a single random-access file, instead of
scattering them across Cube, XYZ, Molden, XSF, log, and program-specific
sidecar files. It is also a document format for the steps before a
calculation: the species of a reaction scheme with their chemical identity
(§ 5.1), the scheme that relates them (§ 5.14), the jobs to run on them
(§ 5.9) and a picture of the whole (§ 5.15) travel in one file that the
calculation's results later join.

The format is intended for the whole quantum-chemistry ecosystem. A QVF
**producer** may be any quantum-chemistry code. A QVF **consumer** may be a
structure viewer, a band plotter, a spectrum tool, a validator, a notebook
script, or a GPU viewer.

QVF v1 is deliberately **not** a restart format. It does not encode integral
caches, SCF internal state, engine-internal grids, or every possible
wavefunction representation. The optional `wavefunction.gto` section is a
visualization-oriented, Molden-like molecular-orbital carrier, not a universal
restart record.

The keywords **MUST**, **MUST NOT**, **REQUIRED**, **SHOULD**, **SHOULD NOT**,
and **MAY** are used as in RFC 2119.

---

## 1. Design goals

1. **One shareable artifact.** A calculation's visualization data travels as one
   `.qvf` file.
2. **Random access.** A consumer reads only the members it needs.
3. **Typed payloads.** Every member declares format, dtype, shape, and a sha256
   checksum where applicable.
4. **Stable common vocabulary.** Common data types use canonical section kinds.
5. **Partial support.** A consumer can support a subset of kinds and still open
   the file. Unsupported vendor sections are reported, not misinterpreted.
6. **Producer neutrality.** `source.program` can name any code; core kinds are
   not producer-specific.

---

## 2. Archive model

A QVF file is a **ZIP archive**. The only mandatory member is `manifest.json` at
the archive root. Every other member is named *from the manifest* — member paths
are part of the manifest contract, not hard-coded by the container.

A typical archive:

```text
example.qvf
├── manifest.json          (REQUIRED — the only member read by name)
├── structure/
│   └── structure.json
├── wavefunction/
│   ├── basis.json
│   ├── mo_metadata.json
│   └── mo_coefficients.dat
├── volumes/
│   ├── density.dat
│   └── density_grid.json
├── spectra/
│   └── ir.json
└── citations/
    └── references.bib
```

Path layout is **not semantic**. Consumers **MUST** follow the `path` fields in
`manifest.json` and **MUST NOT** assume ZIP entry order or directory names.
Producers **SHOULD** use stable, readable directory names for debuggability.

### 2.1 Byte-level container requirements

* The archive **MUST** be a valid ZIP (PKZIP APPNOTE, deflate/store methods).
* `manifest.json` **MUST** be present at the archive root (path exactly
  `manifest.json`, no leading directory). In an archive updated in place,
  which holds more than one entry of that name, the manifest is the entry
  whose central-directory record comes last (§ 2.3).
* Producers **SHOULD** store `manifest.json` **uncompressed** (STORE method) so
  a consumer can read the table of contents cheaply; other members **SHOULD** be
  DEFLATE-compressed. Neither is mandatory — a consumer decompresses via the ZIP
  method recorded in the central directory regardless.
* Producers **SHOULD** write `manifest.json` last (or ensure its recorded
  checksums match the already-written member bytes). Because each member's
  sha256 is embedded in the manifest, all member bytes must be finalized before
  the manifest is serialized.
* Member paths — every `path` in the manifest and every ZIP entry name —
  **MUST** be relative and use `/` as the only separator: a path **MUST NOT**
  contain a backslash (`\`) or a NUL character, **MUST NOT** begin with `/` or
  with a drive-letter prefix (`^[A-Za-z]:`), and **MUST NOT** contain any `..`
  path segment. (Schema: `ZipPath` expresses the leading-`/`, NUL, and `..`
  rules; validators enforce all of them, § 6.)
* Each ZIP entry name **MUST** occur only once in the archive, with one
  exception: an archive updated in place holds its superseded `manifest.json`
  entries until it is repacked (§ 2.3). The ZIP format permits duplicate names
  and readers disagree on which entry wins, so an archive that duplicates any
  other name is ambiguous; a consumer **SHOULD** refuse to open it.
* Every ZIP entry other than the current `manifest.json` and directory entries
  (names ending in `/`) **SHOULD** be referenced by a member `path`. An
  unreferenced ("orphan") entry, a superseded `manifest.json` included, does
  not make the archive invalid — it is the expected by-product of updating an
  archive in place (§ 2.3) — and consumers never read it, because members are
  reached only through the manifest (§ 2). Validators report it as a warning
  (§ 6).
* A consumer **SHOULD** enforce resource caps before decompressing or parsing
  anything — per-member and total uncompressed size, compression ratio, and
  JSON size and nesting depth — to guard against zip-bomb and
  parser-exhaustion inputs. The sizes are recorded in the ZIP central
  directory, so they can be checked without decompressing; a reader **MUST
  NOT** inflate an entry past the uncompressed size recorded for it. § 6.1
  lists the reference values; the reference tools cap each member at 8 GiB
  (1 gigavoxel of float64).

### 2.2 Endianness

All binary members are stored in **little-endian** byte order. QVF v1 dtype
names (§ 4.2) do not carry a byte-order mark. Producers on big-endian
platforms **MUST** byte-swap to little-endian before writing.

The optional root field **`byte_order`** (§ 3.1) states this explicitly. Its
only valid value in v1 is `"little"`, and it documents what every v1 archive
already is: an archive without the field is little-endian too, and a consumer
**MUST NOT** read its absence as an unknown byte order. Any other value is
invalid — the JSON Schema rejects it, so a validator reports `E_SCHEMA` (§ 6)
— and a consumer **SHOULD** refuse an archive that carries one rather than
guess how to read its binary members. Producers **MAY** write the field; the
reference writers write it in every archive.

The tag belongs in the dtype names themselves (`<f8` rather than `float64`),
where it would describe each binary member. That changes the dtype vocabulary
every consumer validates, so it cannot happen within v1; it is recorded as a
candidate for the next major version (V2-01 in `docs/format_review.md`), and
`byte_order` is the v1 declaration until then.

### 2.3 Updating an archive in place

A producer may change an existing archive without rewriting it: a runner that
executes a `pending` `job.spec` archive and writes its results back (§ 5.9), a
program that saves live checkpoints of a running calculation (§ 3.2), a tool
that adds an analysis to a finished archive. The ZIP format allows this by
appending. This section fixes how a QVF archive is appended to, so that every
consumer reads an updated archive the same way.

An update:

1. **MAY append** new ZIP entries. The producer leaves the bytes of the
   existing entries where they are, writes the new entries after the last of
   them (where the old central directory began), and then writes a new
   central directory that lists every entry of the archive, old and new, in
   the order of their data.
2. **MUST write a new `manifest.json` as the last entry** of the archive,
   after every member it references; like any manifest it **SHOULD** be
   stored uncompressed (§ 2.1). The new manifest is complete: it lists every section of the
   updated archive, and its member specs reference the entries the update
   appended as well as the earlier entries it keeps, whose bytes, `sha256`
   and `size` (§ 4.2) are unchanged.
3. **MUST NOT** give a new entry the name of an existing entry, other than
   `manifest.json`. A member whose content changes is written under a new
   path, and the new manifest references that path.

The previous `manifest.json`, and every entry the new manifest no longer
references (a replaced member, the members of a removed section), are
**superseded**. They stay in the archive as orphans (§ 2.1): a consumer
**MUST** ignore them, and a validator reports each one as the warning
`W_ORPHAN_MEMBER`. They still count towards the total-size cap of § 6.1.

A consumer that reads `manifest.json` by name **MUST** use the entry whose
central-directory record comes last when the archive holds more than one
entry of that name. This is the one exception to the rule that entry names are
unique (§ 2.1): a validator reports `E_ZIP_DUPLICATE_ENTRY` for any duplicated
name except `manifest.json`, and for a duplicated `manifest.json` it reports
`W_ORPHAN_MEMBER` for each superseded copy. Because an update writes its
manifest last, a reader that walks the local headers in data order instead of
reading the central directory also meets the current manifest last.

**Repacking** writes the archive anew from its current manifest: every entry
the manifest references, then the manifest, and nothing else. It removes every
orphan and every superseded manifest and changes no member's bytes, so the
`sha256` and `size` values of the manifest stay valid. The reference toolkit
provides it as the `repack` operation (informative).

The updated manifest records what changed:

* `metadata.modified_utc` (§ 3.5) **SHOULD** be set to the time of the update;
  `metadata.created_utc` and `metadata.uuid` **MAY** be kept, because the
  archive is the same archive, changed.
* `provenance.run_status` (§ 3.2) follows the calculation's lifecycle: a
  `pending` archive becomes `running` while a runner writes checkpoints, and
  `converged` or `failed` when it settles.
* Each program run an update records is a `run.record` section (§ 5.8). When
  an archive carries several, their `sequence` fields order them: an update
  adds its run record with the next `sequence` and keeps the earlier ones
  unchanged.
* A `job.spec` section is kept verbatim (§ 5.9), so a settled archive still
  records what was asked.

Appending overwrites the old central directory, so an update interrupted
before it writes the new one leaves an archive that cannot be opened. A
producer that must not lose the previous state writes the updated archive to
a copy and renames it over the original (informative).

### 2.4 File identification

A QVF archive is identified to operating systems, file managers and web
servers by the names below. Every program that reads or writes QVF files
**SHOULD** declare them exactly as given, so that the desktop associates
`.qvf` files with one type whichever program installed it last.

| Identifier | Value |
|---|---|
| File name extension | `.qvf` (lowercase when written; matched case-insensitively) |
| Media type | `application/vnd.vibe-qc.qvf+zip` |
| macOS Uniform Type Identifier | `com.vibe-qc.qvf`, conforming to `public.zip-archive` and `public.content` |
| Type description | `QVF quantum-chemistry archive` |

QVF uses a proposed vendor-tree media type with the registered `+zip`
structured-syntax suffix (RFC 6838, RFC 6839). Its
[registration draft](../docs/iana-media-type-registration.md) awaits maintainer
approval for submission; the QVF media type remains unregistered until IANA
accepts it. A generic ZIP tool may open the archive, and a program that knows
the type reads it as QVF. It is the type a
web server sends for a `.qvf` file and the one a desktop entry or file
association names. A QVF archive has no magic number of its own beyond the ZIP
signature, and the manifest is written last (§ 2.1), so content sniffing cannot
tell it from other ZIP files; programs identify it by the extension, or by
finding `manifest.json` with a `qvf_version`.

`registry.json` carries the same values under `file_type`, and
`spec/file-type/` carries the declarations ready to copy (informative):

* `qvf-uti.plist` — the macOS type declaration, the dictionary that goes into
  an application's `UTImportedTypeDeclarations` (or
  `UTExportedTypeDeclarations`) array in `Info.plist`, with the type's
  description, conformance, the extension and the media type. One program of
  a family of applications exports the type and the others import it; the
  declarations are identical, so macOS resolves the type the same way
  whichever of them is installed.
* `qvf-mime.xml` — the freedesktop.org shared-mime-info definition, a
  subclass of `application/zip` matched by the glob `*.qvf`, for Linux
  desktops (installed into `$XDG_DATA_HOME/mime/packages/` or
  `/usr/share/mime/packages/` and activated with `update-mime-database`).

On Windows, the file association's `Content Type` value is the media type.

A picture of the archive, for a file manager's thumbnail or a quick-look
preview, is the `thumbnail` member of its first `preview` section (§ 5.15).

---

## 3. The manifest

### 3.1 Root object

```jsonc
{
  "qvf_version": 1,
  "schema_uri": "https://vibe-qc.org/spec/qvf/1/manifest.schema.json",
  "byte_order": "little",
  "source": {
    "program": "my-code",
    "version": "1.2.3",
    "calculation": "h2o_rhf_sto3g"
  },
  "sections": [ /* … */ ]
}
```

| Root field | Required | Meaning |
|---|:--:|---|
| `qvf_version` | **yes** | Integer format version. v1 = `1`. |
| `source` | **yes** | `{program, version, calculation}`, all strings; `program` and `version` non-empty. |
| `sections` | **yes** | Array of section objects (§ 4). |
| `schema_uri` | no | Canonical URI of the JSON Schema. Informational. |
| `byte_order` | no | Byte order of every binary member. The only valid value is `"little"`, which every v1 archive is whether it declares it or not (§ 2.2). |
| `provenance` | no | Calculation-level metadata (§ 3.2). |
| `metadata` | no | Descriptive metadata of the archive itself: title, authors, licence, identifiers, time stamps (§ 3.5). |
| `viewer_defaults` | no | Viewer hints: `auto_open`, camera `bookmarks`, the initial `camera`, a `crossfade` and per-section hint objects (§ 3.4). The keys `auto_open`, `bookmarks`, `camera` and `crossfade` are reserved, so no section may use one as its `id` (§ 4.1). |
| `thermochemistry` | no | Root thermochemistry block (§ 3.3). |
| `dipole_moment` | no | Root dipole block (§ 3.3). |
| `constraints` | no | Root geometry-constraint block (§ 3.3). |
| `energies` | no | Root energies block: the energy of the primary result, its components, and energies by method (§ 3.6). |
| `extensions` | no | Extension governance block (§ 7). |

Producers **MUST** emit `qvf_version: 1`. A consumer that only understands v1
**MUST** refuse to open a file whose `qvf_version` is an unrecognized *major*
version — with the one historical exception below.

> **Historical note — archives stamped `qvf_version: 2`.**
> vibe-qc **v0.10.0 – v0.15.x** stamped `qvf_version: 2` on archives containing
> a *periodic* `reaction.path`. That bump was a mistake: the only difference from
> v1 is a single **optional** member (`lattice` on `reaction.path`, § 5.5), which
> is the additive case that the versioning policy says must **not** bump the
> version. The bump was **withdrawn** by a governance ruling on 2026-07-10 (see
> `GOVERNANCE.md` § Version history).
>
> Such archives are v1-compatible. Consumers **SHOULD** accept `qvf_version: 2`
> and treat it as `1`. Producers **MUST NOT** emit it. A periodic reaction path
> is detected by the **presence of the `lattice` member**, never by the manifest
> version.
>
> A validator treats such an archive as `qvf_version: 1` for every check,
> the JSON Schema check included, and reports the warning
> `W_VERSION_WITHDRAWN` (§ 6): the archive is valid, and the warning records
> that its producer wrote a version producers must not write. A tool that
> updates such an archive in place (§ 2.3) writes `qvf_version: 1` and the v1
> `schema_uri` into its new manifest. Every other value of `qvf_version` is the
> error `E_VERSION`.

### 3.2 `provenance`

Optional and open (`additionalProperties: true`): a key that is not in the
table below is allowed, and a consumer ignores one it does not know. A
producer emits only what it knows. The recognised fields are typed by the
schema's root `provenance` property:

| Field | Type | Unit | Meaning |
|---|---|---|---|
| `method` | string | — | Method of the calculation, e.g. `"rhf"`. Beyond SCF it names the SCF method whose energy `scf_energy` is (§ 3.6). |
| `functional` | string | — | Exchange–correlation functional of a DFT method. |
| `basis` | string | — | Basis-set name. |
| `charge` | integer | e | Net charge. |
| `multiplicity` | integer | — | Spin multiplicity 2S+1. |
| `n_electrons` | integer ≥ 0 | — | Number of electrons the calculation treats explicitly, the same quantity as `basis.n_electrons` (§ 5.3): the total electron count minus the core electrons an ECP replaces. |
| `n_scf_iterations` | integer ≥ 0 | — | Number of SCF iterations. |
| `scf_converged` | boolean | — | Whether the SCF converged. |
| `scf_energy` | `{value, units}` | `units` is a unit name (§ 4.3), conventionally `hartree` | Energy of the SCF method that `method` names. |
| `fermi_energy` | `{value, units}` | `units` is a unit name, conventionally `ev` | Fermi energy. |
| `wall_seconds` | number ≥ 0 | s | Wall-clock time of the calculation. |
| `dimensionality` | integer, 0–3 | — | Echo of the structure's periodic-axis count (§ 5.1): informational here, and never a substitute for reading `pbc`. |
| `run_status` | enum | — | The archive's place in a calculation's lifecycle; see below. |
| `checkpoint` | object | — | Informative bookkeeping of a `running` snapshot, with a monotonic `seq`; see below. The schema does not type it. |
| `software` | array of software objects | — | The programs and libraries that produced the results; see below. |
| `git_commit` | string, 7–64 hexadecimal characters | — | The producer's own source revision: a git commit hash, abbreviated or full (40 characters for SHA-1, 64 for SHA-256). Git prints lowercase. |
| `n_threads` | integer ≥ 1 | — | Threads the calculation ran with, per process. |
| `n_mpi_ranks` | integer ≥ 1 | — | MPI ranks (processes); 1 for a serial run. |
| `n_gpus` | integer ≥ 0 | — | GPUs the calculation used; 0 for none. |
| `started_utc` | string | UTC | When the calculation started, in the form below. |
| `finished_utc` | string | UTC | When the calculation finished, in the same form. |
| `hostname` | string | — | **Deprecated**; see below. |

`scf_energy` and `fermi_energy` carry the unit names of § 4.3; the legacy
spellings `Eh`, `eV` and `Hartree` are accepted there but deprecated.
`started_utc` and `finished_utc` take the form of the time stamps of the root
`metadata` block (§ 3.5): an ISO 8601 date and time in UTC,
`YYYY-MM-DDThh:mm:ssZ`, optionally with a fractional second, the trailing `Z`
required. A validator checks the form (§ 6), not the truth or the order of the
two. `n_threads`, `n_mpi_ranks` and `n_gpus` record what the run used; the
resources a `job.spec` asks for are hints (§ 5.9), and the two need not agree.
A `pending` archive has not run, so these fields and the time stamps, when it
carries them, describe the step that prepared it.

**Agreement with the sections.** `provenance.n_electrons`, when present,
**MUST** agree with `basis.n_electrons` of a `wavefunction.gto` section (§ 5.3)
that states one.

**`software`** is an array of objects, one per program or library, each
`$defs/ProvenanceSoftware` (strict: only the fields below and vendor keys
beginning `x_`). The root `source` names the QVF producer (§ 3.1) and
`run.record.program` the code that ran (§ 5.8); `software` lists every
component that shaped the numbers, such as an integral library or an
exchange–correlation library.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `name` | string, non-empty | **yes** | Name of the program or library, e.g. `"integral-lib"`. |
| `version` | string | no | Version, as the component reports it. |
| `url` | string | no | Where the component is published, e.g. its home page. A public address only: machine names and internal addresses are private operational detail, like `hostname` below. |

```json
"provenance": {
  "method": "rks", "functional": "pbe",
  "software": [{"name": "my-code", "version": "1.2.3"},
               {"name": "integral-lib", "version": "2.9.0",
                "url": "https://example.org/integral-lib"}],
  "git_commit": "9f2b6c1d4e7a",
  "n_threads": 8, "n_mpi_ranks": 4, "n_gpus": 0,
  "started_utc": "2026-10-07T12:00:00Z", "finished_utc": "2026-10-07T12:07:31Z",
  "wall_seconds": 451.0
}
```

One provenance field has normative lifecycle semantics:

* **`run_status`** — one of `"pending"`, `"running"`, `"converged"`,
  `"failed"`; the archive's place in a calculation's lifecycle. `pending`
  describes a job that has not yet run — typically a container carrying a
  `structure` (§ 5.1) plus a `job.spec` (§ 5.9) and no result sections.
  `running` marks a live mid-run checkpoint snapshot (such snapshots may also
  carry an informative `checkpoint` bookkeeping object with a monotonic
  `seq`). `converged` and `failed` mark a settled terminal archive; a
  terminal archive whose producer embeds its own input/log also carries a
  `run.record` (§ 5.8). An absent `run_status` means "not stated" — a
  consumer **MUST NOT** infer a status, and in particular MUST NOT treat
  absence as `converged`. An archive moves from one status to the next by
  being updated in place (§ 2.3) or written anew. An archive that carries
  several `job.spec` sections (a job set, § 5.9) states the status of the set:
  `pending` until one of its jobs starts, `running` from then until every job
  has settled, then `converged` when every job converged and `failed` when at
  least one failed; the status of each job is the `run_status` of the
  `run.record` that names it (§ 5.8).

One provenance field is **deprecated**:

* **`hostname`** — the name of the machine the calculation ran on. Producers
  **SHOULD NOT** emit it. Consumers **MUST** ignore it for any purpose other
  than display and **MUST NOT** rely on it. It may be removed in a future
  major version. Archives are meant to be shared, and machine names are
  private operational detail rather than part of a calculation's result. The
  field stays listed so that archives which already carry it remain
  interpretable; its presence never makes an archive invalid. See also
  "Sharing and sanitisation" in § 5.8.

### 3.3 Root metadata blocks

These describe the calculation as a whole (not binary payloads), so they live at
the manifest root rather than as sections.

* **`thermochemistry`** — `zpve_eh`, `enthalpy_eh`, `entropy_cal_mol_k`,
  `gibbs_free_energy_eh` (Hartree / cal·mol⁻¹·K⁻¹), `temperature_k`,
  `pressure_atm`. All optional.
* **`dipole_moment`** — `total_debye`, `vector_debye` (3-vector, Debye),
  `origin`: either a conventional name (`"center_of_mass"`,
  `"center_of_nuclear_charge"`, `"origin"`) or an explicit 3-vector in **bohr**.
  This block stays the canonical place for a bare dipole. A `properties.electric`
  section (§ 5.13) may restate it beside the higher multipoles, and the two
  statements **MUST** then agree.
* **`constraints`** — `frozen_atoms` (0-based indices), `distance_constraints`
  (each `{atoms: [i, j], target_angstrom}`). An `active` region of a
  structure (§ 5.1, *Named atom regions*) states the complement; a validator
  warns when the two overlap (`W_REGION_ACTIVE_FROZEN`).
* **`energies`** — the energies of the calculation, specified in § 3.6.

### 3.4 `viewer_defaults`

An optional root object carrying hints for consumers that render the archive:
which sections to show first, camera bookmarks and the initial camera, a
cross-fade between two volumes, and how to draw each section.
Hints are suggestions, not data. A consumer **MAY** ignore any hint, **MUST**
ignore a hint it does not understand, and **MUST NOT** refuse to open a file
because a hint is malformed: it ignores that hint and opens the file as if the
hint were absent. A consumer that validates the manifest against the schema
before opening therefore does not refuse a file over a finding in
`viewer_defaults`. Producers **SHOULD** emit hints in the shapes and the
lowercase spellings given here.

| Member | Value |
|---|---|
| `auto_open` | Array of section ids to show first. The first `structure` section it lists is the archive's first structure (§ 4.1). |
| `bookmarks` | Ordered camera bookmarks (`$defs/Bookmark`): a `name`, an optional `description` and a `camera` (`$defs/Camera`) with `position`, `focal_point` and `view_up` in Å and exactly one of `view_angle` (perspective, degrees) or `parallel_scale` (orthographic). The list order is the playback order. |
| `camera` | The camera a consumer starts with, an object in the shape of a bookmark's `camera` (`$defs/Camera`); below. |
| `crossfade` | Two volume sections to cross-fade between and where the blend starts, `{a, b, blend}`; below. |
| any other key | A section id; the value is that section's hint object (§ 3.4.1). A key that names no section is ignored. |

`auto_open`, `bookmarks`, `camera` and `crossfade` are reserved: a section
**MUST NOT** use one as its `id`, because its hint object could not be told
apart from the reserved member. A validator reports a section that does
(§ 6).

**`camera`.** The view a consumer opens the archive with: `position`,
`focal_point` and `view_up`, Cartesian 3-vectors in Å, and exactly one of
`view_angle` (perspective, in degrees, between 0 and 180 exclusive) and
`parallel_scale` (orthographic, in Å, positive), the shape of
`$defs/Camera`. A consumer that cannot use the camera, because it is not
such an object or because the consumer draws no 3-D scene, ignores it. A
consumer **MAY** open an archive without a `camera` hint at the camera of its
first bookmark.

**`crossfade`.** An object that asks a consumer to show two volume sections
(`volume.*`, § 5.2) blended into each other, for example two orbitals or two
densities on one grid:

| Key | Required | Type | Meaning |
|---|:--:|---|---|
| `a` | yes | string | `id` of the first volume section. |
| `b` | yes | string | `id` of the second volume section. |
| `blend` | no | number, 0 to 1 | Where the blend starts: `0` shows `a` alone, `1` shows `b` alone. Default `0.5`. |

A consumer ignores a `crossfade` that is not an object or lacks `a` or `b`,
and one whose `a` or `b` does not name a section it can draw. It reads a
`blend` that is absent, not a finite number, or outside 0 to 1 as `0.5` and
still applies the pair.

`camera`, `crossfade` and the per-section key `energy_window` (§ 3.4.1) are
specified here only, like `render` and `transfer_function`: the schema
reserves `camera` and `crossfade` but does not check their values, a
validator **MAY** report a value that does not match this section as a
warning, and it **MUST NOT** fail an archive because of one.

#### 3.4.1 Section hint object

A section hint object (`$defs/ViewerHint`) suggests how one section is drawn.
It is defined independently of where it is stored: v1 keys it by section id
directly inside `viewer_defaults`, and the keys below keep their meaning
wherever a later version places the object. Every key is optional. The object
is open, so a consumer ignores keys it does not know.

| Key | Type | Meaning |
|---|---|---|
| `isovalue` | number | Contour level, in the section's data units (§ 4.3). |
| `colormap` | string | Name of the colour map to draw with. Names are not standardised; a consumer uses its default for a name it does not know. |
| `opacity` | number, 0 to 1 | Opacity of the drawn surface; in volume mode, the peak of the consumer's default opacity ramp. |
| `replication` | three integers ≥ 1 | Cells to draw along each lattice vector of a periodic structure. |
| `render` | string | How a scalar-field section is first drawn: `"isosurface"` (the default) or `"volume"`. |
| `transfer_function` | object | The function a scalar-field section is drawn with as a volume. |
| `energy_window` | `[min, max]` | The energy range a `bands` or `dos.*` section is first plotted over, in eV relative to the Fermi level. |

A scalar-field section is one a consumer draws from a 3-D grid: `volume.*` and
`basis.ao`. The schema types the first four keys, so a malformed value of one
of them fails schema conformance (§ 6). `render`, `transfer_function` and
`energy_window` are specified here only: a validator **MAY** report one that
does not match this section as a warning, and **MUST NOT** fail an archive
because of it.

**`render`.** `"isosurface"` contours the field at `isovalue`; `"volume"` draws
the field itself through a transfer function. A consumer **MAY** accept other
capitalisations and surrounding whitespace, and treats any value it does not
recognise as `"isosurface"`. A consumer that cannot draw the section as a
volume (it has no volume renderer, does not draw that kind as one, or the
field has no finite samples) ignores `render` and draws the section as it
otherwise would. In volume mode `isovalue` is unused. Without a
`transfer_function` the consumer builds its own default function for the kind,
with `colormap` as the palette and `opacity` as the peak of its opacity ramp;
with one, the function's opacity nodes decide the opacity and `opacity` is not
applied.

**`transfer_function`.** A JSON object, used whenever the section is drawn as a
volume, whether `render` or the user chose that mode:

| Key | Required | Shape | Meaning |
|---|:--:|---|---|
| `range` | yes | `[low, high]` | Two finite numbers, `high > low`, in the section's data units (§ 4.3). The window the function is defined over; samples outside it take the value at the nearer end. |
| `color` | yes | array of `[x, r, g, b]` | Colour nodes, at least one: `x` in data units, `r`, `g`, `b` from 0 to 1. |
| `opacity` | yes | array of `[x, a]` | Opacity nodes, at least one: `x` in data units, `a` from 0 to 1. |
| `preset` | no | string | Name of the opacity ramp the nodes were derived from, for a consumer's editor. Names are not standardised; the nodes, not the name, define the function. |
| `colormap` | no | string | `"custom"`: the `color` nodes are the palette. Absent or any other value: the palette follows the section's `colormap` hint (or the consumer's default), and the value names the colour map the nodes were sampled from; a consumer that cannot resolve that palette **MAY** draw the nodes as given. |

Between nodes, colour and opacity vary linearly with `x`; beyond the outermost
node they keep its value, and a node position outside `range` clamps to the
nearer end. A consumer drops a node that is not an array of the right length,
has a non-finite member, or has a colour or opacity outside 0 to 1, and sorts
the remaining nodes by `x`. It ignores the whole function, drawing with its
default as if none were given, when `range` is not two finite numbers with
`high > low` or when no colour node or no opacity node remains. Other keys are
ignored. A producer that wants its colour nodes drawn as given sets `colormap`
to `"custom"`.

A spin density that opens as a volume, with a diverging palette and both lobes
visible (`spin` is the section's `id`):

```json
"viewer_defaults": {
  "spin": {
    "render": "volume",
    "transfer_function": {
      "range": [-0.02, 0.02],
      "color": [[-0.02, 0.23, 0.30, 0.75], [0.0, 0.95, 0.95, 0.95], [0.02, 0.71, 0.02, 0.15]],
      "opacity": [[-0.02, 0.5], [-0.002, 0.0], [0.002, 0.0], [0.02, 0.5]],
      "colormap": "custom"
    }
  }
}
```

**`energy_window`.** The energy range a consumer first plots a `bands`
section or a `dos.*` section (§ 5.6) over, so that a producer can open an
all-electron spectrum, whose core states lie hundreds of eV below the Fermi
level, on its valence region. The value is `[min, max]`: two finite numbers,
`max > min`, in eV relative to the Fermi level (the band energies minus
`kpath.fermi`, and the DOS energy grid as stored, which is referenced to it).
A consumer **MAY** also accept the objects `{"min": …, "max": …}` and
`{"emin": …, "emax": …}`, which a producer **SHOULD NOT** write. It ignores
any other value, a non-finite number or a window with `max ≤ min`, and plots
as if no window were given. A consumer that draws a `bands` and a `dos.*`
section on one energy axis may apply the window of either. The user's own
choice of range overrides it, like any hint.

A periodic archive that opens at a saved view, with its band structure and
DOS on the valence region and two densities half cross-faded (`bands`,
`dos`, `rho_a` and `rho_b` are section ids):

```json
"viewer_defaults": {
  "camera": {"position": [0.0, -12.0, 4.0], "focal_point": [0.0, 0.0, 0.0],
             "view_up": [0.0, 0.0, 1.0], "view_angle": 30.0},
  "crossfade": {"a": "rho_a", "b": "rho_b", "blend": 0.5},
  "bands": {"energy_window": [-15.0, 10.0]},
  "dos": {"energy_window": [-15.0, 10.0]}
}
```

### 3.5 Root `metadata`

An optional root object (`$defs/Metadata`) that describes the archive itself,
so that it can be cited, found, and traced: what it is, who made it, under
which licence it may be used, and which identifiers name it and its sources.
The blocks of § 3.2 and § 3.3 describe the calculation; this one describes the
archive. Every field is optional. None of them changes how the rest of the
archive is read, and a consumer **MAY** ignore the block. The block is
**strict**: a key not listed below is an error unless it begins with `x_`,
which a producer may use for its own additions.

```json
"metadata": {
  "title": "Water: RHF/STO-3G density and orbitals",
  "created_utc": "2026-10-07T12:00:00Z",
  "uuid": "3f2504e0-4f89-41d3-9a0c-0305e82c3301",
  "authors": [{"name": "A. Researcher", "orcid": "0000-0002-1825-0097"}],
  "license": "CC-BY-4.0",
  "keywords": ["water", "electron density"]
}
```

| Field | Type | Meaning |
|---|---|---|
| `title` | string | Short human-readable title. |
| `description` | string | Free-text description of the contents. |
| `created_utc` | string | When the archive was first written: an ISO 8601 date and time in UTC, `YYYY-MM-DDThh:mm:ssZ`, optionally with a fractional second (`…:00.25Z`). The trailing `Z` is required. |
| `modified_utc` | string | When the archive was last changed, in the same form. Absent means not changed since `created_utc`. |
| `uuid` | string | Identifier of this archive: an RFC 4122 UUID in lowercase hexadecimal 8-4-4-4-12 form, with a version digit from 1 to 8 and the RFC 4122 variant (the first digit of the fourth group is `8`, `9`, `a`, or `b`). |
| `authors` | array of author objects | People or groups responsible for the contents, in citation order. |
| `license` | string | Licence of the contents. An [SPDX](https://spdx.org/licenses/) identifier or expression (e.g. `"CC-BY-4.0"`) is **RECOMMENDED**. |
| `doi` | string | DOI under which the archive is published, without a resolver prefix (e.g. `"10.5281/zenodo.1234567"`). |
| `keywords` | array of strings | Subject keywords for search and cataloguing. |
| `derived_from` | array of strings | Archives or publications this archive was derived from, each a `uuid` or a DOI. |
| `tags` | array of strings | Free labels for a user's own organisation of archives; unlike `keywords`, not meant for publication. |

An author object (`$defs/MetadataAuthor`, strict like the block):

| Field | Required | Meaning |
|---|:--:|---|
| `name` | **yes** | Name as it should be cited. |
| `orcid` | no | ORCID iD, e.g. `"0000-0002-1825-0097"`. |
| `affiliation` | no | Institution. |
| `email` | no | Contact address. |

`email` and `affiliation` are personal data. Archives are meant to be shared,
so a producer **SHOULD NOT** emit either by default, but only when the person
concerned asks for it; a tool that sanitises an archive for sharing treats
them like the personal content of a `run.record` ("Sharing and sanitisation",
§ 5.8).

**Identity and time.** A producer **SHOULD** set `created_utc` and `uuid` in
every archive it writes, generating a random (version 4) `uuid` for each one;
the reference writers do so by default and let the caller turn it off, for
example to keep test vectors reproducible. An archive that its producer updates
in place (§ 2.3), such as a `job.spec` archive that moves from `pending` to
`converged` (§ 3.2), **MAY** keep its `uuid` and then **SHOULD** set
`modified_utc`. A tool that writes a new archive from an existing one (a
converter, a sanitiser, a subset) **SHOULD** give the new archive its own
`uuid` and list the source's `uuid` or DOI in `derived_from`. A validator checks
the form of the two time stamps and of `uuid` (§ 6), not their truth.

### 3.6 Root `energies`

An optional root object (`$defs/Energies`) stating the energies of the
calculation: the energy of the archive's primary result, a decomposition of
it into components, and the energies of the same system by further methods,
for example the SCF reference and the correlated energy of an MP2
calculation. Every energy is a `{value, units}` object
(`$defs/ValueWithUnits`), and producers **SHOULD** write `hartree`. The object
is strict: it carries only the fields below and vendor keys beginning `x_`.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `total` | `{value, units}` | **yes** | Energy of the archive's primary result: the calculation its result sections (`wavefunction.gto`, `forces`, `hessian`, …) belong to. |
| `method` | string | no | Method of the primary result, e.g. `"rhf"`, `"rks"` or `"mp2"`. |
| `components` | object (`$defs/EnergyComponents`) | no | Named contributions to `total`; table below. |
| `by_method` | array of objects (`$defs/EnergyByMethod`) | no | The energy of the same system by each further method: `method` (string, required), `total` (`{value, units}`, required) and `components` (as above, optional). Strict, like the block itself. |
| `units_note` | string | no | Free-text note on the units, for people; it declares nothing. |

`components` (`$defs/EnergyComponents`, strict) names each contribution
by one of the keys below; every key is optional and its value is a
`{value, units}` object. A key beginning `x_` names a further,
producer-defined component and is a `{value, units}` object as well.

| Component | Meaning |
|---|---|
| `nuclear_repulsion` | Nuclear–nuclear repulsion energy. |
| `electronic` | Electronic energy: everything but `nuclear_repulsion`. |
| `one_electron` | One-electron energy: kinetic energy plus electron–nuclear attraction. |
| `two_electron` | Two-electron energy: Coulomb plus exchange (Hartree–Fock), or Coulomb plus exchange–correlation (Kohn–Sham). |
| `exchange_correlation` | Exchange–correlation energy of a density functional. |
| `exchange` | Exchange energy: Hartree–Fock exchange, or the exchange part of `exchange_correlation`. |
| `correlation` | Correlation energy: a correlated energy minus its reference energy, or the correlation part of `exchange_correlation`. |
| `dispersion` | Dispersion correction, e.g. DFT-D3. |
| `solvation` | Contribution of a solvent model. |
| `zpve` | Zero-point vibrational energy. |
| `thermal` | Thermal correction to the energy at `thermochemistry.temperature_k` (§ 3.3), excluding `zpve`. |
| `embedding` | Interaction with an embedding environment, e.g. QM/MM or an embedding potential. |

Components may overlap (`exchange_correlation` contains `exchange` and
`correlation`) and need not be exhaustive, so a consumer **MUST NOT** add
them up to obtain `total`.

**Consistency with the other root blocks.** Where the manifest states one
energy twice, the two statements **MUST** agree within 1e-8 hartree:

* `provenance.scf_energy` (§ 3.2) is the energy of the method that
  `provenance.method` names. Every energy that `energies` states for that
  same method — each `by_method` entry whose `method` is that name, and
  `total` when `energies.method` is that name — **MUST** agree with it.
  Method names are compared case-insensitively in ASCII, so `"RHF"` and
  `"rhf"` are one method. For a calculation beyond SCF, `provenance.method`
  accordingly names the SCF method whose energy `scf_energy` is, and
  `energies.method` the method of the final result. An energy of `energies`
  whose method is not named, or is another method, is not compared.
* `components.zpve` **MUST** agree with `thermochemistry.zpve_eh` (§ 3.3).

A validator converts both values to hartree before comparing them
(1 hartree = 27.211386245988 eV = 627.5094740631 kcal/mol =
2625.4996394799 kJ/mol, CODATA 2018), reports a disagreement as
`E_ROOT_INCONSISTENT` (§ 6), and skips a comparison when it does not
recognise a unit. The unit strings it recognises, case-insensitively, are
`hartree` (and its older spellings `Eh` and `Ha`), `ev`, `kcal_per_mol` and
`kj_per_mol`.

An MP2 calculation on an RHF reference:

```json
"provenance": {"method": "rhf", "scf_energy": {"value": -74.9629, "units": "hartree"}},
"energies": {
  "total": {"value": -75.0124, "units": "hartree"},
  "method": "mp2",
  "components": {"correlation": {"value": -0.0495, "units": "hartree"}},
  "by_method": [
    {"method": "rhf", "total": {"value": -74.9629, "units": "hartree"}},
    {"method": "mp2", "total": {"value": -75.0124, "units": "hartree"}}
  ]
}
```

The `rhf` entry restates `provenance.scf_energy` and must agree with it. The
MP2 `total` and the `mp2` entry are not compared with it, because their
method is not the one `provenance.method` names.

---

## 4. Sections and members

### 4.1 Section object

```jsonc
{
  "id": "vol_dens_0",
  "kind": "volume.density",
  "label": "Electron density",
  "members": { /* role -> member spec */ }
}
```

| Field | Required | Meaning |
|---|:--:|---|
| `id` | **yes** | Unique within the archive. `^[A-Za-z0-9_.-]+$`. **MUST NOT** be `auto_open`, `bookmarks`, `camera` or `crossfade` (reserved `viewer_defaults` keys, § 3.1, § 3.4). |
| `kind` | **yes** | Canonical kind (§ 5) or `x_<vendor>.*`. |
| `members` | **yes** | Map from member *role* to a JSON or binary member spec. |
| `label` | no | Human-readable display label. |
| `component` | no | Component hint (e.g. for `volume.orbital`). |
| `critical` | no | If `true`, a consumer that does not support `kind` **MUST** refuse to open the archive. Default `false` (§ 7.4). |
| `schema_uri` | no | URI of a JSON Schema for a vendor section's members. |
| `structure_ref` | no | Id of the `structure` section (§ 5.1) this section describes. |
| `run_ref` | no | Id of the `run.record` section (§ 5.8) of the program run that produced this section. |
| `group` | no | Free-text label that groups related sections for display, e.g. `"step 2: frequencies"`. |

Some kinds add kind-specific peer fields on the section object (e.g.
`volume.difference` carries `operand_a`/`operand_b`, `volume.orbital`
carries `wavefunction_ref`, `mo_index` and `spin`, and `reaction.waypoints`
carries `trajectory_ref`). These are documented per kind in § 5.

**Section references and grouping.** Any section, of any kind including a
vendor kind, **MAY** carry `structure_ref`, `run_ref`, and `group`. They make
an archive that holds several structures or several steps of a calculation
unambiguous: a consumer learns which geometry a volume, wavefunction, or
spectrum belongs to and which program run produced it, instead of guessing
from section order or ids. `structure_ref` **MUST** name a section of kind
`structure`, and `run_ref` a section of kind `run.record`, in the same archive;
a validator reports one that does not (§ 6). A section without them makes no
statement, and a consumer keeps its usual behaviour, for example using the
archive's only `structure`, or the first structure of an archive with several
(below). `group` carries no meaning beyond grouping:
sections with equal `group` values belong together, and a consumer **MAY**
present them together, for instance as one node of a tree.

**Section ids carry no meaning.** An id names a section so that other
sections and `viewer_defaults` can refer to it; nothing else may be read
into it. `structure` is a conventional id that the reference writers use by
default, not a role: an archive may hold structures with any ids, such as
`structure_m1` and `structure_m2` for the species of a scheme, and none named
`structure`. A consumer **MUST** find sections by their `kind` and by the
references of § 4.1 and § 5, and **MUST NOT** depend on a conventional id.

**The first structure.** A consumer that shows one structure at a time, or
needs one structure for an operation that names none, uses the **first
structure**: the first `structure` section that `viewer_defaults.auto_open`
lists (§ 3.4), else the first section of kind `structure` in `sections`
order. It **SHOULD** also offer the archive's other structures, for example
by showing a structure when its section is selected. A producer that wants a
particular structure shown first lists it in `auto_open`. The rule chooses
what to show and changes no reference: a section without `structure_ref` in
an archive with several structures still makes no statement about which one
it describes. A standalone `bonds` section is the one exception: its atom
indices need a structure, and without `structure_ref` they address the first
structure (§ 5.1).

The kind-specific references stay as they are: `operand_a` and `operand_b` of
`volume.difference` (§ 5.2), `wavefunction_ref` of `volume.density`,
`volume.spin` and `volume.orbital` (§ 5.2), `trajectory_ref` of `reaction.waypoints` (§ 5.5),
and the `structure_ref` inside the `basis` payload of `wavefunction.gto`
(§ 5.3) and `wavefunction.bloch` (§ 5.3.1). When a section carries a `structure_ref` and one of its payloads
carries one too, **the section's takes precedence**: a consumer reads the
payload's atom indices, such as the shell `center` indices of a `basis`,
against the atoms of the structure that the section names. Producers
**SHOULD** keep the two equal.

### 4.2 Member specs

**JSON member:**

```jsonc
{ "path": "structure/structure.json", "format": "json", "sha256": "<64 hex>",
  "size": 1834 }
```

**Binary member:**

```jsonc
{
  "path": "volumes/density.dat",
  "format": "binary",
  "dtype": "float32",
  "shape": [80, 80, 80],
  "sha256": "<64 hex>",
  "size": 2048000
}
```

* `format` is `"json"` or `"binary"`.
* `sha256` is the lowercase hex sha256 of the **exact bytes stored for that
  member** (the uncompressed payload). Consumers **MUST** verify it before use.
* `size` (optional, on every member spec: JSON, binary and opaque) is the
  **uncompressed byte count** of the stored member, an integer ≥ 0. It
  **MUST** equal the uncompressed size that the ZIP central directory records
  for the member's entry, so for a binary member with a `dtype` it is
  `itemsize(dtype) × ∏(shape)`. Producers **SHOULD** write it; the reference
  writers write it for every member. A validator checks it against the
  central directory before reading the member, and reports a disagreement as
  `E_BINARY_SIZE` (§ 6). A consumer that relies on `size` — to allocate a
  buffer before inflating, or to size-gate rendering (§ 5.8) — **MUST** first
  check that it equals the size the central directory records, and treat a
  member whose `size` disagrees as invalid. Archives written before `size`
  existed omit it and remain valid.
* JSON members **MUST** parse as UTF-8 JSON.
* Binary members are **raw, C-contiguous, little-endian** arrays. `dtype` is one
  of: `int8`, `int16`, `int32`, `int64`, `uint8`, `uint16`, `uint32`, `uint64`,
  `float32`, `float64`. The stored byte length **MUST** equal
  `itemsize(dtype) × ∏(shape)`.
* A small set of **opaque binary members** carry no `dtype`/`shape`:
  `citations.references` (UTF-8 BibTeX bytes), the `run.record` members
  `input` / `log` (UTF-8 text) and `attachment.*` (arbitrary bytes, § 5.8),
  the `preview` members `thumbnail` and `image` (§ 5.15), and any member of a
  vendor section (§ 7.3) that its producer writes without them. Consumers
  skip the byte-length check for these and decode per the owning kind's
  contract.
* `media_type` (optional, on every member spec) is the IANA media type of the
  member's bytes, such as `image/png`, `text/plain` or `application/json`: a
  type and a subtype, without parameters (RFC 6838). It describes the bytes
  and changes nothing in how they are read: a JSON member is UTF-8 JSON and a
  binary member with a `dtype` is a little-endian array whatever its
  `media_type` says. A kind may require it, as `preview` does (§ 5.15);
  elsewhere it is a hint for programs that hand a member to another program,
  most usefully on opaque members.

### 4.3 Units and numeric conventions

Producers convert to these units at write time. Consumers **MUST** treat on-disk
units as the contract (they may convert for display).

| Field | Unit / convention |
|---|---|
| `structure.atoms[].position` | Ångström |
| `structure.lattice_vectors` | Ångström, row vectors |
| `trajectory.lattice` | Ångström, row vectors (the structure convention); see *Lattice conventions* below |
| `reaction.path.lattice` | bohr, column matrix (columns = a, b, c); see *Lattice conventions* below |
| `volume.*.grid.origin` | bohr |
| `volume.*.grid.voxel_vectors` | bohr per grid step |
| `volume.density.data` | e / bohr³ (electron density) |
| `volume.orbital.data` | bohr^(−3/2), for an orbital normalized in bohr; the normalization itself (for example per cell of a periodic orbital) is the producer's |
| `volume.potential.data` | hartree / e (atomic units of potential) |
| `volume.rdg.data` | dimensionless, s(r) = \|∇ρ\| / (2(3π²)^⅓ ρ^⅔) |
| `volume.transition_density.data` | e / bohr³ (the transition density of one excitation, § 5.2) |
| `volume.laplacian.data` | e / bohr⁵ (∇²ρ), unit name `e_per_bohr5` |
| `volume.vector.data`, `volume.complex.data`, `volume.series.data` | the unit of the sampled field, declared as `grid.units.data` when the vocabulary names it; vector components are Cartesian, in the frame of `origin` |
| `volume.series` `axis.values` | `axis.units`; dimensionless when absent |
| periodic `volume.*.grid` axis `a` | `voxel_vectors[a] × (shape[a] − 1)` (`includes_endpoint` true, the default) or `voxel_vectors[a] × shape[a]` (false) equals lattice vector `a` of the grid's structure, in bohr (§ 5.2) |
| `trajectory.coords`, `reaction.path.coords` | Ångström |
| `trajectory.metadata.energies`, `trajectory.energies`, `reaction.path.energies`, `reaction.path.waypoints[].energy_eh` | Hartree |
| `trajectory.velocities`, `reaction.path.velocities` | Å / fs |
| `trajectory.gradient`, `reaction.path.gradient` | hartree / bohr; the energy gradient, so the forces are its negative (§ 5.5) |
| `trajectory.times`, `reaction.path.times`, `metadata.timestep_fs` | fs |
| `trajectory.cell_volumes` | Å³ |
| `trajectory.temperatures` | kelvin |
| `bands.eigenvalues`, `bands.kpath.fermi`, `fermi_energy_ev` | eV |
| `spectra.ir.frequencies` / `intensities` | cm⁻¹ / km·mol⁻¹ |
| `spectra.uvvis.frequencies` / `energies_ev` | eV |
| `spectra.xas.frequencies`, `spectra.xes.frequencies` | eV; `intensities` as `xray.intensity` says: dimensionless, or megabarn (1 Mb = 10⁻²² m²) for cross sections (§ 5.4) |
| `spectra.mossbauer` isomer shift, quadrupole splitting, linewidth / hyperfine field | mm/s / tesla, fixed by the field names; EFG tensor and contact density in atomic units (§ 5.4) |
| `diffraction.powder.x` | degrees (`axis.quantity: two_theta`), Å⁻¹ (`q`) or Å (`d`), fixed by the axis quantity (§ 5.17) |
| `diffraction.*` wavelengths, d spacings / angles and profile widths | Å / degrees, fixed by the field names; \|F\|² in electrons² (X-rays) or fm² (neutrons) (§ 5.17) |
| `pores.*` diameters / areas / volumes | Å / Å² / Å³ per cell, fixed by the field names; gravimetric and volumetric values in cm³/g, m²/g and m²/cm³ with the density in g/cm³; `pores.size_distribution.values` as its `convention` and `normalization` say (§ 5.18) |
| `electrochemistry.series.x` / `.y` | fixed by `axis.quantity` and `value.quantity`: V, s, V/s, mol/L, K, or dimensionless for the pH / A, A/cm², A/g, V, F, F/cm² or F/g (§ 5.19) |
| `electrochemistry.impedance` frequencies / real and imaginary parts | Hz / Ω, or Ω·cm² for an area-specific impedance, fixed by `impedance.quantity`; the sign of the imaginary part as `impedance.imaginary_convention` declares (§ 5.19) |
| `electrochemistry.*` potentials, amplitudes / scan rates / areas, masses / concentrations / temperatures | V and A / V/s / cm², g / mol/L / K, fixed by the field names (§ 5.19) |
| `spectra.2d.x` / `.y` / `.intensities` | eV / eV / dimensionless (`arbitrary` or `normalized`, § 5.4); shifts and widths in eV, fixed by the kind |
| `vibrations.metadata.frequencies` | cm⁻¹ |
| `wavefunction.gto.basis.shells[].exponents` | bohr⁻² |
| `wavefunction.gto.mo_metadata.energies` | Hartree |
| `wavefunction.gto.basis.ecp[].projectors[]` | `exponents` bohr⁻²; `coefficients` hartree · bohr^(2 − n) for the radial power n, so U(r) is in hartree (§ 5.3) |
| `wavefunction.gto.overlap` | dimensionless; AOs as Appendix A.1 defines them |
| `wavefunction.gto.density_matrix`, `density_matrix_alpha`, `density_matrix_beta` | electrons: tr(P · S) is the electron count (§ 5.3) |
| `wavefunction.bloch.energies` | hartree (§ 5.3.1) |
| `wavefunction.bloch.kpoints.kpoints` | fractional reciprocal-lattice coordinates, k = k₁b₁ + k₂b₂ + k₃b₃ with a_i · b_j = 2π δ_ij (§ 5.3.1) |
| `dos.*.energies` | eV (referenced to E_F at 0.0) |
| `fermi_surface.energies` | eV (signed: E(k) − E_F) |
| `fermi_surface.mesh.lattice_vectors` / `reciprocal_lattice` | Ångström, row vectors / Å⁻¹, row vectors, 2π included |
| `phonon_bands.frequencies`, `phonon_dos.frequencies` | cm⁻¹ |
| `equation_of_state.volumes` / `energies` | Å³ / eV |
| `equation_of_state.fit.V0` / `E0` / `B0` | Å³ / eV / GPa |
| `forces.gradient` | hartree / bohr; the energy gradient ∂E/∂R, so the forces are its negative (§ 5.10) |
| `forces.stress` | hartree / bohr³ |
| `hessian.matrix` | hartree / bohr²; hartree / (bohr² · amu) when `meta.mass_weighted` is true (§ 5.11) |
| `excited_states` `excitation_energy` / `total_energy` | `{value, units}` objects; producers SHOULD write `ev` / `hartree` (§ 5.12) |
| `excited_states` `oscillator_strength` | dimensionless |
| `excited_states` `rotatory_strength_cgs` | 10⁻⁴⁰ esu²·cm² (the "10⁻⁴⁰ cgs" unit), signed |
| `excited_states` `transition_dipole` / `transition_magnetic_dipole` | atomic units: e·bohr / e·ħ/mₑ (= 2 μ_B) |
| root `energies` | `{value, units}` objects; producers SHOULD write `hartree` (§ 3.6) |
| `properties.electric.dipole` | debye (§ 5.13) |
| `properties.electric.quadrupole` / `.octupole` | debye · Å / debye · Å²; `origin`, when a vector, in bohr (§ 5.13) |
| `properties.electric.polarizability` / `.hyperpolarizability` | atomic units, e² a₀² / E_h and e³ a₀³ / E_h² (§ 5.13) |
| `properties.elastic.stiffness`, moduli | GPa; `compliance` in GPa⁻¹; `poisson_ratio` dimensionless (§ 5.13) |
| `properties.dielectric.electronic` / `.ionic` / `.static` | dimensionless (relative permittivity) (§ 5.13) |
| `properties.dielectric.born_charges` / `.piezoelectric` | e / C · m⁻² (§ 5.13) |
| `surface.points` `points` / `areas_angstrom2` / `charge`, `charge_corrected` / `potential` | Å, in the frame of the structure / Å² / e / hartree / e; `switching` and `weight` dimensionless; `meta` radii, area and volume in Å, Å², Å³, fixed by the field names (§ 5.20) |
| `properties.magnetic.magnetizability` tensors and values | atomic units of magnetizability, e² a₀² / mₑ (`e2_bohr2_per_me`); `origin`, when a vector, in bohr (§ 5.13) |

When adding fields, prefer unit-bearing names (`energy_eh`, `energy_ev`,
`frequency_cm`) or a `{value, units}` object.

#### Unit names

A unit is named by one of the **unit names** below, a controlled vocabulary.
The JSON Schema carries the same list in the same order as `$defs/UnitName`,
and the two are kept identical. Names are case-sensitive. The list names
units; it changes none: every unit of the table above keeps its meaning.

| Unit name | Quantity | Definition or note |
|---|---|---|
| `angstrom` | length | 1 Å = 10⁻¹⁰ m |
| `bohr` | length | a₀ = 0.529177210903 Å (CODATA 2018) |
| `hartree` | energy | E_h = 27.211386245988 eV (CODATA 2018) |
| `ev` | energy | 1 eV = 1.602176634 × 10⁻¹⁹ J (exact) |
| `kcal_per_mol` | molar energy | thermochemical kcal·mol⁻¹, 4.184 kJ·mol⁻¹ (exact); E_h N_A = 627.5094740631 kcal·mol⁻¹ |
| `kj_per_mol` | molar energy | kJ·mol⁻¹; E_h N_A = 2625.4996394799 kJ·mol⁻¹ (CODATA 2018) |
| `cm-1` | wavenumber | 1 cm⁻¹ = 100 m⁻¹; as an energy E = h c ν̃, with E_h / (h c) = 219474.6313632 cm⁻¹ (CODATA 2018) |
| `nm` | length (wavelength) | 1 nm = 10⁻⁹ m; as a photon energy E = h c / λ, with h c = 1239.841984332 eV·nm (exact) |
| `debye` | electric dipole moment | 1 D = 10⁻²¹ / c C·m ≈ 3.335641 × 10⁻³⁰ C·m |
| `mhz` | frequency | 1 MHz = 10⁶ s⁻¹ |
| `hz` | frequency | 1 Hz = 1 s⁻¹ |
| `ppm` | dimensionless ratio | 10⁻⁶; chemical shifts and shieldings |
| `km_per_mol` | IR intensity | km·mol⁻¹, the integrated molar absorption coefficient |
| `a3` | volume | 1 Å³ = 10⁻³⁰ m³ |
| `bohr3` | volume | a₀³ |
| `gpa` | pressure | 1 GPa = 10⁹ Pa |
| `fs` | time | 1 fs = 10⁻¹⁵ s |
| `ps` | time | 1 ps = 10⁻¹² s |
| `kelvin` | temperature | the SI kelvin |
| `atm` | pressure | standard atmosphere, 101 325 Pa (exact) |
| `e` | electric charge | elementary charge, 1.602176634 × 10⁻¹⁹ C (exact) |
| `amu` | mass | unified atomic mass unit (dalton), 1.66053906660 × 10⁻²⁷ kg (CODATA 2018) |
| `radian` | plane angle | the SI radian |
| `degree` | plane angle | π / 180 rad |
| `dimensionless` | — | a pure number, such as a normalized intensity |
| `angstrom-1` | reciprocal length | 1 Å⁻¹ = 10¹⁰ m⁻¹ |
| `gpa-1` | compliance (reciprocal pressure) | 1 GPa⁻¹ = 10⁻⁹ Pa⁻¹ |
| `angstrom_per_fs` | velocity | 1 Å / fs = 10⁵ m s⁻¹ |
| `hartree_per_bohr` | force, energy gradient | E_h / a₀ = 8.2387234983 × 10⁻⁸ N = 51.422067476 eV / Å (CODATA 2018) |
| `hartree_per_bohr2` | force constant, Hessian | E_h / a₀² = 1556.8931028 J m⁻² (CODATA 2018) |
| `hartree_per_bohr3` | stress, energy density | E_h / a₀³ = 2.9421015697 × 10¹³ Pa (CODATA 2018) |
| `ev_per_angstrom` | force, energy gradient | 1 eV / Å = 1.602176634 × 10⁻⁹ N (exact) |
| `hartree_per_e` | electric potential | E_h / e = 27.211386245988 V (CODATA 2018) |
| `hartree_per_e_bohr` | electric field | E_h / (e a₀) = 5.1422067476 × 10¹¹ V m⁻¹ (CODATA 2018) |
| `e_per_bohr3` | charge density, electron density | e / a₀³ = 1.0812023846 × 10¹² C m⁻³ (CODATA 2018) |
| `e_per_bohr4` | density gradient | e / a₀⁴ = 2.0431763921 × 10²² C m⁻⁴ (CODATA 2018) |
| `e_per_bohr5` | density Laplacian | e / a₀⁵ = 3.8610438054 × 10³² C m⁻⁵ (CODATA 2018) |
| `e_bohr` | electric dipole moment | e a₀ = 8.4783536255 × 10⁻³⁰ C m = 2.5417464732 D (CODATA 2018) |
| `e_bohr2` | electric quadrupole moment | e a₀² = 4.4865515246 × 10⁻⁴⁰ C m² (CODATA 2018) |
| `debye_angstrom` | electric quadrupole moment | 1 D Å = 10⁻³¹ / c C m² ≈ 3.335641 × 10⁻⁴⁰ C m² |
| `debye_angstrom2` | electric octupole moment | 1 D Å² = 10⁻⁴¹ / c C m³ ≈ 3.335641 × 10⁻⁵⁰ C m³ |
| `e2_bohr2_per_hartree` | polarizability | e² a₀² / E_h = 1.6487772744 × 10⁻⁴¹ C² m² J⁻¹ (CODATA 2018) |
| `e3_bohr3_per_hartree2` | first hyperpolarizability | e³ a₀³ / E_h² = 3.2063613061 × 10⁻⁵³ C³ m³ J⁻² (CODATA 2018) |
| `c_per_m2` | surface charge density, piezoelectric stress coefficient | 1 C m⁻² |
| `states_per_ev` | density of states | 1 eV⁻¹, a count of states per eV |
| `angstrom4_per_amu` | Raman scattering activity | 1 Å⁴ u⁻¹ |
| `esu2_cm2_e-40` | rotatory strength | 10⁻⁴⁰ esu² cm² |
| `l_per_mol_cm` | molar absorption coefficient ε, its circular-dichroism difference Δε | 1 L mol⁻¹ cm⁻¹ = 0.1 m² mol⁻¹ |
| `angstrom2` | area | 1 Å² = 10⁻²⁰ m²; for example the surface area per bin of a σ-profile (§ 5.4) |
| `e2_bohr2_per_me` | magnetizability | the atomic unit e² a₀² / mₑ = 7.8910366008 × 10⁻²⁹ J T⁻² (CODATA 2018; 1 J T⁻² = 1 C² m² kg⁻¹, and the value is e² a₀² / mₑ evaluated with the exact e and the CODATA 2018 a₀ and mₑ); for a molar magnetic susceptibility in cgs units, N_A × 7.8910366008 × 10⁻²⁹ J T⁻² × μ₀ / (4π) gives ≈ 4.7521 × 10⁻⁶ cm³ mol⁻¹ per atomic unit |

**Compound names.** The names after `dimensionless` name compound units,
and their spelling follows the names before them: unit names are joined
with `_` for a product (`e_bohr`), the denominator follows a single `_per_`
(`kcal_per_mol`, `hartree_per_e_bohr` for hartree / (e · bohr)), a power
of 2 or more is a trailing digit (`a3`, `bohr3`, `e_per_bohr5`), and a lone
reciprocal ends in `-1` (`cm-1`, `angstrom-1`). `esu2_cm2_e-40` is the
one exception with a power-of-ten scale, and `e2_bohr2_per_me` the one that
names a constant, the electron mass mₑ (`me`), which is not itself a unit
name. The rule explains the names
and keeps later ones consistent. It is not a grammar: the vocabulary stays a
closed list, a consumer **MUST NOT** parse a name to derive a unit, and a
string that the rule would produce but the list does not hold, such as
`ev_per_angstrom2` or `hartree/bohr`, is not a unit name. The factors given
for these names are the SI values of the constants already in this table.

**Legacy spellings.** Archives written before this vocabulary carry three
other spellings in the `units` of a `{value, units}` object (`scf_energy`,
`fermi_energy`, § 3.2). They remain valid there, and only there, and are
**deprecated**: producers **SHOULD** write the unit name, and consumers
**MUST** read a legacy spelling as the unit name it stands for. The schema
lists them as `$defs/LegacyUnitName`.

| Legacy spelling | Unit name |
|---|---|
| `Eh` | `hartree` |
| `eV` | `ev` |
| `Hartree` | `hartree` |

#### Declared units

A payload can say which unit its values are in. The `units` object of the
volume grid (§ 5.2), of the trajectory, reaction-path and scan metadata
(§ 5.5), of the `kpath`, DOS `meta`, Fermi-surface `mesh`, `qpath` and phonon
`meta` payloads (§ 5.6), of the QTAIM payload (§ 5.7) and the `meta.units`
object of the `excited_states` payload (§ 5.12) maps a key to a unit name.
The key is the name of a field of the payload (for `excited_states`, of a
state), or the role of a binary member of the same section, such as `coords`
or `eigenvalues`. A
one-dimensional spectrum declares the units of its axes in `x_units` and
`y_units`, and the unit of its line width in `broadening.units` (§ 5.4). The
`axis` of a `volume.series` declares the unit of its `values` in `units`, a
single unit name (§ 5.2).

* Producers **MAY** declare units. A declaration is not a conversion: the
  values are stored in the declared unit.
* Consumers **MUST** honour a declared unit: they read the values in it, and
  convert from it when they need another.
* Where the table above fixes the unit of a field or member, a declaration
  only restates it, and a declared unit that contradicts it is an **error**:
  a grid `units.origin` other than `bohr`, a trajectory `units.coords`
  other than `angstrom`, or a trajectory `units.lattice` other than
  `angstrom` (a reaction path's is `bohr`). The payload definitions encode
  these fixed units, so
  a validator that runs the JSON Schema check reports the contradiction as
  `E_PAYLOAD_SCHEMA` (§ 6). The grid payload is shared by every `volume.*`
  kind, so the schema cannot fix `grid.units.data` per kind: a
  `volume.density` or `volume.transition_density` grid restates
  `e_per_bohr3`, a `volume.laplacian` grid `e_per_bohr5`, a
  `volume.potential` grid `hartree_per_e` and a `volume.rdg` grid
  `dimensionless`. Another unit name there contradicts the table, and a
  validator reports it as `E_UNIT_CONTRADICTED` (§ 6), with or without the
  JSON Schema check. A string that is not a unit name is `W_UNIT_UNKNOWN`
  only.
* Where a payload leaves the unit open (a spectrum's x axis, QTAIM
  positions, the scan axes), a declaration chooses it, within the quantity
  the field holds: a position takes a length.
* A declared unit is a unit name. So is the `units` of a `{value, units}`
  object, except that it may also be a legacy spelling. A validator reports
  any other string in these places as the warning `W_UNIT_UNKNOWN` (§ 6).
  The schema types these strings as well, so a validator that runs the JSON
  Schema check also reports `E_SCHEMA` or `E_PAYLOAD_SCHEMA` for an unknown
  unit, and the archive does not validate there.

The older unit-bearing keys (`unit` of a scan axis, `reaction_coordinate_unit`,
`energy_unit`, `coordinate_a_unit` and the like) stay free text in v1, because
archives already carry spellings outside the vocabulary, such as `"rad"`.
Producers **SHOULD** use unit names in them as well. When a scan's
`units.energies` and `energy_unit`, or a `units` entry and an axis `unit`,
are both present they **MUST** name the same unit.

#### Lattice conventions

QVF v1 carries the same physical object, a periodic cell, in three members
that follow **two conventions**, which differ in **layout and in unit**.
`structure.lattice_vectors` and `trajectory.lattice` use the *structure
convention* (rows, Å); `reaction.path.lattice` uses the *reaction-path
convention* (columns, bohr). Both conventions are normative and frozen for the
whole of v1; neither will change within it. This subsection is the one place
that states both, and the member descriptions in § 5.1 and § 5.5 refer to it.

| | `structure.lattice_vectors` | `trajectory.lattice` | `reaction.path.lattice` |
|---|---|---|---|
| Convention | structure | structure | reaction path |
| Where | JSON payload of a `structure` section (§ 5.1) | binary member `lattice` of a `trajectory` section (§ 5.5) | binary member `lattice` of a `reaction.path` section (§ 5.5) |
| Shape | `[3, 3]` | `[3, 3]` (fixed cell) or `[n_frames, 3, 3]` (one cell per frame) | `[3, 3]` (fixed cell) or `[n_frames, 3, 3]` (one cell per frame) |
| Layout | **rows**: row `i` is the lattice vector of axis `i`, paired with `pbc[i]` | **rows**: row `i` of each `[3, 3]` matrix is the lattice vector of axis `i`, paired with `metadata.pbc[i]` | **columns**: column `j` of each `[3, 3]` matrix is lattice vector `j` (a, b, c) |
| Unit | Ångström | Ångström | bohr |
| Storage | JSON numbers | float64, little-endian, C order (element `[i][j]` at offset `3i + j`) | float64, little-endian, C order (element `[i][j]` at offset `3i + j`) |
| Periodicity is signalled by | `pbc` | `metadata.pbc`, **REQUIRED** with the member | presence of the member |

A `[3, 3]` slice of `trajectory.lattice` is laid out and scaled exactly as
`structure.lattice_vectors`: the frame-0 cell of a trajectory equals the
`lattice_vectors` of its structure, element for element, with no conversion.
The two conventions differ deliberately: `reaction.path.lattice` predates the
structure-convention carriers and stays columns in bohr for the whole of v1,
and `trajectory.lattice`, added later, adopts the structure convention so that
new carriers converge on one layout.

Write `R` for a matrix in the structure convention (`structure.lattice_vectors`
or one `[3, 3]` slice of `trajectory.lattice`; Å, rows) and `L` for one
`[3, 3]` slice of `reaction.path.lattice` (bohr, columns), and
`f = 1.8897261246` bohr per Å (the reciprocal of 1 bohr = 0.529177210903 Å,
CODATA 2018, rounded to ten decimals). Then

```text
L[i][j] = f · R[j][i]        i.e.  L = f · Rᵀ     (structure → reaction.path)
R[i][j] = L[j][i] / f        i.e.  R = Lᵀ / f     (reaction.path → structure)
```

so the columns of `L` are the rows of `R` scaled by `f`. For a per-frame
`[n_frames, 3, 3]` member, apply the conversion to each frame's slice.

**Worked example.** A hexagonal cell with a = 2.46 Å and a 15.875 Å normal (the
2-D graphene slab of the conformance corpus). As `structure.lattice_vectors`
(Å, rows):

```jsonc
[[2.46, 0.0,    0.0   ],     // a
 [1.23, 2.1304, 0.0   ],     // b
 [0.0,  0.0,    15.875]]     // c
```

and as the equivalent `reaction.path.lattice` (bohr, columns, 4 decimals):

```text
[[ 4.6487,  2.3244,  0.0000 ],      column 0 = a = (4.6487, 0.0000,  0.0000)
 [ 0.0000,  4.0259,  0.0000 ],      column 1 = b = (2.3244, 4.0259,  0.0000)
 [ 0.0000,  0.0000, 29.9994 ]]      column 2 = c = (0.0000, 0.0000, 29.9994)
```

The second matrix is the transpose of the first times `f`: row `a` of the Å
matrix, `(2.46, 0, 0)`, becomes column 0 of the bohr matrix, `(4.6487, 0, 0)ᵀ`,
and row `b`, `(1.23, 2.1304, 0)`, becomes column 1, `(2.3244, 4.0259, 0)ᵀ`.
Reading the bohr matrix by rows would give a = (4.6487, 2.3244, 0) and
b = (0, 4.0259, 0), which is a different cell. For an axis-aligned cubic or
orthorhombic cell the matrix is diagonal and the transpose is invisible,
leaving only the unit factor, so a diagonal test case does not show that the
two conventions agree.

A consumer **MUST NOT** assume the convention of one member for another: it
**MUST** read `structure.lattice_vectors` and `trajectory.lattice` as rows in Å
and `reaction.path.lattice` as columns in bohr, and convert explicitly when it
combines a reaction path with either of the others (for example to overlay a
path on the cell of its structure). A producer that writes several **MUST**
write each in its own convention. A validator reads each member in its own
convention and never mixes them: it checks the shape of each lattice against
the frames of its own section (§ 6), and never compares one carrier with
another.

*Note (informative).* New carriers of a cell adopt the structure convention.
Unifying `reaction.path.lattice` with it is a v2 ledger item (V2-05).

---

## 5. Canonical section kinds

Every kind below is a `oneOf` branch in the schema. A section's `kind` selects
its required member set. The table lists each kind and its required members;
subsections give the payload shapes that matter for interoperability.

| Kind | Required members (roles) |
|---|---|
| `structure` | `structure` (JSON, `$defs/StructurePayload`); optional `bonds` (JSON); optional section fields for biomolecules and for the chemical identity of the species (§ 5.1) |
| `bonds` | `bonds` (JSON) |
| `bond_orders` | `bond_orders` (JSON) |
| `volume.density` / `.orbital` / `.spin` / `.elf` / `.generic` / `.potential` / `.rdg` / `.laplacian` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data` (3-D float32/64 binary) |
| `volume.vector` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data` (float32/64 [nx, ny, nz, 3], `$defs/Volume4DVectorBinary`) |
| `volume.complex` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data` (float32/64 [nx, ny, nz, 2], last axis [re, im], `$defs/Volume4DComplexBinary`) |
| `volume.series` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data` (float32/64 [n, nx, ny, nz]) + `axis` (JSON, `$defs/VolumeSeriesAxisPayload`) |
| `volume.difference` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data`; optional section fields `operand_a`, `operand_b`, `description`, and `decomposition_ref`, `decomposition_role`, `pair_index`, `pair_spin` (§ 5.16) |
| `volume.transition_density` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data`; optional section fields `excited_states_ref`, `state_index` |
| `wavefunction.gto` | `basis` (JSON, `$defs/BasisPayload`) + `mo_metadata` (JSON, `$defs/MoMetadataPayload`) + `mo_coefficients` **or** (`mo_coefficients_alpha` + `mo_coefficients_beta`) (float64 binary); optional `overlap` and `density_matrix` **or** (`density_matrix_alpha` + `density_matrix_beta`) (float64 [n_ao, n_ao], `$defs/WavefunctionAoMatrix`) |
| `wavefunction.bloch` (provisional) | `basis` (JSON, `$defs/BasisPayload`) + `kpoints` (JSON, `$defs/BlochKpointsPayload`) + `mo_metadata` (JSON, `$defs/BlochMoMetadataPayload`) + `mo_coefficients` (float64 [n_k, n_spin, n_mo, n_ao, 2]) + `energies` + `occupations` (float64 [n_k, n_spin, n_mo]) |
| `basis.ao` | `grid` (JSON, `$defs/VolumeGridPayload`) + `data`; section field `ao_metadata` |
| `atom_properties` | ≥1 of the scalar roles `mulliken_charge`, `loewdin_charge`, `hirshfeld_charge`, `iao_charge`, `spin_population`, `cm5_charge`, `chelpg_charge`, `resp_charge`, `esp_charge`, `nbo_charge`, `mbis_charge`, `bader_charge`, `ddec_charge`, `valence`, `bonded_valence`, `fukui_plus`, `fukui_minus`, `fukui_zero`, `dual_descriptor`, `atomic_energy_eh`, `atomic_volume_bohr3`, `nmr_shielding_iso_ppm` (float64 [n_atoms] binary, `$defs/AtomChargeBinary`) and the vector roles `magnetic_moment`, `force_eh_bohr` (float64 [n_atoms, 3] binary, `$defs/AtomVectorBinary`); optional `custom.<name>` roles (either shape), each described by the `meta` member (JSON, `$defs/AtomPropertiesMetaPayload`) |
| `trajectory` | `metadata` (JSON, `$defs/TrajectoryMetadataPayload`) + `coords` ([n_frames, n_atoms, 3]; float64, or float32 with `metadata.precision`); optional `lattice` (float64 [3, 3] or [n_frames, 3, 3], rows, Å), `velocities`, `gradient` (float64 [n_frames, n_atoms, 3]), `times`, `energies`, `cell_volumes`, `temperatures` (float64 [n_frames]) (§ 5.5) |
| `reaction.path` | `metadata` (JSON, `$defs/ReactionPathMetadataPayload`) + `coords`; optional `lattice` (periodic marker; columns, bohr), `velocities`, `gradient`, `times`, `energies` (as for `trajectory`), `frame_volumes` (4-D) + `volume_grid` (JSON, `$defs/VolumeGridPayload`) |
| `reaction.waypoints` | `waypoints` (JSON, `$defs/ReactionWaypointsPayload`); section field `trajectory_ref` (REQUIRED) |
| `reaction.scheme` | `scheme` (JSON, `$defs/ReactionSchemePayload`) (§ 5.14) |
| `scan.surface` | `metadata` (JSON, `$defs/ScanSurfaceMetadataPayload`) + `axis_a` + `axis_b` + `energies`; optional `geometries` |
| `vibrations` | `metadata` (JSON, `$defs/VibrationsMetadataPayload`) + `displacements` (float64 [n_modes, n_atoms, 3]); optional section field `hessian_ref` |
| `spectra.ir` / `.raman` / `.uvvis` / `.ecd` / `.vcd` / `.xas` / `.xes` / `.nmr` / `.epr` / `.mossbauer` / `.generic` | `spectrum` (JSON) |
| `bands` | `kpath` (JSON, `$defs/KpathPayload`) + `eigenvalues` (float64 [n_spin, n_k, n_bands]); optional `projections`, `occupations` |
| `dos.total` | `energies` + `dos` (binary); optional section fields (§ 5.6) |
| `dos.projected` | `energies` + `projections` (binary); optional section fields, including `channels` (§ 5.6) |
| `dos.coop` / `dos.cohp` | `energies` + `projections` + `integrated` + `meta` (JSON, `$defs/DosMetaPayload`) |
| `structure.symmetry` | `data` (JSON) |
| `scf_history` | `iterations` (JSON) |
| `citations` | `references` (binary BibTeX) |
| `run.record` | ≥1 of `input`, `log` (opaque UTF-8 binary); optional `files` (JSON, `$defs/RunRecordFilesPayload`) + `attachment.*` (opaque binary); section field `program` (REQUIRED); optional section fields `job_ref`, `run_status` (§ 5.8) |
| `job.spec` | `spec` (JSON, `$defs/JobSpecPayload`) |
| `fermi_surface` | `mesh` (JSON, `$defs/FermiMeshPayload`) + `energies` (4-D float32/64) |
| `phonon_bands` | `qpath` (JSON, `$defs/QpathPayload`) + `frequencies` (binary); optional `eigenvectors` (float64 [n_q, n_modes, n_atoms, 3] or [n_q, n_modes, n_atoms, 3, 2]) |
| `phonon_dos` | `meta` (JSON, `$defs/PhononMetaPayload`) + `frequencies` + `dos` (binary); optional `projected` (float64 [n_channels, n_points]) |
| `equation_of_state` | `volumes` + `energies` (binary) + `fit` (JSON, `$defs/EosFitPayload`) |
| `topology.qtaim` | `critical_points` (JSON) |
| `forces` | `gradient` (float64 [n_atoms, 3]); optional `stress` (float64 [3, 3]) + `meta` (JSON, `$defs/ForcesMetaPayload`) |
| `hessian` | `matrix` (float64 [3N, 3N]); optional `meta` (JSON, `$defs/HessianMetaPayload`) |
| `excited_states` | `states` (JSON, `$defs/ExcitedStatesPayload`); optional section field `wavefunction_ref` |
| `properties.electric` | `properties` (JSON, `$defs/ElectricPropertiesPayload`) |
| `properties.elastic` | `properties` (JSON, `$defs/ElasticPropertiesPayload`) |
| `properties.dielectric` | `properties` (JSON, `$defs/DielectricPropertiesPayload`) |
| `preview` | `thumbnail` (opaque binary, `image/png` or `image/jpeg`); optional `image` (opaque binary, `image/svg+xml`, `image/png` or `image/jpeg`); both with `media_type` (§ 5.15) |
| `energy_decomposition` | `decomposition` (JSON, `$defs/EnergyDecompositionPayload`); optional section field `wavefunction_ref` (§ 5.16) |
| `diffraction.powder` (provisional) | `pattern` (JSON, `$defs/DiffractionPowderPayload`) (§ 5.17) |
| `diffraction.reflections` (provisional) | `reflections` (JSON, `$defs/DiffractionReflectionsPayload`); the section field `structure_ref` is required (§ 5.17) |
| `pores.summary` (provisional) | `summary` (JSON, `$defs/PoresSummaryPayload`); the section field `structure_ref` is required (§ 5.18) |
| `pores.network` (provisional) | `network` (JSON, `$defs/PoresNetworkPayload`); the section field `structure_ref` is required (§ 5.18) |
| `pores.size_distribution` (provisional) | `distribution` (JSON, `$defs/PoresSizeDistributionPayload`); the section field `structure_ref` is required (§ 5.18) |
| `electrochemistry.series` (provisional) | `series` (JSON, `$defs/ElectrochemistrySeriesPayload`) (§ 5.19) |
| `electrochemistry.impedance` (provisional) | `impedance` (JSON, `$defs/ElectrochemistryImpedancePayload`) (§ 5.19) |
| `spectra.2d` (provisional) | `metadata` (JSON, `$defs/Spectrum2DPayload`) + `x` + `y` (float64 [n], eV) + `intensities` (float64 [n_x, n_y]); optional section field `component` (§ 5.4) |
| `properties.magnetic` (provisional) | `properties` (JSON, `$defs/MagneticPropertiesPayload`) (§ 5.13) |
| `surface.points` (provisional) | `points` (float64 [n_points, 3]) + `meta` (JSON, `$defs/SurfacePointsMetaPayload`); optional per-point members (§ 5.20); the section field `structure_ref` is required |
| `x_<vendor>.*` | any mix of valid JSON/binary members |

**Payload definitions.** A JSON member whose section kind and role have a
payload definition, the `$defs` entry of the JSON Schema named in the table
above and in the subsections below, **MUST** conform to it, and a validator
checks that it does (§ 6). A payload definition describes an archive member,
not manifest content, so nothing in the manifest refers to it. Each payload
table below names the strictness level of its definition:

* **strict** — the payload carries only the keys its table lists. Any other
  key is an error, except a key that begins with `x_`: a producer may use such
  keys for its own additions, and a consumer that does not understand one
  ignores it.
* **typed-open** — the keys its table lists are typed, and any other key is
  accepted; a consumer that does not understand one ignores it.

### 5.1 `structure` and `bonds`

`structure.json` — schema'd as `$defs/StructurePayload`:

```jsonc
{
  "atoms": [
    {"symbol": "O", "position": [0.0, 0.0, 0.1173], "atomic_number": 8},
    {"symbol": "H", "position": [0.0, 0.7572, -0.4692], "atomic_number": 1}
  ],
  "pbc": [false, false, false],
  "lattice_vectors": null
}
```

Each atom carries `symbol`, `position` (Cartesian Å, never fractional), and
`atomic_number`; producers may add further per-atom fields.

#### Periodicity

`pbc` is an array of three booleans and is the **normative** carrier of
periodicity: axis `i` is periodic **iff** `pbc[i]`. It is **REQUIRED** whenever
`lattice_vectors` is a non-null array. When absent the structure is a molecule,
exactly as if `[false, false, false]` had been written.

All eight patterns are legal. The periodic axes need **NOT** be the leading
ones: a slab whose surface normal lies along *y* is `[true, false, true]`, and a
producer **MUST NOT** be required to permute its lattice to satisfy a consumer.

`lattice_vectors` is a `[3,3]` array of **row** vectors in Å — row `i` is the
lattice vector of axis `i`, paired with `pbc[i]`. It is **REQUIRED** (non-null)
when any `pbc[i]` is true, and **SHOULD** be `null` or absent otherwise.
`trajectory.lattice` (§ 5.5) uses the same layout and unit; the other lattice
carrier in v1, `reaction.path.lattice`, uses a different layout and unit; see
*Lattice conventions* in § 4.3.

For every axis `i` where `pbc[i]` is false, **row `i` is non-physical
bookkeeping.** Producers keep the matrix full-rank `3×3` so that integral codes
and symmetry finders always see a 3-D lattice, but such a row spans no
periodicity and encodes no geometry. A consumer **MUST NOT** draw it as a cell
edge, replicate the structure along it, or read it as a vacuum extent. This is
not a hypothetical: a synthesized 30-bohr normal and a real 30-bohr vacuum gap
are numerically identical in `lattice_vectors`, so **`pbc` is the only signal
that tells them apart.** Any heuristic of the form *"is this row long and
orthogonal? then it is vacuum"* silently renders 2-D slabs inside empty boxes.

`dimensionality` (0–3) is **OPTIONAL** and **derived**, with the invariant

```text
dimensionality == the number of true entries in pbc
```

A producer that emits it **MUST** satisfy that invariant; a validator **MUST**
reject a payload that violates it. It is a convenience scalar and carries no
axis identity: a consumer **MUST** take per-axis periodicity from `pbc`, and
**MUST NOT** infer *which* axes are periodic from `dimensionality`.

`dimensionality` lives in the **payload**, alongside the `pbc` it is derived
from — not on the section object. An earlier revision of this section placed it
on the section object; a consumer **MUST NOT** read it from there. Archives that
carry it in the old position remain fully interpretable, because `pbc` is what a
consumer reads.

> **Note (informative).** Some producers — vibe-qc among them — order their
> lattice so the periodic axes come first, emitting `pbc` as `[true] * dim +
> [false] * (3 - dim)`. A consumer reading a pre-conformance archive that has
> `dimensionality` but no `pbc` may assume that ordering as a fallback. This is
> a legacy accommodation, not part of the contract, and it is unnecessary for
> any archive conforming to this section, where `pbc` is always present when it
> matters.

#### Connectivity

Explicit connectivity is a separate `bonds` section
(`{"pairs": [{"i": 0, "j": 1, "order": 1.0}, …]}`), or the optional `bonds`
member of the `structure` section itself. If neither is present, a viewer may
infer bonds from covalent radii. The payload, of a `bonds` section and of a
`structure` section's optional `bonds` member alike, is `$defs/BondsPayload`
(§ 5.7).

The atom indices of a `bonds` member of a `structure` section address that
structure's atoms. A standalone `bonds` section names its structure with the
generic section field `structure_ref` (§ 4.1):

* **Present:** the bonds belong to the `structure` section it names, and
  their indices address its atoms. A validator reports a `structure_ref` that
  does not name a `structure` section (`E_REF_UNRESOLVED`), and an atom index
  `i` or `j` that is not below the atom count of that structure
  (`E_MEMBER_MALFORMED`, § 6).
* **Absent:** the bonds belong to the archive's first structure (§ 4.1), in
  an archive with one structure that structure, as before this field was
  specified.

A producer that writes several `structure` sections **SHOULD** set
`structure_ref` on every standalone `bonds` section, or, simpler, write each
structure's bonds as that section's own `bonds` member.

```json
{"id": "bonds_product", "kind": "bonds", "structure_ref": "structure_product",
 "members": {"bonds": {"path": "bonds_product/connectivity.json", "format": "json",
                       "sha256": "…"}}}
```

#### Periodic bond images

In a periodic structure a bond often joins atom `i` to a copy of atom `j` in
a neighbouring cell, and in a small cell the same pair can bond through
several copies: each carbon of the two-atom graphene cell bonds to the other
through three. A pair says which copy with the optional integer triple
`image` (`$defs/LatticeImage`):

```text
the bond joins x_i  and  x_j + n1 a1 + n2 a2 + n3 a3,   image = [n1, n2, n3]
```

where `x` are the Cartesian `position`s and `a_k` is row `k` of
`lattice_vectors`. The same field is defined on the pairs of `bonds` and of
`bond_orders` (§ 5.7), and on a `structure` section's `bonds` member.

* **Absent and zero differ.** An absent `image` means unspecified: a reader
  may infer the copy, for example the minimum image, as before this field
  was defined. `[0, 0, 0]` means explicitly the same cell. A payload may mix
  the two.
* **Only along periodic axes.** `image` is valid only when the structure the
  bonds belong to has a periodic axis, and its component along every axis
  with `pbc[k]` false is 0.
* **Self-bonds.** `i == j` is a bond of an atom to its own copy, as in a
  one-atom simple cubic cell; it needs a nonzero `image`.
* **One bond, one record.** `(i, j, n)` and `(j, i, −n)` are the same bond,
  so a self-bond with `n` is the same as one with `−n`. The same `i, j` may
  appear more than once with different images, but no two pairs that carry
  an `image` may be the same bond. Writers **SHOULD** normalise to `i < j`,
  or for `i == j` to the image whose first nonzero component is positive.
* **Edits.** A writer that moves atoms across a cell boundary (wraps them)
  **MUST** update the images of their bonds, or drop them.

A validator checks the four rules for every pair that carries an `image`
(`E_MEMBER_MALFORMED`, § 6), with the structure the bonds belong to: the
`structure` section that holds the member, or the one a standalone section's
`structure_ref` names, else the archive's only structure. Pairs without an
`image` are not compared, so archives written before the field keep their
meaning and validity.

```json
{"pairs": [{"i": 0, "j": 1, "image": [0, 0, 0]},
           {"i": 0, "j": 1, "image": [-1, 0, 0]},
           {"i": 0, "j": 1, "image": [0, 1, 0]}]}
```

#### Biomolecule metadata

The `structure` **section object** (peer to `id`/`kind`/`members`, *not* inside
the payload) **MAY** carry optional biomolecule metadata for cartoon/ribbon
rendering. All four fields are **OPTIONAL** and independent; a `structure`
carrying none of them is a valid plain structure, and a consumer that does not
understand them **MUST** ignore them.

| Field | Type | Schema |
|---|---|---|
| `chains` | array of chain-id strings, in presentation order | — |
| `residues` | array of `{name, seq, chain, insertion_code?, atom_indices}` | `$defs/BiomoleculeResidue` |
| `secondary_structure` | array of `{type, chain, start_seq, end_seq, start_insertion_code?, end_insertion_code?, helix_class?, sheet_id?, strand?}`, `type` in `helix`/`sheet`/`coil`, ranges inclusive | `$defs/BiomoleculeSecondaryStructure` |
| `b_factors` | array of number, one per atom, parallel to the payload's `atoms` order | — |

`atom_indices` are **0-based** into the `structure` member payload's `atoms`
array. `residues` are listed in **chain order** — the order a ribbon is drawn
in — not sorted by `seq`: insertion codes and non-monotonic numbering are both
legal, and sorting would silently reorder them. `seq` is **not** a global key:
PDB residue numbers are four columns wide and wrap at 9999, so a solvated
system reuses them.

**Precedence.** Many consumers can derive residues, chains, and secondary
structure themselves — from the per-atom fields below, and from CA geometry.
Where a producer supplies these fields, a consumer **MUST** prefer the supplied
values over its own inference. A producer knows what geometry cannot reveal: an
α- from a π- from a 3-10 helix, a β-bridge from a sheet.

A payload's atoms **MAY** additionally carry the per-atom biomolecular fields
`atom_name` (PDB cols 13-16, e.g. `"CA"`), `residue_name` (cols 18-20),
`residue_seq` (cols 23-26), `chain_id` (col 22) and `b_factor` (cols 61-66).
Where both carriers are present, the per-atom `b_factor` **wins** over the
section-level `b_factors` array: it cannot desynchronize from its own atom. A
consumer **MUST** ignore a `b_factors` array whose length differs from the atom
count rather than applying a partial mapping.

#### Biomolecular atom identity

Four further **OPTIONAL** typed per-atom fields (`$defs/StructureAtom`) carry
the rest of a PDB/mmCIF atom-site identity. Absent means "not recorded": a
producer omits the PDB blank and the mmCIF `?` / `.` placeholders rather than
writing them.

| Field | Type | PDB / mmCIF source | Meaning |
|---|---|---|---|
| `insertion_code` | non-empty string, no whitespace | col 27 / `pdbx_PDB_ins_code` | Residue insertion code, `"A"` for residue 10A. |
| `alt_loc` | non-empty string, no whitespace | col 17 / `label_alt_id` | Alternate-location indicator of the atom. |
| `occupancy` | number, 0 to 1 | cols 55-60 / `occupancy` | Fractional site occupancy. Absent is not 1. |
| `hetero` | boolean | `HETATM` vs `ATOM` / `group_PDB` | `true` for a ligand, ion, water or modified residue. |

A `residues` entry **MAY** likewise carry `insertion_code`, with the same
meaning; where its atoms carry the per-atom field they **MUST** agree with it.

- **Residue.** Within one `structure` payload a residue is identified by
  (`chain_id`, `residue_seq`, `insertion_code`), an absent insertion code being
  its own value. Residues 10 and 10A of chain A are two residues: a consumer
  that groups atoms into residues **MUST NOT** merge them, and a `residues`
  array lists them as two entries. Residue names are not part of the key, so a
  microheterogeneous site (two residue names under alternate locations) is one
  residue.
- **Conformer.** Atoms of one residue that share `atom_name` and differ in
  `alt_loc` are alternate positions of one site. Each is its own entry of
  `atoms`, in source order, with its own `occupancy`. An atom without `alt_loc`
  belongs to every conformer; conformer *X* is those atoms plus the atoms whose
  `alt_loc` is *X*. Neither `occupancy` nor `alt_loc` filters atoms: a consumer
  **MUST NOT** drop or select alternate locations by them unless its user asks,
  and a selection is a view, not a rewrite of the payload.
- **Model.** One `structure` payload is one model. A multi-model PDB or mmCIF
  ensemble with differing atoms is several `structure` sections; with
  identical ordered atoms it **MAY** be a `trajectory`, whose frames describe
  the same ordered atoms (§ 5.5). Alternate locations are atoms, so every frame
  carries all of them; a coordinate ensemble never pairs frames with different
  conformer selections or atom orders.

A consumer that does not understand these fields **MUST** ignore them, and an
archive without them is read exactly as before: every atom then belongs to the
single conformer, and residues are keyed by (`chain_id`, `residue_seq`) alone.

These fields were added under **v1**: an optional member is the additive case
and does not bump `qvf_version` (see `GOVERNANCE.md`).

#### Crystallographic atom sites

Three further **OPTIONAL** typed per-atom fields (`$defs/StructureAtom`)
carry what a crystal-structure refinement records about an atom site beyond
its position and `occupancy`: its displacement parameters and its disorder
grouping. They follow the CIF core dictionary (version 3.4.0, with the
attribute templates of `templ_attr.cif` 2.0.1); the dictionary names are given
beside each field. Absent means "not recorded", and a producer omits the CIF
`.` and `?` placeholders rather than writing them.

| Field | Type | CIF core source | Meaning |
|---|---|---|---|
| `adp` | object (`$defs/AtomDisplacement`) | `_atom_site.ADP_type`, `_atom_site.U_iso_or_equiv` / `B_iso_or_equiv`, `_atom_site_aniso.U_11` … `U_23` / `B_11` … `B_23` | Atomic displacement parameters, Å². |
| `disorder_assembly` | non-empty string, no whitespace | `_atom_site.disorder_assembly` | The disorder assembly the atom belongs to, `"A"`. |
| `disorder_group` | non-empty string, no whitespace | `_atom_site.disorder_group` | The disorder group the atom belongs to, as recorded: `"1"`, `"2"`, `"-1"`. |

##### Displacement parameters

`adp` has the members:

| Member | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `type` | `"Uiso"`, `"Uani"`, `"Biso"` or `"Bani"` | yes | Kind of parameter, `_atom_site.ADP_type`: isotropic or anisotropic, U or B. | — |
| `iso` | number > 0 | for `Uiso`, `Biso` | U_iso or B_iso; for `Uani` / `Bani`, the equivalent isotropic value U(equiv) or B(equiv) as recorded (`_atom_site.U_iso_or_equiv`). | Å² |
| `aniso` | number[6] | for `Uani`, `Bani` | The unique components of the symmetric tensor in the CIF order [11, 22, 33, 12, 13, 23], in the frame `frame` names; absent for an isotropic type. | Å² |
| `frame` | `"crystal"` or `"cartesian"` | for `Uani`, `Bani` | Frame of `aniso`; absent for an isotropic type. | — |

All values are in Å², and B = 8π²U for each component (`templ_attr.cif`,
`aniso_Bij`). The CIF types `Uovl`, `Umpe` and `Bovl` are not carried. A
producer converts `betaani` components to U^ij = β^ij / (2π² a\*_i a\*_j)
and writes `Uani` (`templ_attr.cif`, `aniso_Uij`).

* **`crystal` frame.** The CIF convention of `_atom_site_aniso.U_ij`: the
  components U^ij that appear in the structure-factor term

  ```text
  T = exp( -2π² Σ_ij U^ij h_i h_j a*_i a*_j )
  ```

  with h the Miller indices and a\*_i the reciprocal-cell lengths of the
  structure's `lattice_vectors` (`templ_attr.cif`, `aniso_Uij`; Trueblood
  et al., *Acta Cryst.* A52, 770 (1996), doi:10.1107/S0108767396005697). It
  needs a structure periodic along all three axes. The Cartesian tensor is

  ```text
  U_cart = A N U N Aᵀ,   A = [a_1 a_2 a_3] (lattice vectors as columns),
                          N = diag(a*_1, a*_2, a*_3)
  ```

  (Grosse-Kunstleve & Adams, *J. Appl. Cryst.* 35, 477 (2002),
  doi:10.1107/S0021889802008580). Because the tensor is tied to
  the crystal axes, a writer that changes the cell keeps its meaning, and one
  that only rotates the Cartesian frame need not touch it.
* **`cartesian` frame.** U_cart itself, on the Cartesian axes of the atoms'
  `position`. A writer that rotates the structure by Q **MUST** write
  Q U_cart Qᵀ, or drop `adp`.
* **Positive definite.** The 3 × 3 tensor built from `aniso` **MUST** be
  positive definite: an ellipsoid with a non-positive axis is no displacement.
  Definiteness does not depend on the frame, since U_cart is congruent to U.
* **Symmetry copies.** The atoms of one orbit carry the tensor of their own
  orientation. A producer that generates atom k from a site by the operation
  (R, t) (the *Site map* of § 5.7) writes, in the `crystal` frame,
  N⁻¹ R N U N Rᵀ N⁻¹, and in the `cartesian` frame
  (A R A⁻¹) U_cart (A R A⁻¹)ᵀ.
* **`b_factor`.** An atom with `adp` **MAY** also carry `b_factor` for
  consumers that read only that field; it is then B_iso, or 8π² U(equiv) of
  an anisotropic atom, and not a confidence score. `adp` is authoritative.

A validator checks the member rules with the schema and the frame and
definiteness rules beside it (`E_MEMBER_MALFORMED`, § 6).

##### Disorder assemblies and groups

The CIF core dictionary defines a disorder *assembly* as a cluster of atoms
with long-range disorder but local order, and a disorder *group* as the sites
of an assembly that are occupied simultaneously; sites of different groups of
one assembly are not (`_atom_site.disorder_assembly`,
`_atom_site.disorder_group`). A group may describe a positional alternative
(the two orientations of a methyl group) or a compositional one (Mg and Mn
sharing a site, each in its own group). A minus prefix, as in `"-1"`, marks
sites disordered about a special position: the group overlaps its own
symmetry copies.

* An atom without `disorder_group` is not disordered and belongs to every
  model.
* `disorder_assembly` requires `disorder_group`. Atoms with a group but no
  assembly belong to the structure's one unnamed assembly, as in a CIF that
  needs no assembly codes because it has a single disordered cluster.
* A **model** of the structure picks one group from every assembly: it is the
  atoms without a group plus, for each assembly, the atoms of the picked group.
  Different assemblies are independent of each other.
* The codes are kept as recorded, as strings; they are compared as strings
  within one structure, and `"-1"` and `"1"` are different groups.
* Like `occupancy` and `alt_loc`, neither field filters atoms: a consumer
  **MUST NOT** drop or select atoms by group unless its user asks, and a
  chosen model is written as a new structure, not as a rewrite of the source.
  An ordering that places alternatives in a supercell is a choice of model,
  not the deposited structure.

`alt_loc` remains the PDB/mmCIF conformer indicator (*Biomolecular atom
identity*); a small-molecule or inorganic CIF writes its disorder as
`disorder_assembly` and `disorder_group`, and a producer **MAY** write both
when it converts between the two conventions.

```json
{"symbol": "C", "atomic_number": 6, "position": [1.204, 3.311, 0.872],
 "atom_name": "C7A", "occupancy": 0.62,
 "disorder_assembly": "A", "disorder_group": "1",
 "adp": {"type": "Uani", "frame": "crystal", "iso": 0.0412,
         "aniso": [0.0381, 0.0455, 0.0402, 0.0023, 0.0081, -0.0017]}}
```

A consumer that does not understand these fields **MUST** ignore them; an
archive without them is read exactly as before. They were added under **v1**:
an optional member is the additive case and does not bump `qvf_version` (see
`GOVERNANCE.md`).

#### Secondary-structure ranges

A `secondary_structure` entry is one inclusive range of residues on one chain.
Its ends are residues by the key above: (`chain`, `start_seq`,
`start_insertion_code`) and (`chain`, `end_seq`, `end_insertion_code`), an
absent insertion code being its own value. So a helix from residue 10A to 20
starts at the residue with insertion code `A`, not at residue 10. The range
covers the residues of `chain` from its first to its last residue in chain
order (the order of `residues`, or of the payload's atoms), which need not be
numerically monotonic. Five further **OPTIONAL** typed fields carry what PDB
`HELIX` and `SHEET` records state:

| Field | Type | PDB source | Meaning |
|---|---|---|---|
| `start_insertion_code` | non-empty string, no whitespace | HELIX col 26, SHEET col 27 | Insertion code of the first residue. |
| `end_insertion_code` | non-empty string, no whitespace | HELIX and SHEET col 38 | Insertion code of the last residue. |
| `helix_class` | integer 1-10 | HELIX cols 39-40 | Helix class: 1 right-handed α, 2 right-handed ω, 3 right-handed π, 4 right-handed γ, 5 right-handed 3₁₀, 6 left-handed α, 7 left-handed ω, 8 left-handed γ, 9 2₇ ribbon/helix, 10 polyproline. |
| `sheet_id` | non-empty string, no whitespace | SHEET cols 12-14 | The sheet this strand belongs to; strands with equal `sheet_id` form one sheet. |
| `strand` | integer ≥ 1 | SHEET cols 8-10 | Strand number within its sheet. |

`helix_class` is valid only on a `helix` range, and `sheet_id` and `strand`
only on a `sheet` range; the schema rejects them elsewhere. Absent means not
recorded. A range **MAY** name an end that the structure does not contain,
such as a disordered residue absent from the coordinates; a consumer resolves
ranges against the residues it has and ignores what it cannot place, without
rejecting the archive. A consumer that does not understand the five fields
**MUST** ignore them: the range then reads by `chain`, `start_seq` and
`end_seq` as before. They were added under **v1**, the additive case.

#### Chemical identity

The `structure` **section object** **MAY** also say which chemical species the
structure is: its net charge and spin multiplicity, a name, and line notations.
Like the biomolecule metadata they are peers of `id` and `members`, so a
consumer reads them from the manifest without opening a member, and a program
that lists the molecules of an archive, or searches archives for one, needs
nothing else. All are **OPTIONAL** and independent.

| Field | Type | Meaning |
|---|---|---|
| `charge` | integer | Net charge of the species, in units of the elementary charge. |
| `multiplicity` | integer ≥ 1 | Spin multiplicity 2S+1 of the species. |
| `name` | string, non-empty | Name of the species, e.g. `"ethanol"` or `"Grubbs II"`. |
| `smiles` | string, no whitespace | SMILES of the species. |
| `inchi` | string beginning `InChI=` | InChI of the species, standard (`InChI=1S/…`) or not. |
| `inchikey` | string, `AAAAAAAAAAAAAA-BBBBBBBBBB-C` | InChIKey of the species: 14 and 10 uppercase letters and one more, joined by hyphens. |

The generic section field `label` (§ 4.1) is the short label a scheme or a
viewer shows for the species, such as its compound number (`"1"`, `"3a"`);
`name` is its chemical name.

The fields describe the species whose atoms the `structure` payload holds:
all of them, hydrogens included, with the stated charge, except ghost atoms
(*Ghost atoms*, below), which are no part of the species. The line notations
name the species as a whole and imply no atom order, so a consumer
**MUST NOT** map a SMILES atom to a payload atom by position. A producer
writes only identifiers that it derived from these atoms or knows to describe
them; when it writes several they name the same species. The validators
cannot compare a SMILES or an InChI with the atoms and do not try.

A field that is absent states nothing: in particular a structure without
`charge` is not declared neutral. A consumer that needs the charge or the
multiplicity of such a structure takes it from `provenance` (§ 3.2) when the
archive has exactly one `structure` section, and otherwise from its own
default. The charge and multiplicity of a *calculation* are those of its
`job.spec` (§ 5.9), which is authoritative for the job and may differ on
purpose, for a vertical ionization for example.

Two rules relate the fields to the rest of the archive, and a validator checks
both (§ 6):

* **Electron count.** When `charge` is present the species has
  N = Σ Z − `charge` electrons, Σ Z being the sum of the `atomic_number`
  values of the payload's atoms that are not ghosts: N **MUST NOT** be negative, and when `multiplicity`
  is present too, the unpaired electrons, `multiplicity` − 1, **MUST NOT**
  exceed N and **MUST** have the parity of N. A violation is
  `E_CHARGE_MULTIPLICITY`.
* **Agreement with `provenance`.** In an archive with exactly one `structure`
  section, its `charge` and `multiplicity` **MUST** equal `provenance.charge`
  and `provenance.multiplicity` where both are present: there they state the
  same thing twice. A disagreement is `E_ROOT_INCONSISTENT`.

A methane molecule labelled as compound 2 of a scheme:

```json
{
  "id": "structure_methane", "kind": "structure", "label": "2",
  "name": "methane", "charge": 0, "multiplicity": 1,
  "smiles": "C", "inchi": "InChI=1S/CH4/h1H4",
  "inchikey": "VNWKTOKETHGBQD-UHFFFAOYSA-N",
  "members": {"structure": {"path": "structure_methane/structure.json",
                            "format": "json", "sha256": "…"}}
}
```

These fields were added under **v1**, like the biomolecule metadata. An
archive that holds several molecules, such as the species of a reaction
scheme (§ 5.14), gives each its own `structure` section and identity, and
every reader then knows which molecule is which and what its charge and spin
are.

#### Ghost atoms

A **ghost atom** is a centre that carries the basis functions of an element
at a position, but no nuclear charge and no electrons. Programs place ghost
atoms for counterpoise (BSSE) corrections and for fragment calculations in a
supersystem basis: ORCA writes them as `N:` (or `N:(2)` with a fragment
number) and `orca_2json` as a per-geometry `ghostAtoms` array (the atomic
number of a ghost, 0 for a real atom); Gaussian writes `Bq` or `-Bq`, Psi4
`@He` or `Gh(He)`, Q-Chem `@`.

The **OPTIONAL** typed per-atom field `ghost` (`$defs/StructureAtom`)
marks one:

| Field | Type | Meaning |
|---|---|---|
| `ghost` | boolean | True for a ghost atom. Absent or false: a real atom. |

A ghost atom:

* **keeps its element.** `symbol` and `atomic_number` are those of the
  element whose basis functions sit on it, because they select its basis
  (and a `wavefunction.gto` basis names its centre by atom index, § 5.3). A
  producer writes the element's `atomic_number`, not the nuclear charge 0
  that some programs print for a ghost (ORCA's ZA);
* **contributes no nuclear charge and no electrons.** It is excluded from Σ Z
  of the electron-count rule (*Chemical identity*, above), from the nuclear
  repulsion, and from the chemical formula and the chemical identity of the
  structure: `charge`, `multiplicity`, `name`, `smiles`, `inchi` and
  `inchikey` describe the real atoms only;
* **is not bonded by inference.** A consumer that infers bonds
  (*Connectivity*) infers none to or from a ghost. Explicit `bonds` pairs
  that name a ghost are the producer's statement and stay valid, so that a
  ghost molecule can be drawn as one;
* **stays an atom of the structure** for every index: bonds, regions,
  `atom_properties`, the rows of `forces` and `hessian`, the centres of a
  basis, and the atoms of a trajectory whose section names this structure
  with `structure_ref`. A producer **MUST NOT** drop a ghost to hide it,
  because that moves the basis centres the wavefunction refers to.

A consumer draws ghost atoms distinctly from real atoms or hides them; it
does not draw them as real atoms. A consumer that does not understand the
field reads a real atom, as before the field existed, and a structure
without ghosts is read exactly as before. The ghosts of a counterpoise
fragment calculation and the fragment's `basis: supersystem` in an
`energy_decomposition` (§ 5.16) describe the same calculation; a fragment
numbering such as ORCA's `:(2)` is a `fragment` region (*Named atom regions*,
below), not a property of the ghost.

```json
{"atoms": [
  {"symbol": "O", "atomic_number": 8, "position": [0.000, 0.000, 0.117]},
  {"symbol": "H", "atomic_number": 1, "position": [0.000, 0.757, -0.469]},
  {"symbol": "H", "atomic_number": 1, "position": [0.000, -0.757, -0.469]},
  {"symbol": "O", "atomic_number": 8, "position": [0.000, 0.000, 2.900], "ghost": true},
  {"symbol": "H", "atomic_number": 1, "position": [0.000, 0.000, 3.870], "ghost": true}
]}
```

This water molecule computed in the basis of a water–hydroxyl complex has
ten electrons whatever its ghosts: with `charge` 0 its `multiplicity` is 1,
although the atomic numbers of all five atoms sum to 19.

`ghost` is a per-atom field rather than an index list or a parallel array of
the payload, for the reason given for `b_factor`: it cannot fall out of step
with its atom when a writer reorders, adds or removes atoms, it needs no
length or index rule, and it sits beside the other per-atom properties. It
was added under **v1**, the additive case, and is **provisional**: accepted
by the maintainer on 2026-12-10 (`GOVERNANCE.md`), it may still be revised
additively.

#### Named atom regions

The **OPTIONAL** payload key `regions` (`$defs/StructurePayload`) names sets
of the structure's atoms and says what each is: the layers of a QM/MM or
ONIOM model, the atoms an optimization moved, the atoms at a cut bond, a
fragment as a program numbers it, or the parts of an interface model. Each
row is a `$defs/StructureRegion` (strict; keys beginning `x_` are allowed):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `name` | string, non-empty | **yes** | Name of the region, unique within the structure. Other data name the region by it, and a consumer matches the regions of two structures by it. |
| `role` | string | **yes** | What the region is (below), or an `x_` name. |
| `atoms` | integer[] | **yes** | 0-based indices into `atoms` of the same payload, at least one, unique. Their order carries no meaning. |
| `label` | string, non-empty | no | Display label. |
| `charge` | integer | no | Net charge of the region as its calculation used it, in units of e. |
| `multiplicity` | integer ≥ 1 | no | Spin multiplicity 2S + 1 of the region as its calculation used it. |
| `boundary_bonds` | `integer[2][]` | no, `link` only | The cut bonds of a structure that does not hold the link atoms (below). |

| Role | The region's atoms |
|---|---|
| `qm` | treated by the quantum method; in a multilayer model, the highest layer (ONIOM high layer). |
| `qm2` | treated by a second, lower quantum method (ONIOM medium layer, ORCA QM2). |
| `mm` | treated by molecular mechanics (ONIOM low layer). |
| `active` | whose positions an optimization or a dynamics run changed. |
| `link` | at a cut bond between layers (below). |
| `fragment` | a fragment as the producer numbers it, e.g. ORCA `N:(2)` or `%geom Fragments`. |
| `interface`, `site`, `adsorbate`, `lead` | the interface, an adsorption or active site, an adsorbate, an electrode lead of an interface or transport model. |
| `other` | another set; `label` says which. |

Regions **MAY** overlap: an atom can be in a `qm` and an `active` region.
The layers can not: no atom is in regions of two of the roles `qm`, `qm2`
and `mm`. Several regions may have one role, for example two `fragment`
regions; the layer rule then holds across all of them. An atom in no layer
region is not assigned to a layer.

**Link atoms.** A QM/MM program cuts the bonds that cross from a quantum
layer to a lower layer and caps the quantum side with link atoms (usually
hydrogen) that exist only in the quantum calculation. They are described in
the structure that holds them:

* In a structure that **holds** the link atoms, such as the QM subsystem
  that ORCA writes as `<base>_QM.xyz`, a `link` region lists the link atoms
  themselves. They are real atoms of that structure. Its `boundary_bonds` is
  absent.
* In a structure that **does not hold** them, the whole system, a `link`
  region lists the atoms of the lower layer that the link atoms replace, and
  `boundary_bonds` lists the cut bonds as pairs `[i, j]` of this structure's
  atoms: `i` on the quantum side (an atom of a `qm` or `qm2` region) and `j`
  one of the region's `atoms`. Every atom of such a region is the `j` of a
  pair. A pair is a bond of the whole system that the calculation cuts, not
  a bond to a link atom.

A whole system whose link-atom positions are needed is written with the QM
subsystem as a second `structure` section: this revision does not store
link-atom positions in the whole system.

**Relation to other data.**

* *`constraints.frozen_atoms`* (§ 3.3) says which atoms an optimization held
  fixed; an `active` region says which it moved. In ORCA QM/MM the two are
  complements. Both may be present. An atom in both is contradictory, and a
  validator reports it as the warning `W_REGION_ACTIVE_FROZEN` (§ 6), only
  where the reference is unambiguous: in an archive with exactly one
  `structure` section, since root blocks name no structure (§ 4.1).
* *`energy_decomposition` fragments* (§ 5.16) carry what an analysis needs
  (charge, multiplicity, basis, spin flip); a region names an atom set of a
  structure. A fragment **MAY** name a region with `region`; its `atoms`
  then equal the region's.
* *Ghost atoms* are a per-atom property (`ghost`, above), not a region. A
  region may contain ghosts, such as a `fragment` region of a counterpoise
  calculation.
* *A trajectory or an edited structure.* A trajectory whose section names a
  structure with `structure_ref` has that structure's atoms in every frame,
  and so its regions. A writer that changes the atoms of a structure (their
  number or order) rewrites `regions` or drops them, as for the site map of
  `structure.symmetry` (§ 5.7).

`charge` and `multiplicity` of a region are informational: a validator does
not compare them with the region's atoms, because the calculation of a
quantum region usually includes link atoms that the whole system does not
hold.

A validator checks (§ 6), with `E_MEMBER_MALFORMED`, that every index of
`atoms` and of `boundary_bonds` is an atom of the payload, that names are
unique, that no atom is in two layers, that a pair joins two different
atoms and that its `j` is an atom of its region; and, as the warning
`W_REGION_LINK_BOUNDARY`, a pair whose `i` is in no `qm` or `qm2` region.
The schema restricts `boundary_bonds` to a `link` region.

A QM/MM water dimer, the first molecule quantum, everything active except
one hydrogen, and an ORCA fragment numbering:

```json
"regions": [
  {"name": "QM", "role": "qm", "atoms": [0, 1, 2], "charge": 0, "multiplicity": 1},
  {"name": "MM", "role": "mm", "atoms": [3, 4, 5]},
  {"name": "active", "role": "active", "atoms": [0, 1, 2, 3, 4]},
  {"name": "fragment 1", "role": "fragment", "atoms": [0, 1, 2]},
  {"name": "fragment 2", "role": "fragment", "atoms": [3, 4, 5]}
]
```

A protein QM/MM model whose quantum side ends at a Cα–Cβ bond adds, in the
whole system,

```json
{"name": "link", "role": "link", "atoms": [118], "boundary_bonds": [[121, 118]]}
```

and, in the QM subsystem written beside it, a `link` region with the
index of the capping hydrogen there.

`regions` was added under **v1**, the additive case, and is
**provisional**, like `ghost`: accepted by the maintainer on 2026-12-10
(`GOVERNANCE.md`), it may still be revised additively. A consumer that does
not understand it ignores it.

### 5.2 `volume.*`

A volume section samples a field on a regular grid. Every volume kind has a
JSON `grid` member (the payload below) and a binary `data` member, float32 by
default and float64 by opt-in. The kind fixes what `data` holds and its shape;
the grid always describes the three **spatial** axes of `data`.

| Kind | `data` shape | Holds | Unit of `data` |
|---|---|---|---|
| `volume.density` | `[nx, ny, nz]` | electron density | e / bohr³ |
| `volume.orbital` | `[nx, ny, nz]` | orbital amplitude | bohr^(−3/2) |
| `volume.spin` | `[nx, ny, nz]` | spin density | — |
| `volume.elf` | `[nx, ny, nz]` | electron localization function | — |
| `volume.difference` | `[nx, ny, nz]` | difference of two fields (below) | that of the operands |
| `volume.potential` | `[nx, ny, nz]` | electrostatic potential | hartree / e |
| `volume.rdg` | `[nx, ny, nz]` | reduced density gradient | dimensionless |
| `volume.generic` | `[nx, ny, nz]` | any other scalar field, named by the section `label` | — |
| `volume.laplacian` | `[nx, ny, nz]` | Laplacian of the electron density, ∇²ρ | e / bohr⁵ |
| `volume.vector` | `[nx, ny, nz, 3]` | a Cartesian vector field (below) | — |
| `volume.complex` | `[nx, ny, nz, 2]` | a complex scalar field (below) | — |
| `volume.series` | `[n, nx, ny, nz]` | `n` scalar fields on one grid, with an `axis` member (below) | — |

The units are those of § 4.3. A dash means that § 4.3 fixes none: the unit is
that of the field, and a producer declares it as `grid.units.data` when the
vocabulary of § 4.3 names it.

The grid `shape` is the `[nx, ny, nz]` of this table: the shape of a 3-D
`data` member, the leading three extents of a `volume.vector` or
`volume.complex` member, and the trailing three of a `volume.series` member.

#### The grid payload

```jsonc
// the CHGCAR-style grid of the conformance archive volume_periodic.qvf
// (a hexagonal cell; voxel vectors shown to 4 decimals)
{
  "origin": [0.0, 0.0, 0.0],
  "voxel_vectors": [[0.7748, 0.0, 0.0], [-0.3874, 0.6710, 0.0], [0.0, 0.0, 0.7913]],
  "shape": [6, 6, 8],
  "periodic": [true, true, true],
  "includes_endpoint": false,
  "structure_ref": "structure"
}
```

The grid payload is schema'd as `$defs/VolumeGridPayload` (strict). The same
definition governs the `grid` member of `basis.ao` (§ 5.7) and the
`volume_grid` member of `reaction.path` (§ 5.5).

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `origin` | 3 numbers | **yes** | Cartesian position of grid point `(0, 0, 0)`. | bohr |
| `voxel_vectors` | 3 × 3 numbers | **yes** | The step vectors `v_0`, `v_1`, `v_2`: row `a` is the displacement between neighbouring points along data axis `a`. Non-orthogonal grids use non-zero off-diagonal components. | bohr per step |
| `shape` | 3 integers ≥ 1 | **yes** | Number of points `[nx, ny, nz]` along the three spatial data axes; **MUST** equal the spatial extents of the `data` member (table above; for `volume_grid`, the trailing three dimensions of `frame_volumes`). | — |
| `units` | object | no | Declared units (§ 4.3, *Declared units*), keyed by a field of this payload or a member role of the section; `data` declares the unit of the values. `origin` and `voxel_vectors` are `bohr` when declared. | — |
| `periodic` | 3 booleans | no | `periodic[a]` true: the field repeats with lattice vector `a` of the grid's structure along data axis `a`. Absent means `[false, false, false]`, a finite box. | — |
| `includes_endpoint` | boolean | no | Whether the points along a periodic axis include the endpoint of the period (below). Absent means `true`. It has no effect on an axis that is not periodic. | — |
| `structure_ref` | string | no | `id` of the `structure` section whose cell the grid samples. The section-level `structure_ref` (§ 4.1) takes precedence when both are present. | — |

**Point positions.** For data index `(i, j, k)`, with `0 ≤ i < shape[0]`,
`0 ≤ j < shape[1]` and `0 ≤ k < shape[2]`, the point position is

```text
r(i, j, k) = origin + i·v_0 + j·v_1 + k·v_2
```

This is **point-centred** data: the grid has exactly `shape` points, at these
positions, whatever the other fields say. For the 4-D kinds the extra axis is
not a spatial axis: the point of `data[i][j][k][c]` (vector, complex) and of
`data[s][i][j][k]` (series) is `r(i, j, k)`.

**Periodic grids.** The grid's structure is the `structure` section the
section-level `structure_ref` names, else the one the grid's `structure_ref`
names; when neither is given, it is the archive's `structure` section if the
archive has exactly one. Along an axis `a` with `periodic[a]` true, the field
is periodic with the lattice vector `L_a` of that structure, which is row `a`
of its `lattice_vectors` converted to bohr (`L_a = f · R[a]`, § 4.3, *Lattice
conventions*), and the grid samples exactly one period. `includes_endpoint`
says how:

* `includes_endpoint: true` (the default; the convention of cube files): the
  points span the closed period. The last plane is the image of the first,
  so `shape[a] − 1` steps span one period:
  `v_a · (shape[a] − 1) = L_a`, and plane `shape[a] − 1` repeats plane `0`.
  The grid holds `shape[a] − 1` distinct planes per period.
* `includes_endpoint: false` (the convention of VASP CHGCAR files): the points
  span the period exclusive of its endpoint, so `shape[a]` steps span one
  period: `v_a · shape[a] = L_a`. Index `shape[a]` would be plane `0` of the
  next cell; every plane is distinct.

A consumer that tiles a periodic grid along axis `a` (replicates it to draw a
supercell), or that wraps an index or interpolates across the cell boundary,
**MUST** drop the duplicated plane when `includes_endpoint` is true: the period
in index space is `shape[a] − 1`, and plane `shape[a] − 1` is not repeated
before plane `0` of the next cell. When `includes_endpoint` is false the period
is `shape[a]` and no plane is dropped. A producer **MUST** write the
`includes_endpoint` value that matches its points, and **SHOULD** write
`structure_ref` when the archive has more than one structure.

*Worked example.* One axis of a cell with `L = 4.0` bohr, sampled by four
points in each convention:

```text
includes_endpoint: false  (CHGCAR style)   v = L / 4 = 1.0 bohr
  index         0      1      2      3   | 4 = index 0 of the next cell
  position     0.0    1.0    2.0    3.0  | 4.0
  distinct planes per period: 4
  tiled:       f0 f1 f2 f3 | f0 f1 f2 f3 | f0 …

includes_endpoint: true   (cube style)     v = L / 3 = 1.3333 bohr
  index         0       1       2       3
  position     0.0   1.3333  2.6667   4.0     index 3 is index 0 shifted by L
  distinct planes per period: 3
  tiled:       f0 f1 f2 | f0 f1 f2 | f0 …     plane 3 dropped
```

A consumer that tiles the cube-style grid without dropping plane 3 draws
`f0 f1 f2 f3 f0 …` with `f3 = f0`: a doubled plane at every cell boundary,
and a period of four steps where the cell has three, so the field drifts by
one step per cell. A consumer that drops the last plane of the CHGCAR-style
grid loses a quarter of the period. Producers of both conventions exist, and
the numbers alone do not say which one an archive holds; `includes_endpoint`
does. The conformance archive `volume_periodic.qvf` holds one periodic
density in both conventions.

A validator checks, for every grid payload whose `periodic[a]` is true and
whose structure resolves, that the structure's `pbc[a]` is true and that
`v_a · (shape[a] − 1)` (when `includes_endpoint` is true) or `v_a · shape[a]`
(when it is false) equals `L_a` within a relative tolerance of 10⁻⁶,
`|span − L_a| ≤ 10⁻⁶ |L_a|`, comparing the vectors component by component
rather than their lengths (§ 6). An axis that `periodic` does not mark is not
checked, so a grid may sample a box that is finite along an axis the structure
is periodic in, such as the vacuum direction of a slab. A grid `structure_ref`
that names no `structure` section is an unresolved reference.

`volume.difference` may add `operand_a` and `operand_b` (section ids); if one is
present both **MUST** be. Sign convention: `data = operand_a − operand_b`.

A `volume.difference` that belongs to an energy decomposition (§ 5.16) names
it with four more optional section fields:

| Field | Type | Meaning |
|---|---|---|
| `decomposition_ref` | string | `id` of the `energy_decomposition` section. |
| `decomposition_role` | string | What the density is in that decomposition: `orbital_pair` (the deformation density of one NOCV or COVP pair), `orbital_relaxation` (the relaxed state minus the frozen state), `interaction` (the complete system minus the sum of the fragments), `polarization`, `charge_transfer`, or an `x_` name. Requires `decomposition_ref`. |
| `pair_index` | integer ≥ 1 | The `index` of the pair in the decomposition's `orbital_pairs`. Required when `decomposition_role` is `orbital_pair`; requires `decomposition_ref`. |
| `pair_spin` | string | `restricted` (absent means this), `alpha` or `beta`: the `spin` of that pair. Requires `pair_index`. |

A validator checks that `decomposition_ref` names an `energy_decomposition` section and that
`pair_index` and `pair_spin` name one of its pairs (§ 6).

`volume.transition_density` holds the transition density of one electronic
excitation, ρ₀ₙ(**r**): the one-particle transition density between the
reference state 0 and the excited state n, summed over spin, in e / bohr³.
It integrates to zero, and its first moment ∫ **r** ρ₀ₙ(**r**) d³r is the
transition dipole up to its sign. Its overall sign is arbitrary, as is the
phase of the excited state. The density of the excited state minus that of
the reference state is a difference density and is written as
`volume.difference`. Two optional section fields (peers of `members`) name the
state:

| Field | Type | Meaning |
|---|---|---|
| `excited_states_ref` | string | `id` of the `excited_states` section (§ 5.12) the state belongs to. |
| `state_index` | integer ≥ 1 | The `index` of the state in that section. Requires `excited_states_ref`. |

A validator checks that `excited_states_ref` names an `excited_states` section
and that `state_index` is the `index` of one of its states (§ 6).

#### Volumes of a wavefunction

A `volume.density`, `volume.spin` or `volume.orbital` section that was
computed from the orbitals of a `wavefunction.gto` section (§ 5.3) **MAY**
name that section, and a `volume.orbital` the orbital it shows. The fields
are peers of `members`:

| Field | Kinds | Type | Meaning |
|---|---|---|---|
| `wavefunction_ref` | `volume.density`, `volume.spin`, `volume.orbital` | string | `id` of the `wavefunction.gto` section whose orbitals, occupations or density matrices the field was computed from. |
| `mo_index` | `volume.orbital` | integer ≥ 0 | The 0-based row of the orbital in the coefficient member of that section. Requires `wavefunction_ref`. |
| `spin` | `volume.orbital` | `"alpha"` or `"beta"` | The coefficient member `mo_index` is a row of: `mo_coefficients_alpha` or `mo_coefficients_beta`. Requires `mo_index`. |

`mo_index` counts rows as `from_mo` and `to_mo` of an excited state do
(§ 5.12): row `mo_index` of `mo_coefficients` when the referenced section
carries one set of orbitals (`restricted`, `restricted_open` and
`generalized`), and row `mo_index` of the member `spin` names when it
carries the α and β coefficients of an `unrestricted` wavefunction. With a
`mo_index`, `spin` is therefore present exactly when the referenced section
carries `mo_coefficients_alpha` and `mo_coefficients_beta`, and it is
absent whenever that section carries `mo_coefficients`. The orbital's energy, occupation and symmetry
label are entry `mo_index` of the per-MO arrays of its `mo_metadata`: of the
top level for one set, of the `alpha` or `beta` channel otherwise.

When the referenced section holds natural transition orbitals (§ 5.3,
*Natural transition orbitals*), `mo_index` is the index k of the pair of
a hole and a particle orbital, and the section's `mo_metadata` says through `nto_role`
whether the volume shows the hole or the particle orbital of that pair and
through `state_ref` and `state_index` which excited state it belongs to. No
further field is needed.

The fields state what a producer knows and change nothing in how `data` is
read: `data` keeps the unit and meaning of its kind, a `volume.spin` is
ρ_α − ρ_β whatever spin the wavefunction has, and validators do not
re-evaluate the field from the wavefunction. A section without
the fields makes no statement, and `group` (§ 4.1) carries no reference: a
producer that wrote the wavefunction `id` as `group` keeps doing so if it
wants the sections grouped for display, beside `wavefunction_ref`.

A validator checks that `wavefunction_ref` names a `wavefunction.gto`
section, that `mo_index` is a row of the coefficient member it selects, read
from the manifest `shape` of that member, and that `spin` is present exactly
when that section carries the α and β coefficients (§ 6).

#### `volume.laplacian`

`data[i][j][k]` is ∇²ρ at `r(i, j, k)` in e / bohr⁵: negative where the
density concentrates charge and positive where it depletes it, the map
QTAIM reads valence-shell charge concentrations from. The vocabulary of § 4.3
names e / bohr⁵ `e_per_bohr5`, and a producer **MAY** declare it as
`grid.units.data`, which then only restates it.

#### `volume.vector` and `volume.complex`

A `volume.vector` section holds a Cartesian vector at every grid point, such
as the gradient of a density, an electric field or a current density:
`data[i][j][k][c]` is component `c` (`0` = x, `1` = y, `2` = z) of the vector
at `r(i, j, k)`, in the Cartesian frame of `origin`. The member is
`$defs/Volume4DVectorBinary`, whose trailing extent is 3. Its unit is that of
the field; a producer declares it as `grid.units.data` when the vocabulary
of § 4.3 names it. The section field `component` is not used.

A `volume.complex` section holds a complex scalar field, such as a complex
molecular orbital or a Bloch function at one k-point:
`data[i][j][k][0]` is the real part and `data[i][j][k][1]` the imaginary part
at `r(i, j, k)`, the `[re, im]` layout of complex phonon eigenvectors (§ 5.6).
The member is `$defs/Volume4DComplexBinary`, whose trailing extent is 2.

#### `volume.series`

A `volume.series` section holds `n` scalar fields on one grid, such as the
density along a trajectory, a time-dependent density or the densities of
several electronic states: `data[s]`, the slab `s`, is the field at
the axis value `axis.values[s]`. The members are `grid`, `data`
(`$defs/Volume4DBinary`, `[n, nx, ny, nz]`) and `axis`, a JSON member that says
what indexes the slabs.

Payload `axis` (`$defs/VolumeSeriesAxisPayload`, strict):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `kind` | `"time"`, `"frame"`, `"state"` or `"custom"` | **yes** | What indexes the slabs: a time; a frame of the trajectory or reaction path that `trajectory_ref` names; an electronic state; anything else, which `labels` describe. | — |
| `values` | array of numbers | **yes** | The axis value of each slab, in slab order: `n` entries. For `kind: "frame"` they are 0-based frame indices into the `coords` of the section `trajectory_ref` names, which need not be consecutive (a series may sample every other frame), and the schema requires non-negative integers. | `units` |
| `units` | unit name | no | Unit of `values` (§ 4.3). Absent means the values are pure numbers (`dimensionless`), as frame and state indices are; a `time` axis **SHOULD** declare its unit (`fs` or `ps`). | — |
| `labels` | array of strings | no | Display label of each slab, `n` entries, e.g. `"S1"`. | — |
| `trajectory_ref` | string | no | `id` of the `trajectory` or `reaction.path` section whose frames the slabs belong to. | — |

A validator checks that `data` has rank 4, that `values` and, when present,
`labels` have one entry per slab (`n`, the leading extent of `data`), and
that `trajectory_ref` names a `trajectory` or `reaction.path` section (§ 6).

`volume.series` is the general form of the per-frame volumes that a
`reaction.path` carries as `frame_volumes` and `volume_grid` (§ 5.5); a
producer **SHOULD** write new per-frame volumes as a `volume.series`.

### 5.3 `wavefunction.gto`

Carries an atom-centered Gaussian basis and MO coefficient matrices for
molecular wavefunctions and the **Γ-point (k = 0)** crystalline orbitals of
periodic systems. Crystalline orbitals at other k-points, or at several, are
carried by `wavefunction.bloch` (§ 5.3.1), which shares the `basis` payload
defined here. See **Appendix A** for the AO-ordering and
primitive-normalization contract — this is the single most error-prone part of
implementing a producer, and getting it wrong silently corrupts every rendered
orbital. A producer that also writes the AO `overlap` member makes the contract
checkable: validators compare its diagonal with Appendix A.1.

```jsonc
{
  "kind": "wavefunction.gto",
  "members": {
    "basis":       {"path": "wavefunction/basis.json", "format": "json", "sha256": "…"},
    "mo_metadata": {"path": "wavefunction/mo_metadata.json", "format": "json", "sha256": "…"},
    "mo_coefficients": {
      "path": "wavefunction/mo_coefficients.dat", "format": "binary",
      "dtype": "float64", "shape": [41, 41], "sha256": "…"
    }
  }
}
```

`mo_coefficients` shape is `[n_mo, n_ao]` (rows are MOs). Unrestricted
wavefunctions replace it with `mo_coefficients_alpha` + `mo_coefficients_beta`.
Complex coefficients add a trailing axis of length 2, and a two-component
wavefunction doubles the AO axis (*Spin and complex coefficients* below).

| Role | Format | Required | Meaning |
|---|---|:--:|---|
| `basis` | JSON, `$defs/BasisPayload` | **yes** | The basis set (below). |
| `mo_metadata` | JSON, `$defs/MoMetadataPayload` | **yes** | Orbital energies, occupations and labels (below). |
| `mo_coefficients` | float64 `[n_mo, n_ao]`, or `[n_mo, n_ao, 2]` when complex | **yes**, single set | The MO coefficients, one row per MO, columns in the AO order of `basis`. |
| `mo_coefficients_alpha`, `mo_coefficients_beta` | as `mo_coefficients` | **yes**, `unrestricted` | The α and the β coefficients, replacing `mo_coefficients`. |
| `overlap` | float64 `[n_ao, n_ao]` | no, **SHOULD** | The AO overlap matrix (*AO overlap and density matrices* below). |
| `density_matrix` | float64 `[n_ao, n_ao]` | no; only with `mo_coefficients` | The spin-summed one-particle density matrix. |
| `density_matrix_alpha`, `density_matrix_beta` | float64 `[n_ao, n_ao]` | no; both or neither, only with the α and β coefficients | The α and the β one-particle density matrices. |

`n_ao` is the number of AOs of the `basis` payload: the sum over its shells of
`2l+1` (spherical) or `(l+1)(l+2)/2` (Cartesian).

**`basis` payload** — schema'd as `$defs/BasisPayload` (strict). The AO order
is the concatenation of the shells in array order, each in the in-shell order
of Appendix A.2.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `structure_ref` | string | **yes** | Id of the `structure` section whose atoms the shell `center` indices refer to. A `structure_ref` on the section object takes precedence over this one (§ 4.1). | — |
| `shells` | array of shells (below) | **yes** | The contracted shells, in AO order. | — |
| `pure` | boolean | no | Angular type of every shell without its own `pure`: `true` = spherical harmonics, `false` = Cartesian. Absent means `true`. | — |
| `n_ao` | integer ≥ 0 | no | Number of AOs: the sum over the shells of `2l+1` (spherical) or `(l+1)(l+2)/2` (Cartesian); equals the AO dimension of the coefficient members (half of it for `generalized`). | — |
| `ecp` | array of ECP entries (below) | no | Effective core potentials, at most one per atom. | — |
| `n_electrons` | integer ≥ 0 | no | Number of electrons the wavefunction describes: `Σ Z − Σ n_core_electrons − charge`, the sum of the atomic numbers of the structure, minus the core electrons the `ecp` entries replace, minus the total charge. | electrons |

Each shell (`$defs/BasisShell`, strict):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `center` | integer ≥ 0 | **yes** | 0-based index into the atoms of the `structure_ref` section. | — |
| `l` | integer, 0–7 | **yes** | Shell angular momentum. | — |
| `exponents` | ≥ 1 numbers, each > 0 | **yes** | Primitive exponents. | bohr⁻² |
| `coefficients` | ≥ 1 numbers | **yes** | Contraction coefficients on `N_i`-normalized primitives (Appendix A.1), one per exponent. | — |
| `pure` | boolean | no | Overrides the payload-level `pure` for this shell. | — |

`exponents` and `coefficients` **MUST** have the same length. JSON Schema
cannot express that rule, so the schema does not check it.

`n_electrons`, when present, **MUST** equal the sum of the `mo_metadata`
occupations over both spin channels, within 1e-6, unless
`occupation_semantics` is `transition_weight`; and when root
`provenance.n_electrons` (§ 3.2) is present as well, the two **MUST** be equal.

#### Effective core potentials

An `ecp` entry (`$defs/BasisEcpCentre`, strict) replaces the
`n_core_electrons` innermost electrons of one atom by a potential. The
wavefunction describes the other `Z − n_core_electrons` electrons of that
atom, which is why `n_electrons` subtracts the core counts. A consumer that
computes a property from the wavefunction, such as the electrostatic
potential, a population or an electron count, gives an ECP atom the effective
nuclear charge `Z − n_core_electrons`.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `center` | integer ≥ 0 | **yes** | The atom, a 0-based index as for a shell's `center`. No two entries name the same atom. | — |
| `n_core_electrons` | integer ≥ 0 | **yes** | Number of electrons the potential replaces on this atom. | electrons |
| `label` | string | no | Name of the potential, e.g. `"def2-ECP"`. | — |
| `projectors` | array of radial functions (below) | no | The local part and the semi-local channels. Absent, the potential is named by `label` and its core count only, and cannot be evaluated. | — |

Each radial function (`$defs/BasisEcpProjector`, strict) is a sum of terms in
the conventional semi-local form,

```text
U(r) = Σ_i c_i · r^(n_i − 2) · exp(−α_i r²)        r in bohr, U in hartree
```

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `l` | integer ≥ 0 | **yes** | Angular momentum of a semi-local channel; for the local part, its conventional label `L`. | — |
| `exponents` | ≥ 1 numbers, each > 0 | **yes** | The `α_i`. | bohr⁻² |
| `coefficients` | ≥ 1 numbers | **yes** | The `c_i`. | hartree · bohr^(2 − n_i) |
| `powers` | ≥ 1 integers | **yes** | The radial powers `n_i`: `n_i = 2` is a plain Gaussian, `n_i = 0` carries `r⁻²`. | — |
| `local` | boolean | no | `true`: this function is the local part. Absent means `false`. | — |

The three arrays are parallel and **MUST** have the same length. The potential
of the centre is

```text
V(r) = U_L(r) + Σ_channels Σ_{m=−l..l} |l m⟩ U_l(r) ⟨l m|
```

where `U_L` is the radial function with `local: true` (zero when there is
none), which acts on every angular momentum, and each semi-local channel
multiplies the projector `|l m⟩⟨l m|` onto angular momentum `l` about the
centre. A centre has at most one local part, and its `l` is the highest `l`
of the centre: the local part of a potential with s, p and d channels is
labelled `l = 3`. As in the tabulations of Gaussian, Molpro and NWChem, a
semi-local channel of a centre with a local part holds the difference
`U_l(r) − U_L(r)`: QVF stores the function that multiplies the projector, so a
producer copies such a table without converting it.

**`mo_metadata` payload** — schema'd as `$defs/MoMetadataPayload` (strict).
`spin` selects one of two shapes. `"unrestricted"` carries its orbitals in an
`alpha` and a `beta` object, matching `mo_coefficients_alpha` and
`mo_coefficients_beta`, and no top-level `n_mo`, `energies`, `occupations` or
`symmetry_labels`. Every other `spin` value carries one set of orbitals at the
top level, matching `mo_coefficients`, and no `alpha` or `beta`. Per-MO arrays
are in the row order of the coefficient member.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `spin` | `"restricted"`, `"unrestricted"`, `"restricted_open"` or `"generalized"` | **yes** | `restricted`: one set of spatial orbitals shared by both spins. `unrestricted`: separate α and β sets. `restricted_open`: one set of spatial orbitals, singly or doubly occupied. `generalized`: one set of two-component spin orbitals that mix α and β. See *Spin and complex coefficients* below. | — |
| `orbital_kind` | `"canonical"`, `"natural"`, `"localized"`, `"nto"`, `"nbo"`, `"iao"`, `"ibo"`, `"boys"`, `"pipek_mezey"` or `"custom"` | no | What the orbitals are: eigenfunctions of the converged Fock or Kohn–Sham operator (`canonical`, the meaning when absent), natural orbitals, localized orbitals of an unnamed method, natural transition orbitals, natural bond orbitals, intrinsic atomic or bond orbitals, Foster–Boys or Pipek–Mezey localized orbitals, or anything else (`custom`). | — |
| `n_ao` | integer ≥ 0 | no | Number of AOs; equals the `basis` payload's `n_ao`. | — |
| `n_mo` | integer ≥ 0 | no; single set only | Number of MOs; equals the row count of `mo_coefficients`. | — |
| `energies` | array of numbers | **yes**, single set only | Orbital energy of each MO. | Hartree |
| `occupations` | array of numbers | **yes**, single set only | Occupation of each MO: electrons per orbital, or a transition weight (see `occupation_semantics`). | electrons |
| `symmetry_labels` | array of strings | no; single set only | Irreducible-representation label of each MO, one per entry of `energies`. | — |
| `alpha`, `beta` | spin channels (below) | **yes**, `unrestricted` only | The α and the β orbitals. | — |
| `occupation_semantics` | `"electron_occupation"` or `"transition_weight"` | no | Meaning of `occupations`: electrons per orbital (the meaning when absent) or the weights of natural transition orbitals. | — |
| `k_point` | 3 numbers | no | Crystal momentum of the orbitals, in fractional coordinates of the reciprocal lattice; absent or `[0, 0, 0]` means Γ. | — |
| `complex` | boolean | no; **yes** for `generalized`, with the value `true` | `true`: every coefficient member is complex, float64 `[n_mo, n_ao, 2]` with the last axis (real, imaginary). Absent or `false`: real `[n_mo, n_ao]`. | — |
| `coefficient_encoding` | `"real"` or `"complex_split_last_axis"` | no | Alternative spelling of `complex` (`false` and `true`); when both are present they **MUST** agree. | — |
| `coefficient_components` | `["real", "imag"]` | no | Order of the last axis of complex coefficients. | — |
| `state_ref` | string | no | Reference to the electronic state the orbitals describe, for state-specific orbitals. For natural transition orbitals it is the `id` of the `excited_states` section (§ 5.12) of the state. | — |
| `state_index` | integer ≥ 1 | no | The `index` of the state the orbitals describe, in the `excited_states` section that `state_ref` names. | — |
| `nto_role` | `"hole"` or `"particle"` | no | Which half of a state's natural transition orbitals the section holds (below). | — |
| `localization_method` | string | no | Name of the method that localized the orbitals. | — |
| `localization_reference_basis` | string, non-empty | no | Name of the minimal reference basis of free-atom AOs from which the producer constructed intrinsic atomic orbitals (IAOs), for IAO-based localization and IAO charges, e.g. `"minao"`. See below. | — |
| `atom_populations` | `[n_mo, n_atoms]` numbers | no | Fraction of each localized orbital on each atom; each row sums to 1. | — |
| `centroids_bohr` | `[n_mo, 3]` numbers | no | Centroid of each localized orbital. | bohr |
| `n_centres` | array of integers ≥ 0 | no | Number of atoms each localized orbital is centred on. | — |

A spin channel (`$defs/MoSpinChannel`, strict) carries `energies` (Hartree)
and `occupations` (electrons, 0 to 1), both required, and optionally `n_mo`
(the row count of its coefficient member) and `symmetry_labels` (one per
entry of its `energies`). What `state_ref` refers to for orbitals other
than natural transition orbitals is not yet specified.

**The IAO reference basis.** Intrinsic atomic orbitals (IAOs) are built from
the occupied orbitals of the calculation and a *minimal* basis of free-atom
AOs, and intrinsic bond orbitals (IBOs) by localizing the occupied orbitals on
them (G. Knizia, *J. Chem. Theory Comput.* **2013**, 9, 4834–4843,
doi:10.1021/ct400687b). The construction takes the minimal basis as an input:
the IAOs, the IAO charges and the IBOs change slightly with it (that paper
uses free-atom AOs from cc-pVTZ, MINAO, and compares them with Huzinaga's
MINI and with ANO-RCC functions). A producer that localizes on IAOs
**SHOULD** therefore name that basis in `localization_reference_basis`, by the
name its program uses (`"minao"`, `"mini"`, …), beside `localization_method`.

**Deprecated fields.** Three keys that producers wrote before the canonical
carriers existed remain valid, so that archives which carry them keep
validating. The schema annotates them `"deprecated": true`; producers
**SHOULD NOT** write them, consumers **SHOULD** prefer the canonical carrier
when both are present, and they may be removed in a future major version.

| Field | Type | Meaning | Canonical carrier |
|---|---|---|---|
| `iao_charges` | array of numbers, one per atom | IAO partial charges, in e. | The `iao_charge` member of an `atom_properties` section (§ 5.7). |
| `excitation_index` | integer ≥ 0 | The excited state natural transition orbitals describe, in the producer's numbering. | `state_index`, the state's `index` in the `excited_states` section that `state_ref` names (§ 5.12). |
| `excitation_energy_ev` | number | That state's excitation energy, in eV. | The state's `excitation_energy` in that `excited_states` section. |

**Natural transition orbitals.** The natural transition orbitals (NTOs) of an
excited state (§ 5.12) are written as **two** `wavefunction.gto` sections with
the basis of the reference wavefunction: one holds the *hole* orbitals, which
span the occupied space of the reference, and one the *particle* orbitals,
which span its virtual space. Both `mo_metadata` payloads carry
`orbital_kind: "nto"`, `occupation_semantics: "transition_weight"`, the same
`state_ref` (the `id` of the `excited_states` section) and `state_index` (the
`index` of the state there), and `nto_role`: `"hole"` in one section,
`"particle"` in the other. Row k of the hole section and row k of the particle
section are the k-th hole–particle pair, so the two sections have the same
number of rows, in order of decreasing weight, and the same `occupations`:
the weight λₖ of each pair. λₖ is the k-th eigenvalue of T Tᵀ for the
transition density matrix T in the orbital basis, the square of its k-th
singular value, and the weights of a normalized state sum to 1. `energies`,
which the payload requires, has no meaning for NTOs: producers **SHOULD**
write zeros, and consumers ignore it. The state's `nto_ref` names the hole
section; a consumer finds the particle section as the `wavefunction.gto`
section whose `mo_metadata` has the same `state_ref` and `state_index` and
`nto_role: "particle"`.

For an **unrestricted** reference, there are still **two sections per state**,
not four. Both payloads use `spin: "unrestricted"`, with `alpha` and `beta`
objects and `mo_coefficients_alpha` / `mo_coefficients_beta` members. Each
spin channel has its own corresponding-orbital transformation and its own
hole–particle pairs. Row k of the hole's α channel pairs with row k of the
particle's α channel, and likewise for β. Hole and particle **MUST** have
the same row count and the same `occupations` in each spin channel. The α
and β row counts may differ, including an empty channel. Each channel's
`occupations` **MUST** be nonnegative, in non-increasing order, with one
weight per coefficient row; its `energies` and optional `n_mo` have that
same length/count. The weights are squared singular values λₖ = σₖ², not
singular values. For a normalized state, **both spins together** sum to 1;
neither spin is separately normalized. The hole and particle each carry
the same weights, so this sum counts each pair once. `nto_ref` still names
the hole section and the particle lookup above is unchanged and unique.
The state identified by `state_ref` and `state_index` **MUST** exist.

For compatibility, deprecated NTO metadata without `nto_role` remains
accepted as in toolkit v0.3.0 and is exempt from the new unrestricted
channel/pair checks. Consumers MUST NOT infer a missing role from section
order. New writers use the complete canonical fields described above.

The normalization statement is conditional: full TDDFT/RPA transition
densities can have a non-unit weight sum because of de-excitation terms.
QVF does not label a transition density as normalized, and validators do
not impose a unit sum. See R. L. Martin, *J. Chem. Phys.* **118**, 4775
(2003), [doi:10.1063/1.1558471](https://doi.org/10.1063/1.1558471),
equations 4–9 and the spin-unrestricted extension. This clarification does
not specify NTOs of restricted-open references.

#### Spin and complex coefficients

* **`restricted`** and **`restricted_open`** use the single-set shape: one
  `mo_coefficients` member and top-level `energies` and `occupations`.
  Occupations run from 0 to 2 electrons per spatial orbital. A
  `restricted_open` wavefunction has singly occupied orbitals (fractional
  occupations are allowed, for natural or ensemble orbitals); by the usual
  high-spin convention a singly occupied orbital carries an α electron.
* **`unrestricted`** uses the two-set shape: `mo_coefficients_alpha` and
  `mo_coefficients_beta`, described by the `alpha` and `beta` spin channels,
  with occupations from 0 to 1.
* **`generalized`** is a two-component (spinor) wavefunction in the
  single-set shape. Each MO is a spin orbital
  `ψ_i = Σ_μ (C[i, μ] χ_μ α + C[i, n_ao + μ] χ_μ β)`: the AO axis of
  `mo_coefficients` has **2 n_ao** entries in the spinor layout
  **`[α AOs…, β AOs…]`**, the α components on the `n_ao` AOs of `basis` in
  their Appendix A.2 order, then the β components on the same AOs in the same
  order. `n_ao` in `basis` and `mo_metadata` stays the number of spatial AOs.
  Occupations run from 0 to 1. A `generalized` wavefunction **MUST** carry
  `complex: true`; a real one is written with a zero imaginary part.
* **`complex: true`** means that every coefficient member has a trailing axis
  of length 2, `[re, im]`: `[n_mo, n_ao, 2]`, or `[n_mo, 2 n_ao, 2]` for
  `generalized`. With `complex` absent or `false` every coefficient member is
  real and has no such axis. `coefficient_encoding:
  "complex_split_last_axis"` is the same statement as `complex: true` (and
  `"real"` as `false`) and is read the same way when `complex` is absent.

#### AO overlap and density matrices

The optional members `overlap`, `density_matrix`, `density_matrix_alpha` and
`density_matrix_beta` are float64 `[n_ao, n_ao]` matrices whose rows and
columns follow the AO order of `basis` (Appendix A.2), real in every case,
including a complex or `generalized` wavefunction.

* **`overlap`** is the AO overlap matrix `S[μ, ν] = ⟨χ_μ | χ_ν⟩` of the
  contracted AOs exactly as `basis` defines them: primitives normalized with
  the `N_i` of Appendix A.1 and contracted with the stored coefficients.
  Producers **SHOULD** write it. Its diagonal lets any consumer check that the
  stored coefficients and AO order mean what the producer's own integral code
  meant (Appendix A.1, *Verifying with `overlap`*), and validators do: a
  diagonal that disagrees with the basis is the error `E_NORMALIZATION`.
  For a periodic structure it holds no lattice images (*Γ-point orbitals of
  a periodic structure* below).
* **`density_matrix`** is the spin-summed (total) one-particle density matrix
  `P` in the AO basis of a single-set wavefunction, so that the electron
  density is `ρ(r) = Σ_μν P[μ, ν] χ_μ(r) χ_ν(r)` and `tr(P S)` is the number
  of electrons it describes (for a periodic structure the AOs are lattice
  sums and the metric is `S_Γ`, below). For orbitals that define it, such as an SCF
  wavefunction, `P[μ, ν] = Σ_i n_i C[i, μ] C[i, ν]` with the occupations
  `n_i`; a correlated method may store its own density, which its orbitals do
  not reproduce. For complex coefficients `P` is the real part of the
  Hermitian density matrix, all that `ρ` needs because the AOs are real; for
  `generalized` it is the spin-summed spatial density,
  `P[μ, ν] = Re Σ_i n_i (C̄[i, μ] C[i, ν] + C̄[i, n_ao + μ] C[i, n_ao + ν])`.
* **`density_matrix_alpha`** and **`density_matrix_beta`** are the α and the β
  density matrices of an unrestricted wavefunction; the total density is
  their sum and the spin density their difference.

The density members follow the coefficient members: `density_matrix` appears
only with `mo_coefficients`, and `density_matrix_alpha` and
`density_matrix_beta` appear only together and only with
`mo_coefficients_alpha` and `mo_coefficients_beta`.

#### Γ-point orbitals of a periodic structure

A `wavefunction.gto` section whose `basis` refers to a structure with a
periodic axis (a `pbc` entry that is `true`, § 5.1) carries Γ-point
crystalline orbitals. Each AO enters them as its Bloch sum at Γ, the Bloch
sum of § 5.3.1 with k = 0 and N = 1:

```text
φ_μ(r) = Σ_T χ_μ(r − T)
ψ_i(r) = Σ_μ C[i, μ] · φ_μ(r)
```

T runs over the lattice translations along the periodic axes of that
structure, built from its `lattice_vectors` converted to bohr (§ 4.3), and
χ_μ is the AO of `basis` exactly as above. The metric of these orbitals is
the **lattice-summed overlap**

```text
S_Γ[μ, ν] = Σ_T ⟨χ_μ(r) | χ_ν(r − T)⟩
```

which is S(k) of § 5.3.1 at k = 0. For a structure without a periodic axis T
is 0 alone, `S_Γ` is the AO overlap, and the statements below reduce to the
molecular ones. For such a section:

* **`overlap`** is the AO overlap `⟨χ_μ | χ_ν⟩` defined above: the T = 0 term
  of `S_Γ`, without lattice images. Its diagonal is checked against
  Appendix A.1 as for a molecule. It is not `S_Γ`, whose diagonal differs
  from the A.1 self-overlap wherever an AO overlaps its own images (2.37 for
  the s function and 0.50 for each p function of carbon in GTH-SZV in
  diamond), so that a stored `S_Γ` is reported as `E_NORMALIZATION`.
* **Orthonormality** refers to `S_Γ`. Orthonormal orbitals, such as the
  canonical orbitals of an SCF calculation, satisfy
  `Σ_μν C̄[i, μ] S_Γ[μ, ν] C[j, ν] = δ_ij`. They are in general not
  orthonormal in `overlap`, and a consumer **MUST NOT** treat a deviation
  there as a defect of the archive.
* **Density and electron count.** The electron density is
  `ρ(r) = Σ_μν P[μ, ν] φ_μ(r) φ_ν(r)`, which is periodic, and the number of
  electrons in one cell, `basis.n_electrons`, is its integral over the cell,
  `tr(P S_Γ)`. `tr(P S)` with `overlap` is not the electron count: it is
  9.62 instead of 8 for diamond in the example above. Population analyses in
  the AO basis, such as Mulliken charges, likewise use `S_Γ`.
* **Building `S_Γ`.** QVF v1 has no member for `S_Γ`. A consumer builds it
  from `basis`, `lattice_vectors` and `pbc` with an ordinary AO overlap code,
  summing over translations until the terms fall below the precision it
  needs: the overlap of two primitives with exponents α and β whose centres
  are a distance R apart decays as `exp(−αβ R² / (α + β))`.

For `generalized` coefficients each spin block of the AO axis uses `S_Γ`, as
it uses `overlap` for a molecule.

#### Checks

Besides the payload definitions, validators check (§ 6): the rank of every
coefficient member against `complex`; the length of every `symmetry_labels`
against its `energies`; the `[n_ao, n_ao]` shape of `overlap` and of the
density members, and their pairing with the coefficient members; `n_electrons`
against the occupations (all `E_MEMBER_MALFORMED`) and against
`provenance.n_electrons` (`E_ROOT_INCONSISTENT`); and the diagonal of
`overlap` against Appendix A.1 (`E_NORMALIZATION`).

#### 5.3.1 `wavefunction.bloch` — k-resolved Bloch orbitals, provisional

> **Provisional.** This kind was promoted from the vendor section
> `x_vibeqc.bloch_wavefunction` by maintainer decision before a second
> independent producer shipped it (`GOVERNANCE.md`, "Vendor → canonical
> promotion"); its `registry.json` `promotions` entry carries
> `"status": "provisional"`. It is canonical in every other respect: the
> schema and the validators check it, and the conformance corpus exercises
> it. It becomes final when a second producer ships it, and any revision
> needed before then is additive (§ 7.2).

Carries the k-resolved crystalline orbitals of a periodic system: complex MO
coefficients at every k-point of a set, for one or two spin channels, over the
atom-centred Gaussian basis of the cell, with their energies and occupations.
A producer whose orbitals live at Γ alone may keep using `wavefunction.gto`
(§ 5.3); a producer with orbitals at several k-points, or at one k-point other
than Γ, writes this kind.

```jsonc
{
  "id": "wf_bloch",
  "kind": "wavefunction.bloch",
  "members": {
    "basis":       {"path": "wf_bloch/basis.json", "format": "json", "sha256": "…"},
    "kpoints":     {"path": "wf_bloch/kpoints.json", "format": "json", "sha256": "…"},
    "mo_metadata": {"path": "wf_bloch/mo_metadata.json", "format": "json", "sha256": "…"},
    "mo_coefficients": {"path": "wf_bloch/mo_coefficients.bin", "format": "binary",
                        "dtype": "float64", "shape": [2, 2, 2, 2, 2], "sha256": "…"},
    "energies":    {"path": "wf_bloch/energies.bin", "format": "binary",
                    "dtype": "float64", "shape": [2, 2, 2], "sha256": "…"},
    "occupations": {"path": "wf_bloch/occupations.bin", "format": "binary",
                    "dtype": "float64", "shape": [2, 2, 2], "sha256": "…"}
  }
}
```

**Bloch sum.** The `basis` payload is the one of § 5.3, with the AO order and
the primitive normalization of Appendix A; its shell `center` indices refer to
the atoms of one cell. For each AO χ_μ the Bloch function at crystal momentum
k is

```text
φ_μk(r) = N^(−1/2) · Σ_T e^{+i k·T} · χ_μ(r − T)
```

where T runs over the lattice translations T = n₁a₁ + n₂a₂ + n₃a₃ along the
periodic axes (n_i = 0 for an axis whose `pbc` entry is false) and N is the
number of cells in the Born–von Kármán supercell. k is given in fractional
coordinates of the reciprocal lattice, k = k₁b₁ + k₂b₂ + k₃b₃ with
a_i · b_j = 2π δ_ij, so k·T = 2π (k₁n₁ + k₂n₂ + k₃n₃). The phase is
e^{+ik·T}, and the AO's position inside the cell is not part of it. Orbital m
of spin channel s at k-point k is

```text
ψ_msk(r) = Σ_μ C_ksmμ · φ_μk(r),   C_ksmμ = c[k, s, m, μ, 0] + i · c[k, s, m, μ, 1]
```

with c the `mo_coefficients` array. In this convention the overlap of two
Bloch functions is S_μν(k) = Σ_T e^{ik·T} ⟨χ_μ(r) | χ_ν(r − T)⟩, and the
orbitals of a converged calculation are orthonormal in that metric, C†S(k)C
= 1. The electron density of the cell is
ρ(r) = Σ_k w_k Σ_s Σ_m n_ksm |ψ_msk(r)|², with the `weights` w of the
`kpoints` payload and the `occupations` n. An orbital multiplied by a phase
e^{iθ} is the same state; consumers **MUST NOT** assume a particular gauge.

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `basis` | JSON, `$defs/BasisPayload` (strict) | **yes** | The contracted shells of the cell, as for `wavefunction.gto` (§ 5.3). Its `structure_ref` names the structure unless the section carries its own. | — |
| `kpoints` | JSON, `$defs/BlochKpointsPayload` (strict) | **yes** | The k-points, in the order of axis 0 of the binary members; table below. | — |
| `mo_metadata` | JSON, `$defs/BlochMoMetadataPayload` (strict) | **yes** | The orbital set; table below. | — |
| `mo_coefficients` | float64 | **yes** | `[n_k, n_spin, n_mo, n_ao, 2]`: the coefficient of Bloch function μ in orbital m of spin channel s at k-point k, with the last axis (real, imaginary), as for complex `wavefunction.gto` coefficients. | — |
| `energies` | float64 | **yes** | `[n_k, n_spin, n_mo]` orbital energies. | hartree |
| `occupations` | float64 | **yes** | `[n_k, n_spin, n_mo]` electrons in each orbital at each k-point, not weighted by the k-point weights: 0 to 2 when `n_spin` is 1, 0 to 1 when it is 2. | electrons |

Spin channel 0 is α and 1 is β. Unlike the arrays of § 5.6, whose spin axis
leads, the orbital members keep the k-point axis first, so that the orbitals
of one k-point are contiguous.

Payload `kpoints` (`$defs/BlochKpointsPayload`, strict; `kpoints` is
required):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `kpoints` | ≥ 1 arrays of 3 numbers | Every k-point, in fractional reciprocal-lattice coordinates (see above). n_k is their number. | — |
| `weights` | array of numbers ≥ 0 | Integration weight of each k-point, one per k-point, summing to 1 within 1e-6. Absent when the k-points are not an integration set, such as points along a path. | — |
| `labels` | array of strings | One label per k-point, such as a high-symmetry name; `""` marks an unlabelled point. | — |
| `mesh` | 3 integers ≥ 1 | Dimensions of the uniform mesh the k-points were taken from, when they were: the k-points are its points, or the irreducible subset of them that the weights account for. | — |
| `shift` | 3 numbers | Fractional reciprocal-lattice position of mesh point (0, 0, 0); absent means a Γ-centred mesh. | — |
| `time_reversal` | boolean | `true` when the set was reduced with time-reversal symmetry: the orbitals at −k are the complex conjugates of those at k, and the weight of k includes that of −k. Absent means `false`. | — |
| `units` | object | Optional declaration (§ 4.3, *Declared units*) restating that `kpoints`, `weights` and `shift` are `dimensionless`. | — |

Payload `mo_metadata` (`$defs/BlochMoMetadataPayload`, strict). Per-orbital
energies and occupations are the binary members above, not fields of this
payload.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `spin` | `"restricted"` or `"unrestricted"` | **yes** | One set of spatial orbitals for both spins (`n_spin` 1), or separate α and β sets (`n_spin` 2). |
| `n_spin` | 1 or 2 | **yes** | Axis 1 of the binary members; 1 for `restricted`, 2 for `unrestricted`. |
| `n_mo` | integer ≥ 0 | **yes** | Axis 2 of the binary members: the orbitals at each k-point and spin. |
| `n_ao` | integer ≥ 0 | **yes** | Axis 3 of `mo_coefficients`; equals the `basis` payload's `n_ao`. |
| `complex` | `true` | **yes** | The coefficients are complex; always `true`. |
| `k_point_convention` | `"fractional"` | **yes** | `kpoints` are fractional reciprocal-lattice coordinates; the only value in v1. |
| `orbital_kind` | as in § 5.3 | no | What the orbitals are; absent means `canonical`. |
| `n_mo_per_k` | array of integers ≥ 0 | no | The number of orbitals that are defined at each k-point, one entry per k-point, each at most `n_mo`, for a producer whose orbital count differs between k-points (canonical orthogonalisation removing a different number of near-linear-dependent combinations at each k). Orbitals `n_mo_per_k[k]` to `n_mo − 1` at k-point k are padding with zero coefficients and zero occupations, and consumers ignore them. Absent means `n_mo` everywhere. |
| `fermi_energy` | `{value, units}` | no | Fermi level, on the absolute scale of `energies`. |
| `units` | object | no | Optional declaration restating that `energies` is `hartree`. |

**Structure.** The section's structure is the one its section-level
`structure_ref` names, else the one `basis.structure_ref` names (§ 4.1). It
**MUST** be a `structure` section with at least one periodic axis (§ 5.1).

**Rules a validator checks** (§ 6): `mo_coefficients` is
`[n_k, n_spin, n_mo, n_ao, 2]` with `n_spin` 1 or 2; `energies` and
`occupations` have its `[n_k, n_spin, n_mo]`; the `kpoints` payload lists n_k
k-points and, when present, n_k `labels` and n_k `weights` that sum to 1
within 1e-6; `mo_metadata` states the `n_spin` that `spin` implies and the
`n_spin`, `n_mo` and `n_ao` of the binary members, and `n_mo_per_k` has n_k
entries of at most `n_mo`; `basis.n_ao` equals `n_ao`. A disagreement, or a
structure with no periodic axis, is `E_MEMBER_MALFORMED`; a
`basis.structure_ref` that does not name a `structure` section (when the
section names none itself) is `E_REF_UNRESOLVED`.

**With `bands`.** When an archive carries both a `wavefunction.bloch` section
and a `bands` section (§ 5.6) whose k-points include some of the Bloch
section's, the band energies at those k-points **SHOULD** agree with
`energies` once converted from hartree to eV (mind the axis orders,
`[n_spin, n_k, n_bands]` against `[n_k, n_spin, n_mo]`). Validators do not
check this.

### 5.4 Spectra

Every `spectra.*` section except `spectra.2d` carries exactly one JSON
member, `spectrum`. The eight one-dimensional kinds share one payload,
`$defs/SpectrumPayload`; `spectra.nmr`, `spectra.epr` and
`spectra.mossbauer` carry object-shaped parameter sets,
`$defs/NmrSpectrumPayload`, `$defs/EprSpectrumPayload` and
`$defs/MossbauerSpectrumPayload`. `spectra.2d`, a spectrum over two energy
axes, carries its grid as binary members (*Two-dimensional spectra* below).

Each payload definition in § 5 has one of three strictness levels:

* **strict** — no keys other than the listed ones, at the root and in every
  listed object, except extension keys whose names begin with `x_`;
* **typed-open** — the listed fields are typed; the root stays open for forward
  growth;
* **permissive** — the listed fields are typed and every object stays open;
  a later revision may tighten the definition once producer conventions
  settle.

A consumer ignores keys it does not know in an open object.

#### One-dimensional spectra

`spectra.ir`, `spectra.raman`, `spectra.uvvis`, `spectra.ecd`, `spectra.vcd`,
`spectra.xas`, `spectra.xes` and `spectra.generic`. Payload:
`$defs/SpectrumPayload`, **typed-open**.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `frequencies` | number[] | **yes** | The x value of every point or line. | the kind's § 4.3 unit, or `x_units` |
| `intensities` | number[] | **yes** | The y value of each `frequencies` entry, in the same order. | the kind's § 4.3 unit, or `y_units` |
| `x` | number[] | no | Alias of `frequencies` under a quantity-neutral name: the same values in the same order. | as `frequencies` |
| `x_units` | unit name (§ 4.3) | no | Unit of `frequencies` and `x`. | — |
| `y_units` | unit name (§ 4.3) | no | Unit of `intensities`. | — |
| `peaks` | object[] | no | Annotated peaks: `x` (number, required), `y` (number), `width` (number ≥ 0, full width at half maximum), `label` (string), `assignment` (`{mode_index?, state_index?, atom_index?}`, integers ≥ 0, and `modes?`, quanta per mode; not both `mode_index` and `modes`). | `x`, `width` as `frequencies`; `y` as `intensities` |
| `sampling` | string | no | What the points are: `lines`, `curve` or `histogram` (*Sampling* below). Absent means not stated. | — |
| `broadening` | object | no | The line shape, applied or recommended as `sampling` says: `type` (required: `none`, `gaussian`, `lorentzian`, `voigt` or `pseudo_voigt`), `fwhm` (number > 0), `fwhm_gaussian` and `fwhm_lorentzian` (numbers > 0, `voigt` only), `eta` (number in [0, 1], `pseudo_voigt` only), `units` (unit name) (*Line shapes* below). | widths in `units`, else in the x unit |
| `temperature_k` | number > 0 | no | Temperature the spectrum refers to. | K |
| `raman` | object | no | `laser_nm` (number > 0): excitation wavelength; `depolarization_ratios` (number[]): one per line, in `frequencies` order. | nm; dimensionless |
| `uvvis` | object | no | `x_axis` (`energy_ev` or `wavelength_nm`): the x quantity the producer recommends for display. It does not change the stored values. | — |
| `xray` | object | no | The core level, the absorbing or emitting atoms and the intensity quantity of an X-ray spectrum, `$defs/XraySpectrumBlock`, **strict** (see *X-ray absorption and emission* below). | — |
| `states_ref` | string | no | `id` of the `excited_states` section (§ 5.12) whose states the peaks' `assignment.state_index` values name. | — |
| `cut` | object | no | The `spectra.2d` plane this spectrum is a cut of, `$defs/SpectrumCut`, **strict** (*Two-dimensional spectra* below). | — |

**The x axis.** `frequencies` carries the x axis in the unit § 4.3 gives the
kind (cm⁻¹ for `spectra.ir`, eV for `spectra.uvvis`, `spectra.xas` and
`spectra.xes`) unless `x_units`
declares another unit. The name is historical and is kept for every kind,
including those whose x values are energies (UV-Vis, ECD); `x` is an optional
quantity-neutral alias, and a rename is left to a future major version. For a
kind § 4.3 gives no unit (`spectra.raman`, `spectra.ecd`, `spectra.vcd`,
`spectra.generic`) producers **SHOULD** declare `x_units` and `y_units`;
consumers conventionally assume cm⁻¹ for Raman and VCD and eV for ECD.
The *Intensities* paragraph below gives the `y_units` to declare. A
declared unit is a declaration, not a conversion: the values are stored in it,
and a consumer **MUST NOT** read them in the kind's default unit. `x_units`,
`y_units` and `broadening.units` are unit names of § 4.3 (*Declared units*).

**Intensities of Raman, ECD and VCD.** The unit a producer **SHOULD** declare
in `y_units` depends on what it stores:

| Kind | Line strengths | Broadened spectrum |
|---|---|---|
| `spectra.raman` | `angstrom4_per_amu` (scattering activity) | `dimensionless` when normalized |
| `spectra.ecd` | `esu2_cm2_e-40` (rotatory strength, signed) | `l_per_mol_cm` (Δε) |
| `spectra.vcd` | `esu2_cm2_e-40` (rotatory strength, signed) | `l_per_mol_cm` (Δε) |

A producer whose values have none of these units, VCD strengths printed in
10⁻⁴⁴ esu² cm² for example, converts them first. Without `y_units` the intensities
of these three kinds are **arbitrary**: a consumer **SHOULD NOT** label them
with a unit or compare them between archives on an absolute scale.

**One length.** `frequencies`, `intensities` and, when present, `x` **MUST**
have the same length. JSON Schema cannot express this rule, so a validator
checks it separately (§ 6).

`peaks[].assignment.mode_index` is a 0-based index into the modes of the
archive's `vibrations` section (§ 5.5); `state_index` identifies the
electronic state a transition reaches. When the payload carries `states_ref`,
every `state_index` is the `index` of a state of the `excited_states` section
that `states_ref` names (§ 5.12), and a validator checks both (§ 6); without
`states_ref`, states are numbered as the producer numbers them.
`assignment.atom_index` is a 0-based index into the `atoms` of the archive's
structure: the absorbing or emitting atom of an X-ray line.
`assignment.modes` names a vibrational transition of more than one quantum,
an overtone or a combination band, as an array of `{mode_index, quanta}`
objects (`$defs/VibrationalQuantum`, § 5.5): `[{"mode_index": 2, "quanta": 2}]`
is 2ν3 and `[{"mode_index": 0, "quanta": 1}, {"mode_index": 2, "quanta": 1}]`
is ν1 + ν3, with the mode indices of `mode_index`. A peak carries
`mode_index` (one quantum of one mode) or `modes`, not both (the schema
checks this), and `modes` lists each mode once (a validator checks this,
§ 6). As for `mode_index`, a validator does not check that the modes exist,
because a spectrum does not name its `vibrations` section.
The `raman` and `uvvis` blocks are meaningful only in the kind they name, and
the `xray` block only in `spectra.xas` and `spectra.xes`.

**Sampling.** `sampling` says what the points of a spectrum are:

* `lines` — each point is one transition, a stick at its x value with its
  line strength. `broadening`, when present, is the line shape the producer
  recommends for display; a consumer may apply it, or one its user chooses.
* `curve` — the points sample a continuous function, the spectrum as the
  producer computed or measured it. `broadening`, when present, is the line
  shape already applied. A consumer **MUST NOT** broaden the points again;
  it draws them as a polyline or interpolates between them.
* `histogram` — each point is the content of one bin centred at its x
  value; the bins are adjacent and have one width, the spacing of the x
  values. A consumer **MUST NOT** broaden the points; it draws them as steps
  or as a polyline.

With `curve` or `histogram`, `frequencies` **MUST** hold at least two values
and be strictly monotonic, increasing or decreasing, and the steps of a
histogram **MUST** be equal within a relative 10⁻⁶ of the first step. The
payload definition checks the two-point minimum; a validator checks the
order and the spacing separately (§ 6). The values of a JSON payload are
finite. With `lines`, the order of the points is free. A histogram with bins
of different widths has no carrier in v1 (§ 9).

**Without `sampling`.** The field is new, and an archive without it keeps
the meaning it had before the field existed: this specification does not
say whether its points are lines, a curve or a histogram, and a consumer
keeps the reading it applied before, for example lines for a short list of
IR frequencies and a curve for a dense, evenly spaced UV-Vis envelope.
`sampling` has no default, for any kind. Producers **SHOULD** write it.

**Line shapes.** `broadening.type` names the profile of one line, with the
names `profile.function` of `diffraction.powder` uses (§ 5.17):

* `gaussian` and `lorentzian`, of full width at half maximum `fwhm`;
* `voigt`, the convolution of a Gaussian of FWHM `fwhm_gaussian` with a
  Lorentzian of FWHM `fwhm_lorentzian`. Both widths are **required** for
  `voigt` and allowed only there; `fwhm`, when given, is the total FWHM of
  the convolution and only informative;
* `pseudo_voigt`, η L + (1 − η) G: a Lorentzian L and a Gaussian G of the
  same FWHM `fwhm`, with `eta` the Lorentzian fraction η in [0, 1]. `eta`
  and `fwhm` are **required** for `pseudo_voigt`, and `eta` is allowed only
  there;
* `none`, no line shape: sticks, or a curve the producer did not broaden.

Every width is a FWHM, in `units`, else in the x unit. A producer converts
other width conventions: a half width at half maximum doubles, and a
Gaussian standard deviation σ gives FWHM = 2 √(2 ln 2) σ ≈ 2.3548 σ. The
total width of a Voigt profile follows from its two widths to about 0.02 %
by f_V ≈ 0.5346 f_L + √(0.2166 f_L² + f_G²) (J. J. Olivero, R. L.
Longbothum, *J. Quant. Spectrosc. Radiat. Transfer* **17**, 233 (1977)); a
validator does not check `fwhm` against it. The payload definition encodes
which widths each type needs, so a missing or misplaced width is
`E_PAYLOAD_SCHEMA` (§ 6).

**Widths that vary with x.** Some programs broaden with a width that depends
on the energy, proportional to √E or one width per energy range.
`broadening` holds one width per component and no width model. A producer
that wrote such a curve writes `sampling: curve`, which already keeps a
consumer from broadening it again, and omits `broadening` or gives its
`type` without a width where the type allows that; it may describe its
width model in a key of its own that begins with `x_`. A width model field
is left to a later revision (§ 9).

**Several columns.** A program that writes several y columns over one x
axis, such as a total spectrum and its Franck-Condon and Herzberg-Teller
parts, the parts of two orders, or polarization components, writes one
section per column. The sections share one `group` (§ 4.1), and the section
field `component` names each column. Producers **SHOULD** use these names
where they apply: `total`, `fc` (Franck-Condon), `ht` (Herzberg-Teller),
`order_1`, `order_2`, `x`, `y`, `z`; the field stays free text. The payload
has no field for several y series.

**Lines under a curve.** The transitions under a broadened curve go into the
curve's `peaks`, or into a second section with `sampling: lines` in the same
`group`.

**Optical emission.** `spectra.uvvis` is an absorption spectrum.
Fluorescence and phosphorescence spectra have no kind of their own in v1: a
producer carries them in `spectra.generic` with `x_units`, `y_units`,
`sampling` and a `label` that names the process, so that no consumer reads
them as absorption (§ 9).

**σ-profiles.** The σ-profile of a COSMO-type solvation model, the surface
area of a molecule's cavity against its screening charge density σ, is a
histogram in `spectra.generic`: `sampling: histogram`, the σ values of the
bin centres in `frequencies` with `x_units: "c_per_m2"`, and the area in
each bin in `intensities` with `y_units: "angstrom2"`. Programs print σ in
e/Å²; 1 e/Å² = 16.02176634 C/m² exactly, and the producer converts.

**Sampled curves of common programs.** ORCA's ESD module (vibronic
absorption, fluorescence and phosphorescence, resonance Raman) and its
`orca_mapspc` utility write broadened spectra as sampled curves, which map
to `sampling: curve` with the line shape and widths they applied;
`orca_mapspc` also writes the lines under a curve, which map to `peaks` or
to a `lines` section. The ESD absorption curve is a `spectra.uvvis` in
`x_units: "cm-1"` and `y_units: "l_per_mol_cm"`, its emission curves are
`spectra.generic` as above, and its total, Franck-Condon and Herzberg-Teller
columns are three sections of one `group`. These mappings follow the ORCA
manual; the header and column layout of the files written by ORCA 7.0.0 has
not been checked against a real file, and a converter confirms it first.

#### X-ray absorption and emission: `spectra.xas` and `spectra.xes`

`spectra.xas` is an X-ray absorption spectrum (XANES, NEXAFS, pre-edge), and
`spectra.xes` an X-ray emission spectrum (core-to-core lines such as Kα and
Kβ, or valence-to-core). Both are one-dimensional spectra on the shared
payload above, with photon energies in eV on the x axis. They differ in what
the energy means: the energy absorbed in a core excitation, or the energy
emitted when a core hole is filled. Producers **SHOULD** write the `xray`
block, `$defs/XraySpectrumBlock`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `edge` | string | **yes** | The absorption edge (XAS) or the level of the core hole (XES) in IUPAC X-ray notation: `K`, `L1` to `L3`, `M1` to `M5`, `N1` to `N7` or `O1` to `O5`, or one of the unresolved spin-orbit pairs `L2,3`, `M2,3`, `M4,5`, `N2,3`, `N4,5`, `N6,7`, `O2,3`, `O4,5`. | — |
| `element` | string | no | Chemical symbol of the absorbing or emitting element. | — |
| `atom_indices` | integer[] | no | 0-based indices into the structure's `atoms` of the absorbing or emitting atoms whose transitions the spectrum contains, each at most once. | — |
| `core_orbital` | string | no | The core orbital excited (XAS) or holding the hole (XES) in n l notation with an optional j: `1s`, `2p`, `2p3/2`, `3d5/2`. | — |
| `line` | string | no | The emission line or region of an XES spectrum as the producer names it, e.g. `Kα1`, `Kβ1,3`, `Kβ2,5`, `valence-to-core`. | — |
| `intensity` | string | no | What `intensities` holds: `oscillator_strength`, `cross_section_mb`, `normalized` or `arbitrary`. | see below |
| `energy_shift_ev` | number | no | Constant shift already added to every x value and peak position, e.g. to align computed edges with experiment. Absent means not stated, 0 unshifted. | eV |

**Intensities.** `oscillator_strength`, `normalized` and `arbitrary`
intensities are pure numbers, and a declared `y_units` is `dimensionless`.
`cross_section_mb` intensities are cross sections in megabarn
(1 Mb = 10⁻²² m²), a unit the vocabulary of § 4.3 does not name, so `y_units`
is absent. The payload definition encodes both rules, so a contradiction is
`E_PAYLOAD_SCHEMA` (§ 6). Without `xray.intensity`, the y quantity is the one
`y_units` declares, or not stated.

**Lines and states.** A calculation that resolves transitions writes them as
sticks: `frequencies` and `intensities` hold one entry per transition, with
`sampling: lines`, and `broadening` names the line shape a consumer applies.
One that writes an envelope writes the broadened curve with
`sampling: curve` and the `broadening` it applied, and `peaks` may annotate
the transitions under it. A transition that is an excited
state of an `excited_states` section (§ 5.12), as in TDDFT with a restricted
excitation window, CVS-ADC, CVS-EOM-CC or DFT/ROCIS, names the state through
`states_ref` and `peaks[].assignment.state_index`. A ΔSCF transition, the
energy difference of two separately converged states, has no such section:
it is a stick, and its peak's `label` may name the final state. A spectrum
that sums several absorbers lists them in `xray.atom_indices` and names the
absorber of each peak in `assignment.atom_index`.

**Common program outputs.** No vendor field is needed for the outputs below.

* ORCA TDDFT core excitations (`%tddft` with an `OrbWin` donor window or
  `XASLoc`) and DFT/ROCIS (L edges) print, per transition, an energy in cm⁻¹
  and eV and an oscillator strength split into electric dipole, magnetic
  dipole and electric quadrupole parts. A producer writes the eV energies as
  `frequencies`, the total oscillator strength as `intensities` with
  `xray.intensity: oscillator_strength`, and the states as an
  `excited_states` section. The multipole split stays in the program output
  (a later revision may add it). ORCA's XES (the ground-state Kohn-Sham
  orbital approach) prints emission energies and oscillator strengths the
  same way. Shifts applied by `orca_mapspc` or by hand go in
  `energy_shift_ev`.
* Q-Chem core excitations (TDDFT with a restricted excitation window,
  CVS-ADC, CVS-EOM-CCSD) print excitation energies in eV with oscillator
  strengths per state, and its ΔSCF calculations (MOM, SGM) the total
  energies of a ground and a core-excited or core-ionized state, whose
  difference is one stick.
* PySCF TDDFT on a core-valence-separated or restricted occupied window, and
  ΔSCF with the maximum overlap method (`scf.addons.mom_occ`), give
  excitation energies in hartree: the producer converts them to eV, or
  declares `x_units: "hartree"`, and writes the oscillator strengths.

A core-level photoelectron (XPS) binding energy is not an X-ray spectrum
kind in v1. Producers may carry it in `spectra.generic` with `x_units: "ev"`.

#### `spectra.nmr`

Payload: `$defs/NmrSpectrumPayload`, **permissive**. Atom indices (`atom_index`,
`i`, `j`) are 0-based indices into the `atoms` of the archive's structure.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `isotope` | string | no | Observed nucleus, e.g. `"1H"`, `"13C"`. | — |
| `reference` | string | no | Shift reference, e.g. `"TMS"`. | — |
| `solvent` | string | no | Solvent or solvation model, when one was used. | — |
| `chemical_shifts` | object[] | no | One entry per nucleus: `atom_index` (integer ≥ 0, required), `symbol`, `isotropic_shift_ppm` (required), `anisotropy_ppm`, `asymmetry`. | ppm; `asymmetry` dimensionless |
| `shielding_tensors` | object[] | no | One entry per nucleus: `atom_index` (integer ≥ 0), `tensor` (3 × 3), `isotropic_ppm`. | ppm |
| `j_couplings` | object[] | no | One entry per atom pair: `i`, `j` (integers ≥ 0, required), `value_hz` (required), `isotope_i`, `isotope_j`. | Hz |

#### `spectra.epr`

Payload: `$defs/EprSpectrumPayload`, **permissive**. Units are fixed: g-values
are dimensionless; hyperfine and zero-field-splitting parameters are in MHz.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `g_tensor` | object | no | `matrix` (3 × 3), `isotropic` (one third of the trace), `principal` (three principal values). | dimensionless |
| `hyperfine` | object[] | no | One entry per magnetic nucleus: `atom_index` (integer ≥ 0, required), `symbol`, `isotope`, `a_iso_mhz`, `a_tensor_mhz` (3 × 3), `a_principal_mhz` (three values). | MHz |
| `zero_field_splitting` | object | no | `d_mhz` (axial D), `e_mhz` (rhombic E), `tensor_mhz` (3 × 3). | MHz |

A 3 × 3 tensor of either payload is written as three rows in the Cartesian
frame of the structure.

#### `spectra.mossbauer`

Payload: `$defs/MossbauerSpectrumPayload`, **strict**. The parameters of
each resonant site, from which a consumer can draw the spectrum. Units are
fixed by the field names: velocities in mm/s, the hyperfine field in tesla,
the electric field gradient and the contact density in atomic units. The
vocabulary of § 4.3 names neither mm/s, nor tesla, nor the EFG unit
E_h / (e bohr²), so the payload fixes every unit by field name and has no
`units` object, although the contact density's unit has the name
`e_per_bohr3`. Atom indices are 0-based indices into the `atoms` of the archive's
structure.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `isotope` | string | no | Resonant nucleus, mass number first: `57Fe` (when absent), `119Sn`, `151Eu`. | — |
| `reference` | string | no | Reference of the isomer shifts, e.g. `"alpha-Fe, 298 K"`. | — |
| `temperature_k` | number > 0 | no | Temperature the parameters refer to. | K |
| `calibration` | object | no | The linear calibration δ = `alpha` (ρ(0) − `c`) + `beta` that turned each site's contact density into its isomer shift: `alpha` (required), `c` (required), `beta` (0 when absent), `label`. | `alpha` mm/s per e/bohr³; `beta` mm/s; `c` e/bohr³ |
| `sites` | object[] | **yes** | One entry per resonant site, at least one (below). | — |

Each site:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `atom_index` | integer ≥ 0 | **yes** | The resonant atom. | — |
| `symbol` | string | no | Its element symbol. | — |
| `label` | string | no | A site label for display. | — |
| `isomer_shift_mm_s` | number | no | Isomer shift δ relative to `reference`. | mm/s |
| `quadrupole_splitting_mm_s` | number | no | Quadrupole splitting ΔE_Q = (e Q V_zz / 2)(1 + η²/3)^½, signed with V_zz when the sign is known. | mm/s |
| `asymmetry` | number in [0, 1] | no | Asymmetry parameter η = (V_xx − V_yy) / V_zz, with \|V_zz\| ≥ \|V_yy\| ≥ \|V_xx\|. | dimensionless |
| `efg_au` | 3 × 3 | no | Electric field gradient tensor at the nucleus, three rows in the Cartesian frame of the structure. | E_h / (e bohr²) |
| `contact_density_au` | number > 0 | no | Electron density at the nucleus, ρ(0). | e / bohr³ |
| `hyperfine_field_t` | number | no | Magnetic hyperfine field at the nucleus, signed when its direction relative to the electron spin is known. | T |
| `linewidth_mm_s` | number > 0 | no | Full width at half maximum of each Lorentzian line. | mm/s |
| `population` | number in [0, 1] | no | Fraction of the resonant nuclei at this site, the relative area of its subspectrum. When every site gives one, they **SHOULD** sum to 1. | — |

Quantum-chemistry programs give these parameters per nucleus. ORCA's
`%eprnmr` block with `Nuclei = all Fe {rho, fgrad}` prints ρ(0), the EFG
tensor, the quadrupole splitting and η, and the isomer shift follows from a
calibration as above. Other programs, PySCF among them, give ρ(0) as the
density at the nucleus and the EFG from field-gradient integrals. The
producer forms ΔE_Q and η from the EFG eigenvalues and the nuclear quadrupole
moment it used. A validator checks only the payload definition: it does not
recompute δ from `calibration`, ΔE_Q from `efg_au`, or the sum of the
populations.

#### Two-dimensional spectra: `spectra.2d`

`spectra.2d` is a spectrum over two energy axes. Its first use is resonant
inelastic X-ray scattering (RIXS) and resonant X-ray emission (RXES): the
intensity over the energy of the incident photon and either the energy of
the emitted photon or the energy transfer. The kind is **provisional**
(§ 7.5), accepted as such by the maintainer on 2026-12-10 (GOVERNANCE.md,
record of that date). Producers write it once a toolkit release carries it.

| Member | Format | Required | Content |
|---|---|:--:|---|
| `metadata` | JSON | **yes** | `$defs/Spectrum2DPayload`, **strict** (below). |
| `x` | float64 [n_x] | **yes** | The incident photon energies, in eV. |
| `y` | float64 [n_y] | **yes** | The emitted photon energies or the energy transfers, in eV, as `metadata.y_axis.quantity` says. |
| `intensities` | float64 [n_x, n_y] | **yes** | The intensity at each grid node: entry [i, j] is the intensity at (`x`[i], `y`[j]), row-major over (x, y). |

**The grid.** `x` and `y` each hold at least one value, finite and strictly
monotonic, increasing or decreasing; the spacing is free, so a non-uniform
grid needs nothing more. `intensities` **MUST** have the shape
[len(`x`), len(`y`)]. A validator checks the shape from the manifest and
reads the two axes to check their values (§ 6). The grid is binary because a
plane holds 10⁴ to 10⁶ values. The intensities **SHOULD** be finite, and a
validator does not read them; they need not be non-negative, and an
interference plane is signed.

**Units.** Both axes, the shifts and the widths are in eV, fixed by the kind:
the payload has no `units` object and no `x_units`, and a producer converts
other energy units first. The intensities are pure numbers, as `intensity`
says.

**Planes.** The section field `component` (§ 4.1) names the plane:
`total`, the full intensity; `direct`, its direct part; or `interference`,
total minus direct. Absent means `total`, and the schema refuses other
values. The planes of one calculation are separate sections that share one
`group`, one section per component, and **SHOULD** satisfy
total = direct + interference at every node. A validator checks neither the
one plane per component nor the sum.

`$defs/Spectrum2DPayload`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `technique` | string | no | `rixs` or `rxes`, as the producer names the technique. A label only: `y_axis.quantity` says what the y axis is. | — |
| `x_axis` | object | **yes** | The x axis: `quantity` (**required**, `incident_energy`), `energy_shift_ev` and `broadening` (below). | — |
| `y_axis` | object | **yes** | The y axis: `quantity` (**required**, `emission_energy` or `energy_transfer`), `energy_shift_ev` and `broadening`. | — |
| `intensity` | string | **yes** | What `intensities` holds: `arbitrary` (an arbitrary scale) or `normalized` (normalized by the producer). Both are pure numbers. | — |
| `xray` | object | no | The core level, the element and the absorbing atoms, `$defs/XraySpectrumBlock` (*X-ray absorption and emission* above) without its `intensity`, which `intensity` replaces here. | — |
| `states_ref` | string | no | `id` of the `excited_states` section (§ 5.12) whose states are the intermediate or final states of the plane. | — |
| `temperature_k` | number > 0 | no | Temperature the spectrum refers to. | K |

**Axes.** `energy_transfer` is the incident minus the emitted photon energy,
the energy the sample keeps, positive for a loss. `energy_shift_ev` is the
constant shift already added to every value of its axis; absent means not
stated, 0 unshifted. A plane against the emission energy and one against the
energy transfer are two sections, and each says which it is; they may share
a `group`.

**Line shapes.** Each axis's `broadening`, `$defs/Spectrum2DBroadening`,
**strict**, is the line shape already applied along that axis, with the
fields and rules of a one-dimensional `broadening` (*Line shapes* above):
`type` (**required**), `fwhm`, `fwhm_gaussian`, `fwhm_lorentzian` and `eta`,
widths in eV and no `units`. A plane is a sampled function: a consumer
**MUST NOT** broaden it again, and the kind has no `sampling` field.

**Cuts.** A one-dimensional cut through a plane is a section of its own,
not a member of the plane: a slice at one energy of one axis, or the plane
integrated over one axis, drawn against the other axis. Its kind follows
from what its x values are:

* along the emitted photon energy (the incident energy held fixed):
  `spectra.xes`;
* along the incident energy (the y axis held fixed): `spectra.xas`;
* along the energy transfer (the incident energy held fixed):
  `spectra.generic` with `x_units: "ev"`.

The cut is a sampled curve, `sampling: curve`, and names its plane in the
`cut` block, `$defs/SpectrumCut`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `plane_ref` | string | **yes** | `id` of the `spectra.2d` section the spectrum is a cut of. | — |
| `fixed_axis` | string | **yes** | The axis of the plane held fixed: `x` (the incident energy, so the cut runs along y) or `y` (so it runs along the incident energy). | — |
| `type` | string | **yes** | `slice`, the plane at the energy `at_ev` of the fixed axis, or `integrated`, the plane integrated or summed over the fixed axis. | — |
| `at_ev` | number | for `slice` | The energy of the fixed axis at which the slice is taken, on the scale of that axis after its shift. Absent for `integrated`. | eV |
| `range_ev` | number[2] | no | The interval of the fixed axis an `integrated` cut covers, lower bound first. Absent means the whole axis, or not stated. Allowed only for `integrated`. | eV |

A cut **SHOULD** share its plane's `group` and `component`. The
contributions of single final or intermediate states to a cut are further
cut sections with the same `cut` block, each with a `label` that names its
state; the payload has no member for several contributions. A validator
checks that `plane_ref` names a `spectra.2d` section. It does not recompute
a cut from its plane, or check that `at_ev` lies on the fixed axis.

**ORCA.** `orca_mapspc` with `RIXS` or `RIXSSOC`, run on a ROCIS, DFT/ROCIS
or CASSCF/NEVPT2 calculation with `DoRIXS`, writes three planes (total,
direct and interference, `<name>.total_rixs.dat`, `.direct_rixs.dat` and
`.interference_rixs.dat` by the ORCA manual), integrated cuts and cuts at
user-chosen energies. They map to three `spectra.2d` sections of one
`group` with the matching `component`, and to cut sections. **Unconfirmed:**
the column layout of the plane files (x, y, I triples with blank lines
between rows, or a matrix), the header lines of the cut files, which axis
each integrated cut integrates over, and the units the program prints with
its axis options are not in the manual and have not been read off a file
written by ORCA 7.0.0. This kind does not depend on them, and a converter
confirms them on a real file first.

### 5.5 Trajectories, reactions, vibrations

`trajectory`: JSON `metadata` (atom identities, per-frame metadata) + `coords`
`[n_frames, n_atoms, 3]` in Å, plus optional per-frame members (the cell,
velocities, gradients, times, energies, cell volumes, temperatures; below).
`reaction.path` uses the same layout and adds waypoint records
(`{frame_index, label, kind, energy_eh?}`, `kind` ∈
reactant/transition_state/intermediate/product/point). `reaction.waypoints`
carries only annotations and references an existing `trajectory` section via the
section-level `trajectory_ref`. `vibrations`: JSON `metadata` (frequencies in
cm⁻¹) + `displacements` float64 `[n_modes, n_atoms, 3]`. `scan.surface`: JSON
`metadata` + the 1-D coordinate values `axis_a` and `axis_b` + `energies`
`[nA, nB]`, with optional relaxed `geometries`.

**`trajectory` members.** Every binary member is little-endian and C-ordered
(§ 4.2), in the frame order and atom order of `coords`. The per-frame members
are optional and independent: an optimization may carry only `energies`, a
molecular-dynamics run all of them.

| Role | dtype | Shape | Required | Meaning | Unit |
|---|---|---|:--:|---|---|
| `metadata` | JSON | — | **yes** | Atom identities and per-frame metadata (`$defs/TrajectoryMetadataPayload`, below). | — |
| `coords` | float64, or float32 | `[n_frames, n_atoms, 3]` | **yes** | Cartesian position of every atom in every frame. float32 only when `metadata.precision` is `"float32"`. | Å |
| `lattice` | float64 | `[3, 3]` or `[n_frames, 3, 3]` | no | The cell, in the **structure convention**: rows, row `i` the lattice vector of axis `i`, paired with `metadata.pbc[i]`. `[3, 3]` is one cell for every frame; `[n_frames, 3, 3]` one cell per frame (variable-cell, NPT). | Å |
| `velocities` | float64 | `[n_frames, n_atoms, 3]` | no | Velocity of every atom in every frame. | Å / fs |
| `gradient` | float64 | `[n_frames, n_atoms, 3]` | no | The energy **gradient** dE/dR of every atom in every frame, as the `gradient` of a `forces` section (§ 5.10): the forces are its **negative**. The role is named for what it stores, not `forces`, so that the sign cannot be misread. | hartree / bohr |
| `times` | float64 | `[n_frames]` | no | Time of each frame. | fs |
| `energies` | float64 | `[n_frames]` | no | Energy of each frame: the binary form of `metadata.energies`, preferred for long runs. | hartree |
| `cell_volumes` | float64 | `[n_frames]` | no | Volume of the cell of each frame. | Å³ |
| `temperatures` | float64 | `[n_frames]` | no | Instantaneous temperature of each frame. | kelvin |

The schema types these members as `$defs/TrajectoryCoords`,
`$defs/TrajectoryLattice`, `$defs/TrajectoryFrameVectors` (`velocities`,
`gradient`) and `$defs/TrajectoryFrameScalars` (the `[n_frames]` members).
The rules that relate the members to each other are semantic, and a validator
checks them (§ 6):

* **Extents.** `n_frames` and `n_atoms` are the first two extents of
  `coords`. Every per-frame member has `n_frames` as its leading extent, and
  `velocities` and `gradient` have `n_atoms` as their second; a `[n_frames, 3,
  3]` `lattice` has one cell per frame.
* **Precision.** `coords` **MAY** be float32 when `metadata.precision` is
  `"float32"`, which halves the size of a long run; `precision`, when present,
  **MUST** name the dtype of `coords`, and float32 `coords` without it are an
  error. Every other member is float64.
* **Periodicity.** A `trajectory` that carries `lattice` **MUST** carry
  `metadata.pbc`, and a `true` entry of `metadata.pbc` **MUST** be accompanied
  by `lattice`, mirroring the `structure` contract of § 5.1: `pbc` is the
  normative carrier of periodicity, and a row of an aperiodic axis is
  bookkeeping, not a cell edge. A trajectory without `lattice` is molecular.
* **Energies.** When both the binary `energies` and `metadata.energies` are
  present they **MUST** agree within 1e-10 hartree, frame by frame. Producers
  **SHOULD** prefer the binary member for long runs and **MAY** then omit the
  JSON array.
* **Times.** When `times` is absent and `metadata.timestep_fs` is present,
  frame `k` (0-based) is at `k × timestep_fs`. When `times` is present it is
  the time of each frame, whatever `timestep_fs` says.

`trajectory.lattice` is **not** the convention of `reaction.path.lattice`
(columns, bohr); *Lattice conventions* in § 4.3 states both. A validator reads
each in its own convention and never mixes them.

**Sampling example (informative).** A 0.5 fs integrator saving every fifth
step starting at zero has a frame interval of 2.5 fs. If steps 0, 5 and 15
survive, `times` is [0, 2.5, 7.5] fs. Frame index 2 alone does not identify
step 15. For an optimization a converged SCF on a retained frame does not
establish geometry convergence. See the [worked examples](../conformance/book/README.md).

**`reaction.path` members.** A `reaction.path` has the `metadata` and `coords`
of a trajectory, with the same rules, and may carry the per-frame members
`velocities`, `gradient`, `times` and `energies` of the table above, with the
same shapes, units and rules. It carries neither `cell_volumes` nor
`temperatures`, and its cell is its own `lattice` member, below. The
`frame_volumes` and `volume_grid` members carry per-frame volumetric data
(`$defs/Volume4DBinary`, `$defs/VolumeGridPayload`).

**Periodic reaction paths.** `reaction.path` may carry an optional `lattice`
binary member: float64 with shape `[3, 3]` (fixed cell — the common case) or
`[n_frames, 3, 3]` (variable cell), columns = **a, b, c** in **bohr**. Its
**presence is what marks the path periodic** — a `reaction.path` without
`lattice` is unambiguously molecular and renderers must draw no cell. This is
capability detection by member presence, per § 7.1; it does **not** involve a
`qvf_version` bump.
This is **not** the layout or unit of `structure.lattice_vectors` or of
`trajectory.lattice` (rows, Å); see *Lattice conventions* in § 4.3 for the
side-by-side comparison and the conversion.

**`trajectory` `metadata` payload** — schema'd as
`$defs/TrajectoryMetadataPayload` (typed-open), which extends
`$defs/TrajectoryMetadataCommon`, the keys it shares with the `reaction.path`
metadata. It names the atoms, in the atom order of `coords`, through at least
one of `symbols`, `atomic_numbers` and `atoms`; when more than one is present
they **MUST** describe the same atoms. Per-frame arrays are in frame order.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `symbols` | array of strings | one of three | Element symbol of each atom. | — |
| `atomic_numbers` | array of integers ≥ 0 | one of three | Atomic number of each atom. | — |
| `atoms` | array of `{symbol, atomic_number}` (`$defs/TrajectoryAtom`) | one of three | Atom identities as objects. | — |
| `energies` | array of numbers | no | Energy of each frame; equal to the binary `energies` member within 1e-10 hartree when both are present. | Hartree |
| `n_frames` | integer ≥ 0 | no | Number of frames; equals the leading dimension of `coords`. | — |
| `kind` | `"optimization"`, `"irc"`, `"md"`, `"neb"`, `"scan"` or `"custom"` | no | What produced the frames: `md` is molecular dynamics; `scan` covers relaxed and rigid coordinate scans. | — |
| `pbc` | 3 booleans | for a `trajectory` with `lattice` | Per-axis periodicity of the frames, as in the `structure` payload (§ 5.1); absent means molecular. **REQUIRED** when the section carries `lattice`, and a `true` entry requires `lattice`. | — |
| `ensemble` | `"nve"`, `"nvt"`, `"npt"`, `"nph"` or `"custom"` | no | Thermodynamic ensemble of a molecular-dynamics run. | — |
| `timestep_fs` | number > 0 | no | Time between consecutive frames; frame `k` is at `k × timestep_fs` when the section has no `times` member. | fs |
| `precision` | `"float64"` or `"float32"` | no | Precision of `coords`; absent means `float64`. It **MUST** agree with the member's `dtype`; float32 `coords` require `"float32"`. | — |
| `units` | object | no | Declared units (§ 4.3, *Declared units*), keyed by a field of this payload or a member role of the section. The units of this section remain the contract, so a declaration restates them: `energies` `hartree`, `coords` `angstrom`, `times` and `timestep_fs` `fs`, `velocities` `angstrom_per_fs`, `gradient` `hartree_per_bohr`, and for a `trajectory` `lattice` `angstrom`, `cell_volumes` `a3` and `temperatures` `kelvin` (for `reaction.path`, `lattice` `bohr`). | — |

**`reaction.path` `metadata` payload** — schema'd as
`$defs/ReactionPathMetadataPayload` (typed-open), which also extends
`$defs/TrajectoryMetadataCommon`: every field of the `trajectory` table above,
with the same rules except the `pbc` requirement, which belongs to a
trajectory's `lattice` (a reaction path is periodic when it carries its own
`lattice` member), plus:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `waypoints` | array of waypoint records (below) | no | Annotated frames of the path. | — |
| `reaction_coordinate` | array of numbers | no | Value of the reaction coordinate at each frame: the abscissa of an energy profile. | `reaction_coordinate_unit` |
| `reaction_coordinate_label` | string | no | Display label of the reaction coordinate. | — |
| `reaction_coordinate_unit` | string | no | Unit of `reaction_coordinate`, e.g. `"bohr"` or `"rad"`. | — |
| `dim` | integer, 0–3 | no | Number of periodic dimensions, shared by every frame of a periodic path. | — |
| `dim_per_frame` | array of integers, 0–3 | no | Number of periodic dimensions of each frame, for a path whose frames differ; used instead of `dim`. | — |
| `volume_frame_index` | array of integers ≥ 0 | no | For each slab of `frame_volumes`, in order, the 0-based path frame it belongs to, so that volumes can be emitted for a subset of the frames. One entry per slab. | — |
| `volume_label` | string | no | Display label of the per-frame volumes. | — |
| `volume_isovalue` | number | no | Suggested isovalue for the per-frame volumes. | that of the volume data |

The `volume_grid` member that accompanies `frame_volumes` is a grid payload
(§ 5.2, `$defs/VolumeGridPayload`).

**Per-frame volumes and `volume.series`.** The `frame_volumes` and
`volume_grid` members of a `reaction.path` are the older form of a
`volume.series` section (§ 5.2) whose `axis` has `kind: "frame"`, `values`
equal to the path's `volume_frame_index` (or `0, 1, …, n − 1` when it is
absent) and `trajectory_ref` naming the path; `volume_label` corresponds to
the section `label` of the series, and `volume_isovalue` to the `isovalue`
of a section hint (§ 3.4.1). The two forms carry
the same data, `[n, nx, ny, nz]` slabs on one grid. Producers **SHOULD** write
per-frame volumes as a `volume.series` section, which any trajectory or
reaction path can name; both forms remain valid in v1 and neither is
deprecated, so a consumer that reads per-frame volumes **SHOULD** read both.

**Waypoint record** — `$defs/ReactionWaypoint` (strict), used by `reaction.path`
metadata and by `reaction.waypoints`:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `frame_index` | integer ≥ 0 | **yes** | 0-based index of the annotated frame: of the section's own `coords` for `reaction.path`, of the `coords` of the trajectory named by `trajectory_ref` for `reaction.waypoints`. | — |
| `label` | string | **yes** | Display label, e.g. `"TS1"`. | — |
| `kind` | `"reactant"`, `"transition_state"`, `"intermediate"`, `"product"` or `"point"` | **yes** | Role of the frame on the path; `point` marks any other annotated frame. | — |
| `energy_eh` | number | no | Energy of the frame. | Hartree |

**`reaction.waypoints` `waypoints` payload** — schema'd as
`$defs/ReactionWaypointsPayload` (strict):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `waypoints` | array of waypoint records | **yes** | Annotated frames of the referenced trajectory. | — |
| `reaction_coordinate` | array of numbers | no | Value of the reaction coordinate at each frame of that trajectory, in frame order. | — |

**`scan.surface` `metadata` payload** — schema'd as
`$defs/ScanSurfaceMetadataPayload` (typed-open). The axis objects `axis_a` and
`axis_b` are the preferred form. The flat label and unit keys are recognised
alternatives that producers already write; when both forms are present, the
objects take precedence.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `axis_a`, `axis_b` | axis objects (below) | no | The first driven coordinate (along the rows of `energies`) and the second (along its columns). | — |
| `axis_a_label`, `axis_b_label` | string | no | Flat alternatives to `axis_a.label` and `axis_b.label`. | — |
| `coordinate_a_label`, `coordinate_b_label` | string | no | Flat alternatives to `axis_a.label` and `axis_b.label`. | — |
| `coordinate_a_unit`, `coordinate_b_unit` | string | no | Flat alternatives to `axis_a.unit` and `axis_b.unit`. | — |
| `atoms` | array of `{symbol, atomic_number}` | no | Atom identities, in the atom order of `geometries`. | — |
| `energy_unit` | string | no | Unit of the `energies` member; absent means Hartree. | — |
| `units` | object | no | Declared units, as for `trajectory`; the usual keys are the member roles `axis_a`, `axis_b`, `energies` and `geometries`, none of which has a fixed unit. | — |

An axis object (`$defs/ScanSurfaceAxis`, typed-open) carries `label` (string,
required), `unit` (string: the unit of the values in the matching `axis_a` or
`axis_b` binary member, e.g. `"bohr"` or `"rad"`) and `atoms` (the 0-based
indices of the atoms that define the coordinate: two for a distance, three for
an angle, four for a dihedral).

**`vibrations` `metadata` payload** — schema'd as
`$defs/VibrationsMetadataPayload` (typed-open). Per-mode arrays hold one entry
per mode, in the mode order of `displacements`. An **imaginary mode** is
written as a negative frequency whose magnitude is the imaginary wavenumber:
a mode at 512i cm⁻¹ is written `-512.0`. `imaginary`, when present, **MUST**
agree with the sign of `frequencies`.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `frequencies` | array of numbers | **yes** | Harmonic wavenumber of each mode; negative for an imaginary mode. | cm⁻¹ |
| `ir_intensities` | array of numbers | no | IR intensity of each mode. | km·mol⁻¹ |
| `raman_activities` | array of numbers | no | Raman scattering activity of each mode. | Å⁴·amu⁻¹ |
| `reduced_masses` | array of numbers | no | Reduced mass of each mode. | amu |
| `force_constants` | array of numbers | no | Force constant of each mode. | mdyn·Å⁻¹ |
| `symmetry_labels` | array of strings | no | Irreducible-representation label of each mode. | — |
| `imaginary` | array of booleans | no | `true` for an imaginary mode. | — |
| `n_modes` | integer ≥ 0 | no | Number of modes; equals the leading dimension of `displacements`. | — |
| `symbols` | array of strings | no | Element symbol of each atom, in the atom order of `displacements`. | — |
| `displacement_convention` | object | no | Mass weighting and normalization of `displacements` (below). Absent means unspecified. | — |
| `atom_masses_amu` | array of numbers > 0 | no | Mass of each atom, in the atom order of `displacements`: the masses the modes were derived with. | amu |
| `atoms` | array of atoms as in the `structure` payload (`$defs/StructureAtom`) | no | Reference geometry: one atom per atom of `displacements`, in the same order, with Cartesian positions. | Å |
| `anharmonic` | object (`$defs/VibrationsAnharmonic`, **strict**) | no | Anharmonic fundamentals, constants, zero-point energy, and overtone and combination bands (below). | — |

**`vibrations` anharmonic results.** `anharmonic`
(`$defs/VibrationsAnharmonic`, **strict**: the keys below and keys beginning
`x_`) carries the results of an anharmonic treatment of the section's modes:
second-order vibrational perturbation theory (VPT2) and its generalized form,
or a variational method. `frequencies` stays harmonic; the anharmonic values
stand beside it. `method` is required, and so is at least one of
`fundamentals`, `constants`, `bands` and `zpve`.

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `method` | string, **required** | `vpt2`; `gvpt2` (VPT2 with the resonant terms removed and the resonances treated variationally); `vscf`; `vci`; or a producer-defined name beginning `x_`. | — |
| `fundamentals` | (number or null)[n_modes] | Anharmonic fundamental (0 → 1) of each mode; `null` for a mode the method did not treat, and for every imaginary mode. | cm⁻¹ |
| `fundamental_ir_intensities` | (number or null)[n_modes] | Anharmonic IR intensity of each fundamental; `null` where none was computed. | km·mol⁻¹ |
| `constants` | `(number or null)[n_modes][n_modes]` | The anharmonic constants x_ij, a symmetric matrix as rows; `null` for a pair not treated. | cm⁻¹ |
| `zpve` | `{value, units}` | Anharmonic zero-point vibrational energy. | as `units` says |
| `bands` | object[] (`$defs/AnharmonicBand`) | Overtone and combination bands: `modes` (**required**, `{mode_index, quanta}` objects, `$defs/VibrationalQuantum`), `wavenumber_cm` (**required**), `ir_intensity_km_mol` (number or null), `label` (string, e.g. `"2ν3"`). | cm⁻¹, km·mol⁻¹ |
| `resonances` | object[] (`$defs/AnharmonicResonance`) | Resonances treated: `type` (**required**: `fermi`, `darling_dennison` or an `x_` name) and `modes` (**required**, two or more distinct mode indices; for a Fermi resonance the resonant fundamental first: ν_i ≈ ν_j + ν_k is `[i, j, k]`, ν_i ≈ 2ν_j is `[i, j]`). | — |
| `thresholds_cm` | object of numbers | Thresholds the producer applied, by its own names (a Fermi-resonance threshold, a lowest treated frequency). For the record. | cm⁻¹ |

**Mode indices.** Every `mode_index`, every entry of a resonance's `modes`
and the rows and columns of `constants` address the modes of this section:
0-based, in the order of `displacements`, whose leading dimension is n_modes.
A producer that numbers modes otherwise (counting the translations and
rotations, or from 1) maps its numbers to these. The constants follow the
convention E(v) = E₀ + Σ_i ω_i (v_i + ½) + Σ_{i ≤ j} x_ij (v_i + ½)(v_j + ½),
with x_ji = x_ij stored in both places; a producer that prints them in
another convention converts them. A band's `modes` lists each excited mode
once with its number of quanta (an integer ≥ 1), two or more quanta in all:
one mode with two or more is an overtone, two or more modes a combination
band.

A validator checks (§ 6) that `fundamentals` and
`fundamental_ir_intensities` have n_modes entries, that `constants` is
n_modes × n_modes and symmetric (x_ij and x_ji both `null`, or numbers within
1e-6 × max(1, |x_ij|, |x_ji|) cm⁻¹), that every fundamental of a mode with a
negative `frequencies` entry is `null`, that every mode index is below
n_modes, and that a band names each mode once and has two or more quanta.
The rules need n_modes, the leading dimension of the `displacements` shape.

Vibrationally averaged rotational constants, vibration-rotation constants,
centrifugal distortion constants and vibrationally averaged properties are
not part of the block: they are properties of the molecule, not of its
modes, and no consumer asks for them yet.

**`vibrations` displacement convention.** `displacement_convention`
(`$defs/VibrationsDisplacementConvention`, typed-open) says what the stored
`displacements` are. With `L_a` the three values of atom `a` in one mode:

| Field | Value | Meaning |
|---|---|---|
| `mass_weighted` (boolean, required) | `false` | `L_a` is the Cartesian displacement of atom `a`. |
| | `true` | `L_a` is √m_a times the Cartesian displacement; the motion is `L_a / √m_a`. |
| `normalization` (string, required) | `unit_norm` | Σ_a \|L_a\|² = 1. |
| | `unit_max_atom` | the largest \|L_a\| of the mode is 1. |
| | `mass_normalized` | Σ_a m_a \|L_a\|² = 1, m_a in amu; `mass_weighted` **MUST** be `false`. |
| | `none` | the scale has no meaning. |

For `mass_weighted: true` the orthonormal eigenvectors of the mass-weighted
Hessian have `unit_norm`; divided by √m_a they are `mass_normalized`. Producers
**SHOULD** write the field, and `atom_masses_amu` (number[] > 0, one per atom)
with it. `mass_normalized` values are in amu^(−1/2).

Archives without the field are valid and their convention is
**unspecified**: existing producers have written Cartesian displacements
with a largest atomic displacement of 1, Cartesian displacements with unit
norm and unscaled values. A consumer **SHOULD NOT** assume one of them. It may
draw the pattern of motion as Cartesian, scaled for display, and **SHOULD NOT**
derive reduced masses, amplitudes or intensities from it. The default is not
fixed retroactively because that would change the meaning of those archives.

**`vibrations` `hessian_ref`.** A `vibrations` section **MAY** carry the
section field `hessian_ref` (a peer of `members`), the `id` of the `hessian`
section (§ 5.11) its modes were derived from. A validator checks that it
names a `hessian` section (§ 6).

### 5.6 Bands, DOS, and periodic kinds

Each kind below lists its members; each JSON member names the schema
definition its payload conforms to (`$defs/…`), and a validator checks it
against that definition. A payload is **strict** when it allows only the
fields of its table plus vendor keys beginning `x_`, and **typed-open** when the
fields of its table are typed and further keys are allowed. Units are those of
§ 4.3; the *Unit* columns restate them. All indices are 0-based.

#### Spin axis

An array that resolves spin carries it as its **leading** axis, of length
`n_spin` (1 or 2; index 0 is α, 1 is β), as `bands.eigenvalues`
`[n_spin, n_k, n_bands]` always has. Several members also have an older,
lower-rank form without that axis:

| Member | With the spin axis | Lower-rank form (means `n_spin = 1`) |
|---|---|---|
| `bands.projections` | `[n_spin, n_k, n_bands, n_channels]` | `[n_k, n_bands, n_channels]` |
| `bands.occupations` | `[n_spin, n_k, n_bands]` | — |
| `dos.total.dos` | `[n_spin, n_points]` | `[n_points]` |
| `dos.projected.projections` | `[n_spin, n_channels, n_points]` | `[n_channels, n_points]` |
| `dos.coop` / `dos.cohp` `projections` | `[n_spin, n_pairs, n_points]` | `[n_pairs, n_points]` |
| `dos.coop` / `dos.cohp` `integrated` | `[n_spin, n_pairs]` | `[n_pairs]` |

Both forms are legal, and a consumer reads the lower-rank form as `n_spin = 1`.
In a `bands` section a rank-4 `projections` and an `occupations` **MUST** have
the `[n_spin, n_k, n_bands]` extents of `eigenvalues`, and a rank-3
`projections` its `[n_k, n_bands]`; a validator reports a disagreement as
`E_MEMBER_MALFORMED` (§ 6). A producer whose `eigenvalues` have two spin
channels **SHOULD** write `projections` with the spin axis; a rank-3
`projections` beside two spin channels carries one set of weights, which a
consumer **MAY** apply to both. A DOS section with a spin axis also states
`n_spin` (a section field of `dos.total` and `dos.projected`, a field of the
`meta` payload of `dos.coop` and `dos.cohp`), and it **MUST** equal the length
of that axis. For two-component (spinor) bands `n_spin` is 1.

#### `bands`

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `kpath` | JSON, `$defs/KpathPayload` (strict) | **yes** | The path, the Fermi level and the fat-band channels; table below. | — |
| `eigenvalues` | float64 | **yes** | `[n_spin, n_k, n_bands]` band energies on the absolute scale (not shifted by the Fermi level). | eV |
| `projections` | float64, `$defs/BandsProjections` | no | Fat-band weights, `[n_spin, n_k, n_bands, n_channels]` or `[n_k, n_bands, n_channels]`; slice `c` of the last axis belongs to `kpath.channels[c]`. | — |
| `occupations` | float64, `$defs/BandsOccupations` | no | `[n_spin, n_k, n_bands]`: electrons in each state, not weighted by k-point weights (0 to 2 when `n_spin` is 1 and the bands are not spinors, otherwise 0 to 1). | electrons |

Payload `kpath` (`$defs/KpathPayload`, strict; no field is required):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `kpoints` | array of `[3]` numbers | Every k-point of the path in the order of `eigenvalues` axis 1, in fractional reciprocal-lattice coordinates. | — |
| `labels` | array of strings | One label per k-point, parallel to `kpoints`; `""` marks an unlabelled point. | — |
| `segments` | array of segment objects | The straight segments of the path, in path order; table below. | — |
| `fermi` | number | Fermi level, on the scale of `eigenvalues`. | eV |
| `fermi_energy_ev` | number | The same Fermi level under the name the DOS kinds use; equal to `fermi` when both are present. | eV |
| `spinor` | boolean | `true` for two-component (spin–orbit) bands, each band one spinor state. Default `false`. | — |
| `n_spin` | integer, 1 or 2 | Equal to `eigenvalues` axis 0. | — |
| `n_kpoints` | integer ≥ 1 | Equal to `eigenvalues` axis 1. | — |
| `n_bands` | integer ≥ 1 | Equal to `eigenvalues` axis 2. | — |
| `channels` | array of channel objects or strings | One per last-axis slice of `projections`; table below. A string is shorthand for a channel object with only that `label`. | — |
| `title` | string | Display title. | — |
| `units` | object | Optional declaration, field name or member role → unit name, restating the units of this table (§ 4.3, *Declared units*): `fermi`, `fermi_energy_ev` and `eigenvalues` are `ev`. | — |
| `kind`, `version`, `reciprocal_space` | `"bands"`, string, boolean | Informational keys that existing producers write; a consumer needs none of them. | — |

Segment object (`$defs/KpathSegment`, strict; also used by `qpath`):

| Field | Type | Meaning |
|---|---|---|
| `start` | integer ≥ 0 | Index of the segment's first point along the path axis. Absent: the previous segment's `end`, or 0 for the first segment. |
| `end` | integer ≥ 0 | Index of its last point, inclusive. Absent: `start + n_points − 1`. |
| `n_points` | integer ≥ 1 | Number of points on the segment, both ends included. |
| `label_start`, `label_end` | string | High-symmetry labels of the two end points; may be empty. |
| `k_start`, `k_end` | `[3]` numbers | Fractional reciprocal-lattice coordinates of the two end points. |

Consecutive segments therefore share their boundary point, unless the later
one gives an explicit `start`; that is how a path with a jump (`X|U`) is
written.

Channel object (`$defs/DosChannel`, typed-open; also used by the DOS and
phonon payloads below):

| Field | Type | Meaning |
|---|---|---|
| `label` | string, **required** | Display label, e.g. `"Fe-3d"`. |
| `atom` | integer ≥ 0 | Atom index into the `structure` section. Absent: summed over atoms. |
| `l` | integer ≥ 0 | Shell angular momentum. Absent: summed over shells. |
| `m` | integer | Component of a spherical shell, −l to l, as in Appendix A.2. Absent: summed over the shell. |
| `spin` | 0 or 1 | For a channel that is itself spin-resolved, which arises only in a projection without a spin axis. |

Further keys, such as an element `symbol`, are allowed.

#### `dos.total` and `dos.projected`

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `energies` | float64 | **yes** | `[n_points]` energy grid, referenced to E_F at 0. | eV |
| `dos` (`dos.total`) | float64 | **yes** | `[n_points]` or `[n_spin, n_points]`. | states / eV |
| `projections` (`dos.projected`) | `$defs/DOSProjectedProjections` | **yes** | `[n_spin, n_channels, n_points]` or `[n_channels, n_points]`; row `c` belongs to entry `c` of the section's `channels` list. | states / eV |

#### `dos.coop` and `dos.cohp`

Crystal orbital overlap (COOP) and Hamilton (COHP) populations of atom pairs.

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `energies` | float64 | **yes** | `[n_points]` energy grid, referenced to E_F at 0. | eV |
| `projections` | float64 | **yes** | `[n_pairs, n_points]` or `[n_spin, n_pairs, n_points]`: the population curve of each pair. | — |
| `integrated` | float64 | **yes** | `[n_pairs]` or `[n_spin, n_pairs]`: each curve integrated up to E_F. | — |
| `meta` | JSON, `$defs/DosMetaPayload` (typed-open) | **yes** | What the pair axis means; table below. | — |

Payload `meta` (`$defs/DosMetaPayload`, typed-open):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `method` | string | `"coop"` or `"cohp"`, conventionally matching the kind. | — |
| `n_spin` | integer, 1 or 2 | Number of spin channels: the length of the spin axis, or 1 without one. | — |
| `fermi_energy_ev` | number | Absolute Fermi level that `energies` are referenced to. | eV |
| `smearing` | number ≥ 0 | Broadening width. | eV |
| `smearing_type` | string | Broadening function, e.g. `"gaussian"`. | — |
| `pairs` | array | One entry per pair: `[i, j]`, or an object `{i, j, label?, symbol_i?, symbol_j?, distance_ang?}`; `i` and `j` are atom indices. | Å (`distance_ang`) |
| `pair_labels` | array of strings | Display labels, one per pair. | — |
| `channels` | array of channel objects | One per pair, naming its two atoms as `i` and `j`. | — |
| `units` | object | Optional declaration, field name or member role → unit name (§ 4.3, *Declared units*): `fermi_energy_ev` and `energies` are `ev`. | — |

#### `fermi_surface`

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `mesh` | JSON, `$defs/FermiMeshPayload` (strict) | **yes** | The k-point mesh and the cell; table below. | — |
| `energies` | float32 or float64 | **yes** | `[nk1, nk2, nk3, n_bands]`: E(k) − E_F of each band at each grid point. | eV |

Grid point `(i1, i2, i3)` of a uniform mesh lies at the fractional
reciprocal-lattice coordinates `(i1/nk1 + shift[0], i2/nk2 + shift[1],
i3/nk3 + shift[2])`, modulo the reciprocal lattice; without a `shift`, index 0
on every axis is Γ. A producer **SHOULD** write `lattice_vectors` or
`reciprocal_lattice`: without either, a consumer can place the surface only in
fractional coordinates. When both are present they **MUST** agree.

Payload `mesh` (`$defs/FermiMeshPayload`, strict; no field is required):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `shape` | `[3]` integers ≥ 1 | `[nk1, nk2, nk3]`, the first three axes of `energies`. | — |
| `nk1`, `nk2`, `nk3` | integers ≥ 1 | The same three numbers as separate keys, the form existing producers write; equal to `shape` when both are present. | — |
| `shift` | `[3]` numbers | Position of grid point `(0, 0, 0)`, in fractional reciprocal-lattice coordinates. Default `[0, 0, 0]` (Γ-centred). | — |
| `symmetry_expanded` | boolean | `true` when the full mesh was filled by applying symmetry operations to an irreducible set of computed k-points. | — |
| `kpoints` | array of `[3]` numbers | For a mesh that is not uniform: the fractional coordinates of every grid point, entry `(i1·nk2 + i2)·nk3 + i3` for point `(i1, i2, i3)`. Replaces the uniform formula. | — |
| `fermi_energy_ev` | number | Absolute Fermi level that `energies` are referenced to. | eV |
| `n_spin` | integer, 1 or 2 | Number of spin channels of the underlying calculation. | — |
| `band_indices` | array of integers ≥ 0 | Index, in the producer's full band list, of each band along the last axis of `energies`. | — |
| `lattice_vectors` | `[3, 3]` numbers | Real-space cell, rows, in the convention of `structure.lattice_vectors` (§ 4.3). | Å |
| `reciprocal_lattice` | `[3, 3]` numbers | b1, b2, b3 as rows, including the 2π factor: a_i · b_j = 2π δ_ij. | Å⁻¹ |
| `units` | object | Optional declaration, field name or member role → unit name (§ 4.3, *Declared units*): `fermi_energy_ev` and `energies` are `ev`, `lattice_vectors` is `angstrom` and `reciprocal_lattice` is `angstrom-1`. | — |

#### `phonon_bands`

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `qpath` | JSON, `$defs/QpathPayload` (strict) | **yes** | The q-point path; table below. | — |
| `frequencies` | float64 | **yes** | `[n_q, n_modes]` phonon frequencies along the path. | cm⁻¹ |

Payload `qpath` (`$defs/QpathPayload`, strict; no field is required) is laid
out like `kpath`: `kpoints`, `labels`, `segments` (segment objects counting
q-points along `frequencies` axis 0), `channels` (channel objects), `title`
and `units` mean what they mean there, without the electronic fields `fermi`,
`fermi_energy_ev`, `spinor` and `n_spin`; a declared `units.frequencies` is
`cm-1`. It adds:

| Field | Type | Meaning |
|---|---|---|
| `n_kpoints` | integer ≥ 1 | Number of q-points along the path, equal to `frequencies` axis 0 (the name is shared with `kpath`). |
| `n_atoms` | integer ≥ 1 | Number of atoms in the cell. |
| `n_modes` | integer ≥ 1 | Number of phonon branches, 3 · `n_atoms`; equal to `frequencies` axis 1. |
| `has_eigenvectors` | boolean | Whether the section carries mode eigenvectors. |

#### `phonon_dos`

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `meta` | JSON, `$defs/PhononMetaPayload` (typed-open) | **yes** | Counts, broadening and channels; table below. An empty object is valid. | — |
| `frequencies` | float64 | **yes** | `[n_points]` frequency grid. | cm⁻¹ |
| `dos` | float64 | **yes** | `[n_points]` phonon density of states. | states / cm⁻¹ |

Payload `meta` (`$defs/PhononMetaPayload`, typed-open):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `n_atoms` | integer ≥ 1 | Number of atoms in the cell. | — |
| `n_modes` | integer ≥ 1 | Number of phonon branches, 3 · `n_atoms`. | — |
| `smearing` | number ≥ 0 | Broadening width. | cm⁻¹ |
| `smearing_type` | string | Broadening function, e.g. `"gaussian"`. | — |
| `channels` | array of channel objects | Channels of a projected phonon DOS, one per projection row. | — |
| `units` | object | Optional declaration, field name or member role → unit name (§ 4.3, *Declared units*): `frequencies` is `cm-1`. | — |

#### `equation_of_state`

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `volumes` | float64 | **yes** | `[n_points]` cell volumes. | Å³ |
| `energies` | float64 | **yes** | `[n_points]` total energies, parallel to `volumes`. | eV |
| `fit` | JSON, `$defs/EosFitPayload` (strict) | **yes** | The fitted model; table below. | — |

Payload `fit` (`$defs/EosFitPayload`, strict):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `model` | string, **required** | `birch_murnaghan` (third-order Birch–Murnaghan), `murnaghan`, `vinet`, `poirier_tarantola` (third-order Poirier–Tarantola), or `polynomial` (a polynomial E(V), from which the parameters below are derived). | — |
| `V0` | number | Equilibrium volume. | Å³ |
| `E0` | number | Energy at `V0`. | eV |
| `B0` | number | Bulk modulus at `V0`. | GPa |
| `B0_prime` | number | Pressure derivative of the bulk modulus at `V0`. | dimensionless |
| `residual_rms` | number ≥ 0 | Root-mean-square residual of the fit over the points. | eV |
| `n_points` | integer ≥ 0 | Number of points the fit used. | — |
| `pressures_gpa` | array of numbers | Pressure of the fitted model at each volume, parallel to `volumes`. | GPa |
| `energy_unit`, `volume_unit`, `pressure_unit` | string | Informational restatements of eV, Å³ and GPa. | — |

Model-specific values, such as polynomial coefficients, go under `x_` keys.

**DOS section fields.** `dos.total` and `dos.projected` carry their metadata
as optional fields on the section object (§ 4.1), not as members:

| Field | Type | Meaning |
|---|---|---|
| `n_spin` | integer, `1` or `2` | Number of spin channels: `1` spin-unpolarized, `2` spin-polarized. |
| `smearing` | number ≥ 0, eV | Width of the broadening applied to the DOS. |
| `smearing_type` | string | Name of the broadening function, e.g. `"gaussian"`; free text in v1. |
| `fermi_energy_ev` | number, eV | Fermi energy. |
| `n_electrons` | number ≥ 0 | Number of electrons; may be fractional. |
| `channels` | array of objects (`dos.projected` only) | One label object per row of `projections`, in row order. |

A `channels` item may carry `atom` (integer ≥ 0, the 0-based index of the
projected atom in the `structure` section), `l` (integer ≥ 0), `m` (integer),
`spin` (`0` = α/up, `1` = β/down), and `label` (a display string such as
`"O-2p"`). Every item field is optional. An item may carry further fields;
a consumer ignores those it does not understand.

A projected DOS without a channel holds no projected data. A validator
reports a `dos.projected` section whose `channels` is an empty array, or
whose `projections` has a channel axis of length 0 (`[0, n_points]` or
`[n_spin, 0, n_points]`), as the warning `W_DOS_CHANNELS_EMPTY` (§ 6). The
archive stays valid.

**Phonon eigenvectors and projected phonon DOS.** `phonon_bands` may carry an
optional binary member `eigenvectors`, float64 with shape
`[n_q, n_modes, n_atoms, 3]` when the eigenvectors are real or
`[n_q, n_modes, n_atoms, 3, 2]` when they are complex. The last axis of the
complex form holds `[re, im]`, as for complex `wavefunction.gto`
coefficients. The first two axes index the same q-points and modes as
`frequencies`, and the axis of length 3 holds the Cartesian x, y, z
components. The member stores the eigenvectors as the producer computed
them; v1 does not fix their normalization or mass weighting.

`phonon_dos` may carry an optional binary member `projected`, float64
`[n_channels, n_points]`: row c is the phonon DOS projected on channel c,
sampled on the `n_points` values of `frequencies`. The `meta` member then
**SHOULD** carry a `channels` array with one object per row, in row order.
An item has the shape of a `dos.projected` channel, typically
`{"atom": 0, "label": "Mg"}`, with every field optional.

### 5.7 Analysis kinds

`atom_properties`: per-atom scalar and vector results, one binary member per
role; the role list, units and conventions are in the `atom_properties`
subsection below. `bond_orders`: JSON
`{method, pairs: [{i, j, order, distance_ang?, symbol_i?, symbol_j?}]}`.

`citations`: one binary `references` member of UTF-8 BibTeX bytes. `basis.ao`:
a per-AO grid + `ao_metadata` (quantum numbers + provenance) — see
**Appendix A.3** for how a spherical and a Cartesian component are each named.

The JSON payloads of `bonds` (§ 5.1), `bond_orders`, `scf_history`,
`topology.qtaim` and `structure.symmetry` are specified by the `$defs` entries
named below, at the strictness levels defined in § 5.4. Atom indices are
0-based indices into the `atoms` of the archive's structure; those of `bonds`
address the structure § 5.1 assigns (the structure that holds a `bonds`
member, or the one a `bonds` section's `structure_ref` names, else the first
structure).

#### `bonds`

Payload of a `bonds` section's `bonds` member and of a `structure` section's
optional `bonds` member: `$defs/BondsPayload`, **strict**.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `pairs` | object[] | **yes** | One entry per bond. | — |
| `pairs[].i`, `pairs[].j` | integer ≥ 0 | **yes** | The two atoms. | — |
| `pairs[].order` | number ≥ 0 | no | Bond order; absent means 1. | — |
| `pairs[].image` | integer[3] | no | Lattice image of atom `j`; absent means unspecified, `[0, 0, 0]` the same cell (§ 5.1, *Periodic bond images*). | lattice vectors |

#### `bond_orders`

Payload of the `bond_orders` member: `$defs/BondOrdersPayload`, **strict**.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `method` | string | **yes** | Bond-order definition. Lowercase names are recommended: `"mayer"`, `"wiberg"`, `"nbo"`, … | — |
| `pairs` | object[] | **yes** | One entry per atom pair. | — |
| `pairs[].i`, `pairs[].j` | integer ≥ 0 | **yes** | The two atoms. | — |
| `pairs[].order` | number | **yes** | Bond order under `method`; some definitions yield small negative values. | — |
| `pairs[].distance_ang` | number ≥ 0 | no | Interatomic distance. | Å |
| `pairs[].symbol_i`, `pairs[].symbol_j` | string | no | Element symbols of the two atoms. | — |
| `pairs[].image` | integer[3] | no | Lattice image of atom `j`, as for `bonds` (§ 5.1, *Periodic bond images*). | lattice vectors |

#### `scf_history`

Payload of the `iterations` member: `$defs/ScfHistoryPayload`, **strict**.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `iterations` | object[] | **yes** | One record per SCF iteration, in order. | — |
| `iterations[].iter` | integer ≥ 0 | **yes** | Iteration number, as the producer counts them. | — |
| `iterations[].energy_eh` | number | **yes** | Total energy after the iteration. | Hartree |
| `iterations[].delta_e` | number | no | Energy change from the previous iteration. | Hartree |
| `iterations[].diis_error` | number | no | DIIS error norm. | atomic units |
| `iterations[].rms_density_change` | number | no | Root-mean-square change of the density matrix from the previous iteration. | atomic units |
| `converged` | boolean | no | Whether the SCF met its convergence criteria; absent means not stated. | — |

#### `topology.qtaim`

Payload of the `critical_points` member: `$defs/QtaimPayload`, **permissive**
at the root, with typed points.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `points` | object[] | **yes** | Critical points of the electron density. | — |
| `points[].type` | string | **yes** | `bcp` (3,−1), `rcp` (3,+1), `ccp` (3,+3) or `ncp` (3,−3). | — |
| `points[].position` | 3 numbers | **yes** | Cartesian position. | `units.position`, default Å |
| `points[].rho` | number | no | Electron density at the point. | not fixed |
| `points[].laplacian` | number | no | Laplacian of the electron density at the point. | not fixed |
| `points[].ellipticity` | number | no | Ellipticity; meaningful for a `bcp`. | dimensionless |
| `points[].atom_pair` | 2 integers ≥ 0 | no | For a `bcp`: the two atoms it connects. | — |
| `points[].atoms` | integer[] ≥ 0 | no | Atoms the point belongs to, e.g. the nucleus of an `ncp` or the ring atoms of an `rcp`. | — |
| `bond_paths` | object[] | no | Gradient paths joining two nuclei through a `bcp`. | — |
| `bond_paths[].atoms` | 2 integers ≥ 0 | no | The two atoms the path joins. | — |
| `bond_paths[].path` | array of 3-vectors | no | Vertices of the path as a polyline. | `units.position`, default Å |
| `units` | object | no | `position` (unit name of a length): unit of every position. Any other key names the unit of the point field of the same name. Values are unit names (§ 4.3). | — |

**Position unit.** Every position — a point's `position` and every vertex of
a `bond_paths[].path` — is Cartesian, in the unit `units.position` declares.
When `units` or `units.position` is absent, the unit is **ångström**
(`"angstrom"`). This default was chosen to match the `structure` section
(§ 5.1, Å) whose atoms the points overlay. It is **provisional**: it is
subject to maintainer decision 2 ("QTAIM position unit") in
`docs/format_review.md`, and a later revision of this section will record
that decision. Producers **SHOULD** therefore declare `units.position`
explicitly, and a consumer **MUST** read positions in a declared unit. `rho`
and `laplacian` have no fixed unit in v1. Producers **SHOULD** declare them
as `units.rho` and `units.laplacian`, in atomic units `e_per_bohr3` and
`e_per_bohr5` (§ 4.3). A consumer that finds no declaration and does not
know the producer's convention presents them as written.

#### `structure.symmetry`

Payload of the `data` member: `$defs/SymmetryPayload`, **permissive**.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `spacegroup_number` | integer 1–230 | no | Space-group number of the International Tables for Crystallography. | — |
| `international` | string | no | Short international (Hermann–Mauguin) space-group symbol, e.g. `"Fm-3m"`. | — |
| `hall` | string | no | Hall symbol of the space group. | — |
| `point_group` | string | no | Point-group symbol; Schoenflies notation recommended, e.g. `"C2v"`. | — |
| `hermann_mauguin` | string | no | The point group in Hermann–Mauguin notation, e.g. `"mm2"`. | — |
| `operations` | object[] | no | Symmetry operations x′ = R x + t: `rotation` (3 × 3, required), `translation` (three values). | fractional coordinates of the structure's lattice when periodic; Cartesian for a molecule, t zero or absent |
| `wyckoffs` | string[] | no | Wyckoff letter of each atom, in the order of the structure's `atoms`. | — |
| `equivalent_atoms` | integer[] ≥ 0 | no | For each atom, the index of the representative atom of its symmetry-equivalence class. | — |
| `symprec` | number > 0 | no | Distance tolerance of the symmetry search. | Å |
| `space_group_number`, `space_group_symbol` | integer 1–230, string | no | The same quantities as `spacegroup_number` and `international`, under the names some producers write. When both spellings are present they **MUST** agree. | — |
| `source` | `"deposited"` or `"detected"` | no | Where `operations` come from: `deposited`, the operations a structure file records (such as the symmetry-operation list of a CIF) in that file's setting; `detected`, found by a symmetry search at the tolerance `symprec`. Absent means not recorded. | — |
| `sites` | object[] | no | The crystallographic sites the structure was generated from, such as a CIF's asymmetric unit: `position` (three values, required) and `label` (e.g. CIF `_atom_site_label` `"O1"`). | `position`: as `operations` |
| `atom_sites` | object[] | no | One entry per atom: `site` and `operation` (indices into `sites` and `operations`, required) and `translation` (integer[3], absent means `[0, 0, 0]`). See *Site map*. | — |
| `site_tolerance` | number > 0 | no | Largest distance between an atom and the position its `atom_sites` entry generates; absent means 0.01 Å. | Å |

The setting of `operations` is the one `hall` names when `hall` is present.
With `source` `deposited` it is the file's own setting, which need not be the
standard one (`P 1 21/n 1`, an origin choice 1 group): a producer writes the
operations as the file lists them and the Hall symbol of that setting, and
does not transform them.

##### Site map

`sites` and `atom_sites` record where each atom of the structure comes from:
which site of the asymmetric unit, which symmetry operation and which lattice
translation generated it, so that a consumer can name the orbit of a picked
atom, edit a site and all its copies together, and write the asymmetric unit
back out. For atom `k` with entry `{site, operation, translation}`:

```text
x_k = R x_s + t + n,    (R, t) = operations[operation],
                         x_s = sites[site].position,  n = translation
```

in the coordinates `operations` act on: fractional for a periodic structure
(turned Cartesian with `lattice_vectors` to compare with the atom's
`position`), Cartesian Å for a molecule. `n` is 0 along every axis that is not
periodic, so a molecule's translations are zero. A site's `position` is the
one recorded and need not lie in the reference cell; the translation brings
each copy into place. `equivalent_atoms` names a representative atom of each
class but neither the operation nor the translation, and with `source`
`detected` it describes found rather than deposited symmetry; the site map is
the carrier of deposited identity.

* `atom_sites` requires `sites` and `operations`, and has one entry per atom
  of the structure the section describes (its `structure_ref`, else the
  archive's only structure).
* `site` and `operation` name existing entries, and `translation` is
  integer, 0 along every axis that is not periodic.
* The position each entry generates is within `site_tolerance` (default
  0.01 Å) of the atom's `position`.
* A writer that changes atom positions, the cell or the atom count of a
  structure **MUST** rewrite its site map or drop `atom_sites` (and `sites`
  with it); an unchanged map that no longer agrees with the atoms is invalid.
  Occupancy and alternate locations stay on the atoms (§ 5.1).

A validator checks these rules (`E_MEMBER_MALFORMED`, § 6). A payload without
`atom_sites` is unchanged in meaning and validity.

```json
{"source": "deposited", "spacegroup_number": 136, "international": "P4_2/mnm",
 "operations": [{"rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "translation": [0, 0, 0]}, …],
 "sites": [{"label": "Ti1", "position": [0, 0, 0]},
           {"label": "O1", "position": [1.3049, 0.3049, 0]}],
 "atom_sites": [{"site": 0, "operation": 0, "translation": [0, 0, 0]},
                {"site": 0, "operation": 2, "translation": [0, 0, 0]},
                {"site": 1, "operation": 0, "translation": [-1, 0, 0]}, …]}
```

#### `atom_properties`

An `atom_properties` section holds per-atom results as binary members, one per
**role**. Row `i` of every member belongs to atom `i` of the structure the
section describes, and all roles of one section have the same `n_atoms`. A
section carries one or more roles. A **scalar** role is float64 `[n_atoms]`
(`$defs/AtomChargeBinary`); a **vector** role is float64 `[n_atoms, 3]`
(`$defs/AtomVectorBinary`), whose last axis holds the Cartesian components
`x, y, z` in the frame of the structure. The table is the one role list: the
schema, the § 5 table, this table and both reference writers carry the same
names in the same order.

| Role | Shape | Quantity | Unit | Convention |
|---|---|---|---|---|
| `mulliken_charge` | `[n_atoms]` | Mulliken net atomic charge | `e` | Net charge (see below). |
| `loewdin_charge` | `[n_atoms]` | Löwdin net atomic charge | `e` | Net charge. |
| `hirshfeld_charge` | `[n_atoms]` | Hirshfeld (stockholder) net atomic charge | `e` | Net charge. |
| `iao_charge` | `[n_atoms]` | Net atomic charge from the intrinsic atomic orbital (IAO) partition | `e` | Net charge. |
| `spin_population` | `[n_atoms]` | Spin population, α minus β electrons on the atom | electrons | Positive for an excess of α electrons. |
| `cm5_charge` | `[n_atoms]` | Charge Model 5 (CM5) net atomic charge | `e` | Net charge. |
| `chelpg_charge` | `[n_atoms]` | Net atomic charge fitted to the molecular electrostatic potential on the CHELPG grid | `e` | Net charge. |
| `resp_charge` | `[n_atoms]` | Net atomic charge from the restrained electrostatic potential (RESP) fit | `e` | Net charge. |
| `esp_charge` | `[n_atoms]` | Net atomic charge from an unrestrained fit to the electrostatic potential | `e` | Net charge. |
| `nbo_charge` | `[n_atoms]` | Natural population analysis (NPA) net atomic charge of the NBO analysis | `e` | Net charge. |
| `mbis_charge` | `[n_atoms]` | Minimal basis iterative stockholder (MBIS) net atomic charge | `e` | Net charge. |
| `bader_charge` | `[n_atoms]` | Net atomic charge from integrating the electron density over the QTAIM (Bader) basin | `e` | Net charge. |
| `ddec_charge` | `[n_atoms]` | Density-derived electrostatic and chemical (DDEC) net atomic charge | `e` | Net charge. |
| `valence` | `[n_atoms]` | Total valence of the atom | dimensionless | Under the producer's bond-order scheme; `valence − bonded_valence` is the free valence. |
| `bonded_valence` | `[n_atoms]` | Bonded valence: the sum of the bond orders between the atom and every other atom | dimensionless | Under the producer's bond-order scheme. |
| `fukui_plus` | `[n_atoms]` | Condensed Fukui function f⁺ (nucleophilic attack) | dimensionless | f⁺ = p(N+1) − p(N) (see below). |
| `fukui_minus` | `[n_atoms]` | Condensed Fukui function f⁻ (electrophilic attack) | dimensionless | f⁻ = p(N) − p(N−1). |
| `fukui_zero` | `[n_atoms]` | Condensed Fukui function f⁰ (radical attack) | dimensionless | f⁰ = (f⁺ + f⁻) / 2. |
| `dual_descriptor` | `[n_atoms]` | Condensed dual descriptor Δf | dimensionless | Δf = `fukui_plus` − `fukui_minus`. |
| `atomic_energy_eh` | `[n_atoms]` | Energy assigned to the atom by the producer's energy partition | `hartree` | The partition scheme is the producer's. |
| `atomic_volume_bohr3` | `[n_atoms]` | Volume assigned to the atom by the producer's partition | `bohr3` | The partition scheme is the producer's. |
| `nmr_shielding_iso_ppm` | `[n_atoms]` | Isotropic NMR shielding σ of the atom's nucleus | `ppm` | A shielding, not a chemical shift: no reference compound is subtracted. |
| `magnetic_moment` | `[n_atoms, 3]` | Atomic magnetic moment, Cartesian components | μB (Bohr magneton) | A collinear producer puts the moment on the quantisation axis (see below). |
| `force_eh_bohr` | `[n_atoms, 3]` | Energy gradient on the atom, ∂E/∂R, Cartesian components | `hartree` / `bohr` | A gradient, not a force: force = −gradient (see below). |

**Charges.** Every `*_charge` role is a net atomic charge in units of the
elementary charge `e`: the atom's nuclear charge (its effective core charge
where an effective core potential replaces core electrons) minus its electron
population, so a positive value means electron loss. The role name is the
partition scheme. The schemes give different numbers for the same density,
and a consumer **MUST NOT** treat two charge roles as interchangeable.
`spin_population` counts electrons, α minus β, and is positive for an excess
of α electrons.

**Fukui functions.** The condensed Fukui functions are differences of atomic
electron populations. With p_A(M) the electron population of atom A in the
system of M electrons and N the electron count of the system, f⁺_A =
p_A(N+1) − p_A(N), f⁻_A = p_A(N) − p_A(N−1), f⁰_A = (f⁺_A + f⁻_A) / 2, and the
dual descriptor Δf_A = f⁺_A − f⁻_A. All are dimensionless. A producer that
writes `dual_descriptor` together with `fukui_plus` and `fukui_minus` **SHOULD**
write values that satisfy the identity to numerical precision. The population
scheme behind the populations is the producer's and is not named by the role.

**`magnetic_moment`.** The three components are the Cartesian components of
the atomic moment in μB, in the frame of the structure. A collinear
calculation has no spatial spin direction: its producer puts the signed
moment on the quantisation axis, `[0, 0, m]` for the usual z axis, with the
sign convention of `spin_population` (positive for an excess of α electrons).
A non-collinear producer writes the full vector.

**`force_eh_bohr`.** The row of atom `i` is the gradient ∂E/∂R_i of the
energy with respect to the position of atom `i`, in hartree/bohr, the sign
convention of the `gradient` member of the `forces` kind (force = −gradient),
despite the role's name. The role lets a section show per-atom gradients next
to charges; it is a display alias. When a `forces` section for the same
structure is present and its gradient differs from this role, the `forces`
section is authoritative.

**Custom roles.** A producer may add a quantity the list does not provide as
a role named `custom.<name>`, where `<name>` is one or more characters of
`A–Z`, `a–z`, `0–9` and `_`. A custom role is a scalar (float64 `[n_atoms]`) or
a vector (float64 `[n_atoms, 3]`) member, like the listed roles. A section that
has a `custom.*` member **MUST** also have a JSON member `meta`
(`$defs/AtomPropertiesMetaPayload`, **strict**) with one entry per custom role,
keyed by the role name. A validator reports `E_MEMBER_MALFORMED` for a
`custom.*` member that `meta` does not describe, including when the section
has no `meta` member (§ 6). Entries for roles the section does not carry are
ignored. A consumer that does not know a custom role presents its
`description` and `units`, or ignores it. Use a listed role when one fits, and
a vendor kind (§ 7.3) for data that is not per-atom.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `custom.<name>` | object | **yes**, one per custom role | Description of the role of that name. | — |
| `custom.<name>.units` | string | **yes** | Unit of the values, spelled as in § 4.3 where it gives a spelling (for example `e`, `bohr3`, `hartree`, `ppm`); `dimensionless` for a pure number. | — |
| `custom.<name>.description` | string | **yes** | What the quantity is, with any sign convention. | — |
| `custom.<name>.kind` | `scalar` or `vector` | **yes** | `scalar` for a float64 `[n_atoms]` member, `vector` for a float64 `[n_atoms, 3]` member. It **MUST** agree with the member's `shape`. | — |

```jsonc
{
  "custom.born_charge_mean": {
    "units": "e",
    "description": "Trace of the Born effective-charge tensor divided by three.",
    "kind": "scalar"
  }
}
```

### 5.8 `run.record` — self-contained run records

A `run.record` section carries the verbatim artefacts of **one program
invocation**: the input handed to a quantum-chemistry code, the full log/output
it produced, and any auxiliary files. With it, a QVF archive is a
*self-contained record of a calculation* — input, results, and log travel in
one file.

Section fields (peers of `members`, like `volume.difference`'s operands):

| Field | Required | Meaning |
|---|:--:|---|
| `program` | **yes** | The code the input/log belong to (`"vibe-qc"`, `"orca"`, …). Lowercase identifiers recommended. |
| `program_version` | no | Version string of that code. |
| `command` | no | Launch command line, as one string. |
| `exit_status` | no | Integer process exit status. |
| `started_utc` / `finished_utc` | no | ISO 8601 UTC timestamps. |
| `sequence` | no | Ordering index (≥ 0) when an archive carries multiple run records (multi-step workflows: opt → freq → …). |
| `job_ref` | no | Id of the `job.spec` section (§ 5.9) this run executed. A validator checks that it names a `job.spec` section (§ 6). |
| `run_status` | no | Outcome of this run: `"running"`, `"converged"` or `"failed"`, with the meanings of the root `provenance.run_status` (§ 3.2). |

`job_ref` and `run_status` make the runs of a job set (§ 5.9) unambiguous: a
job is pending until a `run.record` names it, and that run's `run_status` is
the job's. In an archive with one `job.spec`, a run record without `job_ref`
executed that job, as before.

`program` is deliberately distinct from the root `source.program` (§ 3.1): the
root identifies the **QVF producer**, which may be a converter or packing tool;
`run.record.program` identifies the code that **actually ran**. For a code
writing its own archives the two coincide.

Members — at least one of `input` / `log` is REQUIRED:

* **`input`** — the verbatim main input, opaque binary bytes that **MUST**
  decode as UTF-8 text. Producers converting from another encoding transcode at
  write time.
* **`log`** — the full log/output of the program, opaque UTF-8 binary bytes.
  A producer that finalizes the archive before its own process ends **SHOULD**
  embed the log as complete as it can be at write time and note any truncation
  in the `files` index (`"truncated": true` on the `log` entry); a packing tool
  working from finished files embeds them whole.
* **`files`** — optional JSON index describing the stored members, schema'd
  as `$defs/RunRecordFilesPayload`: a map from member role to an entry that
  records the member's original file. Every key **MUST** name a member that
  exists in the section (`input`, `log`, or an `attachment.<suffix>`), so the
  index has no vendor keys of its own. An entry is strict: only the fields
  below and vendor keys beginning `x_`.

  | Field | Type | Meaning |
  |---|---|---|
  | `filename` | string | Original file name, without directories. |
  | `description` | string | What the file is, for display. |
  | `media_type` | string | IANA media type of the bytes, e.g. `text/plain` or `chemical/x-xyz`. |
  | `truncated` | boolean | `true` when the stored bytes are not the complete file, e.g. a log embedded before the run ended. |

  No field of an entry is required; producers **SHOULD** give `filename`
  whenever the member was read from a file.
* **`attachment.<suffix>`** — optional auxiliary files (structure includes,
  restart data, …), opaque binary bytes with **no** encoding requirement.
  `<suffix>` matches `[A-Za-z0-9_.-]+`. Describe each in the `files` index.

Producers **SHOULD NOT** duplicate large binary result files (wavefunctions,
volumetric grids) as attachments when a canonical section kind exists for the
data — attachments are for run artefacts, not a bypass of § 5.

A consumer renders `input` and `log` as plain text. Logs can reach tens of MB;
consumers **SHOULD** size-gate rendering (the uncompressed size is available
from the ZIP central directory without reading the member, and from the
member's `size`, § 4.2) and offer the full text on demand.

#### Sharing and sanitisation

A `run.record` embeds its artefacts verbatim, and archives are meant to be
shared. Inputs and logs commonly contain absolute paths, user names, host
names, and scratch-directory locations; `attachment.*` members may contain the
same (in any encoding), and so may the `command` field and the original
filenames recorded in the `files` index. The format does not redact anything:
sanitising such content before an archive is shared is the responsibility of
the producer or of the user. Producers **SHOULD** offer a way to suppress or
redact it — for example, an option to omit the run record or individual
members, or to rewrite paths at write time. The intended mechanism in the
reference toolkit is a `scrub` operation that rewrites such content in an
existing archive and reports each change for review (informative: the
toolkit provides `qvf scrub` with an explicit new output or a dry-run
report; it changes nothing in the format). Root `provenance.hostname` is
deprecated for the same reason (§ 3.2).

### 5.9 `job.spec` — declarative job specification

A `job.spec` section describes the calculation an archive *requests* —
before, and independent of, any results it carries. Together with a
`structure` section (§ 5.1) it makes a QVF archive an executable input: a
runner opens the container, reconstructs the job from the declarative
payload, executes it, and writes the results — and a `run.record` (§ 5.8) —
back into the same container. An archive whose `provenance.run_status`
(§ 3.2) is `"pending"` carries at least one `job.spec` section and the
`structure` sections they run on.

Members:

* **`spec`** — REQUIRED JSON member, schema'd as `$defs/JobSpecPayload`.

The payload:

| Field | Required | Meaning |
|---|:--:|---|
| `job_type` | **yes** | `"molecular"` or `"periodic"` — which class of engine runs the job. A periodic job's geometry carries `pbc`/`lattice_vectors` in the `structure` section; `job_type` selects the runner, it does not restate periodicity. |
| `method` | no | Method identifier (e.g. `"rhf"`, `"rks"`, `"ccsd(t)"`, `"gfn2"`). Producer-neutral lowercase string recommended. Absent means the engine's default. |
| `basis` | no | Basis-set name (e.g. `"def2-svp"`), or `null`: the method takes no basis set (a semiempirical or tight-binding method such as GFN2-xTB). Absent means the engine's default. |
| `functional` | no | Exchange-correlation functional name, for DFT methods, or `null`: the method takes no functional (Hartree–Fock, a correlated wavefunction method, a semiempirical method). Absent means the engine's default. |
| `charge` | no | Net charge, integer. Absent means `0`. Authoritative for the job — a consumer never infers charge from the structure. |
| `multiplicity` | no | Spin multiplicity 2S+1, integer ≥ 1. Absent means `1`. |
| `kpoints` | no | `[n1, n2, n3]` Monkhorst–Pack mesh (integers ≥ 1). Periodic jobs only. |
| `tasks` | no | Ordered list of task identifiers, e.g. `["single_point"]`, `["optimize", "hessian"]`. Absent means a single point. |
| `structure_ref` | no | String: id of the `structure` section (§ 5.1) the job runs on. A validator resolves it to a section of kind `structure` (§ 6). Absent means the archive's only `structure` section; with several `structure` sections and no `structure_ref` the job is ambiguous, and a runner **MUST** refuse it rather than guess. A `structure_ref` on the `job.spec` section object takes precedence over this one (§ 4.1); keep the two equal. |
| `solvation` | no | Object: implicit solvation, below. Absent means none. |
| `dispersion` | no | String: the dispersion correction by its conventional lowercase name, e.g. `"d3bj"`, `"d4"`. Absent means none beyond what the method implies. |
| `relativistic` | no | String: the scalar-relativistic treatment by its conventional lowercase name, e.g. `"zora"`, `"x2c"`, `"dkh2"`. Absent means none. |
| `scf` | no | Object: SCF settings, below. Absent means the engine's defaults. |
| `geometry` | no | Object: geometry-optimisation settings, below. Absent means the engine's defaults. |
| `resources` | no | Object: the resources the job would like, below. Hints, not requirements. |
| `options` | no | Object of additional engine-specific keywords (JSON-safe values). A runner that does not recognize an option **MUST** refuse the job rather than silently drop the option. |

**`null` and absent differ.** `null` states that the method takes no such
input, and a runner **MUST NOT** supply one; an absent key leaves the choice
to the engine, as for `method`. The empty string `""` is a **deprecated**
spelling of `null`, which earlier producers wrote for a semiempirical job's
`basis`: it remains valid, a consumer reads it as `null`, and producers
**SHOULD NOT** write it.

The payload root is open (`additionalProperties: true`) for forward growth,
but producers **SHOULD** put engine-specific keywords under `options`,
keeping the typed top level portable across codes. The four objects below are
strict, each a `$defs` entry of the schema: they carry only the fields listed
and vendor keys beginning `x_`, so an engine keyword has no place in them and
goes under `options`. Every field of them is optional, and an absent field
means the engine's default.

`solvation` (`$defs/JobSpecSolvation`):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `model` | string, non-empty | **yes** | The solvation model by its conventional lowercase name, e.g. `"pcm"`, `"cpcm"`, `"smd"`, `"cosmo"`. |
| `solvent` | string, non-empty | no | The solvent by name, e.g. `"water"`. |
| `epsilon` | number > 0 | no | Static dielectric constant, dimensionless. When given it is the constant the model uses, and `solvent` then only labels it. |

`scf` (`$defs/JobSpecScf`):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `convergence` | number > 0 | Convergence threshold of the SCF energy change. An engine that converges on another measure maps it to its nearest criterion. | hartree |
| `max_iterations` | integer ≥ 1 | Maximum number of SCF iterations. | — |
| `guess` | string, non-empty | The initial guess by its conventional lowercase name, e.g. `"core"`, `"sad"`, `"huckel"`. | — |
| `damping` | number | Damping factor of the density or Fock update. | — |

`geometry` (`$defs/JobSpecGeometry`):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `convergence` | number > 0 | Convergence threshold of the optimisation: the largest Cartesian gradient component. An engine with several criteria applies it to its gradient criterion and keeps its defaults for the others. | hartree/bohr |
| `max_steps` | integer ≥ 1 | Maximum number of optimisation steps. | — |
| `coordinates` | `"cartesian"`, `"internal"` or `"redundant"` | The coordinate system the optimiser steps in. | — |

`resources` (`$defs/JobSpecResources`) are **hints, not requirements**: a
runner uses what it has and may use less, and a run that used other resources
has not failed to honour the spec. What a run actually used is recorded in `provenance` (`n_threads`, `n_mpi_ranks`,
`n_gpus`, `wall_seconds`; § 3.2).

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `n_cores` | integer ≥ 1 | Number of CPU cores to use. | — |
| `memory_mb` | integer ≥ 1 | Memory to use. | megabytes |
| `walltime_s` | number > 0 | Wall-clock time to allow. | s |

A periodic job on a given structure:

```json
{
  "job_type": "periodic",
  "method": "rks", "functional": "pbe", "basis": "pob-tzvp-rev2",
  "structure_ref": "structure",
  "kpoints": [4, 4, 1],
  "tasks": ["optimize"],
  "dispersion": "d3bj",
  "scf": {"convergence": 1e-8, "max_iterations": 100, "guess": "sad"},
  "geometry": {"convergence": 4.5e-4, "max_steps": 50, "coordinates": "redundant"},
  "resources": {"n_cores": 16, "memory_mb": 32000, "walltime_s": 86400}
}
```

A `job.spec` is declarative data, never code. Executing it involves no
evaluation of an embedded program — deliberately distinct from
`run.record.input`, which may be an arbitrary script and is a *record* of
what ran, not a request. A runner **MUST NOT** execute `run.record.input` as
a side effect of opening or running an archive.

Lifecycle: a runner that executes a pending archive updates the same
container (§ 2.3) — result sections are added, a `run.record` is embedded, and
`provenance.run_status` moves to `"converged"` or `"failed"`. The runner also
records what ran, with which resources and when, in `provenance` (`software`,
`git_commit`, `n_threads`, `n_mpi_ranks`, `n_gpus`, `started_utc`,
`finished_utc`; § 3.2). The `job.spec` section is preserved verbatim through
this update, so a settled archive still records what was asked. Multi-step
workflows append further `run.record` sections ordered by their `sequence`
field.

#### Job sets

An archive **MAY** carry several `job.spec` sections, a **job set**: for
example one calculation for each species of a reaction scheme (§ 5.14), or the
same species at several levels of theory. Each `job.spec` section is one job,
independent of the others.

* **Each job names its structure.** In an archive with more than one
  `structure` section, a job without a `structure_ref` is ambiguous, and a
  runner **MUST** refuse it, as above. The section-level `structure_ref`
  (§ 4.1) is the preferred carrier, because a consumer reads it from the
  manifest without opening the payload; a `structure_ref` inside the `spec`
  payload remains valid, the section's takes precedence, and producers
  **SHOULD** keep the two equal.
* **Runs name their job.** A runner executes any subset of the jobs, in any
  order or in parallel. For each job it runs it adds a `run.record` whose
  `job_ref` names the job's section and whose `run_status` gives the job's
  outcome (§ 5.8), and the result sections of that run **SHOULD** carry
  `run_ref` naming the run record and `structure_ref` naming the structure
  (§ 4.1), so that a reader attributes every result to its job. A job that no
  `run.record` names has not run.
* **The set has one status.** `provenance.run_status` summarises the set:
  `pending`, `running`, then `converged` or `failed` (§ 3.2).
* **One refusal does not stop the set.** A runner that refuses or fails one
  job still runs the others it was asked to run, and records the failed one
  with `run_status: "failed"`.

Jobs of a set do not depend on each other. A sequence within one job, such as
an optimisation followed by a frequency calculation on the optimised
geometry, is that job's `tasks` list.

A pending job set with two species, each job naming its structure on the
section object:

```json
"provenance": {"run_status": "pending"},
"sections": [
  {"id": "structure_s1", "kind": "structure", "label": "1", "charge": 0,
   "multiplicity": 1, "members": {"structure": {"path": "…", "format": "json", "sha256": "…"}}},
  {"id": "structure_s2", "kind": "structure", "label": "2", "charge": 0,
   "multiplicity": 2, "members": {"structure": {"path": "…", "format": "json", "sha256": "…"}}},
  {"id": "job_s1_opt", "kind": "job.spec", "structure_ref": "structure_s1",
   "members": {"spec": {"path": "…", "format": "json", "sha256": "…"}}},
  {"id": "job_s2_opt", "kind": "job.spec", "structure_ref": "structure_s2",
   "members": {"spec": {"path": "…", "format": "json", "sha256": "…"}}}
]
```

### 5.10 `forces` — nuclear gradient and stress

A `forces` section carries the first derivatives of the energy at one
geometry: the derivatives with respect to the nuclear positions and, for a
periodic system, the stress. The stored quantity is the **energy gradient**,
not the force: `gradient[a][c]` is ∂E/∂R, the derivative of the energy with
respect to Cartesian coordinate c (0 = x, 1 = y, 2 = z) of atom a. The force
on atom a is the negative of row a, F = −∇E. A consumer that draws forces
**MUST** negate the stored values.

The rows follow the atoms of one `structure` section (§ 5.1), in the order of
its `atoms`, and the Cartesian axes are that structure's. The structure is
the one the section-level `structure_ref` names when the section carries one
(§ 4.1), else the one `meta.structure_ref` names; when neither is given, it
is the archive's `structure` section if the archive has exactly one.
Producers **SHOULD** name the structure whenever the archive has more than
one.

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `gradient` | float64 | **yes** | `[n_atoms, 3]` energy gradient ∂E/∂R; row a belongs to atom a of the structure. | hartree / bohr |
| `stress` | float64 | no | `[3, 3]` stress tensor of a periodic system, σ_ij = (1/V) ∂E/∂ε_ij for the strain ε and the cell volume V, in the Cartesian axes of the structure. It is symmetric, and the pressure is p = −(σ_xx + σ_yy + σ_zz)/3, so a compressed cell has a negative trace. | hartree / bohr³ |
| `meta` | JSON, `$defs/ForcesMetaPayload` (strict) | no | Table below. | — |

Payload `meta` (`$defs/ForcesMetaPayload`, strict; no field is required):

| Field | Type | Meaning |
|---|---|---|
| `structure_ref` | string | `id` of the `structure` section the rows belong to. The section-level `structure_ref` takes precedence when both are present. |
| `method` | string | Method of the energy that was differentiated, e.g. `"rks"`. |
| `convention` | `"gradient"` | What `gradient` holds. `"gradient"`, the energy gradient, is the only value in v1; absent means `"gradient"`. |
| `units` | object (`$defs/DerivativeUnits`) | Declared units: `energy` (`"hartree"`) and `length` (`"bohr"`). v1 fixes both, so a declaration restates them and cannot name another unit. |

A validator checks that `gradient` is `[n_atoms, 3]` and `stress` `[3, 3]`;
when it can resolve the structure, it checks that `n_atoms` is that
structure's atom count, and a `meta.structure_ref` that names no `structure`
section is an unresolved reference (§ 6).

### 5.11 `hessian` — Cartesian second derivatives

A `hessian` section carries the matrix of second derivatives of the energy
with respect to the nuclear Cartesian coordinates at one geometry, from which
harmonic frequencies and normal modes follow; a `vibrations` section names
the Hessian its modes come from through `hessian_ref` (§ 5.5).

`matrix[i][j]` is ∂²E/∂x_i∂x_j, where index i = 3a + c belongs to Cartesian
coordinate c (0 = x, 1 = y, 2 = z) of atom a: the order is x₀, y₀, z₀, x₁,
y₁, z₁, … for N atoms. The atoms and axes are those of the section's
structure, resolved as for `forces` (§ 5.10). The matrix is symmetric; a
producer whose Hessian is not exactly symmetric, as a finite-difference one
is, **SHOULD** write (H + Hᵀ)/2.

| Member | Format | Required | Shape and meaning | Unit |
|---|---|:--:|---|---|
| `matrix` | float64 | **yes** | `[3N, 3N]`, as above. | hartree / bohr²; hartree / (bohr² · amu) when `meta.mass_weighted` is true |
| `meta` | JSON, `$defs/HessianMetaPayload` (strict) | no | Table below. | — |

Payload `meta` (`$defs/HessianMetaPayload`, strict; no field is required, but
a mass-weighted matrix requires `atom_masses_amu`):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `structure_ref` | string | `id` of the `structure` section whose atoms index the matrix, as for `forces`. | — |
| `mass_weighted` | boolean | `true`: the matrix is mass-weighted, element (i, j) divided by √(m_a m_b) for the atoms a and b of i and j, with the masses of `atom_masses_amu`, which is then **required**. Absent means `false`. | — |
| `projected` | boolean | `true`: the rigid-body motions have been projected out of the matrix (translations and, for a non-periodic system, rotations), so their eigenvalues are zero. Absent means `false`: the plain second derivatives. | — |
| `atom_masses_amu` | array of numbers > 0 | Mass of each atom in atom order, N entries: the masses of the mass weighting, or the masses frequencies derived from the matrix are to use. | amu (unified atomic mass unit) |
| `units` | object (`$defs/DerivativeUnits`) | Declared units, as for `forces`: `energy` (`"hartree"`) and `length` (`"bohr"`). | — |

A validator checks that `matrix` is square with an extent divisible by 3,
that `atom_masses_amu` has N entries, and, when it can resolve the structure,
that N is that structure's atom count (§ 6).

### 5.12 `excited_states` — excited states and transition properties

An `excited_states` section carries the electronically excited states of one
calculation, from TD-DFT, CIS, ADC, EOM-CC or any other method that yields a
table of states: their energies, transition properties and dominant orbital
excitations. Every state is a vertical excitation from one **reference
state**, usually the ground state that the archive's `wavefunction.gto` and
`provenance` describe. The section has one member:

| Member | Format | Required | Meaning |
|---|---|:--:|---|
| `states` | JSON, `$defs/ExcitedStatesPayload` (strict) | **yes** | The states and a description of the calculation (tables below). |

Besides the generic fields of § 4.1 (its `structure_ref` names the structure
whose axes the transition dipoles use), the section may carry one field of its
own, a peer of `members`:

| Section field | Type | Meaning |
|---|---|---|
| `wavefunction_ref` | string | `id` of the `wavefunction.gto` section of the reference state. The `from_mo` and `to_mo` of every contribution are rows of its coefficient member. |

Payload `states` (`$defs/ExcitedStatesPayload`, strict):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `states` | array of states (below) | **yes** | The states, in ascending order of `index`. |
| `meta` | object (below) | no | The calculation the states come from. |

Each state (`$defs/ExcitedState`, strict):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `index` | integer ≥ 1 | **yes** | Number of the state, unique within the payload, counted from 1 in the producer's order (normally by increasing energy); the reference state has no entry. Spectrum peaks (§ 5.4), natural transition orbitals (§ 5.3) and transition densities (§ 5.2) name a state by this number. | — |
| `excitation_energy` | `{value, units}` | **yes** | Vertical excitation energy: the energy of the state minus that of the reference state. | producers **SHOULD** write `ev` |
| `total_energy` | `{value, units}` | no | Total energy of the state. | producers **SHOULD** write `hartree` |
| `multiplicity` | integer ≥ 1 | no | Spin multiplicity 2S + 1. | — |
| `symmetry` | string | no | Irreducible representation of the state, e.g. `"B1"`. | — |
| `oscillator_strength` | number ≥ 0 | no | Oscillator strength f of the transition from the reference state. | dimensionless |
| `rotatory_strength_cgs` | number | no | Rotatory strength R of the transition, signed. | 10⁻⁴⁰ esu²·cm² |
| `transition_dipole` | 3 numbers | no | Electric transition dipole moment ⟨0\|μ̂\|n⟩. | e·bohr (atomic units) |
| `transition_magnetic_dipole` | 3 numbers | no | Magnetic transition dipole moment ⟨0\|m̂\|n⟩. | e·ħ/mₑ (atomic units, = 2 μ_B) |
| `contributions` | array (below) | no | The dominant orbital excitations of the state. | — |
| `nto_ref` | string | no | `id` of the `wavefunction.gto` section of the state's hole natural transition orbitals (§ 5.3, *Natural transition orbitals*). | — |
| `density_ref` | string | no | `id` of a `volume.transition_density` section holding the transition density of the state (§ 5.2), or of a `volume.difference` section holding its difference density, the density of the state minus that of the reference state. | — |

The two dipoles are Cartesian vectors in the axes of the section's structure.
The sign of a transition dipole is arbitrary, as is the phase of the state;
f and R are not. In the length gauge f = (2/3) ΔE |μ|², with the excitation
energy ΔE in hartree and the transition dipole μ in atomic units. The
rotatory strength unit is the one quantum-chemistry programs print as
"10⁻⁴⁰ cgs"; the vocabulary of § 4.3 has no name for it, nor for the atomic
unit of the magnetic transition dipole, so this table fixes the units of
these two fields and `meta.units` does not declare them. The electric
transition dipole is in `e_bohr`, which `meta.units.transition_dipole` may
restate.

Each contribution (`$defs/ExcitedStateContribution`, strict):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `from_mo` | integer ≥ 0 | **yes** | The orbital the electron leaves: a 0-based row of the coefficient member of the reference wavefunction. |
| `to_mo` | integer ≥ 0 | **yes** | The orbital the electron enters, indexed the same way. |
| `spin` | `"alpha"` or `"beta"` | no | For an unrestricted reference, the spin channel: `alpha` rows index `mo_coefficients_alpha`, `beta` rows `mo_coefficients_beta`. Absent for a reference with one set of orbitals. |
| `weight` | number | **yes** | Weight of the excitation in the state: the squared amplitude X² (CIS, TDA) or X² − Y² (full TD-DFT, RPA), normalized so that the weights of all excitations of the state sum to 1. A list of the dominant ones sums to a little less. |

Without `wavefunction_ref` the orbital rows refer to the reference calculation
as the producer numbers its orbitals, which a consumer cannot check; producers
**SHOULD** set `wavefunction_ref` whenever they write contributions, and give
`spin` for every contribution of an unrestricted reference. A contribution
without `spin` in an unrestricted reference indexes a row that both
coefficient members have.

Payload `meta` (`$defs/ExcitedStatesMeta`, strict; no field is required):

| Field | Type | Meaning |
|---|---|---|
| `method` | string | The excited-state method, e.g. `"tddft"`, `"cis"`, `"adc2"`, `"eom-ccsd"`. |
| `reference_state` | string | Label of the reference state, e.g. `"S0"`. |
| `n_states` | integer ≥ 0 | Number of states; when present it **MUST** equal the length of `states`. |
| `tda` | boolean | `true`: the Tamm–Dancoff approximation was used. |
| `spin_flip` | boolean | `true`: the states come from a spin-flip calculation. |
| `units` | object | Declared units (§ 4.3), keyed by a field of the states, each value a unit name: `excitation_energy` and `total_energy` restate the `units` of those objects of every state, `oscillator_strength` is `"dimensionless"` and `transition_dipole` is `"e_bohr"`. `transition_magnetic_dipole` and `rotatory_strength_cgs` are not declared (above). |

**Linked sections.** The table of states is the hub of an excited-state
calculation:

* `wavefunction_ref` names the reference `wavefunction.gto` (§ 5.3).
* A state's `nto_ref` names the `wavefunction.gto` section of its hole NTOs;
  that section and its particle partner carry this section's `id` as
  `state_ref` and the state's `index` as `state_index` (§ 5.3).
* A state's `density_ref` names its `volume.transition_density`, which
  carries this section's `id` as `excited_states_ref` and the state's `index`
  as `state_index` (§ 5.2), or a `volume.difference`.
* A one-dimensional spectrum names this section with `states_ref`, and its
  peaks name states by `assignment.state_index` (§ 5.4). A stick UV-Vis
  spectrum derived from the table has one line per state at its excitation
  energy, with the oscillator strength as intensity (`y_units`
  `"dimensionless"`); an ECD stick spectrum uses the rotatory strengths.

A validator checks that the `index` values are unique and ascending, that
`meta.n_states`, when present, equals the number of states, that
`wavefunction_ref` and every `nto_ref` name `wavefunction.gto` sections and
every `density_ref` a `volume.transition_density` or `volume.difference`
section, and, when `wavefunction_ref` names a `wavefunction.gto` section,
that every `from_mo` and `to_mo` is a row of its coefficient member (§ 6).

### 5.13 Property kinds

Four kinds carry properties of the system as a single JSON payload each:
`properties.electric` (electric multipole moments and polarizabilities),
`properties.elastic` (the elastic constants of a periodic system),
`properties.dielectric` (the dielectric tensors, Born charges and
piezoelectric tensor of a periodic system) and `properties.magnetic`
(magnetic response properties, provisional). A section of one of these kinds has
exactly one member, **`properties`**, a JSON member whose payload is **strict**
(§ 5): the keys of its table, and keys that begin with `x_`, are allowed, and
the same holds for every object inside it. No field is required unless its
table says so; a field that is absent was not computed.

Conventions common to the three kinds:

* **Axes.** Cartesian components `x, y, z` are those of the `structure` the
  section describes: the one the section-level `structure_ref` names when the
  section carries one (§ 4.1), else the archive's `structure` section if it has
  exactly one. Producers **SHOULD** name the structure whenever the archive has
  more than one.
* **Matrices** are nested arrays of rows: entry `[i][j]` is row `i`, column
  `j`, with the Cartesian order `x, y, z` for a 3 × 3 matrix. In **Voigt
  notation** the six indices are, in this order, `xx, yy, zz, yz, xz, xy`.
* **Units are fixed**; the tables give them (§ 4.3). The optional `units`
  object of each payload maps a field name to a unit name and may only restate
  the unit that is fixed, as for the other payloads (§ 4.3, *Declared units*).
  Every fixed unit of these payloads has a unit name, compound ones included
  (`debye_angstrom`, `gpa-1`, `c_per_m2`, …; § 4.3).
* **One section, one state.** A section holds the properties of one geometry
  and, for an electric field response, one frequency. A producer with several
  (a static and a dynamic polarizability, say) writes several sections with
  distinct ids and **MAY** tie them together with `group` (§ 4.1).

#### `properties.electric`

Payload `properties` (`$defs/ElectricPropertiesPayload`, strict; at least one
of `dipole`, `quadrupole`, `octupole`, `polarizability` and
`hyperpolarizability` is required):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `origin` | string or `[3]` numbers | Reference point of the multipole moments, with the meaning of `dipole_moment.origin` (§ 3.3): a conventional name (`"center_of_mass"`, `"center_of_nuclear_charge"`, `"origin"`) or an explicit 3-vector. | bohr, for a vector |
| `dipole` | object | `vector` (`[3]` numbers, **required**): the dipole components; `total` (number ≥ 0): its magnitude; `units`: `"debye"`. | debye |
| `quadrupole` | object | `matrix` (3 × 3, symmetric), `traceless` (boolean) and `convention` (`"buckingham"` or `"cartesian"`), **all required**; defined below. | debye · Å |
| `octupole` | object | `tensor` (27 numbers, row-major `[3, 3, 3]`, **required**): element `(a, b, c)` is at index `9a + 3b + c`; `convention` (`"buckingham"` or `"cartesian"`; absent means `"cartesian"`). | debye · Å² |
| `polarizability` | object | `matrix` (3 × 3, **required**): α_ab; `frequency_ev` (number ≥ 0; `0`, the default, is the static polarizability); `isotropic` (number): ⅓ tr α. | atomic units, e² a₀² / E_h; `frequency_ev` in eV |
| `hyperpolarizability` | object | `tensor` (27 numbers, row-major `[3, 3, 3]`, **required**): β_abc; `frequencies_ev` (`[2]` numbers, default `[0, 0]`): the photon energies ω₁, ω₂ of β(−(ω₁ + ω₂); ω₁, ω₂). | atomic units, e³ a₀³ / E_h²; `frequencies_ev` in eV |
| `units` | object | Declared units: `dipole` is `debye`, `origin` is `bohr`, `quadrupole` is `debye_angstrom`, `octupole` is `debye_angstrom2`, `polarizability` is `e2_bohr2_per_hartree` and `hyperpolarizability` is `e3_bohr3_per_hartree2`. | — |

With the charges q_i of the nuclei and of the electrons (the electron's is −e)
at the positions r_i, taken relative to `origin`, the multipole moments are:

* the dipole μ_a = Σ q_i r_a;
* the **Buckingham** quadrupole Θ_ab = ½ Σ q_i (3 r_a r_b − r² δ_ab), which is
  traceless, and the **Cartesian** quadrupole Q_ab = Σ q_i r_a r_b, whose trace
  is Σ q_i r². `traceless` says whether the stored matrix has zero trace: it is
  always `true` for `"buckingham"`, and for `"cartesian"` it says that the
  trace has been removed, Q_ab − ⅓ δ_ab Σ_c Q_cc;
* the **Buckingham** octupole Ω_abc = ½ Σ q_i (5 r_a r_b r_c − r² (r_a δ_bc +
  r_b δ_ac + r_c δ_ab)) and the **Cartesian** octupole Σ q_i r_a r_b r_c.

For a charged system the moments depend on `origin`; for a neutral one the
dipole does not, but the quadrupole does as long as the dipole is non-zero.
The polarizability and hyperpolarizability are the responses of the dipole to a
uniform electric field F: μ_a(F) = μ_a + α_ab F_b + ½ β_abc F_b F_c + …, with
the dynamic versions at the stated frequencies; α is symmetric for a static
field.

**Consistency with the root dipole.** The root block `dipole_moment` (§ 3.3)
stays the canonical place for a bare dipole. When both it and a
`properties.electric` `dipole` are present, the two state one dipole: `vector`
**MUST** equal `vector_debye`, and `total` **MUST** equal `total_debye`, each
within 1e-6 debye, for every field both state. A producer that restates the
dipole **SHOULD** also give the same `origin`; the check compares the dipole
values only. A validator reports a disagreement as `E_ROOT_INCONSISTENT`
(§ 6), located at the section's `properties` member.

#### `properties.elastic`

Payload `properties` (`$defs/ElasticPropertiesPayload`, strict; `stiffness` is
required):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `stiffness` | 6 × 6 numbers, **required** | The stiffness matrix C_IJ = ∂σ_I/∂ε_J in Voigt notation, with the engineering shear strains 2ε_yz, 2ε_xz, 2ε_xy. Symmetric. | GPa |
| `compliance` | 6 × 6 numbers | The compliance matrix S, the inverse of `stiffness`, in the same notation. Symmetric. | GPa⁻¹ |
| `bulk_modulus_gpa` | number | Bulk modulus K. | GPa |
| `shear_modulus_gpa` | number | Shear modulus G. | GPa |
| `youngs_modulus_gpa` | number | Young's modulus E. | GPa |
| `poisson_ratio` | number | Poisson's ratio ν. | — |
| `average` | `"voigt"`, `"reuss"` or `"hill"` | The averaging scheme the four isotropic numbers come from: Voigt (uniform strain, from the stiffness), Reuss (uniform stress, from the compliance) or Hill (the arithmetic mean of the two). Absent means that the scheme is not stated; a producer **SHOULD** state it whenever it writes a modulus, because the schemes differ for an anisotropic crystal. | — |
| `units` | object | Declared units: `stiffness` and the three moduli are `gpa`, `compliance` is `gpa-1`, `poisson_ratio` is `dimensionless`. | — |

A validator checks that `stiffness` and, when present, `compliance` are
**symmetric**: entries `[I][J]` and `[J][I]` differ by at most 1e-6 times the
largest absolute entry of the matrix. A violation is `E_MEMBER_MALFORMED`
(§ 6). The payload carries no positive-definiteness rule: the stiffness of a
mechanically unstable structure is legitimate data.

#### `properties.dielectric`

Payload `properties` (`$defs/DielectricPropertiesPayload`, strict;
`electronic` is required):

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `electronic` | 3 × 3 numbers, **required** | The electronic dielectric tensor ε∞, the high-frequency response with the ions held fixed. | — (relative permittivity) |
| `ionic` | 3 × 3 numbers | The ionic (lattice) contribution to the static dielectric tensor. | — |
| `static` | 3 × 3 numbers | The static dielectric tensor ε₀. | — |
| `born_charges` | array of 3 × 3 numbers | The Born effective charge tensor Z\* of each atom, one per atom in the atom order of the structure: `Z*[i][j]` is the polarization along `i` per unit displacement of the atom along `j` (equivalently the force on the atom along `j` per unit field along `i`), in units of the elementary charge. | e |
| `piezoelectric` | 3 × 6 numbers | The piezoelectric stress tensor e_iα = ∂P_i/∂ε_α, row `i` the polarization component and column α the Voigt strain index, at zero field with the ions relaxed. | C / m² |
| `units` | object | Declared units: `electronic`, `ionic` and `static` are `dimensionless`, `born_charges` is `e`, `piezoelectric` is `c_per_m2`. | — |

Two rules need the payload as a whole, so a validator checks them (§ 6):

* when `electronic`, `ionic` and `static` are all present, `static` **MUST**
  equal `electronic` + `ionic`, entry by entry, within 1e-6;
* when the section's structure resolves (the section-level `structure_ref`,
  else the archive's only `structure`), `born_charges` **MUST** have exactly
  one tensor per atom of it.

A violation of either is `E_MEMBER_MALFORMED`.

#### `properties.magnetic`

Provisional (§ 7.5). Payload `properties` (`$defs/MagneticPropertiesPayload`,
strict; `magnetizability` is required). The block `magnetizability`
(`$defs/Magnetizability`, strict) is the static magnetizability tensor
χ_ab = −∂²E/∂B_a∂B_b at B = 0, the second derivative of the energy with
respect to a uniform magnetic flux density B, in the atomic unit of
magnetizability, e² a₀² / mₑ (unit name `e2_bohr2_per_me`, § 4.3). With this
sign a diamagnetic system has a negative isotropic value.

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `tensor` | 3 × 3, **required** | The total magnetizability tensor, rows and columns x, y, z. | e² a₀² / mₑ |
| `tensor_form` | string, **required** | `"raw"`: the tensor as computed, which may be slightly asymmetric; `"symmetrized"`: its symmetric part (χ + χᵀ) / 2. The parts have the form of the tensor. | — |
| `gauge` | string, **required** | `giao` (gauge-including atomic orbitals, London orbitals), `common_origin` (one gauge origin, `origin`), `igauge` (individual gauges for localized orbitals), `csgt` (continuous set of gauge transformations), or a producer-defined name beginning `x_`. | — |
| `origin` | string or `[3]` numbers | The gauge origin: a conventional name (`"center_of_mass"`, `"center_of_nuclear_charge"`, `"origin"`) or a 3-vector. **Required** for `common_origin`. | bohr, for a vector |
| `convention` | string, **required** | `"minus_d2e_db2"`, the sign convention above; the only value in v1. | — |
| `diamagnetic`, `paramagnetic` | 3 × 3, as a pair | The diamagnetic and paramagnetic parts of a split computed with one gauge origin per orbital set (not with `giao`). | e² a₀² / mₑ |
| `explicit`, `response` | 3 × 3, as a pair | The explicit second-order term (the expectation value of the second field derivative of the Hamiltonian) and the first-order response term (from the perturbed wavefunction), as a calculation with gauge-including orbitals splits χ. | e² a₀² / mₑ |
| `isotropic` | number | ⅓ tr χ. | e² a₀² / mₑ |
| `principal_values` | `[3]` numbers | The eigenvalues of the symmetric part of `tensor`, ascending. | e² a₀² / mₑ |
| `principal_axes` | 3 × 3 | The unit eigenvectors of `principal_values`, one per row. Only with `principal_values`. | — |

`units` (root of the payload) may restate the fixed units:
`magnetizability` is `e2_bohr2_per_me`, `origin` is `bohr`.

**Parts are named by what was computed.** The two pairs are different
splits of one total, and a payload carries at most one of them. `diamagnetic`
and `paramagnetic` are the familiar split of a calculation whose gauge
origin is fixed for each set of orbitals (`common_origin`, `igauge`,
`csgt`); the split depends on the origin, so the payload states it. With
gauge-including atomic orbitals the total is origin-independent but the
split is not the dia/para split: such a calculation reports the explicit
second-order term and the first-order response term, and those are `explicit`
and `response`. A producer **MUST NOT** relabel one split as the other; the
schema refuses `diamagnetic` with gauge `giao`.

Both pairs are 3 × 3 tensors. ORCA 7.0.0 prints the two GIAO terms only as
contributions to the principal values: `mag_DSO` (explicit) and `mag_PSO`
(response) hold one number for each principal value, and they sum to
`mag_Tot`. A converter **MUST NOT** write these as `explicit` and `response`,
nor build tensors from them, because the terms' own off-diagonal elements in
the principal axes are not known. It leaves the pair out and may keep the
numbers under an `x_` key.

A validator checks (§ 6) that a `symmetrized` tensor is symmetric within
1e-6 of its largest absolute entry, that the two members of a pair sum to
`tensor` entry by entry within 1e-6 of the tensor's largest absolute entry,
and that `isotropic` equals ⅓ tr χ within 1e-6 of the tensor's largest
absolute entry; each violation is `E_MEMBER_MALFORMED`. That the principal
values ascend, are the eigenvalues of the tensor, and that the axes are
orthonormal is not checked.

### 5.14 `reaction.scheme` — reaction schemes

A `reaction.scheme` section relates `structure` sections (§ 5.1) as the
reactants, reagents and products of one or more reaction steps, the way a
scheme in a paper does: which species react, what is drawn at the arrow, the
kind of arrow, the conditions written beside it and the yield. It carries the
chemistry of a drawn scheme, not its drawing; the species are the archive's
`structure` sections, with their chemical identity (§ 5.1, *Chemical
identity*), so every reader knows the molecules and their roles without the
program that drew them.

Members:

* **`scheme`** — REQUIRED JSON member, schema'd as
  `$defs/ReactionSchemePayload` (strict).

The section has no kind-specific fields; its generic `label` (§ 4.1) titles
the scheme. An archive **MAY** carry several schemes.

Payload `scheme` (`$defs/ReactionSchemePayload`, strict):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `steps` | array of step objects, at least one | **yes** | The steps of the scheme, in reading order. Steps that share a species form a sequence: the product of one step is a reactant of the next. |

A step (`$defs/ReactionStep`, strict):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `id` | string, `^[A-Za-z0-9_.-]+$` | **yes** | Identifier of the step, unique within the payload. |
| `label` | string | no | Display label of the step, e.g. `"a"` or `"step 2"`. |
| `reactants` | array of participants, at least one | **yes** | The species the step consumes. |
| `products` | array of participants, at least one | **yes** | The species the step forms. |
| `reagents` | array of participants | no | Species drawn at the arrow rather than on either side: reagents, catalysts, solvents drawn as structures. |
| `arrow` | `"forward"`, `"equilibrium"`, `"retrosynthetic"` or `"resonance"` | no | The kind of arrow; absent means `"forward"`. |
| `conditions` | array of strings | no | The text written at the arrow, one entry per line, in reading order, e.g. `["THF, −78 °C", "2 h"]`. |
| `yield_percent` | number, 0 to 100 | no | Yield of the step's products, in percent. |
| `yield_text` | string | no | The yield as printed, e.g. `"87%"`, `">95%"` or `"quant."`; with `yield_percent` it is the display form of that number. |
| `energies` | object (`$defs/ReactionStepEnergies`) | no | The reaction energies of the step with the evidence they were computed from; see *Reaction energies* below. |

A participant (`$defs/ReactionParticipant`, strict):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `structure_ref` | string | **yes** | Id of the `structure` section of the species. |
| `coefficient` | number > 0 | no | Stoichiometric coefficient of the species in the step; absent means 1. |

Every object of the payload may carry vendor keys beginning `x_`.

**Roles are chemical, the arrow is how the step is drawn.** `reactants` are
consumed and `products` formed in the step's forward direction whatever the
arrow, so a quantity of the step such as a reaction energy is always products
minus reactants:

* `forward` — reactants → products.
* `equilibrium` — reactants ⇌ products; the forward direction is the one
  written.
* `retrosynthetic` — products ⇒ reactants: the target, the step's
  `products`, sits at the tail of the arrow and the precursors, its
  `reactants`, at the head. A producer whose drawing records the species by
  their place at the arrow swaps them when it writes a retrosynthetic step.
* `resonance` — reactants ↔ products: two resonance structures of one
  species, at the tail and the head. No reaction takes place; producers
  **SHOULD NOT** write `reagents`, `conditions` or a yield for it.

A species that appears in several steps is one `structure` section named by
each of them. A species without a three-dimensional structure cannot be a
participant, because every participant names a `structure` section; a
producer writes such a reagent into `conditions` instead.

A validator checks (§ 6), reporting `E_REF_UNRESOLVED` for the first rule and
`E_MEMBER_MALFORMED` for the others:

* every `structure_ref` names a `structure` section;
* the step `id` values are unique within the payload;
* within one role of one step, no `structure_ref` occurs twice (a
  coefficient says how many).

#### Reaction energies

A step **MAY** carry `energies`: its reaction energies, products minus
reactants in the step's chemical forward direction, together with the
absolute energy of every participant they were summed from and where each
came from. All objects below are strict: any other key is an error unless it
begins with `x_`.

`energies` (`$defs/ReactionStepEnergies`):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `version` | `1` | **yes** | Version of this shape. An additive revision keeps `1`; an incompatible one takes a new value under a governance decision. A consumer **MUST** ignore an `energies` object of a version it does not know. | — |
| `deltas` | object, at least one of `energy`, `enthalpy`, `gibbs_free_energy` | **yes** | The reaction energies, each `{value_eh, kcal_mol?}` (`$defs/ReactionEnergyDelta`). `energy` is the electronic or total energy of the runs. | — |
| `temperature_k` | number > 0 | with `enthalpy` or `gibbs_free_energy` | Temperature of the thermochemistry, one value for every term. | K |
| `pressure_atm` | number > 0 | with `enthalpy` or `gibbs_free_energy` | Pressure of the thermochemistry, one value for every term. | atm |
| `terms` | array of terms, at least two | **yes** | One term per reactant and product; reagents have none. | — |

A delta (`$defs/ReactionEnergyDelta`): `value_eh` (**required**, hartree) and
`kcal_mol` (optional), equal to `value_eh` × 627.509474, the CODATA 2018
factor.

A term (`$defs/ReactionEnergyTerm`):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `structure_ref` | string | **yes** | The participant: a reactant or product of the step. | — |
| `coefficient` | number ≠ 0 | **yes** | Signed coefficient: minus the participant's `coefficient` for a reactant, plus it for a product (absent there means 1). | — |
| `energy_eh`, `enthalpy_eh`, `gibbs_free_energy_eh` | number | one for each quantity of `deltas` | The participant's absolute value; enthalpy and Gibbs free energy at the step's `temperature_k` and `pressure_atm`. | hartree |
| `method` | object (`$defs/ReactionEnergyMethod`) | **yes** | `program`, `program_version` and `specification`, the complete method of the run (task, method, basis, dispersion, solvation, thermochemistry settings, every option that changes the numbers; no resource settings), e.g. a `job.spec` payload without `resources`. | — |
| `run_ref` | string | one of `run_ref`, `source` | Id of the `run.record` section of this archive the values are results of. | — |
| `job_id`, `run_id` | string | no | The producer's identifiers of the job and of its run. | — |
| `source` | object (`$defs/ReactionEnergySource`) | one of `run_ref`, `source` | The output file the values were parsed from: `name` (its basename), `sha256` (of its bytes), `parser` (name and version, e.g. `"orca-text/1"`), optionally `input_sha256` (the producer's digest of the run's input species and geometry) and `locations` (the line or key of each value, keyed by the term field it fills). | — |

**Rules.** The terms are a complete, explicit account of the sum:

* Each delta's `value_eh` is the sum over the terms of `coefficient` ×
  the term's absolute value, within 1e-8 hartree; its `kcal_mol`, when
  present, is `value_eh` × 627.509474 within 1e-6 relative. Products minus
  reactants holds for every arrow, because roles are chemical: a
  retrosynthetic step's target is a product, and a reaction energy is never
  computed from the drawing.
* The terms name each reactant and product exactly once, with the signed
  coefficient above; a structure that is both reactant and product has one
  term with the net coefficient, or none when that is zero.
* Every term carries the absolute value of each quantity of `deltas`, and all
  terms have the same `method`. Thermal quantities share the step's one
  temperature and pressure.
* A `resonance` step has no `energies`.
* A producer **MUST** write `energies` only for a step balanced in atoms and
  charge with these coefficients, from one selected run per participant whose
  input is that participant's structure, and **MUST NOT** write thermal
  quantities computed with isotope masses the structure does not state.

The values are a producer's parsed evidence, not a scientific acceptance:
nothing here says that a geometry is a minimum or a transition state. A
consumer **MAY** recompute a delta from the terms and **MUST NOT** derive a
reaction energy from absolute values of different methods or conditions. The
output files themselves are kept apart from the scheme, outside the archive or
in the `run.record` a term names.

A validator checks the first four rules, reporting `E_MEMBER_MALFORMED`, and
that every `run_ref` names a `run.record` section, reporting
`E_REF_UNRESOLVED`. Atom and charge balance remain the producer's
responsibility.

A step with its reaction energy at 298.15 K:

```json
{"id": "r1", "reactants": [{"structure_ref": "structure_s1"},
                           {"structure_ref": "structure_s2", "coefficient": 2}],
 "products": [{"structure_ref": "structure_s3"}],
 "energies": {
   "version": 1,
   "deltas": {"energy": {"value_eh": -0.025, "kcal_mol": -15.68773685},
              "gibbs_free_energy": {"value_eh": -0.01}},
   "temperature_k": 298.15, "pressure_atm": 1.0,
   "terms": [
     {"structure_ref": "structure_s1", "coefficient": -1,
      "energy_eh": -100.0, "gibbs_free_energy_eh": -99.98,
      "method": {"program": "ORCA", "program_version": "6.1.0",
                 "specification": {"task": "opt+freq", "method": "r2SCAN-3c"}},
      "job_id": "j1", "run_id": "run1",
      "source": {"name": "s1.out", "sha256": "<64 hex digits>",
                 "parser": "orca-text/1",
                 "locations": {"energy_eh": "line 812",
                               "gibbs_free_energy_eh": "line 1044"}}},
     {"structure_ref": "structure_s2", "coefficient": -2, "...": "..."},
     {"structure_ref": "structure_s3", "coefficient": 1, "...": "..."}
   ]}}
```

A two-step synthesis, the second step an equilibrium with a reagent drawn at
the arrow (the structures are sections of the same archive):

```json
{
  "steps": [
    {"id": "r1", "label": "a",
     "reactants": [{"structure_ref": "structure_s1"},
                   {"structure_ref": "structure_s2", "coefficient": 2}],
     "products": [{"structure_ref": "structure_s3"}],
     "conditions": ["THF, −78 °C", "2 h"],
     "yield_percent": 87, "yield_text": "87%"},
    {"id": "r2", "label": "b", "arrow": "equilibrium",
     "reactants": [{"structure_ref": "structure_s3"}],
     "reagents": [{"structure_ref": "structure_s4"}],
     "products": [{"structure_ref": "structure_s5"}]}
  ]
}
```

### 5.15 `preview` — a picture of the archive

A `preview` section carries a picture of the archive's contents, so that a
file manager, a quick-look panel or a catalogue can show the archive without
understanding any other section.

| Role | Format | Required | Meaning |
|---|---|:--:|---|
| `thumbnail` | opaque binary with `media_type` `image/png` or `image/jpeg` | **yes** | A raster image, the picture a file manager shows. |
| `image` | opaque binary with `media_type` `image/svg+xml`, `image/png` or `image/jpeg` | no | A larger or vector rendering of the same picture, for a preview pane. |

Both members are opaque binary members (§ 4.2) and **MUST** carry their
`media_type` (`$defs/PreviewThumbnail`, `$defs/PreviewImage`): a reader learns
the image type from the manifest and does not sniff the bytes.

* **Which picture.** The picture of the archive is the `thumbnail` of the
  first `preview` section in `sections` order. Further `preview` sections
  **MAY** show parts of the archive and say which with `structure_ref` or
  `group` (§ 4.1).
* **Size.** The longest side of a thumbnail **SHOULD** be between 256 and
  1024 pixels, and the member **SHOULD** be at most 1 MiB, so that a file
  manager reads it cheaply. An already compressed image gains nothing from
  DEFLATE, so a producer **MAY** store both members uncompressed.
* **The bytes are what the type says.** A PNG member begins with the PNG
  signature (bytes `89 50 4E 47 0D 0A 1A 0A`), a JPEG member with `FF D8 FF`,
  and an SVG member is a UTF-8 SVG document.
* **SVG is inert.** An SVG member **MUST** be self-contained: it references no
  external resource (no remote `href`, image, font or style sheet) and
  contains no script or event-handler attribute. A consumer that renders it
  **MUST NOT** run scripts or fetch external resources, whatever the document
  contains.

The picture describes the archive and is not data: a consumer **MUST NOT**
read chemistry from it, and a producer that updates an archive (§ 2.3) so that
the picture no longer matches **SHOULD** replace or remove the `preview`
section.

A validator checks that each member's bytes begin with the signature of its
raster `media_type`, and that an `image/svg+xml` member decodes as UTF-8 and
contains an `<svg` element (§ 6). The `media_type` values themselves are
checked by the JSON Schema.

### 5.16 `energy_decomposition` — energy decomposition analysis

An `energy_decomposition` section carries one energy decomposition analysis: the partition of
the interaction energy of two or more **fragments** into named **terms**. The
kind is general across schemes:
- Ziegler–Rauk EDA and the extended transition state (ETS), including the periodic EDA of slabs and crystals;
- LMO-EDA, GKS-EDA and Kitaura–Morokuma;
- ALMO-EDA;
- symmetry-adapted perturbation theory (SAPT, including functional-group partitions such as F-SAPT);
- the local energy decomposition of coupled-cluster energies (LED);
- many-body expansions.

Every scheme writes the same three things: the fragments, the terms with what
each belongs to, and the additivities the scheme guarantees. A
decomposition into NOCV or COVP orbital pairs adds a table of pairs, whose
deformation densities are `volume.difference` sections (§ 5.2). The kind is
provisional (§ 7.5): it was promoted from the first-party `x_vibeqc.peda`
section by maintainer decision. The orbitals of the pairs are not part of the
kind yet; a later revision may add them as an optional member.

The section has one member:

| Member | Format | Required | Meaning |
|---|---|:--:|---|
| `decomposition` | JSON, `$defs/EnergyDecompositionPayload` (strict) | **yes** | The decomposition (tables below). |

Besides the generic fields of § 4.1, whose `structure_ref` names the structure
the fragments' atom indices address (else the first structure, § 4.1), the
section may carry one field of its own, a peer of `members`:

| Section field | Type | Meaning |
|---|---|---|
| `wavefunction_ref` | string | `id` of the `wavefunction.gto` or `wavefunction.bloch` section of the complete system in its relaxed state. |

Energies are `{value, units}` objects (`$defs/ValueWithUnits`) in one of the
energy units of § 4.3 (`hartree`, `ev`, `kcal_per_mol`, `kj_per_mol`).
Producers **SHOULD** write `hartree`, and **MAY** use the unit they print,
so that a decomposition reads as the program reported it. A consumer
converts units before comparing or adding energies.

Payload `decomposition` (`$defs/EnergyDecompositionPayload`, strict):

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `scheme` | string | **yes** | The partition family: `ziegler-rauk`, `lmo-eda`, `gks-eda`, `kitaura-morokuma`, `almo-eda`, `sapt`, `led`, `many-body`, or an `x_` name. |
| `variant` | string | no | The producer's name of the flavour, e.g. `eda-nocv`, `peda`, `sapt0`, `fisapt0`, `almo-eda2`. |
| `method` | object (`$defs/DecompositionMethod`) | no | `method`, `functional`, `basis`, `dispersion`: strings, lowercase as in `provenance`. |
| `fragments` | object[] (`$defs/DecompositionFragment`) | **yes** | At least two interacting fragments, then any sub-fragments (below). Other fields name a fragment by its 0-based index in this array. |
| `energies` | object | no | `system`: the energy of the complete system. The energies of the fragments are on the fragments. |
| `terms` | object[] (`$defs/DecompositionTerm`) | **yes** | The energy terms (below). Other fields name a term by its 0-based index in this array. |
| `sum_rules` | object[] (`$defs/DecompositionSumRule`) | no | The additivities that hold between the terms (below). |
| `orbital_pairs` | object (`$defs/DecompositionOrbitalPairs`) | no | The NOCV or COVP pairs (below). |
| `periodic` | object (`$defs/DecompositionPeriodic`) | no | The k-point sampling of a periodic decomposition (below). |
| `notes` | string | no | Free text for people. |

**Fragments** (`$defs/DecompositionFragment`, strict). An **interacting fragment** has
no `parent`. The interacting fragments are disjoint, and there are at least
two of them. They need not cover every atom: atoms in none of them are an
environment that the decomposition does not split. A **sub-fragment** names
the interacting fragment it subdivides in `parent`, and its atoms are a
subset of the parent's. Sub-fragments express a partition finer than the
interacting fragments, such as the functional groups of an F-SAPT analysis.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `label` | string | **yes** | Display name, e.g. `"H2O"`. |
| `atoms` | integer[] | **yes** | 0-based indices into the atoms of the section's structure, unique. |
| `parent` | integer | no | Index of the fragment this one subdivides. |
| `charge` | integer | no | Net charge, in units of e. |
| `multiplicity` | integer ≥ 1 | no | Spin multiplicity 2S + 1. |
| `spin_flip` | boolean | no | True when the fragment enters the decomposition with the spins of its unpaired electrons reversed, as for one radical of an electron-sharing bond. |
| `basis` | string | no | `own` (the fragment's own functions), `supersystem` (the functions of the complete system on ghost atoms: counterpoise), or an `x_` name. |
| `region` | string | no | `name` of a region of the section's structure (§ 5.1, *Named atom regions*) that this fragment is. `atoms` stays required and **MUST** equal the region's `atoms` as a set. |
| `state` | string | no | Free-text description of the fragment state used, e.g. a prepared occupation. |
| `energy` | `{value, units}` | no | Energy of the fragment in the state the decomposition starts from. |

**Terms** (`$defs/DecompositionTerm`, strict). Each term has a `name` and an `energy`.
Three optional fields say what the term belongs to: the whole interaction,
one fragment, a pair of fragments, or a part of another term.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `name` | string | **yes** | A term name of the table below, or an `x_` name for a term of the producer's own. |
| `energy` | `{value, units}` | **yes** | The energy of the term. |
| `fragments` | integer[] | no | Absent: a term of the whole interaction. One index: a term of one fragment, such as its `preparation`. Two: a pair term, such as the pair electrostatics of a local energy decomposition. More: an n-body term. |
| `directed` | boolean | no | True when `fragments` is an ordered [donor, acceptor] pair, as for the charge transfer from one fragment to another. Without it the order of `fragments` carries no meaning. |
| `spin` | string | no | `alpha` or `beta`, for a term the producer resolves by spin. |
| `parent` | integer | no | Index of the term this one is a part of, e.g. a SAPT order within `electrostatic`. |
| `order` | string | no | The perturbation order or level as the producer writes it, e.g. `"(10)"` or `"(20),r"`. |
| `label` | string | no | The producer's own name of the term, for display, e.g. `"Pauli Repulsion"`. |

The combination of `name`, `fragments` (compared as a set unless `directed`),
`spin` and `parent` is unique within a payload. Exactly one term is the
**interaction**: `name` `interaction`, without `fragments`, `spin` or
`parent`. It is the energy being decomposed, the energy of the complete
system minus the energies of the interacting fragments, with or without
their preparation, as the scheme defines it. A local energy decomposition
without monomer calculations reports the sum of the inter-fragment energies,
which excludes the electronic preparation of the fragments; a producer says so
in `notes` or adds the `preparation` terms.

| Term name | Meaning |
|---|---|
| `interaction` | The interaction energy being decomposed. |
| `electrostatic` | Classical electrostatic interaction of the unperturbed fragment charge densities. |
| `pauli` | Pauli (exchange) repulsion of the antisymmetrised fragment product, as Ziegler–Rauk schemes define it: in Kohn–Sham schemes it includes the exchange–correlation change of the frozen state. |
| `exchange` | Exchange energy: the LMO-EDA exchange, or the first-order exchange of SAPT. |
| `repulsion` | The repulsion part of LMO-EDA (`exchange` + `repulsion` corresponds to a Ziegler–Rauk `pauli`). |
| `orbital` | Orbital interaction (relaxation from the frozen to the final state): Ziegler–Rauk and ETS. |
| `polarization` | Intra-fragment relaxation in the field of the other fragments (ALMO-EDA, Kitaura–Morokuma, LMO-EDA). |
| `charge_transfer` | Inter-fragment orbital relaxation; with `directed`, from `fragments[0]` to `fragments[1]`. |
| `induction` | SAPT induction. |
| `dispersion` | Dispersion: an empirical correction (D3, D4), SAPT dispersion, or the dispersion part of a correlated decomposition. |
| `exchange_induction` | SAPT exchange–induction. |
| `exchange_dispersion` | SAPT exchange–dispersion. |
| `delta_hf` | The SAPT δHF correction of higher-order induction. |
| `preparation` | Energy to bring a fragment from its ground state into the state it enters the decomposition in (geometric strain plus electronic preparation). |
| `frozen` | Frozen-density interaction, as one term (ALMO-EDA). |
| `exchange_correlation` | Exchange–correlation part of a term, e.g. ORCA's ΔE⁰(XC). |
| `correlation` | Correlation contribution of a correlated decomposition (LED, double hybrids). |
| `reference` | Contribution of the reference determinant of a correlated decomposition (LED). |
| `coupling` | A coupling or remainder term, e.g. the Kitaura–Morokuma mixing term. |
| `kinetic` | Kinetic-energy part of a term, e.g. ΔT⁰ of the Pauli or steric term, or the kinetic part of the orbital term (ADF, BAND). |
| `coulomb` | Coulomb (electrostatic-potential) part of a term other than the classical `electrostatic` interaction, e.g. the Pauli Coulomb term of ADF. |
| `residual` | A numerical remainder the producer prints so that its terms add up, e.g. ADF's "Residu". |

**Sum rules** (`$defs/DecompositionSumRule`, strict). Schemes differ in what adds up
to what: a Ziegler–Rauk interaction is `electrostatic` + `pauli` + `orbital`
+ `dispersion`, a SAPT order is the sum of its corrections, and the pair
terms of a local energy decomposition add up to its interaction. Consumers
**MUST NOT** assume an additivity that the payload does not declare. A
producer states each one it guarantees:

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `total` | integer | **yes** | Index of the term the parts add up to. |
| `parts` | integer[] | **yes** | Indices of the terms whose energies add up to the energy of `total`. |
| `tolerance` | `{value, units}` | no | Largest allowed \|total − Σ parts\|, not negative. Absent: 1e-6 hartree, enough for energies printed to six decimals. |

**Orbital pairs** (`$defs/DecompositionOrbitalPairs`, strict). The table of an ETS-NOCV
or ALMO-COVP analysis:

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `type` | string | **yes** | `nocv` (natural orbitals for chemical valence, the eigenvectors of the deformation density), `covp` (complementary occupied–virtual pairs), or an `x_` name. |
| `eigenvalue_convention` | string | **yes** for `nocv` | `per_spin`: the eigenvalue of one spin channel's deformation density, as ADF and BAND print it (a restricted pair moves 2ν electrons); `spin_summed`: the eigenvalue of the total deformation density. |
| `threshold` | number ≥ 0 | no | The smallest eigenvalue listed. |
| `total` | `{value, units}` | no | The sum of the energies of all pairs, listed or below `threshold`: for NOCVs, the ETS estimate of the `orbital` term. |
| `pairs` | object[] | **yes** | The listed pairs (`$defs/DecompositionOrbitalPair`, below). |

| Pair field | Type | Required | Meaning |
|---|---|:--:|---|
| `index` | integer ≥ 1 | **yes** | Number of the pair within its spin channel, unique per spin, usually in order of descending eigenvalue. |
| `spin` | string | no | `restricted` (absent means this: the energy covers both spins), `alpha` or `beta`. |
| `eigenvalue` | number ≥ 0 | **yes** | The magnitude \|ν\| of the ±ν eigenvalue pair, in electrons, by `eigenvalue_convention`. |
| `energy` | `{value, units}` | **yes** | Orbital-interaction energy of the pair, negative when it stabilises. |
| `donor`, `acceptor` | integer | no | Fragment indices, for pairs that have a direction (COVP). |
| `kpoint_eigenvalues` | number[] | no | Per k-point of `periodic.kpoints`, in its order: the eigenvalue of the pair at that k-point. |
| `kpoint_energies` | number[] | no | Per k-point: the weighted energy contribution, in the units of `energy`, summing to `energy`. |
| `density_ref` | string | no | `id` of the `volume.difference` section holding the deformation density of the pair. |
| `label` | string | no | Display label, e.g. `"σ donation"`. |

The deformation density Δρₖ of a NOCV pair is −νₖ|ψ₋ₖ|² + νₖ|ψ₊ₖ|²,
positive where the pair accumulates charge. A `volume.difference` section
holding it names its decomposition with `decomposition_ref`, `decomposition_role: "orbital_pair"`,
`pair_index` and `pair_spin` (§ 5.2).

**Periodic decompositions** (`$defs/DecompositionPeriodic`, strict). The section's structure is periodic.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `kpoints` | object (`$defs/BlochKpointsPayload`) | **yes** | The k-points and weights, as in `wavefunction.bloch` (§ 5.3.1). |
| `mesh` | integer[3] | no | Monkhorst–Pack mesh dimensions, when the k-points are one. |
| `orbital_pairs_gamma_only` | boolean | no | True when the orbital pairs were computed at Γ only while the energies use all k-points. |

A Ziegler–Rauk decomposition with NOCV pairs (water dimer, PBE-D3(BJ), two
pairs listed):

```json
{
  "scheme": "ziegler-rauk",
  "variant": "eda-nocv",
  "method": {"method": "rks", "functional": "pbe", "basis": "tz2p", "dispersion": "d3bj"},
  "fragments": [
    {"label": "H2O donor", "atoms": [0, 1, 2], "charge": 0, "multiplicity": 1, "basis": "own"},
    {"label": "H2O acceptor", "atoms": [3, 4, 5], "charge": 0, "multiplicity": 1, "basis": "own"}
  ],
  "terms": [
    {"name": "interaction", "energy": {"value": -0.008043, "units": "hartree"}},
    {"name": "electrostatic", "energy": {"value": -0.012541, "units": "hartree"}},
    {"name": "pauli", "energy": {"value": 0.013198, "units": "hartree"}},
    {"name": "orbital", "energy": {"value": -0.007343, "units": "hartree"}},
    {"name": "dispersion", "energy": {"value": -0.001357, "units": "hartree"}}
  ],
  "sum_rules": [{"total": 0, "parts": [1, 2, 3, 4]}],
  "orbital_pairs": {
    "type": "nocv", "eigenvalue_convention": "per_spin",
    "total": {"value": -0.007301, "units": "hartree"},
    "pairs": [
      {"index": 1, "eigenvalue": 0.0451, "energy": {"value": -0.004902, "units": "hartree"},
       "density_ref": "nocv_1"},
      {"index": 2, "eigenvalue": 0.0168, "energy": {"value": -0.001093, "units": "hartree"}}
    ]
  }
}
```

A SAPT0 decomposition names the corrections of each order as parts of the
four SAPT terms:

```json
"terms": [
  {"name": "interaction", "energy": {"value": -0.007830, "units": "hartree"}},
  {"name": "electrostatic", "energy": {"value": -0.013370, "units": "hartree"}},
  {"name": "exchange", "energy": {"value": 0.013610, "units": "hartree"}},
  {"name": "induction", "energy": {"value": -0.003900, "units": "hartree"}},
  {"name": "dispersion", "energy": {"value": -0.004170, "units": "hartree"}},
  {"name": "x_ind20r", "parent": 3, "order": "(20),r", "label": "Ind20,r", "energy": {"value": -0.004500, "units": "hartree"}},
  {"name": "exchange_induction", "parent": 3, "order": "(20),r", "energy": {"value": 0.002400, "units": "hartree"}},
  {"name": "delta_hf", "parent": 3, "energy": {"value": -0.001800, "units": "hartree"}}
],
"sum_rules": [{"total": 0, "parts": [1, 2, 3, 4]}, {"total": 3, "parts": [5, 6, 7]}]
```

How the output of ADF, BAND, ORCA, Psi4, CP2K and vibe-qc maps onto this payload
is shown, informatively, in `docs/energy_decomposition_producers.md`.

A local energy decomposition of three fragments lists pair terms
(`"fragments": [0, 1]`, …) and the `preparation` of each fragment
(`"fragments": [0]`, …), with a sum rule from those terms to the
interaction.

### 5.17 Powder diffraction

Two kinds carry powder diffraction: `diffraction.powder`, one pattern as a
series, and `diffraction.reflections`, the reflection table of a calculated
pattern. Both are **provisional** (§ 7.5), accepted as such by the
maintainer on 2026-12-09 (GOVERNANCE.md, record of that date). Producers
write them once a toolkit release carries them. Each has one JSON member with a **strict** payload
(§ 5.4): only the listed keys and keys that begin with `x_`, at the root and
in every listed object.

The kinds record what a pattern is, not what it means. They carry no peak
search, indexing, phase identification or refinement result: a producer that
has one keeps it in its vendor namespace until a kind exists for it.

**Units.** Lengths are in Å, angles in degrees, and scattering vectors in
Å⁻¹. The x unit of a pattern follows from `axis.quantity`, and every other
unit from the field name (`_angstrom`, `_deg`, `_k`), so neither payload has
a `units` object. The vocabulary of § 4.3 names all three units (`angstrom`,
`degree`, `angstrom-1`), but one quantity has one unit here, so there is
nothing to declare.

#### `diffraction.powder`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `pattern` | JSON | **yes** | `$defs/DiffractionPowderPayload`, **strict**. |

The section's `structure_ref` (§ 4.1) names the structure a calculated
pattern was calculated from, or the structure a measured pattern is compared
with. A calculated pattern **SHOULD** carry it. Several patterns of one
structure, such as a measured and a calculated one, are several sections.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `origin` | string | **yes** | `measured` (recorded on a sample) or `calculated` (from a structure model). | — |
| `radiation` | object | **yes** | The radiation, `$defs/DiffractionRadiation` (below). | — |
| `axis` | object | **yes** | What `x` holds: `quantity` (**required**: `two_theta`, `q` or `d`) and `zero_shift_deg` (number, 2θ axis only): the constant zero-shift correction already added to every `x` value; absent means not stated, 0 uncorrected. | `zero_shift_deg` in degrees |
| `intensity` | object | **yes** | What `intensities` holds: `convention` (**required**: `counts`, `counts_per_second`, `normalized` or `arbitrary`); `normalization` (`maximum` or `area`, **required** for `normalized` and absent otherwise): the largest intensity, or the integral over `x`, equals `normalization_value` (number > 0, 1 when absent); `background_subtracted` (boolean; absent means not stated). | — |
| `x` | number[] | **yes** | The x values, at least one, in ascending order by preference. | `two_theta`: degrees; `q`: Å⁻¹; `d`: Å |
| `intensities` | number[] | **yes** | The intensity at each x value. | as `intensity.convention` |
| `uncertainties` | number[] ≥ 0 | no | Standard uncertainty (one estimated standard deviation) of each intensity. | as `intensities` |
| `processing` | object | no | `state` (**required**: `raw` or `processed`) and `steps`, **required** for `processed` and absent for `raw`: the steps in the order applied, each `type` (**required**: `background_subtraction`, `smoothing`, `kalpha2_stripping`, `scaling`, `zero_shift`, `rebinning`, `axis_conversion`, `absorption_correction`, `lorentz_polarization_correction` or `other`) and `description`. | — |
| `source` | object | for `measured` | Where a measured pattern comes from, `$defs/DiffractionSource` (below). | — |
| `calculation` | object | no | The assumptions of a calculated pattern, `$defs/DiffractionCalculation` (below). Not allowed in a measured pattern. | — |
| `temperature_k` | number > 0 | no | Temperature of the sample, or the temperature the calculation refers to. | K |

`x`, `intensities` and, when present, `uncertainties` **MUST** have the same
length. JSON Schema cannot express this rule, so a validator checks it
separately (§ 6).

**The x axis.** `two_theta` is the scattering angle 2θ, `q` the magnitude of
the scattering vector, q = 4π sin θ / λ = 2π / d, and `d` the d spacing of
Bragg's law, λ = 2 d sin θ. A scattering angle means nothing without the
wavelength, so a `two_theta` axis **requires** `radiation.lines`. A pattern
of radiation with several lines against `q` or `d` was converted with the
first line, so the other lines appear displaced, as they do against 2θ.

**Raw and processed values.** `processing.state: raw` says the values are as
the instrument recorded them or as the calculation produced them: raw values
are not `normalized` and their background is not subtracted, and the payload
definition refuses the contradiction. A processed pattern lists its steps. A
producer that holds both writes two sections. Without `processing`, the state
is not stated.

`$defs/DiffractionRadiation`, **strict**, in both kinds:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `type` | string | **yes** | `xray`, `neutron` or `electron`. | — |
| `lines` | object[] | with a 2θ axis | The wavelengths present, the principal line first, at least one: `wavelength_angstrom` (**required**, number > 0), `relative_intensity` (number > 0: the intensity relative to the first line, which is 1) and `label` (e.g. `Kα1`). Absent for radiation without discrete wavelengths, such as time-of-flight neutrons. | Å; dimensionless |
| `polarization` | string | no | Polarization of the incident beam: `unpolarized`, `linear` or `partial`. | — |
| `monochromator_two_theta_deg` | number in [0, 180] | no | Scattering angle 2θ_M of the monochromator crystal, which enters the polarization factor as 1 + cos² 2θ_M cos² 2θ. Absent means no monochromator, or not stated. | degrees |
| `label` | string | no | The radiation as the producer names it, e.g. `Cu Kα`. | — |

`$defs/DiffractionSource`, **strict**. A source gives at least one of `doi`,
`dataset`, `citation` and `description`:

| Field | Type | Meaning |
|---|---|---|
| `doi` | string | DOI of the publication or data set, without a resolver prefix. |
| `locator` | string | Where in the publication the pattern stands, e.g. `Figure 2a`. |
| `dataset` | string | Identifier of a deposited data set in its repository. |
| `citation` | string | Bibliographic reference in free text. |
| `description` | string | Free-text account of the source, e.g. of an unpublished measurement. |
| `digitized` | boolean | True when the values were read off a published figure. |
| `instrument` | string | Diffractometer or beamline, and its geometry. |
| `sample` | string | The sample measured. |
| `measured_on` | string | Date of the measurement, `YYYY-MM-DD`. |

`$defs/DiffractionCalculation`, **strict**, in both kinds. Every field is
optional, and an absent field means *not stated*, never "none":

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `theory` | string | `kinematic` or `dynamical`. | — |
| `scattering_factors` | object | The atomic scattering factors or scattering lengths: `source` (**required**, the tabulation), `doi`, `charge_state` (`neutral`, `ionic` or `mixed`). | — |
| `anomalous_dispersion` | string | `none` or `applied`: whether f′ and f″ were added. | — |
| `displacement` | string | `none` (B = 0 for every atom), `recorded` (the displacement parameters the structure records, § 5.1; B = 0 for atoms without) or `overall` (one isotropic B for every atom). | — |
| `b_overall_angstrom2` | number ≥ 0 | The overall B = 8π²U; given exactly when `displacement` is `overall`. | Å² |
| `occupancy` | string | `recorded` (the occupancies the structure records, 1 for atoms without) or `full`. | — |
| `lorentz_polarization` | string | `none` or `applied`: whether the intensities include a Lorentz-polarization factor. Its polarization part follows `radiation`. | — |
| `profile` | object | The peak profile of a pattern: `function` (**required**: `none`, `gaussian`, `lorentzian`, `pseudo_voigt`, `voigt` or `other`), `eta` (in [0, 1], the Lorentzian fraction of η L + (1 − η) G), and either `fwhm_deg` (> 0, one constant full width at half maximum) or `caglioti` (`u`, `v`, `w`, all required: FWHM² = u tan² θ + v tan θ + w), not both. | `fwhm_deg` in degrees 2θ; `u`, `v`, `w` in degrees² 2θ |
| `corrections` | object | `absorption`, `preferred_orientation` and `extinction`, each `none` or `applied`, and a free-text `description` of the models applied. | — |

The width formula is that of Caglioti, Paoletti and Ricci, *Nucl. Instrum.*
**3**, 223 (1958). A producer that calculates a kinematic X-ray pattern from
neutral-atom form factors, with recorded occupancies and displacement
parameters and a pseudo-Voigt profile of Caglioti width, writes:

```json
"calculation": {
  "theory": "kinematic",
  "scattering_factors": {"source": "Waasmaier & Kirfel, Acta Cryst. A51, 416 (1995)",
                         "doi": "10.1107/S0108767394013292", "charge_state": "neutral"},
  "anomalous_dispersion": "none",
  "displacement": "recorded",
  "occupancy": "recorded",
  "lorentz_polarization": "applied",
  "profile": {"function": "pseudo_voigt", "eta": 0.5,
              "caglioti": {"u": 0.01, "v": -0.005, "w": 0.005}},
  "corrections": {"absorption": "none", "preferred_orientation": "none", "extinction": "none"}
}
```

#### `diffraction.reflections`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `reflections` | JSON | **yes** | `$defs/DiffractionReflectionsPayload`, **strict**. |

The section's `structure_ref` is **REQUIRED**: Miller indices mean nothing
without the cell they refer to. It names the `structure` section whose
`lattice_vectors` (§ 5.1) are that cell, directly or through
`basis.transformation`.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `basis` | object | **yes** | The cell basis of the indices: `cell` (**required**: `structure` or `transformed`), `transformation` (3 × 3, **required** for `transformed` and absent for `structure`) and `label` (e.g. `primitive`). | — |
| `radiation` | object | **yes** | The radiation the structure factors and angles were calculated for, `$defs/DiffractionRadiation`. | — |
| `calculation` | object | no | The assumptions, `$defs/DiffractionCalculation`. | — |
| `d_min_angstrom`, `d_max_angstrom` | number > 0 | no | The smallest and the largest d spacing the producer enumerated. | Å |
| `reflections` | object[] | **yes** | The rows, at least one, by descending `d_angstrom` by preference (below). | — |

Each row, `$defs/DiffractionReflection`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `hkl` | integer[3] | **yes** | Miller indices h, k, l in the basis `basis` names. | — |
| `d_angstrom` | number > 0 | **yes** | d spacing. | Å |
| `two_theta_deg` | (number \| null)[] | no | 2θ at each line of `radiation.lines`, in their order; `null` for a line that cannot reach the reflection (λ > 2d). | degrees |
| `multiplicity` | integer ≥ 1 | no | Number of reflections the row stands for: those of the same d spacing and the same \|F\|² in the model, Friedel mates included. | — |
| `equivalents` | `integer[3][]` | no | Their indices, `hkl` included, in the same basis. | — |
| `f_squared` | number ≥ 0 | no | \|F\|² of one reflection of the row, per cell of the basis. | electrons² for X-rays, fm² for neutrons |
| `lp_factor` | number ≥ 0 | no | The Lorentz-polarization factor used, at the first line. | — |
| `intensity` | number ≥ 0 | no | Integrated intensity of the row at the first line: multiplicity × \|F\|² × the factors `calculation` states. | arbitrary, one scale per table |
| `group` | integer ≥ 0 | no | Id of a set of coincident reflections (below). | — |
| `extinct` | boolean | no | True when the structure factor vanishes in the model. Absent means false. | — |

A row's `two_theta_deg` **MUST** have one entry per line of
`radiation.lines`, and none when the radiation has no lines. JSON Schema
cannot express this rule, so a validator checks it separately (§ 6). The
intensity of a row at a later line follows from its angle there and the
line's `relative_intensity`.

**The cell basis.** With `cell: structure`, the indices refer to the
`lattice_vectors` a, b, c of the structure that `structure_ref` names. With
`cell: transformed`, they refer to the cell

(a′, b′, c′) = (a, b, c) P,

where P is `transformation`, written as three rows: column j of P holds the
components of the j-th new cell vector on a, b, c, and the indices transform
as (h′ k′ l′) = (h k l) P (*International Tables for Crystallography*, vol. A,
ch. 1.5). P **MUST** be invertible. The primitive cell of a face-centred
structure, for example, has P = [[0, ½, ½], [½, 0, ½], [½, ½, 0]], and the
(2 0 0) reflection of the conventional cell is (0 1 1) in that basis. A
consumer **MUST NOT** read the indices of a `transformed` table as indices
of the structure's own cell: it converts them with P⁻¹, or shows them as
indices of the named basis, or declines to index the structure with them. A
consumer that does not handle `basis` at all treats the table as unsupported.

**Coincident reflections.** Reflections that the model does not make
equivalent can still share a d spacing, as (5 1 1) and (3 3 3) of a cubic
cell do. They stay separate rows and carry the same `group` id, unique
within the table, so that a consumer does not assign the peak to one of
them. A row without `group` shares its d spacing with no other row.

**Extinct and absent reflections.** `extinct: true` says the reflection is
inside the enumerated range and its structure factor vanishes in the model,
by symmetry or by accident; it is a property of the model, not a space-group
assignment. A reflection that is not listed at all is outside
`d_min_angstrom` to `d_max_angstrom`, or the producer left it out; absence
states nothing about its intensity.

A validator checks the two payload definitions, the two length rules above
and the section's `structure_ref`. It does not recompute d spacings, angles,
multiplicities or structure factors from the structure, and does not check
that P is invertible or that the structure is periodic.

### 5.18 Pore analysis

Three kinds carry the results of a geometric pore analysis of a periodic
structure: `pores.summary`, the scalar results; `pores.network`, the pores
and the windows between them; and `pores.size_distribution`, a pore size
distribution as a series. All three are **provisional** (§ 7.5), accepted as
such by the maintainer on 2026-12-09 (GOVERNANCE.md, record of that date on
pore analysis results). Producers write them once a toolkit release carries
them. Each
has one JSON member with a **strict** payload (§ 5.4): only the listed keys
and keys that begin with `x_`, at the root and in every listed object.

The kinds carry what an analysis program reports, with the settings that
make the numbers comparable. They do not carry the sampled void itself: a
distance or accessibility field on a grid is ordinary volumetric data, a
`volume.generic` section (§ 5.2) with a `label`, its grid `structure_ref` and,
for a distance in Å, `units.data` `angstrom`.

**Units.** Lengths are in Å, areas in Å² and volumes in Å³, per cell of the
structure. Every unit follows from the field name (`_angstrom`,
`_angstrom2`, `_angstrom3`, `_cm3_per_g`, `_m2_per_g`, `_m2_per_cm3`,
`_g_per_cm3`), so no payload has a `units` object; the unit of a size
distribution's `values` follows from its `convention` and `normalization`.
The vocabulary of § 4.3 gains no name.

**The structure analysed.** In all three kinds the section's `structure_ref`
(§ 4.1) is **REQUIRED**: it names the `structure` section that was analysed,
whose `lattice_vectors` (§ 5.1) are the cell that fractional positions, image
offsets and per-cell values refer to. Each payload **MAY** also carry
`structure_sha256`: the `sha256` (§ 4.2) that the manifest recorded for the
`structure` member of that section when the analysis ran. A consumer compares
it with the `sha256` the manifest records for that member now. When they
differ, the structure has been replaced or edited since (§ 2.3), and the
consumer **MUST NOT** present the results as results of the structure it
shows without saying so. The digest covers the whole structure payload, so a
change that leaves the geometry alone also marks the results stale; it never
passes changed geometry as unchanged. Without `structure_sha256` the payload
makes no statement, and a consumer that edits the geometry itself knows
without it that results it loaded no longer apply.

**Settings.** Every payload carries the three objects that the numbers
depend on.

`$defs/PoreProbe`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `radius_angstrom` | number ≥ 0 | **yes** | Radius of the spherical probe; 0 for a point probe. | Å |
| `name` | string | no | What the probe stands for, e.g. `N2` or `He`. | — |

`$defs/PoreRadii`, **strict**, with at least one of `set` and `table`:

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `set` | string | Name of the radii set, e.g. `UFF`, `Bondi` or `CCDC`. | — |
| `source` | string | Where the set comes from: a reference, or the program and version that ships it. | — |
| `doi` | string | DOI of the publication of the set, without a resolver prefix. | — |
| `table` | object[] | The radii used, one row per element: `symbol` (**required**, the element symbol as the atoms of the structure carry it) and `radius_angstrom` (**required**, ≥ 0). With `set`, the table restates the radii as they were used and takes precedence. | Å |

`$defs/PoreMethod`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `type` | string | **yes** | `grid` (the void is sampled on a grid of points), `voronoi` (it is described by a Voronoi decomposition of the atoms) or `monte_carlo` (it is sampled at random points). | — |
| `resolution_angstrom` | number > 0 | for `grid` | Spacing of the sampling: for a grid, the largest distance between neighbouring grid points along a cell axis. | Å |
| `grid_shape` | integer[3] ≥ 1 | no | Number of grid points along the three cell axes. | — |
| `samples` | integer ≥ 1 | for `monte_carlo` | Number of sample points per cell. | — |
| `converged` | boolean | no | Outcome of the producer's own convergence test, e.g. a repetition at another resolution. Absent means no test, or not stated. | — |
| `program` | string | no | Name and version of the analysis program. | — |
| `description` | string | no | Free-text account of the method, e.g. how the uncertainties were obtained. | — |

#### `pores.summary`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `summary` | JSON | **yes** | `$defs/PoresSummaryPayload`, **strict**. |

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `structure_sha256` | string, 64 hex digits | no | Digest of the structure analysed (above). | — |
| `probe`, `radii`, `method` | object | **yes** | The settings (above). | — |
| `cell_volume_angstrom3` | number > 0 | no | Volume of the cell the per-cell values refer to. | Å³ |
| `diameters` | object | one of three | The pore diameters (below), at least one. | Å |
| `volumes` | object[] | one of three | The pore volumes, one row per definition and region, `$defs/PoreVolume` (below). | — |
| `surface_areas` | object[] | one of three | The surface areas, one row per definition and region, `$defs/PoreSurfaceArea` (below). | — |

A summary gives at least one of `diameters`, `volumes` and `surface_areas`.
**An absent result was not determined; it is never zero**, and a consumer
**MUST NOT** show it as zero. Several analyses of one structure, for example
with several probes, are several sections.

**Diameters.** The three diameters are those of Willems, Rycroft, Kazi, Meza
and Haranczyk, *Microporous Mesoporous Mater.* **149**, 134 (2012),
doi:10.1016/j.micromeso.2011.08.020. They depend on the atomic radii and not
on the probe:

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `largest_included_angstrom` | number ≥ 0 | Dᵢ: diameter of the largest sphere that fits in the void without overlapping an atom. | Å |
| `largest_free_angstrom` | number ≥ 0 | D_f: diameter of the largest sphere that can move through the structure along a periodic path without overlapping an atom. | Å |
| `largest_included_along_free_path_angstrom` | number ≥ 0 | D_if: diameter of the largest sphere that fits somewhere on the path of the largest free sphere. | Å |
| `uncertainty_angstrom` | number ≥ 0 | The producer's stated uncertainty of these diameters: a bound or an estimate, as `method` describes. | Å |

By these definitions D_f ≤ D_if ≤ Dᵢ.

**Volumes.** Each row, `$defs/PoreVolume`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `definition` | string | **yes** | `geometric`, `probe_centre` or `probe_occupiable` (below). | — |
| `region` | string | **yes** | `accessible`: the part in pores the probe can reach along a periodic path; `non_accessible`: the part in isolated cavities; `total`: both. | — |
| `volume_angstrom3` | number ≥ 0 | **yes** | The volume per cell. | Å³ |
| `fraction` | number in [0, 1] | no | The volume as a fraction of the cell volume. | — |
| `uncertainty_angstrom3` | number ≥ 0 | no | The producer's stated uncertainty of `volume_angstrom3`. | Å³ |
| `volume_cm3_per_g` | number ≥ 0 | no | The volume per mass of the structure. | cm³/g |
| `density_g_per_cm3` | number > 0 | with `volume_cm3_per_g` | The mass density the gravimetric value was converted with. | g/cm³ |

`geometric` is the volume outside every atom sphere, whatever the probe, the
geometric pore volume of Sarkisov and Harrison, *Mol. Simul.* **37**, 1248
(2011), doi:10.1080/08927022.2011.592832. `probe_centre` is the volume that
the centre of the probe can occupy without the probe overlapping an atom, and
`probe_occupiable` the volume that some part of such a probe can cover; the
two are distinguished by Ongari, Boyd, Barthel, Witman, Haranczyk and Smit,
*Langmuir* **33**, 14529 (2017), doi:10.1021/acs.langmuir.7b01682. Programs
use "accessible volume" for either, which is why a row names its definition.

**Surface areas.** Each row, `$defs/PoreSurfaceArea`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `definition` | string | **yes** | `probe_centre`: the accessible surface, traced by the centre of the probe as it rolls over the atoms (Willems et al.; Sarkisov and Harrison); `connolly`: the surface traced by the probe sphere itself, its contact and reentrant parts (Connolly, *J. Appl. Crystallogr.* **16**, 548 (1983)). | — |
| `region` | string | **yes** | As for volumes. | — |
| `area_angstrom2` | number ≥ 0 | **yes** | The area per cell. | Å² |
| `uncertainty_angstrom2` | number ≥ 0 | no | The producer's stated uncertainty of `area_angstrom2`. | Å² |
| `area_m2_per_cm3` | number ≥ 0 | no | The area per volume of the structure: 10⁴ × `area_angstrom2` / the cell volume in Å³. | m²/cm³ |
| `area_m2_per_g` | number ≥ 0 | no | The area per mass of the structure. | m²/g |
| `density_g_per_cm3` | number > 0 | with `area_m2_per_g` | The mass density the gravimetric value was converted with. | g/cm³ |

A summary of an N₂-sized probe on a grid:

```json
{
  "structure_sha256": "<64 hex digits>",
  "probe": {"radius_angstrom": 1.82, "name": "N2"},
  "radii": {"set": "Bondi", "table": [{"symbol": "Ar", "radius_angstrom": 1.88}]},
  "method": {"type": "grid", "resolution_angstrom": 0.2, "converged": true},
  "diameters": {"largest_included_angstrom": 10.29, "largest_free_angstrom": 9.05,
                "uncertainty_angstrom": 0.2},
  "volumes": [{"definition": "probe_centre", "region": "accessible",
               "volume_angstrom3": 480.6, "fraction": 0.694}],
  "surface_areas": [{"definition": "probe_centre", "region": "accessible",
                     "area_angstrom2": 172.0, "area_m2_per_g": 25930.0,
                     "density_g_per_cm3": 0.0957}]
}
```

#### `pores.network`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `network` | JSON | **yes** | `$defs/PoresNetworkPayload`, **strict**. |

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `structure_sha256` | string, 64 hex digits | no | Digest of the structure analysed (above). |
| `probe`, `radii`, `method` | object | **yes** | The settings (above). The pore systems are those of this probe. |
| `nodes` | object[] | **yes** | The nodes, at least one (below). |
| `edges` | object[] | **yes** | The edges; an empty array when there are none (below). |
| `systems` | object[] | when a node names one | The pore systems (below). |

Each node, `$defs/PoreNode`, **strict**, is a point of the void, such as a
node of the Voronoi network of Willems et al. or a local maximum of the
distance to the nearest atom surface:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `position_fractional` | number[3] | **yes** | Position f in fractional coordinates of the structure's cell: the point f₁ a₁ + f₂ a₂ + f₃ a₃, with a_k row k of `lattice_vectors`. | — |
| `diameter_angstrom` | number ≥ 0 | **yes** | Diameter of the largest sphere centred at the node that overlaps no atom. | Å |
| `system` | integer ≥ 0 | no | 0-based index into `systems` of the pore system the node belongs to. Absent: the node is in no system, because the probe does not fit there. | — |
| `label` | string | no | Name for display. | — |

Each edge, `$defs/PoreEdge`, **strict**, is a connection between two nodes
through a window:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `nodes` | integer[2] ≥ 0 | **yes** | 0-based indices into `nodes` of the two nodes. They are equal for an edge from a node to its own periodic image. | — |
| `image` | integer[3] | **yes** | The lattice translation n of the second node (`$defs/LatticeImage`, § 5.1): the edge runs from the first node at f_a to the second at f_b + n. `[0, 0, 0]` inside the cell. | — |
| `window_diameter_angstrom` | number ≥ 0 | unless `unresolved` | Diameter of the largest sphere that can pass along the edge without overlapping an atom: the limiting window between the two nodes. | Å |
| `window_position_fractional` | number[3] | no | Position of that window, in fractional coordinates of the same cell, on the way from f_a to f_b + n; it may lie outside [0, 1). | — |
| `unresolved` | boolean | no | True when the producer could not decide at its resolution whether the probe passes the window. Absent means false. | — |

**The image offset is not optional.** In a periodic structure two node
indices do not say which neighbour is meant: a node may connect to several
images of another node, and to images of itself. An edge therefore always
carries `image`, even `[0, 0, 0]`, and a consumer draws it from f_a to
f_b + n and never to the copy of the second node inside the cell unless n
says so. The convention is that of `bonds` (§ 5.1). An edge listed once
stands for all its lattice translates; a producer **SHOULD NOT** also list
the reverse edge (the nodes exchanged and n negated).

**Blocked and unresolved windows.** The probe passes an edge when
`window_diameter_angstrom` is at least twice `probe.radius_angstrom`. An
edge with a smaller window is *blocked*: it stays in the list, and its two
nodes are not thereby in one system. A producer that cannot decide, because
the window is within its resolution of the probe diameter or the window
could not be located, sets `unresolved: true` and **MUST NOT** omit the edge;
only such an edge may omit `window_diameter_angstrom`. How the producer
treated unresolved edges when it formed the systems follows from the
`system` values of the nodes.

Each pore system, `$defs/PoreSystem`, **strict**, is a set of nodes the
probe can move between (the channels and inaccessible pockets of Willems et
al.):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `dimensionality` | integer in [0, 3] | **yes** | Number of independent lattice directions along which the probe can cross the structure in this system: 0 for an isolated cavity, 1 to 3 for a channel system. | — |
| `windings` | `integer[3][]` | no | Lattice translations that closed paths of the system accumulate; their rank is `dimensionality`. Absent for a cavity. | — |
| `largest_included_angstrom` | number ≥ 0 | no | Diameter of the largest included sphere of the system. | Å |
| `largest_free_angstrom` | number ≥ 0 | no | Diameter of the largest sphere that can cross the structure in this system. Absent for a cavity. | Å |
| `label` | string | no | Name for display. | — |

A node's accessibility follows from its system: a node of a system with
`dimensionality` ≥ 1 is accessible to the probe, a node of a system with
`dimensionality` 0 lies in an isolated cavity, and a node without `system`
cannot hold the probe. The payload has no second field that could contradict
this.

Three rules that JSON Schema cannot express **MUST** hold, and a validator
checks them separately (§ 6): every index in an edge's `nodes` names a row of
`nodes`; an edge from a node to itself has an `image` other than `[0, 0, 0]`;
and every `system` of a node names a row of `systems`.

#### `pores.size_distribution`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `distribution` | JSON | **yes** | `$defs/PoresSizeDistributionPayload`, **strict**. |

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `structure_sha256` | string, 64 hex digits | no | Digest of the structure analysed (above). | — |
| `probe`, `radii`, `method` | object | **yes** | The settings (above). | — |
| `convention` | string | **yes** | What `values` holds: `cumulative_volume`, `derivative` or `histogram` (below). | — |
| `normalization` | string | **yes** | The scale of the volume: `void_fraction`, `cell_fraction` or `volume_per_cell` (below). | — |
| `bin_width_angstrom` | number > 0 | for `histogram` | Width of every bin. Absent for the other conventions. | Å |
| `diameters_angstrom` | number[] ≥ 0 | **yes** | The pore diameters D, at least one, in ascending order by preference; the bin centres of a histogram. | Å |
| `values` | number[] ≥ 0 | **yes** | The value at each diameter. | as `convention` and `normalization` say |

`diameters_angstrom` and `values` **MUST** have the same length. JSON Schema
cannot express this rule, so a validator checks it separately (§ 6).

**Conventions.** The distribution is the geometric one of Gelb and Gubbins,
*Langmuir* **15**, 305 (1999), doi:10.1021/la9808418, which Sarkisov and
Harrison compute: V(D) is the volume of the void that spheres of diameter D
which overlap no atom can cover, that is the void in pores of diameter D or
larger, a function that does not increase with D.

| `convention` | `values[i]` | Unit for `void_fraction`, `cell_fraction` / `volume_per_cell` |
|---|---|---|
| `cumulative_volume` | V(Dᵢ) | dimensionless / Å³ |
| `derivative` | −dV/dD at Dᵢ | Å⁻¹ / Å² |
| `histogram` | V(Dᵢ − w/2) − V(Dᵢ + w/2), with w = `bin_width_angstrom` | dimensionless / Å³ |

`normalization` `void_fraction` divides the volume by the whole void volume
the distribution covers, so that V(0) = 1 and a histogram sums to 1;
`cell_fraction` divides it by the cell volume; `volume_per_cell` leaves it
in Å³ per cell. A producer whose program reports another convention converts
it, or keeps it in its vendor namespace; a consumer **MUST NOT** guess the
convention of a payload from the shape of its values.

A validator checks the three payload definitions, the four rules above and
the section's `structure_ref`. It does not compare `structure_sha256` with
the manifest: a stale result is a statement a consumer acts on, not a
malformed archive. It does not recompute any value from the structure, and
does not check that the structure is periodic, that D_f ≤ D_if ≤ Dᵢ, that
fractions, volumes and the cell volume agree, that the radii table covers
the elements of the structure or lists each once, that a window passes the
probe exactly when its two nodes share a system, that `windings` has the
rank `dimensionality`, or that a cumulative distribution does not increase.

### 5.19 Electrochemistry

Two kinds carry electrochemical results: `electrochemistry.series`, one
series such as a voltammogram, a polarisation curve, a current transient or
a potential against the pH, and `electrochemistry.impedance`, one impedance
spectrum. Both are **provisional** (§ 7.5) and, beyond that, still
**proposed**: the maintainer has not yet decided on them (GOVERNANCE.md,
record of 2026-12-09 on electrochemical series and impedance spectra), no
release carries them, and producers write them only once both have happened.
Each has one JSON member with a **strict** payload (§ 5.4): only the listed
keys and keys that begin with `x_`, at the root and in every listed object.

The kinds record what was measured or calculated and under which conditions.
They carry no kinetics: no rate constant, exchange current density, transfer
coefficient, Tafel slope, electron count, selectivity or sensitivity is a
field of either payload. A producer that holds such a quantity writes it as
a *fit* (below), with its definition and the range it was determined over,
or keeps it in its vendor namespace. A consumer **MUST NOT** derive one from
a series, a circuit or a structure and present it as recorded.

**Measured or calculated.** `origin` is **REQUIRED** in both payloads. A
`measured` payload names its `source`, how its values were treated
(`processing`) and its technique or perturbation, and carries no
`calculation`. A `calculated` one carries `calculation`, whose `basis` says
whether it comes from first principles, from a model with chosen parameters,
or from a fit to measured data. A consumer that shows both **MUST** keep
them distinguishable.

**Units.** Potentials are in V, currents in A, times in s, frequencies in
Hz, impedances in Ω, capacitances in F, temperatures in K, areas in cm²,
masses in g and concentrations in mol/L. The unit of a series follows from
`axis.quantity` and `value.quantity`, that of a spectrum from
`impedance.quantity`, and every other unit from the field name (`_v`, `_a`,
`_hz`, `_ohm`, `_k`, `_cm2`, `_g`, `_v_per_s`, `_mol_per_l`, `_rpm`), so
neither payload has a `units` object. Of these units the vocabulary of § 4.3
names only `hz` and `kelvin`; it gains no name here. Nothing is given with a
prefix: 1 mA/cm² is written 0.001. The one exception is the `unit` of a fit
parameter, which is free text because a fit's parameters have no fixed
quantity.

**Unknown is not absent.** In `conditions`, in `settings`, in an impedance
`perturbation` and in the `range` of a fit, a value may be `null`. `null`
says the value is *unknown*: the producer looked for it and the source does
not give it. An absent field says nothing. A setting that its technique
requires (below) is therefore written in either case, as a number or as
`null`, and a consumer shows the two states differently.

**The reference electrode.** A potential means nothing without the electrode
it is given against. `reference` (`$defs/ElectrochemistryReference`) is
**REQUIRED** whenever a payload holds a potential: a series whose axis or
value is a potential or whose `settings.applied_potential_v` is a number,
and a spectrum whose `perturbation.dc_potential_v` is a number. One payload
has one reference; series on different references are different sections,
and a consumer **MUST NOT** draw them on one potential axis unless it
converts them and says so.

The potential of the reversible hydrogen electrode depends on the pH,
E(RHE) = E(SHE) + (RT ln 10 / F) pH, which is 0.05916 V per pH unit at
298.15 K. A payload against `rhe` therefore gives `conditions.ph` as a
number, or records with `reference.converted_from` what the potentials were
converted from, or, for a series, has the pH as its axis. `null` for the pH
does not satisfy the rule.

`$defs/ElectrochemistryReference`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `electrode` | string | **yes** | `she` (standard hydrogen electrode), `rhe` (reversible hydrogen electrode), `sce` (saturated calomel), `ag_agcl` (silver/silver chloride), `hg_hgo`, `hg_hg2so4`, `ferrocene` (ferrocenium/ferrocene), `lithium` (Li⁺/Li), `pseudo` (a quasi-reference of no defined potential), `two_electrode` (no reference electrode: the voltage between working and counter electrode) or `other`. | — |
| `filling_solution` | string | no | Filling solution of the electrode, e.g. `3 M KCl`. The potential of `ag_agcl` depends on it. | — |
| `label` | string | for `pseudo`, `other` | The electrode as the source names it, e.g. `Ag/AgCl (3 M KCl)`. | — |
| `potential_vs_she_v` | number | no | Potential of this electrode against the standard hydrogen electrode, as the producer or source assumes it. The stored potentials are **not** shifted by it. | V |
| `converted_from` | object | no | The electrode the potentials were recorded against before the producer converted them: `electrode` (**required**, the names above), `filling_solution`, `label`, `offset_v` (E(stored) = E(recorded) + `offset_v`), `ph` (the pH used in a conversion to or from `rhe`) and `description`. | `offset_v` in V |

A potential reported against the normal hydrogen electrode is written `she`
with `label` `NHE`.

`$defs/ElectrochemistryConditions`, **strict**. Every field is optional and
may be `null`. A condition that varies along a series is its axis and is not
repeated here:

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `ph` | number \| null | pH of the electrolyte. | — |
| `temperature_k` | number > 0 \| null | Temperature of the cell, or the temperature a calculation refers to. | K |
| `electrolyte` | string \| null | Supporting electrolyte or buffer, in words. | — |
| `electrolyte_concentration_mol_per_l` | number ≥ 0 \| null | Its concentration. | mol/L |
| `solvent` | string \| null | The solvent. | — |
| `analyte` | string \| null | The electroactive species studied. | — |
| `analyte_concentration_mol_per_l` | number ≥ 0 \| null | Its concentration. | mol/L |
| `working_electrode` | string \| null | Material, form and preparation of the working electrode. | — |
| `counter_electrode` | string \| null | The counter electrode. | — |
| `atmosphere` | string \| null | The gas the electrolyte was saturated or purged with. | — |
| `rotation_rate_rpm` | number ≥ 0 \| null | Rotation rate of a rotating electrode; 0 for a stationary one. | min⁻¹ |

`$defs/ElectrochemistryProcessing`, **strict**: `state` (**required**:
`raw`, the values as recorded or as calculated; `processed`, changed by the
listed steps; or `unknown`, the source does not say) and `steps`,
**required** for `processed` and absent otherwise: the steps in the order
applied, each `type` (**required**: `baseline_correction`,
`background_subtraction`, `smoothing`, `averaging`, `scaling`,
`normalization`, `ir_correction`, `reference_conversion`, `axis_conversion`,
`feature_extraction` or `other`) and `description`. `feature_extraction`
says the values are features read from curves, such as peak potentials.
Values read off a published figure are marked by `source.digitized`.

`$defs/ElectrochemistrySource`, **strict**. A source gives at least one of
`doi`, `dataset`, `citation` and `description`:

| Field | Type | Meaning |
|---|---|---|
| `doi` | string | DOI of the publication or data set, without a resolver prefix. |
| `locator` | string | Where in the publication the values stand, e.g. `Figure 3b`. |
| `dataset` | string | Identifier of a deposited data set in its repository. |
| `citation` | string | Bibliographic reference in free text. |
| `description` | string | Free-text account of the source, e.g. of an unpublished measurement. |
| `digitized` | boolean | True when the values were read off a published figure. |
| `instrument` | string | Potentiostat or impedance analyser, and the cell. |
| `sample` | string | The electrode or sample measured. |
| `measured_on` | string | Date of the measurement, `YYYY-MM-DD`. |

`$defs/ElectrochemistryCalculation`, **strict**:

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `basis` | string | **yes** | `first_principles` (an electronic-structure or atomistic calculation), `model` (an analytic, kinetic or circuit model with chosen parameters) or `fit` (a model evaluated with parameters fitted to measured data, so the values are not independent of that measurement). | — |
| `method` | string | no | The method in words: level of theory, or the model and its parameters. | — |
| `solvation` | string | no | The solvation treatment of a first-principles calculation. | — |
| `potential_reference` | object | for a potential from first principles | How the calculation placed its potentials on the scale of `reference`: `model` (**required**: `absolute_potential`, `computational_hydrogen_electrode`, `reference_couple` or `other`), `absolute_potential_v` (**required** for `absolute_potential` and absent otherwise), `couple` (**required** for `reference_couple`) and `description`. | `absolute_potential_v` in V |
| `description` | string | no | Free-text account of the calculation. | — |

Published absolute potentials of the standard hydrogen electrode differ:
4.44 V is the value IUPAC recommends (S. Trasatti, *Pure Appl. Chem.*
**58**, 955 (1986), doi:10.1351/pac198658070955), and values near 4.28 V
are also in use. Two potentials converted with different values are not
comparable until both values are known, so a series whose value is a
potential calculated from first principles **MUST** give
`calculation.potential_reference`. In the computational hydrogen electrode
(J. K. Nørskov *et al.*, *J. Phys. Chem. B* **108**, 17886 (2004),
doi:10.1021/jp047349j) the free energy of a proton-electron pair is half
that of H₂ at 0 V against the reversible hydrogen electrode, so no absolute
potential enters.

**Fits.** `fits` lists fits to the points of a payload,
`$defs/ElectrochemistryFit`, **strict**. A fit is stored as a fit: its
parameters stand apart from the points it was fitted to, and a curve
sampled from a fit is another section with `calculation.basis` `fit`. An
absent `fits` says that no fit is recorded, not that none was made.

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `model` | string | **yes** | `linear` (a straight line in the quantities `expression` names, which includes a Tafel line in log \|j\|), `equivalent_circuit` (a circuit fitted to an impedance spectrum) or `other`. |
| `origin` | string | **yes** | `reported`: the fit as its source published it, not recomputed; `producer`: fitted by the producer of the archive to the points of this payload. |
| `expression` | string | **yes** | The definition of the fit in its own symbols, e.g. `E_p = slope * pH + intercept`. |
| `circuit` | string | for `equivalent_circuit` | The circuit in a text notation, e.g. the circuit description code `R(C(RW))` (B. A. Boukamp, *Solid State Ionics* **20**, 31 (1986)). Absent for the other models. |
| `parameters` | object[] | **yes** | At least one row: `name`, `value` (number) and `unit` (free text, `1` for a dimensionless parameter), all **required**; `uncertainty` (≥ 0, a standard uncertainty in `unit`); `fixed` (true when the value was assumed or held fixed and not determined by the fit); `description`. |
| `range` | object | **yes** | `min` and `max`, both **required**, each a number or `null` for unknown: the range of the axis the fit was made over, in the unit of the axis; for a spectrum, in Hz. |
| `r_squared` | number ≤ 1 | no | Coefficient of determination, as reported. |
| `chi_squared` | number ≥ 0 | no | χ², as the author of the fit defines it. |
| `source` | object | no | `$defs/ElectrochemistrySource` of a `reported` fit, when that is not the source of the payload. |
| `label`, `description` | string | no | A name for display; what was assumed, what was held fixed and what the fit does not determine. |

A fit records what its author determined and asserts no mechanism. The
element values of an equivalent circuit are the values of that circuit: a
charge-transfer resistance in `parameters` is not an exchange current
density, and a consumer **MUST NOT** convert one into the other unless the
fit lists it. A parameter with `fixed: true`, such as a transfer coefficient
taken as 0.5, was assumed, not found.

#### `electrochemistry.series`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `series` | JSON | **yes** | `$defs/ElectrochemistrySeriesPayload`, **strict**. |

The section's `structure_ref` (§ 4.1) **MAY** name the structure a
calculated series was calculated for, or the model a measured series is
compared with. Several series, such as a measured and a calculated one, are
several sections.

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `origin` | string | **yes** | `measured` or `calculated`. | — |
| `technique` | string | for `measured` | `cyclic_voltammetry`, `linear_sweep_voltammetry`, `square_wave_voltammetry`, `differential_pulse_voltammetry`, `chronoamperometry`, `steady_state_polarization` or `other`: the technique of the measurement, or the one a calculation models. | — |
| `technique_label` | string | for `other` | The technique as the source names it. | — |
| `axis` | object | **yes** | What `x` holds: `quantity` (**required**: `potential`, `time`, `ph`, `scan_rate`, `concentration` or `temperature`) and `species` (**required** for `concentration` and absent otherwise). | — |
| `value` | object | **yes** | What `y` holds (below). | — |
| `x` | number[] | **yes** | The x values, at least one. The points of a sweep stand in the order they were recorded, so a cyclic voltammogram runs out and back. | `potential`: V; `time`: s; `ph`: —; `scan_rate`: V/s; `concentration`: mol/L; `temperature`: K |
| `y` | number[] | **yes** | The y value at each x value. | as `value.quantity` |
| `uncertainties` | number[] ≥ 0 | no | Standard uncertainty of each y value. | as `y` |
| `reference` | object | with any potential | `$defs/ElectrochemistryReference`. | — |
| `conditions` | object | no | `$defs/ElectrochemistryConditions`. | — |
| `settings` | object | as the technique requires | The settings of the technique (below). | — |
| `processing` | object | for `measured` | `$defs/ElectrochemistryProcessing`. | — |
| `source` | object | for `measured` | `$defs/ElectrochemistrySource`. | — |
| `calculation` | object | for `calculated` | `$defs/ElectrochemistryCalculation`. Not allowed in a measured series. | — |
| `fits` | object[] | no | `$defs/ElectrochemistryFit`, at least one when present. | — |

`x`, `y` and, when present, `uncertainties` **MUST** have the same length.
JSON Schema cannot express this rule, so a validator checks it separately
(§ 6).

`value`, **strict**:

| Field | Type | Required | Meaning |
|---|---|:--:|---|
| `quantity` | string | **yes** | `current` (A), `current_density` (A/cm²), `current_per_mass` (A/g), `potential` (V against `reference`), `capacitance` (F), `capacitance_per_area` (F/cm²) or `capacitance_per_mass` (F/g). |
| `sign_convention` | string | for the three currents | `anodic_positive` or `cathodic_positive`. Absent for the other quantities. |
| `potential_kind` | string | for `potential` | `peak`, `half_wave`, `formal`, `equilibrium`, `onset` or `other`. Absent for the other quantities. |
| `definition` | string | for `onset`, `other` | What the value is, in words, e.g. `potential at 0.1 mA/cm²`. |
| `normalization` | object | for a quantity per area or per mass | `$defs/ElectrochemistryNormalization`: `basis` (**required**: `geometric_area`, `electrochemically_active_area` or `mass`), `area_cm2` (> 0), `mass_g` (> 0) and `description`. A quantity per area takes an area basis, a quantity per mass `mass`. Absent for the other quantities. |

**The sign of a current.** `sign_convention` is declared, never assumed.
`anodic_positive` is the IUPAC convention: an anodic (oxidation) current is
positive and a cathodic (reduction) current negative (E. R. Cohen *et al.*,
*Quantities, Units and Symbols in Physical Chemistry*, 3rd ed., IUPAC and
RSC Publishing, 2007; J. M. Pingarrón *et al.*, "Terminology
of electrochemical methods of analysis (IUPAC Recommendations 2019)", *Pure
Appl. Chem.* **92**, 641 (2020), doi:10.1515/pac-2018-0109).
`cathodic_positive` is the older polarographic convention, in which much
published data is plotted. Producers **SHOULD** write `anodic_positive` and
change the sign when they convert. A consumer **MUST** honour the declared
convention and **MUST NOT** overlay series of different conventions without
converting one.

**Current and current density.** The quantity says which it is: a `current`
is the current of the cell, and a `current_density` or `current_per_mass`
has been divided by the area or mass that `normalization` names. A
geometric area and an electrochemically active area differ by the roughness
of the electrode, so `basis` is required and the two are not
interchangeable.

**Which potential.** A peak potential, a half-wave potential, a formal
potential and an equilibrium potential are different quantities.
`potential_kind` is therefore required for a `potential` value:

| `potential_kind` | Meaning |
|---|---|
| `peak` | The potential of a current peak. For an irreversible process it shifts with the scan rate and is not a thermodynamic quantity. |
| `half_wave` | The half-wave potential E½ of a steady-state or polarographic wave. |
| `formal` | The formal potential E°′ of a couple under the stated conditions. |
| `equilibrium` | An equilibrium (Nernst) potential: calculated from free energies, or measured at equilibrium. |
| `onset` | An onset potential by the criterion `definition` gives, which is **required**: the term has no single definition. |
| `other` | As `definition`, which is **required**, says. |

A consumer **MUST NOT** read one kind as another: an irreversible peak
potential is not an equilibrium potential, and the two are not drawn as one
series.

`settings`, **strict**. A value may be `null` (unknown):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `scan_rate_v_per_s` | number > 0 \| null | for `cyclic_voltammetry` and `linear_sweep_voltammetry`, unless the scan rate is the axis | Scan rate of the sweep. | V/s |
| `frequency_hz` | number > 0 \| null | for `square_wave_voltammetry` | Frequency of the square wave. | Hz |
| `amplitude_v` | number > 0 \| null | for `square_wave_voltammetry` | Amplitude of the square wave or pulse. | V |
| `step_potential_v` | number > 0 \| null | for `square_wave_voltammetry` | Magnitude of the staircase step. | V |
| `applied_potential_v` | number \| null | for `chronoamperometry` | The potential applied or stepped to, against `reference`. | V |
| `cycle` | integer ≥ 1 | no | Which cycle of a cyclic measurement the series is. | — |
| `ir_compensation` | object | no | `state` (**required**: `none`, `applied` during the measurement, or `unknown`), `fraction` (0 to 1) and `resistance_ohm` (≥ 0). A correction after the measurement is the processing step `ir_correction`. | `resistance_ohm` in Ω |

A measured peak potential against the pH, with the fit its producer made:

```json
{
  "origin": "measured",
  "technique": "square_wave_voltammetry",
  "axis": {"quantity": "ph"},
  "value": {"quantity": "potential", "potential_kind": "peak"},
  "x": [2.7, 4.5, 6.5, 9.0],
  "y": [0.879, 0.808, 0.725, 0.626],
  "reference": {"electrode": "ag_agcl", "filling_solution": "3 M KCl"},
  "conditions": {"electrolyte": "phosphate buffer", "temperature_k": null},
  "settings": {"frequency_hz": 10, "amplitude_v": 0.025, "step_potential_v": 0.004},
  "processing": {"state": "processed",
                 "steps": [{"type": "feature_extraction"}]},
  "source": {"doi": "10.5555/example.2026.1", "locator": "Figure 5b", "digitized": true},
  "fits": [{"model": "linear", "origin": "producer",
            "expression": "E_p = slope * pH + intercept",
            "parameters": [{"name": "slope", "value": -0.0402, "unit": "V/pH"},
                           {"name": "intercept", "value": 0.988, "unit": "V"}],
            "range": {"min": 2.7, "max": 9.0}}]
}
```

#### `electrochemistry.impedance`

| Member | Format | Required | Content |
|---|---|:--:|---|
| `impedance` | JSON | **yes** | `$defs/ElectrochemistryImpedancePayload`, **strict**. |

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `origin` | string | **yes** | `measured` or `calculated`. | — |
| `impedance` | object | **yes** | What the values are: `quantity` (**required**: `impedance` or `area_specific_impedance`), `imaginary_convention` (**required**: `im_z` or `minus_im_z`) and `normalization` (`$defs/ElectrochemistryNormalization` with an area basis, **required** for `area_specific_impedance` and absent otherwise). | — |
| `frequencies_hz` | number[] > 0 | **yes** | The frequency f = ω / 2π of each point, at least one, in the order recorded. | Hz |
| `z_real` | number[] | **yes** | Z′ = Re Z at each frequency. | `impedance`: Ω; `area_specific_impedance`: Ω·cm² |
| `z_imaginary` | number[] | **yes** | The imaginary part at each frequency, with the sign `impedance.imaginary_convention` declares. | as `z_real` |
| `perturbation` | object | for `measured` | The excitation (below). | — |
| `reference` | object | with a `dc_potential_v` | `$defs/ElectrochemistryReference`. | — |
| `conditions` | object | no | `$defs/ElectrochemistryConditions`. | — |
| `processing` | object | for `measured` | `$defs/ElectrochemistryProcessing`. | — |
| `source` | object | for `measured` | `$defs/ElectrochemistrySource`. | — |
| `calculation` | object | for `calculated` | `$defs/ElectrochemistryCalculation`. Not allowed in a measured spectrum. | — |
| `fits` | object[] | no | `$defs/ElectrochemistryFit`: an equivalent circuit, or another fit, as reported. | — |

`frequencies_hz`, `z_real` and `z_imaginary` **MUST** have the same length.
JSON Schema cannot express this rule, so a validator checks it separately
(§ 6).

**The complex impedance and the sign of its imaginary part.** The impedance
is Z(ω) = V(ω) / I(ω) = Z′ + j Z″ with the time dependence exp(+jωt), so a
resistor has Z = R, a capacitor Z = 1 / (jωC) and an inductor Z = jωL: a
capacitive response has Z″ < 0. A Nyquist plot shows −Z″ against Z′, and
published tables and digitized figures often hold −Z″. The payload
therefore declares what `z_imaginary` holds, and nothing is assumed:
`im_z` says the values are Z″, `minus_im_z` that they are −Z″. A consumer
**MUST** honour the declaration when it plots, converts or fits. These
conventions are those of the standard texts (M. E. Orazem, B. Tribollet,
*Electrochemical Impedance Spectroscopy*, 2nd ed., Wiley, 2017; A. Lasia,
*Electrochemical Impedance Spectroscopy and its Applications*, Springer,
2014).

An `area_specific_impedance` is Z multiplied by the electrode area that
`normalization` names; an area-specific resistance in Ω·cm² and a
resistance in Ω are not on one axis.

`perturbation`, **strict**. An amplitude or a bias may be `null` (unknown):

| Field | Type | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `mode` | string | **yes** | `potentiostatic` (a potential perturbation) or `galvanostatic` (a current perturbation). | — |
| `amplitude_v` | number > 0 \| null | for `potentiostatic` | Amplitude of the potential perturbation. | V |
| `amplitude_a` | number > 0 \| null | for `galvanostatic` | Amplitude of the current perturbation. | A |
| `amplitude_convention` | string | no | `peak`, `rms` or `peak_to_peak`. Absent means not stated. | — |
| `dc_potential_v` | number \| null | no | The constant potential the perturbation was superimposed on, against `reference`, which a number here requires. | V |
| `dc_current_a` | number \| null | no | The constant current the perturbation was superimposed on. | A |
| `at_open_circuit` | boolean | no | True when the spectrum was recorded at the open-circuit potential. | — |

A spectrum with a reported equivalent circuit lists it in `fits`, with
`model` `equivalent_circuit`, the `circuit`, and one parameter row per
element:

```json
"fits": [{
  "model": "equivalent_circuit", "origin": "reported",
  "circuit": "R(C(RW))",
  "expression": "Z = R_s + 1 / (j w C_dl + 1 / (R_ct + sigma w^(-1/2) (1 - j)))",
  "parameters": [
    {"name": "R_s", "value": 10.0, "unit": "ohm", "uncertainty": 0.1},
    {"name": "R_ct", "value": 100.0, "unit": "ohm", "uncertainty": 1.5},
    {"name": "C_dl", "value": 2.0e-5, "unit": "F"},
    {"name": "sigma", "value": 30.0, "unit": "ohm s^-1/2", "fixed": true}],
  "range": {"min": 0.1, "max": 100000.0}
}]
```

A validator checks the two payload definitions and the two length rules. It
does not check that a declared sign convention agrees with the values, that
potentials are plausible for their reference, that a conversion offset
matches the electrodes and the pH, that a fit reproduces its points or that
its `range` lies inside the axis, that the frequencies are ordered, or that
a spectrum satisfies the Kramers-Kronig relations.

### 5.20 Surfaces sampled at points

Provisional (§ 7.5). A `surface.points` section holds a surface given as
points, each with an area and values: the cavity of a continuum solvation
model (CPCM, COSMO, SMD, COSMO-RS) with its screening charges is the case
this revision specifies. The section-level `structure_ref` is **required**
(the schema checks it; § 4.1 resolves it): it names the structure the
surface surrounds, whose Cartesian frame the positions share and whose atoms
`atom_index` and `meta.atom_radii_angstrom` follow.

| Member | Format | Required | Meaning | Unit |
|---|---|:--:|---|---|
| `points` | float64 [n_points, 3] | **yes** | Position of each point, Cartesian, in the frame of the structure. Its leading dimension is n_points. | Å |
| `meta` | JSON (`$defs/SurfacePointsMetaPayload`, **strict**) | **yes** | What the surface is, and its totals (below). | — |
| `areas_angstrom2` | float64 [n_points] | no | Area of the surface segment each point stands for; every value finite and > 0. | Å² |
| `atom_index` | int32 or int64 [n_points] | no | 0-based index of the atom of the structure that owns the point. | — |
| `charge` | float64 [n_points] | no | The charge on each segment, as computed; `meta.charge_scaling` says whether it includes f(ε). | e |
| `charge_corrected` | float64 [n_points] | no | The charge after the producer's outlying-charge correction, in the same scaling. | e |
| `potential` | float64 [n_points] | no | The electrostatic potential of the solute at the point. | hartree / e |
| `switching` | float64 [n_points] | no | The value of the model's switching (smoothing) function at the point. | dimensionless |
| `weight` | float64 [n_points] | no | The quadrature weight of the point (a Lebedev weight, say). | dimensionless |
| `custom.<name>` | float64 [n_points] | no | Any other value per point, described by an entry of `meta.custom`. | as `meta.custom` says |

The `meta` payload:

| Field | Type | Meaning | Unit |
|---|---|---|---|
| `purpose` | string, **required** | `solvation_cavity`, or `other` with `description`. | — |
| `description` | string | What the surface is; **required** for `other`. | — |
| `component` | string | `solute` or `solvent`: whose cavity this is, when a calculation has more than one (below). | — |
| `surface_type` | string | `vdw`, `sas`, `ses`, `isodensity`, `other`, or an `x_` name. | — |
| `model` | string | `cpcm`, `cosmo`, `smd`, `cosmo_rs`, `iefpcm`, `ddcosmo`, `alpb`, or an `x_` name; **required** for a solvation cavity. | — |
| `solvent` | string | The solvent, by name. | — |
| `epsilon` | number > 0 | The relative permittivity used; absent for a conductor reference (ε = ∞). | — |
| `charge_scheme` | string | `point` or `gaussian`: how a charge is distributed. | — |
| `charge_scaling` | object | `scaled` (boolean, **required**): whether `charge` and `charge_corrected` include the scaling function f(ε) of the model; `factor` (number): f(ε); `epsilon_function` (string): the function. **Required** for a solvation cavity. | — |
| `atom_radii_angstrom` | number[] > 0 | Radius of the sphere of each atom of the structure, in its atom order. | Å |
| `total_area_angstrom2`, `volume_angstrom3` | number ≥ 0 | The total area and enclosed volume the producer reports. | Å², Å³ |
| `surface_charge_e`, `corrected_surface_charge_e` | number | The total charge and total corrected charge the producer reports. | e |
| `custom` | object | One entry per `custom.<name>` member, keyed by the role: `description` (**required**) and `units` (a unit name of § 4.3). | — |

**Producer facts.** A producer converts lengths from bohr to Å and areas to
Å² when it writes, as for every structure-frame position of QVF (§ 4.3).
For ORCA's `.cpcm` file (identical in layout in ORCA 6.1.1 and 7.0.0, as
checked on real files for vibyverse/qvf#49) the per-point columns map
to `points`, `areas_angstrom2`, `potential`, `charge`, `weight` (`w_leb`),
`switching` (`Switch_F`) and `atom_index`, and the corrected charges of
`.cpcm_corr` to `charge_corrected`, in the same order. ORCA writes the charges
**unscaled** by f(ε), so `charge_scaling.scaled` is `false`. On those files
the sum of `charge` equals the printed surface charge, the sum of the areas
equals the header area, and the corrected charges sum to 0. The `.smd` file
is not a surface. A producer **SHOULD** make the sum of `areas_angstrom2`
agree with `total_area_angstrom2` and the sum of `charge` with
`surface_charge_e`; validators do not compare them.

**Energies.** The surface carries no energies. The dielectric (solvation)
energy of the calculation belongs to the root `energies` block, as the
`solvation` component (§ 3.6); finer terms, such as an outlying-charge
correction, are `x_` components there.

**Two cavities.** A COSMO-RS job computes a cavity of the solute and one of
each solvent. Each is its own `surface.points` section with its own
`structure_ref`, naming its own `structure` section, and `meta.component`
says which is which; a producer **MAY** tie them together with `group`
(§ 4.1).

**σ and triangulations.** The screening charge density σ = q / A follows
from `charge` and `areas_angstrom2` and has no role. Triangulated surfaces
are not part of this revision: a triangle list over `points` would not
describe GEPOL tesserae, whose vertices are not the points that carry the
charges, and a Hirshfeld or isodensity mesh carries values on its vertices
but no segment areas or charges. Whether such a mesh becomes a `faces`
member of this kind or a kind of its own is left to a later, additive
revision; no producer of the solvation case writes triangles.

A validator checks (§ 6) that every per-point member has the leading
dimension n_points of `points` (one dimension, `E_MEMBER_MALFORMED`), that
every `areas_angstrom2` value is finite and positive (`E_MEMBER_MALFORMED`),
that every `atom_index` value names an atom of the section's structure when
that resolves (`E_MEMBER_MALFORMED`), that `meta.atom_radii_angstrom` has one
entry per atom of that structure (`E_PAYLOAD_SCHEMA`), and that every
`custom.<name>` member has its `meta.custom` entry (`E_MEMBER_MALFORMED`).

---

## 6. Validation semantics

A validator treats every archive as untrusted input. A conforming validator
performs the checks below and reports each problem as a **finding** with a
severity: an **error** makes the archive invalid; a **warning** does not.
Every check is an error except the orphan rule, the unit-name rule, the
empty-channel rule of a projected DOS, the two region rules marked as
warnings below and the
withdrawn version `2`, which are warnings. The JSON Schema check is structural; the other checks are
semantic rules that a validator performs whether or not it can run a JSON
Schema engine.

Container — checked from the ZIP central directory before any member is
decompressed:

* The archive is a readable ZIP, and every entry the validator reads
  decompresses to exactly the uncompressed size recorded for it and matches
  its ZIP CRC-32.
* ZIP entry names are unique (§ 2.1), except `manifest.json`: any other
  duplicated name is an error. Of several `manifest.json` entries the one
  whose central-directory record comes last is the manifest, and each earlier
  copy is superseded and reported as the warning `W_ORPHAN_MEMBER` (§ 2.3).
* Every ZIP entry name follows the path rules of § 2.1.
* No entry exceeds the per-member uncompressed-size cap; the uncompressed
  sizes of all entries together do not exceed the total cap (§ 6.1).
  A validator **MUST NOT** decompress an entry that exceeds a cap, nor any
  member payload once the total cap is exceeded.
* **Warning:** every entry other than the current `manifest.json` and
  directory entries is referenced by a member `path` (orphans, § 2.1, § 2.3).

Manifest:

* `manifest.json` exists (the last entry of that name, § 2.3), is within the
  JSON size and depth caps, and parses as UTF-8 JSON to an object; it
  conforms to the JSON Schema. Among other things the schema check rejects a
  root `byte_order` other than `"little"` (§ 2.2).
* `qvf_version` is `1`, or the withdrawn `2`, which a validator reads as `1`
  for every check, the JSON Schema check included, and reports as the warning
  `W_VERSION_WITHDRAWN` (§ 3.1); `source` carries `program`, `version`, and
  `calculation`, with `program` and `version` non-empty.
* `sections` is an array of objects, each with a string `id`, a string `kind`,
  and a `members` object.
* Section `id` values are unique, and none is `auto_open`, `bookmarks`,
  `camera` or `crossfade` (reserved `viewer_defaults` keys, § 3.1, § 3.4).
* Every `kind` is canonical (§ 5) or a vendor kind `x_<vendor>.*` (§ 7.3).
* Extension governance (§ 7): a `critical: true` section whose kind is neither
  canonical nor a declared vendor namespace is an error.
* Root blocks agree (§ 3.6): every energy of `energies` stated for the method
  that `provenance.method` names agrees with `provenance.scf_energy`, and
  `energies.components.zpve` with `thermochemistry.zpve_eh`, within 1e-8
  hartree. In an archive with exactly one `structure` section, its `charge`
  and `multiplicity` equal `provenance.charge` and `provenance.multiplicity`
  where both are present (§ 5.1).

Members and kind-specific rules:

* Every member spec is an object with a string `path` that follows § 2.1.
* Every declared member `path` exists in the archive.
* Every member `size`, when present, is a non-negative integer equal to the
  uncompressed size the ZIP central directory records for the member's entry
  (§ 4.2). The check needs no decompression and is made before the member is
  read.
* Every declared member `sha256` matches the stored bytes.
* Every JSON member is within the JSON size and depth caps and parses as
  UTF-8 JSON.
* Every binary member that declares a `dtype` uses a § 4.2 dtype name, and
  its byte length equals `itemsize × ∏(shape)`.
* Every JSON member whose section kind and role have a payload definition
  (§ 5) conforms to that `$defs` entry of the JSON Schema. This is part of the
  JSON Schema check.
* A `structure` payload's periodicity contract (§ 5.1) holds: `pbc` is
  present whenever `lattice_vectors` is non-null; `lattice_vectors` is non-null
  whenever any `pbc[i]` is true; and `dimensionality`, when present, equals the
  number of true entries in `pbc`.
* A `structure` section's `charge` and `multiplicity` are possible for the
  atoms of its payload (§ 5.1, *Chemical identity*): with `charge`, the
  electron count N = Σ `atomic_number` − `charge` is not negative, and with
  `multiplicity` too, `multiplicity` − 1 is at most N and has the parity of N.
  Σ `atomic_number` excludes ghost atoms (`ghost: true`, § 5.1, *Ghost
  atoms*).
* A `structure` payload's `regions` (§ 5.1, *Named atom regions*): every
  index of a region's `atoms` and `boundary_bonds` is an atom of the
  payload, from 0 to its atom count − 1; region names are unique; no atom is
  in regions of two of the roles `qm`, `qm2` and `mm`; a `boundary_bonds`
  pair joins two different atoms, and its second atom is one of its
  region's `atoms`. A violation is `E_MEMBER_MALFORMED`; it needs no JSON
  Schema engine.
* **Warning:** every `boundary_bonds` pair's first atom is in a `qm` or
  `qm2` region of the same payload (`W_REGION_LINK_BOUNDARY`). In an archive
  with exactly one `structure` section, no atom of its `active` regions is
  in the root `constraints.frozen_atoms` (`W_REGION_ACTIVE_FROZEN`). Neither
  needs a JSON Schema engine.
* `volume.difference.operand_a`/`operand_b` resolve when present.
* `reaction.waypoints.trajectory_ref` resolves to a `trajectory` section.
* A section's `structure_ref`, when present, resolves to a `structure`
  section, and its `run_ref` to a `run.record` section (§ 4.1).
* A standalone `bonds` section whose `structure_ref` names a `structure`
  section: every pair's `i` and `j` is an atom of that structure, from 0 to
  its atom count − 1 (§ 5.1). A `bonds` section without `structure_ref`, and
  the `bonds` member of a `structure` section, are not checked against an atom
  count.
* Periodic bond images (§ 5.1): every `bonds` or `bond_orders` pair that
  carries an `image` belongs to a structure with a periodic axis, has a zero
  component along every axis that is not periodic, is not a self-bond with a
  zero image, and is not the bond of another imaged pair, `(i, j, n)` and
  `(j, i, −n)` being one bond.
* `structure.symmetry` site map (§ 5.7): `atom_sites` comes with `sites` and
  `operations`, has one entry per atom of the section's structure, names
  existing sites and operations, has no translation along an axis that is
  not periodic, and generates every atom's position within `site_tolerance`.
* `bands`: a rank-4 `projections` and an `occupations` have the
  `[n_spin, n_k, n_bands]` extents of `eigenvalues`, and a rank-3
  `projections` has its `[n_k, n_bands]` (§ 5.6).
* **Warning:** a `dos.projected` section has a channel (§ 5.6): its
  `channels`, when present, is not an empty array, and the channel axis of
  its `projections` (`[n_channels, n_points]` or
  `[n_spin, n_channels, n_points]`) is not of length 0. A violation is
  `W_DOS_CHANNELS_EMPTY`; it needs no JSON Schema engine.
* `trajectory` and `reaction.path` (§ 5.5): `coords` are float32 only when
  `metadata.precision` is `"float32"`, and `precision`, when present, names
  the dtype of `coords`. Against a `coords` of shape `[n_frames, n_atoms, 3]`,
  `velocities` and `gradient` are `[n_frames, n_atoms, 3]`, `times`,
  `energies` and, for a trajectory, `cell_volumes` and `temperatures` are
  `[n_frames]`, and `lattice` is `[3, 3]` or `[n_frames, 3, 3]`. The binary
  `energies` agree with `metadata.energies` within 1e-10 hartree. A
  trajectory that carries `lattice` has `metadata.pbc`, and one whose
  `metadata.pbc` has a `true` entry carries `lattice`. Each `lattice` is read
  in its own convention (§ 4.3); a validator never compares or converts one
  carrier against another.
* `forces` and `hessian` (§ 5.10, § 5.11): `gradient` is `[n_atoms, 3]`,
  `stress` is `[3, 3]`, `matrix` is square with an extent 3N divisible by 3,
  and `hessian` `meta.atom_masses_amu`, when present, has N entries. When the
  section's structure resolves (the section-level `structure_ref`, else
  `meta.structure_ref`, else the archive's only `structure` section),
  `n_atoms` and N equal its number of atoms. A `meta.structure_ref` names a
  `structure` section.
* `vibrations.hessian_ref`, when present, names a `hessian` section (§ 5.5).
* `excited_states` (§ 5.12): the `index` values of `states` are unique and
  ascending, and `meta.n_states`, when present, equals the number of states.
  The section's `wavefunction_ref` and every state's `nto_ref` name
  `wavefunction.gto` sections, and every `density_ref` a
  `volume.transition_density` or `volume.difference` section. When
  `wavefunction_ref` names a `wavefunction.gto` section, every contribution's
  `from_mo` and `to_mo` is a row of its coefficient member: of
  `mo_coefficients`, else of `mo_coefficients_alpha` or
  `mo_coefficients_beta` as `spin` selects, and of both when `spin` is
  absent. The rows are read from the manifest `shape` of the member.
* Unrestricted NTOs (`wavefunction.gto`, § 5.3): each alpha/beta metadata
  channel has one nonnegative, non-increasing weight and one energy per
  coefficient row; optional `n_mo` agrees. The state reference resolves, and
  exactly one opposite-role section exists for the same state, with the
  same spin layout and equal row counts and weights per spin. Findings use
  `E_MEMBER_MALFORMED` for channel/pair inconsistencies and
  `E_REF_UNRESOLVED` for missing/ambiguous partners or state references,
  located at the affected section's `members/mo_metadata`. A unit weight
  sum is not imposed because normalization is conditional.
* A one-dimensional spectrum's `states_ref`, when present, names an
  `excited_states` section, and every `peaks[].assignment.state_index` is the
  `index` of one of its states (§ 5.4).
* A one-dimensional spectrum's `cut.plane_ref`, when present, names a
  `spectra.2d` section, and the `states_ref` of a `spectra.2d` section's
  `metadata`, when present, names an `excited_states` section (§ 5.4). A
  violation is `E_REF_UNRESOLVED`.
* `spectra.2d` (§ 5.4): `intensities` has the shape [n_x, n_y] of the
  members `x` and `y`, and the values of `x` and of `y` are finite and
  strictly monotonic. A violation is `E_MEMBER_MALFORMED`.
* A `volume.transition_density` section's `excited_states_ref`, when present,
  names an `excited_states` section, and its `state_index` is the `index` of
  one of its states (§ 5.2).
* A `volume.density`, `volume.spin` or `volume.orbital` section's
  `wavefunction_ref`, when present, names a `wavefunction.gto` section. When
  it does, three rules hold for a `volume.orbital` section: its `spin` is
  absent if the wavefunction section carries `mo_coefficients`, its
  `mo_index` comes with a `spin` if that section carries the α and β
  coefficients, and its `mo_index` is a row of `mo_coefficients`, else of the
  `mo_coefficients_alpha` or `mo_coefficients_beta` that `spin` selects, read
  from the manifest `shape` of that member (§ 5.2, *Volumes of a
  wavefunction*). Each violation is `E_REF_UNRESOLVED`, located at the
  section field.
* `job.spec`: the `structure_ref` of the `spec` payload, when present, names a
  `structure` section (§ 5.9). The payload's `solvation`, `scf`, `geometry` and
  `resources` objects are checked by the JSON Schema check like the rest of
  the payload. A `run.record` `job_ref`, when present, names a `job.spec`
  section (§ 5.8).
* `reaction.scheme` (§ 5.14): every participant's `structure_ref` names a
  `structure` section; the step `id` values are unique within the payload;
  and no `structure_ref` occurs twice within one role of one step.
* `preview` (§ 5.15): a member whose `media_type` is `image/png` begins with
  the PNG signature and one whose `media_type` is `image/jpeg` with
  `FF D8 FF`; an `image/svg+xml` member decodes as UTF-8 and contains `<svg`.
* `wavefunction.gto` (§ 5.3): every coefficient member has rank 3 with a last
  extent of 2 when `mo_metadata` says `complex: true` (or
  `coefficient_encoding: "complex_split_last_axis"`), and rank 2 otherwise;
  every `symmetry_labels` array, at the top level or in a spin channel, has
  one entry per entry of its `energies`; `overlap` and the density members are
  `[n_ao, n_ao]`, with n_ao counted from the `basis` shells (its `n_ao` when
  the shells cannot be read); `density_matrix` appears only with
  `mo_coefficients`, and `density_matrix_alpha` and `density_matrix_beta` only
  together and only with the α and β coefficients; and `basis.n_electrons`,
  when present, equals the sum of the occupations over both spin channels
  within 1e-6, unless `occupation_semantics` is `transition_weight`.
* A `basis.n_electrons` and a root `provenance.n_electrons` that are both
  present are equal (§ 3.2, § 5.3).
* When a `wavefunction.gto` section carries `overlap`, its diagonal agrees
  with the self-overlaps that Appendix A.1 gives for the `basis` payload, to a
  relative tolerance of 1e-6 (Appendix A.1, *Verifying with `overlap`*).
* Volumes (§ 5.2): the `data` of `volume.laplacian` is `[nx, ny, nz]`, of
  `volume.vector` `[nx, ny, nz, 3]`, of `volume.complex` `[nx, ny, nz, 2]`
  and of `volume.series` `[n, nx, ny, nz]`; a `volume.series` `axis` has one
  `values` entry, and one `labels` entry when it has labels, per slab, and
  its `trajectory_ref`, when present, names a `trajectory` or `reaction.path`
  section.
* Grids (§ 5.2): a grid payload's `structure_ref`, when present, names a
  `structure` section. When `periodic[a]` is true and the grid's structure
  resolves (the section-level `structure_ref`, else the grid's
  `structure_ref`, else the archive's only `structure` section), that
  structure's `pbc[a]` is true, and `voxel_vectors[a] × (shape[a] − 1)` when
  `includes_endpoint` is true or absent, or `voxel_vectors[a] × shape[a]`
  when it is false, equals lattice row `a` of the structure converted to bohr
  within 10⁻⁶ relative. The grid `units.data` of a `volume.density`,
  `volume.transition_density`, `volume.potential`, `volume.rdg` or
  `volume.laplacian` section, when it is a unit name, is the one § 4.3 fixes
  for the kind (`e_per_bohr3`, `e_per_bohr3`, `hartree_per_e`,
  `dimensionless`, `e_per_bohr5`), or the finding is `E_UNIT_CONTRADICTED`.
* The property kinds (§ 5.13): a `properties.elastic` `stiffness` and
  `compliance` are symmetric to within 1e-6 of their largest entry; in a
  `properties.dielectric` payload, `static` equals `electronic` + `ionic`
  within 1e-6 when all three are present, and `born_charges` has one tensor per
  atom of the section's structure when that resolves (the section-level
  `structure_ref`, else the archive's only `structure` section); each
  violation is `E_MEMBER_MALFORMED`. A `properties.electric` `dipole` agrees
  with the root `dipole_moment` within 1e-6 debye (`vector` against
  `vector_debye`, `total` against `total_debye`), or the finding is
  `E_ROOT_INCONSISTENT`. In a `properties.magnetic` payload a `symmetrized`
  magnetizability `tensor` is symmetric within 1e-6 of its largest absolute
  entry, `diamagnetic` + `paramagnetic` and `explicit` + `response` equal
  `tensor` entry by entry, and `isotropic` equals one third of its trace,
  each within 1e-6 of the tensor's largest absolute entry; each violation is
  `E_MEMBER_MALFORMED`. The payloads `properties.electric`,
  `properties.elastic`, `properties.dielectric` and `properties.magnetic`
  conform to the `$defs`
  definitions of § 5.13.
* `wavefunction.bloch` (§ 5.3.1): `mo_coefficients` is
  `[n_k, n_spin, n_mo, n_ao, 2]` with `n_spin` 1 or 2, and `energies` and
  `occupations` have its `[n_k, n_spin, n_mo]`; the `kpoints` payload lists
  n_k k-points and, when present, n_k `labels` and n_k `weights` that sum to
  1 within 1e-6; `mo_metadata` `n_spin` (1 for `restricted`, 2 for
  `unrestricted`), `n_mo` and `n_ao`, and `basis.n_ao`, agree with those
  axes, and `mo_metadata.n_mo_per_k` has n_k entries of at most `n_mo`. The
  section's structure (the section-level `structure_ref`, else
  `basis.structure_ref`) is a `structure` section with at least one periodic
  axis.
* The JSON members `bands.kpath`, `dos.coop.meta`, `dos.cohp.meta`,
  `fermi_surface.mesh`, `phonon_bands.qpath`, `phonon_dos.meta`,
  `equation_of_state.fit` and `run.record.files` conform to the `$defs`
  payload definitions their tables name (§ 5.6, § 5.8).
* `run.record`: `input` and `log` members decode as UTF-8; every key of the
  `files` index names a member that exists in the section.
* `atom_properties`: every `custom.<name>` member has an entry named
  `custom.<name>`, a JSON object, in the section's `meta` member (§ 5.7); a
  missing `meta` member, or one without that entry, is an error for that
  member. The `meta` payload itself is checked against
  `$defs/AtomPropertiesMetaPayload` like any payload definition.
* A one-dimensional spectrum's `frequencies`, `intensities` and, when
  present, `x` have the same length — a part of `SpectrumPayload` that JSON
  Schema cannot express (§ 5.4).
* A one-dimensional spectrum with `sampling` `curve` or `histogram` has
  strictly monotonic `frequencies`, increasing or decreasing, and the steps
  of a `histogram` are equal within a relative 10⁻⁶ of the first: two rules
  its payload definition cannot express (§ 5.4). A violation is
  `E_PAYLOAD_SCHEMA`.
* The `anharmonic` block of a `vibrations` `metadata` payload, with n_modes
  the leading dimension of the section's `displacements`: `fundamentals` and
  `fundamental_ir_intensities` have n_modes entries; `constants` is
  n_modes × n_modes and symmetric (x_ij and x_ji both `null`, or within
  1e-6 × max(1, |x_ij|, |x_ji|)); the fundamental of a mode whose
  `frequencies` entry is negative is `null`; every `mode_index` of a band and
  every mode of a resonance is below n_modes; a band lists each mode once and
  has two or more quanta in all. A spectrum peak's `assignment.modes` lists
  each mode once. Rules the payload definitions cannot express (§ 5.4,
  § 5.5); a violation is `E_PAYLOAD_SCHEMA`.
* A `diffraction.powder` pattern's `x`, `intensities` and, when present,
  `uncertainties` have the same length, and every `two_theta_deg` of a
  `diffraction.reflections` row has one entry per line of the payload's
  `radiation.lines`, none without lines: two rules their payload definitions
  cannot express (§ 5.17). A violation is `E_PAYLOAD_SCHEMA`.
* Every node index of a `pores.network` edge names a row of the payload's
  `nodes`, an edge from a node to itself has an `image` other than
  `[0, 0, 0]`, every `system` of a node names a row of `systems`, and a
  `pores.size_distribution` payload's `diameters_angstrom` and `values` have
  the same length: four rules their payload definitions cannot express
  (§ 5.18). A violation is `E_PAYLOAD_SCHEMA`.
* `surface.points` (§ 5.20): every per-point member (`areas_angstrom2`,
  `atom_index`, `charge`, `charge_corrected`, `potential`, `switching`,
  `weight`, `custom.<name>`) has the shape [n_points], with n_points the
  leading dimension of `points`; every `areas_angstrom2` value is finite and
  positive; every `atom_index` value names an atom of the section's
  structure when that resolves; and every `custom.<name>` member has an
  entry in `meta.custom`. Each violation is `E_MEMBER_MALFORMED`.
  `meta.atom_radii_angstrom` has one entry per atom of that structure, or
  the finding is `E_PAYLOAD_SCHEMA`.
* An `electrochemistry.series` payload's `x`, `y` and, when present,
  `uncertainties` have the same length, and an `electrochemistry.impedance`
  payload's `frequencies_hz`, `z_real` and `z_imaginary` have the same
  length: two rules their payload definitions cannot express (§ 5.19). A
  violation is `E_PAYLOAD_SCHEMA`.
* `energy_decomposition` (§ 5.16): there are at least two interacting fragments (no
  `parent`), their atom sets are disjoint, every atom index addresses an atom
  of the section's structure when that resolves (the section-level
  `structure_ref`, else the first structure), a fragment's `region`, when
  present and that structure's payload was read, names one of its
  `regions` (else `E_REF_UNRESOLVED`) whose `atoms` equal the fragment's as
  a set, and a sub-fragment's `parent`
  is an interacting fragment whose atoms include the sub-fragment's. Every
  term's `fragments` and `parent` index is in range, no term is its own
  ancestor, and the key of § 5.16 (`name`, `fragments`, `spin`, `parent`) is
  unique. Exactly one term is the interaction (`interaction` without
  `fragments`, `spin` or `parent`). The indices of every sum rule are in
  range, and the pair `index` values are unique per `spin`, `donor` and
  `acceptor` are in range, and a `nocv` table states its
  `eigenvalue_convention`. Each violation is `E_MEMBER_MALFORMED`. When
  `periodic` is present, every `kpoint_eigenvalues` and `kpoint_energies`
  array has one entry per k-point (`E_MEMBER_MALFORMED`). Every energy is in
  an energy unit (`hartree`, `ev`, `kcal_per_mol`, `kj_per_mol`, or a legacy
  spelling of `hartree` or `ev`), or the finding is `E_UNIT_CONTRADICTED`.
  Every declared sum rule holds: the energies of `parts`, converted to
  hartree, add up to that of `total` within `tolerance` (default 1e-6
  hartree), or the finding is `E_SUM_RULE`. The section's `wavefunction_ref`
  names a `wavefunction.gto` or `wavefunction.bloch` section, and every pair's
  `density_ref` a `volume.difference` section, or the finding is
  `E_REF_UNRESOLVED`.
* A `volume.difference` section's `decomposition_ref`, when present, names an `energy_decomposition`
  section; when `decomposition_role` is `orbital_pair` the section has a `pair_index`,
  and `pair_index` with `pair_spin` (absent: `restricted`) names a pair of
  that section's `orbital_pairs`. A violation is `E_REF_UNRESOLVED`.
* **Warning:** every declared unit is a unit name of § 4.3 (*Declared
  units*): each value of the `units` object of a JSON member of a canonical
  kind, and of the `meta.units` object of an `excited_states` payload; a
  one-dimensional spectrum's `x_units`, `y_units` and
  `broadening.units`; the `units` of a `volume.series` `axis`; and the
  `units` of every `{value, units}` object directly under `provenance`, which
  may also be a legacy spelling. This
  rule needs no JSON Schema engine. The schema types the same strings, so a
  validator that runs it also reports the schema finding.

### 6.1 Resource limits

A validator reports an error when an archive exceeds one of the caps below.
Validators **SHOULD** use the reference values, which are the defaults of the
reference validators; producers **SHOULD** stay within them so that their
archives validate everywhere.

| Quantity | Reference value |
|---|---|
| Uncompressed size of one ZIP entry | 8 GiB |
| Total uncompressed size of all ZIP entries | 64 GiB |
| Size of `manifest.json` or of one JSON member | 256 MiB |
| Nesting depth of JSON arrays and objects | 64 — a top-level `[]` or `{}` has depth 1, a scalar depth 0 |

Compression ratio is not a format validity limit: valid constant arrays can
compress by more than 1000:1. The size caps above and the requirement never to
inflate past the declared uncompressed size bound decompression independently
of compression ratio. Readers **MUST** reject a mismatch between actual and
declared size or a CRC-32 mismatch as `E_ZIP_UNREADABLE`.

The reference APIs retain `max_ratio` as an optional, stricter application
policy for compatibility, with `0` disabling it by default. A positive value
applies to compressed entries of at least `ratio_exempt_bytes` (default 1 MiB);
STORE entries remain exempt. `E_COMPRESSION_RATIO` identifies rejection by this
explicit policy, not a malformed QVF archive.

### 6.2 Finding codes

Conforming validators **SHOULD** report each finding with the stable code
listed in Appendix B ("Validation finding codes"), so that tools, bindings,
and test suites match findings by code rather than by message text. A finding
carries exactly one code: `E_…` codes are errors, `W_…` codes are warnings.
The conformance suite's negative corpus (`conformance/negative/`) holds a
must-fail archive for each rule, naming the code it must produce.

---

## 7. Extension and versioning model

### 7.1 `qvf_version`

Integer. v1 = `1`. A value > `1` signals breaking changes; a v1-only consumer
**MUST** refuse such files, except the withdrawn `2`, which it **SHOULD** read
as `1` (§ 3.1). Minor, backward-compatible growth (new optional
kinds, new optional members) does **not** bump the integer — capability is
detected via supported-kind checking and the `extensions` block.

### 7.2 Canonical kinds

Canonical kinds appear in the schema and § 5. They may grow in minor revisions;
no canonical kind may be removed or have its required members changed without a
major version bump.

### 7.3 Vendor namespace `x_<vendor>.*`

Any kind matching `x_<vendor>.<specific>` is a vendor extension. `<vendor>`
**SHOULD** be a DNS-like identifier (`x_orca`, `x_pyscf`, `x_vasp`). Vendor
members must be valid JSON, binary or opaque binary member specs (§ 4.2);
an opaque member, such as an image, **SHOULD** carry its `media_type`.
Registering the namespace in `registry.json` (`vendor_namespaces`) records
who uses it and is advisory (`GOVERNANCE.md`). A consumer **MUST** list vendor
sections as present-but-unsupported unless the extension is `critical: true`.
Unknown *non-vendor* kinds are not valid QVF.

For example, ASCENT's advisory `x_ascent` registration carries non-critical
`x_ascent.dataset` records beside canonical `structure` sections. Registering
that prefix does not make its private dataset payload a canonical QVF kind.

### 7.4 Root `extensions` block and per-section `critical`

The manifest root may declare vendor extensions:

```jsonc
{ "extensions": { "x_orca": { "version": "1.0", "schema_uri": "…", "critical": false } } }
```

Each section may carry `critical` (default `false`). If `critical: true` and the
consumer does not support the kind, the consumer **MUST** refuse to open the
file rather than silently drop the section. Use `critical: true` only when the
section changes correct interpretation of the rest of the file (e.g. an ECP that
alters the effective electron count).

### 7.5 Promoting a vendor kind to canonical

1. The kind is used in production by ≥ 2 independent producers for ≥ 1 minor
   cycle.
2. A spec PR adds it to § 5, the schema `oneOf` branches, and the validator.
3. Its member contract is stable across the two producers.
4. At least one reference consumer renders it.

The maintainer may promote a kind before the first criterion is met, as a
maintainer decision recorded in `GOVERNANCE.md` and `registry.json`;
`spectra.epr` and `wavefunction.bloch` (§ 5.3.1) were promoted that way. A
kind promoted before a second independent producer ships it carries
`"status": "provisional"` in its `registry.json` `promotions` entry. A
provisional kind is canonical in every respect (§ 7.2): producers may emit it,
consumers may rely on it, and any revision it needs is additive. It becomes
final, and loses the status, when a second producer ships it.

---

## 8. Conformance

### 8.1 Producer conformance

A conforming producer **MUST**:

* write a valid ZIP with `manifest.json` at the root;
* set `qvf_version` to `1`;
* include `source.program`, `source.version`, `source.calculation`;
* use unique section ids matching `^[A-Za-z0-9_.-]+$`, other than the reserved
  `auto_open`, `bookmarks`, `camera` and `crossfade` (§ 3.4);
* use canonical kinds or `x_<vendor>.*`;
* include only member paths that exist in the ZIP and follow § 2.1 (relative,
  `/`-separated, no `..` segments), and write each ZIP entry name once —
  except `manifest.json` when updating an archive in place, whose new
  manifest is the last entry (§ 2.3);
* compute sha256 over the exact stored bytes of each member, and write a
  member's `size`, when it writes one, as the uncompressed byte count of the
  member's entry (§ 4.2);
* write `byte_order`, when it writes it, as `"little"` (§ 2.2);
* write numeric fields in the units of § 4.3, and name every declared unit
  with a unit name of § 4.3;
* write binary payloads matching the declared dtype and shape, little-endian;
* ensure JSON members parse as UTF-8 JSON, and that every JSON member with a
  payload definition (§ 5) conforms to it;
* write `pbc` in every `structure` payload that carries `lattice_vectors`, and
  keep `dimensionality` — if emitted at all — equal to `sum(pbc)` (§ 5.1);
* point every `structure_ref`, `run_ref` and `trajectory_ref` on a section at
  a section of the kind it names (§ 4.1, § 5.5), and likewise every reference
  of an excited-state calculation: `wavefunction_ref`, `nto_ref`,
  `density_ref`, `states_ref` and `excited_states_ref` (§ 5.12), every
  participant of a `reaction.scheme` (§ 5.14) and every `run.record`
  `job_ref` (§ 5.8);
* write a structure's `charge` and `multiplicity` only as values possible for
  its atoms, and equal to those of `provenance` in an archive with one
  `structure` section (§ 5.1);
* write the atom indices of a standalone `bonds` section that carries a
  `structure_ref` as atoms of the structure it names (§ 5.1);
* give every `preview` member its `media_type`, and write an SVG `image` that
  references no external resource and contains no script (§ 5.15);
* declare each `x_<vendor>` namespace in root `extensions` when any section in
  that namespace is `critical: true`;
* set `critical: true` only when consumer support is truly required.

A conforming producer **SHOULD** include `provenance` when known; include
`citations` when results depend on citable methods/bases/functionals; prefer a
specific `volume.*` kind over `volume.generic`; use a vendor namespace for
experimental payloads; set `structure_ref` on every standalone `bonds` section
of an archive with several structures (§ 5.1); stay within the reference
resource limits of § 6.1; and run a validator on its own output in tests.

### 8.2 Consumer conformance

A conforming consumer **MUST**:

* read `manifest.json` by name, not by ZIP entry order, and use the entry
  whose central-directory record comes last when there are several (§ 2.3);
* ignore every ZIP entry the manifest does not reference: orphans and
  superseded manifests (§ 2.1, § 2.3);
* sanity-check `qvf_version`, `source`, and `sections`;
* verify sha256 before using a member's bytes;
* interpret only kinds it supports;
* report unsupported vendor sections without corrupting or misinterpreting them;
* respect declared dtype, shape, and units, reading a legacy unit spelling
  as the unit name it stands for (§ 4.3);
* take per-axis periodicity from `pbc`, and never draw, replicate along, or
  measure an extent from a lattice row whose axis is non-periodic (§ 5.1);
* read a payload's atom indices against the structure named by the section's
  `structure_ref` when the section has one, in preference to a `structure_ref`
  inside the payload (§ 4.1), and the bonds of a standalone `bonds` section
  without one against the first structure (§ 5.1);
* find sections by kind and reference, never by a conventional id such as
  `structure`, and open an archive with several structures, none of them
  named `structure`, showing its first structure (§ 4.1);
* open a file whose `viewer_defaults` carries a malformed or unknown hint,
  ignoring that hint (§ 3.4);
* render an SVG `preview` member, if at all, without running scripts or
  fetching external resources (§ 5.15);
* honor the per-section `critical` flag and the root `extensions` `critical`
  flags, refusing to open when an unsupported extension is critical.

A conforming consumer **SHOULD** read an archive stamped `qvf_version: 2` as
`1` (§ 3.1), refuse an archive with duplicate ZIP entry
names other than `manifest.json`, refuse an archive whose `byte_order` is not
`"little"` (§ 2.2), and apply the § 6.1 resource limits before decompressing or parsing a
member (§ 2.1).

A consumer **MAY** require specific kinds for a given operation (a band plotter
may refuse a file without `bands`; a structure viewer may open it and ignore all
scalar fields).

---

## 9. Known open items (informative)

These are acknowledged limitations of v1, not defects:

1. **Endianness tag.** dtype names do not carry byte order. v1 archives are
   little-endian and may say so once, with the root `byte_order` (§ 2.2);
   a per-dtype prefix such as `<f8` changes the dtype vocabulary and is a
   candidate for the next major version.
2. **k-resolved Bloch wavefunctions.** `wavefunction.gto` covers molecular
   systems and the Γ-point; k-resolved orbitals over an atom-centred
   Gaussian basis are carried by `wavefunction.bloch` (§ 5.3.1), which is
   provisional until a second producer ships it. Not yet covered: k-resolved
   density matrices (the spin-density restart payload of
   `x_vibeqc.bloch_wavefunction` stays in that vendor section), two-component
   (spinor) Bloch orbitals, and Bloch orbitals over other bases such as plane
   waves or numeric atomic orbitals; producers may use `x_<vendor>.*` for
   those meanwhile.
3. **NMR and EPR schema tightening.** The `spectra.nmr` and `spectra.epr`
   payloads are typed but permissive in v1 (§ 5.4): their known fields are
   checked and every object stays open until producer conventions settle.
4. **Fermi-surface meshes.** v1 assumes a Γ-centered uniform Monkhorst-Pack
   grid.
5. **Cartesian `wavefunction.gto` shells have little mileage.** The
   convention is fully specified (Appendix A.1: one `N_i` per shell, from the
   total `l`), but `pure: false` has far less cross-consumer mileage than
   `pure: true`, and the per-component normalization trap described there has
   already been hit in practice — by the reference producer's own two
   readers, which is how it was found. A producer can now make its archives
   checkable: with the `overlap` member (§ 5.3) every reference validator
   compares the stored diagonal with Appendix A.1 and reports a `d_xy`
   self-overlap of 1 rather than 1/3 as `E_NORMALIZATION`. The check covers
   producers only; a consumer that evaluates AOs still has to test its own
   evaluator on a Cartesian d shell (the corpus archives
   `wavefunction_cartesian.qvf` and `wavefunction_overlap.qvf` carry the
   numbers), because a spherical-only test will not catch the trap.
6. **QTAIM position unit.** The ångström default for `topology.qtaim`
   positions (§ 5.7) is provisional pending a maintainer decision; producers
   should declare `units.position`.
7. **Unit names of compound quantities.** The unit vocabulary of § 4.3
   names the compound units that QVF fields are fixed in or commonly take
   (`e_per_bohr3`, `angstrom-1`, `states_per_ev`, `hartree_per_bohr`, …),
   as a closed list. It has no name for the atomic unit of a magnetic dipole
   (e ħ / mₑ), the Bohr magneton, an orbital amplitude
   (bohr^(−3/2)), a mass weighted Hessian or an atomic unit of
   velocity, so those fields keep the units of § 4.3 and the payload tables
   and are not declared. Adding a name is an additive change, as
   `e2_bohr2_per_me`, the atomic unit of magnetizability, was for
   `properties.magnetic` (§ 5.13).
8. **Two-dimensional drawings.** v1 has no canonical kind for an editable
   drawing of molecules or of a scheme: the drawing formats in use (Ketcher's
   KET, ChemDraw's CDXML, the 2-D coordinates of an MDL molfile) are
   program-specific, and one producer writes drawings into QVF today. Such a
   drawing travels in its producer's vendor section, as vibe-sketch's
   `x_vibesketch.document` does. What a drawing *means* has canonical
   carriers: the identity of each species on its `structure` section (§ 5.1),
   the scheme as `reaction.scheme` (§ 5.14) and the picture as `preview`
   (§ 5.15).
9. **Reaction energies.** `reaction.scheme` (§ 5.14) specifies a step's
   reaction energies as version 1 of `energies`. Further quantities (for
   example zero-point-corrected energies) and an isotope-aware thermochemistry
   are additive revisions, left until a producer needs them.
10. **X-ray and Mössbauer units.** The unit vocabulary of § 4.3 has no name
   for the megabarn of an X-ray cross section (its one area unit,
   `angstrom2`, came later, for σ-profiles), a velocity (the mm/s
   of a Mössbauer spectrum) or a magnetic flux density (the tesla of a
   hyperfine field). `spectra.xas` and `spectra.xes` therefore state a cross
   section through `xray.intensity` without `y_units`, and `spectra.mossbauer`
   fixes its units by field name, as `spectra.epr` does with MHz (§ 5.4). A
   later revision may add names, which is an additive change.
11. **Powder diffraction.** `diffraction.powder` and
   `diffraction.reflections` (§ 5.17) are provisional. They carry series and tables as JSON; a binary
   member for very long patterns, a reference from a table to its pattern,
   intensities per radiation line, single-crystal and two-dimensional data,
   and the results of indexing or refinement are left to later, additive
   revisions.
12. **Pore analysis.** `pores.summary`, `pores.network` and
   `pores.size_distribution` (§ 5.18) are provisional. They carry scalars, tables and series as JSON. A
   format-defined fingerprint of the geometry alone (the proposal uses the
   digest of the structure member), per-atom rather than per-element radii,
   a kind or role for probe surfaces and sampled void fields (ordinary
   `volume.generic` data today), per-direction free-sphere diameters,
   per-system volumes, binary members for very large networks, and results
   for non-spherical probes or flexible frameworks are left to later,
   additive revisions.
13. **Electrochemistry.** `electrochemistry.series` and
   `electrochemistry.impedance` (§ 5.19) are provisional, accepted by the
   maintainer on 2026-12-10. They carry series as JSON. Canonical transport
   kinds (transmission and current-voltage curves, today the vendor kinds
   of one producer), a reference from
   a calculated potential to the reaction step it comes from, a typed
   vocabulary for equivalent circuits and fit parameters, capacitance or
   admittance against the frequency, per-point uncertainties of an
   impedance, series with two varying conditions, binary members for long
   transients, and a shared source definition for measured data of every
   kind are left to later, additive revisions.
14. **Ghost atoms and named regions.** The per-atom `ghost` field and the
   `regions` of a `structure` payload (§ 5.1) are provisional, accepted by
   the maintainer on 2026-12-10. Link-atom positions stored in the whole
   system (without the QM subsystem as a second structure), roles for the
   layers of an embedded-cluster model (point charges, capped ECPs; `x_`
   names meanwhile), regions that change along a trajectory, a check of a
   region's `charge` and `multiplicity` against its atoms, and ghost flags
   on the atoms of a trajectory's own `metadata` are left to later, additive
   revisions.
15. **Spectrum sampling and two-dimensional spectra.** `sampling`, the
   Voigt and pseudo-Voigt line shapes and the cut block of one-dimensional
   spectra, and the kind `spectra.2d` (§ 5.4), are accepted by the
   maintainer on 2026-12-10; `spectra.2d` is provisional. A default for an
   absent `sampling`, histograms with bins of different widths (bin edges),
   several y series in one payload, a model for widths that vary with x, a
   kind or field for optical emission (today `spectra.generic`), a kind of
   its own for σ-profiles, the unit name `e_per_angstrom2`, cross sections
   as a plane's intensity, axes of a plane other than photon energies (2D
   IR or 2D electronic spectra), a contributions member of a cut, and the
   checks that the planes of one group hold one plane per component and
   that total = direct + interference are left to later, additive
   revisions.
16. **Magnetic properties.** `properties.magnetic` (§ 5.13) is provisional,
   accepted by the maintainer on 2026-12-10. It carries the magnetizability
   only. The rotational g tensor, nucleus-independent shieldings and other
   magnetic response tensors, a frequency-dependent magnetizability, and
   both the raw and the symmetrized tensor in one payload are left to later,
   additive revisions.
17. **Surfaces sampled at points.** `surface.points` (§ 5.20) is
   provisional, accepted by the maintainer on 2026-12-10, and specifies the
   cavity of a continuum solvation model. Triangulated surfaces with vertex
   arrays (GEPOL tesserae, Hirshfeld surfaces), vector values per point, a
   role for the Gaussian exponent of a charge, the energy of a COSMO-RS
   solvent cavity, and validator checks of the reported totals are left to
   later, additive revisions.

---

## 10. Governance and stewardship

QVF is an **open standard**. It was created by and is stewarded by the
[vibe-qc](https://vibe-qc.com) project — that origin is explicit — but the format
is **producer-neutral by design** (§ 1) and its specification and reference
implementations are Apache-2.0, so any code may implement a conforming producer
or consumer, including a proprietary one, with no obligation back to vibe-qc.
vibe-qc's own non-standard data lives under the `x_vibeqc.*` vendor namespace,
exactly like any other adopter's.

The governance model, versioning policy, change process, and the
vendor→canonical promotion process are described in `GOVERNANCE.md`; the
machine-readable list of canonical kinds and registered vendor namespaces is in
`registry.json` (kept in lock-step with the schema). Stewardship is intended to
broaden as independent producers adopt the format.

---

## Appendix A. AO ordering, primitive normalization, and component naming

A `wavefunction.gto` or `wavefunction.bloch` section is only correct if the
MO coefficients, the AO ordering, and the primitive normalization all agree with **A.1–A.2** of this
appendix. This is the part most producers get subtly wrong. **A.3** applies to
`basis.ao`, which names a single AO rather than ordering a whole matrix, and
depends on the same in-shell ordering.

### A.1 Contraction and the normalization convention

Each contracted basis function is reconstructed as

```text
χ(r) = Σ_i c_i · φ_i(r)
```

where each **primitive** `φ_i` is normalized as:

```text
φ_i(r) = N_i · (x−A_x)^{l_x} (y−A_y)^{l_y} (z−A_z)^{l_z} · exp(−α_i r²)

N_i = (2 α_i / π)^{3/4} · (4 α_i)^{l/2} / √((2l − 1)!!),   l = l_x + l_y + l_z
```

The coefficients `c_i` written into `basis.json` **MUST** apply to primitives
normalized exactly this way.

> **`N_i` depends only on `l`, not on `(l_x, l_y, l_z)`.** This matters for
> Cartesian shells, and it is deliberate: `N_i` is the normalization of the
> *axial* component `(l, 0, 0)` and is applied uniformly to the whole shell.
> It is what libint and libcint store, so a producer divides by one factor per
> primitive and is done.
>
> The consequence is that for `pure: false` shells the primitives are **not**
> individually unit-normalized. Only the axial components (`x^l`, `y^l`, `z^l`)
> have unit norm; a mixed component such as `d_xy` does not. Concretely, for a
> single Cartesian d shell the overlap diagonal in this convention is
> `⟨xx|xx⟩ = 1` but `⟨xy|xy⟩ = 1/3`. A genuinely unit-normalized Cartesian
> Gaussian would divide by `√((2l_x−1)!!(2l_y−1)!!(2l_z−1)!!)` instead of
> `√((2l−1)!!)`, which for `d_xy` differs by a factor of `√3`.
>
> **Consumers MUST NOT apply a per-component correction on top of `N_i`.**
> Doing so scales every mixed Cartesian AO by that factor and the resulting
> density is wrong by its square — a factor of 3 for `d_xy`. This is a real,
> observed failure mode, not a hypothetical one. For `pure: true` shells the
> question does not arise: the solid-harmonic transform absorbs it and the
> two conventions coincide, which is why the discrepancy can sit unnoticed in
> a spherical-only pipeline.

> **This is not a hypothetical warning.** Both of vibe-qc's AO evaluators
> shipped that per-component correction — its own `evaluate_ao` and the
> vibe-view reader — while its writer divided by `N_i` exactly as specified.
> Writer and readers therefore disagreed by that factor on `pure: false`
> shells, and nothing failed loudly, because spherical shells (everything a
> named basis produces) are unaffected. Both readers were corrected on
> 2026-08-05. If you are implementing a consumer, this is the single easiest
> thing here to get wrong, and a spherical-only test will not catch it.

> **The trap.** Integral libraries such as **libint** and **libcint** (used by
> PySCF, and by many other codes including patterns ORCA developers will
> recognize from GBW-style storage) store contraction coefficients **already
> pre-multiplied by `N_i`** — i.e. the stored coefficient is `c_i · N_i`, so it
> multiplies an *un-normalized* primitive. If your engine stores coefficients
> that way, you **MUST divide each stored coefficient by `N_i`** before writing
> it into `basis.json`. Writing the engine-native (pre-scaled) coefficients
> produces orbitals that look plausible but are quantitatively wrong, especially
> for high-`l` and tightly contracted shells.

Reference implementation of `N_i` (Python; the C++ toolkit has the identical
routine as `qvf::primitive_norm`):

```python
import math
def primitive_norm(alpha: float, l: int) -> float:
    radial  = (2.0 * alpha / math.pi) ** 0.75
    angular = (4.0 * alpha) ** (l / 2.0)
    df = 1.0
    for k in range(1, 2 * l, 2):   # (2l-1)!!
        df *= k
    return radial * angular / math.sqrt(df)
```

Both reference writers expose a flag: pass your coefficients as-is if they are
*already* on `N_i`-normalized primitives, or ask the writer to divide by `N_i`
if they are libint/libcint-style. When in doubt, verify against a known orbital: the
HOMO of H₂O/STO-3G evaluated on a grid should integrate to ~1 electron per spin.
Better still, write the `overlap` member and let a validator check it, as
described next.

#### Verifying with `overlap`

The self-overlap of every AO follows from `basis.json` alone. For a shell of
angular momentum `l` with exponents `α_i` and coefficients `c_i`, the
self-overlap of its axial component `(l, 0, 0)` is

```text
S_axial = Σ_i Σ_j c_i c_j · ( 2 √(α_i α_j) / (α_i + α_j) )^(l + 3/2)
```

which is `Σ_ij c_i c_j N_i N_j ⟨x^l e^(−α_i r²) | x^l e^(−α_j r²)⟩` with the
`N_i` above folded in. The diagonal of the AO overlap matrix, at the AO index
of each component of the shell (A.2), is then:

* **spherical shell:** `S_axial` for every `m`, because a real solid harmonic
  built on `N_i`-normalized primitives is normalized like the axial
  component;
* **Cartesian shell:** `S_axial · (2l_x−1)!! (2l_y−1)!! (2l_z−1)!! / (2l−1)!!`
  for the component `(l_x, l_y, l_z)`: `S_axial` for an axial component,
  `S_axial / 3` for `d_xy`, `S_axial / 5` for `f_xxy`, `S_axial / 15` for
  `f_xyz`.

A contraction normalized in the usual way has `S_axial = 1`, so the diagonal
is 1 for every spherical AO and every axial Cartesian AO, and 1/3 for `d_xy`.

A `wavefunction.gto` section may carry the overlap matrix its producer
computed with its own integral code (the `overlap` member, § 5.3), and
producers **SHOULD** write it. A validator then computes the values above from
`basis.json` and compares each with the stored diagonal at that AO's index,
to a relative tolerance of 1e-6. A disagreement is the error
**`E_NORMALIZATION`** (Appendix B): the coefficients in `basis.json` are not
on `N_i`-normalized primitives (the libint/libcint trap above), a
per-component correction has been applied to a Cartesian shell (a `d_xy`
diagonal of 1 rather than 1/3), or the AO order disagrees with A.2. The check
sees the diagonal only, so it cannot tell apart the components of a spherical
shell, whose diagonal entries are all equal: a permutation of `m` within a
spherical shell passes it, as does a sign flip of any component. The
pointwise AO values must also follow the convention in A.2.

The check applies unchanged to a Γ-point section of a periodic structure,
because its `overlap` holds no lattice images (§ 5.3, *Γ-point orbitals of a
periodic structure*).

This is the most valuable interoperability check the format has. The
normalization trap produces orbitals that look plausible and are wrong; with
`overlap` in the archive it fails validation at write time instead.

### A.2 AO ordering within a shell

AO order is part of the contract and **MUST** match the `pure` flag:

* **Spherical** (`pure: true`): functions are ordered `m = −l, −l+1, …, +l`.
* **Cartesian** (`pure: false`): libint lexicographic ordering of `(l_x, l_y,
  l_z)` with `l_x + l_y + l_z = l`, decreasing `l_x` first, then `l_y`.

The row/column index of an AO in `mo_coefficients` is its position in the
concatenation of all shells (shell order = `shells` array order), each shell
contributing `2l+1` (spherical) or `(l+1)(l+2)/2` (Cartesian) functions.

If your engine uses a different in-shell order (for example, spherical `p`
as `x,y,z` instead of `y,z,x`, or Cartesian `d` as `xx,yy,zz,xy,xz,yz`
instead of `xx,xy,xz,yy,yz,zz`), you **MUST** permute each affected AO axis
into QVF order before writing. In the QVF coefficient matrix `[n_mo, n_ao]`,
the AO axis is the columns; a source matrix `[n_ao, n_mo]` also needs a
transpose. Both axes of an AO overlap or density matrix use QVF AO order.

**Spherical signs and scale.** For `pure: true`, each component **MUST** use
the real solid harmonic `S_lm` defined below, multiplied by the radial
contraction `Σ_i c_i N_i exp(−α_i r²)` of A.1. The coordinates `x,y,z` are
displacements from the shell centre along the archive's Cartesian axes;
`r² = x²+y²+z²`, `cos θ = z/r` and `φ = atan2(y,x)`. Define the Legendre
polynomial and its associated function **without** the Condon–Shortley
factor `(-1)^k`:

```text
P_l(t)   = (1 / (2^l l!)) (d/dt)^l (t²−1)^l
P_l^k(t) = (1−t²)^(k/2) (d/dt)^k P_l(t),      0 ≤ k ≤ l

S_l0     = r^l P_l(cos θ)
S_l,+k   = r^l √(2(l−k)!/(l+k)!) P_l^k(cos θ) cos(kφ),  1 ≤ k ≤ l
S_l,−k   = r^l √(2(l−k)!/(l+k)!) P_l^k(cos θ) sin(kφ),  1 ≤ k ≤ l
```

These are homogeneous polynomials, continued to `r = 0` with `S_00 = 1`
and `S_lm = 0` for `l > 0`. The `s` component is `1`; the `p` components
are `(y,z,x)` in QVF order. The five `d` components are:

| `m` | `S_2m(x,y,z)` |
|---|---|
| −2 | `√3 xy` |
| −1 | `√3 yz` |
| 0 | `(2z²−x²−y²)/2` |
| +1 | `√3 xz` |
| +2 | `√3 (x²−y²)/2` |

Each component has the same self-overlap as the axial Cartesian `x^l`
with the same radial contraction. No further component normalization or
phase factor is applied. This is the real-solid-harmonic convention of
Helgaker, Jørgensen and Olsen, *Molecular Electronic-Structure Theory*
(2000), eqs. 6.4.19–6.4.21 and 6.4.47–6.4.50; see also Schlegel and Frisch,
*International Journal of Quantum Chemistry* **54**, 83–87 (1995),
[doi:10.1002/qua.560540202](https://doi.org/10.1002/qua.560540202).

A producer whose engine uses other spherical signs or scales **MUST**
transform every affected AO axis into this convention, including MO
coefficients, density matrices and overlap matrices. A consumer evaluates
the components using this convention. The overlap-diagonal check in A.1
cannot establish these signs: an orbital-value comparison at spatial
points can distinguish a wrong component phase even when the diagonal
passes. This paragraph makes the existing producer convention explicit;
it does not change the meaning of earlier QVF archives.

### A.3 Naming a single component (`basis.ao`)

A `basis.ao` section carries **one** component of one shell, so its
`ao_metadata` has to name *which* — and the two shell kinds above are named
differently:

* **Spherical** (`pure: true`): `angular_momentum` is `[l, m]` with
  `m ∈ [−l, +l]`, the harmonic's own index under the A.2 ordering.
* **Cartesian** (`pure: false`): there is **no** magnetic quantum number.
  The component is named by `cartesian_powers`, the `[l_x, l_y, l_z]` of the
  monomial, so a d shell's six components are `[2,0,0] … [0,0,2]` in the A.2
  order. `angular_momentum[1]` is then `0` by convention and carries no
  meaning.

`cartesian_powers` is present **if and only if** the component is Cartesian,
and `l_x + l_y + l_z` **MUST** equal `angular_momentum[0]`. A consumer
therefore reads `l` from `angular_momentum[0]` for either kind, but **MUST
NOT** read `angular_momentum[1]` as an `m` when `cartesian_powers` is
present — `[2, 0]` on a Cartesian d component does not mean `d_z²`.

> **The trap.** Deriving `m` as *component index* − `l` is correct for a
> spherical shell and wrong for a Cartesian one, where it runs past `+l`: a
> Cartesian d shell comes out as `m = −2 … +3` over its six components. A
> producer that emits `basis.ao` for Cartesian shells **MUST** branch on the
> shell's `pure` flag.

`cartesian_powers` is an optional member added under v1 — the additive case
per `GOVERNANCE.md`, so there is no `qvf_version` bump, and a spherical-only
producer is unaffected.

---

## Appendix B. Validation finding codes (informative)

Stable identifiers for the findings of § 6. A code is never renamed or
reused; a new check gets a new code. Messages are free text for people; tools
match on the code. The Python reference validator (`python/qvf_reader.py`),
the C++ reference validator (`qvf::QvfReader::validate_findings`) and the
JavaScript validator (`@qvf/core`) emit these codes. All three run the JSON
Schema check: Python through `jsonschema`, C++ and JavaScript through the
checker generated from the schema (`scripts/gen_kinds.py`). A validator that
runs without the check (`jsonschema` missing, or the check disabled) reports
`W_SCHEMA_SKIPPED` instead of `E_SCHEMA` / `E_PAYLOAD_SCHEMA`.

A finding is `{severity, code, where, message}`. `where` locates it:
`archive` (the ZIP as a whole), `entry:<name>` (one ZIP entry),
`manifest.json` (the manifest document as a whole), or a JSON Pointer
(RFC 6901) into `manifest.json`, such as `/sections/2/members/data`. A
finding about a member's payload points at the member spec that declares it.

| Code | Severity | Rule | Meaning |
|---|---|---|---|
| `E_ZIP_UNREADABLE` | error | § 2.1 | The archive is not a readable ZIP, or an entry cannot be decompressed (corrupt data, CRC mismatch, unsupported method, data that does not inflate to its recorded size). |
| `E_ZIP_DUPLICATE_ENTRY` | error | § 2.1, § 2.3 | Two or more ZIP entries share a name other than `manifest.json`. (Several `manifest.json` entries are an archive updated in place: the last is the manifest and each earlier one is a `W_ORPHAN_MEMBER`.) |
| `E_MEMBER_PATH` | error | § 2.1 | A ZIP entry name or a member `path` contains a backslash or a NUL, begins with `/` or a drive letter, or has a `..` segment. |
| `E_MEMBER_TOO_LARGE` | error | § 6.1 | An entry's uncompressed size exceeds the per-member cap; it is not decompressed. |
| `E_TOTAL_TOO_LARGE` | error | § 6.1 | The entries' total uncompressed size exceeds the total cap; no member payload is decompressed. |
| `E_COMPRESSION_RATIO` | error | § 6.1 | An explicitly enabled application ratio policy rejects a compressed entry; it is not decompressed. Disabled by default; not a format validity rule. |
| `W_ORPHAN_MEMBER` | warning | § 2.1, § 2.3 | A ZIP entry, other than the current `manifest.json` or a directory entry, that no member `path` references, or a superseded `manifest.json`: an earlier entry of that name in an archive updated in place (`where` is `entry:manifest.json`). |
| `E_MANIFEST_MISSING` | error | § 2.1 | There is no `manifest.json` at the archive root. |
| `E_MANIFEST_JSON` | error | § 3 | `manifest.json` is not UTF-8 JSON, or not a JSON object. |
| `E_JSON_TOO_LARGE` | error | § 6.1 | `manifest.json` or a JSON member exceeds the JSON size cap. |
| `E_JSON_TOO_DEEP` | error | § 6.1 | `manifest.json` or a JSON member nests arrays and objects deeper than the depth cap. |
| `E_SCHEMA` | error | § 6 | `manifest.json` violates the JSON Schema (one finding per schema error), for example with a root `byte_order` other than `"little"` (§ 2.2). |
| `W_SCHEMA_SKIPPED` | warning | § 6 | The validator could not run the JSON Schema check; the semantic checks still ran. |
| `E_VERSION` | error | § 3.1 | `qvf_version` is neither `1` nor the withdrawn `2`. |
| `W_VERSION_WITHDRAWN` | warning | § 3.1 | `qvf_version` is the withdrawn `2`. The validator checks the archive as version `1`; producers **MUST NOT** write `2`, and consumers **SHOULD** read it as `1`. |
| `E_SOURCE` | error | § 3.1 | `source` is not an object, lacks `program`, `version`, or `calculation`, or has an empty `program` or `version`. |
| `E_SECTION_MALFORMED` | error | § 4.1 | `sections` is not an array, or a section is not an object, has no string `id` or `kind`, or has no `members` object. |
| `E_SECTION_ID_DUPLICATE` | error | § 4.1 | Two sections share an `id`. |
| `E_RESERVED_ID` | error | § 3.1, § 3.4 | A section `id` is `auto_open`, `bookmarks`, `camera` or `crossfade`. |
| `E_KIND_UNKNOWN` | error | § 7.3 | A `kind` is neither canonical nor `x_<vendor>.*`. |
| `E_CRITICAL_UNDECLARED` | error | § 7.4 | A `critical: true` vendor section's namespace is not declared in root `extensions`. |
| `E_MEMBER_MALFORMED` | error | § 4.2, § 5.1, § 5.2, § 5.3, § 5.3.1, § 5.4, § 5.5, § 5.6, § 5.7, § 5.10, § 5.11, § 5.12, § 5.13, § 5.14, § 5.15, § 5.16, § 5.20 | A member spec is not an object or has no string `path`; a binary member's `shape` is not a list of non-negative integers; a pair of a standalone `bonds` section names an atom index `i` or `j` that is not an atom of the structure its `structure_ref` names; a `structure` payload's region names an atom index (in `atoms` or `boundary_bonds`) that is not an atom of the payload, repeats a region name, puts an atom in regions of two of the roles `qm`, `qm2` and `mm`, or has a `boundary_bonds` pair that joins an atom to itself or whose second atom is not one of the region's `atoms`; a `bonds` or `bond_orders` pair's `image` is on a structure without a periodic axis or nonzero along an axis that is not periodic, a self-bond has a zero image, or two imaged pairs are the same bond; a `structure.symmetry` `atom_sites` comes without `sites` or `operations`, differs in length from the structure's atoms, names a site or operation that does not exist, translates along an axis that is not periodic, or generates a position farther than `site_tolerance` from its atom; a `wavefunction.gto` coefficient member's rank disagrees with `complex`, a `symmetry_labels` array differs in length from its `energies`, an `overlap` or density member is not `[n_ao, n_ao]` or does not pair with the coefficient members, or `basis.n_electrons` differs from the sum of the occupations; a per-frame member of a `trajectory` or `reaction.path` disagrees in shape with its `coords`, its `coords` are float32 without `metadata.precision` `"float32"` (or `precision` names the other dtype), its binary `energies` disagree with `metadata.energies`, or a trajectory carries `lattice` without `metadata.pbc` or a `true` `pbc` entry without `lattice`; the `projections` or `occupations` of a `bands` section disagree in shape with its `eigenvalues`; a `custom.<name>` member of an `atom_properties` section has no entry in the section's `meta` member; the `intensities` of a `spectra.2d` section are not [n_x, n_y] or its `x` or `y` values are not finite and strictly monotonic; a `forces` `gradient` or `stress`, a `hessian` `matrix` or its `meta.atom_masses_amu` has the wrong shape or disagrees with the atom count of the section's structure; the `states` of an `excited_states` section repeat an `index` or list it out of order, disagree in number with `meta.n_states`, or have a contribution whose `from_mo` or `to_mo` is not a row of the reference wavefunction; the `data` of a `volume.laplacian`, `volume.vector`, `volume.complex` or `volume.series` section has the wrong rank or trailing axis, or a `volume.series` `axis` has not one `values` (or `labels`) entry per slab; a periodic grid axis is aperiodic in the grid's structure or does not span its lattice vector; a `properties.elastic` `stiffness` or `compliance` is not symmetric; a `properties.dielectric` `static` is not `electronic` + `ionic`, or its `born_charges` do not number the atoms of the section's structure; a `properties.magnetic` symmetrized magnetizability is not symmetric, its parts do not sum to the tensor, or its `isotropic` is not a third of the trace; a per-point member of a `surface.points` section is not [n_points], an area is not finite and positive, an `atom_index` names no atom of its structure, or a `custom.<name>` member has no `meta.custom` entry; the members of a `wavefunction.bloch` section disagree in shape, its k-point weights do not sum to 1, or its structure has no periodic axis; two steps of a `reaction.scheme` share an `id`, or a `structure_ref` occurs twice within one role of a step; a `preview` member does not begin with the signature of its raster `media_type`, or an `image/svg+xml` member has no `<svg` element; an `energy_decomposition` payload has fewer than two interacting fragments, overlapping interacting fragments, an atom index outside its structure, a sub-fragment that is not a subset of its parent, a fragment whose `atoms` differ from those of the region it names, a term or sum-rule index out of range, a cyclic or repeated term, not exactly one interaction term, repeated pair indices within a spin, a `nocv` table without `eigenvalue_convention`, or a per-k array without one entry per k-point; or a member's `size` is not a non-negative integer. |
| `E_MEMBER_MISSING` | error | § 4.2 | A declared member `path` is not in the archive. |
| `E_SHA256_MISMATCH` | error | § 4.2 | A member's bytes do not match its `sha256`. |
| `E_JSON_INVALID` | error | § 4.2 | A JSON member is not UTF-8 JSON. |
| `E_DTYPE` | error | § 4.2 | A binary member's `dtype` is not a § 4.2 dtype name. |
| `E_BINARY_SIZE` | error | § 4.2 | A binary member's byte length differs from `itemsize × ∏(shape)`, or a member's declared `size` (JSON, binary or opaque) differs from the uncompressed size the ZIP central directory records for its entry. |
| `E_UTF8` | error | § 5.8, § 5.15 | A `run.record` `input` or `log` member, or a `preview` member of `media_type` `image/svg+xml`, does not decode as UTF-8. |
| `E_PAYLOAD_SCHEMA` | error | § 6 | A JSON member violates the payload definition (§ 5) of its section kind and role (one finding per schema error), a one-dimensional spectrum's arrays differ in length or a peak's `assignment.modes` repeats a mode (§ 5.4), the `anharmonic` block of a `vibrations` payload has an array of the wrong length, an asymmetric `constants` matrix, a fundamental for an imaginary mode, a mode index out of range or a band that repeats a mode or has fewer than two quanta (§ 5.5), a powder pattern's arrays differ in length or a reflection row does not have one angle per radiation line (§ 5.17), or a pore network's edge or node names a node or system that does not exist, an edge joins a node to itself inside the cell, a pore size distribution's arrays differ in length (§ 5.18), or the arrays of an electrochemical series or of an impedance spectrum differ in length (§ 5.19), or a one-dimensional spectrum with `sampling` `curve` or `histogram` has x values that are not strictly monotonic, or a histogram's bins differ in width (§ 5.4), or a `surface.points` `meta.atom_radii_angstrom` does not have one entry per atom of its structure (§ 5.20). |
| `E_STRUCTURE_PERIODICITY` | error | § 5.1 | A `structure` payload breaks the periodicity contract, or is not a JSON object. |
| `E_CHARGE_MULTIPLICITY` | error | § 5.1 | A `structure` section's `charge` and `multiplicity` are impossible for the atoms of its payload: the electron count Σ `atomic_number` − `charge`, the sum taken over the atoms that are not ghosts (`ghost: true`), is negative, or `multiplicity` − 1 exceeds it or differs from it in parity. |
| `E_REF_UNRESOLVED` | error | § 4.1, § 5.2, § 5.3.1, § 5.4, § 5.5, § 5.8, § 5.9, § 5.10, § 5.11, § 5.12, § 5.14, § 5.16 | A `volume.difference` operand does not name a section in the archive; a `reaction.waypoints` `trajectory_ref` does not name a `trajectory` section; a section's `structure_ref` or `run_ref` does not name a section of kind `structure` or `run.record` respectively; a `job.spec` payload's `structure_ref` or a `forces` or `hessian` `meta.structure_ref` does not name a `structure` section; a `wavefunction.bloch` `basis.structure_ref`, in a section without a section-level `structure_ref`, does not name a `structure` section; a `vibrations` `hessian_ref` does not name a `hessian` section; an `excited_states` `wavefunction_ref` or `nto_ref` does not name a `wavefunction.gto` section, or a `density_ref` a `volume.transition_density` or `volume.difference` section; a grid `structure_ref` does not name a `structure` section; a `volume.series` axis `trajectory_ref` does not name a `trajectory` or `reaction.path` section; or a spectrum's `states_ref` or a `volume.transition_density` `excited_states_ref` does not name an `excited_states` section, or a `state_index` it qualifies names no state of that section; a `volume.density`, `volume.spin` or `volume.orbital` `wavefunction_ref` does not name a `wavefunction.gto` section, or a `volume.orbital` has a `mo_index` that names no row of the coefficient member it selects, a `spin` although the referenced section has no α and β coefficients, or a `mo_index` without the `spin` that α and β coefficients need; a `reaction.scheme` participant's `structure_ref` does not name a `structure` section; a `run.record` `job_ref` does not name a `job.spec` section; an `energy_decomposition` `wavefunction_ref` does not name a `wavefunction.gto` or `wavefunction.bloch` section, an orbital pair's `density_ref` a `volume.difference` section, or a fragment's `region` a region of the section's structure; or a `volume.difference` `decomposition_ref` does not name an `energy_decomposition` section, or its `pair_index` and `pair_spin` (or their absence for `decomposition_role` `orbital_pair`) name no orbital pair of that section; or a spectrum's `cut.plane_ref` does not name a `spectra.2d` section, or a `spectra.2d` `metadata.states_ref` an `excited_states` section. |
| `E_FILES_INDEX` | error | § 5.8 | A `run.record` `files` index names a role with no member in the section. |
| `W_UNIT_UNKNOWN` | warning | § 4.3 | A declared unit is not a unit name: a value of a payload's `units` object (of an `excited_states` payload's `meta.units`), a one-dimensional spectrum's `x_units`, `y_units` or `broadening.units`, the `units` of a `volume.series` `axis`, or the `units` of a `{value, units}` object in `provenance` that is not a legacy spelling either. A validator with a JSON Schema engine also reports `E_SCHEMA` or `E_PAYLOAD_SCHEMA` for it. |
| `E_ROOT_INCONSISTENT` | error | § 3.6, § 5.1, § 5.3, § 5.13 | Two statements of the same quantity differ: an energy of `energies` stated for the method `provenance.method` names differs from `provenance.scf_energy`, or `energies.components.zpve` from `thermochemistry.zpve_eh`, by more than 1e-8 hartree; a `wavefunction.gto` `basis.n_electrons` differs from `provenance.n_electrons`; the `dipole` of a `properties.electric` section differs from the root `dipole_moment` by more than 1e-6 debye; or, in an archive with one `structure` section, its `charge` or `multiplicity` differs from `provenance.charge` or `provenance.multiplicity`. |
| `E_NORMALIZATION` | error | § 5.3, Appendix A.1 | The diagonal of a `wavefunction.gto` `overlap` member disagrees with the self-overlaps Appendix A.1 gives for its `basis` payload: `basis.json` coefficients are not on `N_i`-normalized primitives, or the AO order disagrees with Appendix A.2. |
| `E_UNIT_CONTRADICTED` | error | § 4.3, § 5.2, § 5.16 | A grid `units.data` is a unit name other than the one § 4.3 fixes for the section's volume kind: `e_per_bohr3` for `volume.density` and `volume.transition_density`, `hartree_per_e` for `volume.potential`, `dimensionless` for `volume.rdg`, `e_per_bohr5` for `volume.laplacian`; or an energy of an `energy_decomposition` payload is not in an energy unit (`hartree`, `ev`, `kcal_per_mol`, `kj_per_mol`). The schema cannot fix this per kind, so the finding does not depend on the JSON Schema check. |
| `E_SUM_RULE` | error | § 5.16 | A sum rule of an `energy_decomposition` payload does not hold: the energies of its `parts`, converted to hartree, differ from the energy of its `total` by more than its `tolerance` (default 1e-6 hartree). |
| `W_DOS_CHANNELS_EMPTY` | warning | § 5.6 | A `dos.projected` section has no channel: its `channels` is an empty array, or the channel axis of its `projections` (`[n_channels, n_points]` or `[n_spin, n_channels, n_points]`) has length 0. The archive stays valid. The finding does not depend on the JSON Schema check. |
| `W_REGION_ACTIVE_FROZEN` | warning | § 3.3, § 5.1 | In an archive with exactly one `structure` section, an atom of one of its `active` regions is also in the root `constraints.frozen_atoms`: the optimization is said to have moved and held the same atom. The archive stays valid. The finding does not depend on the JSON Schema check. |
| `W_REGION_LINK_BOUNDARY` | warning | § 5.1 | A `boundary_bonds` pair of a `structure` payload's `link` region has a first atom that is in no `qm` or `qm2` region of that payload, so the quantum side of the cut bond is not stated. The archive stays valid. The finding does not depend on the JSON Schema check. |
