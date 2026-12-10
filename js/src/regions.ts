/**
 * Ghost atoms and named atom regions of a `structure` payload (spec § 5.1): the
 * rules of *Ghost atoms* and *Named atom regions* that JSON Schema cannot
 * express, shared by the validator and the writer. Mirrors `python/qvf/_regions.py`.
 *
 * License: Apache-2.0.
 */

type Obj = Record<string, unknown>;

/** The finding codes the region rules report. */
export type RegionCode = "E_MEMBER_MALFORMED" | "W_REGION_LINK_BOUNDARY";

const isObject = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const isInt = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v);
const show = (v: unknown): string => (typeof v === "string" ? `'${v}'` : JSON.stringify(v) ?? String(v));
const list = (s: Iterable<number>): string => `[${[...s].sort((a, b) => a - b).join(", ")}]`;

/** The layers of a multilayer model, which no atom may share. */
const LAYER_ROLES: ReadonlySet<unknown> = new Set(["qm", "qm2", "mm"]);
/** The quantum layers a cut bond starts from. */
const QUANTUM_ROLES: ReadonlySet<unknown> = new Set(["qm", "qm2"]);

const SECTION = "spec § 5.1";

/** True for a ghost atom (`ghost: true`). */
export function isGhost(atom: unknown): boolean {
  return isObject(atom) && atom.ghost === true;
}

/**
 * Σ `atomic_number` over the atoms of a structure payload that are not
 * ghosts, or null when the payload has no `atoms` array or an atomic number
 * is not an integer ≥ 0 (spec § 5.1, *Chemical identity*, *Ghost atoms*).
 */
export function sumNuclearZ(payload: unknown): number | null {
  if (!isObject(payload) || !Array.isArray(payload.atoms)) return null;
  let sum = 0;
  for (const atom of payload.atoms) {
    const z = isObject(atom) ? atom.atomic_number : undefined;
    if (!isInt(z) || z < 0) return null;
    if (!isGhost(atom)) sum += z;
  }
  return sum;
}

/** The integer entries of a region's `atoms`. */
export function regionAtoms(region: unknown): Set<number> {
  const atoms = isObject(region) ? region.atoms : undefined;
  return new Set(Array.isArray(atoms) ? atoms.filter(isInt) : []);
}

/**
 * `[code, message]` for every region rule a structure payload breaks: an index
 * that is not an atom, a repeated name, an atom in two layers, a malformed cut
 * bond (`E_MEMBER_MALFORMED`); a cut bond whose first atom is in no quantum
 * region (`W_REGION_LINK_BOUNDARY`). Malformed rows are left to the schema.
 */
export function regionFindings(payload: unknown): Array<[RegionCode, string]> {
  if (!isObject(payload) || !Array.isArray(payload.regions)) return [];
  const nAtoms = Array.isArray(payload.atoms) ? payload.atoms.length : null;
  const regions = payload.regions;
  const out: Array<[RegionCode, string]> = [];
  const bad = (msg: string): void => {
    out.push(["E_MEMBER_MALFORMED", `${msg} (${SECTION})`]);
  };
  const seen = new Map<string, number>();
  const quantum = new Set<number>();
  const layers: Array<[number, string, Set<number>]> = [];
  regions.forEach((region, k) => {
    if (!isObject(region)) return;
    const name = region.name;
    if (typeof name === "string") {
      const first = seen.get(name);
      if (first !== undefined) {
        bad(`regions[${k}].name ${show(name)} repeats the name of regions[${first}]; region names are unique within a structure`);
      } else {
        seen.set(name, k);
      }
    }
    const members = regionAtoms(region);
    if (nAtoms !== null) {
      for (const a of [...members].sort((x, y) => x - y)) {
        if (a < 0 || a >= nAtoms) bad(`regions[${k}].atoms names atom ${a}, but the structure has ${nAtoms} atoms`);
      }
    }
    const role = region.role;
    if (QUANTUM_ROLES.has(role)) for (const a of members) quantum.add(a);
    if (LAYER_ROLES.has(role)) {
      for (const [k2, role2, members2] of layers) {
        const shared = [...members].filter((a) => members2.has(a));
        if (role2 !== role && shared.length > 0) {
          bad(`regions[${k2}] (${role2}) and regions[${k}] (${String(role)}) share atoms ${list(shared)}; an atom is in one layer of qm, qm2 and mm`);
        }
      }
      layers.push([k, role as string, members]);
    }
  });
  regions.forEach((region, k) => {
    // boundary_bonds on another role is the schema check's finding.
    if (!isObject(region) || region.role !== "link") return;
    const pairs = region.boundary_bonds;
    if (!Array.isArray(pairs)) return;
    const members = regionAtoms(region);
    pairs.forEach((pair, p) => {
      if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(isInt)) return;
      const [i, j] = pair as [number, number];
      const where = `regions[${k}].boundary_bonds[${p}] [${i}, ${j}]`;
      const outside = [i, j].filter((x) => nAtoms !== null && (x < 0 || x >= nAtoms));
      if (outside.length > 0) {
        bad(`${where} names atom ${outside[0]}, but the structure has ${String(nAtoms)} atoms`);
        return;
      }
      if (i === j) {
        bad(`${where} joins an atom to itself; a cut bond joins two atoms`);
        return;
      }
      if (!members.has(j)) {
        bad(`${where}: its second atom ${j} is not one of the region's atoms, the atoms the link atoms replace`);
      }
      if (!quantum.has(i)) {
        out.push(["W_REGION_LINK_BOUNDARY",
          `${where}: its first atom ${i} is in no qm or qm2 region, so the quantum side of the cut bond is not stated (${SECTION})`]);
      }
    });
  });
  return out;
}

/**
 * The atoms of a structure payload's `active` regions that the root
 * `constraints.frozen_atoms` also lists (spec § 3.3, § 5.1), sorted.
 */
export function activeFrozen(payload: unknown, constraints: unknown): number[] {
  if (!isObject(payload) || !Array.isArray(payload.regions) || !isObject(constraints)
    || !Array.isArray(constraints.frozen_atoms)) return [];
  const active = new Set<number>();
  for (const region of payload.regions) {
    if (isObject(region) && region.role === "active") for (const a of regionAtoms(region)) active.add(a);
  }
  const frozen = new Set(constraints.frozen_atoms.filter(isInt));
  return [...active].filter((a) => frozen.has(a)).sort((a, b) => a - b);
}

/**
 * Fragments of an `energy_decomposition` payload that name a region (spec
 * § 5.16): the region exists in `structure`, the payload of the section's
 * structure (`E_REF_UNRESOLVED`), and has the fragment's atoms
 * (`E_MEMBER_MALFORMED`). Nothing is checked when `structure` is not an object.
 */
export function fragmentRegionFindings(
  fragments: unknown,
  structure: unknown,
): Array<["E_REF_UNRESOLVED" | "E_MEMBER_MALFORMED", string]> {
  if (!Array.isArray(fragments) || !isObject(structure)) return [];
  const regions = new Map<string, unknown>();
  if (Array.isArray(structure.regions)) {
    for (const region of structure.regions) {
      if (isObject(region) && typeof region.name === "string" && !regions.has(region.name)) {
        regions.set(region.name, region);
      }
    }
  }
  const out: Array<["E_REF_UNRESOLVED" | "E_MEMBER_MALFORMED", string]> = [];
  fragments.forEach((frag, k) => {
    const name = isObject(frag) ? frag.region : undefined;
    if (typeof name !== "string") return;
    if (!regions.has(name)) {
      out.push(["E_REF_UNRESOLVED", `fragments[${k}].region ${show(name)} names no region of the section's structure (spec § 5.16)`]);
      return;
    }
    const atoms = (frag as Obj).atoms;
    if (!Array.isArray(atoms)) return;
    const mine = new Set(atoms.filter(isInt));
    const theirs = regionAtoms(regions.get(name));
    if (mine.size !== theirs.size || [...mine].some((a) => !theirs.has(a))) {
      out.push(["E_MEMBER_MALFORMED",
        `fragments[${k}].atoms ${list(mine)} differ from the atoms ${list(theirs)} of region ${show(name)}, which it names (spec § 5.16)`]);
    }
  });
  return out;
}
