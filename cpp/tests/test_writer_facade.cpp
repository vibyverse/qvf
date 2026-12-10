// Focused WP-42 coverage. Scratch archives live in the build directory.
// License: Apache-2.0.
#include "qvf/editor.hpp"
#include "qvf/kinds/all.hpp"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <limits>
#include <set>
using namespace qvf;
namespace {
int failed = 0;
void check(bool ok, const char* text) { if (!ok) { ++failed; std::cerr << "FAIL " << text << '\n'; } }
template<class F> bool throws(F&& f) { try { f(); } catch (const std::exception&) { return true; } return false; }
std::vector<uint8_t> bytes(const std::string& p) {
    std::ifstream in(p, std::ios::binary); return {std::istreambuf_iterator<char>(in), {}};
}
bool same_json(const Json& a,const Json& b) {
    if(a.is_number() && b.is_number()) return a.as_double()==b.as_double();
    if(a.type()!=b.type())return false;
    if(a.is_object()) {
        if(a.items().size()!=b.items().size())return false;
        for(const auto& kv:a.items())if(!b.has(kv.first)||!same_json(kv.second,b.at(kv.first)))return false;
        return true;
    }
    if(a.is_array()) {
        if(a.elements().size()!=b.elements().size())return false;
        for(size_t i=0;i<a.elements().size();++i)if(!same_json(a.elements()[i],b.elements()[i]))return false;
        return true;
    }
    return a.dump(0)==b.dump(0);
}
kinds::Structure structure() {
    kinds::Structure s;
    kinds::StructureAtom a; a.symbol="H"; a.position={0,0,0}; a.atomic_number=1;
    s.structure.atoms.push_back(a); a.position[2]=0.74; s.structure.atoms.push_back(a);
    s.fields.charge=0; s.fields.multiplicity=1;
    s.structure.extra["x_note"]="preserved"; return s;
}
void add_sample(Writer& w, const std::vector<double>& data) {
    w.set_auto_metadata(false); w.add(structure());
    kinds::VolumeDensity volume; volume.grid.origin={0,0,0};
    volume.grid.voxel_vectors={{{1,0,0},{0,1,0},{0,0,1}}};
    volume.grid.shape={1,1,static_cast<int64_t>(data.size())};
    volume.data=TensorView(data.data(),DType::Float64,{1,1,static_cast<int64_t>(data.size())});
    w.add(volume);
    kinds::JobSpec job; job.spec.job_type="molecular";
    job.spec.basis.emplace(std::nullopt); // explicit null, distinct from absent
    job.spec.structure_ref="structure"; w.add(job);
}
}
int main(int argc, char** argv) {
    try {
        std::vector<double> data(50000); for(size_t i=0;i<data.size();++i)data[i]=static_cast<double>(i)/3;
        Writer memory({"facade-test","1","typed"}); add_sample(memory,data);
        auto archive=memory.to_bytes();
        std::vector<uint8_t> streamed;
        Writer callback({"facade-test","1","typed"},std::make_unique<container::CallbackSink>(
            [&streamed](const uint8_t* p,size_t n){streamed.insert(streamed.end(),p,p+n);}));
        add_sample(callback,data); callback.finish(); callback.finish();
        auto a=container::ZipReader::from_bytes(archive),b=container::ZipReader::from_bytes(streamed);
        for(const auto& name:a.names()) check(a.read(name)==b.read(name),"memory and callback member bytes match");
        check(a.entries().back().name=="manifest.json","manifest is last");
        auto reader=Reader::from_bytes(std::move(archive));
        check(reader.validate().ok,"typed archive validates");
        auto atoms=reader.get<kinds::Structure>("structure");
        check(atoms.structure.atoms.size()==2 && atoms.fields.multiplicity==1,"typed structure fields");
        check(atoms.structure.extra.at("x_note").as_string()=="preserved","typed payload extensions preserved");
        auto volume=reader.get<kinds::VolumeDensity>("volume_density");
        check(volume.data.owned() && volume.data.owned()->bytes==tensor_f64(data,{1,1,50000}).bytes,"typed tensors own reader data");
        auto job=reader.get<kinds::JobSpec>("job_spec");
        check(job.spec.basis && !*job.spec.basis && !job.spec.functional,"absent and explicit null remain distinct");
        check(throws([&]{reader.get<kinds::Trajectory>("structure");}),"wrong canonical kind rejected");
        // X-ray and Mössbauer spectra (QVF spec § 5.4) through the typed kinds.
        {
            Writer xw({"facade-test","1","xray"}); xw.set_auto_metadata(false); xw.add(structure());
            kinds::SpectraXAS xas;
            xas.spectrum.frequencies={7112.1,7113.4}; xas.spectrum.intensities={2e-5,6e-5};
            kinds::XraySpectrumBlock block; block.edge="K"; block.element="Fe";
            block.atom_indices=std::vector<int64_t>{0}; block.core_orbital="1s";
            block.intensity="oscillator_strength"; block.energy_shift_ev=151.3;
            xas.spectrum.xray=block;
            kinds::SpectrumPeak peak; peak.x=7112.1;
            kinds::SpectrumPeakAssignment assignment; assignment.atom_index=0;
            peak.assignment=assignment; xas.spectrum.peaks=std::vector<kinds::SpectrumPeak>{peak};
            xw.add(xas);
            kinds::SpectraXES xes; xes.spectrum.frequencies={7105.0}; xes.spectrum.intensities={1.0};
            kinds::XraySpectrumBlock eblock; eblock.edge="K"; eblock.line="Kβ2,5";
            eblock.intensity="normalized"; xes.spectrum.xray=eblock; xw.add(xes);
            kinds::SpectraMossbauer moss; kinds::MossbauerSite site;
            site.atom_index=0; site.isomer_shift_mm_s=0.45; site.quadrupole_splitting_mm_s=-0.72;
            site.asymmetry=0.6; site.hyperfine_field_t=-48.0; site.population=1.0;
            moss.spectrum.sites.push_back(site); moss.spectrum.temperature_k=4.2; xw.add(moss);
            auto xr=Reader::from_bytes(xw.to_bytes());
            check(xr.validate().ok,"typed X-ray and Mössbauer archive validates");
            auto back=xr.get<kinds::SpectraXAS>("spectra_xas");
            check(back.spectrum.xray && back.spectrum.xray->edge=="K" &&
                      back.spectrum.xray->atom_indices && (*back.spectrum.xray->atom_indices)[0]==0 &&
                      back.spectrum.peaks && (*back.spectrum.peaks)[0].assignment &&
                      (*back.spectrum.peaks)[0].assignment->atom_index==0,
                  "typed xray block and atom_index round-trip");
            auto mback=xr.get<kinds::SpectraMossbauer>("spectra_mossbauer");
            check(mback.spectrum.sites.size()==1 && mback.spectrum.sites[0].hyperfine_field_t==-48.0 &&
                      !mback.spectrum.isotope,"typed Mössbauer sites round-trip, isotope left absent");
            // An edge label outside IUPAC notation is refused by the shared schema.
            Writer bw({"facade-test","1","xray-bad"}); bw.set_auto_metadata(false); bw.add(structure());
            kinds::SpectraXAS badxas=xas; badxas.spectrum.xray->edge="L4";
            bool refused=throws([&]{bw.add(badxas);});
            check(refused || !Reader::from_bytes(bw.to_bytes()).validate().ok,"edge L4 is not a valid edge");
            Writer cw({"facade-test","1","xray-bad"}); cw.set_auto_metadata(false); cw.add(structure());
            kinds::SpectraXAS cross=xas; cross.spectrum.xray->intensity="cross_section_mb";
            cross.spectrum.y_units="dimensionless";
            refused=throws([&]{cw.add(cross);});
            check(refused || !Reader::from_bytes(cw.to_bytes()).validate().ok,"cross sections carry no y_units");
        }
        // Sampled spectra and a spectra.2d plane (QVF spec § 5.4) through the typed kinds.
        {
            Writer pw({"facade-test","1","spectra.2d"}); pw.set_auto_metadata(false);
            kinds::Spectra2D plane; plane.id="plane"; plane.component="interference";
            plane.group="rixs";
            plane.metadata.x_axis.quantity="incident_energy";
            plane.metadata.y_axis.quantity="energy_transfer";
            kinds::Spectrum2DBroadening voigt; voigt.type="voigt";
            voigt.fwhm_gaussian=0.3; voigt.fwhm_lorentzian=0.2;
            plane.metadata.y_axis.broadening=voigt;
            plane.metadata.intensity="arbitrary";
            plane.x=tensor_f64({706.0,707.0,708.0},{3});
            plane.y=tensor_f64({0.0,1.0,2.0,3.0},{4});
            plane.intensities=tensor_f64({0.1,-0.2,0.1,0.0, 0.3,0.9,-0.4,0.1, 0.1,0.3,0.2,0.0},{3,4});
            pw.add(plane);
            kinds::SpectraGeneric cut; cut.id="cut"; cut.group="rixs";
            cut.spectrum.frequencies={0.0,1.0,2.0,3.0}; cut.spectrum.intensities={0.3,0.9,-0.4,0.1};
            cut.spectrum.x_units="ev"; cut.spectrum.sampling="curve";
            kinds::SpectrumCut c; c.plane_ref="plane"; c.fixed_axis="x"; c.type="slice"; c.at_ev=707.0;
            cut.spectrum.cut=c; pw.add(cut);
            auto pr=Reader::from_bytes(pw.to_bytes());
            check(pr.validate().ok,"typed spectra.2d archive validates");
            auto back=pr.get<kinds::Spectra2D>("plane");
            check(back.component && *back.component=="interference" &&
                  back.metadata.y_axis.quantity=="energy_transfer" &&
                  back.metadata.y_axis.broadening && back.metadata.y_axis.broadening->fwhm_lorentzian &&
                  *back.metadata.y_axis.broadening->fwhm_lorentzian==0.2 &&
                  back.intensities.view().shape==std::vector<int64_t>{3,4},
                  "typed spectra.2d round trip");
            auto cback=pr.get<kinds::SpectraGeneric>("cut");
            check(cback.spectrum.sampling && *cback.spectrum.sampling=="curve" && cback.spectrum.cut &&
                  cback.spectrum.cut->at_ev && *cback.spectrum.cut->at_ev==707.0,"typed cut round trip");
            // A curve whose x values turn back, and an axis that is not monotonic.
            Writer bw({"facade-test","1","spectra.2d"}); bw.set_auto_metadata(false);
            kinds::Spectra2D bad=plane; bad.x=tensor_f64({706.0,708.0,707.0},{3}); bw.add(bad);
            kinds::SpectraGeneric back_cut=cut; back_cut.spectrum.frequencies={0.0,2.0,1.0,3.0}; bw.add(back_cut);
            auto report=Reader::from_bytes(bw.to_bytes()).validate();
            std::set<std::string> got; for(const auto& f: report.findings) got.insert(f.code);
            check(!report.ok && got==std::set<std::string>{"E_MEMBER_MALFORMED","E_PAYLOAD_SCHEMA"},
                  "sampling order and plane axis rules");
        }
        // Powder diffraction (QVF spec § 5.17) through the typed kinds.
        {
            Writer dw({"facade-test","1","diffraction"}); dw.set_auto_metadata(false); dw.add(structure());
            kinds::DiffractionRadiationLine ka1; ka1.wavelength_angstrom=1.5406; ka1.label="Kα1";
            kinds::DiffractionRadiationLine ka2; ka2.wavelength_angstrom=1.5444; ka2.relative_intensity=0.5;
            kinds::DiffractionRadiation cu; cu.type="xray";
            cu.lines=std::vector<kinds::DiffractionRadiationLine>{ka1,ka2};
            kinds::DiffractionPowder powder; powder.structure_ref="structure";
            powder.pattern.origin="measured"; powder.pattern.radiation=cu;
            powder.pattern.axis.quantity="two_theta"; powder.pattern.intensity.convention="counts";
            powder.pattern.x={38.4,38.5,38.6}; powder.pattern.intensities={120,960,150};
            powder.pattern.uncertainties=std::vector<double>{11.0,31.0,12.2};
            kinds::DiffractionSource source; source.description="synthetic test data";
            powder.pattern.source=source; dw.add(powder);
            kinds::DiffractionReflections table; table.structure_ref="structure";
            table.reflections.basis.cell="structure"; table.reflections.radiation=cu;
            kinds::DiffractionReflection row; row.hkl={1,1,1}; row.d_angstrom=2.33798;
            row.two_theta_deg=std::vector<std::optional<double>>{38.4735,std::nullopt};
            row.multiplicity=8; row.group=0; row.extinct=false;
            table.reflections.reflections.push_back(row); dw.add(table);
            auto dr=Reader::from_bytes(dw.to_bytes());
            check(dr.validate().ok,"typed diffraction archive validates");
            auto pback=dr.get<kinds::DiffractionPowder>("diffraction_powder");
            check(pback.pattern.origin=="measured" && pback.pattern.radiation.lines &&
                      (*pback.pattern.radiation.lines)[1].relative_intensity==0.5 &&
                      pback.pattern.uncertainties && pback.pattern.uncertainties->size()==3 &&
                      pback.pattern.source && pback.pattern.source->description=="synthetic test data",
                  "typed powder pattern round-trips");
            auto tback=dr.get<kinds::DiffractionReflections>("diffraction_reflections");
            const auto& first=tback.reflections.reflections.at(0);
            check(tback.structure_ref==std::string("structure") && tback.reflections.basis.cell=="structure" &&
                      first.hkl[2]==1 && first.two_theta_deg && first.two_theta_deg->size()==2 &&
                      (*first.two_theta_deg)[0]==38.4735 && !(*first.two_theta_deg)[1] && first.group==0,
                  "typed reflection table round-trips, an unreachable line stays null");
            // What the payload definitions and the two length rules refuse.
            auto refused=[&](const char* what, const std::function<void(Writer&)>& add){
                Writer bw({"facade-test","1","diffraction-bad"}); bw.set_auto_metadata(false); bw.add(structure());
                bool thrown=throws([&]{add(bw);});
                check(thrown || !Reader::from_bytes(bw.to_bytes()).validate().ok,what);
            };
            refused("a 2θ axis needs the wavelength",[&](Writer& bw){
                auto bad=powder; bad.pattern.radiation.lines.reset(); bw.add(bad);});
            refused("a measured pattern needs its source",[&](Writer& bw){
                auto bad=powder; bad.pattern.source.reset(); bw.add(bad);});
            refused("pattern arrays have one length",[&](Writer& bw){
                auto bad=powder; bad.pattern.intensities.pop_back(); bw.add(bad);});
            refused("a reflection table needs structure_ref",[&](Writer& bw){
                auto bad=table; bad.structure_ref.reset(); bw.add(bad);});
            refused("a transformed basis gives its matrix",[&](Writer& bw){
                auto bad=table; bad.reflections.basis.cell="transformed"; bw.add(bad);});
            refused("one angle per radiation line",[&](Writer& bw){
                auto bad=table; bad.reflections.reflections[0].two_theta_deg->pop_back(); bw.add(bad);});
        }
        // Pore analysis (QVF spec § 5.18) through the typed kinds; synthetic values.
        {
            Writer pw({"facade-test","1","pores"}); pw.set_auto_metadata(false); pw.add(structure());
            kinds::PoreProbe probe; probe.radius_angstrom=1.82; probe.name="N2";
            kinds::PoreRadius ar; ar.symbol="Ar"; ar.radius_angstrom=1.88;
            kinds::PoreRadii radii; radii.set="Bondi"; radii.table=std::vector<kinds::PoreRadius>{ar};
            kinds::PoreMethod method; method.type="grid"; method.resolution_angstrom=0.2;
            kinds::PoresSummary summary; summary.structure_ref="structure";
            summary.summary.probe=probe; summary.summary.radii=radii; summary.summary.method=method;
            kinds::PoresSummaryPayloadDiameters diameters;
            diameters.largest_included_angstrom=10.2876; diameters.largest_free_angstrom=9.0462;
            summary.summary.diameters=diameters;
            kinds::PoreVolume pore_volume; pore_volume.definition="probe_centre"; pore_volume.region="accessible";
            pore_volume.volume_angstrom3=480.6478; pore_volume.volume_cm3_per_g=7.2456; pore_volume.density_g_per_cm3=0.095748;
            summary.summary.volumes=std::vector<kinds::PoreVolume>{pore_volume}; pw.add(summary);
            kinds::PoresNetwork network; network.structure_ref="structure";
            network.network.probe=probe; network.network.radii=radii; network.network.method=method;
            kinds::PoreNode node_a; node_a.position_fractional={1.0/3,2.0/3,0.5}; node_a.diameter_angstrom=10.2876; node_a.system=0;
            kinds::PoreNode node_b=node_a; node_b.position_fractional={2.0/3,1.0/3,0.5};
            network.network.nodes={node_a,node_b};
            kinds::PoreEdge across; across.nodes={0,1}; across.image={-1,0,0}; across.window_diameter_angstrom=9.0462;
            kinds::PoreEdge up; up.nodes={0,0}; up.image={0,0,1}; up.unresolved=true;
            network.network.edges={across,up};
            kinds::PoreSystem channels; channels.dimensionality=3;
            network.network.systems=std::vector<kinds::PoreSystem>{channels}; pw.add(network);
            kinds::PoresSizeDistribution psd; psd.structure_ref="structure";
            psd.distribution.probe=probe; psd.distribution.radii=radii; psd.distribution.method=method;
            psd.distribution.convention="histogram"; psd.distribution.normalization="void_fraction";
            psd.distribution.bin_width_angstrom=0.8;
            psd.distribution.diameters_angstrom={7.8,8.6,9.4}; psd.distribution.values={0.2,0.5,0.3}; pw.add(psd);
            auto pr=Reader::from_bytes(pw.to_bytes());
            check(pr.validate().ok,"typed pore archive validates");
            auto sback=pr.get<kinds::PoresSummary>("pores_summary");
            check(sback.structure_ref==std::string("structure") && sback.summary.probe.radius_angstrom==1.82 &&
                      sback.summary.diameters && sback.summary.diameters->largest_free_angstrom==9.0462 &&
                      !sback.summary.diameters->largest_included_along_free_path_angstrom &&
                      !sback.summary.surface_areas && sback.summary.volumes->at(0).density_g_per_cm3==0.095748,
                  "typed pore summary round-trips, an absent diameter stays absent");
            auto nback=pr.get<kinds::PoresNetwork>("pores_network");
            check(nback.network.nodes.size()==2 && nback.network.edges.at(0).image[0]==-1 &&
                      nback.network.edges.at(1).nodes[1]==0 && nback.network.edges.at(1).unresolved==true &&
                      !nback.network.edges.at(1).window_diameter_angstrom &&
                      nback.network.systems->at(0).dimensionality==3,
                  "typed pore network round-trips with its image offsets");
            auto dback=pr.get<kinds::PoresSizeDistribution>("pores_size_distribution");
            check(dback.distribution.convention=="histogram" && dback.distribution.bin_width_angstrom==0.8 &&
                      dback.distribution.values.size()==3,
                  "typed pore size distribution round-trips");
            // What the payload definitions and the four rules refuse.
            auto refused=[&](const char* what, const std::function<void(Writer&)>& add){
                Writer bw({"facade-test","1","pores-bad"}); bw.set_auto_metadata(false); bw.add(structure());
                bool thrown=throws([&]{add(bw);});
                check(thrown || !Reader::from_bytes(bw.to_bytes()).validate().ok,what);
            };
            refused("pore results need structure_ref",[&](Writer& bw){
                auto bad=summary; bad.structure_ref.reset(); bw.add(bad);});
            refused("a grid analysis states its resolution",[&](Writer& bw){
                auto bad=summary; bad.summary.method.resolution_angstrom.reset(); bw.add(bad);});
            refused("a summary has at least one result",[&](Writer& bw){
                auto bad=summary; bad.summary.diameters.reset(); bad.summary.volumes.reset(); bw.add(bad);});
            refused("a gravimetric volume states its density",[&](Writer& bw){
                auto bad=summary; (*bad.summary.volumes)[0].density_g_per_cm3.reset(); bw.add(bad);});
            refused("an edge names existing nodes",[&](Writer& bw){
                auto bad=network; bad.network.edges[0].nodes={0,2}; bw.add(bad);});
            refused("an edge to the same node leaves the cell",[&](Writer& bw){
                auto bad=network; bad.network.edges[1].image={0,0,0}; bw.add(bad);});
            refused("an edge gives its window unless unresolved",[&](Writer& bw){
                auto bad=network; bad.network.edges[0].window_diameter_angstrom.reset(); bw.add(bad);});
            refused("a node names an existing system",[&](Writer& bw){
                auto bad=network; bad.network.nodes[1].system=1; bw.add(bad);});
            refused("dimensionality is 0 to 3",[&](Writer& bw){
                auto bad=network; (*bad.network.systems)[0].dimensionality=4; bw.add(bad);});
            refused("a histogram gives its bin width",[&](Writer& bw){
                auto bad=psd; bad.distribution.bin_width_angstrom.reset(); bw.add(bad);});
            refused("distribution arrays have one length",[&](Writer& bw){
                auto bad=psd; bad.distribution.values.pop_back(); bw.add(bad);});
        }
        // Electrochemistry (QVF spec § 5.19) through the typed kinds; synthetic values.
        {
            Writer ew({"facade-test","1","electrochemistry"}); ew.set_auto_metadata(false); ew.add(structure());
            kinds::ElectrochemistrySource source; source.description="synthetic test data";
            kinds::ElectrochemistryProcessing raw; raw.state="raw";
            kinds::ElectrochemistrySeries cv; cv.structure_ref="structure";
            cv.series.origin="measured"; cv.series.technique="cyclic_voltammetry";
            cv.series.axis.quantity="potential"; cv.series.value.quantity="current_density";
            cv.series.value.sign_convention="anodic_positive";
            kinds::ElectrochemistryNormalization area; area.basis="geometric_area"; area.area_cm2=0.0707;
            cv.series.value.normalization=area;
            cv.series.x={0.2,0.6,1.0,0.6,0.2}; cv.series.y={1.0e-6,5.7e-6,1.0e-6,-5.7e-6,-1.0e-6};
            kinds::ElectrochemistryReference rhe; rhe.electrode="rhe"; cv.series.reference=rhe;
            kinds::ElectrochemistryConditions cond; cond.ph.emplace(7.0);
            cond.temperature_k.emplace();                           // null: unknown
            cv.series.conditions=cond;
            kinds::ElectrochemistrySeriesPayloadSettings set; set.scan_rate_v_per_s.emplace(0.05);
            cv.series.settings=set; cv.series.processing=raw; cv.series.source=source; ew.add(cv);
            kinds::ElectrochemistryImpedance eis;
            eis.impedance.origin="measured"; eis.impedance.impedance.quantity="impedance";
            eis.impedance.impedance.imaginary_convention="minus_im_z";
            eis.impedance.frequencies_hz={1000.0,100.0,10.0}; eis.impedance.z_real={10.5,40.0,105.0};
            eis.impedance.z_imaginary={8.0,45.0,20.0};
            kinds::ElectrochemistryImpedancePayloadPerturbation pert; pert.mode="potentiostatic";
            pert.amplitude_v.emplace();                             // null: unknown
            eis.impedance.perturbation=pert; eis.impedance.processing=raw; eis.impedance.source=source;
            kinds::ElectrochemistryFit fit; fit.model="equivalent_circuit"; fit.origin="reported";
            fit.circuit="R(CR)"; fit.expression="Z = R_s + R_ct / (1 + j w R_ct C_dl)";
            kinds::ElectrochemistryFitParametersItem rct; rct.name="R_ct"; rct.value=100.0; rct.unit="ohm";
            rct.fixed=false; fit.parameters.push_back(rct); fit.range.min=10.0;   // max stays null
            eis.impedance.fits=std::vector<kinds::ElectrochemistryFit>{fit}; ew.add(eis);
            auto er=Reader::from_bytes(ew.to_bytes());
            check(er.validate().ok,"typed electrochemistry archive validates");
            auto sback=er.get<kinds::ElectrochemistrySeries>("electrochemistry_series");
            check(sback.series.origin=="measured" && sback.series.value.sign_convention==std::string("anodic_positive") &&
                      sback.series.reference && sback.series.reference->electrode=="rhe" &&
                      sback.series.conditions && sback.series.conditions->ph &&
                      *sback.series.conditions->ph==7.0 && sback.series.y.at(3)==-5.7e-6,
                  "typed electrochemical series round-trips");
            check(sback.series.conditions->temperature_k && !*sback.series.conditions->temperature_k &&
                      !sback.series.conditions->electrolyte,
                  "an unknown condition stays null and an unstated one stays absent");
            auto iback=er.get<kinds::ElectrochemistryImpedance>("electrochemistry_impedance");
            check(iback.impedance.impedance.imaginary_convention=="minus_im_z" &&
                      iback.impedance.z_imaginary.at(1)==45.0 && iback.impedance.perturbation &&
                      iback.impedance.perturbation->amplitude_v && !*iback.impedance.perturbation->amplitude_v &&
                      iback.impedance.fits && iback.impedance.fits->at(0).circuit==std::string("R(CR)") &&
                      iback.impedance.fits->at(0).range.min==10.0 && !iback.impedance.fits->at(0).range.max,
                  "typed impedance spectrum round-trips with its fit and its unknown amplitude");
            // What the payload definitions and the length rule refuse.
            auto refused=[&](const char* what, const std::function<void(Writer&)>& add){
                Writer bw({"facade-test","1","electrochemistry-bad"}); bw.set_auto_metadata(false); bw.add(structure());
                bool thrown=throws([&]{add(bw);});
                check(thrown || !Reader::from_bytes(bw.to_bytes()).validate().ok,what);
            };
            refused("a potential needs its reference electrode",[&](Writer& bw){
                auto bad=cv; bad.series.reference.reset(); bw.add(bad);});
            refused("an RHE potential needs the pH",[&](Writer& bw){
                auto bad=cv; bad.series.conditions->ph.reset(); bw.add(bad);});
            refused("a null pH does not place an RHE potential",[&](Writer& bw){
                auto bad=cv; bad.series.conditions->ph.emplace(); bw.add(bad);});
            refused("a current declares its sign convention",[&](Writer& bw){
                auto bad=cv; bad.series.value.sign_convention.reset(); bw.add(bad);});
            refused("a current density names its area",[&](Writer& bw){
                auto bad=cv; bad.series.value.normalization.reset(); bw.add(bad);});
            refused("a measured series needs its source",[&](Writer& bw){
                auto bad=cv; bad.series.source.reset(); bw.add(bad);});
            refused("a voltammogram states its scan rate",[&](Writer& bw){
                auto bad=cv; bad.series.settings.reset(); bw.add(bad);});
            refused("series arrays have one length",[&](Writer& bw){
                auto bad=cv; bad.series.y.pop_back(); bw.add(bad);});
            refused("a potential states its kind",[&](Writer& bw){
                auto bad=cv; bad.series.axis.quantity="ph"; bad.series.value=kinds::ElectrochemistrySeriesPayloadValue{};
                bad.series.value.quantity="potential"; bw.add(bad);});
            refused("an impedance declares the sign of its imaginary part",[&](Writer& bw){
                auto bad=eis; bad.impedance.impedance.imaginary_convention=""; bw.add(bad);});
            refused("a frequency is positive",[&](Writer& bw){
                auto bad=eis; bad.impedance.frequencies_hz[2]=0.0; bw.add(bad);});
            refused("impedance arrays have one length",[&](Writer& bw){
                auto bad=eis; bad.impedance.z_imaginary.pop_back(); bw.add(bad);});
            refused("a bias potential needs its reference electrode",[&](Writer& bw){
                auto bad=eis; bad.impedance.perturbation->dc_potential_v.emplace(0.25); bw.add(bad);});
            refused("an equivalent-circuit fit names its circuit",[&](Writer& bw){
                auto bad=eis; (*bad.impedance.fits)[0].circuit.reset(); bw.add(bad);});
        }
        // Magnetic properties (QVF spec § 5.13) through the typed kind; synthetic values.
        {
            Writer mw({"facade-test","1","magnetic"}); mw.set_auto_metadata(false); mw.add(structure());
            kinds::PropertiesMagnetic mag; mag.structure_ref="structure";
            auto& chi=mag.properties.magnetizability;
            chi.tensor={{{-2.331,0.0,0.0},{0.0,-2.404,0.0},{0.0,0.0,-2.391}}};
            chi.tensor_form="symmetrized"; chi.gauge="giao";
            chi.explicit_=std::array<std::array<double,3>,3>{{{-3.012,0.0,0.0},{0.0,-2.841,0.0},{0.0,0.0,-2.953}}};
            chi.response=std::array<std::array<double,3>,3>{{{0.681,0.0,0.0},{0.0,0.437,0.0},{0.0,0.0,0.562}}};
            mw.add(mag);
            auto mr=Reader::from_bytes(mw.to_bytes());
            check(mr.validate().ok,"typed magnetizability validates");
            auto magnetic_back=mr.get<kinds::PropertiesMagnetic>("properties_magnetic");
            check(magnetic_back.properties.magnetizability.explicit_ && magnetic_back.properties.magnetizability.gauge=="giao" &&
                      magnetic_back.properties.magnetizability.convention=="minus_d2e_db2",
                  "typed magnetizability round-trips with its explicit and response terms");
            auto refused=[&](const char* what, const std::function<void(Writer&)>& add){
                Writer bw({"facade-test","1","magnetic-bad"}); bw.set_auto_metadata(false); bw.add(structure());
                bool thrown=throws([&]{add(bw);});
                check(thrown || !Reader::from_bytes(bw.to_bytes()).validate().ok,what);
            };
            refused("GIAO terms are not a dia/para split",[&](Writer& bw){
                auto bad=mag; auto& split=bad.properties.magnetizability;
                split.diamagnetic=split.explicit_; split.paramagnetic=split.response; split.explicit_.reset(); split.response.reset();
                bw.add(bad);});
            refused("the parts sum to the tensor",[&](Writer& bw){
                auto bad=mag; (*bad.properties.magnetizability.response)[2][2]=0.462; bw.add(bad);});
            refused("a common origin is stated",[&](Writer& bw){
                auto bad=mag; bad.properties.magnetizability.gauge="common_origin"; bw.add(bad);});
        }
        // Conversion is chunked, byte-order independent, exact for integer copies.
        auto expected=tensor_f64({1.25,-2.5,3.75},{3}); auto big=expected.bytes;
        for(size_t i=0;i<big.size();i+=8) std::reverse(big.begin()+i,big.begin()+i+8);
        TensorView view(big.data(),DType::Float64,{3},ByteOrder::Big); std::vector<uint8_t> converted;
        view.write_into([&](const uint8_t* p,size_t n){converted.insert(converted.end(),p,p+n);},DType::Float32);
        check(converted==tensor_f32({1.25,-2.5,3.75},{3}).bytes,"big-endian float64 to float32");
        size_t largest=0,total=0;
        TensorView(data.data(),DType::Float64,{50000}).write_into([&](const uint8_t*,size_t n){largest=std::max(largest,n);total+=n;});
        check(largest<=65536 && total==data.size()*8,"tensor writes bounded chunks");
        uint64_t maximum=UINT64_MAX;
        check(throws([&]{TensorView(&maximum,DType::UInt64,{1}).write_into([](const uint8_t*,size_t){},DType::Int64);}),"integer overflow refused");
        check(throws([&]{TensorView(nullptr,DType::Float64,{1}).byte_size();}),"null data refused");
        check(throws([&]{TensorView(&maximum,DType::UInt64,{INT64_MAX,INT64_MAX}).byte_size();}),"shape overflow refused");
        Writer bad({"test","1","atomic"}); bad.set_auto_metadata(false); bad.add(structure());
        check(throws([&]{bad.add(structure());}),"duplicate ID refused");
        auto wrong=structure(); wrong.id="wrong"; wrong.structure.atoms[0].symbol="";
        check(throws([&]{bad.add(wrong);}),"payload schema checked before write");
        check(bad.manifest().sections->size()==1,"invalid payload leaves no section");
        auto bz=container::ZipReader::from_bytes(bad.to_bytes());
        check(bz.names().size()==2,"invalid typed add leaves no orphan entries");
        // Conversion failure after several streamed chunks rolls back every
        // member of the new section, including JSON already written first.
        Writer rollback({"test","1","rollback"}); rollback.set_auto_metadata(false);
        Section custom; custom.id="custom"; custom.kind="x_test.tensor";
        std::vector<int64_t> integers(70000,1); integers.back()=300;
        TensorData narrowed(TensorView(integers.data(),DType::Int64,{70000})); narrowed.output_dtype=DType::UInt8;
        check(throws([&]{rollback.add_payload(custom,{{"meta",Json::object()}},{{"data",narrowed}});}),"late conversion failure throws");
        rollback.add(structure());
        auto rz=container::ZipReader::from_bytes(rollback.to_bytes());
        check(rz.names().size()==2,"late conversion failure leaves no referenced orphan");
        Writer slabs({"test","1","slabs"}); slabs.set_auto_metadata(false); slabs.add_section(custom);
        {auto sink=slabs.begin_binary("custom","data",DType::Float64,{2});double x=1;
         sink.write(&x,sizeof(x));check(throws([&]{sink.close();}),"short member close throws");}
        {auto sink=slabs.begin_binary("custom","data",DType::Float64,{2});
         const auto v=tensor_f64({1,2},{2});sink.write(v.bytes);sink.close();}
        auto slab_reader=Reader::from_bytes(slabs.to_bytes());
        check(slab_reader.tensor(*slab_reader.section("custom"),"data").bytes==tensor_f64({1,2},{2}).bytes,"abandoned member can be retried");
        // Atomic editor: abandon and commit, append, replace, status and repack.
        const std::string path="writer_facade_edit.qvf",packed="writer_facade_repacked.qvf";
        {Writer w({"test","1","editor"},path);w.set_auto_metadata(false);w.add(structure());
         kinds::RunRecord run;run.fields.program="example";run.fields.run_status="running";
         run.log=kinds::OpaqueData{{'o','k'},std::string("text/plain")};w.add(run);w.finish();}
        const auto original=bytes(path);
        {auto e=Editor::open(path,true);e.remove_section("structure");e.append(structure());
         check(bytes(path)==original,"atomic update leaves original intact before commit");}
        check(bytes(path)==original,"abandoned atomic update leaves original intact");
        {auto e=Editor::open(path,true);e.remove_section("structure");auto replacement=structure();
         replacement.structure.atoms[1].position[2]=0.8;e.append(replacement);
         e.set_run_status(RunStatus::Converged);e.commit();e.commit();}
        auto edited=Reader::open(path);
        check(edited.get<kinds::Structure>("structure").structure.atoms[1].position[2]==0.8,"editor replaces typed structure");
        check(edited.get<kinds::RunRecord>("run_record").fields.run_status=="converged","editor sets run status");
        check(edited.validate().ok,"edited archive validates (orphans are warnings)");
        Editor::repack(path,packed,container::Method::Store);
        auto packed_reader=Reader::open(packed);check(packed_reader.validate().ok,"repacked archive validates");
        auto packed_zip=container::ZipReader::open(packed);
        check(packed_zip.duplicates().empty(),"repack removes superseded manifests");
        for(const auto& entry:packed_zip.entries())check(entry.method==0,"repack honors compression method");
        // Every generated canonical decoder/encoder is exercised on a real
        // corpus section. Read each kind only once, retaining the source
        // archive's sibling sections so forward references remain resolvable.
        if(argc>1) {
            std::set<std::string> covered;
            for(const auto& f:std::filesystem::directory_iterator(argv[1])) {
                if(f.path().extension()!=".qvf")continue;
                auto r=Reader::open(f.path().string());
                if(!r.manifest().sections)continue;
                for(const auto& s:*r.manifest().sections) {
                    if(!s.kind || !s.id || covered.count(*s.kind) || !gen::kind_info(*s.kind))continue;
                    Writer w({"typed-roundtrip","1","corpus"}); w.set_auto_metadata(false);
                    kinds::copy_section(r,s,w);
                    auto out=Reader::from_bytes(w.to_bytes());
                    const Section* copy=out.section(*s.id);
                    check(copy && copy->kind==s.kind,"canonical kind roundtrip");
                    if(copy && s.members)for(const auto& member:*s.members) {
                        const auto* spec=copy->member(member.first);check(spec!=nullptr,"canonical role preserved");
                        if(!spec)continue;
                        if(member.second.format==MemberSpec::Format::Json)
                            check(same_json(r.json(s,member.first),out.json(*copy,member.first)),"typed JSON roundtrip");
                        else check(r.bytes(s,member.first)==out.bytes(*copy,member.first),"typed binary roundtrip");
                    }
                    covered.insert(*s.kind);
                }
            }
            check(covered.size()==gen::kKindCount,"every canonical kind decoded and encoded");
            std::cout << "canonical kinds covered: " << covered.size() << '\n';
        }
        std::cout << "WP-42 output for Python validation: " << path << " " << packed << '\n';
    } catch(const std::exception& e) {++failed;std::cerr<<"FAIL unexpected exception: "<<e.what()<<'\n';}
    if(!failed)std::cout<<"all Writer/Editor/typed kind tests passed\n";
    return failed?1:0;
}
