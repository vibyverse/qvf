// The pore analysis kinds (spec § 5.18): pores.summary, pores.network and pores.size_distribution, their payload
// definitions and the four rules of § 6 that JSON Schema cannot express. The values are synthetic.

import assert from "node:assert/strict";
import { test } from "node:test";

import { CANONICAL_KINDS, QvfReader, Writer, validate } from "../dist/index.js";

import { FIXED, SOURCE } from "./writerFixtures.mjs";

const AR = [{ symbol: "Ar", position: [0, 0, 0] }];
const SETTINGS = () => ({
  probe: { radius_angstrom: 1.82, name: "N2" },
  radii: { set: "Bondi", table: [{ symbol: "Ar", radius_angstrom: 1.88 }] },
  method: { type: "grid", resolution_angstrom: 0.2 },
});

/** @returns {any} */
const SUMMARY = () => ({
  ...SETTINGS(),
  diameters: { largest_included_angstrom: 10.2876, largest_free_angstrom: 9.0462 },
  volumes: [{ definition: "probe_centre", region: "accessible", volume_angstrom3: 480.6478, fraction: 0.693755 }],
  surface_areas: [
    { definition: "probe_centre", region: "accessible", area_angstrom2: 172.0336, area_m2_per_g: 25933.6, density_g_per_cm3: 0.095748 },
  ],
});

/** Two nodes joined across a cell boundary, and one to its own image along c. @returns {any} */
const NETWORK = () => ({
  ...SETTINGS(),
  nodes: [
    { position_fractional: [1 / 3, 2 / 3, 0.5], diameter_angstrom: 10.2876, system: 0 },
    { position_fractional: [2 / 3, 1 / 3, 0.5], diameter_angstrom: 10.2876, system: 0 },
  ],
  edges: [
    { nodes: [0, 1], image: [-1, 0, 0], window_diameter_angstrom: 9.0462 },
    { nodes: [0, 0], image: [0, 0, 1], window_diameter_angstrom: 7.787 },
    { nodes: [1, 1], image: [0, 0, 1], unresolved: true },
  ],
  systems: [{ dimensionality: 3, windings: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] }],
});

/** @returns {any} */
const DISTRIBUTION = () => ({
  ...SETTINGS(),
  convention: "histogram",
  normalization: "void_fraction",
  bin_width_angstrom: 0.8,
  diameters_angstrom: [7.8, 8.6, 9.4],
  values: [0.2, 0.5, 0.3],
});

const KINDS = /** @type {const} */ ([
  ["summary", "pores.summary", "summary", SUMMARY],
  ["network", "pores.network", "network", NETWORK],
  ["distribution", "pores.size_distribution", "distribution", DISTRIBUTION],
]);

/**
 * An archive with one section of each pore kind, written as raw sections. The writer checks every payload
 * against its definition unless `checkSchema` is false, which is how the validator gets an invalid one.
 * @param {{ summary?: (p: any) => void, network?: (p: any) => void, distribution?: (p: any) => void, section?: (s: any) => void }} [edit]
 * @param {boolean} [checkSchema]
 */
async function archive(edit = {}, checkSchema = false) {
  const w = new Writer(SOURCE, { ...FIXED, checkSchema });
  await w.addStructure(AR);
  for (const [id, kind, role, make] of KINDS) {
    const payload = make();
    edit[id]?.(payload);
    /** @type {any} */
    const section = { id, kind, structure_ref: "structure" };
    edit.section?.(section);
    w.addSection(section);
    await w.addJson(id, role, payload, { path: `${id}/${role}.json` });
  }
  return w.toBytes();
}

/** @param {Uint8Array} bytes */
const codes = async (bytes) => (await validate(bytes)).findings.map((f) => f.code);

/** @param {string} id @param {Array<(p: any) => void>} edits */
async function refusedByDefinition(id, edits) {
  for (const edit of edits) {
    assert.deepEqual([...new Set(await codes(await archive({ [id]: edit })))], ["E_PAYLOAD_SCHEMA"], String(edit));
  }
}

test("the pore kinds are canonical", () => {
  for (const [, kind] of KINDS) assert.ok(CANONICAL_KINDS.includes(kind));
});

test("a summary, a network and a distribution validate and read back", async () => {
  const bytes = await archive({}, true);
  const report = await validate(bytes);
  assert.deepEqual(report.findings.map((f) => `${f.code} ${f.message}`), []);
  const q = QvfReader.fromBytes(bytes);
  const s = /** @type {any} */ (await q.readJson("summary", "summary"));
  assert.equal(s.diameters.largest_free_angstrom, 9.0462);
  assert.equal(s.diameters.largest_included_along_free_path_angstrom, undefined);
  const n = /** @type {any} */ (await q.readJson("network", "network"));
  assert.deepEqual(n.edges[0].image, [-1, 0, 0]);
  assert.equal(n.edges[2].unresolved, true);
  assert.equal(q.section("network")?.structure_ref, "structure");
});

test("the payload definitions refuse an incomplete summary", async () => {
  await refusedByDefinition("summary", [
    (p) => delete p.probe.radius_angstrom,
    (p) => { p.radii = { source: "default" }; },
    (p) => delete p.method.resolution_angstrom, // a grid without its spacing
    (p) => { p.method = { type: "monte_carlo" }; },
    (p) => { delete p.diameters; delete p.volumes; delete p.surface_areas; },
    (p) => { p.diameters.largest_free_angstrom = -1; },
    (p) => delete p.volumes[0].definition,
    (p) => delete p.surface_areas[0].density_g_per_cm3, // gravimetric without its density
    (p) => { p.structure_sha256 = "abc"; },
    (p) => { p.probe_radius = 1.82; },
  ]);
});

test("the payload definitions refuse a malformed network or distribution", async () => {
  await refusedByDefinition("network", [
    (p) => delete p.edges,
    (p) => delete p.edges[0].image,
    (p) => { p.edges[0].image = [-1, 0]; },
    (p) => { p.edges[0].image = [-0.5, 0, 0]; },
    (p) => delete p.edges[0].window_diameter_angstrom,
    (p) => { p.systems[0].dimensionality = 4; },
    (p) => { p.nodes[0].accessible = true; },
  ]);
  await refusedByDefinition("distribution", [
    (p) => delete p.convention,
    (p) => delete p.normalization,
    (p) => delete p.bin_width_angstrom, // a histogram without its bin width
    (p) => { p.convention = "cumulative_volume"; }, // a bin width on another convention
    (p) => { p.diameters_angstrom[0] = -7.8; },
  ]);
});

test("the writer refuses what the payload definitions refuse", async () => {
  await assert.rejects(archive({ summary: (p) => delete p.probe }, true), { code: "E_PAYLOAD_SCHEMA" });
  await assert.rejects(archive({ network: (p) => delete p.edges[0].image }, true), { code: "E_PAYLOAD_SCHEMA" });
  await assert.rejects(archive({ section: (s) => delete s.structure_ref }, true), { code: "E_SCHEMA" });
});

test("pore results name their structure", async () => {
  assert.deepEqual([...new Set(await codes(await archive({ section: (s) => delete s.structure_ref })))], ["E_SCHEMA"]);
  assert.deepEqual(
    [...new Set(await codes(await archive({ section: (s) => { s.structure_ref = "framework"; } })))],
    ["E_REF_UNRESOLVED"],
  );
});

test("the validator reports the index and length rules", async () => {
  const edge = await validate(await archive({ network: (p) => { p.edges[0].nodes = [0, 2]; } }));
  assert.deepEqual(edge.findings.map((f) => [f.code, f.where]), [["E_PAYLOAD_SCHEMA", "/sections/2/members/network"]]);
  assert.match(edge.findings[0].message, /edges\[0\]\.nodes names node 2 but nodes has 2/);
  const self = await validate(await archive({ network: (p) => { p.edges[1].image = [0, 0, 0]; } }));
  assert.deepEqual(self.findings.map((f) => f.code), ["E_PAYLOAD_SCHEMA"]);
  assert.match(self.findings[0].message, /to itself/);
  const system = await validate(await archive({ network: (p) => { p.nodes[1].system = 1; } }));
  assert.deepEqual(system.findings.map((f) => f.code), ["E_PAYLOAD_SCHEMA"]);
  assert.match(system.findings[0].message, /nodes\[1\]\.system is 1 but systems has 1/);
  assert.deepEqual(await codes(await archive({ network: (p) => delete p.systems })), ["E_PAYLOAD_SCHEMA", "E_PAYLOAD_SCHEMA"]);
  const short = await validate(await archive({ distribution: (p) => p.values.pop() }));
  assert.deepEqual(short.findings.map((f) => [f.code, f.where]), [["E_PAYLOAD_SCHEMA", "/sections/3/members/distribution"]]);
  assert.match(short.findings[0].message, /values has 2 entries but diameters_angstrom has 3/);
  // A network of one cavity has no edges and may have no systems.
  const cavity = await archive({
    network: (p) => { p.nodes = [{ position_fractional: [0.5, 0.5, 0.5], diameter_angstrom: 3 }]; p.edges = []; delete p.systems; },
  });
  assert.deepEqual(await codes(cavity), []);
});
