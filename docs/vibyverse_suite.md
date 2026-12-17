# Finding a Vibyverse installation: `vibyverse_suite`

QVF carries two reference readers of the suite manifest
`vibyverse-suite.json` ([specification](../spec/vibyverse-suite-spec.md),
schema `vibyverse.suite/1`). Each finds a combined Vibyverse installation,
validates it and returns what it holds:

- [`python/vibyverse_suite.py`](../python/vibyverse_suite.py), one file
  that uses only the Python standard library and runs on Python 3.9 and
  later;
- [`js/vibyverse_suite.cjs`](../js/vibyverse_suite.cjs), one CommonJS file
  that uses only Node's built-in `fs`, `path` and `os` and runs on Node 20
  and later, so in the Electron main process of a desktop program
  ([below](#the-javascript-reader)).

They implement the same checks in the same order and refuse with the same
codes and JSON Pointers. QVF's tests run both over the conformance cases and
over generated inputs and require the same result
([parity](#the-two-readers-agree)).

Each program of the suite (vibe-qc, vibe-scheduler, vibe-viewer,
vibe-sketcher) **vendors** the reader it needs: it ships a byte-identical
copy inside its own package instead of depending on another distribution,
and a test checks the copy against QVF's. The `qvf-writer` distribution also
installs the Python reader as the top-level module `vibyverse_suite`, and the
JavaScript package `@qvf/core` exports the JavaScript one as
`@qvf/core/vibyverse_suite`.

## Use

```python
from yourprogram._vendor import vibyverse_suite

suite = vibyverse_suite.find(connected=settings.get("vibyverse_suite"))
if suite is None:
    ...                                   # offer the download, change nothing
else:
    print(f"Part of Vibyverse {suite.suite_version}")
    for name, version in suite.versions().items():
        print(f"  {name} {version}")
    vq = suite.command("vq")              # absolute path; exists inside the root
    python = suite.python                 # the shared runtime's interpreter
```

`find()` looks where the specification says (§ 6), in order: the
`VIBYVERSE_SUITE` environment variable, the manifest beside the running
program, the platform's standard locations, and finally the installation the
user connected before, which the calling program passes as `connected` (a
path or a list of paths it keeps in its own settings). It returns the first
valid installation or `None`.

When the user chooses an installation ("connect to this installation"),
validate it before storing it:

```python
try:
    suite = vibyverse_suite.load(chosen_path)   # the manifest or its directory
except vibyverse_suite.SuiteError as error:
    show(f"Not a usable Vibyverse installation ({error.code}): {error}")
else:
    settings["vibyverse_suite"] = str(suite.root)
```

To show why nothing was found, use `search()`, which returns the installation
and every candidate it tried:

```python
result = vibyverse_suite.search(connected=stored)
for attempt in result.attempts:
    print(attempt.source, attempt.path, attempt.error.code if attempt.error else "used")
```

From a shell, `python -m vibyverse_suite [PATH]` prints the installation it
finds (or the one at `PATH`) as JSON, or the reasons it found none.

## What it returns

`Suite` and `Component` are frozen dataclasses; their mappings are read-only.

| `Suite` attribute | Value |
|---|---|
| `manifest`, `root` | The manifest and the installation root, absolute, with symbolic links of the root followed. |
| `schema`, `suite_version`, `platform` | As in the manifest. |
| `python`, `python_version` | The runtime interpreter's absolute path, and its version. |
| `components` | Name → `Component(name, version, commands, app)`; `commands` maps each command name to an absolute path, `app` is an absolute path or `None`. |
| `scheduler_config` | The scheduler configuration's absolute path, or `None`. |
| `source` | `environment`, `program`, `standard`, `connected`, or `explicit` for `load()`. |
| `command(name)`, `versions()` | A command's path from any component; name → version. |

Every path is the installation root joined with the manifest's relative path,
after the reader checked that it exists and, with links followed, stays inside
the root. A path keeps the manifest's spelling: `runtime/bin/python3` stays
that path even when it is a link to `python3.14`.

A refusal is a `SuiteError` with `code` (one of `ERROR_CODES`, the table of
specification § 5), a message, `pointer`, the JSON Pointer of the offending
member, and `path`, the manifest.

### Arguments for tests and special cases

All of `search()` and `find()`'s inputs can be given:

| Argument | Default | Meaning |
|---|---|---|
| `connected` | none | Installation(s) connected before (step 4). |
| `program` | `sys.executable` | The running program's path(s) (step 2). |
| `environ` | `os.environ` | Where `VIBYVERSE_SUITE`, `LOCALAPPDATA`, `ProgramFiles` and `HOME` are read. |
| `platform` | `host_platform()` | The computer's platform name. |
| `home`, `system_root` | the user's home, `/` | Roots of the macOS and Linux standard locations, so a test can place them in a temporary directory. |
| `locations` | `standard_locations(...)` | Replaces the standard locations (step 3). |

`standard_locations(platform, home=, environ=, system_root=)` returns a
platform's locations in that platform's own path conventions, whichever
computer calls it, and `host_platform(system, machine)` maps
`platform.system()` and `platform.machine()` to a platform name.

## What it never does

It reads the manifest and asks the file system whether the named paths exist.
It never imports a module from an installation, runs a command or interpreter
of one, adds to `sys.path`, or writes a file, whether or not the installation
is valid. QVF's tests check this: the module imports only the standard
library, calls no code-running built-in or process function, opens files only
for reading, and loading an installation full of import hooks and scripts
runs none of them. The same holds for the JavaScript reader: it requires only
`node:fs`, `node:path` and `node:os`, calls only the reading functions of
`fs`, and loading an installation full of modules and scripts requires and
runs none of them.

A manifest is read whole (at most 1 MiB) and parsed with a limit of 64
nested arrays and objects (a valid manifest nests four), so a hostile file
can neither exhaust memory nor overflow the parser's stack; deeper nesting is
refused as `not-json`.

## Vendoring it in a Python program

1. Copy `python/vibyverse_suite.py` from the QVF release tag the program pins
   (its `QVF_TAG`) into the program's own package, for example
   `yourprogram/_vendor/vibyverse_suite.py`, **byte for byte**: no edits, no
   reformatting, no added header. Import it from there. Do not install it as
   a top-level `vibyverse_suite` module, which `qvf-writer` owns.
2. Add a test that compares the copy with the pinned tag's file. It runs in the
   program's CI beside its existing check of the vendored QVF schema, against
   the same clone of the tag:

   ```python
   # tests/test_vendored_vibyverse_suite.py
   import os
   from pathlib import Path

   import pytest

   VENDORED = Path(__file__).resolve().parents[1] / "yourprogram" / "_vendor" / "vibyverse_suite.py"


   def test_vibyverse_suite_is_the_pinned_qvf_copy():
       """The vendored reader equals python/vibyverse_suite.py of QVF_TAG."""
       checkout = os.environ.get("QVF_CHECKOUT")      # a clone of the pinned QVF tag
       if not checkout:
           if os.environ.get("CI"):
               pytest.fail("QVF_CHECKOUT is not set: clone the pinned QVF tag")
           pytest.skip("QVF_CHECKOUT is not set")
       upstream = Path(checkout) / "python" / "vibyverse_suite.py"
       assert VENDORED.read_bytes() == upstream.read_bytes(), (
           "vibyverse_suite.py differs from the pinned QVF tag: copy it again, unchanged")
   ```

   where CI provides the clone, for instance:

   ```sh
   git clone --depth 1 --branch "$QVF_TAG" https://github.com/vibyverse/qvf.git "$QVF_CHECKOUT"
   ```

3. When the program moves its `QVF_TAG` to a newer release, copy the file of
   that tag again; the test fails until the copy matches.

A change the program needs goes into QVF first (an issue or pull request on
[vibyverse/qvf](https://github.com/vibyverse/qvf)) and reaches the program
with the next QVF release, as for the format itself
([governance](../GOVERNANCE.md#qvf-in-the-vibe-qc-family)).

## The JavaScript reader

`js/vibyverse_suite.cjs` is the reader for code that runs in Node: the
Electron main process of vibe-viewer and vibe-sketcher, which must find and
validate the installation before it starts its back end from the
installation's runtime. It is a CommonJS module, so `require()` loads it in a
main process, and an ES module can `import` it, named exports included. It
does not run in a browser page or renderer: it reads files.

```js
const suiteReader = require("./vendor/vibyverse_suite.cjs");

const suite = suiteReader.find({ connected: settings.get("vibyverseSuite") });
if (suite === null) {
  // offer the download, change nothing
} else {
  console.log(`Part of Vibyverse ${suite.suiteVersion}`);
  for (const [name, version] of Object.entries(suite.versions())) console.log(`  ${name} ${version}`);
  const vq = suite.command("vq");          // absolute path; exists inside the root
  const python = suite.python;             // the shared runtime's interpreter
}
```

`find()` and `search()` take one options object and look in the order of the
Python reader: `VIBYVERSE_SUITE`, the manifest above the running program
(default `process.execPath`, the program's own executable, which lies inside
an installed suite), the standard locations, and the installations the user
connected before. Validate a path the user chooses before storing it:

```js
try {
  const chosen = suiteReader.load(chosenPath);      // the manifest or its directory
  settings.set("vibyverseSuite", chosen.root);
} catch (error) {
  if (!(error instanceof suiteReader.SuiteError)) throw error;
  show(`Not a usable Vibyverse installation (${error.code}): ${error.message}`);
}

// Why nothing was found:
for (const attempt of suiteReader.search({ connected: stored }).attempts) {
  console.log(attempt.source, attempt.path, attempt.error ? attempt.error.code : "used");
}
```

`node vibyverse_suite.cjs [PATH] [--connected DIR]` prints the installation it
finds (or the one at `PATH`) as JSON, in the same form as
`python -m vibyverse_suite`.

### Names

The JavaScript reader uses JavaScript's camelCase where the Python one uses
snake_case; the values are the same.

| Python | JavaScript |
|---|---|
| `load(path, platform=, source=)` | `load(path, { platform, source })` |
| `search(connected=, program=, environ=, platform=, home=, system_root=, locations=)`, `find(...)` | `search({ connected, program, environ, platform, home, systemRoot, locations })`, `find({...})` |
| `check_manifest(document)` | `checkManifest(document)`: a value of `JSON.parse` or of the reader's own parser |
| `host_platform(system, machine)` | `hostPlatform(system, machine)`: defaults `process.platform` and `process.arch`; Python's names (`Darwin`, `x86_64`, `AMD64`, ...) are understood too |
| `standard_locations(platform, home=, environ=, system_root=)` | `standardLocations(platform, { home, environ, systemRoot })`: the same strings; an unknown platform throws `RangeError` |
| `Suite.suite_version`, `.python_version`, `.scheduler_config` | `suite.suiteVersion`, `.pythonVersion`, `.schedulerConfig` |
| `Suite.manifest`, `.root`, `.schema`, `.platform`, `.python`, `.components`, `.source`, `.command(name)`, `.versions()` | the same names |
| `Component(name, version, commands, app)` | `{ name, version, commands, app }` |
| `Attempt(source, path, error)`, `SearchResult(suite, attempts)` | `{ source, path, error }`, `{ suite, attempts }` |
| `SuiteError` (`code`, `pointer`, `path`, `str(error)`) | `SuiteError` (`code`, `pointer`, `path`, `error.message`), a subclass of `Error` |
| `None` | `null` |
| `SCHEMA`, `SCHEMA_MAJOR`, `MANIFEST_NAME`, `ENV_VAR`, `PLATFORMS`, `REQUIRED_COMPONENTS`, `SOURCES`, `ERROR_CODES`, `MAX_MANIFEST_BYTES`, `MAX_DEPTH` | the same names |

Paths are strings; the suite, its components, their `commands` and the
results of `search()` are frozen objects. `commands` and `components` are
objects without a prototype, keyed by name.

### Vendoring it in an Electron program

1. Copy `js/vibyverse_suite.cjs` from the QVF release tag the program pins
   (its `QVF_TAG`) into the program's Electron sources, for example
   `electron/vendor/vibyverse_suite.cjs`, **byte for byte**: no edits, no
   reformatting, no bundler transform of the file before the test reads it.
   `require()` it from there in the main process. Do not copy it into a
   renderer or preload script.
2. Add a test that compares the copy with the pinned tag's file. It runs in
   the program's CI beside its other checks of vendored QVF files, against
   the same clone of the tag:

   ```js
   // electron/vendored-vibyverse-suite.test.cjs
   const assert = require("node:assert/strict");
   const fs = require("node:fs");
   const path = require("node:path");
   const { test } = require("node:test");

   const VENDORED = path.join(__dirname, "vendor", "vibyverse_suite.cjs");

   test("the vendored suite reader is the pinned QVF copy", (t) => {
     const checkout = process.env.QVF_CHECKOUT;          // a clone of the pinned QVF tag
     if (!checkout) {
       if (process.env.CI) assert.fail("QVF_CHECKOUT is not set: clone the pinned QVF tag");
       t.skip("QVF_CHECKOUT is not set");
       return;
     }
     const upstream = path.join(checkout, "js", "vibyverse_suite.cjs");
     assert.ok(fs.readFileSync(VENDORED).equals(fs.readFileSync(upstream)),
       "vibyverse_suite.cjs differs from the pinned QVF tag: copy it again, unchanged");
   });
   ```

   where CI provides the clone, for instance:

   ```sh
   git clone --depth 1 --branch "$QVF_TAG" https://github.com/vibyverse/qvf.git "$QVF_CHECKOUT"
   ```

3. When the program moves its `QVF_TAG` to a newer release, copy the file of
   that tag again; the test fails until the copy matches.

Package the file with the application's main-process code (inside its
`app.asar` is fine: it is only `require`d). It reads installations outside
the archive through the ordinary file system. A program that also has a
Python back end vendors `python/vibyverse_suite.py` there as described above;
both copies come from the same tag.

## The two readers agree

`conformance/suite/` is judged by both readers:
`python conformance/run_conformance.py` with the Python reader (which also
checks each case's JSON Schema verdict) and
`node js/scripts/conformance.mjs --suite conformance/suite` with the
JavaScript one, which `npm test` in `js/` also runs. Beyond the cases,
`python/tests/test_vibyverse_suite_js_parity.py` runs both readers over the
same inputs and requires identical results: the refusal code, JSON Pointer
and manifest path, or the same values and absolute paths; the same search
attempts in the same order; and the same standard locations and platform
names. Its inputs are every conformance case, several hundred mutated
manifests (schema identifiers, members, every path rule at every kind of
path, versions and names), text that is or is not JSON (escapes, numbers,
byte-order marks, encodings, nesting at and past the limit), symbolic links
in, out of and around the root, and the discovery order with injected
environment, program, home and system roots. It needs `node` (or
`QVF_NODE`) and is skipped without it.
