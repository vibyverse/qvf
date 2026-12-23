"""The CP2K importers on real CP2K 2026.2 output (qvf.convert, issue #37).

fixtures/cp2k/cp2k-2026.2 holds files CP2K 2026.2 wrote; its README says
which lines were changed. The expected numbers are read off those files, so
they check that the importers find, convert and place what CP2K prints, not
that the calculations are right.
"""
from pathlib import Path
import json
import struct

import pytest

from qvf import Reader
from qvf.cli import main
from qvf.convert import (import_cp2k_bs, import_cp2k_inp, import_cp2k_out,
                         import_cp2k_xyz)
from qvf.validate import run

REAL = Path(__file__).parent/'fixtures'/'cp2k'/'cp2k-2026.2'
GPA_PER_AU = 29421.015697        # hartree/bohr^3 in GPa (CODATA 2018)
MDYN_PER_AU = 15.56893           # hartree/bohr^2 in mdyn/angstrom


def floats(reader, sid, role):
    tensor = reader.tensor(sid, role)
    return list(tensor.shape), [v for (v,) in struct.iter_unpack('<d', tensor.data)]


def test_forces_stress_and_charges_of_a_2026_log(tmp_path):
    out = tmp_path/'ef.qvf'
    report = import_cp2k_out(REAL/'water-ef.out', out)
    assert run(out)['ok']
    assert report['program_version'] == '2026.2' and report['run_type'] == 'ENERGY_FORCE'
    assert report['sections'] == ['structure', 'forces', 'atom_properties']
    assert report['blocks_not_converted'] == [] and report['stress']
    # ENERGY| Total FORCE_EVAL ( QS ) energy [hartree]  -17.219806697159719
    assert report['energy_hartree'] == -17.219806697159719
    with Reader(out) as reader:
        _, gradient = floats(reader, 'forces', 'gradient')
        _, stress = floats(reader, 'forces', 'stress')
        _, mulliken = floats(reader, 'atom_properties', 'mulliken_charge')
        _, hirshfeld = floats(reader, 'atom_properties', 'hirshfeld_charge')
        members = reader.raw_manifest['sections']
    # 'FORCES|      1  2.63808332E-10  3.27884891E-10  6.11200693E-03': the
    # gradient is the negative force.
    assert gradient[:3] == pytest.approx([-2.63808332E-10, -3.27884891E-10, -6.11200693E-03],
                                         abs=1e-15)
    # 'STRESS|      x        4.29326721153E+01 ...' in bar, pressure sign.
    assert stress[0] == pytest.approx(-4.29326721153E+01 * 1e-4 / GPA_PER_AU, rel=1e-9)
    assert mulliken == [-0.241075, 0.120538, 0.120538]
    assert hirshfeld == [-1.109, 0.560, 0.560]
    properties = next(s for s in members if s['id'] == 'atom_properties')
    assert 'spin_population' not in properties['members']


def test_the_stress_sign_follows_compression(tmp_path):
    """Two-atom silicon at a = 5.20 and 5.80 A: CP2K prints a positive 1/3
    trace for the compressed cell; QVF's stress has a negative trace there."""
    traces = {}
    for name in ('si-compressed', 'si-expanded'):
        out = tmp_path/f'{name}.qvf'
        assert import_cp2k_out(REAL/f'{name}.out', out)['stress']
        with Reader(out) as reader:
            _, stress = floats(reader, 'forces', 'stress')
        traces[name] = (stress[0] + stress[4] + stress[8]) / 3 * GPA_PER_AU * 1e4  # bar
    assert traces['si-compressed'] == pytest.approx(-2.12019234516E+05, rel=1e-9)
    assert traces['si-expanded'] == pytest.approx(9.96702926055E+04, rel=1e-9)


def test_unrestricted_populations_keep_the_spin(tmp_path):
    out = tmp_path/'oh.qvf'
    report = import_cp2k_out(REAL/'oh-uks-ef.out', out)
    assert run(out)['ok']
    assert report['atom_properties'] == ['hirshfeld_charge', 'mulliken_charge',
                                         'spin_population']
    # The dipole of a periodic cell depends on the origin: reported, not stored.
    assert report['dipole_omitted_periodic'] and report['dipole_debye'] is None
    with Reader(out) as reader:
        _, mulliken = floats(reader, 'atom_properties', 'mulliken_charge')
        _, spin = floats(reader, 'atom_properties', 'spin_population')
        _, hirshfeld = floats(reader, 'atom_properties', 'hirshfeld_charge')
        assert 'dipole_moment' not in reader.raw_manifest
    assert mulliken == [-0.136343, 0.136343]
    assert spin == [1.011656, -0.011656]          # Mulliken spin moments
    assert hirshfeld == [-0.551, 0.557]


def test_vibrational_analysis(tmp_path):
    out = tmp_path/'vib.qvf'
    report = import_cp2k_out(REAL/'water-vib.out', out)
    assert run(out)['ok']
    assert report['run_type'] == 'VIBRATIONAL_ANALYSIS' and report['modes'] == 3
    assert report['sections'] == ['structure', 'vibrations']
    assert report['energy_minimum_structure_hartree'] == -17.219806697160
    with Reader(out) as reader:
        metadata = reader.json('vibrations', 'metadata')
        shape, displacements = floats(reader, 'vibrations', 'displacements')
        assert reader.raw_manifest['energies']['total']['value'] == -17.219806697160
    assert metadata['frequencies'] == [1.5849593432E+03, 3.8201607236E+03, 3.9273442429E+03]
    assert metadata['reduced_masses'] == [1.0831958544E+00, 1.0449014547E+00,
                                          1.0818234437E+00]
    assert metadata['force_constants'][0] == pytest.approx(1.0297568433E-01 * MDYN_PER_AU)
    assert metadata['imaginary'] == [False] * 3 and 'displacement_convention' not in metadata
    assert shape == [3, 3, 3]
    # Mode 1, atom 2 (H): '2  H  0.00 -0.43 -0.56' as printed.
    assert displacements[3:6] == [0.0, -0.43, -0.56]


def test_band_structure_with_its_labels_spins_and_fermi_level(tmp_path):
    out = tmp_path/'bands.qvf'
    report = import_cp2k_bs(REAL/'si-bands.bs', out, structure=REAL/'si-bands.out',
                            structure_format='cp2k-out')
    assert run(out)['ok']
    assert report['sections'] == ['structure', 'bands']
    assert (report['kpoints'], report['bands'], report['spin_channels']) == (17, 12, 1)
    # 'Fermi energy:  0.21218650031761' (hartree) in the log.
    assert report['fermi_energy_ev'] == pytest.approx(0.21218650031761 * 27.211386245988)
    with Reader(out) as reader:
        kpath = reader.json('bands', 'kpath')
        shape, energies = floats(reader, 'bands', 'eigenvalues')
        _, occupations = floats(reader, 'bands', 'occupations')
    assert shape == [1, 17, 12]
    assert energies[:2] == [-6.64637861, 5.13955832] and occupations[:5] == [2.0] * 4 + [0.0]
    assert [kpath['labels'][i] for i in (0, 8, 16)] == ['GAMMA', 'X', 'L']
    assert kpath['segments'][0] == {'n_points': 9, 'label_start': 'GAMMA', 'label_end': 'X',
                                    'k_start': [0.0, 0.0, 0.0], 'k_end': [0.5, 0.0, 0.5]}
    assert kpath['fermi'] == report['fermi_energy_ev']

    out = tmp_path/'uks.qvf'
    report = import_cp2k_bs(REAL/'si-uks-bands.bs', out)
    assert run(out)['ok'] and report['structure_omitted']
    assert (report['sets'], report['kpoints'], report['spin_channels']) == (2, 21, 2)
    with Reader(out) as reader:
        kpath = reader.json('bands', 'kpath')
    # The second k-point set starts a new segment: a jump in the path.
    assert kpath['segments'][-1]['start'] == 17
    assert kpath['segments'][-1]['label_start'] == 'W'


@pytest.mark.parametrize('bad, message', [
    ('# Set 1: 1 special points, 1 k-points, 1 bands\n', 'special points'),
    ('#  Point 1      Spin 1:     0 0 0  1\n', "'# Set N"),
])
def test_malformed_band_structure_is_refused(tmp_path, bad, message):
    path = tmp_path/'bad.bs'
    path.write_text(bad)
    with pytest.raises(ValueError, match=message):
        import_cp2k_bs(path, tmp_path/'bad.qvf')
    assert not (tmp_path/'bad.qvf').exists()


def test_inputs_and_restarts_open_as_structures(tmp_path):
    report = import_cp2k_inp(REAL/'si-bands.inp', tmp_path/'si.qvf')
    assert run(tmp_path/'si.qvf')['ok'] and report['scaled']
    with Reader(tmp_path/'si.qvf') as reader:
        structure = reader.json('structure', 'structure')
    assert structure['lattice_vectors'] == [[0.0, 2.715, 2.715], [2.715, 0.0, 2.715],
                                            [2.715, 2.715, 0.0]]
    # SCALED 0.26 0.25 0.25 of the rows above.
    assert structure['atoms'][1]['position'] == pytest.approx([1.3575, 1.38465, 1.38465])

    report = import_cp2k_inp(REAL/'oh-uks-ef.inp', tmp_path/'oh.qvf')
    assert (report['charge'], report['multiplicity']) == (None, 2)
    with Reader(tmp_path/'oh.qvf') as reader:
        structure = reader.json('structure', 'structure')
        assert reader.raw_manifest['provenance']['multiplicity'] == 2
    # ABC 8.0 8.0 8.0: right angles give an exactly diagonal cell.
    assert structure['lattice_vectors'] == [[8.0, 0.0, 0.0], [0.0, 8.0, 0.0], [0.0, 0.0, 8.0]]

    report = import_cp2k_inp(REAL/'water-geo-1.restart', tmp_path/'restart.qvf')
    assert run(tmp_path/'restart.qvf')['ok'] and report['run_type'] == 'GEO_OPT'
    with Reader(tmp_path/'restart.qvf') as reader:
        atoms = reader.json('structure', 'structure')['atoms']
    assert [a['symbol'] for a in atoms] == ['O', 'H', 'H']


@pytest.mark.parametrize('text, message', [
    ('@INCLUDE other.inc\n', 'preprocessor'),
    ('&FORCE_EVAL\n&SUBSYS\n&COORD\nO 0 0 0\n&END COORD\n', 'never closed'),
    ('&FORCE_EVAL\n&SUBSYS\n&COORD\nO 0 0 0\n&END CELL\n&END SUBSYS\n&END FORCE_EVAL\n',
     'closes'),
    ('&FORCE_EVAL\n&SUBSYS\n&COORD\nQq 0 0 0\n&END COORD\n&END SUBSYS\n&END FORCE_EVAL\n',
     'names no element'),
    ('&FORCE_EVAL\n&SUBSYS\n&TOPOLOGY\nCOORD_FILE_NAME a.xyz\n&END TOPOLOGY\n'
     '&END SUBSYS\n&END FORCE_EVAL\n', 'COORD_FILE_NAME'),
])
def test_malformed_inputs_are_refused(tmp_path, text, message):
    path = tmp_path/'bad.inp'
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        import_cp2k_inp(path, tmp_path/'bad.qvf')


def test_kind_names_map_through_their_element(tmp_path):
    path = tmp_path/'kinds.inp'
    path.write_text('&FORCE_EVAL\n &SUBSYS\n  &COORD\n   UNIT bohr\n   Ow 0 0 0\n'
                    '   H_1 0 0 1.8897261246257702\n  &END COORD\n  &KIND Ow\n'
                    '   ELEMENT O\n  &END KIND\n &END SUBSYS\n&END FORCE_EVAL\n')
    import_cp2k_inp(path, tmp_path/'kinds.qvf')
    with Reader(tmp_path/'kinds.qvf') as reader:
        structure = reader.json('structure', 'structure')
    assert [a['symbol'] for a in structure['atoms']] == ['O', 'H']
    assert structure['atoms'][1]['position'] == pytest.approx([0, 0, 1.0])
    assert structure['pbc'] == [False] * 3


def test_md_trajectory_with_its_cell_and_temperatures(tmp_path):
    out = tmp_path/'md.qvf'
    report = import_cp2k_xyz(REAL/'water-md-pos-1.xyz', out, cell=REAL/'water-md.out',
                             cell_format='cp2k-out', energies=REAL/'water-md-1.ener')
    assert run(out)['ok'] and not report['cell_omitted'] and report['temperatures']
    with Reader(out) as reader:
        _, temperatures = floats(reader, 'trajectory', 'temperatures')
        shape, lattice = floats(reader, 'trajectory', 'lattice')
        metadata = reader.json('trajectory', 'metadata')
    assert temperatures[0] == 300.0 and temperatures[-1] == 146.413277279
    assert shape == [6, 3, 3] and lattice[:3] == [8.0, 0.0, 0.0]
    assert metadata['pbc'] == [True] * 3

    report = import_cp2k_xyz(REAL/'water-geo-pos-1.xyz', tmp_path/'geo.qvf',
                             cell=REAL/'water-geo.inp', cell_format='cp2k-inp')
    assert run(tmp_path/'geo.qvf')['ok'] and report['cell']['format'] == 'cp2k-inp'
    with pytest.raises(ValueError, match='MD trajectory'):
        import_cp2k_xyz(REAL/'water-geo-pos-1.xyz', tmp_path/'x.qvf',
                        energies=REAL/'water-md-1.ener')
    with pytest.raises(ValueError, match='no row for step'):
        import_cp2k_xyz(REAL/'water-md-pos-1.xyz', tmp_path/'y.qvf',
                        energies=_short_ener(tmp_path))


def _short_ener(tmp_path):
    lines = (REAL/'water-md-1.ener').read_text().splitlines()
    path = tmp_path/'short.ener'
    path.write_text('\n'.join(lines[:3]) + '\n')
    return path


def test_cli(tmp_path, capsys):
    assert main(['convert', str(REAL/'si-bands.bs'), '--from', 'cp2k-bs', '--to', 'qvf', '-o',
                 str(tmp_path/'b.qvf'), '--structure', str(REAL/'si-bands.out'),
                 '--structure-from', 'cp2k-out']) == 0
    assert json.loads(capsys.readouterr().out)['kpoints'] == 17
    assert main(['convert', str(REAL/'water-md.inp'), '--from', 'cp2k-inp', '--to', 'qvf',
                 '-o', str(tmp_path/'i.qvf')]) == 0
    assert json.loads(capsys.readouterr().out)['atoms'] == 3
    assert main(['convert', str(REAL/'water-md-pos-1.xyz'), '--from', 'cp2k-xyz', '--to', 'qvf',
                 '-o', str(tmp_path/'m.qvf'), '--cell', str(REAL/'water-md.inp'),
                 '--cell-from', 'cp2k-inp', '--energies', str(REAL/'water-md-1.ener')]) == 0
    assert json.loads(capsys.readouterr().out)['temperatures'] is True
    assert main(['convert', str(REAL/'water-md.inp'), '--from', 'cp2k-inp', '--to', 'qvf',
                 '-o', str(tmp_path/'n.qvf'), '--cell', str(REAL/'water-md.inp')]) == 2
