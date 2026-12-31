# Finding a Vibyverse installation: `vibyverse_suite`

Find a combined Vibyverse installation from your own program, validate it and read
what it contains. QVF supplies two reference readers for this. They read the suite
manifest `vibyverse-suite.json`
([specification](../spec/vibyverse-suite-spec.md), schema `vibyverse.suite/1`):

- [`python/vibyverse_suite.py`](../python/vibyverse_suite.py), one file
  that uses only the Python standard library and runs on Python 3.9 and
  later;
- [`js/vibyverse_suite.cjs`](../js/vibyverse_suite.cjs), one CommonJS file
  that uses only Node's built-in `fs`, `path` and `os` and runs on Node 20
  and later. It therefore runs in the Electron main process of a desktop program
  (see [The JavaScript reader](#the-javascript-reader)).

They implement the same checks in the same order and refuse with the same
codes and JSON Pointers. QVF's tests run both over the conformance cases and
over generated inputs and require the same result
(see [The two readers agree](#the-two-readers-agree)).

Each program of the suite (vibe-qc, vibe-scheduler, vibe-viewer,
vibe-sketcher) **vendors** the reader it needs: it ships a byte-identical
copy inside its own package instead of depending on another distribution.
A test checks the copy against the original in QVF.

The `qvf-writer` distribution also
installs the Python reader as the top-level module `vibyverse_suite`, and the
JavaScript package `@qvf/core` exports the JavaScript one as
`@qvf/core/vibyverse_suite`.

<a id="use"></a>

## Find an installation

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

`find()` looks in the places that the specification names (§ 6), in this order:

1. the `VIBYVERSE_SUITE` environment variable
2. the manifest beside the running program
3. the standard locations of the platform
4. the installation that the user connected before. The calling program passes it
   as `connected` (a path or a list of paths that it keeps in its own settings).

It returns the first valid installation or `None`.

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

On the command line, `python -m vibyverse_suite [PATH]` prints the installation it
finds (or the one at `PATH`) as JSON, or the reasons why it found none.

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

Every path is the installation root joined with the relative path from the
manifest. The reader first checks that it exists and that it stays inside the root
when links are followed. A path keeps the manifest's spelling:
`runtime/bin/python3` stays
that path even when it is a link to `python3.14`.

A refusal is a `SuiteError`. It has a message and these attributes:

- `code`: one of `ERROR_CODES`, the table of specification § 5
- `pointer`: the JSON Pointer of the offending member
- `path`: the manifest

### Arguments for tests and special cases

You can give all inputs of `search()` and `find()`:

| Argument | Default | Meaning |
|---|---|---|
| `connected` | none | Installation(s) connected before (step 4). |
| `program` | `sys.executable` | The running program's path(s) (step 2). |
| `environ` | `os.environ` | Where `VIBYVERSE_SUITE`, `LOCALAPPDATA`, `ProgramFiles` and `HOME` are read. |
| `platform` | `host_platform()` | The computer's platform name. |
| `home`, `system_root` | the user's home, `/` | Roots of the macOS and Linux standard locations, so a test can place them in a temporary directory. |
| `locations` | `standard_locations(...)` | Replaces the standard locations (step 3). |

`standard_locations(platform, home=, environ=, system_root=)` returns the
locations of a platform in that platform's own path conventions, whichever
computer calls it. `host_platform(system, machine)` maps
`platform.system()` and `platform.machine()` to a platform name.

## What it never does

The reader reads the manifest and asks the file system whether the named paths
exist. Whether or not the installation is valid, the reader never does any of these:

- import a module from an installation
- run a command or interpreter of an installation
- add to `sys.path`
- write a file

QVF's tests check this for both readers:

- **Python:** the module imports only the standard library, calls no built-in that
  runs code and no process function, and opens files only for reading. Loading an
  installation full of import hooks and scripts runs none of them.
- **JavaScript:** the reader requires only `node:fs`, `node:path` and `node:os`, and
  calls only the reading functions of `fs`. Loading an installation full of modules
  and scripts requires and runs none of them.

A manifest is read whole (at most 1 MiB) and parsed with a limit of 64
nested arrays and objects (a valid manifest nests four). A hostile file can
therefore neither exhaust memory nor overflow the stack of the parser. Deeper
nesting is refused as `not-json`.

## Vendoring it in a Python program

1. Copy `python/vibyverse_suite.py` from the QVF release tag that the program pins
   (its `QVF_TAG`) into the program's own package, for example
   `yourprogram/_vendor/vibyverse_suite.py`, **byte for byte**: no edits, no
   reformatting, no added header. Import it from there. Do not install it as
   a top-level `vibyverse_suite` module, which `qvf-writer` owns.
2. Add a test that compares the copy with the file of the pinned tag, as shown
   below. It runs in the program's CI beside its existing check of the vendored QVF
   schema, against the same clone of the tag.
3. When the program moves its `QVF_TAG` to a newer release, copy the file of
   that tag again; the test fails until the copy matches.

The test of step 2:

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

CI provides the clone, for instance:

```sh
git clone --depth 1 --branch "$QVF_TAG" https://github.com/vibyverse/qvf.git "$QVF_CHECKOUT"
```

If the program needs a change of the reader, the change goes into QVF first (an
issue or pull request on [vibyverse/qvf](https://github.com/vibyverse/qvf)). It
reaches the program with the next QVF release, as for the format itself
(see [Governance](../GOVERNANCE.md#qvf-in-the-vibe-qc-family)).

## The JavaScript reader

`js/vibyverse_suite.cjs` is the reader for code that runs in Node, that is, the
Electron main process of vibe-viewer and vibe-sketcher, which must find and
validate the installation before it starts its back end from the runtime of the
installation. The reader is a CommonJS module, so `require()` loads it in a
main process, and an ES module can `import` it, including the named exports. It
does not run in a browser page or renderer, because it reads files.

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

`find()` and `search()` take one options object and look in the same order as the
Python reader:

1. `VIBYVERSE_SUITE`
2. the manifest above the running program (default `process.execPath`, the program's
   own executable, which lies inside an installed suite)
3. the standard locations
4. the installations that the user connected before

Validate a path that the user chooses before you store it:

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

1. Copy `js/vibyverse_suite.cjs` from the QVF release tag that the program pins
   (its `QVF_TAG`) into the program's Electron sources, for example
   `electron/vendor/vibyverse_suite.cjs`, **byte for byte**: no edits, no
   reformatting, no bundler transform of the file before the test reads it.
   `require()` it from there in the main process. Do not copy it into a
   renderer or preload script.
2. Add a test that compares the copy with the file of the pinned tag, as shown
   below. It runs in the program's CI beside its other checks of vendored QVF files,
   against the same clone of the tag.
3. When the program moves its `QVF_TAG` to a newer release, copy the file of
   that tag again; the test fails until the copy matches.

The test of step 2:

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

CI provides the clone, for instance:

```sh
git clone --depth 1 --branch "$QVF_TAG" https://github.com/vibyverse/qvf.git "$QVF_CHECKOUT"
```

Package the file with the main-process code of the application. It can be inside
`app.asar`, because it is only `require`d. It reads installations outside
the archive through the ordinary file system. A program that also has a
Python back end vendors `python/vibyverse_suite.py` there as described above;
both copies come from the same tag.

## The two readers agree

Both readers judge the cases in `conformance/suite/`:

- **Python reader:** `python conformance/run_conformance.py`, which also checks the
  JSON Schema verdict of each case
- **JavaScript reader:** `node js/scripts/conformance.mjs --suite conformance/suite`,
  which `npm test` in `js/` also runs

In addition to the cases, `python/tests/test_vibyverse_suite_js_parity.py` runs both
readers over the same inputs and requires identical results:

- the refusal code, JSON Pointer and manifest path, or the same values and absolute
  paths
- the same search attempts in the same order
- the same standard locations and platform names

Its inputs are:

- every conformance case
- several hundred mutated manifests (schema identifiers, members, every path rule at
  every kind of path, versions and names)
- text that is or is not JSON (escapes, numbers, byte-order marks, encodings,
  nesting at and past the limit)
- symbolic links in, out of and around the root
- the discovery order with injected environment, program, home and system roots

The test needs `node` (or `QVF_NODE`) and is skipped without it.
