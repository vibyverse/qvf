"""Parity: the Python and JavaScript readers of the suite manifest agree.

``python/vibyverse_suite.py`` and ``js/vibyverse_suite.cjs`` read the same
installations and must reach the same result: for a refusal the same code,
JSON Pointer and manifest path; for an installation the same values and
absolute paths; for a search the same candidates in the same order with the
same refusals; and the same standard locations and platform names. The
JavaScript side is driven through ``js/scripts/suite-check.mjs``.

The inputs are every case of ``conformance/suite`` and, beyond them, the
mutations of the reader tests: schema identifiers, malformed members, every
path rule at every kind of path, versions and names, text that is or is not
JSON (nesting at and past the limit, escapes, numbers, byte-order mark,
encodings), the file system cases a checkout cannot hold (symbolic links in,
out of and around the root, a dangling or looping link, a FIFO), and the
discovery order with injected environment, program, home and system roots.

``QVF_NODE`` names the node executable; otherwise ``node`` on PATH is used,
and the test is skipped when there is none.
"""

import copy
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(__file__)
ROOT = Path(HERE).resolve().parents[1]
sys.path.insert(0, os.path.join(HERE, ".."))

import vibyverse_suite as vs  # noqa: E402

SCRIPT = ROOT / "js" / "scripts" / "suite-check.mjs"
SUITE_CASES = ROOT / "conformance" / "suite"
NODE = os.environ.get("QVF_NODE") or shutil.which("node")

pytestmark = pytest.mark.skipif(not NODE, reason="node is not available (set QVF_NODE)")

COMMANDS = {
    "vibe-qc": {"vibeqc": "runtime/bin/vibeqc"},
    "vibe-scheduler": {"vq": "runtime/bin/vq"},
    "vibe-viewer": {"vibe-viewer": "runtime/bin/vibe-viewer"},
    "vibe-sketcher": {"vibe-sketcher": "runtime/bin/vibe-sketcher"},
}


# --- running both readers --------------------------------------------------------

def _python(request):
    op = request["op"]
    if op == "load":
        try:
            return {"suite": vs._as_json(vs.load(request["path"], platform=request["platform"]))}
        except vs.SuiteError as error:
            return {"code": error.code, "pointer": error.pointer, "path": error.path}
    if op == "search":
        result = vs.search(**request["options"])
        return {"suite": vs._as_json(result.suite) if result.suite else None,
                "attempts": [[a.source, a.path, a.error.code if a.error else None]
                             for a in result.attempts]}
    if op == "locations":
        try:
            return vs.standard_locations(request["platform"], **(request.get("options") or {}))
        except ValueError:
            return {"error": "ValueError"}
    if op == "host":
        return vs.host_platform(request["system"], request["machine"])
    raise AssertionError(op)


def _javascript(requests):
    done = subprocess.run([NODE, str(SCRIPT)], input=json.dumps(requests), capture_output=True,
                          text=True, encoding="utf-8", check=False, timeout=300)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def agree(requests, labels=None):
    """Run ``requests`` through both readers and require the same results."""
    python = [json.loads(json.dumps(_python(r))) for r in requests]
    javascript = _javascript(requests)
    assert len(javascript) == len(python)
    differ = [(labels[i] if labels else requests[i], p, j)
              for i, (p, j) in enumerate(zip(python, javascript)) if p != j]
    assert not differ, "\n".join(f"{label}:\n  python     {p}\n  javascript {j}"
                                 for label, p, j in differ[:10])
    return python


# --- installations ------------------------------------------------------------------

def manifest(platform="linux-x64", suite_version="2026.12.0"):
    return {
        "schema": "vibyverse.suite/1",
        "suite_version": suite_version,
        "platform": platform,
        "runtime": {"python": "runtime/bin/python3", "version": "3.14.8"},
        "components": {name: {"version": "1.0.0", "commands": dict(cmds)}
                       for name, cmds in COMMANDS.items()},
        "scheduler": {"config": "suite/vq-config.toml"},
    }


def install(root, doc=None, *, text=None):
    root = Path(root)
    files = ["runtime/bin/python3", "suite/vq-config.toml"] + [
        p for cmds in COMMANDS.values() for p in cmds.values()]
    for rel in files:
        path = root.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n")
    if text is None:
        text = json.dumps(manifest() if doc is None else doc, indent=2)
    (root / vs.MANIFEST_NAME).write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    return root


def load(path, platform="linux-x64"):
    return {"op": "load", "path": str(path), "platform": platform}


def can_symlink(tmp_path):
    try:
        os.symlink(tmp_path, tmp_path / "probe-link")
    except (OSError, NotImplementedError):
        return False
    os.unlink(tmp_path / "probe-link")
    return True


# --- the conformance cases ----------------------------------------------------------

def test_every_conformance_case(tmp_path):
    cases = sorted(glob.glob(str(SUITE_CASES / "valid" / "*.json"))) + \
        sorted(glob.glob(str(SUITE_CASES / "invalid" / "*.json")))
    assert len(cases) >= 40
    requests, labels, expected = [], [], []
    for i, path in enumerate(cases):
        with open(path, encoding="utf-8") as fh:
            case = json.load(fh)
        root = tmp_path / f"c{i}" / "Vibyverse"
        shutil.copytree(SUITE_CASES / "tree", root)
        text = case.get("manifest_text")
        if text is None:
            text = json.dumps(case["manifest"], indent=2) + "\n"
        with open(root / vs.MANIFEST_NAME, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        requests.append(load(root, case["host_platform"]))
        labels.append(os.path.relpath(path, SUITE_CASES))
        expected.append(case["expect"])
    results = agree(requests, labels)
    for label, result, want in zip(labels, results, expected):
        assert ("valid" if "suite" in result else result["code"]) == want, label


# --- documents ----------------------------------------------------------------------

def _documents():
    """(label, document or bytes, host platform) for the document checks."""
    out = []
    base = manifest()

    def add(label, change, platform="linux-x64", doc=None):
        d = copy.deepcopy(base if doc is None else doc)
        change(d)
        out.append((label, d, platform))

    def set_schema(value):
        def change(d):
            if value is None:
                del d["schema"]
            else:
                d["schema"] = value
        return change

    for schema in (None, 1, "vibyverse.suite", "vibyverse.suite/01", "vibyverse.suite/1.1",
                   "VIBYVERSE.SUITE/1", "qvf/1", "vibyverse.suite/1\n", "vibyverse.suite/0",
                   "vibyverse.suite/2", "vibyverse.suite/10", "vibyverse.suite/" + "9" * 30):
        add(f"schema {schema!r}", set_schema(schema))
    out.append(("major 2, other layout", {"schema": "vibyverse.suite/2", "layout": "new"},
                "linux-x64"))
    mutations = {
        "no suite_version": lambda d: d.pop("suite_version"),
        "no runtime": lambda d: d.pop("runtime"),
        "no components": lambda d: d.pop("components"),
        "no platform": lambda d: d.pop("platform"),
        "unknown member": lambda d: d.__setitem__("partial", True),
        "unknown members by code point": lambda d: d.update({"\U0001F600": 1, "\uffff": 1}),
        "unknown member __proto__": lambda d: d.__setitem__("__proto__", 1),
        "month 13": lambda d: d.__setitem__("suite_version", "2026.13.0"),
        "two-part version": lambda d: d.__setitem__("suite_version", "2026.12"),
        "numeric version": lambda d: d.__setitem__("suite_version", 2026),
        "linux-arm64": lambda d: d.__setitem__("platform", "linux-arm64"),
        "null platform": lambda d: d.__setitem__("platform", None),
        "runtime string": lambda d: d.__setitem__("runtime", "runtime/bin/python3"),
        "runtime array": lambda d: d.__setitem__("runtime", []),
        "no runtime python": lambda d: d["runtime"].pop("python"),
        "runtime version three": lambda d: d["runtime"].__setitem__("version", "three"),
        "runtime abi": lambda d: d["runtime"].__setitem__("abi", "cp314"),
        "components array": lambda d: d.__setitem__("components", []),
        "component name": lambda d: d["components"].__setitem__("Vibe_QC", {"version": "1", "app": "x"}),
        "component name slash": lambda d: d["components"].__setitem__("a/b", {"version": "1", "app": "x"}),
        "component string": lambda d: d["components"].__setitem__("vibe-qc", "1.0.0"),
        "component version missing": lambda d: d["components"]["vibe-qc"].pop("version"),
        "component version v1": lambda d: d["components"]["vibe-qc"].__setitem__("version", "v1"),
        "neither commands nor app": lambda d: d["components"]["vibe-qc"].pop("commands"),
        "empty commands": lambda d: d["components"]["vibe-qc"].__setitem__("commands", {}),
        "commands array": lambda d: d["components"]["vibe-qc"].__setitem__("commands", ["vibeqc"]),
        "command name slash": lambda d: d["components"]["vibe-qc"]["commands"].__setitem__(
            "bin/x", "runtime/bin/vq"),
        "command name tilde": lambda d: d["components"]["vibe-qc"]["commands"].__setitem__(
            "~x", "runtime/bin/vq"),
        "app number": lambda d: d["components"]["vibe-qc"].__setitem__("app", 3),
        "unknown component member": lambda d: d["components"]["vibe-qc"].__setitem__("extra", 1),
        "empty scheduler": lambda d: d.__setitem__("scheduler", {}),
        "scheduler port": lambda d: d["scheduler"].__setitem__("port", 1),
        "scheduler string": lambda d: d.__setitem__("scheduler", "suite/vq-config.toml"),
        "two invalid component names": lambda d: d["components"].update(
            {"Zed": {"version": "1", "app": "x"}, "Abe": {"version": "1", "app": "x"}}),
        "missing app": lambda d: d["components"]["vibe-viewer"].__setitem__("app", "Vibe Viewer.app"),
        "interpreter is a directory": lambda d: d["runtime"].__setitem__("python", "runtime/bin"),
        "config is a directory": lambda d: d["scheduler"].__setitem__("config", "suite"),
    }
    for label, change in mutations.items():
        add(label, change)
    for name in vs.REQUIRED_COMPONENTS:
        add(f"without {name}", lambda d, n=name: d["components"].pop(n))
    paths = ["/usr/bin/python3", "\\runtime\\python.exe", "C:/Vibyverse/python.exe",
             "c:\\Vibyverse\\python.exe", "C:python.exe", "\\\\server\\share\\python.exe",
             "//server/share/python.exe", "..", "../python3", "runtime/../../python3",
             "runtime/bin/..", "runtime/../runtime/bin/python3", "", "./runtime/bin/python3",
             "runtime/./bin/python3", "runtime//bin/python3", "runtime/bin/", "runtime\\bin\\python3",
             "runtime/bin/python3:stream", "runtime/bin/python3\n", "runtime/bin/\x00python3",
             "runtime/bin/\x7fpython3", "r" * 1024, "r" * 1025, "\U0001F600" * 600,
             "\U0001F600" * 1025, ".hidden/x", "a..b", "Vibe Viewer.app", 7, None]
    for p in paths:
        for where in ("python", "command", "app", "config"):
            def change(d, p=p, where=where):
                if where == "python":
                    d["runtime"]["python"] = p
                elif where == "command":
                    d["components"]["vibe-qc"]["commands"]["vibeqc"] = p
                elif where == "app":
                    d["components"]["vibe-viewer"]["app"] = p
                else:
                    d["scheduler"]["config"] = p
            add(f"path {p!r:.40} at {where}", change)
    for version in ("2026.12.0", "2026.1.0", "2026.01.0", "2026.0.1", "2026.12.01", "26.12.0",
                    "2026.12.0\n", "2026.12.0-rc1", "２026.12.0"):
        add(f"suite_version {version!r}", lambda d, v=version: d.__setitem__("suite_version", v))
    for version in ("1", "0.20.0rc1", "1.0.0+local", "v1", "", "1 0", "1.0\n", "1" * 64, "1" * 65,
                    "１"):
        add(f"version {version!r}", lambda d, v=version: d["components"]["vibe-qc"].__setitem__(
            "version", v))
    for name in ("qvf", "vibe-qc2", "Vibe", "vibe_qc", "-x", "x-", "a--b", "x\n", "é"):
        add(f"component {name!r}", lambda d, n=name: d["components"].__setitem__(
            n, {"version": "1", "app": "runtime/bin/vq"}))
    for command in ("vq", "vibe-qc", "python3.14", "x+y", ".hidden", "a/b", "a b", "x\n", "123",
                    "c" * 64, "c" * 65):
        add(f"command {command!r}", lambda d, c=command: d["components"]["vibe-qc"].__setitem__(
            "commands", {c: "runtime/bin/vibeqc"}))
    for platform in vs.PLATFORMS:
        for host in vs.PLATFORMS + ("unknown", "linux-arm64"):
            add(f"{platform} read on {host}", lambda d, p=platform: d.__setitem__("platform", p),
                platform=host)
    return out


def _texts():
    nest = lambda n: "[" * n + "]" * n  # noqa: E731
    texts = [
        "", " ", "{", "[]", "null", '"vibyverse.suite/1"', "{}x", "{} {}", "{}",
        '{"schema": "vibyverse.suite/1", "schema": "vibyverse.suite/1"}', '{"a": 1, "\\u0061": 2}',
        '{"schema": "vibyverse.suite/1", "x": Infinity}', '{"x": -Infinity}', '{"x": NaN}',
        '{"x": 01}', '{"x": 1.}', '{"x": .5}', '{"x": +1}', '{"x": 0x10}', '{"x": -}',
        '{"x": [1, 2,]}', '{"x": 1,}', "{'x': 1}", "{x: 1}", '{"x" 1}', '{"x": tru}', '{"x": True}',
        '{"x": "a\tb"}', '{"x": "a\nb"}', '{"x": "\\x41"}', '{"x": "\\u12"}', '{"x": "\\u12G4"}',
        '{"x": "abc', '\ufeff{"schema": "vibyverse.suite/1"}', "\u00a0{}", "{}\u0000",
        '{"x": "\\"\\\\\\/\\b\\f\\n\\r\\t\\u0041\\ud800\\uDFFF"}',
        '{"x": [-0, 0.5, 1e9, 1E-9, -1.5e+300, 1e999]}', ' \t\r\n{ "x" : [ true , false , null ] } \n',
        '{"x": "' + "[" * 200 + '"}', '{"x": "' + "\\\"[" * 100 + '"}',
        '{"\\u00e9": "é", "\U0001F600": "\\ud83d\\ude00"}',
        '{"x": ' + nest(62) + "}", '{"x": ' + nest(63) + "}", '{"x": ' + nest(64) + "}",
        nest(64), nest(65), nest(2000), nest(100000),
        '{"a":' * 64 + "1" + "}" * 64, '{"a":' * 65 + "1" + "}" * 65,
        '{"a":' * 100000 + "1" + "}" * 100000,
        "[" * 70,
    ]
    # A valid manifest with an unknown member nested to the limit and past it.
    for depth in (63, 64):
        doc = json.dumps(manifest(), indent=2)
        texts.append(doc[:-1] + ', "deep": ' + nest(depth) + "}")
    return [(f"text {t[:50]!r}", t) for t in texts] + [
        ("bytes ff fe", b"\xff\xfe{}"), ("encoded surrogate", b'"\xed\xa0\x80"'),
        ("latin-1", '{"schema": "é"}'.encode("latin-1")),
        ("utf-8 BOM bytes", b"\xef\xbb\xbf{}"),
        ("too large", b" " * (vs.MAX_MANIFEST_BYTES + 1)),
        ("at the limit", b"{}" + b" " * (vs.MAX_MANIFEST_BYTES - 2)),
    ]


def test_documents_and_texts(tmp_path):
    requests, labels = [], []
    for i, (label, doc, platform) in enumerate(_documents()):
        root = install(tmp_path / f"d{i}", doc)
        requests.append(load(root, platform))
        labels.append(label)
    for i, (label, text) in enumerate(_texts()):
        root = install(tmp_path / f"t{i}", text=text)
        requests.append(load(root))
        labels.append(label)
    results = agree(requests, labels)
    codes = {r.get("code", "valid") for r in results}
    # The inputs reach every refusal a document can cause.
    assert codes >= set(vs.ERROR_CODES) - {"not-found"}, set(vs.ERROR_CODES) - codes


def test_file_system_cases(tmp_path):
    requests, labels = [], []

    def case(label, path, platform="linux-x64"):
        requests.append(load(path, platform))
        labels.append(label)

    case("nothing there", tmp_path / "nowhere")
    case("manifest path below a file", tmp_path / "nowhere" / vs.MANIFEST_NAME)
    (tmp_path / "afile").write_text("x")
    case("below a file", tmp_path / "afile" / "below")
    (tmp_path / "dir-named" / vs.MANIFEST_NAME).mkdir(parents=True)
    case("a directory named like the manifest", tmp_path / "dir-named" / vs.MANIFEST_NAME)
    root = install(tmp_path / "plain")
    case("by directory", root)
    case("by file", root / vs.MANIFEST_NAME)
    case("with a trailing separator", str(root) + os.sep)
    case("with a dot segment", root / "." / "runtime" / "..")
    for rel in ("runtime/bin/python3", "runtime/bin/vq", "suite/vq-config.toml"):
        r = install(tmp_path / ("missing-" + rel.replace("/", "-")))
        r.joinpath(*rel.split("/")).unlink()
        case(f"missing {rel}", r)
    if hasattr(os, "mkfifo"):
        (tmp_path / "fifo").mkdir()
        os.mkfifo(tmp_path / "fifo" / vs.MANIFEST_NAME)
        case("a FIFO", tmp_path / "fifo")
    if can_symlink(tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "vq").write_text("placeholder\n")
        (outside / "vq-config.toml").write_text("placeholder\n")
        r = install(tmp_path / "link-out")
        (r / "runtime" / "bin" / "vq").unlink()
        os.symlink(outside / "vq", r / "runtime" / "bin" / "vq")
        case("a command linked outside", r)
        r = install(tmp_path / "dir-link-out")
        shutil.rmtree(r / "suite")
        os.symlink(outside, r / "suite")
        case("a directory linked outside", r)
        r = install(tmp_path / "X")
        (tmp_path / "X2").mkdir()
        (tmp_path / "X2" / "vq").write_text("placeholder\n")
        (r / "runtime" / "bin" / "vq").unlink()
        os.symlink(tmp_path / "X2" / "vq", r / "runtime" / "bin" / "vq")
        case("a sibling sharing the root's prefix", r)
        r = install(tmp_path / "link-in")
        (r / "runtime" / "bin" / "python3").unlink()
        (r / "runtime" / "bin" / "python3.14").write_text("placeholder\n")
        os.symlink("python3.14", r / "runtime" / "bin" / "python3")
        case("a link inside the root", r)
        r = install(tmp_path / "dangling")
        (r / "runtime" / "bin" / "vq").unlink()
        os.symlink("nowhere", r / "runtime" / "bin" / "vq")
        case("a dangling link", r)
        r = install(tmp_path / "loop")
        (r / "runtime" / "bin" / "vq").unlink()
        os.symlink("vq", r / "runtime" / "bin" / "vq")
        case("a looping link", r)
        r = install(tmp_path / "to-root")
        (r / "runtime" / "bin" / "vq").unlink()
        os.symlink(r, r / "runtime" / "bin" / "vq")
        case("a command linked to the root", r)
        real = install(tmp_path / "real" / "Vibyverse")
        os.symlink(real, tmp_path / "Linked")
        case("a linked root", tmp_path / "Linked")
        (tmp_path / "man-link").mkdir()
        os.symlink(real / vs.MANIFEST_NAME, tmp_path / "man-link" / vs.MANIFEST_NAME)
        case("a linked manifest", tmp_path / "man-link")
        (tmp_path / "man-dangling").mkdir()
        os.symlink("nowhere.json", tmp_path / "man-dangling" / vs.MANIFEST_NAME)
        case("a dangling manifest link", tmp_path / "man-dangling")
    agree(requests, labels)


# --- discovery ----------------------------------------------------------------------

def _search(tmp_path, platform="linux-x64", **options):
    lone = tmp_path / "lone" / "bin" / "python"
    lone.parent.mkdir(parents=True, exist_ok=True)
    lone.write_text("placeholder\n")
    full = {"environ": {}, "program": str(lone), "platform": platform,
            "home": str(tmp_path / "home"), "system_root": str(tmp_path / "sysroot"),
            "locations": None, "connected": None}
    full.update(options)
    return {"op": "search", "options": full}


def test_discovery(tmp_path):
    requests, labels = [], []

    def case(label, request):
        requests.append(request)
        labels.append(label)

    env_root = install(tmp_path / "env" / "V", manifest(suite_version="2026.1.1"))
    prog_root = install(tmp_path / "prog" / "V", manifest(suite_version="2026.1.2"))
    install(tmp_path / "home" / ".local" / "share" / "vibyverse", manifest(suite_version="2026.1.3"))
    conn_root = install(tmp_path / "conn" / "V", manifest(suite_version="2026.1.4"))
    mac_user = install(tmp_path / "home" / "Applications" / "Vibyverse", manifest("macos-arm64"))
    mac_system = install(tmp_path / "sysroot" / "Applications" / "Vibyverse",
                         manifest("macos-arm64", "2026.12.1"))
    broken = install(tmp_path / "broken", text="{")
    win = install(tmp_path / "Local" / "Programs" / "Vibyverse", manifest("windows-x64"))
    program = str(prog_root / "runtime" / "bin" / "vq")
    deep = prog_root / "Vibe Viewer.app" / "Contents" / "Resources" / "backend" / "main"
    deep.parent.mkdir(parents=True)
    deep.write_text("placeholder\n")
    far = prog_root.joinpath(*[f"d{i}" for i in range(16)], "prog")
    far.parent.mkdir(parents=True)
    far.write_text("x")

    for platform in vs.PLATFORMS + ("unknown",):
        case(f"nothing configured on {platform}", _search(tmp_path, platform))
    case("environment, directory", _search(tmp_path, environ={vs.ENV_VAR: str(env_root)}))
    case("environment, manifest",
         _search(tmp_path, environ={vs.ENV_VAR: str(env_root / vs.MANIFEST_NAME)}))
    case("environment empty", _search(tmp_path, environ={vs.ENV_VAR: ""}))
    case("environment broken, then program",
         _search(tmp_path, environ={vs.ENV_VAR: str(broken)}, program=program))
    case("all four", _search(tmp_path, environ={vs.ENV_VAR: str(env_root)}, program=program,
                             connected=str(conn_root)))
    case("program", _search(tmp_path, program=program))
    case("program deep in a bundle", _search(tmp_path, program=str(deep)))
    case("program 17 levels down", _search(tmp_path, program=str(far)))
    case("program that does not exist", _search(tmp_path, program=str(prog_root / "gone" / "x")))
    case("several programs", _search(tmp_path, program=["", str(tmp_path / "lone" / "bin" / "python"),
                                                         program]))
    case("standard on linux", _search(tmp_path))
    case("standard on macos, system first", _search(tmp_path, "macos-arm64"))
    case("windows locations", _search(tmp_path, "windows-x64", locations=[
        str(tmp_path / "Local" / "Programs" / "Vibyverse"), str(tmp_path / "PF" / "Vibyverse")]))
    case("connected, several", _search(tmp_path, connected=[str(tmp_path / "gone"), str(conn_root)]))
    case("connected for another platform", _search(tmp_path, "windows-x64", locations=[],
                                                    connected=[str(mac_user), str(win)]))
    case("tried once", _search(tmp_path, "macos-arm64", environ={vs.ENV_VAR: str(mac_system)},
                               connected=[str(mac_system), str(mac_system / vs.MANIFEST_NAME),
                                          str(mac_system) + os.sep]))
    case("unsupported host", _search(tmp_path, "linux-arm64",
                                     environ={vs.ENV_VAR: str(env_root)}))
    if can_symlink(tmp_path):
        bindir = tmp_path / "home" / ".local" / "bin"
        bindir.mkdir(parents=True)
        os.symlink(prog_root / "runtime" / "bin" / "vq", bindir / "vq")
        case("program through a link", _search(tmp_path, program=str(bindir / "vq")))
    results = agree(requests, labels)
    assert {r["suite"]["source"] for r in results if r["suite"]} == set(vs.SOURCES)


def test_standard_locations_and_host_names():
    requests = []
    for platform in vs.PLATFORMS + ("linux-arm64",):
        for options in ({"home": "/Users/USER"}, {"home": "/home/USER", "system_root": "/sys-root"},
                        {"home": "/home/USER/", "system_root": "/sys-root/"}, {"home": ""},
                        {"environ": {"HOME": "/home/user"}},
                        {"environ": {"LOCALAPPDATA": "C:\\Users\\USER\\AppData\\Local",
                                     "ProgramFiles": "C:\\Program Files"}},
                        {"environ": {"PROGRAMFILES": "\\\\host\\apps"}},
                        {"environ": {"ProgramFiles": "D:\\", "localappdata": "E:/Local/"}},
                        {"environ": {"LOCALAPPDATA": "AppData", "ProgramFiles": ""}},
                        {"environ": {"ProgramFiles": "C:Program Files"}}):
            requests.append({"op": "locations", "platform": platform, "options": options})
    for system in ("Darwin", "darwin", "Linux", "linux", "Windows", "windows", "FreeBSD"):
        for machine in ("arm64", "aarch64", "ARM64", "x86_64", "AMD64", "amd64", "i386"):
            requests.append({"op": "host", "system": system, "machine": machine})
    agree(requests)
