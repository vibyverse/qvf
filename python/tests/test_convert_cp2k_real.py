"""The CP2K importers on real CP2K 2024.1 output (qvf.convert, issue #37).

fixtures/cp2k/cp2k-2024.1 holds files CP2K wrote; its README says which
lines of the log were changed. The expected numbers below are read off those
files, so they check that the importers find and scale what CP2K prints,
not that the calculation is right.
"""
from pathlib import Path
import struct

import pytest

from qvf import Reader
from qvf.convert import import_cp2k_cube, import_cp2k_out, import_cp2k_xyz
from qvf.validate import run

REAL = Path(__file__).parent/'fixtures'/'cp2k'/'cp2k-2024.1'
BOHR = 1.8897261246257702       # bohr per angstrom


def floats(reader, sid, role):
    tensor = reader.tensor(sid, role)
    return list(tensor.shape), [v for (v,) in struct.iter_unpack('<d', tensor.data)]


def test_real_log_energy_forces_cell_and_geometry(tmp_path):
    out = tmp_path/'ef.qvf'
    report = import_cp2k_out(REAL/'H2O-ef.out', out)
    assert run(out)['ok']
    assert report['program_version'] == '2024.1' and report['run_type'] == 'ENERGY_FORCE'
    assert report['sections'] == ['structure', 'forces', 'atom_properties']
    assert report['periodicity'] == 'XYZ'
    # ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.]:  -17.219215816859677
    assert report['energy_hartree'] == -17.219215816859677
    assert report['blocks_not_converted'] == [] and report['stress']
    assert report['atom_properties'] == ['hirshfeld_charge', 'mulliken_charge']
    with Reader(out) as reader:
        manifest = reader.raw_manifest
        structure = reader.json('structure', 'structure')
        shape, gradient = floats(reader, 'forces', 'gradient')
        _, stress = floats(reader, 'forces', 'stress')
        _, mulliken = floats(reader, 'atom_properties', 'mulliken_charge')
    # 'STRESS| Analytical stress tensor [GPa]', pressure sign: stored negated.
    assert stress[0] == pytest.approx(-9.65727537466E-02 / 29421.015697, rel=1e-9)
    assert stress[4] == pytest.approx(-4.54911849237E-02 / 29421.015697, rel=1e-9)
    assert mulliken == [-0.260752, 0.130376, 0.130376]
    assert manifest['energies']['total'] == {'value': -17.219215816859677, 'units': 'hartree'}
    assert manifest['provenance']['software'] == [{'name': 'CP2K', 'version': '2024.1'}]
    assert structure['pbc'] == [True] * 3
    assert structure['lattice_vectors'] == [[6.0, 0.0, 0.0], [0.0, 6.0, 0.0], [0.0, 0.0, 6.0]]
    assert [atom['symbol'] for atom in structure['atoms']] == ['O', 'H', 'H']
    assert structure['atoms'][0]['position'] == [3.0, 3.0, 3.119262]
    assert structure['atoms'][1]['position'] == [3.0, 3.763239, 2.522369]
    # ATOMIC FORCES in [a.u.]; the gradient is their negative, atom by atom.
    assert shape == [3, 3]
    assert gradient == pytest.approx([-0.00000014, 0.00000007, 0.00104196,
                                      -0.00000003, -0.00002420, 0.00164091,
                                      0.00000004, 0.00002413, 0.00164090], abs=1e-12)
    # Nothing that names a machine survives in the archive.
    assert b'removed' not in out.read_bytes()


def test_real_optimization_trajectory(tmp_path):
    out = tmp_path/'geo.qvf'
    report = import_cp2k_xyz(REAL/'H2O-geo-pos-1.xyz', out)
    assert run(out)['ok']
    assert report['frames'] == 5 and report['atoms'] == 3 and report['times_fs'] is False
    assert (report['first_step'], report['last_step']) == (1, 5)
    assert report['energy_hartree'] == -17.2192706242 and report['cell_omitted']
    with Reader(out) as reader:
        metadata = reader.json('trajectory', 'metadata')
        structure = reader.json('structure', 'structure')
        shape, coords = floats(reader, 'trajectory', 'coords')
    assert shape == [5, 3, 3]
    assert metadata['energies'][0] == pytest.approx(-17.2192594714, abs=1e-12)
    assert metadata['energies'][-1] == pytest.approx(-17.2192706242, abs=1e-12)
    # First frame, first atom:  O  3.0000007365  2.9999999307  3.1123608499
    assert coords[:3] == pytest.approx([3.0000007365, 2.9999999307, 3.1123608499], abs=1e-12)
    assert structure['pbc'] == [False] * 3            # the file has no cell
    # The optimizer lowers the energy on every step of this run.
    assert metadata['energies'] == sorted(metadata['energies'], reverse=True)


def test_real_md_trajectory_times_and_energy(tmp_path):
    out = tmp_path/'md.qvf'
    report = import_cp2k_xyz(REAL/'H2O-md-pos-1.xyz', out)
    assert run(out)['ok']
    assert report['frames'] == 11 and report['times_fs'] is True
    assert (report['first_step'], report['last_step']) == (0, 10)
    with Reader(out) as reader:
        metadata = reader.json('trajectory', 'metadata')
        _, times = floats(reader, 'trajectory', 'times')
    assert metadata['kind'] == 'md'
    assert times == pytest.approx([0.5 * step for step in range(11)], abs=1e-12)
    # Step 0 is the geometry of the single-point run: same energy to the printed digits.
    single_point = import_cp2k_out(REAL/'H2O-ef.out', tmp_path/'ef.qvf')['energy_hartree']
    assert metadata['energies'][0] == pytest.approx(single_point, abs=5e-11)
    assert metadata['energies'][-1] == pytest.approx(-17.2187650900, abs=1e-12)


def test_real_density_cube_cell_and_electron_count(tmp_path):
    out = tmp_path/'rho.qvf'
    report = import_cp2k_cube(REAL/'Si-cubes-ELECTRON_DENSITY-1_0.cube', out, kind='volume.density')
    assert run(out)['ok']
    assert report['title_lines'] == ['-Quickstep-', 'ELECTRON DENSITY']
    assert report['shape'] == [18, 18, 18] and report['periodic'] is True
    # The cube was written with a stride; its 18 points still span the cell:
    # 18 * 0.285034 bohr = 2.715 angstrom, the fcc primitive vectors of the input.
    for row, expected in zip(report['cell_angstrom'],
                             ([0, 2.715, 2.715], [2.715, 0, 2.715], [2.715, 2.715, 0])):
        assert row == pytest.approx(expected, abs=1e-5)
    assert report['cell_volume_angstrom3'] == pytest.approx(2 * 2.715 ** 3, rel=1e-5)
    # Two silicon atoms with GTH pseudopotentials: 8 valence electrons.
    assert report['integral'] == pytest.approx(8.0, abs=1e-3)
    with Reader(out) as reader:
        structure = reader.json('structure', 'structure')
        grid = reader.json('volume', 'grid')
    assert [atom['symbol'] for atom in structure['atoms']] == ['Si', 'Si']
    assert structure['atoms'][1]['position'] == pytest.approx([2.565303 / BOHR] * 3, abs=1e-9)
    assert grid['includes_endpoint'] is False and grid['periodic'] == [True] * 3


def test_a_log_without_coordinates_says_why(tmp_path):
    # CP2K 2024.1 prints no coordinate block at PRINT_LEVEL LOW (seen in real
    # GEO_OPT, MD and VIBRATIONAL_ANALYSIS logs); cut it from the real log.
    text = (REAL/'H2O-ef.out').read_text()
    start = text.index(' MODULE QUICKSTEP: ATOMIC COORDINATES IN ANGSTROM')
    end = text.index('\n\n\n', start)
    low = tmp_path/'low.out'
    low.write_text(text[:start] + text[end:])
    with pytest.raises(ValueError, match='PRINT_LEVEL MEDIUM.*pos-1.xyz'):
        import_cp2k_out(low, tmp_path/'low.qvf')
    assert not (tmp_path/'low.qvf').exists()
