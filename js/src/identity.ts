/** Ordered trajectory identities (spec § 5.5). */
export const ELEMENTS = (
  "X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr " +
  "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb " +
  "Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf " +
  "Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og"
).split(" ");

const numbers = new Map(ELEMENTS.map((symbol, z) => [symbol, z]));

export function identityError(meta: Record<string, unknown>, count?: number): string | undefined {
  for (const key of ["symbols", "atomic_numbers", "atoms"]) {
    const values = meta[key];
    if (values === undefined) continue;
    if (!Array.isArray(values)) return; // leave type errors to the schema
    count ??= values.length;
    if (values.length !== count) return `metadata.${key} has an inconsistent atom count`;
  }
  if (count === undefined) return;
  const { symbols, atomic_numbers, atoms } = meta;
  if (!Array.isArray(atoms) && !(Array.isArray(symbols) && Array.isArray(atomic_numbers))) return;
  for (let i = 0; i < count; i++) {
    const atom = Array.isArray(atoms) ? atoms[i] : undefined;
    const symbol = Array.isArray(symbols) ? symbols[i] : atom?.symbol;
    const number = Array.isArray(atomic_numbers) ? atomic_numbers[i] : atom?.atomic_number;
    if (typeof symbol !== "string" || typeof number !== "number") continue;
    const z = numbers.get(symbol);
    if ((atom?.symbol !== undefined && atom.symbol !== symbol) ||
        (atom?.atomic_number !== undefined && atom.atomic_number !== number) ||
        (z !== undefined && z > 0 && z !== number)) {
      return `metadata atom ${i} has conflicting symbols or atomic numbers`;
    }
  }
}
