// The electrochemistry kinds (spec § 5.19): electrochemistry.series and electrochemistry.impedance, their payload
// definitions and the length rule of § 6 that JSON Schema cannot express. The values are synthetic.

import assert from "node:assert/strict";
import { test } from "node:test";

import { CANONICAL_KINDS, QvfReader, Writer, validate } from "../dist/index.js";

import { FIXED, SOURCE } from "./writerFixtures.mjs";

const WATER = [{ symbol: "O", position: [0, 0, 0] }];
const MEASURED = () => ({ processing: { state: "raw" }, source: { description: "synthetic test data" } });

/** A measured cyclic voltammogram: a current density against the potential on RHE. @returns {any} */
const SERIES = () => ({
  origin: "measured",
  technique: "cyclic_voltammetry",
  axis: { quantity: "potential" },
  value: {
    quantity: "current_density",
    sign_convention: "anodic_positive",
    normalization: { basis: "geometric_area", area_cm2: 0.0707 },
  },
  x: [0.2, 0.6, 1.0, 0.6, 0.2],
  y: [1.0e-6, 5.7e-6, 1.0e-6, -5.7e-6, -1.0e-6],
  reference: { electrode: "rhe" },
  conditions: { ph: 7.0, temperature_k: null },
  settings: { scan_rate_v_per_s: 0.05 },
  ...MEASURED(),
});

/** A calculated equilibrium potential against the pH. @returns {any} */
const POTENTIAL = () => ({
  origin: "calculated",
  axis: { quantity: "ph" },
  value: { quantity: "potential", potential_kind: "equilibrium" },
  x: [3.0, 7.0],
  y: [0.9225, 0.6859],
  reference: { electrode: "she" },
  calculation: {
    basis: "first_principles",
    potential_reference: { model: "absolute_potential", absolute_potential_v: 4.44 },
  },
});

/** A measured impedance spectrum, stored as a Nyquist plot shows it, with a reported circuit. @returns {any} */
const IMPEDANCE = () => ({
  origin: "measured",
  impedance: { quantity: "impedance", imaginary_convention: "minus_im_z" },
  frequencies_hz: [1000.0, 100.0, 10.0],
  z_real: [10.5, 40.0, 105.0],
  z_imaginary: [8.0, 45.0, 20.0],
  perturbation: { mode: "potentiostatic", amplitude_v: null, at_open_circuit: true },
  ...MEASURED(),
  fits: [
    {
      model: "equivalent_circuit",
      origin: "reported",
      circuit: "R(CR)",
      expression: "Z = R_s + R_ct / (1 + j w R_ct C_dl)",
      parameters: [{ name: "R_ct", value: 100.0, unit: "ohm", uncertainty: 1.5 }],
      range: { min: 10.0, max: null },
    },
  ],
});

const KINDS = /** @type {const} */ ([
  ["series", "electrochemistry.series", "series", SERIES],
  ["potential", "electrochemistry.series", "series", POTENTIAL],
  ["impedance", "electrochemistry.impedance", "impedance", IMPEDANCE],
]);

/**
 * An archive with a voltammogram, a potential series and an impedance spectrum, written as raw sections. The
 * writer checks every payload against its definition unless `checkSchema` is false, which is how the validator
 * gets an invalid one.
 * @param {{ series?: (p: any) => void, potential?: (p: any) => void, impedance?: (p: any) => void }} [edit]
 * @param {boolean} [checkSchema]
 */
async function archive(edit = {}, checkSchema = false) {
  const w = new Writer(SOURCE, { ...FIXED, checkSchema });
  await w.addStructure(WATER);
  for (const [id, kind, role, make] of KINDS) {
    const payload = make();
    edit[id]?.(payload);
    w.addSection({ id, kind, structure_ref: "structure" });
    await w.addJson(id, role, payload, { path: `${id}/${role}.json` });
  }
  return w.toBytes();
}

/** @param {Uint8Array} bytes */
const codes = async (bytes) => (await validate(bytes)).findings.map((f) => f.code);

/** @param {"series" | "potential" | "impedance"} id @param {Array<(p: any) => void>} edits */
async function refusedByDefinition(id, edits) {
  for (const edit of edits) {
    assert.deepEqual([...new Set(await codes(await archive({ [id]: edit })))], ["E_PAYLOAD_SCHEMA"], String(edit));
  }
}

test("the electrochemistry kinds are canonical", () => {
  for (const [, kind] of KINDS) assert.ok(CANONICAL_KINDS.includes(kind));
});

test("a voltammogram, a potential series and a spectrum validate and read back", async () => {
  const bytes = await archive({}, true);
  const report = await validate(bytes);
  assert.deepEqual(report.findings.map((f) => `${f.code} ${f.message}`), []);
  const q = QvfReader.fromBytes(bytes);
  const s = /** @type {any} */ (await q.readJson("series", "series"));
  assert.equal(s.value.sign_convention, "anodic_positive");
  assert.equal(s.conditions.temperature_k, null); // unknown
  assert.equal(s.conditions.electrolyte, undefined); // not stated
  const z = /** @type {any} */ (await q.readJson("impedance", "impedance"));
  assert.equal(z.impedance.imaginary_convention, "minus_im_z");
  assert.equal(z.perturbation.amplitude_v, null);
  assert.deepEqual(z.fits[0].range, { min: 10.0, max: null });
});

test("a potential needs its reference electrode, and RHE its pH", async () => {
  await refusedByDefinition("series", [
    (p) => delete p.reference,
    (p) => delete p.conditions.ph,
    (p) => { p.conditions.ph = null; }, // unknown does not place an RHE potential
    (p) => { p.reference = { electrode: "nhe" }; },
    (p) => { p.reference = { electrode: "other" }; }, // not named
  ]);
  // The pH, the record of a conversion, or a pH axis each satisfy the RHE rule.
  const converted = await archive({
    series: (p) => { delete p.conditions; p.reference.converted_from = { electrode: "ag_agcl", offset_v: 0.6241 }; },
    potential: (p) => { p.reference = { electrode: "rhe" }; },
  });
  assert.deepEqual(await codes(converted), []);
  await refusedByDefinition("potential", [(p) => delete p.reference]);
  await refusedByDefinition("impedance", [
    (p) => { p.perturbation.dc_potential_v = 0.25; },
    (p) => { p.perturbation.dc_potential_v = 0.25; p.reference = { electrode: "rhe" }; },
  ]);
});

test("the payload definitions refuse an undeclared current, potential or origin", async () => {
  await refusedByDefinition("series", [
    (p) => delete p.origin,
    (p) => delete p.value.sign_convention,
    (p) => { p.value.sign_convention = "iupac"; },
    (p) => delete p.value.normalization,
    (p) => { p.value.normalization = { basis: "mass" }; },
    (p) => { p.value.quantity = "current"; }, // a plain current carries no normalization
    (p) => delete p.source,
    (p) => delete p.processing,
    (p) => delete p.technique,
    (p) => delete p.settings, // a voltammogram without its scan rate
    (p) => { p.settings.scan_rate_v_per_s = "unknown"; },
    (p) => { p.calculation = { basis: "model" }; },
    (p) => { p.processing = { state: "processed" }; },
    (p) => { p.scan_rate = 0.05; },
  ]);
  await refusedByDefinition("potential", [
    (p) => delete p.value.potential_kind,
    (p) => { p.value.potential_kind = "onset"; }, // without its definition
    (p) => { p.value.sign_convention = "anodic_positive"; },
    (p) => delete p.calculation,
    (p) => delete p.calculation.potential_reference,
    (p) => delete p.calculation.potential_reference.absolute_potential_v,
  ]);
  // An unknown scan rate is null, and the scan rate may be the axis.
  const unknown = await archive({ series: (p) => { p.settings.scan_rate_v_per_s = null; } });
  assert.deepEqual(await codes(unknown), []);
});

test("the payload definitions refuse a malformed spectrum or fit", async () => {
  await refusedByDefinition("impedance", [
    (p) => delete p.frequencies_hz,
    (p) => delete p.impedance.imaginary_convention,
    (p) => { p.impedance.imaginary_convention = "nyquist"; },
    (p) => { p.frequencies_hz[2] = 0; },
    (p) => { p.frequencies_hz[1] = -100; },
    (p) => delete p.perturbation,
    (p) => delete p.perturbation.amplitude_v,
    (p) => { p.impedance.quantity = "area_specific_impedance"; }, // without its area
    (p) => delete p.fits[0].circuit,
    (p) => delete p.fits[0].expression,
    (p) => delete p.fits[0].range,
    (p) => delete p.fits[0].parameters[0].unit,
    (p) => { p.capacitance = [1e-5, 2e-5, 2e-5]; },
  ]);
});

test("the writer refuses what the payload definitions refuse", async () => {
  await assert.rejects(archive({ series: (p) => delete p.reference }, true), { code: "E_PAYLOAD_SCHEMA" });
  await assert.rejects(archive({ impedance: (p) => delete p.impedance.imaginary_convention }, true), {
    code: "E_PAYLOAD_SCHEMA",
  });
});

test("the validator reports the length rules", async () => {
  const short = await validate(await archive({ series: (p) => p.y.pop() }));
  assert.deepEqual(short.findings.map((f) => [f.code, f.where]), [["E_PAYLOAD_SCHEMA", "/sections/1/members/series"]]);
  assert.match(short.findings[0].message, /series y has 4 entries but x has 5/);
  const sigma = await validate(await archive({ series: (p) => { p.uncertainties = [1e-8, 1e-8]; } }));
  assert.deepEqual(sigma.findings.map((f) => f.code), ["E_PAYLOAD_SCHEMA"]);
  assert.match(sigma.findings[0].message, /uncertainties has 2 entries but x has 5/);
  const spectrum = await validate(await archive({ impedance: (p) => p.z_imaginary.pop() }));
  assert.deepEqual(spectrum.findings.map((f) => [f.code, f.where]), [
    ["E_PAYLOAD_SCHEMA", "/sections/3/members/impedance"],
  ]);
  assert.match(spectrum.findings[0].message, /z_imaginary has 2 entries but frequencies_hz has 3/);
});
