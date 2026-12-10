//! Ghost atoms and named atom regions of a `structure` payload (spec § 5.1): the rules of
//! *Ghost atoms* and *Named atom regions* that JSON Schema cannot express. Mirrors
//! `python/qvf/_regions.py` and `js/src/regions.ts`.

use std::collections::{BTreeSet, HashMap};

use serde_json::Value;

use crate::error::Code;
use crate::json::{as_obj, int_of, str_of, Obj};

const SECTION: &str = "spec § 5.1";

/// The layers of a multilayer model, which no atom may share.
const LAYER_ROLES: [&str; 3] = ["qm", "qm2", "mm"];
/// The quantum layers a cut bond starts from.
const QUANTUM_ROLES: [&str; 2] = ["qm", "qm2"];

fn idx(v: &Value) -> Option<i64> {
    int_of(Some(v)).map(|x| x as i64)
}

fn show_set(s: &BTreeSet<i64>) -> String {
    format!("[{}]", s.iter().map(i64::to_string).collect::<Vec<_>>().join(", "))
}

/// True for a ghost atom (`ghost: true`).
pub fn is_ghost(atom: &Value) -> bool {
    atom.as_object().and_then(|a| a.get("ghost")) == Some(&Value::Bool(true))
}

/// Σ `atomic_number` over the atoms of a structure payload that are not ghosts,
/// or `None` when the payload has no `atoms` array or an atomic number is not an
/// integer ≥ 0 (spec § 5.1, *Chemical identity*, *Ghost atoms*).
pub fn sum_nuclear_z(payload: Option<&Value>) -> Option<f64> {
    let atoms = as_obj(payload)?.get("atoms")?.as_array()?;
    let mut sum = 0.0;
    for atom in atoms {
        let z = int_of(as_obj(Some(atom)).and_then(|a| a.get("atomic_number")))?;
        if z < 0.0 {
            return None;
        }
        if !is_ghost(atom) {
            sum += z;
        }
    }
    Some(sum)
}

/// The integer entries of a region's `atoms`.
pub fn region_atoms(region: &Obj) -> BTreeSet<i64> {
    region.get("atoms").and_then(Value::as_array).map(|a| a.iter().filter_map(idx).collect()).unwrap_or_default()
}

/// `(code, message)` for every region rule a structure payload breaks: an index
/// that is not an atom, a repeated name, an atom in two layers, a malformed cut
/// bond of a `link` region (`E_MEMBER_MALFORMED`); a cut bond whose first atom is
/// in no quantum region (`W_REGION_LINK_BOUNDARY`). Malformed rows are left to
/// the schema.
pub fn payload_findings(payload: &Value) -> Vec<(Code, String)> {
    let mut out = Vec::new();
    let Some(p) = payload.as_object() else { return out };
    let Some(regions) = p.get("regions").and_then(Value::as_array) else { return out };
    let n_atoms = p.get("atoms").and_then(Value::as_array).map(|a| a.len() as i64);
    let bad = |out: &mut Vec<(Code, String)>, msg: String| out.push((Code::E_MEMBER_MALFORMED, format!("{msg} ({SECTION})")));
    let mut seen: HashMap<&str, usize> = HashMap::new();
    let mut quantum: BTreeSet<i64> = BTreeSet::new();
    let mut layers: Vec<(usize, &str, BTreeSet<i64>)> = Vec::new();
    for (k, region) in regions.iter().enumerate() {
        let Some(r) = region.as_object() else { continue };
        if let Some(name) = str_of(r.get("name")) {
            if let Some(first) = seen.get(name) {
                bad(
                    &mut out,
                    format!("regions[{k}].name '{name}' repeats the name of regions[{first}]; region names are unique within a structure"),
                );
            } else {
                seen.insert(name, k);
            }
        }
        let members = region_atoms(r);
        if let Some(n) = n_atoms {
            for a in &members {
                if *a < 0 || *a >= n {
                    bad(&mut out, format!("regions[{k}].atoms names atom {a}, but the structure has {n} atoms"));
                }
            }
        }
        let role = str_of(r.get("role")).unwrap_or("");
        if QUANTUM_ROLES.contains(&role) {
            quantum.extend(members.iter().copied());
        }
        if LAYER_ROLES.contains(&role) {
            for (k2, role2, members2) in &layers {
                let shared: BTreeSet<i64> = members.intersection(members2).copied().collect();
                if *role2 != role && !shared.is_empty() {
                    bad(
                        &mut out,
                        format!(
                            "regions[{k2}] ({role2}) and regions[{k}] ({role}) share atoms {}; an atom is in one layer of qm, qm2 and mm",
                            show_set(&shared)
                        ),
                    );
                }
            }
            layers.push((k, role, members));
        }
    }
    for (k, region) in regions.iter().enumerate() {
        // boundary_bonds on another role is the schema check's finding.
        let Some(r) = region.as_object() else { continue };
        if str_of(r.get("role")) != Some("link") {
            continue;
        }
        let Some(pairs) = r.get("boundary_bonds").and_then(Value::as_array) else { continue };
        let members = region_atoms(r);
        for (q, pair) in pairs.iter().enumerate() {
            let Some(pair) = pair.as_array() else { continue };
            if pair.len() != 2 {
                continue;
            }
            let (Some(i), Some(j)) = (idx(&pair[0]), idx(&pair[1])) else { continue };
            let place = format!("regions[{k}].boundary_bonds[{q}] [{i}, {j}]");
            if let Some(n) = n_atoms {
                if let Some(x) = [i, j].into_iter().find(|x| *x < 0 || *x >= n) {
                    bad(&mut out, format!("{place} names atom {x}, but the structure has {n} atoms"));
                    continue;
                }
            }
            if i == j {
                bad(&mut out, format!("{place} joins an atom to itself; a cut bond joins two atoms"));
                continue;
            }
            if !members.contains(&j) {
                bad(
                    &mut out,
                    format!("{place}: its second atom {j} is not one of the region's atoms, the atoms the link atoms replace"),
                );
            }
            if !quantum.contains(&i) {
                out.push((
                    Code::W_REGION_LINK_BOUNDARY,
                    format!(
                        "{place}: its first atom {i} is in no qm or qm2 region, so the quantum side of the cut bond is not stated ({SECTION})"
                    ),
                ));
            }
        }
    }
    out
}

/// The atoms of a structure payload's `active` regions that the root
/// `constraints.frozen_atoms` also lists (spec § 3.3, § 5.1), sorted.
pub fn active_frozen(payload: Option<&Value>, constraints: Option<&Value>) -> Vec<i64> {
    let (Some(regions), Some(frozen)) = (
        as_obj(payload).and_then(|p| p.get("regions")).and_then(Value::as_array),
        as_obj(constraints).and_then(|c| c.get("frozen_atoms")).and_then(Value::as_array),
    ) else {
        return Vec::new();
    };
    let mut active = BTreeSet::new();
    for r in regions.iter().filter_map(Value::as_object) {
        if str_of(r.get("role")) == Some("active") {
            active.extend(region_atoms(r));
        }
    }
    let frozen: BTreeSet<i64> = frozen.iter().filter_map(idx).collect();
    active.intersection(&frozen).copied().collect()
}

/// Fragments of an `energy_decomposition` payload that name a region (spec
/// § 5.16): the region exists in `structure`, the payload of the section's
/// structure (`E_REF_UNRESOLVED`), and has the fragment's atoms
/// (`E_MEMBER_MALFORMED`). Nothing is checked when `structure` is not an object.
pub fn fragment_region_findings(fragments: Option<&Value>, structure: Option<&Value>) -> Vec<(Code, String)> {
    let mut out = Vec::new();
    let (Some(fragments), Some(structure)) = (fragments.and_then(Value::as_array), as_obj(structure)) else { return out };
    let mut regions: HashMap<&str, &Obj> = HashMap::new();
    for r in structure.get("regions").and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_object) {
        if let Some(name) = str_of(r.get("name")) {
            regions.entry(name).or_insert(r);
        }
    }
    for (k, frag) in fragments.iter().enumerate() {
        let Some(f) = frag.as_object() else { continue };
        let Some(name) = str_of(f.get("region")) else { continue };
        let Some(region) = regions.get(name) else {
            out.push((
                Code::E_REF_UNRESOLVED,
                format!("fragments[{k}].region '{name}' names no region of the section's structure (spec § 5.16)"),
            ));
            continue;
        };
        if f.get("atoms").and_then(Value::as_array).is_none() {
            continue;
        }
        let mine = region_atoms(f);
        let theirs = region_atoms(region);
        if mine != theirs {
            out.push((
                Code::E_MEMBER_MALFORMED,
                format!(
                    "fragments[{k}].atoms {} differ from the atoms {} of region '{name}', which it names (spec § 5.16)",
                    show_set(&mine),
                    show_set(&theirs)
                ),
            ));
        }
    }
    out
}
