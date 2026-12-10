// Spectrum sampling, line shapes and two-dimensional spectra (spec § 5.4, vibyverse/qvf#44 and #48): `sampling`,
// the voigt and pseudo_voigt line shapes and the `cut` block of one-dimensional spectra, the unit name angstrom2,
// and the kind spectra.2d with the rules of § 6 that JSON Schema cannot express. The values are synthetic.

import assert from "node:assert/strict";
import { test } from "node:test";

import { CANONICAL_KINDS, QvfReader, UNIT_NAMES, Writer, validate } from "../dist/index.js";

import { FIXED, SOURCE } from "./writerFixtures.mjs";

const X = [706.0, 707.0, 708.0];
const Y = [0.0, 1.0, 2.0, 3.0];
const GRID = [
  [0.1, 0.2, 0.1, 0.0],
  [0.3, 0.9, 0.4, 0.1],
  [0.1, 0.3, 0.2, 0.0],
];

/** @returns {any} */
const META = () => ({
  technique: "rixs",
  x_axis: { quantity: "incident_energy", energy_shift_ev: -2.5 },
  y_axis: { quantity: "energy_transfer", broadening: { type: "voigt", fwhm_gaussian: 0.3, fwhm_lorentzian: 0.2 } },
  intensity: "arbitrary",
  xray: { edge: "L3", element: "Fe" },
});

/** @returns {any} */
const CUT = () => ({
  frequencies: [...Y],
  intensities: [...(GRID[1] ?? [])],
  x_units: "ev",
  sampling: "curve",
  broadening: { type: "pseudo_voigt", fwhm: 0.3, eta: 0.4 },
  cut: { plane_ref: "plane", fixed_axis: "x", type: "slice", at_ev: 707.0 },
});

/**
 * An archive with one plane and one cut, written as raw sections; the writer checks every payload against its
 * definition unless `checkSchema` is false, which is how the validator gets an invalid one.
 * @param {{ meta?: (m: any) => void, cut?: (c: any) => void, x?: number[], y?: number[], grid?: number[][],
 *   shape?: number[] }} [edit]
 * @param {boolean} [checkSchema]
 */
async function archive(edit = {}, checkSchema = false) {
  const w = new Writer(SOURCE, { ...FIXED, checkSchema });
  const meta = META();
  edit.meta?.(meta);
  w.addSection({ id: "plane", kind: "spectra.2d", component: "total", group: "rixs" });
  await w.addJson("plane", "metadata", meta, { path: "plane/metadata.json" });
  await w.addBinary("plane", "x", Float64Array.from(edit.x ?? X), { path: "plane/x.bin" });
  await w.addBinary("plane", "y", Float64Array.from(edit.y ?? Y), { path: "plane/y.bin" });
  const grid = edit.grid ?? GRID;
  await w.addBinary("plane", "intensities", Float64Array.from(grid.flat()), {
    dtype: "float64",
    shape: edit.shape ?? [grid.length, grid[0]?.length ?? 0],
    path: "plane/intensities.bin",
  });
  const cut = CUT();
  edit.cut?.(cut);
  w.addSection({ id: "cut", kind: "spectra.generic", group: "rixs" });
  await w.addJson("cut", "spectrum", cut, { path: "cut/spectrum.json" });
  return w.toBytes();
}

/** @param {Uint8Array} bytes */
const codes = async (bytes) => [...new Set((await validate(bytes)).findings.map((f) => f.code))];

test("spectra.2d is canonical and angstrom2 a unit name", () => {
  assert.ok(CANONICAL_KINDS.includes("spectra.2d"));
  assert.equal(UNIT_NAMES.indexOf("angstrom2"), 48); // appended after the 48 released names
});

test("a plane and its cut validate and read back", async () => {
  const bytes = await archive({}, true);
  const report = await validate(bytes);
  assert.deepEqual(report.findings.map((f) => `${f.code} ${f.message}`), []);
  const q = QvfReader.fromBytes(bytes);
  const meta = /** @type {any} */ (await q.readJson("plane", "metadata"));
  assert.equal(meta.y_axis.quantity, "energy_transfer");
  const grid = await q.readBinary("plane", "intensities");
  assert.deepEqual(grid.shape, [3, 4]);
  assert.equal(grid.data[1 * 4 + 1], 0.9); // row-major over (x, y)
});

test("the payload definitions refuse a malformed plane, line shape or cut", async () => {
  for (const meta of [
    (/** @type {any} */ m) => delete m.intensity,
    (/** @type {any} */ m) => { m.y_axis.quantity = "incident_energy"; },
    (/** @type {any} */ m) => { m.x_axis.quantity = "emission_energy"; },
    (/** @type {any} */ m) => { m.x_axis.units = "cm-1"; },
    (/** @type {any} */ m) => { m.y_axis.broadening = { type: "voigt", fwhm: 0.3 }; },
    (/** @type {any} */ m) => { m.xray.intensity = "arbitrary"; },
    (/** @type {any} */ m) => { m.contributions = []; },
  ]) {
    assert.deepEqual(await codes(await archive({ meta })), ["E_PAYLOAD_SCHEMA"], String(meta));
  }
  for (const cut of [
    (/** @type {any} */ c) => { c.sampling = "envelope"; },
    (/** @type {any} */ c) => { c.broadening = { type: "pseudo_voigt", fwhm: 0.3 }; },
    (/** @type {any} */ c) => { c.broadening = { type: "gaussian", fwhm: 0.3, fwhm_gaussian: 0.3 }; },
    (/** @type {any} */ c) => { c.broadening = { type: "lorentzian", fwhm: 0.3, eta: 1 }; },
    (/** @type {any} */ c) => delete c.cut.at_ev,
    (/** @type {any} */ c) => { c.cut.type = "integrated"; },
    (/** @type {any} */ c) => { c.frequencies = [1.0]; c.intensities = [1.0]; },
  ]) {
    assert.deepEqual(await codes(await archive({ cut })), ["E_PAYLOAD_SCHEMA"], String(cut));
  }
});

test("the validator checks sampling order and histogram bins", async () => {
  const back = await validate(await archive({ cut: (c) => { c.frequencies = [0.0, 2.0, 1.0, 3.0]; } }));
  assert.deepEqual(back.findings.map((f) => [f.code, f.where]), [["E_PAYLOAD_SCHEMA", "/sections/1/members/spectrum"]]);
  assert.match(back.findings[0]?.message ?? "", /strictly monotonic/);
  const bins = await archive({ cut: (c) => { c.sampling = "histogram"; c.frequencies = [0.0, 1.0, 2.0, 3.5]; } });
  assert.deepEqual(await codes(bins), ["E_PAYLOAD_SCHEMA"]);
  const descending = await archive({ cut: (c) => { c.sampling = "histogram"; c.frequencies = [3.0, 2.0, 1.0, 0.0]; } });
  assert.deepEqual(await codes(descending), []);
  const lines = await archive({ cut: (c) => { c.sampling = "lines"; c.frequencies = [0.0, 2.0, 1.0, 3.0]; } });
  assert.deepEqual(await codes(lines), []);
});

test("the validator checks the grid of a plane", async () => {
  const shape = await validate(await archive({ grid: [[0, 1, 2], [3, 4, 5], [6, 7, 8], [9, 10, 11]] }));
  assert.deepEqual(shape.findings.map((f) => [f.code, f.where]), [["E_MEMBER_MALFORMED", "/sections/0/members/intensities"]]);
  assert.deepEqual(await codes(await archive({ x: [706.0, 708.0, 707.0] })), ["E_MEMBER_MALFORMED"]);
  assert.deepEqual(await codes(await archive({ y: [0.0, 1.0, Number.NaN, 3.0] })), ["E_MEMBER_MALFORMED"]);
  assert.deepEqual(await codes(await archive({ x: [708.0, 707.0, 706.0] })), []);
  assert.deepEqual(await codes(await archive({ shape: [12] })), ["E_SCHEMA"]);
});

test("a cut names a plane, and a plane its excited states", async () => {
  const cut = await validate(await archive({ cut: (c) => { c.cut.plane_ref = "nowhere"; } }));
  assert.deepEqual(cut.findings.map((f) => f.code), ["E_REF_UNRESOLVED"]);
  assert.deepEqual(await codes(await archive({ cut: (c) => { c.cut.plane_ref = "cut"; } })), ["E_REF_UNRESOLVED"]);
  const states = await archive({ meta: (m) => { m.states_ref = "nowhere"; } });
  assert.deepEqual(await codes(states), ["E_REF_UNRESOLVED"]);
  assert.deepEqual((await validate(states, { level: "semantics" })).findings, []);
});
