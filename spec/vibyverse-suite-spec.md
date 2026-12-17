# Vibyverse suite manifest, `vibyverse.suite/1`

**Status:** version 1. **Schema:** [`vibyverse_suite.schema.json`](vibyverse_suite.schema.json).
**Reference readers:** [`python/vibyverse_suite.py`](../python/vibyverse_suite.py) and
[`js/vibyverse_suite.cjs`](../js/vibyverse_suite.cjs)
([guide](../docs/vibyverse_suite.md)). **Conformance cases:**
[`conformance/suite/`](../conformance/suite/).

A combined Vibyverse installation holds vibe-qc, vibe-scheduler, vibe-viewer
and vibe-sketcher together with one shared Python runtime. Its root holds a
small manifest, `vibyverse-suite.json`, that says what is installed and
where. Each program reads it to find the installation it belongs to, or one
installed beside it, and to connect to the other programs through it.

QVF is the exchange format of these programs, so the manifest's schema, its
conformance cases and the reference reader are kept here, beside the QVF
specification. The manifest is not a QVF archive and does not change
`qvf_version`.

The key words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.

## 1. The file

- The manifest is a file named `vibyverse-suite.json` in the root directory of
  the installation. The directory holding it is the **installation root**.
- It is one JSON object (RFC 8259) in UTF-8 without a byte-order mark, at most
  1 MiB. An object MUST NOT name a member twice; `NaN` and `Infinity` are not
  JSON. Arrays and objects nest at most 64 levels deep (the document object is
  the first level; a valid manifest needs four): RFC 8259 § 9 lets a parser
  limit nesting, and this limit makes every reader judge deeper text alike.
- The document is **closed**: every member is listed below, and a member not
  listed makes the manifest invalid.

```json
{
  "schema": "vibyverse.suite/1",
  "suite_version": "2026.12.0",
  "platform": "macos-arm64",
  "runtime": {"python": "runtime/bin/python3", "version": "3.14.8"},
  "components": {
    "vibe-qc":        {"version": "0.19.10", "commands": {"vibeqc": "runtime/bin/vibeqc"}},
    "vibe-scheduler": {"version": "1.0.25",  "commands": {"vq": "runtime/bin/vq"}},
    "vibe-viewer":    {"version": "4.1.3",   "app": "Vibe Viewer.app"},
    "vibe-sketcher":  {"version": "0.8.8",   "app": "Vibe Sketcher.app"}
  },
  "scheduler": {"config": "suite/vq-config.toml"}
}
```

## 2. Members

| Member | Required | Value |
|---|---|---|
| `schema` | yes | `"vibyverse.suite/1"`, the schema identifier (§ 4). |
| `suite_version` | yes | The suite's calendar version `YEAR.MONTH.N`, such as `2026.12.0`: four digits, a month 1–12 (a leading zero is allowed), a release number without leading zeros. |
| `platform` | yes | `macos-arm64`, `linux-x64` or `windows-x64`: the platform the installation runs on. |
| `runtime` | yes | The shared Python runtime: `python`, the path of its interpreter (a file), and `version`, the interpreter's version such as `3.14.8`. |
| `components` | yes | The programs by name. `vibe-qc`, `vibe-scheduler`, `vibe-viewer` and `vibe-sketcher` MUST be present. Another component MAY be listed in the same form; its name is lower-case letters and digits in words joined by single hyphens, starting with a letter. |
| `scheduler` | no | Settings of the installation's vibe-scheduler: `config`, the path of the scheduler configuration the installation ships (a file). |

A **component** is an object with:

| Member | Required | Value |
|---|---|---|
| `version` | yes | The program's version: a digit followed by at most 63 letters, digits and `.`, `+`, `!`, `-`, such as `0.19.10` or `0.20.0rc1`. |
| `commands` | one of `commands` and `app` | Command name → the path of the command's file. At least one command. A command name starts with a letter or digit and continues with at most 63 letters, digits and `.`, `_`, `+`, `-`. |
| `app` | one of `commands` and `app` | The path of the program's application: a bundle directory such as `Vibe Viewer.app` on macOS, or a file. |

A component MAY name both `commands` and `app`. `runtime.version` follows the
form of a component `version`.

## 3. Paths

Every path in the manifest is **relative to the installation root**, so an
installation can be moved or installed anywhere without rewriting it.

- Segments are separated by `/` on every platform, including Windows.
- A path is not empty and at most 1024 characters. It MUST NOT start with `/`,
  `\` or a drive letter (`C:`), and holds no backslash, colon or control
  character (U+0000–U+001F, U+007F).
- No segment is empty, `.` or `..`. A `..` segment is refused even when the
  path would stay inside the root: paths are written in their plain form.

A path resolves to the installation root joined with its segments. On the
installed computer it MUST exist, and after following symbolic links it MUST
lie inside the installation root (whose own location is also taken with links
followed). `runtime.python`, each command and `scheduler.config` MUST be
files; an `app` MAY be a file or a directory.

## 4. Versions of this specification

The `schema` identifier is `vibyverse.suite/<major>`, where `<major>` is a
positive integer written without leading zeros. This document is major
version 1.

- A reader MUST refuse a manifest whose identifier names a major version it
  does not implement (`unsupported-major`), before reading any other member:
  a later major version may change all of them.
- A reader MUST refuse an identifier that is not of this form
  (`unknown-schema`).
- The document is closed, so any change to it, including a new optional
  member, is a new major version. New components need none: § 2 already
  admits them.

## 5. Reading a manifest

A reader checks, in this order, and refuses the installation at the first
defect with its code:

| Code | Meaning |
|---|---|
| `not-found` | No manifest file at the path. |
| `unreadable` | The path is not a regular file, is larger than 1 MiB, is not UTF-8, or cannot be read. |
| `not-json` | Not RFC 8259 JSON (syntax, a duplicate member, `NaN` or `Infinity`), nested more than 64 levels deep, or not a JSON object. |
| `unknown-schema` | `schema` is absent or not a `vibyverse.suite/<major>` identifier. |
| `unsupported-major` | `schema` names a major version other than 1. |
| `invalid` | A member is missing, of the wrong type or form, or unknown (§ 1–3). |
| `missing-component` | One of the four required components is absent. |
| `absolute-path` | A path is absolute: it starts with `/` or `\` (which covers UNC paths such as `\\server\share`) or with a drive letter such as `C:`. |
| `escapes-root` | A path has a `..` segment, or resolves (through symbolic links) outside the installation root. |
| `unsupported-host` | The computer reading the manifest is none of the three platforms. |
| `platform-mismatch` | The manifest's `platform` is not the computer's. |
| `missing-path` | A path does not exist (or a symbolic link on it dangles or loops). |
| `wrong-kind` | A path that must be a file is not one. |

The checks up to `escapes-root` (for a `..` segment) concern the document
alone and are what the JSON Schema expresses; the schema has a single verdict
where the reader has a code. `unsupported-host`, `platform-mismatch`,
`missing-path`, `wrong-kind` and a link leaving the root depend on the
computer and its files, which no schema can see. A reader reports the code and
a message; the JSON Pointer of the offending member helps a user fix it.

**A reader never imports from, executes or writes anything in an installation
it has not validated.** Validation only reads the manifest and asks the file
system whether the paths it names exist. What a program does with a validated
installation (run its `vq`, start its runtime) is that program's decision.

## 6. Finding an installation

A program looks for an installation in this order and takes the **first valid
one**. A candidate that is refused is passed over, and the program SHOULD be
able to show the candidates it tried and why each was refused.

1. **`VIBYVERSE_SUITE`**: an environment variable naming a manifest, or the
   directory holding one.
2. **Beside the running program**: the nearest `vibyverse-suite.json` in a
   directory above the running program (the program is part of the
   installation). The program's path is taken as given and, when that differs,
   with symbolic links followed, so a command linked into a `bin` directory
   still finds its installation.
3. **The platform's standard locations**, in this order:

   | Platform | Locations |
   |---|---|
   | `macos-arm64` | `/Applications/Vibyverse`, `~/Applications/Vibyverse` |
   | `linux-x64` | `/opt/vibyverse`, `~/.local/share/vibyverse` |
   | `windows-x64` | `%LOCALAPPDATA%\Programs\Vibyverse`, `%ProgramFiles%\Vibyverse` |

   A Windows location whose variable is unset or not an absolute path is
   skipped.
4. **An installation the user connected before**: a path the program stored
   in its own settings when the user chose an installation.

Each candidate is a manifest path or a directory holding
`vibyverse-suite.json`, and is read as § 5 says. A candidate already tried is
not tried again. A computer that is none of the three platforms finds no
installation.

## 7. Writing a manifest

An installer or package builder writes the manifest into the root of a
complete installation, with every path relative to that root, and with the
platform the installation was built for. Every path it names exists when the
installation is complete. A build that is not a complete installation (one
with only some of the programs, made to try the build) carries no
`vibyverse-suite.json`: there is no member that would mark it, and readers
refuse unknown members.

## 8. Conformance

[`conformance/suite/`](../conformance/suite/) holds the cases every reader
must judge alike:

- `tree/`, a placeholder installation whose files are never executed;
- `valid/*.json` and `invalid/*.json`, one case each: `manifest` (or
  `manifest_text` for bytes that are not a JSON object), `host_platform`, the
  computer it is read on, `expect`, `valid` or the refusal code, and
  `schema_valid`, the verdict of the JSON Schema (`null` where the text is not
  JSON).

To run a case, copy `tree/` to a new directory, write the manifest there as
`vibyverse-suite.json` and read it as on `host_platform`. The reference
runners do this for every case; the Python one also checks the schema's
verdict:

```sh
python conformance/run_conformance.py   # the QVF corpora, then the suite cases
node js/scripts/conformance.mjs --suite conformance/suite   # after npm ci && npm run build in js/
```
