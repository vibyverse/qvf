// The JavaScript reader of the suite manifest, ../vibyverse_suite.cjs
// (spec/vibyverse-suite-spec.md): every refusal code, relative-path
// resolution, each discovery source in its order with injected roots, links
// that leave the root, and the module's own contract: Node built-ins only,
// loadable by require() and import, nothing required from or executed in an
// installation. The conformance cases run through scripts/conformance.mjs;
// python/tests/test_vibyverse_suite_js_parity.py checks that this reader and
// the Python one agree.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
  chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, symlinkSync,
  unlinkSync, writeFileSync,
} from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { after, test } from "node:test";

import * as named from "../vibyverse_suite.cjs";
import vs from "../vibyverse_suite.cjs";
import { DEFAULT_SUITE, runSuite } from "../scripts/conformance.mjs";

const MODULE = fileURLToPath(new URL("../vibyverse_suite.cjs", import.meta.url));
const ROOT = resolve(dirname(MODULE), "..");
const require = createRequire(import.meta.url);

const COMMANDS = {
  "vibe-qc": { vibeqc: "runtime/bin/vibeqc" },
  "vibe-scheduler": { vq: "runtime/bin/vq" },
  "vibe-viewer": { "vibe-viewer": "runtime/bin/vibe-viewer" },
  "vibe-sketcher": { "vibe-sketcher": "runtime/bin/vibe-sketcher" },
};

const scratch = mkdtempSync(join(tmpdir(), "qvf-suite-js-"));
after(() => rmSync(scratch, { recursive: true, force: true }));
let serial = 0;
/** A new empty directory for one test. */
function tmp() {
  const dir = join(scratch, `t${++serial}`);
  mkdirSync(dir);
  return dir;
}

/** @param {string} [platform] @param {string} [suiteVersion] @returns {any} */
function manifest(platform = "linux-x64", suiteVersion = "2026.12.0") {
  return {
    schema: "vibyverse.suite/1",
    suite_version: suiteVersion,
    platform,
    runtime: { python: "runtime/bin/python3", version: "3.14.8" },
    components: Object.fromEntries(Object.entries(COMMANDS).map(([n, c]) => [n, { version: "1.0.0", commands: { ...c } }])),
    scheduler: { config: "suite/vq-config.toml" },
  };
}

/**
 * A placeholder installation at `root` with `doc` (or the bytes `text`) as its manifest.
 * @param {string} root @param {any} [doc] @param {string | Uint8Array} [text]
 */
function install(root, doc, text) {
  const files = ["runtime/bin/python3", "suite/vq-config.toml", ...Object.values(COMMANDS).flatMap(Object.values)];
  for (const rel of files) {
    const p = join(root, ...rel.split("/"));
    mkdirSync(dirname(p), { recursive: true });
    writeFileSync(p, "placeholder\n");
  }
  writeFileSync(join(root, vs.MANIFEST_NAME), text ?? JSON.stringify(doc ?? manifest(), null, 2));
  return root;
}

/** @param {string} p @param {string} [platform] @returns {any} */
function refusal(p, platform = "linux-x64") {
  try {
    vs.load(p, { platform });
  } catch (error) {
    assert.ok(error instanceof vs.SuiteError, String(error));
    return error;
  }
  assert.fail(`${p} was accepted`);
}

/** @param {(doc: any) => void} change @param {string} [platform] */
function mutated(change, platform = "linux-x64") {
  const doc = manifest(platform);
  change(doc);
  return install(join(tmp(), "V"), doc);
}

const canSymlink = (() => {
  const dir = tmp();
  try {
    symlinkSync(dir, join(dir, "probe"));
    return true;
  } catch {
    return false;
  }
})();

// ---------------------------------------------------------------- the module

test("require() and import load the same module with named exports", () => {
  const required = require("../vibyverse_suite.cjs");
  assert.equal(vs, required);
  for (const name of ["load", "search", "find", "checkManifest", "hostPlatform", "standardLocations", "SuiteError",
    "Suite", "SCHEMA", "SCHEMA_MAJOR", "MANIFEST_NAME", "ENV_VAR", "PLATFORMS", "REQUIRED_COMPONENTS", "SOURCES",
    "ERROR_CODES", "MAX_MANIFEST_BYTES", "MAX_DEPTH"]) {
    assert.equal(/** @type {any} */ (named)[name], /** @type {any} */ (required)[name], name);
  }
});

test("the constants are those of the specification and the Python reader", () => {
  assert.equal(vs.SCHEMA, "vibyverse.suite/1");
  assert.equal(vs.MANIFEST_NAME, "vibyverse-suite.json");
  assert.equal(vs.ENV_VAR, "VIBYVERSE_SUITE");
  assert.deepEqual(vs.PLATFORMS, ["macos-arm64", "linux-x64", "windows-x64"]);
  assert.deepEqual(vs.REQUIRED_COMPONENTS, ["vibe-qc", "vibe-scheduler", "vibe-viewer", "vibe-sketcher"]);
  assert.deepEqual(vs.SOURCES, ["environment", "program", "standard", "connected"]);
  assert.equal(new Set(vs.ERROR_CODES).size, 13);
  const spec = readFileSync(join(ROOT, "spec", "vibyverse-suite-spec.md"), "utf8");
  for (const code of vs.ERROR_CODES) assert.ok(spec.includes(`\`${code}\``), code);
  const python = readFileSync(join(ROOT, "python", "vibyverse_suite.py"), "utf8");
  const tuple = /ERROR_CODES = \(([\s\S]*?)\n\)/.exec(python);
  assert.ok(tuple);
  assert.deepEqual([...tuple[1].matchAll(/^\s*"([a-z-]+)",/gm)].map((m) => m[1]), [...vs.ERROR_CODES]);
  assert.match(python, new RegExp(`^MAX_MANIFEST_BYTES = 1 << 20$`, "m"));
  assert.equal(vs.MAX_MANIFEST_BYTES, 1 << 20);
  assert.match(python, new RegExp(`^MAX_DEPTH = ${vs.MAX_DEPTH}$`, "m"));
  const schema = JSON.parse(readFileSync(join(ROOT, "spec", "vibyverse_suite.schema.json"), "utf8"));
  assert.equal(schema.properties.schema.const, vs.SCHEMA);
  assert.deepEqual(schema.properties.platform.enum, [...vs.PLATFORMS]);
  assert.deepEqual(schema.properties.components.required, [...vs.REQUIRED_COMPONENTS]);
});

test("the module requires only node:fs, node:path and node:os and runs nothing", () => {
  const source = readFileSync(MODULE, "utf8");
  const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  const required = [...code.matchAll(/\brequire\s*\(\s*([^)]*)\)/g)].map((m) => m[1]);
  assert.deepEqual(required.sort(), ['"node:fs"', '"node:os"', '"node:path"']);
  assert.doesNotMatch(code, /\bimport\s*\(|\beval\s*\(|\bFunction\s*\(|child_process|worker_threads|node:vm|process\.dlopen|process\.binding/);
  // File system calls: reading and asking only.
  const fsCalls = new Set([...code.matchAll(/\bfs\.([A-Za-z]+)/g)].map((m) => m[1]));
  const reading = new Set(["lstatSync", "statSync", "openSync", "readSync", "closeSync", "realpathSync"]);
  for (const call of fsCalls) assert.ok(reading.has(call), `fs.${call}`);
  for (const m of code.matchAll(/fs\.openSync\(([^)]*)\)/g)) assert.match(m[1] ?? "", /,\s*"r"$/);
  assert.match(source.split("\n")[0] ?? "", /^\/\/ SPDX-License-Identifier: Apache-2.0$/);
});

// ---------------------------------------------------------------- loading

test("load returns absolute, validated paths in frozen objects", () => {
  const root = install(join(tmp(), "Vibyverse"));
  const suite = vs.load(root, { platform: "linux-x64" });
  const real = realpathSync(root);
  assert.ok(suite instanceof vs.Suite);
  assert.equal(suite.root, real);
  assert.equal(suite.manifest, join(real, vs.MANIFEST_NAME));
  assert.equal(suite.source, "explicit");
  assert.equal(suite.schema, "vibyverse.suite/1");
  assert.equal(suite.suiteVersion, "2026.12.0");
  assert.equal(suite.platform, "linux-x64");
  assert.equal(suite.python, join(real, "runtime", "bin", "python3"));
  assert.equal(suite.pythonVersion, "3.14.8");
  assert.equal(suite.schedulerConfig, join(real, "suite", "vq-config.toml"));
  assert.equal(suite.command("vq"), join(real, "runtime", "bin", "vq"));
  assert.equal(suite.command("nothing"), null);
  assert.equal(suite.command("toString"), null);
  assert.deepEqual({ ...suite.versions() }, Object.fromEntries(Object.keys(COMMANDS).map((n) => [n, "1.0.0"])));
  assert.equal(suite.components["vibe-qc"]?.app, null);
  assert.equal(suite.components["vibe-qc"]?.name, "vibe-qc");
  assert.ok(Object.isFrozen(suite) && Object.isFrozen(suite.components) && Object.isFrozen(suite.versions()));
  assert.ok(Object.isFrozen(suite.components["vibe-qc"]) && Object.isFrozen(suite.components["vibe-qc"]?.commands));
  assert.throws(() => { /** @type {any} */ (suite.components).x = 1; }, TypeError);
});

test("load accepts the manifest file or its directory, and a relative path", () => {
  const dir = tmp();
  const root = install(join(dir, "Vibyverse"));
  const byDir = vs.load(root, { platform: "linux-x64" });
  const byFile = vs.load(join(root, vs.MANIFEST_NAME), { platform: "linux-x64" });
  assert.deepEqual(byDir, byFile);
  const cwd = process.cwd();
  process.chdir(dir);
  try {
    assert.equal(vs.load("Vibyverse", { platform: "linux-x64" }).root, realpathSync(root));
  } finally {
    process.chdir(cwd);
  }
  assert.throws(() => vs.load(/** @type {any} */ (42)), TypeError);
});

test("relative paths follow a moved installation", () => {
  const first = install(join(tmp(), "a", "Vibyverse"));
  const second = join(tmp(), "elsewhere");
  cpSync(first, second, { recursive: true });
  assert.equal(vs.load(first, { platform: "linux-x64" }).python, join(realpathSync(first), "runtime", "bin", "python3"));
  assert.equal(vs.load(second, { platform: "linux-x64" }).python, join(realpathSync(second), "runtime", "bin", "python3"));
});

test("an app may be a directory or a file", () => {
  const doc = manifest("macos-arm64");
  doc.components["vibe-viewer"] = { version: "4.1.3", app: "Vibe Viewer.app" };
  doc.components["vibe-sketcher"] = { version: "0.8.8", app: "Sketcher.bin" };
  const root = install(join(tmp(), "Vibyverse"), doc);
  mkdirSync(join(root, "Vibe Viewer.app", "Contents"), { recursive: true });
  writeFileSync(join(root, "Sketcher.bin"), "placeholder\n");
  const suite = vs.load(root, { platform: "macos-arm64" });
  assert.equal(suite.components["vibe-viewer"]?.app, join(realpathSync(root), "Vibe Viewer.app"));
  assert.deepEqual({ ...suite.components["vibe-viewer"]?.commands }, {});
  assert.equal(suite.components["vibe-sketcher"]?.app, join(realpathSync(root), "Sketcher.bin"));
});

test("links inside the root are kept with the manifest's spelling", { skip: !canSymlink }, () => {
  const root = install(join(tmp(), "Vibyverse"));
  unlinkSync(join(root, "runtime", "bin", "python3"));
  writeFileSync(join(root, "runtime", "bin", "python3.14"), "placeholder\n");
  symlinkSync("python3.14", join(root, "runtime", "bin", "python3"));
  assert.equal(vs.load(root, { platform: "linux-x64" }).python, join(realpathSync(root), "runtime", "bin", "python3"));
});

test("an installation reached through a linked directory", { skip: !canSymlink }, () => {
  const dir = tmp();
  const real = install(join(dir, "real", "Vibyverse"));
  symlinkSync(real, join(dir, "Linked"));
  assert.equal(vs.load(join(dir, "Linked"), { platform: "linux-x64" }).root, realpathSync(real));
});

// --------------------------------------------------------------- refusals

for (const platform of vs.PLATFORMS) {
  test(`valid on ${platform}`, () => {
    const root = install(join(tmp(), "V"), manifest(platform));
    assert.equal(vs.load(root, { platform }).platform, platform);
  });
}

test("a missing manifest is not-found", () => {
  const dir = tmp();
  assert.equal(refusal(dir).code, "not-found");
  const error = refusal(join(dir, "nowhere", vs.MANIFEST_NAME));
  assert.equal(error.code, "not-found");
  assert.equal(error.path, join(dir, "nowhere", vs.MANIFEST_NAME));
  writeFileSync(join(dir, "file"), "x");
  assert.equal(refusal(join(dir, "file", "below")).code, "not-found");
});

test("an unreadable manifest: bad UTF-8, too large, not a regular file", () => {
  assert.equal(refusal(install(join(tmp(), "a"), undefined, new Uint8Array([0xff, 0xfe, 0x7b, 0x7d]))).code, "unreadable");
  // An encoded surrogate is not UTF-8 either.
  assert.equal(refusal(install(join(tmp(), "s"), undefined, new Uint8Array([0x22, 0xed, 0xa0, 0x80, 0x22]))).code, "unreadable");
  assert.equal(refusal(install(join(tmp(), "b"), undefined, " ".repeat(vs.MAX_MANIFEST_BYTES + 1))).code, "unreadable");
  // Exactly at the limit is read (and then refused for what it says).
  assert.equal(refusal(install(join(tmp(), "c"), undefined, `${"{}"}${" ".repeat(vs.MAX_MANIFEST_BYTES - 2)}`)).code,
    "unknown-schema");
  // A directory named like the manifest is looked into, not read.
  const d = tmp();
  mkdirSync(join(d, vs.MANIFEST_NAME));
  assert.equal(refusal(join(d, vs.MANIFEST_NAME)).code, "not-found");
});

test("a FIFO is refused without opening it", { skip: process.platform === "win32" }, () => {
  const dir = tmp();
  const made = spawnSync("mkfifo", [join(dir, vs.MANIFEST_NAME)]);
  if (made.status !== 0) return;
  assert.equal(refusal(dir).code, "unreadable");
});

test("a dangling manifest link is unreadable, a linked manifest is read", { skip: !canSymlink }, () => {
  const dir = tmp();
  symlinkSync("nowhere.json", join(dir, vs.MANIFEST_NAME));
  assert.equal(refusal(dir).code, "unreadable");
  const real = install(join(tmp(), "real"));
  const linked = tmp();
  symlinkSync(join(real, vs.MANIFEST_NAME), join(linked, vs.MANIFEST_NAME));
  // The root is the directory of the manifest's target.
  assert.equal(vs.load(linked, { platform: "linux-x64" }).root, realpathSync(real));
});

const nest = (/** @type {number} */ n) => "[".repeat(n) + "]".repeat(n);
for (const text of [
  "", " ", "{", "[]", "null", '"vibyverse.suite/1"', "{}x", "{} {}",
  '{"schema": "vibyverse.suite/1", "schema": "vibyverse.suite/1"}',
  '{"a": 1, "\\u0061": 2}',
  '{"schema": "vibyverse.suite/1", "x": Infinity}',
  '{"schema": "vibyverse.suite/1", "x": -Infinity}',
  '{"schema": "vibyverse.suite/1", "x": NaN}',
  '{"x": 01}', '{"x": 1.}', '{"x": .5}', '{"x": +1}', '{"x": 0x10}', '{"x": -}',
  '{"x": [1, 2,]}', '{"x": 1,}', "{'x': 1}", '{x: 1}', '{"x" 1}', '{"x": tru}', '{"x": True}',
  '{"x": "a\tb"}', '{"x": "a\nb"}', '{"x": "\\x41"}', '{"x": "\\u12"}', '{"x": "\\u12G4"}', '{"x": "abc',
  '\ufeff{"schema": "vibyverse.suite/1"}', '\u00a0{}', "{}\u0000",
  `{"x": ${nest(64)}}`, nest(100000), `{"a":`.repeat(100000) + "1" + "}".repeat(100000),
]) {
  test(`not a JSON object: ${JSON.stringify(text.slice(0, 60))}`, () => {
    assert.equal(refusal(install(join(tmp(), "V"), undefined, text)).code, "not-json");
  });
}

test("JSON that is read: escapes, numbers, whitespace, strings holding brackets, nesting at the limit", () => {
  // Each is a JSON object without a vibyverse.suite schema: read, then unknown-schema.
  for (const text of [
    '{"x": "\\"\\\\\\/\\b\\f\\n\\r\\t\\u0041\\ud800\\uDFFF"}', '{"x": [-0, 0.5, 1e9, 1E-9, -1.5e+300, 1e999]}',
    ' \t\r\n{ "x" : [ true , false , null ] } \n', `{"x": "${"[".repeat(200)}"}`, `{"x": ${nest(63)}}`,
    '{"\\u00e9": "é", "😀": "\\ud83d\\ude00"}',
  ]) {
    assert.equal(refusal(install(join(tmp(), "V"), undefined, text)).code, "unknown-schema", text);
  }
});

/** @param {any} doc @param {string | null} schema */
function setSchema(doc, schema) {
  if (schema === null) delete doc.schema;
  else doc.schema = schema;
}

for (const [schema, code] of /** @type {[any, string][]} */ ([
  [null, "unknown-schema"], [1, "unknown-schema"], ["vibyverse.suite", "unknown-schema"],
  ["vibyverse.suite/01", "unknown-schema"], ["vibyverse.suite/1.1", "unknown-schema"],
  ["VIBYVERSE.SUITE/1", "unknown-schema"], ["qvf/1", "unknown-schema"], ["vibyverse.suite/1\n", "unknown-schema"],
  ["vibyverse.suite/0", "unsupported-major"], ["vibyverse.suite/2", "unsupported-major"],
  ["vibyverse.suite/10", "unsupported-major"], ["vibyverse.suite/100000000000000000000001", "unsupported-major"],
])) {
  test(`schema ${JSON.stringify(schema)} is ${code}`, () => {
    const error = refusal(mutated((d) => setSchema(d, schema)));
    assert.deepEqual([error.code, error.pointer], [code, "/schema"]);
  });
}

test("an unknown major version is refused before anything else", () => {
  const root = install(join(tmp(), "V"), { schema: "vibyverse.suite/2", layout: "new" });
  assert.equal(refusal(root).code, "unsupported-major");
});

for (const [label, change, pointer] of /** @type {[string, (d: any) => void, string][]} */ ([
  ["no suite_version", (d) => delete d.suite_version, "/suite_version"],
  ["no runtime", (d) => delete d.runtime, "/runtime"],
  ["no components", (d) => delete d.components, "/components"],
  ["unknown member", (d) => { d.partial = true; }, "/partial"],
  // By code point U+FFFF comes before U+1F600; by UTF-16 unit it comes after.
  ["unknown members sorted by code point", (d) => { d["\u{1F600}"] = 1; d["\uFFFF"] = 1; }, "/\uFFFF"],
  ["unknown member __proto__", (d) => { Object.defineProperty(d, "__proto__", { value: 1, enumerable: true }); },
    "/__proto__"],
  ["month 13", (d) => { d.suite_version = "2026.13.0"; }, "/suite_version"],
  ["two-part version", (d) => { d.suite_version = "2026.12"; }, "/suite_version"],
  ["version with newline", (d) => { d.suite_version = "2026.12.0\n"; }, "/suite_version"],
  ["numeric version", (d) => { d.suite_version = 2026; }, "/suite_version"],
  ["linux-arm64", (d) => { d.platform = "linux-arm64"; }, "/platform"],
  ["null platform", (d) => { d.platform = null; }, "/platform"],
  ["runtime as a string", (d) => { d.runtime = "runtime/bin/python3"; }, "/runtime"],
  ["runtime as an array", (d) => { d.runtime = []; }, "/runtime"],
  ["no runtime python", (d) => delete d.runtime.python, "/runtime/python"],
  ["runtime version three", (d) => { d.runtime.version = "three"; }, "/runtime/version"],
  ["runtime abi", (d) => { d.runtime.abi = "cp314"; }, "/runtime/abi"],
  ["components as an array", (d) => { d.components = []; }, "/components"],
  ["component name", (d) => { d.components.Vibe_QC = { version: "1", app: "x" }; }, "/components/Vibe_QC"],
  ["component name with slash", (d) => { d.components["a/b"] = { version: "1", app: "x" }; }, "/components/a~1b"],
  ["component as a string", (d) => { d.components["vibe-qc"] = "1.0.0"; }, "/components/vibe-qc"],
  ["no component version", (d) => delete d.components["vibe-qc"].version, "/components/vibe-qc/version"],
  ["component version v1", (d) => { d.components["vibe-qc"].version = "v1"; }, "/components/vibe-qc/version"],
  ["neither commands nor app", (d) => delete d.components["vibe-qc"].commands, "/components/vibe-qc"],
  ["empty commands", (d) => { d.components["vibe-qc"].commands = {}; }, "/components/vibe-qc/commands"],
  ["commands as an array", (d) => { d.components["vibe-qc"].commands = ["vibeqc"]; }, "/components/vibe-qc/commands"],
  ["command name with slash", (d) => { d.components["vibe-qc"].commands["bin/x"] = "runtime/bin/vq"; },
    "/components/vibe-qc/commands/bin~1x"],
  ["command name with tilde", (d) => { d.components["vibe-qc"].commands["~x"] = "runtime/bin/vq"; },
    "/components/vibe-qc/commands/~0x"],
  ["app as a number", (d) => { d.components["vibe-qc"].app = 3; }, "/components/vibe-qc/app"],
  ["unknown component member", (d) => { d.components["vibe-qc"].extra = 1; }, "/components/vibe-qc/extra"],
  ["empty scheduler", (d) => { d.scheduler = {}; }, "/scheduler/config"],
  ["scheduler port", (d) => { d.scheduler.port = 1; }, "/scheduler/port"],
])) {
  test(`malformed member: ${label}`, () => {
    const root = mutated(change);
    const error = refusal(root);
    assert.deepEqual([error.code, error.pointer], ["invalid", pointer], error.message);
    assert.equal(error.path, join(root, vs.MANIFEST_NAME));
  });
}

for (const name of vs.REQUIRED_COMPONENTS) {
  test(`missing component ${name}`, () => {
    const error = refusal(mutated((d) => delete d.components[name]));
    assert.equal(error.code, "missing-component");
    assert.ok(error.message.includes(name));
    assert.equal(error.pointer, "/components");
  });
}

const PATH_CASES = /** @type {[string, string][]} */ ([
  ["/usr/bin/python3", "absolute-path"], ["\\runtime\\python.exe", "absolute-path"],
  ["C:/Vibyverse/python.exe", "absolute-path"], ["c:\\Vibyverse\\python.exe", "absolute-path"],
  ["C:python.exe", "absolute-path"], ["\\\\server\\share\\python.exe", "absolute-path"],
  ["//server/share/python.exe", "absolute-path"],
  ["..", "escapes-root"], ["../python3", "escapes-root"], ["runtime/../../python3", "escapes-root"],
  ["runtime/bin/..", "escapes-root"], ["runtime/../runtime/bin/python3", "escapes-root"],
  ["", "invalid"], ["./runtime/bin/python3", "invalid"], ["runtime/./bin/python3", "invalid"],
  ["runtime//bin/python3", "invalid"], ["runtime/bin/", "invalid"], ["runtime\\bin\\python3", "invalid"],
  ["runtime/bin/python3:stream", "invalid"], ["runtime/bin/python3\n", "invalid"],
  ["runtime/bin/\x00python3", "invalid"], ["runtime/bin/\x7fpython3", "invalid"], ["r".repeat(1025), "invalid"],
  // The limit counts code points: 600 astral characters are 1200 UTF-16 units but 600 code points.
  ["\u{1F600}".repeat(600), "missing-path"], ["r".repeat(1024), "missing-path"],
]);
for (const where of ["python", "command", "app", "config"]) {
  test(`path rules apply to ${where}`, () => {
    for (const [p, code] of PATH_CASES) {
      const root = mutated((doc) => {
        if (where === "python") doc.runtime.python = p;
        else if (where === "command") doc.components["vibe-qc"].commands.vibeqc = p;
        else if (where === "app") doc.components["vibe-viewer"].app = p;
        else doc.scheduler.config = p;
      });
      assert.equal(refusal(root).code, code, JSON.stringify(p.slice(0, 40)));
    }
  });
}

test("an unsupported host", () => {
  const root = install(join(tmp(), "V"));
  assert.equal(refusal(root, "unknown").code, "unsupported-host");
  assert.equal(refusal(root, "linux-arm64").code, "unsupported-host");
});

test("each platform reads only its own installations", () => {
  for (const manifestPlatform of vs.PLATFORMS) {
    const root = install(join(tmp(), "V"), manifest(manifestPlatform));
    for (const host of vs.PLATFORMS) {
      if (host === manifestPlatform) {
        assert.equal(vs.load(root, { platform: host }).platform, host);
      } else {
        const error = refusal(root, host);
        assert.deepEqual([error.code, error.pointer], ["platform-mismatch", "/platform"]);
      }
    }
  }
});

for (const [rel, pointer] of [
  ["runtime/bin/python3", "/runtime/python"], ["runtime/bin/vq", "/components/vibe-scheduler/commands/vq"],
  ["suite/vq-config.toml", "/scheduler/config"],
]) {
  test(`a missing ${rel}`, () => {
    const root = install(join(tmp(), "V"));
    unlinkSync(join(root, .../** @type {string} */ (rel).split("/")));
    const error = refusal(root);
    assert.deepEqual([error.code, error.pointer], ["missing-path", pointer]);
  });
}

test("a missing app", () => {
  const error = refusal(mutated((d) => { d.components["vibe-viewer"].app = "Vibe Viewer.app"; }));
  assert.deepEqual([error.code, error.pointer], ["missing-path", "/components/vibe-viewer/app"]);
});

test("a directory where a file belongs is wrong-kind", () => {
  assert.equal(refusal(mutated((d) => { d.runtime.python = "runtime/bin"; })).code, "wrong-kind");
  assert.equal(refusal(mutated((d) => { d.scheduler.config = "suite"; })).code, "wrong-kind");
});

test("a link that leaves the root is escapes-root", { skip: !canSymlink }, () => {
  const dir = tmp();
  const outside = join(dir, "outside");
  mkdirSync(outside);
  writeFileSync(join(outside, "vq"), "placeholder\n");
  const root = install(join(dir, "V"));
  unlinkSync(join(root, "runtime", "bin", "vq"));
  symlinkSync(join(outside, "vq"), join(root, "runtime", "bin", "vq"));
  const error = refusal(root);
  assert.deepEqual([error.code, error.pointer], ["escapes-root", "/components/vibe-scheduler/commands/vq"]);
  // A linked directory inside the root that points outside is refused too.
  const root2 = install(join(dir, "W"));
  rmSync(join(root2, "suite"), { recursive: true });
  writeFileSync(join(outside, "vq-config.toml"), "placeholder\n");
  symlinkSync(outside, join(root2, "suite"));
  assert.equal(refusal(root2).code, "escapes-root");
  // A sibling whose name starts with the root's is outside it.
  const root3 = install(join(dir, "X"));
  mkdirSync(join(dir, "X2"));
  writeFileSync(join(dir, "X2", "vq"), "placeholder\n");
  unlinkSync(join(root3, "runtime", "bin", "vq"));
  symlinkSync(join(dir, "X2", "vq"), join(root3, "runtime", "bin", "vq"));
  assert.equal(refusal(root3).code, "escapes-root");
});

test("a dangling or looping link is missing-path", { skip: !canSymlink }, () => {
  const root = install(join(tmp(), "V"));
  const vq = join(root, "runtime", "bin", "vq");
  unlinkSync(vq);
  symlinkSync("nowhere", vq);
  assert.equal(refusal(root).code, "missing-path");
  unlinkSync(vq);
  symlinkSync("vq", vq);
  assert.equal(refusal(root).code, "missing-path");
});

test("checkManifest takes JSON.parse values and checks no file", () => {
  assert.equal(vs.checkManifest(manifest()), undefined);
  assert.equal(vs.checkManifest(JSON.parse(JSON.stringify(manifest("windows-x64")))), undefined);
  for (const [doc, code] of /** @type {[unknown, string][]} */ ([
    [[], "not-json"], [null, "not-json"], ["x", "not-json"], [new Date(), "not-json"], [{}, "unknown-schema"],
  ])) {
    assert.throws(() => vs.checkManifest(doc), (e) => e instanceof vs.SuiteError && e.code === code);
  }
});

// -------------------------------------------------------------- discovery

test("host platform names, Node's and Python's", () => {
  assert.equal(vs.hostPlatform("Darwin", "arm64"), "macos-arm64");
  assert.equal(vs.hostPlatform("darwin", "aarch64"), "macos-arm64");
  assert.equal(vs.hostPlatform("Linux", "x86_64"), "linux-x64");
  assert.equal(vs.hostPlatform("Linux", "AMD64"), "linux-x64");
  assert.equal(vs.hostPlatform("linux", "x64"), "linux-x64");
  assert.equal(vs.hostPlatform("Windows", "AMD64"), "windows-x64");
  assert.equal(vs.hostPlatform("win32", "x64"), "windows-x64");
  for (const [s, m] of [["Darwin", "x86_64"], ["darwin", "x64"], ["Linux", "aarch64"], ["linux", "arm64"],
    ["Windows", "ARM64"], ["win32", "arm64"], ["FreeBSD", "amd64"], ["aix", "ppc64"]]) {
    assert.equal(vs.hostPlatform(s, m), null, `${s} ${m}`);
  }
  assert.ok([...vs.PLATFORMS, null].includes(vs.hostPlatform()));
});

test("standard locations follow each platform's convention", () => {
  assert.deepEqual(vs.standardLocations("macos-arm64", { home: "/Users/USER" }),
    ["/Applications/Vibyverse", "/Users/USER/Applications/Vibyverse"]);
  assert.deepEqual(vs.standardLocations("linux-x64", { home: "/home/USER" }),
    ["/opt/vibyverse", "/home/USER/.local/share/vibyverse"]);
  assert.deepEqual(vs.standardLocations("windows-x64", {
    environ: { LOCALAPPDATA: "C:\\Users\\USER\\AppData\\Local", ProgramFiles: "C:\\Program Files" },
  }), ["C:\\Users\\USER\\AppData\\Local\\Programs\\Vibyverse", "C:\\Program Files\\Vibyverse"]);
  // Windows variable names are case-insensitive; UNC roots are absolute; a trailing separator is kept once.
  assert.deepEqual(vs.standardLocations("windows-x64", { environ: { PROGRAMFILES: "\\\\host\\apps" } }),
    ["\\\\host\\apps\\Vibyverse"]);
  assert.deepEqual(vs.standardLocations("windows-x64", { environ: { ProgramFiles: "D:\\" } }), ["D:\\Vibyverse"]);
  // An unset or relative variable gives no location.
  assert.deepEqual(vs.standardLocations("windows-x64", { environ: { LOCALAPPDATA: "AppData", ProgramFiles: "" } }), []);
  assert.deepEqual(vs.standardLocations("linux-x64", { home: "/home/USER", systemRoot: "/sys-root" }),
    ["/sys-root/opt/vibyverse", "/home/USER/.local/share/vibyverse"]);
  assert.deepEqual(vs.standardLocations("linux-x64", { home: "/home/USER/", systemRoot: "/sys-root/" }),
    ["/sys-root/opt/vibyverse", "/home/USER/.local/share/vibyverse"]);
  assert.equal(vs.standardLocations("linux-x64", { environ: { HOME: "/home/user" } })[1],
    "/home/user/.local/share/vibyverse");
  assert.deepEqual(vs.standardLocations("linux-x64", { home: "" }), ["/opt/vibyverse"]);
  assert.throws(() => vs.standardLocations("linux-arm64"), RangeError);
});

/** A program path outside every installation of the test. */
function noProgram() {
  const lone = join(tmp(), "lone", "bin", "python");
  mkdirSync(dirname(lone), { recursive: true });
  writeFileSync(lone, "placeholder\n");
  return lone;
}

/** @param {string} dir @param {string} [platform] @param {import("../vibyverse_suite.cjs").SearchOptions} [options] */
function searchIn(dir, platform = "linux-x64", options = {}) {
  return vs.search({
    environ: {}, program: noProgram(), home: join(dir, "home"), systemRoot: join(dir, "sysroot"), platform, ...options,
  });
}

test("nothing found", () => {
  const dir = tmp();
  const result = searchIn(dir);
  assert.equal(result.suite, null);
  assert.deepEqual(result.attempts.map((a) => a.source), ["standard", "standard"]);
  assert.deepEqual(new Set(result.attempts.map((a) => a.error?.code)), new Set(["not-found"]));
  assert.ok(Object.isFrozen(result) && Object.isFrozen(result.attempts));
  assert.equal(vs.find({ platform: "linux-x64", environ: {}, program: noProgram(), home: join(dir, "home"),
    systemRoot: join(dir, "sysroot") }), null);
});

for (const asDir of [false, true]) {
  test(`the environment variable names the ${asDir ? "directory" : "manifest"}`, () => {
    const dir = tmp();
    const root = install(join(dir, "custom", "Suite"));
    const result = searchIn(dir, "linux-x64", { environ: { [vs.ENV_VAR]: asDir ? root : join(root, vs.MANIFEST_NAME) } });
    assert.equal(result.suite?.source, "environment");
    assert.equal(result.suite?.root, realpathSync(root));
    assert.equal(result.attempts.at(-1)?.error, null);
  });
}

test("an empty environment variable is no candidate", () => {
  const dir = tmp();
  assert.deepEqual(searchIn(dir, "linux-x64", { environ: { [vs.ENV_VAR]: "" } }).attempts.map((a) => a.source),
    ["standard", "standard"]);
});

test("the manifest beside the program", () => {
  const dir = tmp();
  const root = install(join(dir, "Vibyverse"));
  const program = join(root, "runtime", "bin", "python3");
  const suite = searchIn(dir, "linux-x64", { program }).suite;
  assert.deepEqual([suite?.source, suite?.root], ["program", realpathSync(root)]);
  // Deep inside an application bundle.
  const deep = join(root, "Vibe Viewer.app", "Contents", "Resources", "backend", "main");
  mkdirSync(dirname(deep), { recursive: true });
  writeFileSync(deep, "placeholder\n");
  assert.equal(searchIn(dir, "linux-x64", { program: deep }).suite?.root, realpathSync(root));
  // Several programs: the first with a manifest above it; empty ones are skipped.
  assert.equal(searchIn(dir, "linux-x64", { program: ["", noProgram(), program] }).suite?.source, "program");
  // A program that does not exist is looked above too.
  assert.equal(searchIn(dir, "linux-x64", { program: join(root, "runtime", "bin", "gone") }).suite?.source, "program");
  // At most 16 directories up.
  const far = join(root, ...Array.from({ length: 16 }, (_, i) => `d${i}`), "prog");
  mkdirSync(dirname(far), { recursive: true });
  writeFileSync(far, "x");
  assert.equal(searchIn(dir, "linux-x64", { program: far }).suite, null);
  assert.equal(searchIn(dir, "linux-x64", { program: join(root, ...Array.from({ length: 15 }, (_, i) => `d${i}`), "p") })
    .suite?.source, "program");
});

test("a program reached through a link", { skip: !canSymlink }, () => {
  const dir = tmp();
  const root = install(join(dir, "Vibyverse"));
  const bindir = join(dir, "home", ".local", "bin");
  mkdirSync(bindir, { recursive: true });
  symlinkSync(join(root, "runtime", "bin", "vq"), join(bindir, "vq"));
  const suite = searchIn(dir, "linux-x64", { program: join(bindir, "vq") }).suite;
  assert.deepEqual([suite?.source, suite?.root], ["program", realpathSync(root)]);
});

test("the program defaults to the running executable", () => {
  const dir = tmp();
  const root = install(join(dir, "Vibyverse"));
  const saved = process.execPath;
  process.execPath = join(root, "runtime", "bin", "python3");
  try {
    const result = vs.search({ platform: "linux-x64", environ: {}, home: join(dir, "home"),
      systemRoot: join(dir, "sysroot") });
    assert.equal(result.suite?.source, "program");
  } finally {
    process.execPath = saved;
  }
});

for (const [platform, systemDir, userDir] of [
  ["macos-arm64", "Applications/Vibyverse", "Applications/Vibyverse"],
  ["linux-x64", "opt/vibyverse", ".local/share/vibyverse"],
]) {
  test(`standard locations of ${platform}`, () => {
    const dir = tmp();
    const user = install(join(dir, "home", .../** @type {string} */ (userDir).split("/")),
      manifest(platform, "2026.12.2"));
    const result = searchIn(dir, platform);
    assert.deepEqual([result.suite?.source, result.suite?.root], ["standard", realpathSync(user)]);
    // The system location comes first in the order of the specification.
    const system = install(join(dir, "sysroot", .../** @type {string} */ (systemDir).split("/")),
      manifest(platform, "2026.12.1"));
    assert.equal(searchIn(dir, platform).suite?.root, realpathSync(system));
  });
}

test("standard locations of windows-x64", () => {
  const dir = tmp();
  const local = join(dir, "Local");
  const programFiles = join(dir, "Program Files");
  const expected = [join(local, "Programs", "Vibyverse"), join(programFiles, "Vibyverse")];
  if (process.platform === "win32") {
    const env = { LOCALAPPDATA: local, ProgramFiles: programFiles };
    assert.deepEqual(vs.standardLocations("windows-x64", { environ: env }), expected);
    const machine = install(join(programFiles, "Vibyverse"), manifest("windows-x64"));
    assert.equal(searchIn(dir, "windows-x64", { environ: env }).suite?.root, realpathSync(machine));
    const user = install(join(local, "Programs", "Vibyverse"), manifest("windows-x64"));
    assert.equal(searchIn(dir, "windows-x64", { environ: env }).suite?.root, realpathSync(user));
  } else {
    // The same search over the locations as they would be on Windows.
    const user = install(/** @type {string} */ (expected[0]), manifest("windows-x64"));
    const result = searchIn(dir, "windows-x64", { locations: expected });
    assert.deepEqual([result.suite?.source, result.suite?.root], ["standard", realpathSync(user)]);
  }
});

for (const several of [false, true]) {
  test(`a connected installation${several ? " among several" : ""}`, () => {
    const dir = tmp();
    const root = install(join(dir, "mine", "Vibyverse"));
    const result = searchIn(dir, "linux-x64", { connected: several ? [join(dir, "gone"), root] : root });
    assert.deepEqual([result.suite?.source, result.suite?.root], ["connected", realpathSync(root)]);
  });
}

test("the search order, and falling through refused candidates", () => {
  const dir = tmp();
  const envRoot = install(join(dir, "env", "V"), manifest("linux-x64", "2026.1.1"));
  const progRoot = install(join(dir, "prog", "V"), manifest("linux-x64", "2026.1.2"));
  const stdRoot = install(join(dir, "home", ".local", "share", "vibyverse"), manifest("linux-x64", "2026.1.3"));
  const connRoot = install(join(dir, "conn", "V"), manifest("linux-x64", "2026.1.4"));
  const options = { environ: { [vs.ENV_VAR]: envRoot }, program: join(progRoot, "runtime", "bin", "vq"),
    connected: connRoot };
  assert.equal(searchIn(dir, "linux-x64", options).suite?.suiteVersion, "2026.1.1");
  writeFileSync(join(envRoot, vs.MANIFEST_NAME), "{"); // a broken explicit choice
  const result = searchIn(dir, "linux-x64", options);
  assert.equal(result.suite?.suiteVersion, "2026.1.2");
  assert.deepEqual(result.attempts.map((a) => [a.source, a.error?.code ?? null]),
    [["environment", "not-json"], ["program", null]]);
  unlinkSync(join(progRoot, vs.MANIFEST_NAME));
  assert.equal(searchIn(dir, "linux-x64", options).suite?.suiteVersion, "2026.1.3");
  rmSync(stdRoot, { recursive: true });
  assert.equal(searchIn(dir, "linux-x64", options).suite?.suiteVersion, "2026.1.4");
});

test("installations for another platform are passed over", () => {
  const dir = tmp();
  const mac = install(join(dir, "mac"), manifest("macos-arm64"));
  const linux = install(join(dir, "linux"), manifest("linux-x64"));
  const result = searchIn(dir, "linux-x64", { connected: [mac, linux] });
  assert.equal(result.suite?.root, realpathSync(linux));
  assert.ok(result.attempts.some((a) => a.source === "connected" && a.error?.code === "platform-mismatch"));
});

test("an unsupported host finds nothing", () => {
  const dir = tmp();
  const root = install(join(dir, "V"));
  for (const platform of ["unknown", "linux-arm64"]) {
    const result = vs.search({ platform, environ: { [vs.ENV_VAR]: root }, program: noProgram() });
    assert.equal(result.suite, null);
    assert.deepEqual(result.attempts.map((a) => a.error?.code), ["unsupported-host"]);
  }
});

test("a candidate is tried once", () => {
  const dir = tmp();
  const root = install(join(dir, "V"), manifest("macos-arm64"));
  const result = searchIn(dir, "linux-x64", { environ: { [vs.ENV_VAR]: root },
    connected: [root, join(root, vs.MANIFEST_NAME), `${root}/`] });
  assert.deepEqual(result.attempts.filter((a) => a.path.startsWith(root)).map((a) => a.source), ["environment"]);
});

// ------------------------------------------- nothing is required or executed

test("loading requires and runs nothing from the installation", () => {
  const dir = tmp();
  const root = install(join(dir, "V"));
  const marker = join(dir, "ran");
  const payload = `require("node:fs").writeFileSync(${JSON.stringify(marker)}, "x");\n`;
  for (const name of ["index.js", "vibyverse_suite.cjs", "package.json.js", "vibyverse-suite.js"]) {
    writeFileSync(join(root, name), payload);
  }
  mkdirSync(join(root, "node_modules", "x"), { recursive: true });
  writeFileSync(join(root, "node_modules", "x", "index.js"), payload);
  writeFileSync(join(root, "runtime", "bin", "vq"), `#!/bin/sh\ntouch ${JSON.stringify(marker)}\n`);
  chmodSync(join(root, "runtime", "bin", "vq"), 0o755);
  const before = new Set(Object.keys(require.cache));
  vs.search({ platform: "linux-x64", environ: { [vs.ENV_VAR]: root }, program: join(root, "runtime", "bin", "vq") });
  vs.load(root, { platform: "linux-x64" });
  assert.equal(existsSync(marker), false);
  assert.deepEqual(Object.keys(require.cache).filter((k) => !before.has(k)), []);
});

// ------------------------------------------------- conformance and command line

test("the suite conformance cases are judged as each says", () => {
  /** @type {string[]} */
  const lines = [];
  const { total, failed } = runSuite(DEFAULT_SUITE, (line) => void lines.push(line));
  assert.ok(total >= 40, `ran ${total}`);
  assert.equal(failed, 0, lines.filter((l) => !l.startsWith("PASS")).join("\n"));
});

test("the command line reports without running", () => {
  const host = vs.hostPlatform() ?? "linux-x64";
  const root = install(join(tmp(), "V"), manifest(host));
  const run = (/** @type {string[]} */ args) => spawnSync(process.execPath, [MODULE, ...args], { encoding: "utf8" });
  const ok = run([root]);
  if (vs.hostPlatform() === null) {
    assert.equal(ok.status, 1);
    return;
  }
  assert.equal(ok.status, 0, ok.stderr);
  const report = JSON.parse(ok.stdout);
  assert.equal(report.components["vibe-scheduler"].commands.vq, join(realpathSync(root), "runtime", "bin", "vq"));
  assert.equal(report.suite_version, "2026.12.0");
  const missing = run([join(tmp(), "missing")]);
  assert.equal(missing.status, 1);
  assert.equal(JSON.parse(missing.stdout).error, "not-found");
  assert.equal(run(["--bogus"]).status, 2);
  assert.equal(run(["--help"]).status, 0);
});
