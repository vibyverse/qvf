// The powder diffraction kinds (spec § 5.17): diffraction.powder and diffraction.reflections, their payload
// definitions and the two length rules of § 6 that JSON Schema cannot express.

import assert from "node:assert/strict";
import { test } from "node:test";

import { CANONICAL_KINDS, QvfReader, Writer, validate } from "../dist/index.js";

import { FIXED, SOURCE } from "./writerFixtures.mjs";

const AL = [{ symbol: "Al", position: [0, 0, 0] }];
const CU = () => ({
  type: "xray",
  lines: [{ wavelength_angstrom: 1.5406, label: "Kα1" }, { wavelength_angstrom: 1.5444, relative_intensity: 0.5 }],
});

/** A measured pattern against 2θ. @returns {any} */
const POWDER = () => ({
  origin: "measured",
  radiation: CU(),
  axis: { quantity: "two_theta" },
  intensity: { convention: "counts" },
  x: [38.4, 38.5, 38.6],
  intensities: [120, 960, 150],
  uncertainties: [11.0, 31.0, 12.2],
  processing: { state: "raw" },
  source: { doi: "10.5555/example.1", locator: "Figure 2a" },
});

/** A reflection table in the structure's basis. @returns {any} */
const TABLE = () => ({
  basis: { cell: "structure" },
  radiation: CU(),
  reflections: [
    { hkl: [1, 1, 1], d_angstrom: 2.33798, two_theta_deg: [38.4735, 38.5722], multiplicity: 8 },
    { hkl: [5, 1, 1], d_angstrom: 0.779327, two_theta_deg: [162.5421, null], multiplicity: 24, group: 0 },
    { hkl: [3, 3, 3], d_angstrom: 0.779327, two_theta_deg: [162.5421, null], multiplicity: 8, group: 0 },
    { hkl: [1, 0, 0], d_angstrom: 4.0495, multiplicity: 6, f_squared: 0, extinct: true },
  ],
});

/**
 * An archive with one pattern and one table, written as raw sections. The writer checks every payload
 * against its definition unless `checkSchema` is false, which is how the validator gets an invalid one.
 * @param {{ powder?: (p: any) => void, table?: (p: any) => void, section?: (s: any) => void }} [edit]
 * @param {boolean} [checkSchema]
 */
async function archive(edit = {}, checkSchema = false) {
  const w = new Writer(SOURCE, { ...FIXED, checkSchema });
  await w.addStructure(AL);
  const powder = POWDER();
  edit.powder?.(powder);
  w.addSection({ id: "powder", kind: "diffraction.powder", structure_ref: "structure" });
  await w.addJson("powder", "pattern", powder, { path: "powder/pattern.json" });
  const table = TABLE();
  edit.table?.(table);
  /** @type {any} */
  const section = { id: "reflections", kind: "diffraction.reflections", structure_ref: "structure" };
  edit.section?.(section);
  w.addSection(section);
  await w.addJson("reflections", "reflections", table, { path: "reflections/reflections.json" });
  return w.toBytes();
}

/** @param {Uint8Array} bytes */
const codes = async (bytes) => (await validate(bytes)).findings.map((f) => f.code);

test("the diffraction kinds are canonical", () => {
  assert.ok(CANONICAL_KINDS.includes("diffraction.powder"));
  assert.ok(CANONICAL_KINDS.includes("diffraction.reflections"));
});

test("a pattern and its reflection table validate and read back", async () => {
  const bytes = await archive({}, true);
  const report = await validate(bytes);
  assert.deepEqual(report.findings.map((f) => `${f.code} ${f.message}`), []);
  const q = QvfReader.fromBytes(bytes);
  const p = /** @type {any} */ (await q.readJson("powder", "pattern"));
  assert.equal(p.radiation.lines[1].relative_intensity, 0.5);
  const t = /** @type {any} */ (await q.readJson("reflections", "reflections"));
  assert.equal(t.reflections[1].two_theta_deg[1], null);
  assert.equal(q.section("reflections")?.structure_ref, "structure");
});

test("the payload definitions refuse an incomplete or contradictory pattern", async () => {
  /** @type {Array<(p: any) => void>} */
  const edits = [
    (p) => delete p.origin,
    (p) => delete p.radiation.lines, // a 2θ axis without the wavelength
    (p) => { p.axis.quantity = "theta"; },
    (p) => { p.intensity.convention = "cps"; },
    (p) => delete p.source, // measured without its source
    (p) => { p.intensity.convention = "normalized"; delete p.processing; },
    (p) => { p.intensity.background_subtracted = true; }, // raw and background-subtracted
    (p) => { p.wavelength = 1.5406; },
  ];
  for (const edit of edits) {
    assert.deepEqual([...new Set(await codes(await archive({ powder: edit })))], ["E_PAYLOAD_SCHEMA"], String(edit));
  }
});

test("the payload definitions refuse a table without its basis", async () => {
  /** @type {Array<(p: any) => void>} */
  const edits = [
    (p) => delete p.basis,
    (p) => { p.basis.cell = "transformed"; },
    (p) => { p.reflections[0].hkl = [1, 1]; },
    (p) => { p.reflections[0].hkl = [0.5, 1, 1]; },
    (p) => { p.reflections[0].two_theta = 38.4; },
  ];
  for (const edit of edits) {
    assert.deepEqual([...new Set(await codes(await archive({ table: edit })))], ["E_PAYLOAD_SCHEMA"], String(edit));
  }
  const transformed = await archive({
    table: (p) => { p.basis = { cell: "transformed", transformation: [[0, 0.5, 0.5], [0.5, 0, 0.5], [0.5, 0.5, 0]] }; },
  });
  assert.deepEqual(await codes(transformed), []);
});

test("the writer refuses what the payload definitions refuse", async () => {
  await assert.rejects(archive({ powder: (p) => delete p.radiation.lines }, true), { code: "E_PAYLOAD_SCHEMA" });
  await assert.rejects(archive({ table: (p) => delete p.basis }, true), { code: "E_PAYLOAD_SCHEMA" });
  await assert.rejects(archive({ section: (s) => delete s.structure_ref }, true), { code: "E_SCHEMA" });
});

test("a reflection table names its structure", async () => {
  assert.deepEqual(await codes(await archive({ section: (s) => delete s.structure_ref })), ["E_SCHEMA"]);
  assert.deepEqual(await codes(await archive({ section: (s) => { s.structure_ref = "crystal"; } })), ["E_REF_UNRESOLVED"]);
});

test("the validator reports the two length rules", async () => {
  const short = await validate(await archive({ powder: (p) => p.intensities.pop() }));
  assert.deepEqual(short.findings.map((f) => [f.code, f.where]), [["E_PAYLOAD_SCHEMA", "/sections/1/members/pattern"]]);
  assert.match(short.findings[0].message, /intensities has 2 entries but x has 3/);
  assert.deepEqual(await codes(await archive({ powder: (p) => p.uncertainties.push(1) })), ["E_PAYLOAD_SCHEMA"]);
  const angles = await validate(await archive({ table: (p) => p.reflections[0].two_theta_deg.pop() }));
  assert.deepEqual(angles.findings.map((f) => f.code), ["E_PAYLOAD_SCHEMA"]);
  assert.match(angles.findings[0].message, /one angle per line/);
  // Without lines there are no angles: a table of time-of-flight neutrons.
  const tof = await archive({
    table: (p) => { p.radiation = { type: "neutron" }; for (const r of p.reflections) delete r.two_theta_deg; },
  });
  assert.deepEqual(await codes(tof), []);
  const stray = await archive({ table: (p) => { p.radiation = { type: "neutron" }; } });
  assert.ok((await codes(stray)).every((c) => c === "E_PAYLOAD_SCHEMA") && (await codes(stray)).length === 3);
});
