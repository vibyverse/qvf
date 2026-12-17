"""The reference module ``vibyverse_suite`` (spec/vibyverse-suite-spec.md).

Every refusal code, relative-path resolution, each discovery source in its
order (the environment variable, the manifest beside the running program,
the standard locations of macOS, Linux and Windows with injected roots, a
connected installation), and the module's own contract: standard library
only, Python 3.9 syntax, nothing imported from or executed in an
installation. The conformance cases (conformance/suite) are run by
test_conformance.py through the reference runner.
"""

import ast
import copy
import io
import json
import os
import shutil
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))

import vibyverse_suite as vs  # noqa: E402

ROOT = Path(HERE).resolve().parents[1]
MODULE = Path(vs.__file__)
SCHEMA_PATH = ROOT / "spec" / "vibyverse_suite.schema.json"
TREE = ROOT / "conformance" / "suite" / "tree"

COMMANDS = {
    "vibe-qc": {"vibeqc": "runtime/bin/vibeqc"},
    "vibe-scheduler": {"vq": "runtime/bin/vq"},
    "vibe-viewer": {"vibe-viewer": "runtime/bin/vibe-viewer"},
    "vibe-sketcher": {"vibe-sketcher": "runtime/bin/vibe-sketcher"},
}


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
    """A placeholder installation at ``root`` with ``doc`` as its manifest."""
    root = Path(root)
    files = ["runtime/bin/python3", "suite/vq-config.toml"] + [
        p for cmds in COMMANDS.values() for p in cmds.values()]
    for rel in files:
        path = root.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n")
    if text is None:
        text = json.dumps(manifest() if doc is None else doc, indent=2)
    (root / vs.MANIFEST_NAME).write_bytes(text.encode("utf-8") if isinstance(text, str)
                                          else text)
    return root


def refusal(path, platform="linux-x64"):
    with pytest.raises(vs.SuiteError) as info:
        vs.load(path, platform=platform)
    return info.value


def can_symlink(tmp_path):
    try:
        os.symlink(tmp_path, tmp_path / "probe-link")
    except (OSError, NotImplementedError):
        return False
    os.unlink(tmp_path / "probe-link")
    return True


# ---------------------------------------------------------------- loading


def test_load_returns_absolute_validated_paths(tmp_path):
    root = install(tmp_path / "Vibyverse")
    suite = vs.load(root, platform="linux-x64")
    real = root.resolve()
    assert suite.root == real
    assert suite.manifest == real / vs.MANIFEST_NAME
    assert suite.source == "explicit"
    assert suite.python == real / "runtime" / "bin" / "python3"
    assert suite.python.is_absolute()
    assert suite.python_version == "3.14.8"
    assert suite.scheduler_config == real / "suite" / "vq-config.toml"
    assert suite.command("vq") == real / "runtime" / "bin" / "vq"
    assert suite.command("nothing") is None
    assert dict(suite.versions()) == {name: "1.0.0" for name in COMMANDS}
    assert suite.components["vibe-qc"].app is None
    with pytest.raises(TypeError):
        suite.components["x"] = None        # the mappings are read-only


def test_load_accepts_the_manifest_file_or_its_directory(tmp_path):
    root = install(tmp_path / "Vibyverse")
    by_dir = vs.load(root, platform="linux-x64")
    by_file = vs.load(root / vs.MANIFEST_NAME, platform="linux-x64")
    assert by_dir == by_file


def test_relative_paths_follow_the_moved_installation(tmp_path, monkeypatch):
    first = install(tmp_path / "a" / "Vibyverse")
    second = tmp_path / "b" / "elsewhere"
    shutil.copytree(first, second)
    one = vs.load(first, platform="linux-x64")
    two = vs.load(second, platform="linux-x64")
    assert one.python == first.resolve() / "runtime" / "bin" / "python3"
    assert two.python == second.resolve() / "runtime" / "bin" / "python3"
    # A relative argument is taken from the working directory.
    monkeypatch.chdir(tmp_path / "b")
    assert vs.load("elsewhere", platform="linux-x64").root == second.resolve()


def test_app_may_be_a_directory_or_a_file(tmp_path):
    doc = manifest("macos-arm64")
    doc["components"]["vibe-viewer"] = {"version": "4.1.3", "app": "Vibe Viewer.app"}
    doc["components"]["vibe-sketcher"] = {"version": "0.8.8", "app": "Sketcher.bin"}
    root = install(tmp_path / "Vibyverse", doc)
    (root / "Vibe Viewer.app" / "Contents").mkdir(parents=True)
    (root / "Sketcher.bin").write_text("placeholder\n")
    suite = vs.load(root, platform="macos-arm64")
    assert suite.components["vibe-viewer"].app == root.resolve() / "Vibe Viewer.app"
    assert suite.components["vibe-viewer"].commands == {}
    assert suite.components["vibe-sketcher"].app == root.resolve() / "Sketcher.bin"


def test_symlinks_inside_the_root_are_kept(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symbolic links are not available")
    root = install(tmp_path / "Vibyverse")
    target = root / "runtime" / "bin" / "python3.14"
    (root / "runtime" / "bin" / "python3").unlink()
    target.write_text("placeholder\n")
    os.symlink("python3.14", root / "runtime" / "bin" / "python3")
    suite = vs.load(root, platform="linux-x64")
    # The path is the manifest's, not the link's target.
    assert suite.python == root.resolve() / "runtime" / "bin" / "python3"


def test_an_installation_reached_through_a_linked_directory(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symbolic links are not available")
    real = install(tmp_path / "real" / "Vibyverse")
    os.symlink(real, tmp_path / "Linked")
    suite = vs.load(tmp_path / "Linked", platform="linux-x64")
    assert suite.root == real.resolve()


# --------------------------------------------------------------- refusals


@pytest.mark.parametrize("platform", vs.PLATFORMS)
def test_valid_on_each_platform(tmp_path, platform):
    root = install(tmp_path / "V", manifest(platform))
    assert vs.load(root, platform=platform).platform == platform


def test_refuses_a_missing_manifest(tmp_path):
    assert refusal(tmp_path).code == "not-found"
    assert refusal(tmp_path / "nowhere" / vs.MANIFEST_NAME).code == "not-found"


def test_refuses_an_unreadable_manifest(tmp_path):
    root = install(tmp_path / "a", text=b"\xff\xfe{}")
    assert refusal(root).code == "unreadable"
    big = install(tmp_path / "b", text=" " * (vs.MAX_MANIFEST_BYTES + 1))
    assert refusal(big).code == "unreadable"
    if hasattr(os, "mkfifo"):
        # Not a regular file: refused without opening it (a FIFO would block).
        (tmp_path / "c").mkdir()
        os.mkfifo(tmp_path / "c" / vs.MANIFEST_NAME)
        assert refusal(tmp_path / "c").code == "unreadable"


@pytest.mark.parametrize("text", [
    "{", "[]", "null", '"vibyverse.suite/1"',
    '{"schema": "vibyverse.suite/1", "schema": "vibyverse.suite/1"}',
    '{"schema": "vibyverse.suite/1", "x": Infinity}',
    '{"schema": "vibyverse.suite/1", "x": NaN}',
    # Nesting deeper than MAX_DEPTH, whatever the interpreter's recursion limit.
    '{"schema": "vibyverse.suite/1", "x": ' + "[" * 64 + "]" * 64 + "}",
    "[" * 65 + "]" * 65,
    "[" * 100000 + "]" * 100000,
    '{"a":' * 100000 + "1" + "}" * 100000,
])
def test_refuses_what_is_not_a_json_object(tmp_path, text):
    assert refusal(install(tmp_path / "V", text=text)).code == "not-json"


@pytest.mark.parametrize("text", [
    '{"x": ' + "[" * 63 + "]" * 63 + "}",
    '{"a":' * 64 + "1" + "}" * 64,
    # Brackets inside strings are no nesting, escaped quotes included.
    '{"x": "' + "[" * 200 + '"}',
    '{"x": "' + '\\"[' * 100 + '"}',
])
def test_reads_nesting_up_to_the_limit(tmp_path, text):
    """64 levels are read: these are objects without a suite schema."""
    assert refusal(install(tmp_path / "V", text=text)).code == "unknown-schema"


def _mutated(tmp_path, change, platform="linux-x64"):
    doc = manifest(platform)
    change(doc)
    return install(tmp_path / "V", doc)


@pytest.mark.parametrize("schema,code", [
    (None, "unknown-schema"),
    (1, "unknown-schema"),
    ("vibyverse.suite", "unknown-schema"),
    ("vibyverse.suite/01", "unknown-schema"),
    ("vibyverse.suite/1.1", "unknown-schema"),
    ("VIBYVERSE.SUITE/1", "unknown-schema"),
    ("qvf/1", "unknown-schema"),
    ("vibyverse.suite/0", "unsupported-major"),
    ("vibyverse.suite/2", "unsupported-major"),
    ("vibyverse.suite/10", "unsupported-major"),
])
def test_refuses_other_schema_identifiers(tmp_path, schema, code):
    def change(doc):
        if schema is None:
            del doc["schema"]
        else:
            doc["schema"] = schema
    error = refusal(_mutated(tmp_path, change))
    assert (error.code, error.pointer) == (code, "/schema")


def test_unknown_major_is_refused_before_anything_else(tmp_path):
    """A later major version may change every other member."""
    root = install(tmp_path / "V", {"schema": "vibyverse.suite/2", "layout": "new"})
    assert refusal(root).code == "unsupported-major"


@pytest.mark.parametrize("change,pointer", [
    (lambda d: d.pop("suite_version"), "/suite_version"),
    (lambda d: d.pop("runtime"), "/runtime"),
    (lambda d: d.pop("components"), "/components"),
    (lambda d: d.__setitem__("partial", True), "/partial"),
    (lambda d: d.__setitem__("suite_version", "2026.13.0"), "/suite_version"),
    (lambda d: d.__setitem__("suite_version", "2026.12"), "/suite_version"),
    (lambda d: d.__setitem__("suite_version", 2026), "/suite_version"),
    (lambda d: d.__setitem__("platform", "linux-arm64"), "/platform"),
    (lambda d: d.__setitem__("platform", None), "/platform"),
    (lambda d: d.__setitem__("runtime", "runtime/bin/python3"), "/runtime"),
    (lambda d: d["runtime"].pop("python"), "/runtime/python"),
    (lambda d: d["runtime"].__setitem__("version", "three"), "/runtime/version"),
    (lambda d: d["runtime"].__setitem__("abi", "cp314"), "/runtime/abi"),
    (lambda d: d.__setitem__("components", []), "/components"),
    (lambda d: d["components"].__setitem__("Vibe_QC", {"version": "1", "app": "x"}),
     "/components/Vibe_QC"),
    (lambda d: d["components"].__setitem__("vibe-qc", "1.0.0"), "/components/vibe-qc"),
    (lambda d: d["components"]["vibe-qc"].pop("version"), "/components/vibe-qc/version"),
    (lambda d: d["components"]["vibe-qc"].__setitem__("version", "v1"),
     "/components/vibe-qc/version"),
    (lambda d: d["components"]["vibe-qc"].pop("commands"), "/components/vibe-qc"),
    (lambda d: d["components"]["vibe-qc"].__setitem__("commands", {}),
     "/components/vibe-qc/commands"),
    (lambda d: d["components"]["vibe-qc"].__setitem__("commands", ["vibeqc"]),
     "/components/vibe-qc/commands"),
    (lambda d: d["components"]["vibe-qc"]["commands"].__setitem__("bin/x", "runtime/bin/vq"),
     "/components/vibe-qc/commands/bin~1x"),
    (lambda d: d["components"]["vibe-qc"].__setitem__("app", 3), "/components/vibe-qc/app"),
    (lambda d: d["components"]["vibe-qc"].__setitem__("extra", 1), "/components/vibe-qc/extra"),
    (lambda d: d.__setitem__("scheduler", {}), "/scheduler/config"),
    (lambda d: d.__setitem__("scheduler", {"config": "suite/vq-config.toml", "port": 1}),
     "/scheduler/port"),
])
def test_refuses_malformed_members(tmp_path, change, pointer):
    error = refusal(_mutated(tmp_path, change))
    assert (error.code, error.pointer) == ("invalid", pointer), str(error)
    assert error.path == str((tmp_path / "V" / vs.MANIFEST_NAME).absolute())


@pytest.mark.parametrize("name", vs.REQUIRED_COMPONENTS)
def test_refuses_a_missing_component(tmp_path, name):
    error = refusal(_mutated(tmp_path, lambda d: d["components"].pop(name)))
    assert error.code == "missing-component" and name in str(error)


@pytest.mark.parametrize("path,code", [
    ("/usr/bin/python3", "absolute-path"),
    ("\\runtime\\python.exe", "absolute-path"),
    ("C:/Vibyverse/python.exe", "absolute-path"),
    ("c:\\Vibyverse\\python.exe", "absolute-path"),
    ("C:python.exe", "absolute-path"),
    ("\\\\server\\share\\python.exe", "absolute-path"),
    ("//server/share/python.exe", "absolute-path"),
    ("..", "escapes-root"),
    ("../python3", "escapes-root"),
    ("runtime/../../python3", "escapes-root"),
    ("runtime/bin/..", "escapes-root"),
    ("runtime/../runtime/bin/python3", "escapes-root"),
    ("", "invalid"),
    ("./runtime/bin/python3", "invalid"),
    ("runtime/./bin/python3", "invalid"),
    ("runtime//bin/python3", "invalid"),
    ("runtime/bin/", "invalid"),
    ("runtime\\bin\\python3", "invalid"),
    ("runtime/bin/python3:stream", "invalid"),
    ("runtime/bin/python3\n", "invalid"),
    ("runtime/bin/\x00python3", "invalid"),
    ("r" * 1025, "invalid"),
])
@pytest.mark.parametrize("where", ["python", "command", "app", "config"])
def test_path_rules_apply_to_every_path(tmp_path, path, code, where):
    def change(doc):
        if where == "python":
            doc["runtime"]["python"] = path
        elif where == "command":
            doc["components"]["vibe-qc"]["commands"]["vibeqc"] = path
        elif where == "app":
            doc["components"]["vibe-viewer"]["app"] = path
        else:
            doc["scheduler"]["config"] = path
    assert refusal(_mutated(tmp_path, change)).code == code


def test_refuses_an_unsupported_host(tmp_path):
    root = install(tmp_path / "V")
    assert refusal(root, platform="unknown").code == "unsupported-host"
    assert refusal(root, platform="linux-arm64").code == "unsupported-host"


@pytest.mark.parametrize("manifest_platform", vs.PLATFORMS)
@pytest.mark.parametrize("host", vs.PLATFORMS)
def test_refuses_another_platform(tmp_path, manifest_platform, host):
    root = install(tmp_path / "V", manifest(manifest_platform))
    if host == manifest_platform:
        assert vs.load(root, platform=host).platform == host
    else:
        error = refusal(root, platform=host)
        assert (error.code, error.pointer) == ("platform-mismatch", "/platform")


@pytest.mark.parametrize("rel,pointer", [
    ("runtime/bin/python3", "/runtime/python"),
    ("runtime/bin/vq", "/components/vibe-scheduler/commands/vq"),
    ("suite/vq-config.toml", "/scheduler/config"),
])
def test_refuses_a_missing_path(tmp_path, rel, pointer):
    root = install(tmp_path / "V")
    root.joinpath(*rel.split("/")).unlink()
    error = refusal(root)
    assert (error.code, error.pointer) == ("missing-path", pointer)


def test_refuses_a_missing_app(tmp_path):
    root = _mutated(tmp_path, lambda d: d["components"]["vibe-viewer"].__setitem__(
        "app", "Vibe Viewer.app"))
    error = refusal(root)
    assert (error.code, error.pointer) == ("missing-path", "/components/vibe-viewer/app")


def test_refuses_a_directory_where_a_file_belongs(tmp_path):
    root = _mutated(tmp_path, lambda d: d["runtime"].__setitem__("python", "runtime/bin"))
    assert refusal(root).code == "wrong-kind"
    root2 = _mutated(tmp_path / "2", lambda d: d["scheduler"].__setitem__("config", "suite"))
    assert refusal(root2).code == "wrong-kind"


def test_refuses_a_link_that_leaves_the_root(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symbolic links are not available")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "vq").write_text("placeholder\n")
    root = install(tmp_path / "V")
    (root / "runtime" / "bin" / "vq").unlink()
    os.symlink(outside / "vq", root / "runtime" / "bin" / "vq")
    error = refusal(root)
    assert (error.code, error.pointer) == (
        "escapes-root", "/components/vibe-scheduler/commands/vq")
    # A linked directory inside the root that points outside is refused too.
    root2 = install(tmp_path / "W")
    shutil.rmtree(root2 / "suite")
    (outside / "vq-config.toml").write_text("placeholder\n")
    os.symlink(outside, root2 / "suite")
    assert refusal(root2).code == "escapes-root"


def test_refuses_a_dangling_or_looping_link(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symbolic links are not available")
    root = install(tmp_path / "V")
    (root / "runtime" / "bin" / "vq").unlink()
    os.symlink("nowhere", root / "runtime" / "bin" / "vq")
    assert refusal(root).code == "missing-path"
    (root / "runtime" / "bin" / "vq").unlink()
    os.symlink("vq", root / "runtime" / "bin" / "vq")
    assert refusal(root).code == "missing-path"


def test_error_codes_are_the_documented_ones():
    assert len(set(vs.ERROR_CODES)) == len(vs.ERROR_CODES) == 13
    spec = (ROOT / "spec" / "vibyverse-suite-spec.md").read_text(encoding="utf-8")
    for code in vs.ERROR_CODES:
        assert f"`{code}`" in spec, code


# -------------------------------------------------------------- discovery


def test_host_platform_names():
    assert vs.host_platform("Darwin", "arm64") == "macos-arm64"
    assert vs.host_platform("Linux", "x86_64") == "linux-x64"
    assert vs.host_platform("Linux", "AMD64") == "linux-x64"
    assert vs.host_platform("Windows", "AMD64") == "windows-x64"
    assert vs.host_platform("Darwin", "x86_64") is None
    assert vs.host_platform("Linux", "aarch64") is None
    assert vs.host_platform("Windows", "ARM64") is None
    assert vs.host_platform("FreeBSD", "amd64") is None
    assert vs.host_platform() in vs.PLATFORMS + (None,)


def test_standard_locations_follow_each_platform_convention():
    assert vs.standard_locations("macos-arm64", home="/Users/USER") == [
        "/Applications/Vibyverse", "/Users/USER/Applications/Vibyverse"]
    assert vs.standard_locations("linux-x64", home="/home/USER") == [
        "/opt/vibyverse", "/home/USER/.local/share/vibyverse"]
    env = {"LOCALAPPDATA": "C:\\Users\\USER\\AppData\\Local",
           "ProgramFiles": "C:\\Program Files"}
    assert vs.standard_locations("windows-x64", environ=env) == [
        "C:\\Users\\USER\\AppData\\Local\\Programs\\Vibyverse",
        "C:\\Program Files\\Vibyverse"]
    # Windows variable names are case-insensitive; UNC roots are absolute.
    assert vs.standard_locations("windows-x64", environ={
        "PROGRAMFILES": "\\\\host\\apps"}) == ["\\\\host\\apps\\Vibyverse"]
    # An unset or relative variable gives no location.
    assert vs.standard_locations("windows-x64", environ={
        "LOCALAPPDATA": "AppData", "ProgramFiles": ""}) == []
    assert vs.standard_locations("linux-x64", home="/home/USER", system_root="/sys-root") == [
        "/sys-root/opt/vibyverse", "/home/USER/.local/share/vibyverse"]
    assert vs.standard_locations("linux-x64", environ={"HOME": "/home/user"})[1] == \
        "/home/user/.local/share/vibyverse"
    with pytest.raises(ValueError):
        vs.standard_locations("linux-arm64")


def _no_program(tmp_path):
    """A program path outside every installation of the test."""
    lone = tmp_path / "lone" / "bin" / "python"
    lone.parent.mkdir(parents=True, exist_ok=True)
    lone.write_text("placeholder\n")
    return lone


def _search(tmp_path, platform="linux-x64", **kwargs):
    kwargs.setdefault("environ", {})
    kwargs.setdefault("program", _no_program(tmp_path))
    kwargs.setdefault("home", tmp_path / "home")
    kwargs.setdefault("system_root", tmp_path / "sysroot")
    return vs.search(platform=platform, **kwargs)


def test_nothing_found(tmp_path):
    result = _search(tmp_path)
    assert result.suite is None
    assert [a.source for a in result.attempts] == ["standard", "standard"]
    assert {a.error.code for a in result.attempts} == {"not-found"}
    assert vs.find(platform="linux-x64", environ={}, program=_no_program(tmp_path),
                   home=tmp_path / "home", system_root=tmp_path / "sysroot") is None


@pytest.mark.parametrize("as_dir", [False, True])
def test_environment_variable(tmp_path, as_dir):
    root = install(tmp_path / "custom" / "Suite")
    value = str(root if as_dir else root / vs.MANIFEST_NAME)
    result = _search(tmp_path, environ={vs.ENV_VAR: value})
    assert result.suite.source == "environment"
    assert result.suite.root == root.resolve()
    assert result.attempts[-1].error is None


def test_manifest_beside_the_program(tmp_path):
    root = install(tmp_path / "Vibyverse")
    program = root / "runtime" / "bin" / "python3"
    suite = _search(tmp_path, program=program).suite
    assert (suite.source, suite.root) == ("program", root.resolve())
    # Deep inside an application bundle.
    deep = root / "Vibe Viewer.app" / "Contents" / "Resources" / "backend" / "main"
    deep.parent.mkdir(parents=True)
    deep.write_text("placeholder\n")
    assert _search(tmp_path, program=deep).suite.root == root.resolve()
    # Several programs: the first with a manifest above it.
    assert _search(tmp_path, program=[_no_program(tmp_path), program]).suite.source == \
        "program"


def test_program_reached_through_a_link(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symbolic links are not available")
    root = install(tmp_path / "Vibyverse")
    bindir = tmp_path / "home" / ".local" / "bin"
    bindir.mkdir(parents=True)
    os.symlink(root / "runtime" / "bin" / "vq", bindir / "vq")
    suite = _search(tmp_path, program=bindir / "vq").suite
    assert (suite.source, suite.root) == ("program", root.resolve())


def test_program_defaults_to_the_running_interpreter(tmp_path, monkeypatch):
    root = install(tmp_path / "Vibyverse")
    monkeypatch.setattr(sys, "executable", str(root / "runtime" / "bin" / "python3"))
    result = vs.search(platform="linux-x64", environ={}, home=tmp_path / "home",
                       system_root=tmp_path / "sysroot")
    assert result.suite.source == "program"


@pytest.mark.parametrize("platform,system_dir,user_dir", [
    ("macos-arm64", "Applications/Vibyverse", "Applications/Vibyverse"),
    ("linux-x64", "opt/vibyverse", ".local/share/vibyverse"),
])
def test_standard_locations_posix(tmp_path, platform, system_dir, user_dir):
    sysroot, home = tmp_path / "sysroot", tmp_path / "home"
    user = install(home.joinpath(*user_dir.split("/")), manifest(platform, "2026.12.2"))
    result = _search(tmp_path, platform)
    assert (result.suite.source, result.suite.root) == ("standard", user.resolve())
    # The system location comes first in the order of the specification.
    system = install(sysroot.joinpath(*system_dir.split("/")), manifest(platform, "2026.12.1"))
    assert _search(tmp_path, platform).suite.root == system.resolve()


def test_standard_locations_windows(tmp_path):
    local = tmp_path / "Local"
    program_files = tmp_path / "Program Files"
    env = {"LOCALAPPDATA": str(local), "ProgramFiles": str(program_files)}
    expected = [os.path.join(str(local), "Programs", "Vibyverse"),
                os.path.join(str(program_files), "Vibyverse")]
    if os.name == "nt":
        assert vs.standard_locations("windows-x64", environ=env) == expected
        machine = install(program_files / "Vibyverse", manifest("windows-x64"))
        result = _search(tmp_path, "windows-x64", environ=env)
        assert (result.suite.source, result.suite.root) == ("standard", machine.resolve())
        user = install(local / "Programs" / "Vibyverse", manifest("windows-x64"))
        assert _search(tmp_path, "windows-x64", environ=env).suite.root == user.resolve()
    else:
        # The same search over the locations as they would be on Windows.
        user = install(Path(expected[0]), manifest("windows-x64"))
        result = _search(tmp_path, "windows-x64", locations=expected)
        assert (result.suite.source, result.suite.root) == ("standard", user.resolve())


@pytest.mark.parametrize("several", [False, True])
def test_connected_installation(tmp_path, several):
    root = install(tmp_path / "mine" / "Vibyverse")
    connected = [tmp_path / "gone", root] if several else root
    result = _search(tmp_path, connected=connected)
    assert (result.suite.source, result.suite.root) == ("connected", root.resolve())


def test_search_order_and_fall_through(tmp_path):
    env_root = install(tmp_path / "env" / "V", manifest(suite_version="2026.1.1"))
    prog_root = install(tmp_path / "prog" / "V", manifest(suite_version="2026.1.2"))
    std_root = install(tmp_path / "home" / ".local" / "share" / "vibyverse",
                       manifest(suite_version="2026.1.3"))
    conn_root = install(tmp_path / "conn" / "V", manifest(suite_version="2026.1.4"))
    program = prog_root / "runtime" / "bin" / "vq"
    kwargs = dict(environ={vs.ENV_VAR: str(env_root)}, program=program,
                  connected=conn_root)
    assert _search(tmp_path, **kwargs).suite.suite_version == "2026.1.1"
    (env_root / vs.MANIFEST_NAME).write_text("{")         # a broken explicit choice
    result = _search(tmp_path, **kwargs)
    assert result.suite.suite_version == "2026.1.2"
    assert [(a.source, a.error.code if a.error else None) for a in result.attempts] == [
        ("environment", "not-json"), ("program", None)]
    (prog_root / vs.MANIFEST_NAME).unlink()
    assert _search(tmp_path, **kwargs).suite.suite_version == "2026.1.3"
    shutil.rmtree(std_root)
    assert _search(tmp_path, **kwargs).suite.suite_version == "2026.1.4"


def test_other_platform_installations_are_skipped(tmp_path):
    mac = install(tmp_path / "mac", manifest("macos-arm64"))
    linux = install(tmp_path / "linux", manifest("linux-x64"))
    result = _search(tmp_path, connected=[mac, linux])
    assert result.suite.root == linux.resolve()
    assert ("connected", "platform-mismatch") in [
        (a.source, a.error.code) for a in result.attempts if a.error]


def test_an_unsupported_host_finds_nothing(tmp_path):
    root = install(tmp_path / "V")
    result = vs.search(platform="unknown", environ={vs.ENV_VAR: str(root)},
                       program=_no_program(tmp_path))
    assert result.suite is None
    assert [a.error.code for a in result.attempts] == ["unsupported-host"]


def test_a_candidate_is_tried_once(tmp_path):
    root = install(tmp_path / "V", manifest("macos-arm64"))
    result = _search(tmp_path, environ={vs.ENV_VAR: str(root)}, connected=[root, root])
    assert [a.source for a in result.attempts if a.path == str(root)] == ["environment"]


# ------------------------------------------- nothing is imported or executed


def test_loading_imports_and_runs_nothing_from_the_installation(tmp_path):
    root = install(tmp_path / "V")
    marker = tmp_path / "ran"
    payload = f"open({str(marker)!r}, 'w').write('x')\n"
    site = root / "runtime" / "lib" / "python3.14" / "site-packages"
    site.mkdir(parents=True)
    for name in ("sitecustomize.py", "usercustomize.py", "vibeqc.py", "vibyverse_suite.py"):
        (site / name).write_text(payload)
    (root / "runtime" / "bin" / "vq").write_text("#!/bin/sh\ntouch " + str(marker) + "\n")
    (root / "runtime" / "bin" / "vq").chmod(0o755)
    before = set(sys.modules)
    path_before = list(sys.path)
    vs.search(platform="linux-x64", environ={vs.ENV_VAR: str(root)},
              program=root / "runtime" / "bin" / "vq")
    vs.load(root, platform="linux-x64")
    assert not marker.exists()
    assert sys.path == path_before
    assert not {m for m in set(sys.modules) - before if m.startswith(("vibeqc", "site"))}


STDLIB = {"__future__", "argparse", "dataclasses", "json", "ntpath", "os", "pathlib",
          "platform", "posixpath", "re", "sys", "types", "typing"}


def test_the_module_uses_the_standard_library_only_and_runs_nothing():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])
    assert imported <= STDLIB, imported - STDLIB
    # No built-in that runs code, and no process or loader call of os.
    builtins = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not builtins & {"exec", "eval", "compile", "__import__", "breakpoint"}
    os_calls = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
                and isinstance(n.value, ast.Name) and n.value.id == "os"}
    assert not {c for c in os_calls if c in {"system", "popen", "startfile", "fork",
                                              "add_dll_directory"}
                or c.startswith(("exec", "spawn", "posix_spawn"))}, os_calls
    # Writing is not reading: the module opens files for reading only.
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and getattr(call.func, "id", None) == "open":
            mode = call.args[1].value if len(call.args) > 1 else "r"
            assert mode in ("r", "rb"), mode


def test_the_module_parses_as_python_3_9():
    source = MODULE.read_text(encoding="utf-8")
    ast.parse(source, feature_version=(3, 9))
    assert "from __future__ import annotations" in source


# ------------------------------------------------- schema and command line


def test_the_schema_matches_the_module():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    props = schema["properties"]
    assert props["schema"]["const"] == vs.SCHEMA
    assert tuple(props["platform"]["enum"]) == vs.PLATFORMS
    assert tuple(props["components"]["required"]) == vs.REQUIRED_COMPONENTS
    assert set(schema["required"]) == {"schema", "suite_version", "platform", "runtime",
                                       "components"}
    assert set(props) == set(schema["required"]) | {"scheduler"}


def test_check_manifest_agrees_with_the_schema_on_mutations():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    validator.check_schema(schema)
    base = manifest()
    base["components"]["vibe-viewer"]["app"] = "Vibe Viewer.app"
    docs = [base]
    paths = ["/abs", "C:/x", "a\\b", "a:b", "..", "a/../b", "./a", "a//b", "a/", "",
             "a\n", "a\x7f", "Vibe Viewer.app", "r" * 1024, "r" * 1025, ".hidden/x", "a..b"]
    for p in paths:
        for where in ("runtime", "app", "command", "config"):
            d = copy.deepcopy(base)
            if where == "runtime":
                d["runtime"]["python"] = p
            elif where == "app":
                d["components"]["vibe-viewer"]["app"] = p
            elif where == "command":
                d["components"]["vibe-qc"]["commands"]["vibeqc"] = p
            else:
                d["scheduler"]["config"] = p
            docs.append(d)
    for version in ("2026.12.0", "2026.1.0", "2026.01.0", "2026.0.1", "2026.12.01", "26.12.0",
                    "2026.12.0\n", "2026.12.0-rc1"):
        d = copy.deepcopy(base)
        d["suite_version"] = version
        docs.append(d)
    for version in ("1", "0.20.0rc1", "1.0.0+local", "v1", "", "1 0", "1.0\n", "1" * 65):
        d = copy.deepcopy(base)
        d["components"]["vibe-qc"]["version"] = version
        docs.append(d)
    for name in ("qvf", "vibe-qc2", "Vibe", "vibe_qc", "-x", "x-", "a--b", "x\n"):
        d = copy.deepcopy(base)
        d["components"][name] = {"version": "1", "app": "Vibe Viewer.app"}
        docs.append(d)
    for command in ("vq", "vibe-qc", "python3.14", "x+y", ".hidden", "a/b", "a b", "x\n"):
        d = copy.deepcopy(base)
        d["components"]["vibe-qc"]["commands"] = {command: "runtime/bin/vibeqc"}
        docs.append(d)
    for d in docs:
        try:
            vs.check_manifest(d)
            module_ok = True
        except vs.SuiteError:
            module_ok = False
        assert validator.is_valid(d) == module_ok, json.dumps(d)[:400]


def test_command_line_reports_without_running(tmp_path):
    root = install(tmp_path / "V", manifest(vs.host_platform() or "linux-x64"))
    out = io.StringIO()
    with redirect_stdout(out):
        rc = vs._main([str(root)])
    if vs.host_platform() is None:
        assert rc == 1
        return
    assert rc == 0
    report = json.loads(out.getvalue())
    assert report["components"]["vibe-scheduler"]["commands"]["vq"] == str(
        root.resolve() / "runtime" / "bin" / "vq")
    out = io.StringIO()
    with redirect_stdout(out):
        assert vs._main([str(tmp_path / "missing")]) == 1
    assert json.loads(out.getvalue())["error"] == "not-found"
