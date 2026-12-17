// SPDX-License-Identifier: Apache-2.0
"use strict";
/**
 * vibyverse_suite: find and validate a combined Vibyverse installation.
 *
 * The JavaScript reference reader of the suite manifest `vibyverse-suite.json`,
 * schema `vibyverse.suite/1` (specification: `spec/vibyverse-suite-spec.md` of
 * the QVF repository; JSON Schema: `spec/vibyverse_suite.schema.json`). It is
 * the twin of `python/vibyverse_suite.py`: the same checks in the same order,
 * the same refusal codes and JSON Pointers, the same discovery order. QVF's
 * tests run both over the conformance cases and require the same verdicts.
 *
 * A program of the suite whose code runs in Node (the Electron main process of
 * vibe-viewer and vibe-sketcher) vendors this file unchanged: its copy is
 * byte-identical to the file of the QVF release tag it pins, and its tests
 * check that. It is one CommonJS file that depends only on Node's built-in
 * `fs`, `path` and `os` (Node 20 or later, Electron 28 or later); `require()`
 * loads it, and so does an ES module `import`, named exports included.
 *
 * It only reads: the manifest's bytes and the file system's view of the paths
 * the manifest names. It never requires, imports, executes or writes anything
 * in an installation, validated or not. Starting a validated installation's
 * commands is the calling program's decision.
 *
 * Typical use:
 *
 *     const suiteReader = require("./vendor/vibyverse_suite.cjs");
 *
 *     const suite = suiteReader.find({ connected: settings.get("suite") });
 *     if (suite !== null) {
 *       const vq = suite.command("vq");          // absolute path, validated to exist
 *     }
 *
 *     // Why nothing was found (for a diagnostics view):
 *     for (const attempt of suiteReader.search().attempts) {
 *       console.log(attempt.source, attempt.path, attempt.error && attempt.error.code);
 *     }
 *
 *     // A path the user chose ("connect to this installation"):
 *     try {
 *       const chosen = suiteReader.load(chosenPath);
 *     } catch (error) {
 *       if (!(error instanceof suiteReader.SuiteError)) throw error;
 *       show(error.code, error.message);
 *     }
 *
 * `node vibyverse_suite.cjs [PATH] [--connected DIR]...` prints the
 * installation it finds (or the one at PATH) as JSON, as the Python module's
 * command line does; it never runs anything it finds.
 */

const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

/** The schema identifier this module reads. */
const SCHEMA = "vibyverse.suite/1";
/** Its major version: a manifest of any other major version is refused. */
const SCHEMA_MAJOR = 1;
/** The manifest's file name, at the root of an installation. */
const MANIFEST_NAME = "vibyverse-suite.json";
/** The environment variable naming a manifest (or its directory). */
const ENV_VAR = "VIBYVERSE_SUITE";
/** The platform names of `vibyverse.suite/1`. */
const PLATFORMS = Object.freeze(["macos-arm64", "linux-x64", "windows-x64"]);
/** The components every combined installation holds. */
const REQUIRED_COMPONENTS = Object.freeze(["vibe-qc", "vibe-scheduler", "vibe-viewer", "vibe-sketcher"]);
/** Where a candidate came from, in the order `search` looks. */
const SOURCES = Object.freeze(["environment", "program", "standard", "connected"]);
/** The refusal codes of `SuiteError`, in the order a reader checks. */
const ERROR_CODES = Object.freeze([
  "not-found", //          no manifest file at the path
  "unreadable", //         not a regular file, too large, not UTF-8, I/O error
  "not-json", //           not RFC 8259 JSON: syntax, duplicate member, NaN, nesting, not an object
  "unknown-schema", //     `schema` absent or not a vibyverse.suite identifier
  "unsupported-major", //  vibyverse.suite/N with N other than 1
  "invalid", //            a member missing, of the wrong type or form, or unknown
  "missing-component", //  one of REQUIRED_COMPONENTS absent
  "absolute-path", //      a path that is absolute (POSIX, drive letter or UNC)
  "escapes-root", //       a path with a `..` segment, or one resolving outside the root
  "unsupported-host", //   this computer is none of PLATFORMS
  "platform-mismatch", //  the manifest's platform is not this computer's
  "missing-path", //       a named path does not exist
  "wrong-kind", //         a path that must be a file is not one
]);
/** Largest manifest read, in bytes. */
const MAX_MANIFEST_BYTES = 1 << 20;
/** Deepest nesting of arrays and objects read; a valid manifest needs four. */
const MAX_DEPTH = 64;

const SCHEMA_ID = /^vibyverse\.suite\/(0|[1-9][0-9]*)$/;
const SUITE_VERSION = /^[0-9]{4}\.(0?[1-9]|1[0-2])\.(0|[1-9][0-9]*)$/;
const VERSION = /^[0-9][0-9A-Za-z.+!-]{0,63}$/;
const COMPONENT_NAME = /^[a-z][a-z0-9]*(-[a-z0-9]+)*$/;
const COMMAND_NAME = /^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$/;
const DRIVE = /^[A-Za-z]:/;
const WINDOWS_ABSOLUTE = /^(?:[A-Za-z]:[\\/]|\\\\)/;
const CONTROL = /[\x00-\x1f\x7f]/;
const MAX_PATH = 1024;
const MAX_ANCESTORS = 16;

/**
 * A manifest or installation that is refused.
 *
 * `code` is one of `ERROR_CODES`; `pointer` the JSON Pointer of the offending
 * member (`""` for the whole document); `path` the manifest's path when known.
 */
class SuiteError extends Error {
  /**
   * @param {string} code
   * @param {string} message
   * @param {{ pointer?: string, path?: string | null }} [options]
   */
  constructor(code, message, options = {}) {
    super(message);
    this.name = "SuiteError";
    /** @type {string} */
    this.code = code;
    /** @type {string} */
    this.pointer = options.pointer ?? "";
    /** @type {string | null} */
    this.path = options.path ?? null;
  }
}

/**
 * @typedef {object} Component
 * One program of the installation; every path is absolute and validated.
 * @property {string} name
 * @property {string} version
 * @property {Readonly<Record<string, string>>} commands command name -> absolute path of the command file
 * @property {string | null} app absolute path of the application bundle or file, or null
 */

/**
 * @typedef {object} Attempt
 * One candidate `search` looked at, and why it was refused (null for the one it returned).
 * @property {string} source one of SOURCES
 * @property {string} path the candidate as it was given
 * @property {SuiteError | null} error
 */

/**
 * @typedef {object} SearchResult
 * @property {Suite | null} suite
 * @property {readonly Attempt[]} attempts
 */

/**
 * @typedef {object} SearchOptions
 * @property {string | Iterable<string> | null} [connected] installation(s) the user connected before (step 4)
 * @property {string | Iterable<string> | null} [program] the running program's path(s) (step 2); default process.execPath
 * @property {Record<string, string | undefined> | null} [environ] where VIBYVERSE_SUITE, LOCALAPPDATA, ProgramFiles and HOME are read; default process.env
 * @property {string | null} [platform] the computer's platform name; default hostPlatform()
 * @property {string | null} [home] root of the per-user macOS and Linux locations; default the user's home
 * @property {string | null} [systemRoot] put in front of the absolute macOS and Linux locations; default "/"
 * @property {Iterable<string> | null} [locations] replaces the standard locations (step 3)
 */

/**
 * A validated installation. Paths are absolute: the installation root joined
 * with the manifest's relative paths, after each was checked to exist inside
 * the root. Instances are frozen.
 */
class Suite {
  /**
   * @param {{ manifest: string, root: string, schema: string, suiteVersion: string,
   *   platform: string, python: string, pythonVersion: string,
   *   components: Readonly<Record<string, Component>>, schedulerConfig: string | null,
   *   source: string }} fields
   */
  constructor(fields) {
    /** @type {string} the manifest's absolute path */
    this.manifest = fields.manifest;
    /** @type {string} the installation root, with symbolic links followed */
    this.root = fields.root;
    /** @type {string} */
    this.schema = fields.schema;
    /** @type {string} */
    this.suiteVersion = fields.suiteVersion;
    /** @type {string} */
    this.platform = fields.platform;
    /** @type {string} absolute path of the shared runtime's Python interpreter */
    this.python = fields.python;
    /** @type {string} */
    this.pythonVersion = fields.pythonVersion;
    /** @type {Readonly<Record<string, Component>>} */
    this.components = fields.components;
    /** @type {string | null} */
    this.schedulerConfig = fields.schedulerConfig;
    /** @type {string} where it was found: one of SOURCES, or "explicit" for load() */
    this.source = fields.source;
    Object.freeze(this);
  }

  /**
   * The absolute path of command `name` of any component, or null.
   * @param {string} name
   * @returns {string | null}
   */
  command(name) {
    for (const component of Object.values(this.components)) {
      if (Object.prototype.hasOwnProperty.call(component.commands, name)) {
        return /** @type {string} */ (component.commands[name]);
      }
    }
    return null;
  }

  /**
   * Component name -> version.
   * @returns {Readonly<Record<string, string>>}
   */
  versions() {
    /** @type {Record<string, string>} */
    const out = Object.create(null);
    for (const [name, component] of Object.entries(this.components)) out[name] = component.version;
    return Object.freeze(out);
  }
}

// --------------------------------------------------------------------------
// Platform and standard locations

/**
 * This computer's `vibyverse.suite/1` platform name, or null when it is none
 * of PLATFORMS. `system` and `machine` default to `process.platform` and
 * `process.arch`; Python's `platform.system()` and `platform.machine()`
 * names are understood too (`Darwin`, `Linux`, `Windows`; `arm64`,
 * `aarch64`, `x86_64`, `AMD64`), as are Node's (`darwin`, `linux`, `win32`;
 * `arm64`, `x64`).
 * @param {string | null} [system]
 * @param {string | null} [machine]
 * @returns {string | null}
 */
function hostPlatform(system, machine) {
  const s = (system ?? process.platform).toLowerCase();
  const m = (machine ?? process.arch).toLowerCase();
  const x64 = m === "x86_64" || m === "amd64" || m === "x64";
  if (s === "darwin" && (m === "arm64" || m === "aarch64")) return "macos-arm64";
  if (s === "linux" && x64) return "linux-x64";
  if ((s === "windows" || s === "win32") && x64) return "windows-x64";
  return null;
}

/**
 * The standard installation directories of `platform`, in search order.
 *
 * - macos-arm64: `/Applications/Vibyverse`, `~/Applications/Vibyverse`
 * - linux-x64: `/opt/vibyverse`, `~/.local/share/vibyverse`
 * - windows-x64: `%LOCALAPPDATA%\Programs\Vibyverse`, `%ProgramFiles%\Vibyverse`
 *
 * The strings follow the platform's own path conventions whatever the
 * computer running this, and equal those of the Python reader. `home`
 * defaults to the user's home directory, `environ` to `process.env`;
 * `systemRoot` (default `/`) is put in front of the absolute POSIX
 * locations, so tests can place them in a temporary directory. A Windows
 * variable that is unset or not absolute gives no location.
 * @param {string} platform
 * @param {{ home?: string | null, environ?: Record<string, string | undefined> | null,
 *   systemRoot?: string | null }} [options]
 * @returns {string[]}
 */
function standardLocations(platform, options = {}) {
  if (!PLATFORMS.includes(platform)) {
    throw new RangeError(`unknown platform ${JSON.stringify(platform)}; expected one of ${PLATFORMS.join(", ")}`);
  }
  const env = options.environ ?? process.env;
  if (platform === "windows-x64") {
    /** @type {string[]} */
    const out = [];
    for (const [name, tail] of /** @type {const} */ ([["LOCALAPPDATA", ["Programs", "Vibyverse"]],
      ["ProgramFiles", ["Vibyverse"]]])) {
      const base = envGet(env, name);
      if (base && WINDOWS_ABSOLUTE.test(base)) out.push(joinWith(base, tail, "\\", /[\\/]$/));
    }
    return out;
  }
  const root = options.systemRoot ?? "/";
  const user = options.home != null ? String(options.home) : homeOf(env);
  const [systemDir, userDir] = platform === "macos-arm64"
    ? [["Applications", "Vibyverse"], ["Applications", "Vibyverse"]]
    : [["opt", "vibyverse"], [".local", "share", "vibyverse"]];
  const out = [joinWith(String(root), systemDir, "/", /\/$/)];
  if (user) out.push(joinWith(user, userDir, "/", /\/$/));
  return out;
}

/**
 * Join as Python's posixpath.join and ntpath.join do for relative parts:
 * no normalisation, a separator only where the base does not end in one.
 * @param {string} base
 * @param {readonly string[]} parts
 * @param {string} sep
 * @param {RegExp} endsWithSep
 */
function joinWith(base, parts, sep, endsWithSep) {
  let out = base;
  for (const part of parts) out = out === "" || endsWithSep.test(out) ? out + part : out + sep + part;
  return out;
}

/**
 * An environment variable; Windows variable names are case-insensitive.
 * @param {Record<string, string | undefined>} env
 * @param {string} name
 * @returns {string | undefined}
 */
function envGet(env, name) {
  if (name in env) return env[name];
  const lowered = name.toLowerCase();
  for (const key of Object.keys(env)) {
    if (key.toLowerCase() === lowered) return env[key];
  }
  return undefined;
}

/**
 * @param {Record<string, string | undefined>} env
 * @returns {string | null}
 */
function homeOf(env) {
  const value = env.HOME;
  if (value) return value;
  try {
    return os.homedir() || null;
  } catch {
    return null;
  }
}

// --------------------------------------------------------------------------
// Manifest document checks (no file system)

// The reader parses JSON objects into Maps, which keep the document's member
// order (a plain object moves integer-like keys first); checkManifest also
// accepts plain objects, such as those of JSON.parse.

/**
 * @param {unknown} value
 * @returns {value is Map<string, unknown> | Record<string, unknown>}
 */
function isObject(value) {
  if (value instanceof Map) return true;
  if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

/** @param {Map<string, unknown> | Record<string, unknown>} obj */
function keysOf(obj) {
  return obj instanceof Map ? [...obj.keys()] : Object.keys(obj);
}

/** @param {Map<string, unknown> | Record<string, unknown>} obj @param {string} key */
function has(obj, key) {
  return obj instanceof Map ? obj.has(key) : Object.prototype.hasOwnProperty.call(obj, key);
}

/** @param {Map<string, unknown> | Record<string, unknown>} obj @param {string} key */
function get(obj, key) {
  return obj instanceof Map ? obj.get(key) : has(obj, key) ? obj[key] : undefined;
}

/** A JSON Pointer token. @param {string} token */
function esc(token) {
  return token.replace(/~/g, "~0").replace(/\//g, "~1");
}

/** A value as Python's repr() would show it in a message. @param {unknown} value */
function show(value) {
  if (value === undefined) return "nothing";
  if (value instanceof Map) return "{...}";
  try {
    return JSON.stringify(value) ?? String(value);
  } catch {
    return String(value);
  }
}

/** Number of Unicode code points (a lone surrogate counts as one). @param {string} text */
function codePoints(text) {
  let n = 0;
  for (const _ of text) n++;
  return n;
}

/** Order strings by code point, as Python's sorted() does. @param {string} a @param {string} b */
function byCodePoint(a, b) {
  const x = [...a];
  const y = [...b];
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = /** @type {number} */ (x[i]?.codePointAt(0)) - /** @type {number} */ (y[i]?.codePointAt(0));
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

/**
 * Check a parsed manifest against `vibyverse.suite/1` without touching the
 * file system: the schema identifier, every member's type and form, the
 * required components and the relative-path rules. Throws `SuiteError`;
 * returns undefined when the document is well formed.
 *
 * This is the same contract as `spec/vibyverse_suite.schema.json`, with a
 * refusal code for each kind of defect. `document` is a value of
 * `JSON.parse` (plain objects) or of this module's parser (Maps, which keep
 * the member order of the text).
 * @param {unknown} document
 * @returns {void}
 */
function checkManifest(document) {
  if (!isObject(document)) throw new SuiteError("not-json", "the manifest is not a JSON object");
  const schema = get(document, "schema");
  if (typeof schema !== "string") {
    throw new SuiteError("unknown-schema", "the manifest has no `schema` string", { pointer: "/schema" });
  }
  const match = SCHEMA_ID.exec(schema);
  if (match === null) {
    throw new SuiteError("unknown-schema", `\`schema\` is ${show(schema)}, not a vibyverse.suite identifier`,
      { pointer: "/schema" });
  }
  if (match[1] !== String(SCHEMA_MAJOR)) {
    throw new SuiteError("unsupported-major", `\`schema\` is ${show(schema)}; this reader understands ${show(SCHEMA)}`,
      { pointer: "/schema" });
  }
  members(document, "", ["schema", "suite_version", "platform", "runtime", "components"], ["scheduler"]);
  string(document, "suite_version", "", SUITE_VERSION, "a calendar version YEAR.MONTH.N, such as 2026.12.0");
  const platform = get(document, "platform");
  if (typeof platform !== "string" || !PLATFORMS.includes(platform)) {
    throw new SuiteError("invalid", `\`platform\` is ${show(platform)}; expected one of ${PLATFORMS.join(", ")}`,
      { pointer: "/platform" });
  }
  const runtime = object(document, "runtime", "");
  members(runtime, "/runtime", ["python", "version"]);
  pathMember(runtime, "python", "/runtime");
  string(runtime, "version", "/runtime", VERSION, "a version such as 3.14.8");
  const components = object(document, "components", "");
  for (const name of keysOf(components)) {
    if (!COMPONENT_NAME.test(name)) {
      throw new SuiteError("invalid", `component name ${show(name)} is not lower-case words joined by hyphens`,
        { pointer: `/components/${esc(name)}` });
    }
  }
  const missing = REQUIRED_COMPONENTS.filter((n) => !has(components, n));
  if (missing.length > 0) {
    throw new SuiteError("missing-component", `the manifest lacks the component(s) ${missing.join(", ")}`,
      { pointer: "/components" });
  }
  for (const name of keysOf(components)) {
    const where = `/components/${esc(name)}`;
    const component = object(components, name, "/components");
    members(component, where, ["version"], ["commands", "app"]);
    string(component, "version", where, VERSION, "a version such as 0.19.10");
    if (!has(component, "commands") && !has(component, "app")) {
      throw new SuiteError("invalid", `component ${show(name)} names neither \`commands\` nor \`app\``,
        { pointer: where });
    }
    if (has(component, "commands")) {
      const commands = object(component, "commands", where);
      if (keysOf(commands).length === 0) {
        throw new SuiteError("invalid", `\`commands\` of ${show(name)} is empty`, { pointer: `${where}/commands` });
      }
      for (const command of keysOf(commands)) {
        if (!COMMAND_NAME.test(command)) {
          throw new SuiteError("invalid", `command name ${show(command)} is not a plain file name`,
            { pointer: `${where}/commands/${esc(command)}` });
        }
        pathMember(commands, command, `${where}/commands`);
      }
    }
    if (has(component, "app")) pathMember(component, "app", where);
  }
  if (has(document, "scheduler")) {
    const scheduler = object(document, "scheduler", "");
    members(scheduler, "/scheduler", ["config"]);
    pathMember(scheduler, "config", "/scheduler");
  }
}

/**
 * @param {Map<string, unknown> | Record<string, unknown>} obj
 * @param {string} where
 * @param {readonly string[]} required
 * @param {readonly string[]} [optional]
 */
function members(obj, where, required, optional = []) {
  for (const name of required) {
    if (!has(obj, name)) throw new SuiteError("invalid", `\`${name}\` is required`, { pointer: `${where}/${name}` });
  }
  const unknown = keysOf(obj).filter((k) => !required.includes(k) && !optional.includes(k)).sort(byCodePoint);
  if (unknown.length > 0) {
    throw new SuiteError("invalid",
      `unknown member(s) ${unknown.map(show).join(", ")} in ${where || "the manifest"}`,
      { pointer: `${where}/${esc(/** @type {string} */ (unknown[0]))}` });
  }
}

/**
 * @param {Map<string, unknown> | Record<string, unknown>} obj
 * @param {string} name
 * @param {string} where
 * @returns {Map<string, unknown> | Record<string, unknown>}
 */
function object(obj, name, where) {
  const value = get(obj, name);
  if (!isObject(value)) {
    throw new SuiteError("invalid", `\`${name}\` must be an object`, { pointer: `${where}/${esc(name)}` });
  }
  return value;
}

/**
 * @param {Map<string, unknown> | Record<string, unknown>} obj
 * @param {string} name
 * @param {string} where
 * @param {RegExp} pattern
 * @param {string} form
 */
function string(obj, name, where, pattern, form) {
  const value = get(obj, name);
  if (typeof value !== "string" || !pattern.test(value)) {
    throw new SuiteError("invalid", `\`${name}\` is ${show(value)}; expected ${form}`,
      { pointer: `${where}/${esc(name)}` });
  }
  return value;
}

/**
 * @param {Map<string, unknown> | Record<string, unknown>} obj
 * @param {string} name
 * @param {string} where
 * @returns {string}
 */
function pathMember(obj, name, where) {
  const pointer = `${where}/${esc(name)}`;
  const value = get(obj, name);
  if (typeof value !== "string" || value === "") {
    throw new SuiteError("invalid", `${pointer} must be a non-empty path string`, { pointer });
  }
  if (value.startsWith("/") || value.startsWith("\\") || DRIVE.test(value)) {
    throw new SuiteError("absolute-path",
      `${pointer} is the absolute path ${show(value)}; paths are relative to the manifest`, { pointer });
  }
  if (codePoints(value) > MAX_PATH) {
    throw new SuiteError("invalid", `${pointer} is longer than ${MAX_PATH} characters`, { pointer });
  }
  if (value.includes("\\") || value.includes(":") || CONTROL.test(value)) {
    throw new SuiteError("invalid",
      `${pointer} is ${show(value)}: paths use \`/\` and contain no backslash, colon or control character`,
      { pointer });
  }
  const segments = value.split("/");
  if (segments.includes("..")) {
    throw new SuiteError("escapes-root", `${pointer} is ${show(value)}, which leaves the installation root`,
      { pointer });
  }
  if (segments.some((s) => s === "" || s === ".")) {
    throw new SuiteError("invalid", `${pointer} is ${show(value)}: no empty or \`.\` segments`, { pointer });
  }
  return value;
}

// --------------------------------------------------------------------------
// Strict JSON (RFC 8259): duplicate members, NaN and Infinity, and nesting
// deeper than MAX_DEPTH are errors. Objects become Maps.

class JsonText {
  /** @param {string} text */
  constructor(text) {
    this.text = text;
    this.at = 0;
  }

  /** @param {string} message @returns {never} */
  fail(message) {
    throw new SyntaxError(`${message} at character ${this.at}`);
  }

  skip() {
    const t = this.text;
    while (this.at < t.length) {
      const c = t.charCodeAt(this.at);
      if (c !== 0x20 && c !== 0x09 && c !== 0x0a && c !== 0x0d) break;
      this.at++;
    }
  }

  /** @returns {unknown} */
  document() {
    this.skip();
    const value = this.value(0);
    this.skip();
    if (this.at !== this.text.length) this.fail("extra data");
    return value;
  }

  /** @param {number} depth containers already open @returns {unknown} */
  value(depth) {
    const t = this.text;
    const c = t[this.at];
    if (c === "{" || c === "[") {
      if (depth + 1 > MAX_DEPTH) this.fail(`nested more deeply than ${MAX_DEPTH} levels`);
      return c === "{" ? this.object(depth + 1) : this.array(depth + 1);
    }
    if (c === '"') return this.string();
    for (const [word, value] of /** @type {const} */ ([["true", true], ["false", false], ["null", null]])) {
      if (t.startsWith(word, this.at)) {
        this.at += word.length;
        return value;
      }
    }
    NUMBER.lastIndex = this.at;
    const m = NUMBER.exec(t);
    if (m === null) this.fail("expecting a value");
    this.at += m[0].length;
    return Number(m[0]);
  }

  /** @param {number} depth @returns {Map<string, unknown>} */
  object(depth) {
    /** @type {Map<string, unknown>} */
    const out = new Map();
    this.at++;
    this.skip();
    if (this.text[this.at] === "}") {
      this.at++;
      return out;
    }
    for (;;) {
      if (this.text[this.at] !== '"') this.fail("expecting a member name in double quotes");
      const key = this.string();
      if (out.has(key)) this.fail(`duplicate member ${JSON.stringify(key)}`);
      this.skip();
      if (this.text[this.at] !== ":") this.fail("expecting ':'");
      this.at++;
      this.skip();
      out.set(key, this.value(depth));
      this.skip();
      const c = this.text[this.at];
      this.at++;
      if (c === "}") return out;
      if (c !== ",") {
        this.at--;
        this.fail("expecting ',' or '}'");
      }
      this.skip();
    }
  }

  /** @param {number} depth @returns {unknown[]} */
  array(depth) {
    /** @type {unknown[]} */
    const out = [];
    this.at++;
    this.skip();
    if (this.text[this.at] === "]") {
      this.at++;
      return out;
    }
    for (;;) {
      out.push(this.value(depth));
      this.skip();
      const c = this.text[this.at];
      this.at++;
      if (c === "]") return out;
      if (c !== ",") {
        this.at--;
        this.fail("expecting ',' or ']'");
      }
      this.skip();
    }
  }

  /** @returns {string} */
  string() {
    const t = this.text;
    let out = "";
    let start = ++this.at;
    for (;;) {
      if (this.at >= t.length) this.fail("unterminated string");
      const c = t.charCodeAt(this.at);
      if (c === 0x22) {
        out += t.slice(start, this.at);
        this.at++;
        return out;
      }
      if (c < 0x20) this.fail("control character in a string");
      if (c !== 0x5c) {
        this.at++;
        continue;
      }
      out += t.slice(start, this.at);
      const e = t[this.at + 1];
      if (e === "u") {
        const hex = t.slice(this.at + 2, this.at + 6);
        if (!/^[0-9A-Fa-f]{4}$/.test(hex)) this.fail("invalid \\u escape");
        out += String.fromCharCode(parseInt(hex, 16));
        this.at += 6;
      } else {
        const simple = e === undefined ? undefined : ESCAPES[e];
        if (simple === undefined) this.fail("invalid escape");
        out += simple;
        this.at += 2;
      }
      start = this.at;
    }
  }
}

const NUMBER = /-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?/y;
/** @type {Readonly<Record<string, string>>} */
const ESCAPES = Object.freeze({ '"': '"', "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t" });

// --------------------------------------------------------------------------
// Reading and validating an installation

const realpath = process.platform === "win32" ? fs.realpathSync.native : fs.realpathSync;

/** @param {string} p */
function normcase(p) {
  return process.platform === "win32" ? p.toLowerCase() : p;
}

/** @param {string} p */
function isFile(p) {
  try {
    return fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

/** @param {string} p */
function isDirectory(p) {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}

/**
 * A manifest path, or a directory holding `vibyverse-suite.json`.
 * @param {string} target
 */
function manifestPath(target) {
  let p = path.resolve(String(target));
  if (path.basename(p) !== MANIFEST_NAME || isDirectory(p)) p = path.join(p, MANIFEST_NAME);
  return p;
}

/**
 * @param {string} manifest
 * @returns {unknown}
 */
function readManifest(manifest) {
  const where = manifest;
  try {
    fs.lstatSync(manifest);
  } catch {
    throw new SuiteError("not-found", `no ${MANIFEST_NAME} at ${where}`, { path: where });
  }
  if (!isFile(manifest)) throw new SuiteError("unreadable", `${where} is not a regular file`, { path: where });
  const data = new Uint8Array(MAX_MANIFEST_BYTES + 1);
  let size = 0;
  /** @type {number | undefined} */
  let fd;
  try {
    fd = fs.openSync(manifest, "r");
    for (;;) {
      const n = fs.readSync(fd, data, size, data.length - size, null);
      if (n === 0) break;
      size += n;
      if (size === data.length) break;
    }
  } catch (error) {
    throw new SuiteError("unreadable", `${where}: ${error instanceof Error ? error.message : String(error)}`,
      { path: where });
  } finally {
    if (fd !== undefined) {
      try {
        fs.closeSync(fd);
      } catch {
        // nothing to do: the bytes are read
      }
    }
  }
  if (size > MAX_MANIFEST_BYTES) {
    throw new SuiteError("unreadable", `${where} is larger than ${MAX_MANIFEST_BYTES} bytes`, { path: where });
  }
  let text;
  try {
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(data.subarray(0, size));
  } catch {
    throw new SuiteError("unreadable", `${where} is not UTF-8`, { path: where });
  }
  try {
    return new JsonText(text).document();
  } catch (error) {
    throw new SuiteError("not-json", `${where} is not valid JSON: ${error instanceof Error ? error.message : error}`,
      { path: where });
  }
}

/**
 * @param {string} p
 * @param {string} root
 */
function inside(p, root) {
  const a = normcase(p);
  const r = normcase(root);
  if (a === r) return true;
  return a.startsWith(r.endsWith(path.sep) ? r : r + path.sep);
}

/**
 * @param {string} root
 * @param {string} relative
 * @param {string} pointer
 * @param {boolean} file
 * @param {string} where
 */
function resolveIn(root, relative, pointer, file, where) {
  const joined = path.join(root, ...relative.split("/"));
  let real;
  try {
    real = realpath(joined);
  } catch (error) {
    const code = /** @type {{ code?: string }} */ (error).code;
    const why = code === "ENOENT" ? "does not exist"
      : `cannot be resolved: ${error instanceof Error ? error.message : String(error)}`;
    throw new SuiteError("missing-path", `${pointer} (${show(relative)}) ${why}`, { pointer, path: where });
  }
  if (!inside(real, root)) {
    throw new SuiteError("escapes-root",
      `${pointer} (${show(relative)}) resolves to ${real}, outside the installation root`, { pointer, path: where });
  }
  if (file && !isFile(real)) {
    throw new SuiteError("wrong-kind", `${pointer} (${show(relative)}) is not a file`, { pointer, path: where });
  }
  return joined;
}

/**
 * Read and validate the installation at `target` (its manifest, or the
 * directory holding `vibyverse-suite.json`). Throws `SuiteError`.
 *
 * `platform` is the computer's platform name (default `hostPlatform()`); a
 * manifest for another platform is refused. Checks, in order: the file, JSON,
 * the schema identifier, the document (`checkManifest`), the platform, then
 * every path: it must exist, resolve (following symbolic links) inside the
 * installation root, and be a file, except an `app`, which may be a file or a
 * directory.
 * @param {string} target
 * @param {{ platform?: string | null, source?: string }} [options]
 * @returns {Suite}
 */
function load(target, options = {}) {
  if (typeof target !== "string") throw new TypeError("the installation path must be a string");
  const manifest = manifestPath(target);
  const where = manifest;
  const document = readManifest(manifest);
  try {
    checkManifest(document);
  } catch (error) {
    if (error instanceof SuiteError) error.path = where;
    throw error;
  }
  const doc = /** @type {Map<string, unknown>} */ (document);
  const host = options.platform ?? hostPlatform();
  if (host === null || !PLATFORMS.includes(host)) {
    throw new SuiteError("unsupported-host",
      `this computer (${host || "unknown"}) is none of the suite platforms ${PLATFORMS.join(", ")}`, { path: where });
  }
  if (doc.get("platform") !== host) {
    throw new SuiteError("platform-mismatch", `the installation is for ${doc.get("platform")}, this computer is ${host}`,
      { pointer: "/platform", path: where });
  }
  let root;
  try {
    root = path.dirname(realpath(manifest));
  } catch {
    throw new SuiteError("not-found", `no ${MANIFEST_NAME} at ${where}`, { path: where });
  }

  /** @param {unknown} relative @param {string} pointer @param {boolean} [file] */
  const resolve = (relative, pointer, file = true) =>
    resolveIn(/** @type {string} */ (root), /** @type {string} */ (relative), pointer, file, where);

  const runtime = /** @type {Map<string, unknown>} */ (doc.get("runtime"));
  const python = resolve(runtime.get("python"), "/runtime/python");
  /** @type {Record<string, Component>} */
  const components = Object.create(null);
  for (const [name, value] of /** @type {Map<string, Map<string, unknown>>} */ (doc.get("components"))) {
    const base = `/components/${esc(name)}`;
    /** @type {Record<string, string>} */
    const commands = Object.create(null);
    const listed = /** @type {Map<string, unknown> | undefined} */ (value.get("commands"));
    for (const [command, rel] of listed ?? []) commands[command] = resolve(rel, `${base}/commands/${esc(command)}`);
    const app = value.has("app") ? resolve(value.get("app"), `${base}/app`, false) : null;
    components[name] = Object.freeze({
      name, version: /** @type {string} */ (value.get("version")), commands: Object.freeze(commands), app,
    });
  }
  const scheduler = /** @type {Map<string, unknown> | undefined} */ (doc.get("scheduler"));
  const schedulerConfig = scheduler === undefined ? null : resolve(scheduler.get("config"), "/scheduler/config");
  return new Suite({
    manifest: path.join(root, MANIFEST_NAME), root, schema: /** @type {string} */ (doc.get("schema")),
    suiteVersion: /** @type {string} */ (doc.get("suite_version")), platform: host, python,
    pythonVersion: /** @type {string} */ (runtime.get("version")), components: Object.freeze(components),
    schedulerConfig, source: options.source ?? "explicit",
  });
}

// --------------------------------------------------------------------------
// Discovery

/**
 * @param {string | Iterable<string> | null | undefined} value
 * @returns {string[]}
 */
function asList(value) {
  if (value === null || value === undefined) return [];
  if (typeof value === "string") return [value];
  return [...value].map(String);
}

/**
 * `p` with symbolic links followed as far as it exists (the rest as given).
 * @param {string} p an absolute path
 */
function realpathLoose(p) {
  /** @type {string[]} */
  const tail = [];
  let head = p;
  for (;;) {
    try {
      return path.join(realpath(head), ...tail.reverse());
    } catch {
      const parent = path.dirname(head);
      if (parent === head) return p;
      tail.push(path.basename(head));
      head = parent;
    }
  }
}

/**
 * The nearest `vibyverse-suite.json` in an ancestor directory of `program`
 * (as given, then with symbolic links followed).
 * @param {string} program
 * @returns {string | null}
 */
function beside(program) {
  const starts = [path.resolve(program)];
  const real = realpathLoose(/** @type {string} */ (starts[0]));
  if (real !== starts[0]) starts.push(real);
  for (const start of starts) {
    let directory = path.dirname(start);
    for (let i = 0; i < MAX_ANCESTORS; i++) {
      const candidate = path.join(directory, MANIFEST_NAME);
      if (isFile(candidate)) return candidate;
      const parent = path.dirname(directory);
      if (parent === directory) break;
      directory = parent;
    }
  }
  return null;
}

/**
 * Look for a valid installation and report every candidate tried.
 *
 * The order is that of the specification; the first valid one wins:
 *
 * 1. `environ[VIBYVERSE_SUITE]`: a manifest path (or its directory);
 * 2. the manifest beside the running program: the nearest
 *    `vibyverse-suite.json` in an ancestor directory of each `program` path
 *    (default `process.execPath`, the Electron or Node executable);
 * 3. the platform's standard locations (`standardLocations` with `home`,
 *    `environ` and `systemRoot`; `locations` replaces them);
 * 4. `connected`: the installation(s) the user connected before, as the
 *    calling program stored them.
 *
 * `environ` defaults to `process.env`, `platform` to `hostPlatform()`. A
 * candidate that is refused is recorded in `attempts` with its `SuiteError`
 * and the search goes on. Nothing in a candidate is required or executed.
 * @param {SearchOptions} [options]
 * @returns {SearchResult}
 */
function search(options = {}) {
  const env = options.environ ?? process.env;
  const host = options.platform ?? hostPlatform();
  /** @type {[string, string][]} */
  const candidates = [];
  const explicit = env[ENV_VAR];
  if (explicit) candidates.push(["environment", explicit]);
  const programs = options.program != null ? asList(options.program) : [process.execPath];
  for (const program of programs) {
    if (!program) continue;
    const found = beside(program);
    if (found) candidates.push(["program", found]);
  }
  if (options.locations != null) {
    for (const p of options.locations) candidates.push(["standard", String(p)]);
  } else if (host !== null && PLATFORMS.includes(host)) {
    for (const p of standardLocations(host, { home: options.home, environ: env, systemRoot: options.systemRoot })) {
      candidates.push(["standard", p]);
    }
  }
  for (const p of asList(options.connected)) candidates.push(["connected", p]);

  /** @type {Attempt[]} */
  const attempts = [];
  const seen = new Set();
  for (const [source, candidate] of candidates) {
    const key = normcase(manifestPath(candidate));
    if (seen.has(key)) continue;
    seen.add(key);
    let suite;
    try {
      suite = load(candidate, { platform: host ?? "unknown", source });
    } catch (error) {
      if (!(error instanceof SuiteError)) throw error;
      attempts.push(Object.freeze({ source, path: candidate, error }));
      continue;
    }
    attempts.push(Object.freeze({ source, path: candidate, error: null }));
    return Object.freeze({ suite, attempts: Object.freeze(attempts) });
  }
  return Object.freeze({ suite: null, attempts: Object.freeze(attempts) });
}

/**
 * The first valid installation `search` finds, or null.
 * @param {SearchOptions} [options]
 * @returns {Suite | null}
 */
function find(options = {}) {
  return search(options).suite;
}

// --------------------------------------------------------------------------
// Command line: `node vibyverse_suite.cjs [PATH]` reports, never runs.

/**
 * The installation as JSON, in the form the Python module's command line prints.
 * @param {Suite} suite
 */
function asJson(suite) {
  /** @type {Record<string, unknown>} */
  const components = {};
  for (const [name, c] of Object.entries(suite.components)) {
    components[name] = { version: c.version, commands: { ...c.commands }, ...(c.app !== null ? { app: c.app } : {}) };
  }
  return {
    manifest: suite.manifest, root: suite.root, source: suite.source, schema: suite.schema,
    suite_version: suite.suiteVersion, platform: suite.platform,
    runtime: { python: suite.python, version: suite.pythonVersion }, components,
    ...(suite.schedulerConfig !== null ? { scheduler: { config: suite.schedulerConfig } } : {}),
  };
}

/**
 * @param {string[]} argv
 * @param {(line: string) => void} [print]
 * @returns {number}
 */
function main(argv, print = (line) => process.stdout.write(`${line}\n`)) {
  const usage = "usage: node vibyverse_suite.cjs [-h] [--connected CONNECTED] [path]";
  /** @type {string | undefined} */
  let target;
  /** @type {string[]} */
  const connected = [];
  for (let i = 0; i < argv.length; i++) {
    const a = /** @type {string} */ (argv[i]);
    if (a === "-h" || a === "--help") {
      print(`${usage}\n\nFind and validate a Vibyverse installation; print it as JSON.`);
      return 0;
    }
    if (a === "--connected" && i + 1 < argv.length) connected.push(/** @type {string} */ (argv[++i]));
    else if (a.startsWith("--connected=")) connected.push(a.slice("--connected=".length));
    else if (a.startsWith("-") || target !== undefined) {
      process.stderr.write(`${usage}\n`);
      return 2;
    } else target = a;
  }
  /** @type {Suite | null} */
  let suite;
  if (target) {
    try {
      suite = load(target);
    } catch (error) {
      if (!(error instanceof SuiteError)) throw error;
      print(JSON.stringify({ error: error.code, message: error.message, pointer: error.pointer }, null, 2));
      return 1;
    }
  } else {
    const result = search({ connected });
    suite = result.suite;
    if (suite === null) {
      print(JSON.stringify({
        error: "not-found",
        attempts: result.attempts.map((a) => ({
          source: a.source, path: a.path, error: a.error ? a.error.code : null,
          message: a.error ? a.error.message : null,
        })),
      }, null, 2));
      return 1;
    }
  }
  print(JSON.stringify(asJson(suite), null, 2));
  return 0;
}

module.exports = {
  SCHEMA,
  SCHEMA_MAJOR,
  MANIFEST_NAME,
  ENV_VAR,
  PLATFORMS,
  REQUIRED_COMPONENTS,
  SOURCES,
  ERROR_CODES,
  MAX_MANIFEST_BYTES,
  MAX_DEPTH,
  SuiteError,
  Suite,
  hostPlatform,
  standardLocations,
  checkManifest,
  load,
  search,
  find,
  main,
};

if (require.main === module) process.exitCode = main(process.argv.slice(2));
