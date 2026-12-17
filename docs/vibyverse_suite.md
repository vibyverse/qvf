# Finding a Vibyverse installation: `vibyverse_suite`

[`python/vibyverse_suite.py`](../python/vibyverse_suite.py) is the reference
reader of the suite manifest `vibyverse-suite.json`
([specification](../spec/vibyverse-suite-spec.md), schema
`vibyverse.suite/1`). It finds a combined Vibyverse installation, validates
it and returns what it holds. It is one file, uses only the Python standard
library, and runs on Python 3.9 and later.

Each program of the suite (vibe-qc, vibe-scheduler, vibe-viewer,
vibe-sketcher) **vendors** this file: it ships a byte-identical copy inside
its own package instead of depending on another distribution, and a test
checks the copy against QVF's. The `qvf-writer` distribution also installs
it as the top-level module `vibyverse_suite`.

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
runs none of them.

## Vendoring it in a program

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
