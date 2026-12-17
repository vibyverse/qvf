"""vibyverse_suite: find and validate a combined Vibyverse installation.

The reference reader of the suite manifest ``vibyverse-suite.json``, schema
``vibyverse.suite/1`` (specification: ``spec/vibyverse-suite-spec.md`` of the
QVF repository; JSON Schema: ``spec/vibyverse_suite.schema.json``).

A program of the suite (vibe-qc, vibe-scheduler, vibe-viewer, vibe-sketcher)
vendors this file unchanged: its copy is byte-identical to the file of the
QVF release tag it pins, and its tests check that. The module depends only on
the Python standard library (Python 3.9 or later). Its JavaScript twin,
``js/vibyverse_suite.cjs`` of the same repository, gives the same verdicts
for programs whose code runs in Node.

It only reads: the manifest's bytes and the file system's view of the paths
the manifest names. It never imports from, executes or writes anything in an
installation, validated or not. Executing a validated installation's commands
is the calling program's decision.

Typical use::

    import vibyverse_suite

    suite = vibyverse_suite.find(connected=settings.get("suite"))
    if suite is not None:
        vq = suite.command("vq")        # absolute path, validated to exist

    # Why nothing was found (for a diagnostics view):
    for attempt in vibyverse_suite.search().attempts:
        print(attempt.source, attempt.path, attempt.error)

    # A path the user chose ("connect to this installation"):
    try:
        suite = vibyverse_suite.load(chosen_path)
    except vibyverse_suite.SuiteError as error:
        show(error.code, str(error))
"""

from __future__ import annotations

import json
import ntpath
import os
import platform as _platform
import posixpath
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

__all__ = [
    "SCHEMA", "SCHEMA_MAJOR", "MANIFEST_NAME", "ENV_VAR", "PLATFORMS",
    "REQUIRED_COMPONENTS", "SOURCES", "ERROR_CODES",
    "SuiteError", "Component", "Suite", "Attempt", "SearchResult",
    "host_platform", "standard_locations", "check_manifest", "load",
    "search", "find",
]

#: The schema identifier this module reads.
SCHEMA = "vibyverse.suite/1"
#: Its major version: a manifest of any other major version is refused.
SCHEMA_MAJOR = 1
#: The manifest's file name, at the root of an installation.
MANIFEST_NAME = "vibyverse-suite.json"
#: The environment variable naming a manifest (or its directory).
ENV_VAR = "VIBYVERSE_SUITE"
#: The platform names of ``vibyverse.suite/1``.
PLATFORMS = ("macos-arm64", "linux-x64", "windows-x64")
#: The components every combined installation holds.
REQUIRED_COMPONENTS = ("vibe-qc", "vibe-scheduler", "vibe-viewer", "vibe-sketcher")
#: Where a candidate came from, in the order :func:`search` looks.
SOURCES = ("environment", "program", "standard", "connected")
#: The refusal codes of :class:`SuiteError`, in the order a reader checks.
ERROR_CODES = (
    "not-found",           # no manifest file at the path
    "unreadable",          # not a regular file, too large, not UTF-8, I/O error
    "not-json",            # not RFC 8259 JSON: syntax, duplicate member, NaN, nesting, not an object
    "unknown-schema",      # `schema` absent or not a vibyverse.suite identifier
    "unsupported-major",   # vibyverse.suite/N with N other than 1
    "invalid",             # a member missing, of the wrong type or form, or unknown
    "missing-component",   # one of REQUIRED_COMPONENTS absent
    "absolute-path",       # a path that is absolute (POSIX, drive letter or UNC)
    "escapes-root",        # a path with a `..` segment, or one resolving outside the root
    "unsupported-host",    # this computer is none of PLATFORMS
    "platform-mismatch",   # the manifest's platform is not this computer's
    "missing-path",        # a named path does not exist
    "wrong-kind",          # a path that must be a file is not one
)

#: Largest manifest read, in bytes.
MAX_MANIFEST_BYTES = 1 << 20
#: Deepest nesting of arrays and objects read; a valid manifest needs four.
MAX_DEPTH = 64

_SCHEMA_ID = re.compile(r"vibyverse\.suite/(0|[1-9][0-9]*)")
_SUITE_VERSION = re.compile(r"[0-9]{4}\.(0?[1-9]|1[0-2])\.(0|[1-9][0-9]*)")
_VERSION = re.compile(r"[0-9][0-9A-Za-z.+!-]{0,63}")
_COMPONENT_NAME = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
_COMMAND_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
_DRIVE = re.compile(r"[A-Za-z]:")
_WINDOWS_ABSOLUTE = re.compile(r"[A-Za-z]:[\\/]|\\\\")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_MAX_PATH = 1024
_MAX_ANCESTORS = 16

PathLike = Union[str, "os.PathLike[str]"]


class SuiteError(Exception):
    """A manifest or installation that is refused.

    ``code`` is one of :data:`ERROR_CODES`; ``pointer`` the JSON Pointer of
    the offending member (``""`` for the whole document); ``path`` the
    manifest's path when known.
    """

    def __init__(self, code: str, message: str, *, pointer: str = "",
                 path: Optional[str] = None) -> None:
        super().__init__(message)
        self.code = code
        self.pointer = pointer
        self.path = path

    def __repr__(self) -> str:
        return f"SuiteError({self.code!r}, {str(self)!r})"


@dataclass(frozen=True)
class Component:
    """One program of the installation; every path is absolute and validated."""

    name: str
    version: str
    #: command name -> absolute path of the command file.
    commands: Mapping[str, Path] = field(hash=False)
    #: absolute path of the application bundle or file, when the manifest names one.
    app: Optional[Path] = None


@dataclass(frozen=True)
class Suite:
    """A validated installation. Paths are absolute: the installation root
    joined with the manifest's relative paths, after each was checked to
    exist inside the root."""

    manifest: Path
    root: Path
    schema: str
    suite_version: str
    platform: str
    #: absolute path of the shared runtime's Python interpreter.
    python: Path
    python_version: str
    components: Mapping[str, Component] = field(hash=False)
    scheduler_config: Optional[Path] = None
    #: where it was found: one of SOURCES, or "explicit" for load().
    source: str = "explicit"

    def command(self, name: str) -> Optional[Path]:
        """The absolute path of command ``name`` of any component, or None."""
        for component in self.components.values():
            if name in component.commands:
                return component.commands[name]
        return None

    def versions(self) -> Mapping[str, str]:
        """Component name -> version."""
        return MappingProxyType({n: c.version for n, c in self.components.items()})


@dataclass(frozen=True)
class Attempt:
    """One candidate :func:`search` looked at, and why it was refused (None
    for the one it returned)."""

    source: str
    path: str
    error: Optional[SuiteError] = None


@dataclass(frozen=True)
class SearchResult:
    suite: Optional[Suite]
    attempts: Tuple[Attempt, ...]


# --------------------------------------------------------------------------
# Platform and standard locations


def host_platform(system: Optional[str] = None,
                  machine: Optional[str] = None) -> Optional[str]:
    """This computer's ``vibyverse.suite/1`` platform name, or None when it is
    none of :data:`PLATFORMS`. ``system`` and ``machine`` default to
    :func:`platform.system` and :func:`platform.machine`."""
    system = (_platform.system() if system is None else system).lower()
    machine = (_platform.machine() if machine is None else machine).lower()
    if system == "darwin" and machine in ("arm64", "aarch64"):
        return "macos-arm64"
    if system == "linux" and machine in ("x86_64", "amd64"):
        return "linux-x64"
    if system == "windows" and machine in ("amd64", "x86_64"):
        return "windows-x64"
    return None


def standard_locations(platform: str, *, home: Optional[PathLike] = None,
                       environ: Optional[Mapping[str, str]] = None,
                       system_root: Optional[PathLike] = None) -> List[str]:
    """The standard installation directories of ``platform``, in search order.

    * macos-arm64: ``/Applications/Vibyverse``, ``~/Applications/Vibyverse``
    * linux-x64: ``/opt/vibyverse``, ``~/.local/share/vibyverse``
    * windows-x64: ``%LOCALAPPDATA%\\Programs\\Vibyverse``,
      ``%ProgramFiles%\\Vibyverse``

    The strings follow the platform's own path conventions whatever the
    computer running this. ``home`` defaults to the user's home directory,
    ``environ`` to :data:`os.environ`; ``system_root`` (default ``/``) is
    put in front of the absolute POSIX locations, so tests can place them in
    a temporary directory. A Windows variable that is unset or not absolute
    gives no location.
    """
    if platform not in PLATFORMS:
        raise ValueError(f"unknown platform {platform!r}; expected one of {PLATFORMS}")
    env = os.environ if environ is None else environ
    if platform == "windows-x64":
        out = []
        for var, tail in (("LOCALAPPDATA", ("Programs", "Vibyverse")),
                          ("ProgramFiles", ("Vibyverse",))):
            base = _env_get(env, var)
            if base and _WINDOWS_ABSOLUTE.match(base):
                out.append(ntpath.join(base, *tail))
        return out
    root = "/" if system_root is None else os.fspath(system_root)
    user = os.fspath(home) if home is not None else _home(env)
    if platform == "macos-arm64":
        system_dir, user_dir = ("Applications", "Vibyverse"), ("Applications", "Vibyverse")
    else:
        system_dir, user_dir = ("opt", "vibyverse"), (".local", "share", "vibyverse")
    out = [posixpath.join(root, *system_dir)]
    if user:
        out.append(posixpath.join(user, *user_dir))
    return out


def _env_get(env: Mapping[str, str], name: str) -> Optional[str]:
    # Windows variable names are case-insensitive.
    if name in env:
        return env[name]
    lowered = name.lower()
    for key, value in env.items():
        if key.lower() == lowered:
            return value
    return None


def _home(env: Mapping[str, str]) -> Optional[str]:
    value = env.get("HOME")
    if value:
        return value
    try:
        return str(Path.home())
    except (RuntimeError, KeyError, OSError):
        return None


# --------------------------------------------------------------------------
# Manifest document checks (no file system)


def check_manifest(document: Any) -> None:
    """Check a parsed manifest against ``vibyverse.suite/1`` without touching
    the file system: the schema identifier, every member's type and form,
    the required components and the relative-path rules. Raises
    :class:`SuiteError`; returns None when the document is well formed.

    This is the same contract as ``spec/vibyverse_suite.schema.json``, with
    a refusal code for each kind of defect.
    """
    if not isinstance(document, dict):
        raise SuiteError("not-json", "the manifest is not a JSON object")
    schema = document.get("schema")
    if not isinstance(schema, str):
        raise SuiteError("unknown-schema", "the manifest has no `schema` string",
                         pointer="/schema")
    match = _SCHEMA_ID.fullmatch(schema)
    if match is None:
        raise SuiteError("unknown-schema",
                         f"`schema` is {schema!r}, not a vibyverse.suite identifier",
                         pointer="/schema")
    if int(match.group(1)) != SCHEMA_MAJOR:
        raise SuiteError("unsupported-major",
                         f"`schema` is {schema!r}; this reader understands {SCHEMA!r}",
                         pointer="/schema")
    _members(document, "", required=("schema", "suite_version", "platform", "runtime",
                                      "components"), optional=("scheduler",))
    _string(document, "suite_version", "", _SUITE_VERSION,
            "a calendar version YEAR.MONTH.N, such as 2026.12.0")
    platform = document["platform"]
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise SuiteError("invalid", f"`platform` is {platform!r}; expected one of "
                         f"{', '.join(PLATFORMS)}", pointer="/platform")
    runtime = _object(document, "runtime", "")
    _members(runtime, "/runtime", required=("python", "version"))
    _path(runtime, "python", "/runtime")
    _string(runtime, "version", "/runtime", _VERSION, "a version such as 3.14.8")
    components = _object(document, "components", "")
    for name in components:
        if not _COMPONENT_NAME.fullmatch(name):
            raise SuiteError("invalid", f"component name {name!r} is not lower-case "
                             "words joined by hyphens", pointer=f"/components/{_esc(name)}")
    missing = [n for n in REQUIRED_COMPONENTS if n not in components]
    if missing:
        raise SuiteError("missing-component",
                         f"the manifest lacks the component(s) {', '.join(missing)}",
                         pointer="/components")
    for name in components:
        where = f"/components/{_esc(name)}"
        component = _object(components, name, "/components")
        _members(component, where, required=("version",), optional=("commands", "app"))
        _string(component, "version", where, _VERSION, "a version such as 0.19.10")
        if "commands" not in component and "app" not in component:
            raise SuiteError("invalid", f"component {name!r} names neither `commands` "
                             "nor `app`", pointer=where)
        if "commands" in component:
            commands = _object(component, "commands", where)
            if not commands:
                raise SuiteError("invalid", f"`commands` of {name!r} is empty",
                                 pointer=f"{where}/commands")
            for command in commands:
                if not _COMMAND_NAME.fullmatch(command):
                    raise SuiteError("invalid", f"command name {command!r} is not a "
                                     "plain file name", pointer=f"{where}/commands/{_esc(command)}")
                _path(commands, command, f"{where}/commands")
        if "app" in component:
            _path(component, "app", where)
    if "scheduler" in document:
        scheduler = _object(document, "scheduler", "")
        _members(scheduler, "/scheduler", required=("config",))
        _path(scheduler, "config", "/scheduler")


def _esc(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _members(obj: dict, where: str, *, required: Sequence[str],
             optional: Sequence[str] = ()) -> None:
    for name in required:
        if name not in obj:
            raise SuiteError("invalid", f"`{name}` is required", pointer=f"{where}/{name}")
    unknown = sorted(set(obj) - set(required) - set(optional))
    if unknown:
        raise SuiteError("invalid", f"unknown member(s) {', '.join(map(repr, unknown))}"
                         f" in {where or 'the manifest'}",
                         pointer=f"{where}/{_esc(unknown[0])}")


def _object(obj: dict, name: str, where: str) -> dict:
    value = obj[name]
    if not isinstance(value, dict):
        raise SuiteError("invalid", f"`{name}` must be an object", pointer=f"{where}/{_esc(name)}")
    return value


def _string(obj: dict, name: str, where: str, pattern: "re.Pattern[str]", form: str) -> str:
    value = obj[name]
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise SuiteError("invalid", f"`{name}` is {value!r}; expected {form}",
                         pointer=f"{where}/{_esc(name)}")
    return value


def _path(obj: dict, name: str, where: str) -> str:
    pointer = f"{where}/{_esc(name)}"
    value = obj[name]
    if not isinstance(value, str) or not value:
        raise SuiteError("invalid", f"{pointer} must be a non-empty path string",
                         pointer=pointer)
    if (value.startswith(("/", "\\")) or _DRIVE.match(value)):
        raise SuiteError("absolute-path", f"{pointer} is the absolute path {value!r}; "
                         "paths are relative to the manifest", pointer=pointer)
    if len(value) > _MAX_PATH:
        raise SuiteError("invalid", f"{pointer} is longer than {_MAX_PATH} characters",
                         pointer=pointer)
    if "\\" in value or ":" in value or _CONTROL.search(value):
        raise SuiteError("invalid", f"{pointer} is {value!r}: paths use `/` and contain "
                         "no backslash, colon or control character", pointer=pointer)
    segments = value.split("/")
    if ".." in segments:
        raise SuiteError("escapes-root", f"{pointer} is {value!r}, which leaves the "
                         "installation root", pointer=pointer)
    if any(s in ("", ".") for s in segments):
        raise SuiteError("invalid", f"{pointer} is {value!r}: no empty or `.` segments",
                         pointer=pointer)
    return value


# --------------------------------------------------------------------------
# Reading and validating an installation


def _reject_constant(token: str) -> Any:
    raise ValueError(f"{token} is not JSON")


def _no_duplicates(pairs: List[Tuple[str, Any]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate member {key!r}")
        out[key] = value
    return out


def _too_deep(text: str) -> bool:
    """Whether arrays and objects in ``text`` nest more than MAX_DEPTH levels.

    Checked before parsing, so that the parser's own recursion limit, which
    differs between Python versions, never decides. The count skips strings;
    on text that is not JSON it may be off, which changes nothing: that text
    is refused as not-json either way.
    """
    if text.count("[") + text.count("{") <= MAX_DEPTH:
        return False
    depth = 0
    in_string = escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif ch in "]}":
            depth -= 1
    return False


def _manifest_path(path: PathLike) -> Path:
    """A manifest path, or a directory holding ``vibyverse-suite.json``."""
    p = Path(os.path.abspath(os.fspath(path)))
    if p.name != MANIFEST_NAME or p.is_dir():
        p = p / MANIFEST_NAME
    return p


def _read(manifest: Path) -> Any:
    where = str(manifest)
    if not os.path.lexists(manifest):
        raise SuiteError("not-found", f"no {MANIFEST_NAME} at {where}", path=where)
    if not manifest.is_file():
        raise SuiteError("unreadable", f"{where} is not a regular file", path=where)
    try:
        with open(manifest, "rb") as handle:
            data = handle.read(MAX_MANIFEST_BYTES + 1)
    except OSError as error:
        raise SuiteError("unreadable", f"{where}: {error}", path=where) from None
    if len(data) > MAX_MANIFEST_BYTES:
        raise SuiteError("unreadable", f"{where} is larger than {MAX_MANIFEST_BYTES} bytes",
                         path=where)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise SuiteError("unreadable", f"{where} is not UTF-8", path=where) from None
    if _too_deep(text):
        raise SuiteError("not-json", f"{where} is not valid JSON: arrays and objects nest "
                         f"more deeply than {MAX_DEPTH} levels", path=where)
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates,
                          parse_constant=_reject_constant)
    except ValueError as error:
        raise SuiteError("not-json", f"{where} is not valid JSON: {error}",
                         path=where) from None


def _inside(path: Path, root: Path) -> bool:
    try:
        common = os.path.commonpath([os.path.normcase(str(path)), os.path.normcase(str(root))])
    except ValueError:          # different drives
        return False
    return common == os.path.normcase(str(root))


def _resolve(root: Path, relative: str, pointer: str, *, file: bool, where: str) -> Path:
    joined = root.joinpath(*relative.split("/"))
    try:
        real = joined.resolve(strict=True)
    except FileNotFoundError:
        raise SuiteError("missing-path", f"{pointer} ({relative!r}) does not exist",
                         pointer=pointer, path=where) from None
    except (OSError, RuntimeError) as error:     # a symbolic-link loop, permissions
        raise SuiteError("missing-path", f"{pointer} ({relative!r}) cannot be resolved: "
                         f"{error}", pointer=pointer, path=where) from None
    if not _inside(real, root):
        raise SuiteError("escapes-root", f"{pointer} ({relative!r}) resolves to {real}, "
                         "outside the installation root", pointer=pointer, path=where)
    if file and not real.is_file():
        raise SuiteError("wrong-kind", f"{pointer} ({relative!r}) is not a file",
                         pointer=pointer, path=where)
    return joined


def load(path: PathLike, *, platform: Optional[str] = None,
         source: str = "explicit") -> Suite:
    """Read and validate the installation at ``path`` (its manifest, or the
    directory holding ``vibyverse-suite.json``). Raises :class:`SuiteError`.

    ``platform`` is the computer's platform name (default
    :func:`host_platform`); a manifest for another platform is refused.
    Checks, in order: the file, JSON, the schema identifier, the document
    (:func:`check_manifest`), the platform, then every path: it must exist,
    resolve (following symbolic links) inside the installation root, and be
    a file, except an ``app``, which may be a file or a directory.
    """
    manifest = _manifest_path(path)
    where = str(manifest)
    document = _read(manifest)
    try:
        check_manifest(document)
    except SuiteError as error:
        error.path = where
        raise
    host = host_platform() if platform is None else platform
    if host not in PLATFORMS:
        raise SuiteError("unsupported-host", f"this computer ({host or 'unknown'}) is none "
                         f"of the suite platforms {', '.join(PLATFORMS)}", path=where)
    if document["platform"] != host:
        raise SuiteError("platform-mismatch", f"the installation is for "
                         f"{document['platform']}, this computer is {host}",
                         pointer="/platform", path=where)
    root = manifest.resolve(strict=True).parent

    def resolve(relative: str, pointer: str, file: bool = True) -> Path:
        return _resolve(root, relative, pointer, file=file, where=where)

    runtime = document["runtime"]
    python = resolve(runtime["python"], "/runtime/python")
    components = {}
    for name, entry in document["components"].items():
        base = f"/components/{_esc(name)}"
        commands = {command: resolve(rel, f"{base}/commands/{_esc(command)}")
                    for command, rel in (entry.get("commands") or {}).items()}
        app = resolve(entry["app"], f"{base}/app", file=False) if "app" in entry else None
        components[name] = Component(name=name, version=entry["version"],
                                     commands=MappingProxyType(commands), app=app)
    config = None
    if "scheduler" in document:
        config = resolve(document["scheduler"]["config"], "/scheduler/config")
    return Suite(manifest=root / MANIFEST_NAME, root=root, schema=document["schema"],
                 suite_version=document["suite_version"], platform=document["platform"],
                 python=python, python_version=runtime["version"],
                 components=MappingProxyType(components), scheduler_config=config,
                 source=source)


# --------------------------------------------------------------------------
# Discovery


def _as_list(value: Union[None, PathLike, Iterable[PathLike]]) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (str, os.PathLike)):
        return [os.fspath(value)]
    return [os.fspath(v) for v in value]


def _beside(program: str) -> Optional[str]:
    """The nearest ``vibyverse-suite.json`` in an ancestor directory of
    ``program`` (as given, then with symbolic links resolved)."""
    starts = [os.path.abspath(program)]
    real = os.path.realpath(program)
    if real != starts[0]:
        starts.append(real)
    for start in starts:
        directory = os.path.dirname(start)
        for _ in range(_MAX_ANCESTORS):
            candidate = os.path.join(directory, MANIFEST_NAME)
            if os.path.isfile(candidate):
                return candidate
            parent = os.path.dirname(directory)
            if parent == directory:
                break
            directory = parent
    return None


def search(*, connected: Union[None, PathLike, Iterable[PathLike]] = None,
           program: Union[None, PathLike, Iterable[PathLike]] = None,
           environ: Optional[Mapping[str, str]] = None,
           platform: Optional[str] = None,
           home: Optional[PathLike] = None,
           system_root: Optional[PathLike] = None,
           locations: Optional[Iterable[PathLike]] = None) -> SearchResult:
    """Look for a valid installation and report every candidate tried.

    The order is that of the specification; the first valid one wins:

    1. ``environ[VIBYVERSE_SUITE]``: a manifest path (or its directory);
    2. the manifest beside the running program: the nearest
       ``vibyverse-suite.json`` in an ancestor directory of each ``program``
       path (default :data:`sys.executable`);
    3. the platform's standard locations (:func:`standard_locations` with
       ``home``, ``environ`` and ``system_root``; ``locations`` replaces them);
    4. ``connected``: the installation(s) the user connected before, as the
       calling program stored them.

    ``environ`` defaults to :data:`os.environ`, ``platform`` to
    :func:`host_platform`. A candidate that is refused is recorded in
    ``attempts`` with its :class:`SuiteError` and the search goes on. Nothing
    in a candidate is imported or executed.
    """
    env = os.environ if environ is None else environ
    host = host_platform() if platform is None else platform
    candidates: List[Tuple[str, str]] = []
    explicit = env.get(ENV_VAR)
    if explicit:
        candidates.append(("environment", explicit))
    programs = _as_list(program) if program is not None else [sys.executable]
    for prog in programs:
        if prog:
            found = _beside(prog)
            if found:
                candidates.append(("program", found))
    if locations is not None:
        candidates += [("standard", os.fspath(p)) for p in locations]
    elif host in PLATFORMS:
        candidates += [("standard", p) for p in
                       standard_locations(host, home=home, environ=env,
                                          system_root=system_root)]
    candidates += [("connected", p) for p in _as_list(connected)]

    attempts: List[Attempt] = []
    seen = set()
    for source, candidate in candidates:
        key = os.path.normcase(str(_manifest_path(candidate)))
        if key in seen:
            continue
        seen.add(key)
        try:
            suite = load(candidate, platform=host if host is not None else "unknown",
                         source=source)
        except SuiteError as error:
            attempts.append(Attempt(source, candidate, error))
            continue
        attempts.append(Attempt(source, candidate, None))
        return SearchResult(suite, tuple(attempts))
    return SearchResult(None, tuple(attempts))


def find(**kwargs: Any) -> Optional[Suite]:
    """The first valid installation :func:`search` finds, or None."""
    return search(**kwargs).suite


# --------------------------------------------------------------------------
# Command line: ``python -m vibyverse_suite [PATH]`` reports, never runs.


def _as_json(suite: Suite) -> dict:
    return {
        "manifest": str(suite.manifest), "root": str(suite.root), "source": suite.source,
        "schema": suite.schema, "suite_version": suite.suite_version,
        "platform": suite.platform,
        "runtime": {"python": str(suite.python), "version": suite.python_version},
        "components": {
            n: {"version": c.version,
                "commands": {k: str(v) for k, v in c.commands.items()},
                **({"app": str(c.app)} if c.app is not None else {})}
            for n, c in suite.components.items()},
        **({"scheduler": {"config": str(suite.scheduler_config)}}
           if suite.scheduler_config is not None else {}),
    }


def _main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m vibyverse_suite",
        description="Find and validate a Vibyverse installation; print it as JSON.")
    parser.add_argument("path", nargs="?",
                        help="validate this manifest or installation directory "
                             "instead of searching")
    parser.add_argument("--connected", action="append", default=[],
                        help="an installation connected before (repeatable)")
    args = parser.parse_args(argv)
    if args.path:
        try:
            suite: Optional[Suite] = load(args.path)
        except SuiteError as error:
            print(json.dumps({"error": error.code, "message": str(error),
                              "pointer": error.pointer}, indent=2))
            return 1
    else:
        result = search(connected=args.connected)
        suite = result.suite
        if suite is None:
            print(json.dumps({"error": "not-found", "attempts": [
                {"source": a.source, "path": a.path,
                 "error": a.error.code if a.error else None,
                 "message": str(a.error) if a.error else None}
                for a in result.attempts]}, indent=2))
            return 1
    print(json.dumps(_as_json(suite), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
