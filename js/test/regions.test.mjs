// Ghost atoms and named atom regions of a structure (spec § 5.1, qvf#43, #46): the electron
// count without ghosts, the region rules JSON Schema cannot express, the active/frozen warning
// and the region an energy_decomposition fragment names. Mirrors python/tests/test_ghosts_regions.py.

import assert from "node:assert/strict";
import { test } from "node:test";

import { Writer, validate } from "../dist/index.js";

import { FIXED, SOURCE } from "./writerFixtures.mjs";

const WATER_OH = [
  { symbol: "O", atomic_number: 8, position: [0, 0, 0.117] },
  { symbol: "H", atomic_number: 1, position: [0, 0.757, -0.469] },
  { symbol: "H", atomic_number: 1, position: [0, -0.757, -0.469] },
  { symbol: "O", atomic_number: 8, position: [0, 0, 2.9], ghost: true },
  { symbol: "H", atomic_number: 1, position: [0, 0, 3.87], ghost: true },
];

const DIMER = [
  { symbol: "O", atomic_number: 8, position: [0, 0, 0] },
  { symbol: "H", atomic_number: 1, position: [0, 0, 0.96] },
  { symbol: "H", atomic_number: 1, position: [0, 0.929, -0.24] },
  { symbol: "O", atomic_number: 8, position: [0, 0, 2.95] },
  { symbol: "H", atomic_number: 1, position: [0, 0.759, 3.538] },
  { symbol: "H", atomic_number: 1, position: [0, -0.759, 3.538] },
];

const QM = { name: "QM", role: "qm", atoms: [0, 1, 2] };
const MM = { name: "MM", role: "mm", atoms: [3, 4, 5] };
const LINK = { name: "link", role: "link", atoms: [3], boundary_bonds: [[1, 3]] };

/**
 * An archive whose structure payload is written as given (no writer checks).
 * @param {any} payload @param {any} [fields] @param {(w: any) => Promise<void>} [more]
 */
async function archive(payload, fields = {}, more = async () => {}) {
  const w = new Writer(SOURCE, { ...FIXED, checkSchema: false });
  w.addSection({ id: "structure", kind: "structure", ...fields });
  await w.addJson("structure", "structure", payload, { path: "structure/structure.json" });
  await more(w);
  return w.toBytes();
}

/** @param {Uint8Array} bytes @param {any} [options] */
const codes = async (bytes, options) => (await validate(bytes, options)).findings.map((f) => f.code).sort();

test("ghost atoms are left out of the electron count", async () => {
  assert.deepEqual(await codes(await archive({ atoms: WATER_OH }, { charge: 0, multiplicity: 1 })), []);
  assert.deepEqual(await codes(await archive({ atoms: WATER_OH }, { charge: 0, multiplicity: 2 })),
    ["E_CHARGE_MULTIPLICITY"]);
  assert.deepEqual(await codes(await archive({ atoms: WATER_OH }, { charge: 11 })), ["E_CHARGE_MULTIPLICITY"]);
});

test("the writer passes ghost through and checks the charge without it", async () => {
  const w = new Writer(SOURCE, FIXED);
  await w.addStructure(WATER_OH, { charge: 0, multiplicity: 1, regions: [QM] });
  const report = await validate(await w.toBytes());
  assert.deepEqual(report.findings, []);
  await assert.rejects(new Writer(SOURCE, FIXED).addStructure(WATER_OH, { charge: 0, multiplicity: 2 }));
  await assert.rejects(new Writer(SOURCE, FIXED).addStructure(DIMER, { regions: [QM, { ...MM, atoms: [2] }] }),
    /one layer/);
});

for (const [name, regions, expected] of [
  ["layers and a cut bond", [QM, MM, LINK], []],
  ["an index past the atoms", [QM, { ...MM, atoms: [3, 6] }], ["E_MEMBER_MALFORMED"]],
  ["a repeated name", [QM, { ...MM, name: "QM" }], ["E_MEMBER_MALFORMED"]],
  ["two layers share an atom", [QM, { ...MM, atoms: [2, 3] }], ["E_MEMBER_MALFORMED"]],
  ["a cut bond past the atoms", [QM, MM, { ...LINK, boundary_bonds: [[1, 9]] }], ["E_MEMBER_MALFORMED"]],
  ["a cut bond to itself", [QM, MM, { ...LINK, boundary_bonds: [[3, 3]] }], ["E_MEMBER_MALFORMED"]],
  ["a cut bond outside its region", [QM, MM, { ...LINK, boundary_bonds: [[1, 4]] }], ["E_MEMBER_MALFORMED"]],
  ["a cut bond from no quantum region", [MM, LINK], ["W_REGION_LINK_BOUNDARY"]],
  ["boundary_bonds on a qm region", [{ ...QM, boundary_bonds: [[1, 3]] }], ["E_PAYLOAD_SCHEMA"]],
  ["an unknown role", [{ ...QM, role: "quantum" }], ["E_PAYLOAD_SCHEMA"]],
  ["an empty regions array", [], ["E_PAYLOAD_SCHEMA"]],
]) {
  test(`regions: ${name}`, async () => {
    assert.deepEqual(await codes(await archive({ atoms: DIMER, regions })), expected);
  });
}

test("an active atom that constraints.frozen_atoms lists is a warning", async () => {
  const regions = [{ name: "active", role: "active", atoms: [0, 1, 2, 3] }];
  const withFrozen = (/** @type {number[]} */ frozen) => async (/** @type {any} */ w) => {
    w.setRoot("constraints", { frozen_atoms: frozen });
  };
  const report = await validate(await archive({ atoms: DIMER, regions }, {}, withFrozen([3, 4, 5])));
  assert.equal(report.ok, true);
  assert.deepEqual(report.findings.map((f) => [f.code, f.where]), [["W_REGION_ACTIVE_FROZEN", "/constraints/frozen_atoms"]]);
  assert.deepEqual(await codes(await archive({ atoms: DIMER, regions }, {}, withFrozen([4, 5]))), []);
});

test("an energy_decomposition fragment names a region with its atoms", async () => {
  const e = (/** @type {number} */ v) => ({ value: v, units: "hartree" });
  const regions = [
    { name: "A", role: "fragment", atoms: [0, 1, 2] },
    { name: "B", role: "fragment", atoms: [3, 4, 5] },
  ];
  const withEda = (/** @type {any[]} */ fragments) => async (/** @type {any} */ w) => {
    w.addSection({ id: "eda", kind: "energy_decomposition" });
    await w.addJson("eda", "decomposition", {
      scheme: "ziegler-rauk", fragments,
      terms: [{ name: "interaction", energy: e(-0.01) }, { name: "electrostatic", energy: e(-0.01) }],
      sum_rules: [{ total: 0, parts: [1] }],
    }, { path: "eda/decomposition.json" });
  };
  const ok = [{ label: "a", atoms: [0, 1, 2], region: "A" }, { label: "b", atoms: [5, 4, 3], region: "B" }];
  assert.deepEqual(await codes(await archive({ atoms: DIMER, regions }, {}, withEda(ok))), []);
  const unknown = [ok[0], { ...ok[1], region: "C" }];
  const bytes = await archive({ atoms: DIMER, regions }, {}, withEda(unknown));
  assert.deepEqual(await codes(bytes), ["E_REF_UNRESOLVED"]);
  assert.deepEqual(await codes(bytes, { level: "semantics" }), []);
  const differ = [{ ...ok[0], atoms: [0, 1] }, ok[1]];
  assert.deepEqual(await codes(await archive({ atoms: DIMER, regions }, {}, withEda(differ))), ["E_MEMBER_MALFORMED"]);
});
