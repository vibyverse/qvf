//! Typed kinds (`qvf::kinds`, generated from the schema `$defs`): every
//! section of every archive of the positive and legacy corpora decodes with
//! the model of its kind, writes back through the model, and the rewritten
//! archive holds the same section fields, payloads, tensors and opaque bytes,
//! decodes to an equal model and validates without errors.

use std::path::{Path, PathBuf};

use qvf::kinds::{
    AnyKind, DiffractionPowder, DiffractionReflections, ElectrochemistryImpedance, ElectrochemistrySeries, ExcitedStates,
    PoresNetwork, PoresSizeDistribution, PoresSummary, PropertiesMagnetic, Spectra2D, SpectraGeneric, SpectraIR, SpectraNMR,
    SpectraUVVis, SpectraXAS, Structure, Trajectory, VolumeDensity, WavefunctionGTO,
};
use qvf::{validate_bytes, Code, Reader, Section, Severity, Source, TypedKind, ValidateOptions, Writer, WriterOptions};
use serde_json::{Map, Value};

fn corpus(dir: &str) -> Vec<PathBuf> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../conformance").join(dir);
    let mut out: Vec<PathBuf> = std::fs::read_dir(&root)
        .unwrap_or_else(|e| panic!("{}: {e}", root.display()))
        .map(|e| e.unwrap().path())
        .filter(|p| p.extension().is_some_and(|x| x == "qvf"))
        .collect();
    out.sort();
    out
}

fn archive(name: &str) -> Reader {
    Reader::open(Path::new(env!("CARGO_MANIFEST_DIR")).join("../conformance/corpus").join(name)).unwrap()
}

/// JSON equality with numbers compared as values: a typed `f64` field writes
/// the integer `2` back as `2.0`.
fn same_json(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Number(x), Value::Number(y)) => x.as_f64() == y.as_f64(),
        (Value::Array(x), Value::Array(y)) => x.len() == y.len() && x.iter().zip(y).all(|(p, q)| same_json(p, q)),
        (Value::Object(x), Value::Object(y)) => {
            x.len() == y.len() && x.iter().all(|(k, v)| y.get(k).is_some_and(|w| same_json(v, w)))
        }
        _ => a == b,
    }
}

fn fields(section: Section<'_>) -> Value {
    let mut map = section.raw.clone();
    map.remove("members");
    Value::Object(map)
}

/// Copy a vendor section member by member (it has no typed model).
fn copy_raw(reader: &Reader, section: Section<'_>, w: &mut Writer<Vec<u8>>) {
    let mut map = section.raw.clone();
    for key in ["id", "kind", "members"] {
        map.remove(key);
    }
    w.add_section(section.id, section.kind, map).unwrap();
    for (role, spec) in section.members() {
        let spec = spec.as_object().unwrap();
        match spec.get("format").and_then(Value::as_str) {
            Some("json") => drop(w.add_json(section.id, role, &reader.read_json(section.id, role).unwrap()).unwrap()),
            _ if spec.contains_key("dtype") => {
                let t = reader.read_tensor(section.id, role).unwrap();
                qvf::typed::put_tensor(w, section.id, role, &t).unwrap();
            }
            _ => {
                let mt = spec.get("media_type").and_then(Value::as_str);
                drop(w.add_opaque(section.id, role, &reader.read_bytes(section.id, role).unwrap(), mt).unwrap())
            }
        }
    }
}

/// Decode every section, write it back through its model and return the
/// rewritten archive with the decoded models.
fn rewrite(reader: &Reader) -> (Vec<u8>, Vec<AnyKind>) {
    let m = reader.manifest().as_object().unwrap();
    let src = m["source"].as_object().unwrap();
    let text = |k: &str| src.get(k).and_then(Value::as_str).unwrap_or("").to_owned();
    let source = Source::new(text("program"), text("version")).with_calculation(text("calculation"));
    let options = WriterOptions { created_utc: false, ..WriterOptions::default() };
    let mut w = Writer::with_options(Vec::new(), source, options).unwrap();
    for (key, value) in m {
        if !["qvf_version", "schema_uri", "byte_order", "source", "sections"].contains(&key.as_str()) {
            w.set_root(key, value.clone()).unwrap();
        }
    }
    let mut models = Vec::new();
    for section in reader.sections() {
        match AnyKind::from_section(reader, section) {
            Ok(Some(model)) => {
                assert_eq!(model.kind(), section.kind);
                assert_eq!(model.id(), section.id);
                model.to_writer(&mut w).unwrap_or_else(|e| panic!("{}: write: {e}", section.id));
                models.push(model);
            }
            Ok(None) => copy_raw(reader, section, &mut w),
            Err(e) => panic!("section {:?} ({}): {e}", section.id, section.kind),
        }
    }
    (w.finish().unwrap(), models)
}

fn check_same(a: &Reader, b: &Reader) -> Result<(), String> {
    let (sa, sb) = (a.sections(), b.sections());
    if sa.len() != sb.len() {
        return Err(format!("{} sections became {}", sa.len(), sb.len()));
    }
    for (x, y) in sa.iter().zip(&sb) {
        if !same_json(&fields(*x), &fields(*y)) {
            return Err(format!("section {:?}: fields {} became {}", x.id, fields(*x), fields(*y)));
        }
        let roles: Vec<&String> = x.members().keys().collect();
        if roles != y.members().keys().collect::<Vec<_>>() {
            return Err(format!("section {:?}: member roles changed", x.id));
        }
        for role in roles {
            let spec: &Map<String, Value> = x.members()[role].as_object().unwrap();
            let same = match spec.get("format").and_then(Value::as_str) {
                Some("json") => same_json(&a.read_json(x.id, role).unwrap(), &b.read_json(y.id, role).unwrap()),
                _ if spec.contains_key("dtype") => a.read_tensor(x.id, role).unwrap() == b.read_tensor(y.id, role).unwrap(),
                _ => {
                    a.read_bytes(x.id, role).unwrap() == b.read_bytes(y.id, role).unwrap()
                        && spec.get("media_type") == y.members()[role].get("media_type")
                }
            };
            if !same {
                return Err(format!("section {:?} member {role:?} changed", x.id));
            }
        }
    }
    Ok(())
}

#[test]
fn corpus_round_trips_through_typed_models() {
    let mut archives = corpus("corpus");
    archives.extend(corpus("legacy"));
    let (mut sections, mut failures) = (0, Vec::new());
    for path in &archives {
        let name = path.file_name().unwrap().to_string_lossy().into_owned();
        let reader = Reader::open(path).unwrap_or_else(|e| panic!("{name}: {e}"));
        let (bytes, models) = rewrite(&reader);
        sections += models.len();
        let report = validate_bytes(bytes.clone(), &ValidateOptions::default());
        let errors: Vec<_> = report.findings.iter().filter(|f| f.severity == Severity::Error).map(|f| f.code.as_str()).collect();
        if !errors.is_empty() {
            failures.push(format!("{name}: rewritten archive has errors {errors:?}"));
            continue;
        }
        let again = Reader::from_bytes(bytes, qvf::Limits::default()).unwrap();
        if let Err(e) = check_same(&reader, &again) {
            failures.push(format!("{name}: {e}"));
            continue;
        }
        for model in &models {
            let decoded = again.get_any(model.id()).unwrap().unwrap();
            if &decoded != model {
                failures.push(format!("{name}: section {:?} decodes differently after the rewrite", model.id()));
            }
        }
    }
    println!("typed round trip: {} archives, {sections} typed sections", archives.len());
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}

#[test]
fn structure_and_restricted_wavefunction() {
    let r = archive("tddft.qvf");
    let mol = r.sections_of("structure")[0].id.to_owned();
    let s: Structure = r.get(&mol).unwrap();
    assert!(!s.structure.atoms.is_empty());
    assert_eq!(s.structure.atoms[0].position.len(), 3);
    let wf_id = r.sections_of("wavefunction.gto")[0].id.to_owned();
    let wf: WavefunctionGTO = r.get(&wf_id).unwrap();
    let c = wf.mo_coefficients.as_ref().expect("restricted coefficients");
    assert_eq!(c.shape.len(), 2);
    assert!(wf.mo_coefficients_alpha.is_none());
    assert!(!wf.basis.shells.is_empty());
    assert_eq!(wf.mo_metadata.energies.as_ref().map(Vec::len), Some(c.shape[0]));
    let states: ExcitedStates = r.get(r.sections_of("excited_states")[0].id).unwrap();
    assert!(!states.states.states.is_empty());
}

#[test]
fn unrestricted_wavefunction() {
    let r = archive("nto_unrestricted.qvf");
    let wf = r
        .sections_of("wavefunction.gto")
        .into_iter()
        .map(|s| r.get::<WavefunctionGTO>(s.id).unwrap())
        .find(|w| w.mo_coefficients_alpha.is_some())
        .expect("an unrestricted wavefunction");
    assert!(wf.mo_coefficients.is_none());
    let (a, b) = (wf.mo_coefficients_alpha.unwrap(), wf.mo_coefficients_beta.unwrap());
    assert_eq!(a.shape[1], b.shape[1]);
}

#[test]
fn volumes_spectra_and_trajectory() {
    let r = archive("volume_density.qvf");
    let id = r.sections_of("volume.density")[0].id.to_owned();
    let v: VolumeDensity = r.get(&id).unwrap();
    let n: usize = v.grid.shape.iter().map(|&x| x as usize).product();
    assert_eq!(v.data.len(), n);
    let any = r.get_volume(&id).unwrap();
    assert_eq!((any.kind.as_str(), &any.grid, &any.data), ("volume.density", &v.grid, &v.data));
    assert_eq!(r.get::<Structure>(&id).unwrap_err().code, Code::E_KIND_UNKNOWN);
    assert_eq!(r.get::<Structure>("no-such-id").unwrap_err().code, Code::E_REF_UNRESOLVED);

    let r = archive("spectra_ir.qvf");
    let ir: SpectraIR = r.get(r.sections_of("spectra.ir")[0].id).unwrap();
    assert_eq!(SpectraIR::KIND, "spectra.ir");
    assert!(ir.spectrum.extra.is_empty() || !ir.spectrum.extra.contains_key("x"));
    let r = archive("nmr.qvf");
    let nmr: SpectraNMR = r.get(r.sections_of("spectra.nmr")[0].id).unwrap();
    assert!(!nmr.fields.id.is_empty());

    let r = archive("trajectory.qvf");
    let t: Trajectory = r.get(r.sections_of("trajectory")[0].id).unwrap();
    assert_eq!(t.coords.shape.len(), 3);
    assert_eq!(t.coords.shape[2], 3);
}

/// Powder diffraction (spec § 5.17): the typed pattern and reflection table.
#[test]
fn diffraction_patterns_and_reflections() {
    let r = archive("diffraction_powder_comparison.qvf");
    let measured: DiffractionPowder = r.get("powder_measured").unwrap();
    assert_eq!(measured.pattern.origin, "measured");
    assert_eq!(measured.pattern.axis.quantity, "two_theta");
    assert_eq!(measured.pattern.x.len(), measured.pattern.intensities.len());
    let lines = measured.pattern.radiation.lines.as_ref().unwrap();
    assert_eq!((lines[0].wavelength_angstrom, lines[1].relative_intensity), (1.5406, Some(0.5)));
    assert!(measured.pattern.source.is_some() && measured.pattern.calculation.is_none());
    let calculated: DiffractionPowder = r.get("powder_calculated").unwrap();
    assert_eq!((calculated.pattern.origin.as_str(), calculated.pattern.axis.quantity.as_str()), ("calculated", "q"));
    let profile = calculated.pattern.calculation.unwrap().profile.unwrap();
    assert_eq!((profile.function.as_str(), profile.eta, profile.fwhm_deg), ("pseudo_voigt", Some(0.5), Some(0.1)));

    let table: DiffractionReflections = r.get("reflections").unwrap();
    assert_eq!(DiffractionReflections::KIND, "diffraction.reflections");
    assert_eq!(table.fields.structure_ref, "structure");
    assert_eq!(table.reflections.basis.cell, "structure");
    let rows = &table.reflections.reflections;
    let row = |hkl: [i64; 3]| rows.iter().find(|x| x.hkl == hkl).unwrap();
    assert_eq!(row([1, 0, 0]).extinct, Some(true));
    assert_eq!(row([1, 1, 1]).two_theta_deg.as_ref().unwrap().len(), 2);
    assert!(row([5, 1, 1]).group.is_some() && row([5, 1, 1]).group == row([3, 3, 3]).group);
    assert_eq!(row([2, 0, 0]).group, None);

    let r = archive("diffraction_neutron_transformed.qvf");
    let table: DiffractionReflections = r.get("reflections_primitive").unwrap();
    assert_eq!(table.reflections.basis.cell, "transformed");
    assert_eq!(table.reflections.basis.transformation.unwrap()[0], [0.0, 0.5, 0.5]);
    assert!(table.reflections.radiation.lines.is_none());
    assert!(table.reflections.reflections.iter().all(|x| x.two_theta_deg.is_none()));
}

/// Pore analysis (spec § 5.18): the typed summary, network and size distribution.
#[test]
fn pore_summaries_networks_and_distributions() {
    let r = archive("pores_channels_hexagonal.qvf");
    let summary: PoresSummary = r.get("summary").unwrap();
    assert_eq!(PoresSummary::KIND, "pores.summary");
    assert_eq!(summary.fields.structure_ref, "structure");
    assert_eq!(summary.summary.structure_sha256.as_ref().map(String::len), Some(64));
    assert_eq!(summary.summary.probe.radius_angstrom, 1.82);
    assert_eq!(summary.summary.method.type_, "voronoi");
    let d = summary.summary.diameters.unwrap();
    assert!(d.largest_free_angstrom < d.largest_included_angstrom);
    assert_eq!(d.largest_included_along_free_path_angstrom, d.largest_included_angstrom);
    let volumes = summary.summary.volumes.unwrap();
    assert_eq!((volumes[1].definition.as_str(), volumes[1].region.as_str()), ("probe_centre", "accessible"));
    assert!(volumes[1].volume_cm3_per_g.is_some() && volumes[1].density_g_per_cm3.is_some());

    let network: PoresNetwork = r.get("network").unwrap();
    let edges = &network.network.edges;
    assert_eq!((edges[1].nodes, edges[1].image), ([0, 1], [-1, 0, 0]));
    assert_eq!((edges[3].nodes, edges[3].image), ([0, 0], [0, 0, 1]));
    assert_eq!(network.network.systems.as_ref().unwrap()[0].dimensionality, 3);
    let histogram: PoresSizeDistribution = r.get("psd_histogram").unwrap();
    assert_eq!(histogram.distribution.convention, "histogram");
    assert!(histogram.distribution.bin_width_angstrom.is_some());
    assert_eq!(histogram.distribution.diameters_angstrom.len(), histogram.distribution.values.len());
    let cumulative: PoresSizeDistribution = r.get("psd_cumulative").unwrap();
    assert_eq!(cumulative.distribution.bin_width_angstrom, None);

    let r = archive("pores_blocked_cavities.qvf");
    let blocked: PoresNetwork = r.get("network_blocked").unwrap();
    let probe = 2.0 * blocked.network.probe.radius_angstrom;
    assert_eq!(blocked.network.systems.as_ref().unwrap()[0].dimensionality, 2);
    assert!(blocked.network.edges[0].window_diameter_angstrom.unwrap() > probe);
    assert!(blocked.network.edges[4].window_diameter_angstrom.unwrap() < probe);
    let cavities: PoresNetwork = r.get("network_cavities").unwrap();
    assert!(cavities.network.systems.as_ref().unwrap().iter().all(|s| s.dimensionality == 0));
    assert_eq!(cavities.network.nodes[1].system, Some(1));
    assert_eq!(cavities.network.edges[2].unresolved, Some(true));
    let partial: PoresSummary = r.get("summary_partial").unwrap();
    let d = partial.summary.diameters.unwrap();
    assert!(d.largest_included_angstrom.is_some() && d.largest_free_angstrom.is_none());
    assert!(partial.summary.volumes.is_none() && partial.summary.surface_areas.is_none());
}

/// Electrochemistry (spec § 5.19): the typed series and impedance spectrum.
#[test]
fn electrochemical_series_and_impedance_spectra() {
    let r = archive("electrochemistry_voltammogram_measured.qvf");
    let cv: ElectrochemistrySeries = r.get("cv_rhe").unwrap();
    assert_eq!(ElectrochemistrySeries::KIND, "electrochemistry.series");
    assert_eq!((cv.series.origin.as_str(), cv.series.technique.as_deref()), ("measured", Some("cyclic_voltammetry")));
    assert_eq!(cv.series.axis.quantity, "potential");
    assert_eq!(cv.series.value.quantity, "current_density");
    assert_eq!(cv.series.value.sign_convention.as_deref(), Some("anodic_positive"));
    assert_eq!(cv.series.value.normalization.as_ref().unwrap().basis, "geometric_area");
    assert_eq!((cv.series.x.len(), cv.series.y.len()), (81, 81));
    assert!(cv.series.y[20] > 0.0 && cv.series.y[60] < 0.0);
    let reference = cv.series.reference.as_ref().unwrap();
    assert_eq!(reference.electrode, "rhe");
    assert_eq!(reference.converted_from.as_ref().unwrap().electrode, "ag_agcl");
    let conditions = cv.series.conditions.as_ref().unwrap();
    // A number, an explicit unknown (null) and a condition that is not stated.
    assert_eq!(conditions.ph, Some(Some(7.0)));
    assert_eq!(conditions.analyte_concentration_mol_per_l, Some(None));
    assert_eq!(conditions.rotation_rate_rpm, Some(Some(0.0)));
    assert_eq!(cv.series.settings.as_ref().unwrap().scan_rate_v_per_s, Some(Some(0.05)));
    assert!(cv.series.source.is_some() && cv.series.calculation.is_none());
    let transient: ElectrochemistrySeries = r.get("transient").unwrap();
    assert_eq!((transient.series.axis.quantity.as_str(), transient.series.value.quantity.as_str()), ("time", "current"));
    assert_eq!(transient.series.conditions.as_ref().unwrap().ph, Some(None));
    assert_eq!(transient.series.conditions.as_ref().unwrap().solvent, None);

    let r = archive("electrochemistry_peak_potential_ph.qvf");
    let peak: ElectrochemistrySeries = r.get("peak_potential").unwrap();
    let equilibrium: ElectrochemistrySeries = r.get("equilibrium_potential").unwrap();
    assert_eq!(peak.series.value.potential_kind.as_deref(), Some("peak"));
    assert_eq!(equilibrium.series.value.potential_kind.as_deref(), Some("equilibrium"));
    assert_eq!((peak.series.origin.as_str(), equilibrium.series.origin.as_str()), ("measured", "calculated"));
    assert_eq!(peak.series.reference.as_ref().unwrap().filling_solution.as_deref(), Some("3 M KCl"));
    assert_eq!(equilibrium.fields.structure_ref.as_deref(), Some("structure_adsorbate"));
    let fit = &peak.series.fits.as_ref().unwrap()[0];
    assert_eq!((fit.model.as_str(), fit.origin.as_str(), fit.parameters.len()), ("linear", "producer", 2));
    assert_eq!((fit.range.min, fit.range.max), (Some(2.7), Some(9.0)));
    assert!(fit.parameters[0].value < 0.0 && fit.parameters[0].unit == "V/pH");
    let placed = equilibrium.series.calculation.unwrap().potential_reference.unwrap();
    assert_eq!((placed.model.as_str(), placed.absolute_potential_v), ("absolute_potential", Some(4.44)));

    let r = archive("electrochemistry_impedance.qvf");
    let fitted: ElectrochemistryImpedance = r.get("impedance_fitted").unwrap();
    assert_eq!(ElectrochemistryImpedance::KIND, "electrochemistry.impedance");
    assert_eq!(fitted.impedance.impedance.imaginary_convention, "minus_im_z");
    assert_eq!(fitted.impedance.frequencies_hz.len(), fitted.impedance.z_imaginary.len());
    assert!(fitted.impedance.z_imaginary.iter().all(|v| *v > 0.0));
    let circuit = &fitted.impedance.fits.as_ref().unwrap()[0];
    assert_eq!(circuit.circuit.as_deref(), Some("R(C(RW))"));
    assert_eq!(circuit.parameters[3].fixed, Some(true));
    let model: ElectrochemistryImpedance = r.get("impedance_model").unwrap();
    assert_eq!(model.impedance.impedance.imaginary_convention, "im_z");
    assert!(model.impedance.z_imaginary.iter().all(|v| *v < 0.0));
    assert!(model.impedance.fits.is_none() && model.impedance.perturbation.is_none());
    // The two sections hold one circuit: -Z'' in ohm, and Z'' times 0.5 cm².
    assert!((fitted.impedance.z_imaginary[15] + 2.0 * model.impedance.z_imaginary[15]).abs() < 1e-5);
    let digitized: ElectrochemistryImpedance = r.get("impedance_digitized").unwrap();
    assert_eq!(digitized.impedance.perturbation.unwrap().amplitude_v, Some(None));
    assert_eq!(digitized.impedance.source.unwrap().digitized, Some(true));
}

/// Spectrum sampling, line shapes and two-dimensional spectra (spec § 5.4): the typed fields of a
/// sampled curve, a histogram and a cut, and the typed `spectra.2d` plane.
#[test]
fn sampled_spectra_and_planes() {
    let r = archive("spectrum_sampling_vibronic.qvf");
    let total: SpectraUVVis = r.get("abs_total").unwrap();
    assert_eq!(total.spectrum.sampling.as_deref(), Some("curve"));
    assert_eq!(total.fields.component.as_deref(), Some("total"));
    let b = total.spectrum.broadening.as_ref().unwrap();
    assert_eq!((b.type_.as_str(), b.eta), ("pseudo_voigt", Some(0.35)));
    let lines: SpectraUVVis = r.get("abs_lines").unwrap();
    let v = lines.spectrum.broadening.as_ref().unwrap();
    assert_eq!((v.type_.as_str(), v.fwhm_gaussian, v.fwhm_lorentzian), ("voigt", Some(700.0), Some(300.0)));

    let sigma: SpectraGeneric = archive("spectrum_sigma_profile.qvf").get("sigma_profile").unwrap();
    assert_eq!(sigma.spectrum.sampling.as_deref(), Some("histogram"));
    assert_eq!(sigma.spectrum.y_units.as_deref(), Some("angstrom2"));

    let r = archive("spectra_2d_rixs_planes.qvf");
    assert_eq!(Spectra2D::KIND, "spectra.2d");
    let plane: Spectra2D = r.get("rixs_interference").unwrap();
    assert_eq!(plane.fields.component.as_deref(), Some("interference"));
    assert_eq!(plane.metadata.y_axis.quantity, "energy_transfer");
    assert_eq!(plane.metadata.x_axis.energy_shift_ev, Some(-2.5));
    assert_eq!(plane.intensities.shape, vec![plane.x.shape[0], plane.y.shape[0]]);
    assert!(plane.intensities.to_f64_vec().iter().any(|v| *v < 0.0)); // signed
    let total: Spectra2D = r.get("rixs_total").unwrap();
    let direct: Spectra2D = r.get("rixs_direct").unwrap();
    let (t, d, i) = (total.intensities.to_f64_vec(), direct.intensities.to_f64_vec(), plane.intensities.to_f64_vec());
    assert!(t.iter().zip(&d).zip(&i).all(|((t, d), i)| (t - d - i).abs() < 1e-9));
    let cut: SpectraXAS = r.get("cut_integrated").unwrap();
    let c = cut.spectrum.cut.as_ref().unwrap();
    assert_eq!((c.plane_ref.as_str(), c.fixed_axis.as_str(), c.type_.as_str()), ("rixs_total", "y", "integrated"));
    assert_eq!(c.at_ev, None);
}

/// Magnetic properties (spec § 5.13): the typed magnetizability and its parts.
#[test]
fn magnetizability_with_named_parts() {
    let r = archive("properties_magnetic.qvf");
    assert_eq!(PropertiesMagnetic::KIND, "properties.magnetic");
    let giao: PropertiesMagnetic = r.get("magnetic_giao").unwrap();
    let m = &giao.properties.magnetizability;
    assert_eq!((m.gauge.as_str(), m.tensor_form.as_str()), ("giao", "symmetrized"));
    assert!(m.diamagnetic.is_none() && m.paramagnetic.is_none());
    let (e, q) = (m.explicit.unwrap(), m.response.unwrap());
    for i in 0..3 {
        for j in 0..3 {
            assert!((e[i][j] + q[i][j] - m.tensor[i][j]).abs() < 1e-12);
        }
    }
    let common: PropertiesMagnetic = r.get("magnetic_common_origin").unwrap();
    let c = &common.properties.magnetizability;
    assert_eq!((c.gauge.as_str(), c.tensor_form.as_str()), ("common_origin", "raw"));
    assert!(c.diamagnetic.is_some() && c.explicit.is_none());
}
