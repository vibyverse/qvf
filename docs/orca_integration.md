# Integrating a QVF writer into ORCA

Write one `result.qvf` from an ORCA job. It carries the geometry, the wavefunction
(basis set and MOs), spectra and scalar properties. The user can then open one file in
vibe-viewer (or any QVF consumer) instead of handling `.gbw`, `.out`, `.property.txt`
and `.hess` separately.

This page is the worked example for the general
[integration guide](integration_guide.md). Read that guide first for the general
patterns; this page applies them to ORCA. It also describes the one point that causes
trouble if you skip it: **GTO primitive normalization**. The approach applies to any
program with a GBW-style wavefunction file and property output as text or JSON.

## Where the QVF writer sits

You can integrate the writer in two places, and either works:

1. **In-process (C++).** Link `qvf::QvfWriter` (see the
   [library guide](library_guide.md)) into ORCA and write the archive at the end of a
   run, directly from ORCA's in-memory structures. The writer has no external
   dependencies, so it does not complicate the ORCA build.
2. **Post-processor (Python or C++).** A small tool reads the `.gbw` file and the
   property/`.json` outputs that ORCA already writes, and calls the writer. This keeps
   ORCA's core untouched and is the quickest way to make a prototype.

ORCA already writes a rudimentary JSON property dump and the binary GBW file. QVF adds a
*typed, checksummed, self-describing* container that consumers read without parsing
`.out` text.

## The mapping at a glance

| ORCA data | QVF target | Notes |
|---|---|---|
| Geometry (Cartesians) | `structure` | positions in Å |
| GBW: atoms + basis + MO coefficients | `structure` + `wavefunction.gto` | see normalization below |
| Mulliken / Löwdin population | `atom_properties` | float64 `[n_atoms]` |
| Mayer bond orders | `bond_orders` | `{method:"mayer", pairs:[…]}` |
| IR spectrum (from `.hess` / output) | `spectra.ir` | cm⁻¹ / km·mol⁻¹ |
| Raman activities | `spectra.raman` | |
| UV/Vis, CD (TDDFT) | `spectra.uvvis`, `spectra.ecd` | eV x-axis |
| NMR shieldings / couplings | `spectra.nmr` | object payload |
| EPR g/A/D tensors | `spectra.epr` | object payload; see EPR below |
| SCF iteration energies | `scf_history` | |
| Dipole moment | root `dipole_moment` | Debye |
| Thermochemistry (freq job) | root `thermochemistry` | Hartree |
| Method / basis / functional / energy | root `provenance` | |
| Level-of-theory references | `citations` | BibTeX bytes |
| The `.inp` + `.out` themselves | `run.record` | `program: "orca"`; makes the archive self-contained |

## GBW → `structure` + `wavefunction.gto`

The GBW file holds the geometry, the atom-centered Gaussian basis set and the MO
coefficient matrix. This is exactly what `wavefunction.gto` carries. Write the geometry
as a `structure` section, and reference it from the `structure_ref` of the
wavefunction.

Build each shell as `{center, l, exponents[], coefficients[], pure}`, and pass the MO
coefficient matrix as `[n_mo, n_ao]` (rows are MOs). For a spin-unrestricted run,
provide separate α and β matrices.

<a id="the-normalization-trap-read-this"></a>

### Primitive normalization (read this)

QVF requires contraction coefficients that apply to **`N_i`-normalized** primitives.
`N_i` is the *axial* norm of spec Appendix A.1, one factor per shell derived from the
total `l`:

```
χ(r) = Σ_i c_i · φ_i(r),   φ_i = N_i · (monomial) · exp(−α_i r²),
N_i = (2 α_i / π)^{3/4} · (4 α_i)^{l/2} / √((2l−1)!!),   l = l_x + l_y + l_z
```

For spherical shells and the axial Cartesian components, this coincides with unit
normalization. For mixed Cartesian components it does not, by design (see the note on
Cartesian shells below).

If the source array stores coefficients **pre-multiplied by `N_i`**, the stored number
is `c_i · N_i`, which multiplies an un-normalized primitive. Writing those numbers
verbatim would apply the normalization twice. Both reference writers handle this
particular convention with a flag:

```cpp
WavefunctionGTO wf;
wf.coeffs_are_libint_normalized = true;   // divide by N_i on the way out
wf.shells = { /* center, l, exponents, engine-native coefficients, pure */ };
wf.mo_coefficients = { n_mo, n_ao, coeff_data };  // row-major, rows are MOs
w.add_wavefunction_gto(wf);
```

If the extracted coefficients already apply to `N_i`-normalized primitives, leave the
flag `false`. Confirm the convention of the actual source array; the name "GBW" or
"engine-native" does not establish it. Other normalizations need their own conversion;
libcint's radial/angular split is one example.

Compare pointwise AO and MO values with the source program, and also check the
normalization. The integral of an orbital alone cannot detect a spherical component that
is permuted or has the wrong sign.

If you write Cartesian (`pure: false`) shells, read spec Appendix A.1 again first.
`N_i` is one factor per shell derived from the total `l`, so mixed components such as
`d_xy` are by design *not* individually unit-normalized. Verify this on a Cartesian d
shell specifically: a check of spherical shells alone does not catch a normalization
error per component.

### AO ordering

QVF's in-shell AO order is fixed (spec Appendix A.2): spherical shells are
ordered `m = −l … +l`; Cartesian shells use libint lexicographic order. If
ORCA's internal order differs for a given `l` (for example, a different `p` or `d`
sequence), permute the coefficient **columns** in the QVF `[n_mo, n_ao]`
array. A source `[n_ao, n_mo]` array also needs a transpose. Apply the
corresponding change on both AO axes of overlap and density matrices.

The signs and scale of spherical components must match Appendix A.2 as well as the
order. Otherwise the stored coefficients describe different orbitals.

### Write the overlap matrix

ORCA computes the AO overlap matrix anyway. Permute it into QVF AO order and write it as
the `overlap` member (`WavefunctionGTO::overlap`, or `qvf_set_wavefunction_overlap` from
C). Every QVF validator then compares its diagonal with the self-overlaps that spec
Appendix A.1 gives for the coefficients in `basis.json`. A missing `N_i` divide, a wrong
AO order or a Cartesian shell normalized per component fails with `E_NORMALIZATION`
before any orbital is drawn.

### Effective core potentials

Calculations with the def2 basis sets put effective core potentials (ECPs) on the
elements beyond krypton (def2-ECP), and an ORCA input can assign others. A wavefunction
from such a run describes only the valence electrons, so a consumer needs to know which
cores are missing.

Write one `basis.ecp` entry per ECP atom (spec § 5.3) with:

- `center`
- `n_core_electrons` (28 for iodine with def2-ECP)
- `label` (for example `"def2-ECP"`)
- `projectors`, when a consumer should be able to evaluate the potential itself: the
  local part (`local: true`, labeled with the highest `l`) and the semi-local channels,
  each as the terms `c r^(n−2) exp(−α r²)` of the usual tabulation (`powers` holds the
  `n`)

Also write `n_electrons` (`Σ Z − Σ n_core_electrons − charge`) on the basis. The
occupations must sum to it. Keep `provenance.n_electrons` equal to it. From C,
`qvf_set_wavefunction_ecp_json` takes the entries as a JSON array.

## Spectra

ORCA writes spectra into the output and into dedicated files (`.hess` for
vibrational/IR/Raman; TDDFT blocks for UV/Vis and CD). Parse the columns with
frequencies and intensities, and write the matching `spectra.*` kind:

```cpp
Spectrum ir;
ir.frequencies = /* cm^-1 */;
ir.intensities = /* km/mol */;
w.add_spectrum("spectra.ir", ir);
```

The two arrays must have the same length (spec § 5.4). `frequencies` holds the x axis in
the unit that spec § 4.3 gives for the kind (cm⁻¹ for IR, eV for UV/Vis), even where the
values are energies.

Build the payload as a `qvf::Json` and declare the unit with `x_units` / `y_units` if you
write another unit (UV/Vis in nm, for example), or a kind to which § 4.3 gives no unit
(Raman, ECD, VCD). The same object carries optional `peaks`, `broadening`, and the
`raman` / `uvvis` blocks (`$defs/SpectrumPayload`).

Write `sampling` too:

- `lines` for the sticks of a TDDFT or frequency calculation
- `curve` for a broadened spectrum such as an ESD or `orca_mapspc` curve, with the line
  shape it applied (`voigt` with `fwhm_gaussian` and `fwhm_lorentzian`, or
  `pseudo_voigt` with `eta` and `fwhm`, all full widths)

A RIXS plane is a `spectra.2d` section (provisional; spec § 5.4). The column layouts of
these ORCA 7 files are not yet confirmed against real output.

`spectra.nmr` is an object. Build it as a `qvf::Json` and use the JSON overload of
`add_spectrum`. `$defs/NmrSpectrumPayload` defines the types of its fields (spec § 5.4):

- `isotope`, `reference`, `solvent`
- `chemical_shifts` entries
  `{atom_index, symbol?, isotropic_shift_ppm, anisotropy_ppm?, asymmetry?}`
- `shielding_tensors` entries `{atom_index, tensor (3×3, ppm), isotropic_ppm}`
- `j_couplings` entries `{i, j, value_hz, isotope_i?, isotope_j?}`

Shifts are in ppm relative to `reference`, couplings are in Hz, and atom indices are
0-based.

```cpp
Json nmr = Json::object();
Json shifts = Json::array();
Json cs = Json::object();
cs.set("atom_index", 1).set("symbol", "H").set("isotropic_shift_ppm", 4.6);
shifts.push_back(cs);
Json couplings = Json::array();
Json jc = Json::object();
jc.set("i", 1).set("j", 2).set("value_hz", 7.2)
  .set("isotope_i", "1H").set("isotope_j", "1H");
couplings.push_back(jc);
nmr.set("isotope", "1H").set("reference", "TMS").set("solvent", "chloroform")
   .set("chemical_shifts", shifts).set("j_couplings", couplings);
w.add_spectrum("spectra.nmr", nmr);
```

<a id="epr--the-canonical-spectraepr-kind"></a>

## EPR: the canonical `spectra.epr` kind

EPR has a **canonical** kind, `spectra.epr`, parallel to `spectra.nmr`. A single
`spectrum` member, which is an object, carries the g-tensor, the hyperfine (A) tensors of
the nuclei and the zero-field-splitting (D) tensor. vibe-viewer shows it in a dedicated
panel. Write it like any other spectrum that is an object:

```cpp
Json epr = Json::object();
Json g = Json::object();
g.set("principal", Json::from_doubles({gx, gy, gz})).set("isotropic", g_iso);
epr.set("g_tensor", g);
epr.set("hyperfine", /* array of {atom_index, symbol, isotope, a_iso_mhz, a_tensor_mhz, a_principal_mhz} */);
Json zfs = Json::object();
zfs.set("d_mhz", d_value).set("e_mhz", e_value);
epr.set("zero_field_splitting", zfs);
w.add_spectrum("spectra.epr", epr);           // Python: w.add_spectrum("spectra.epr", payload=epr)
```

Units are fixed: g-values are dimensionless, and hyperfine and zero-field-splitting
parameters are in MHz. `$defs/EprSpectrumPayload` defines the types of the fields
(spec § 5.4):

- `g_tensor` `{matrix (3×3), isotropic, principal}`
- `hyperfine` entries (`atom_index` required)
- `zero_field_splitting` `{d_mhz, e_mhz, tensor_mhz (3×3)}`

Tensors are three rows in the structure's Cartesian frame. The payload is permissive:
every field is optional and unknown keys are allowed, so write whichever subset you
computed.

**When to use the vendor namespace.** `spectra.epr` covers the common g/A/D parameters.
For non-standard data that has *no* canonical kind (a special analysis, an experimental
property), use `x_<vendor>.*` and declare it in the root `extensions` block:

```cpp
Json ext = Json::object();
Json oe = Json::object();
oe.set("version", "1.0").set("critical", false);   // false: viewers may skip it
ext.set("x_orca", oe);
w.set_extensions(ext);
Json members = Json::object();
members.set("data", /* your payload */);
w.add_vendor_section("x_orca.my_property", members, /*critical=*/false);
```

Set `critical: false` unless the section changes how the rest of the file must be
interpreted. When a vendor kind stabilizes across two independent producers, it can be
promoted to canonical through the registry process (spec § 7.5). `spectra.epr` itself was
standardized exactly this way.

## Scalar properties and provenance

```cpp
// atom_properties (Mulliken + Löwdin)
w.add_atom_properties(/*mulliken=*/qM, /*loewdin=*/qL);

// root dipole (Debye) and thermochemistry (Hartree)
Json dip = Json::object();
dip.set("total_debye", mu).set("vector_debye", Json::from_doubles({mx, my, mz}))
   .set("origin", "center_of_mass");
w.set_dipole_moment(dip);

// provenance: method / basis / functional / energy / convergence
Json prov = Json::object();
prov.set("method", "DFT").set("functional", "B3LYP").set("basis", "def2-TZVP")
    .set("scf_converged", true);
Json e = Json::object(); e.set("value", E_total).set("units", "hartree");
prov.set("scf_energy", e);
w.set_provenance(prov);
```

Leave `hostname` out of `provenance`: it is deprecated (spec § 3.2), and
`set_provenance` drops it by default. The `.inp` / `.out` files that you embed in
`run.record` commonly carry absolute paths, user names and node names. Read "Sharing and
sanitisation" in spec § 5.8 before an archive leaves your computer.

<a id="validate-before-you-ship-it"></a>

## Validate every archive

In your CI, run the bundled validator on every archive that your integration produces:

```sh
python python/qvf_reader.py result.qvf
```

It verifies sha256 integrity, binary sizes, unique IDs, reference resolution and (with
`jsonschema` installed) full schema conformance. A run without errors means that any QVF
consumer, including vibe-viewer, will read your file.

## Checklist for an ORCA → QVF integration

- [ ] `structure` from the geometry (Å).
- [ ] `wavefunction.gto` from the GBW, with the normalization flag set correctly
      and AO order permuted into QVF order; the `overlap` member written so the
      validator can check both.
- [ ] `basis.ecp` entries and `n_electrons` when the run used ECPs.
- [ ] `spectra.*` for each spectrum the job produced.
- [ ] `atom_properties`, `bond_orders`, `scf_history` as available.
- [ ] Root `provenance`, `dipole_moment`, `thermochemistry`.
- [ ] `citations` (BibTeX for the level of theory).
- [ ] `run.record` with the verbatim `.inp` + `.out` (`program: "orca"`,
      `program_version` from the output header).
- [ ] EPR (if any) as canonical `spectra.epr` (g-tensor / hyperfine / ZFS).
- [ ] Validate with `qvf_reader.py` in CI.
