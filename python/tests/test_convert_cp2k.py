"""CP2K result import: cube files, XYZ trajectories and the output log (qvf.convert, issue #37).

The fixtures under fixtures/cp2k are synthetic: written by hand from the
CP2K manual and documentation and the labels of the file layouts, not
produced by CP2K, with round numbers so that every converted value can be
checked by hand. h2-pos-1.xyz cannot carry a note of its own.
"""
import json
from pathlib import Path
import struct

import pytest

from qvf import Reader
from qvf.cli import main
from qvf.convert import import_cp2k_cube, import_cp2k_out, import_cp2k_xyz
from qvf.validate import run

FIXTURES = Path(__file__).parent/'fixtures'/'cp2k'
BOHR = 1.8897261246257702       # bohr per angstrom
CUBE = FIXTURES/'h2-ELECTRON_DENSITY-1_0.cube'
LOG = FIXTURES/'h2-energy-force.out'
XYZ = FIXTURES/'h2-pos-1.xyz'


def write(tmp_path, text, name):
    path = tmp_path/name
    path.write_text(text)
    return path


def floats(reader, sid, role):
    tensor = reader.tensor(sid, role)
    return list(tensor.shape), [v for (v,) in struct.iter_unpack('<d', tensor.data)]


def test_cube_keeps_the_cell_of_its_axes(tmp_path):
    out = tmp_path/'cube.qvf'
    report = import_cp2k_cube(CUBE, out, kind='volume.density')
    assert run(out)['ok']
    assert report['format'] == 'cp2k-cube' and report['title_lines'][0] == '-Quickstep-'
    # Cell = voxel vector * point count: 2 * 2, 3 * 2 and 2 * 3 bohr.
    assert report['cell_angstrom'][0] == pytest.approx([4 / BOHR, 0, 0])
    assert report['cell_angstrom'][1] == pytest.approx([0, 6 / BOHR, 0])
    assert report['cell_angstrom'][2] == pytest.approx([0, 0, 6 / BOHR])
    assert report['cell_volume_angstrom3'] == pytest.approx(144 / BOHR ** 3)
    # Sum of 0.01 .. 0.12 is 0.78; the voxel is 2 * 2 * 3 = 12 bohr^3.
    assert report['integral'] == pytest.approx(0.78 * 12)
    with Reader(out) as reader:
        structure = reader.json('structure', 'structure')
        grid = reader.json('volume', 'grid')
        shape, data = floats(reader, 'volume', 'data')
    assert structure['pbc'] == [True] * 3
    assert structure['atoms'][1]['position'] == pytest.approx([0, 0, 1.4 / BOHR])
    assert grid['periodic'] == [True] * 3 and grid['includes_endpoint'] is False
    assert grid['voxel_vectors'] == [[2, 0, 0], [0, 2, 0], [0, 0, 3]]
    assert shape == [2, 3, 2] and data[:3] == [0.01, 0.02, 0.03] and data[-1] == 0.12


def test_cube_without_a_cell_and_the_potential_sign(tmp_path):
    out = tmp_path/'box.qvf'
    report = import_cp2k_cube(CUBE, out, periodic=False)
    assert run(out)['ok'] and report['cell_angstrom'] is None
    with Reader(out) as reader:
        assert reader.json('structure', 'structure')['pbc'] == [False] * 3
        assert reader.section('volume').kind == 'volume.generic'
    with pytest.raises(ValueError, match='opposite sign'):
        import_cp2k_cube(CUBE, tmp_path/'v.qvf', kind='volume.potential')
    assert not (tmp_path/'v.qvf').exists()


def test_xyz_trajectory_energies_and_times(tmp_path):
    out = tmp_path/'xyz.qvf'
    report = import_cp2k_xyz(XYZ, out)
    assert run(out)['ok']
    assert report['frames'] == 3 and report['energy_hartree'] == -1.17
    assert (report['first_step'], report['last_step']) == (0, 2) and report['cell_omitted']
    with Reader(out) as reader:
        manifest = reader.raw_manifest
        structure = reader.json('structure', 'structure')
        metadata = reader.json('trajectory', 'metadata')
        shape, coords = floats(reader, 'trajectory', 'coords')
        _, times = floats(reader, 'trajectory', 'times')
    assert structure['pbc'] == [False] * 3 and 'lattice_vectors' not in structure
    assert structure['atoms'][1]['position'] == [0.0, 0.0, 0.72]
    assert manifest['energies']['total'] == {'value': -1.17, 'units': 'hartree'}
    assert manifest['provenance']['software'] == [{'name': 'CP2K'}]
    assert metadata['energies'] == pytest.approx([-1.16, -1.165, -1.17], abs=1e-14)
    assert metadata['kind'] == 'md' and 'pbc' not in metadata
    assert shape == [3, 2, 3] and coords[5] == 0.74 and coords[8] == 0.01
    assert times == [0.0, 0.5, 1.0]


def test_xyz_optimization_comment_and_refusals(tmp_path):
    text = XYZ.read_text()
    plain = text.replace(' time =        0.000,', '').replace(' time =        0.500,', '') \
                .replace(' time =        1.000,', '')
    report = import_cp2k_xyz(write(tmp_path, plain, 'opt.xyz'), tmp_path/'opt.qvf')
    assert report['times_fs'] is False
    with Reader(tmp_path/'opt.qvf') as reader:
        assert 'kind' not in reader.json('trajectory', 'metadata')
        assert reader.section('trajectory').member('times') is None
    for bad, message in ((text.replace(' i =        1, time =        0.500, E =        -1.1650000000',
                                       'Lattice="4 0 0 0 5 0 0 0 6"'), 'comment line'),
                         (text.replace('  H         0.0000000000        0.0000000000        0.7300000000',
                                       '  He        0.0000000000        0.0000000000        0.7300000000'),
                          'same atoms'),
                         (text.rsplit('\n', 2)[0] + '\n', 'truncated'),
                         (text.replace(' time =        0.500,', ''), 'time in every')):
        with pytest.raises(ValueError, match=message):
            import_cp2k_xyz(write(tmp_path, bad, 'bad.xyz'), tmp_path/'bad.qvf')
        assert not (tmp_path/'bad.qvf').exists()


def test_log_single_point_energy_and_forces(tmp_path):
    out = tmp_path/'log.qvf'
    report = import_cp2k_out(LOG, out, embed_source=True)
    assert run(out)['ok']
    assert report['program_version'] == '2023.1' and report['run_type'] == 'ENERGY_FORCE'
    assert report['sections'] == ['structure', 'forces', 'run_record']
    assert report['energy_hartree'] == -1.16 and report['force_eval_methods'] == ['QS']
    assert report['blocks_not_converted'] == [] and report['stress']
    with Reader(out) as reader:
        manifest = reader.raw_manifest
        structure = reader.json('structure', 'structure')
        _, gradient = floats(reader, 'forces', 'gradient')
        section = next(s for s in manifest['sections'] if s['id'] == 'run_record')
    assert structure['pbc'] == [True] * 3
    assert structure['lattice_vectors'] == [[4.0, 0.0, 0.0], [0.0, 5.0, 0.0], [0.0, 0.0, 6.0]]
    assert structure['atoms'][1]['position'] == [0.0, 0.0, 0.74]
    assert manifest['energies']['total'] == {'value': -1.16, 'units': 'hartree'}
    assert manifest['provenance']['software'] == [{'name': 'CP2K', 'version': '2023.1'}]
    # Forces are printed in hartree/bohr; the gradient is their negative.
    assert gradient == pytest.approx([0, -0.001, 0.02, 0, 0.001, -0.02], abs=1e-15)
    # CP2K prints the pressure-sign tensor (positive when compressed); QVF
    # stores the stress, its negative, in hartree/bohr^3 (E_h/a0^3 = 29421.015697 GPa).
    with Reader(out) as reader:
        _, stress = floats(reader, 'forces', 'stress')
    assert stress == pytest.approx(
        [v / 29421.015697 for v in (-0.1, 0, 0, 0, -0.2, 0, 0, 0, 0.3)], rel=1e-9, abs=1e-15)
    assert section['program'] == 'cp2k'
    assert section['members']['log']['sha256'] == report['source']['sha256']


def test_log_other_run_types_units_and_periodicity(tmp_path):
    text = LOG.read_text()
    opt = text.replace('ENERGY_FORCE', '     GEO_OPT')
    report = import_cp2k_out(write(tmp_path, opt, 'opt.out'), tmp_path/'opt.qvf')
    assert run(tmp_path/'opt.qvf')['ok']
    assert report['sections'] == ['structure'] and report['results_omitted_run_type']
    assert report['energy_hartree'] is None and report['forces_omitted']
    with Reader(tmp_path/'opt.qvf') as reader:
        assert 'energies' not in reader.raw_manifest
    unstated = text.replace(' CELL| Periodicity                                                           XYZ\n', '')
    report = import_cp2k_out(write(tmp_path, unstated, 'cell.out'), tmp_path/'cell.qvf')
    assert report['periodicity_stated'] is False and report['cell_stored'] is False
    assert report['cell_angstrom'][1] == [0.0, 5.0, 0.0]
    with Reader(tmp_path/'cell.qvf') as reader:
        assert reader.json('structure', 'structure')['pbc'] == [False] * 3
    failed = text.replace('*** SCF run converged in     7 steps ***', '*** WARNING SCF run NOT converged ***')
    report = import_cp2k_out(write(tmp_path, failed, 'scf.out'), tmp_path/'scf.qvf')
    assert report['results_omitted_unconverged'] and report['sections'] == ['structure']
    for bad, message in ((text.replace('energy [a.u.]:', 'energy [eV]:   '), 'atomic units'),
                         (text.replace('COORDINATES IN angstrom', 'COORDINATES IN bohr'), 'angstrom'),
                         (text.replace('       2     1 H    1', '       2     1 H    2'),
                          'agrees with its atomic number'),
                         (text[:text.index(' MODULE QUICKSTEP')], 'no .ATOMIC COORDINATES')):
        with pytest.raises(ValueError, match=message):
            import_cp2k_out(write(tmp_path, bad, 'bad.out'), tmp_path/'bad.qvf')
        assert not (tmp_path/'bad.qvf').exists()


def test_cli(tmp_path, capsys):
    assert main(['convert', str(CUBE), '--from', 'cp2k-cube', '--to', 'qvf', '-o',
                 str(tmp_path/'c.qvf'), '--kind', 'volume.density']) == 0
    assert json.loads(capsys.readouterr().out)['kind'] == 'volume.density'
    assert main(['convert', str(CUBE), '--from', 'cp2k-cube', '--to', 'qvf', '-o',
                 str(tmp_path/'b.qvf'), '--periodic', 'false', 'false', 'false']) == 0
    assert json.loads(capsys.readouterr().out)['periodic'] is False
    assert main(['convert', str(CUBE), '--from', 'cp2k-cube', '--to', 'qvf', '-o',
                 str(tmp_path/'m.qvf'), '--periodic', 'true', 'false', 'false']) == 2
    assert main(['convert', str(XYZ), '--from', 'cp2k-xyz', '--to', 'qvf', '-o',
                 str(tmp_path/'x.qvf')]) == 0
    assert main(['convert', str(LOG), '--from', 'cp2k-out', '--to', 'qvf', '-o',
                 str(tmp_path/'l.qvf'), '--embed-source']) == 0
    assert all(run(tmp_path/name)['ok'] for name in ('c.qvf', 'b.qvf', 'x.qvf', 'l.qvf'))
