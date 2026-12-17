#!/usr/bin/env node
// Drive the JavaScript suite manifest reader (../vibyverse_suite.cjs) for the
// cross-language parity test, python/tests/test_vibyverse_suite_js_parity.py.
//
//   node scripts/suite-check.mjs < requests.json > results.json
//
// stdin is a JSON array of requests; stdout the JSON array of their results,
// in the forms the Python test computes with python/vibyverse_suite.py:
//
//   {"op": "load", "path": P, "platform": NAME}
//       -> {"code", "pointer", "path"} for a refusal, or {"suite": {...}}, the
//          installation in the form of the command line's JSON (snake_case)
//   {"op": "search", "options": {environ, program, platform, home,
//          system_root, locations, connected}}
//       -> {"suite": {...} | null, "attempts": [[source, path, code | null], ...]}
//   {"op": "locations", "platform": NAME, "options": {home, environ, system_root}}
//       -> [location, ...] or {"error": "ValueError"} for an unknown platform
//   {"op": "host", "system": S, "machine": M}  -> a platform name or null

import { readFileSync } from "node:fs";

import vs from "../vibyverse_suite.cjs";

/** @param {InstanceType<typeof vs.Suite>} suite */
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

/** @param {any} request */
function answer(request) {
  switch (request.op) {
    case "load":
      try {
        return { suite: asJson(vs.load(request.path, { platform: request.platform })) };
      } catch (error) {
        if (!(error instanceof vs.SuiteError)) throw error;
        return { code: error.code, pointer: error.pointer, path: error.path };
      }
    case "search": {
      const o = request.options;
      const result = vs.search({
        environ: o.environ, program: o.program, platform: o.platform, home: o.home, systemRoot: o.system_root,
        locations: o.locations, connected: o.connected,
      });
      return {
        suite: result.suite === null ? null : asJson(result.suite),
        attempts: result.attempts.map((a) => [a.source, a.path, a.error === null ? null : a.error.code]),
      };
    }
    case "locations": {
      const o = request.options ?? {};
      try {
        return vs.standardLocations(request.platform, { home: o.home, environ: o.environ, systemRoot: o.system_root });
      } catch (error) {
        if (error instanceof RangeError) return { error: "ValueError" };
        throw error;
      }
    }
    case "host":
      return vs.hostPlatform(request.system, request.machine);
    default:
      throw new Error(`unknown request ${JSON.stringify(request.op)}`);
  }
}

const requests = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(requests.map(answer)));
