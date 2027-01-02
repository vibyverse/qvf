# Introduction to Quantum Chemistry · what can be recovered from QVF?

The [chapter census](../conformance/book/inventory.csv) covers all 83
chapters, including chapters with no indexed archive. The
[requirements matrix](../conformance/book/requirements.csv) separates the
contract from observed behavior and tracks the first verified release.
[Reproduction instructions](../conformance/book/README.md) include public
checks and an optional replay against the source collection.

At book revision `e5a8ae4`, all 4,514 indexed file hashes matched. The
index contains 1,059 QVFs. Scanning the tracked tree extends this to
1,236 v1 archives. Python with schema checks accepted 1,206. In 25 ECP
archives the provenance and basis disagree on the explicit electron
count. In five SCF histories extra iteration keys violate the payload
schema. Preserve these original files and record the reason for rejection.
Use the producer fixes for new results. Do not silently repair archived
energies or loosen the schema.

The read-only replay verifies each rejection against its expected error
code. For the 25 count conflicts, the occupation sums match the explicit
electrons in every basis. The provenance includes the replaced cores.

| System | Files | Electrons before core replacement | Explicit electrons |
|---|---:|---:|---:|
| Au | 6 | 79 | 19 |
| Au₂ | 11 | 158 | 38 |
| Au₄ | 4 | 316 | 76 |
| Cu₄ | 4 | 116 | 76 |

The five rejected histories contain 34 iterations. Temporary projections
keep the standard fields and prefix extra diagnostics with `x_vibeqc_`.
All five projections validate. For four cyclic clusters the supercell
determinant gives 1, 1, 2 and 8 repeats. The atom counts, lattice vectors
and volumes agree. At each iteration, dividing the cyclic energy by the
repeat count recovers the stored per-repeat energy within 1e-10 hartree.

The separate observable audit covers 514 outputs, including 98 correlated
energy sums, 31 sampled gap and occupation checks and seven oscillator
strength checks. Each comparison qualifies only that observable. The
diagnostic ledger covers 118 outputs, including series warnings. Only 38
were classified as unstable references in the book review.

The separate III.20-21 repeats illustrate why SCF convergence and
electronic stability need separate verdicts. All eight restricted
references converged and passed the internal check. All eight failed
the external spin-breaking check. Complex perturbations were untested.
All 16 UHF/MINIX trials report overall stability. Thirteen needed
corrective restarts. Their separate channel fields say
`not_reported`. The zero placeholders in those fields give no evidence
of zero curvature.

For these complete real orbital bases with equal spin counts, solve
`Cαᵀ X = Cβᵀ` using the QVF orbital rows. The occupied
block of X gives the alpha-beta overlap. Subtract its squared Frobenius
norm from the occupied alpha count to recover ⟨S²⟩. Both starting guesses
give the same energy within 1e-8 hartree and spin populations within
0.001 up to a global sign. Yet ⟨S²⟩ ranges from about 0.532 to 0.586, far from the pure
singlet value of zero. The fixed-correction estimate adds the UHF
energy change to the restricted composite total outside the archive.
The UHF SCF energy alone is not an HF-3c total.

The 177 trajectory and reaction-path sections use 170 atom lists and
seven symbol arrays. None has conflicting identities. With redundant
arrays, equal lengths alone cannot establish identity. Python, C++,
JavaScript and Rust compare symbols, atomic numbers and atom objects in
coordinate order. All four reject H paired with atomic number 8, even
within a single atom object. The validators report `E_MEMBER_MALFORMED`
on the metadata. These checks cannot detect a swap of two atoms of the
same element between frames.

In III.8, all 17 silicon strain archives omit `job.spec.kpoints`.
Their resolved settings cover only SCF controls. At zero strain the
structure, job specification and embedded input script are identical
across three meshes. The SCF energies for 8, 27 and 64 samples are
−571.995715, −572.061606 and −572.072851 hartree respectively.
Recover the requested dimensions from the matching TOML file and check
the stored fractional points against the full unshifted grid modulo
reciprocal translations. This works for all 17 cases. A point count
alone cannot identify an axis permutation, a shift or a duplicate.
Reduced meshes need their own symmetry and weight evidence.

For the 98 correlated results, replay matches each QVF digest and
reconstructs the total from the SCF reference and the single correlation
term. The largest difference from the rounded ledger is below 5e-13
hartree. That sum rule applies only to these records. In the new water
MP2 example the opposite-spin and same-spin terms already make up the
correlation energy. Adding all three would count the correction twice.
The H₂ teaching programs agree on the RHF and FCI curves at all eight
separations. Their occupations also agree with twice the squared CI
coefficients in this two-configuration model.

The historical counterpoise fragments store X and zero charge for ghosts,
with the element in separate producer fields. Both masks reproduce the
same twelve ordered sites as the complex. Their real fragments have 50
and 10 electrons. Using isolated monomers gives −0.0157971967028 hartree,
compared with −0.0102058948473 hartree in the full basis. New archives
should retain the element on every ghost as specified in §5.1.

## Scientific coverage and interpretation

| Calculation and example | v1 carriers and current evidence | Limit and independent check |
|---|---|---|
| I.5-13 atoms, ionization, H₂ and water | §§3.2, 3.6, 5.3, 5.7 give charge, multiplicity, SCF energy, orbitals, populations and history. Some teaching programs provide only text or tables. | Recompute differences at matched geometry, charge, reference and basis. Keep unconstrained and constrained solutions separate. Check one-electron bounds and the dissociation limit. |
| I.17-22 reference states, ECP and spin | §5.3 and Appendix A define restricted and spin-resolved coefficients, occupations, spherical and Cartesian ordering and primitive normalization. Triplet CH₂ UHF/6-31G* has 5α, 3β, ⟨S²⟩ 2.01629838 and repeat difference −10⁻¹⁴ Eh. | Check both channel sums, charge and explicit cores before comparing energies. Au₂ has 38 explicit electrons after 120 replaced electrons. For ROHF retain singly occupied levels. Keep fractional occupations and NTO weights distinct. |
| II.3-19 Hamiltonians, fields, DFT and dispersion | §§3.6, 5.9, 5.13, 5.16 distinguish requested functional, energy components, response and decomposition. The water dispersion correction is −0.00035947 Eh. | Add a correction only if absent from the reported total. A ledger of interaction terms cannot substitute for a complete Hamiltonian. Check finite differences and dipole norms. |
| II.20-23 optimization and vibrations | §§5.5, 5.10-11 carry ordered paths, gradients, stress, Hessians, frequencies and displacement conventions. Six zero modes in the water example precede three vibrations. | Check Hessian symmetry and translation, signed imaginary frequencies, mass weighting, normalization, IR and Raman units. Require temperature, pressure or stated standard state and treatment of low modes before comparing free energies (§3.3). |
| II.24-27 correlation, active spaces and instability | GTO natural and localized orbitals, optional overlap and density, spinors and reference energies cover part of the state. H₂ at 3 bohr is unstable in the selected restricted case. | For MO rows check `C* S Cᵀ` = I, trace(PS) and channel traces in the correct basis. The overlap corpus gives 14 electrons. Do not infer CI amplitudes, active-space definitions, correlated density, Fock matrices or relativistic picture from a method label. See [spinors](spinors.md). |
| II.28-31 excited states and fields | §§5.2-5.4, 5.12 cover transition densities, NTO pairs, transition moments, oscillator strengths and spectral sampling. Formaldehyde HF/TDA retains a warning about the reference. | Reconstruct f = 2 ΔE ‖μ‖² / 3 in atomic units for length-gauge lines. Keep assignments, degeneracy and raw lines separate from instrument response and broadening. NMR, EPR and magnetic tensor support need independent examples before claiming book qualification. |
| II.32-33 solvation and III.20 counterpoise | §5.9 already supports solvation. The two dimer job specs, geometries and basis agree despite different solvent inputs. Sidecars distinguish them. §5.1 supports ghost centers. | Refuse automatic replay when solvent cannot be established. Compare complex minus both ghost fragments in the same basis (−0.0102058948473 Eh here). Do not use isolated monomer values for that subtraction. |
| II.34-35 dynamics | §5.5 carries Å, Å/fs, time, temperature, energy, gradients, ensemble and cells. Water CSV pairs NVE totals with NVT temperatures from separate runs. Methanol XYZ stores every fifth 0.5 fs step. | Use times first. 81 saved samples at 2.5 fs give 41 from the midpoint inclusive. They cannot reconstruct full-sample statistics. Maximum water NVE drift at 0.5 fs is 0.0001006748 Eh. Never assign those energies to the NVT coordinates. |
| II.36-37 response and reproducibility | §§3.2-3.6, 5.8-9, 5.13 include software, citations, resources, job and result records. | Check signed field axes, origins, units and response symmetry. Match the computational state before pooling repeated calculations. |
| III.1-9 Si, LiH, diamond, strained cells and chains | §§4.3, 5.1, 5.3.1, 5.6-7 distinguish periodic axes, symmetry, sampled orbitals, band paths and projected DOS. 76 vendor Bloch archives, zero canonical Bloch sections in the census. | For lattice rows A use fractional row coordinates times A and reciprocal rows 2πA⁻ᵀ for a full cell. Check cell multiplicity and reduced weights. The 1, 8 and 27 point Si sampled gaps are 2.589152, 2.547686 and 2.542298 eV. Do not draw a path through these samples. |
| III.10-14 cyclic LiH, quartz, silica and hydrogenated slabs | §5.1 pbc selects physical axes. Four archives carry vendor cyclic clusters. Fixed cutoffs and transverse vacuum matter. The two later clean slab files preserve single points. | Preserve repeat, embedding, site map and cutoffs. A dummy normal is not a periodic repeat. Distinguish smearing width, occupation convention, Fermi reference, internal and electronic free energy. Compare DOS integrals and per-cell quantities with the same weights. |
| III.15 Fe-N and surface scans | §5.2 supports signed and complex fields. §5.3.1 uses positive Bloch phase. The fixed-site example uses Γ, alpha orbital 49 (index 48). | At the same point and gauge, `2 Re(a* b)` is +0.0127508 for alpha and +0.0105004 for beta from the two fragment samples. A common phase cancels. Independent sign flips change the result. The source density grid has a reported quadrature problem. Do not use it as normalization evidence. |
| III.17-21 reactions, adsorption and ions | §§5.5, 5.14 separate a path, annotations and reaction stoichiometry. The F transfer path has nine images and a maximum at index six. | Preserve atom map and path ordering. Require curvature and two endpoints before assigning a saddle. Keep attempts and alternative reference reactions distinct. |
| III.23-24 tubes, clusters and junctions | Structure, cell, named regions, periodic bonds, DOS and vendor transmission cover parts of the workflow. Some attempted sizes have transcripts only. | Compare energy per repeat, diameter, minimum separation and contact geometry. A transport curve needs bias and lead conventions. A failed size or missing endpoint contributes no numerical result. |

## Lab 18 acceptance

Both 15-bohr relaxations exceeded 0.0003 Eh/bohr on the largest free
gradient component. The earlier run lacks its own version banner. The
second reports 0.19.9. Only the clean geometry survives for the historical
slab comparison. The shared rounded clean energy −80.609745 Eh cannot
identify a unique starting structure.

| Series | Hydrated, stripped, water (Eh) | Iterations | Maximum (Eh/bohr) | Diagnostic (kcal/mol) |
|---|---|---:|---:|---:|
| Manual | −85.749703, −80.659489, −5.0705447110 | 81 | 0.0032 | −12.342665 |
| Full | −85.748912, −80.665445, −5.070544 | 73 | 0.0015 | −8.109305 |

Subtract stripped and water from hydrated within each row and multiply
by 627.5094740631. These reproduce displayed inputs, with limited precision.
The later 60-bohr diagnostic near −6.5 has different endpoints and maxima
0.00036 and 0.00037. No subtraction recovers missing coordinates, gradient
vectors or convergence. Keep the 60-bohr clean slabs and the 14 frozen
atoms separate from the missing 15-bohr endpoints.

For a new calculation require the initial and final structures, ordered
atom identities, frozen mask and constraints, per-retained-step coordinates,
energies, dE/dR, cells and any endpoint stress. Match the last step to the
declared result. Check unchanged frozen components, recompute free-component
maximum and RMS against the stated thresholds, and retain the optimizer,
accepted steps, skipped steps, restart, iteration count and actual reason
for stopping. A masked force needs a mask. Do not fill missing gradients
with zeros or repeat the final one.

The nine molecular silanolate trajectories use a different criterion,
maximum **per-atom force norm** ≤ 0.05 eV/Å. All 649 coordinate and
energy pairs agree with ASE. Only the last force arrays have independent
copies in the original QVFs. Reprojecting all saved forces as gradients
and exporting them back through extXYZ tested sign, units and indexing.
This does not validate the slab calculations.

### What the independent slab reruns establish

The III.20-21 diagnostic traces are new calculations. They cannot restore
the historical Lab 18 endpoints. Temporary QVF projections retain 709
frames across five optimizations, including each initial geometry.
Directional probes, Cartesian displacements and endpoint reevaluations
remain separate. The cell repeats every 7.16 Å in x and y. The third
row of 40 bohr is a nonperiodic placeholder. The projections use the
producer’s free-atom list and cutoff in open provenance. These keys
have no standardized v1 interpretation.

All five final maximum free gradient components are below 0.0003
hartree/bohr with their respective settings. Of 249 free Cartesian
components at ±0.0001 bohr, 247 agree with the energy slopes within
1e-6 hartree/bohr. The exceptions are x and y of hydrated H27
(zero-based). The finer probes show a discrepancy when the H27-O18
distance across image (4, 2, 0) crosses the 60 bohr cutoff. At
±0.00001 and ±0.000005 bohr both agree. At a common 60 bohr cutoff
both sodium endpoints exceed the gradient threshold.

With the same hydrated endpoint and molecular water, removing water
before or after hydrated refinement gives −19.21 or −19.27 kcal/mol
respectively after slab relaxation. The latter control starts with the
first 30 atoms of the hydrated endpoint. Keep these diagnostic estimates
distinct from the earlier console subtractions. Local derivative agreement
does not establish cutoff convergence or a unique minimum.

## What still needs a contract?

1. **Retained steps** ([#66](https://github.com/vibyverse/qvf/issues/66)).
   §5.5 names the trajectory kind and stored times. It lacks a common
   step-to-frame map, acceptance, restart segment, free-coordinate mask
   and stopping criterion record. MD also needs integration step, save
   interval, equilibration, thermostat/barostat parameters, seed, separate
   energy series, pressure, collective variables and bias definitions
   where relevant. Test missing and repeated steps before choosing a layout.
2. **Resolved settings and evidence** ([#67](https://github.com/vibyverse/qvf/issues/67)).
   Of 1,236 archives, 1,151 contain job.spec, 1,150 run.record, 970 a
   producer resolved_settings block and 893 a verdict. Preserve requested
   input verbatim where shareable. Separately identify actual software
   revision, Hamiltonian, parameter files, primary and auxiliary bases,
   ECP, corrections, solvent, relativity, charge/spin/state, guess,
   thresholds, grids, k sampling, smearing, seeds and effective defaults.
   Specify units and content identifiers. Method names alone fail the
   dimer test. Open producer metadata has no common equivalence rule.
3. **Independent outcomes** (#67). Retain scheduler exit and artifact
   completion separately from run_status, SCF, optimization, stability,
   parameter convergence and external scientific review. For stability
   identify restricted/unrestricted reference, internal/external channel,
   real/complex perturbation, lowest eigenvalue and unit, solver budget,
   residual and stop reason. Distinguish stable, unstable, unchecked,
   inconclusive, unsupported and inapplicable. A reviewer owns suitability
   for a stated purpose. Missing information leaves the question open.
4. **Related runs** (#67). Use local references and job sets within an
   archive. Pilot an external collection for cross-archive links. Bind
   each role to immutable archive digest, local section id, ordered geometry
   digest, state and resolved settings digest. Record parent attempt,
   allowed differences and atom map. Reject stale hashes, duplicate roles,
   ambiguous maps and undeclared differences before arithmetic. A stripped
   slab explicitly removes mapped water atoms. Solvation pairs change the
   environment only. Keep the equation, coefficients, units and uncertainty
   with the derived result. Leave each input independently readable.
5. **Electronic evidence** ([#68](https://github.com/vibyverse/qvf/issues/68)).
   Standardized periodic overlap and Hamiltonian blocks, correlated
   amplitudes and embedding conventions require producer use cases.
   Do not promote a vendor layout on the strength of a book or a conversion.
   Keep the provisional status and require independent implementations,
   phase checks and governance review.

The solvent omission, missing intermediate gradients, missing trajectory
kind, ECP conflicts and SCF iteration keys need producer adoption of
existing rules. Historical loss cannot be fixed in a reader. No schema,
registry or format change follows from this census.

## Results of the three focused checks

* **Retained steps (#66).** The external selection binds atom order and
  constraints to the archive digest. Step 5 was rejected. Step 12 appears
  twice across a restart. The largest free gradient component is 0.0015
  hartree/bohr against a 0.0003 target. The step limit ended the run.
  For MD, explicit times and producer settings identify missing step 10.
* **Matched calculations (#67).** A synthetic water and slab collection
  checks the three attempts before subtraction. A new hash cannot repair
  a mismatched series, geometry, spin or cutoff. Process exit and SCF
  success leave external review undecided. In the archived triplet, the
  solver used 20 matrix-vector products. Both stability channels are
  unreported despite the overall stable verdict and numeric placeholders.
* **Periodic reconstruction (#68).** The LiH coefficients reproduce the
  identity metric to 1e-6 with the 20 bohr center-pair cutoff. Extending
  the lattice sum changes the largest overlap element by 0.001653 and
  gives a maximum orthonormality residual of 0.013636. This reproduces
  the source truncation warning. Convergence remains unqualified.
  For relaxed Fe-N the alpha and beta cross terms are +0.0129362 and
  +0.0106112. The two-coordinate relaxation lowers electronic free energy
  by 0.0009212929 hartree. The stored SCF energy is internal energy.
  The unrestricted vendor restart holds spin densities only. The companion
  orbitals lack a k label. For each geometry and spin, the density rebuilt
  from those orbitals matches only the Γ block within 1e-8 per element.
  Keep this numerical inference separate from a producer-declared link.

The selection and collection are external examples. Neither defines
a v1 field or establishes agreement between independent implementations.

## Producer and consumer replay

The [optional cross-project checks](../conformance/book/README.md#cross-project-replay)
use separate runtimes. Results below apply to the tested versions only.

| Exchange | Observed result |
|---|---|
| III.20-21 stability trials to Viewer cd23ca02 | Viewer reads all eight restricted verdicts. Projecting occupied beta orbitals into the virtual alpha space reproduces all 16 UHF ⟨S²⟩ values within 1e-7. |
| Python job preparation to vibe-qc 0.19.15 | An explicit 2 × 3 × 4 request reaches the periodic runner arguments in axis order. This checks request handling only. It does not establish what a subsequent result archive records. |
| vibe-qc 0.19.15 to QVF to Viewer cd23ca02 | A synthetic failed optimization with an explicitly supplied CPCM water request retains exit 1, all four frames and the solvent after repacking. SCF and geometry verdicts remain absent. The installed producer drops the solvent when constructing rerun arguments. Verify rerun arguments before executing a job (#2957). |
| vibe-qc development bc30ca34d to QVF to Viewer cd23ca02 | The explicit water request reaches the rerun arguments. No calculation was launched. A synthetic LiH archive gives two explicit electrons in provenance, basis and occupations. Viewer retains the extra SCF diagnostics, including zero mixing. |
| vibe-qc development f496ba9d3 | The water rerun arguments retain the solvent. For both Fe geometries the companion checker leaves an absent k label unknown. Given a reciprocal equivalent of Γ in memory, it finds the matching block after reordering and detects a 0.001 perturbation in the beta density (#2987). |
| QVF to Viewer cd23ca02 | The summary distinguishes failed optimization from converged SCF. The external selection and raw members recover the restart, changing cells and gradients. The renderer keeps 0, 2.5 and 7.5 fs. The raw reader returns binary energies but the plot omits them (Viewer #543). |
| Two-site chain to Viewer cd23ca02 | The 101-point path uses the site energy as zero. The DOS uses a separate 1024-point full-zone mesh and a 0.08 eV Gaussian width. The projection chooses midgap at 10/99 eV as the Fermi reference. After restoring the site-energy scale, both bands and all 1001 DOS samples agree with the archived curves within 1e-11 in eV and states/eV respectively. The DOS integrates to four states per cell. |
| QVF extXYZ round trip and ASE readback | The converter preserves saved times with the explicit extXYZ key `time_fs`. A missing frame leaves a gap. |
| PySCF 2.14.0 adapter to Viewer cd23ca02 | Complex fields agree within 1e-8 at five points per orbital for both spins and bands at fractional k = ±1/4. The frozen chain also passes the band-axis and spin check. The original Si meshes reproduce all three sampled gaps and 28 electrons. |

Synthetic adapter checks and vendor restart layouts cannot establish
a full release cycle of independent production use. Keep the canonical
Bloch kind provisional under the existing promotion rules.

## Compatibility and adoption

| Participant | Evidence | Next acceptance |
|---|---|---|
| Python QVF | f2c39cc checks JSON extents and exports binary energies ([#65](https://github.com/vibyverse/qvf/issues/65)). | Qualify a released toolkit with the same tests. |
| C++/C, JS, Rust | 4544b11 rejects six trajectory and reaction path count mismatches in C++, JS and Rust. | Check released consumers with missing steps and restart boundaries. |
| vibe-qc | 0.19.15 originals. Producer issues 2091 and 2116 cover count and history defects, 2957 solvent, 2988 gradients. | Verify new writes with a released pin and the same numerical cases. Retain the old classifications. |
| vibe-viewer | Source cd23ca02, schema pin 0.12.4. Restricted LiH original and projected §5.3.1 arrays agree exactly. Orbital sample maximum difference zero. | Verify plot support, mesh labels and convergence indicators in a released build (Viewer 542, 538). |
| vibe-sketcher | Source 0e200c02 checks a minimum 0.10 writer. Import verification tracked in Sketcher 555. | Exercise a large unused grid and geometry return with reordered equal elements and explicit map. |
| vibe-scheduler | Queue contract separates submission and artifact transport. Scheduler 464 tracks failed attempts. | Match attempt and artifact digests through retries without publishing rejected results. |
| Calculation, figure and editorial review | Original logs, sidecars, ledgers and independent repeats. | Require rounded table replay and portable scene recipes. Preserve historical qualifications. |

Keep scientific grids, origin, voxel vectors, endpoint rules, units,
normalization, orbital and fragment identity, atom map and structure
reference with the data. Keep camera, clipping, color, isovalue, lighting
and publication layout in portable recipes, with optional §3.4 hints.
Compare scalar, vector and complex fields numerically before rendering.

At revision `ed71271` one local Python scan validated 635,901,799 packed bytes in about 55 s
(sum of per-file elapsed times, no cold-cache claim). The largest archived
slab file was 128,384,758 bytes with a 137,025,756-byte density member.
Use manifest-level inspection for discovery and selective or streamed
member reads for analysis. Full validation still has to read the data.
Benchmark peak memory and sustained streaming before any storage change.

For the next toolkit, retain format 1 and the existing schema, exercise
#65 on the candidate and keep #66-67 as compatibility work. For Phase 4
use [#1](https://github.com/vibyverse/qvf/issues/1) and #68 to qualify
consumers. Follow [governance](../GOVERNANCE.md#vendor--canonical-promotion)
for extensions. Record tagged toolkit, schema revision, producer and
consumer versions independently after verification. Family consumers pin
one released tag and use byte-identical files. No adoption is implied by
a successful source check.
