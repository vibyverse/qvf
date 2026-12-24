"""VASP result import: LOCPOT, ELFCAR, OUTCAR and vasprun.xml (qvf.convert, issue #37).

The fixtures under fixtures/vasp are synthetic: written by hand from the
VASP wiki and the labels of the file layouts, not produced by VASP, with
round numbers so that every converted value can be checked by hand.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

import pytest

from qvf import Reader
from qvf.cli import main
from qvf.convert import import_elfcar, import_locpot, import_outcar, import_vasprun
from qvf.validate import run

FIXTURES = Path(__file__).parent/'fixtures'/'vasp'
BOHR = 1.8897261246257702       # bohr per angstrom
HARTREE = 27.211386245988       # eV
FORCE = 1 / (HARTREE * BOHR)    # eV/angstrom -> hartree/bohr
# 1 kB = 1e8 Pa; 1 hartree/bohr^3 = 2.9421015697e13 Pa (spec section 4.3).
KB = 1e8 / 2.9421015697e13
HEAD = """synthetic cell
1.0
  3.0 0.0 0.0
  0.0 4.0 0.0
  1.0 0.0 5.0
Si
2
Direct
0 0 0
0.5 0.5 0.5
"""
SHAPE = (2, 3, 4)


def field(x, y, z, scale=1.0):
    return scale * (1 + x + 10 * y + 100 * z)


def grid_text(scale=1.0):
    nx, ny, nz = SHAPE
    values = [field(x, y, z, scale) for z in range(nz) for y in range(ny) for x in range(nx)]
    rows = [' '.join(f'{v:.11E}' for v in values[k:k + 5]) for k in range(0, len(values), 5)]
    return f"\n   {nx}   {ny}   {nz}\n" + '\n'.join(rows) + '\n'


def write(tmp_path, text, name):
    path = tmp_path/name
    path.write_text(text)
    return path


def floats(reader, sid, role):
    tensor = reader.tensor(sid, role)
    return list(tensor.shape), [v for (v,) in struct.iter_unpack('<d', tensor.data)]


def test_locpot_keeps_ev_values_without_volume_scaling(tmp_path):
    out = tmp_path/'locpot.qvf'
    report = import_locpot(write(tmp_path, HEAD + grid_text(), 'LOCPOT'), out)
    assert run(out)['ok']
    assert report['sections'] == ['structure', 'potential'] and report['units'] == 'ev'
    assert report['source']['filename'] == 'LOCPOT' and len(report['source']['sha256']) == 64
    with Reader(out) as reader:
        assert reader.section('potential').kind == 'volume.generic'
        grid = reader.json('potential', 'grid')
        shape, data = floats(reader, 'potential', 'data')
        software = reader.raw_manifest['provenance']['software']
    assert software == [{'name': 'VASP'}]
    assert grid['units'] == {'data': 'ev'} and grid['includes_endpoint'] is False
    assert grid['periodic'] == [True] * 3
    assert grid['voxel_vectors'][2] == pytest.approx([1 * BOHR / 4, 0, 5 * BOHR / 4])
    nx, ny, nz = SHAPE
    assert shape == [nx, ny, nz]
    # Stored value at (x, y, z) is the file value: no division by the 60 A^3 cell.
    for x, y, z in ((0, 0, 0), (1, 2, 3), (1, 0, 2)):
        assert data[(x * ny + y) * nz + z] == field(x, y, z)


def test_locpot_spin_and_noncollinear_grids(tmp_path):
    out = tmp_path/'two.qvf'
    report = import_locpot(write(tmp_path, HEAD + grid_text() + grid_text(-2.0), 'LOCPOT'), out)
    assert report['sections'] == ['structure', 'potential_up', 'potential_down']
    assert report['grids_omitted'] == 0
    with Reader(out) as reader:
        assert floats(reader, 'potential_down', 'data')[1][0] == -2.0
    out = tmp_path/'four.qvf'
    text = HEAD + ''.join(grid_text(s) for s in (1.0, 2.0, 3.0, 4.0))
    report = import_locpot(write(tmp_path, text, 'LOCPOT4'), out)
    assert run(out)['ok']
    assert report['sections'] == ['structure', 'potential'] and report['grids_omitted'] == 3


def test_elfcar_is_dimensionless_and_spin_resolved(tmp_path):
    out = tmp_path/'elf.qvf'
    text = HEAD + grid_text(0.001) + grid_text(0.002)
    report = import_elfcar(write(tmp_path, text, 'ELFCAR'), out)
    assert run(out)['ok']
    assert report['sections'] == ['structure', 'elf_up', 'elf_down']
    assert report['maximum'] == pytest.approx([0.322, 0.644])
    with Reader(out) as reader:
        assert reader.section('elf_up').kind == 'volume.elf'
        assert reader.json('elf_down', 'grid')['units'] == {'data': 'dimensionless'}
        assert floats(reader, 'elf_down', 'data')[1][0] == pytest.approx(0.002)
    four = HEAD + ''.join(grid_text(0.001) for _ in range(4))
    with pytest.raises(ValueError, match='grids'):
        import_elfcar(write(tmp_path, four, 'ELFCAR4'), tmp_path/'bad.qvf')
    assert not (tmp_path/'bad.qvf').exists()


def test_outcar_steps_energy_forces_stress_and_modes(tmp_path):
    out = tmp_path/'outcar.qvf'
    report = import_outcar(FIXTURES/'OUTCAR', out)
    assert run(out)['ok']
    assert report['program_version'] == '6.3.0' and report['frames'] == 2
    assert report['species'] == ['Si', 'C'] and report['counts'] == [1, 1]
    assert report['sections'] == ['structure', 'forces', 'trajectory', 'vibrations']
    assert report['modes'] == 3 and report['imaginary_modes'] == 1
    assert report['blocks_not_converted'] == ['eigenvectors after division by SQRT(mass)']
    assert report['trajectory_stress_frames_omitted'] == 2
    assert report['source']['sha256'] == hashlib.sha256((FIXTURES/'OUTCAR').read_bytes()).hexdigest()
    with Reader(out) as reader:
        manifest = reader.raw_manifest
        structure = reader.json('structure', 'structure')
        metadata = reader.json('trajectory', 'metadata')
        _, gradient = floats(reader, 'forces', 'gradient')
        _, stress = floats(reader, 'forces', 'stress')
        shape, coords = floats(reader, 'trajectory', 'coords')
        _, lattice = floats(reader, 'trajectory', 'lattice')
        _, frame_gradient = floats(reader, 'trajectory', 'gradient')
        modes = reader.json('vibrations', 'metadata')
        mode_shape, displacements = floats(reader, 'vibrations', 'displacements')
    # The last ionic step is the structure; its results are the root results.
    assert [a['symbol'] for a in structure['atoms']] == ['Si', 'C']
    assert structure['lattice_vectors'][0] == [4.2, 0.0, 0.0]
    assert structure['atoms'][1]['position'] == [2.1, 2.5, 3.1]
    assert manifest['energies']['total'] == {'value': pytest.approx(-10.5 / HARTREE),
                                             'units': 'hartree'}
    assert manifest['provenance']['software'] == [{'name': 'VASP', 'version': '6.3.0'}]
    assert manifest['provenance']['fermi_energy'] == {'value': 1.5, 'units': 'ev'}
    # Gradient = -force; force (0.01, 0, 0) eV/A on atom 0, (-0.01, 0, 0.02) on atom 1.
    assert gradient == pytest.approx([-0.01 * FORCE, 0, 0, 0.01 * FORCE, 0, -0.02 * FORCE])
    # 'in kB' 1 2 3 (XX YY ZZ), XY 0, YZ 0.5, ZX 0: VASP prints -dE/d(strain),
    # QVF stores +dE/d(strain) / V, so the sign flips.
    assert stress == pytest.approx([-1 * KB, 0, 0, 0, -2 * KB, -0.5 * KB, 0, -0.5 * KB, -3 * KB],
                                   rel=1e-9)
    assert -(stress[0] + stress[4] + stress[8]) / 3 == pytest.approx(2.0 * KB, rel=1e-9)
    assert shape == [2, 2, 3] and coords[3:6] == [2.0, 2.5, 3.0] and coords[9:] == [2.1, 2.5, 3.1]
    assert lattice[0] == 4.0 and lattice[9] == 4.2
    assert metadata['energies'] == pytest.approx([-10.0 / HARTREE, -10.5 / HARTREE])
    assert metadata['pbc'] == [True] * 3 and 'kind' not in metadata
    assert frame_gradient[:3] == pytest.approx([-0.1 * FORCE, 0.2 * FORCE, -0.3 * FORCE])
    assert modes['frequencies'] == [1000.692286, 500.346143, -100.069229]
    assert modes['imaginary'] == [False, False, True]
    assert 'displacement_convention' not in modes
    assert mode_shape == [3, 2, 3] and displacements[:6] == [0.6, 0, 0, -0.8, 0, 0]


def test_outcar_embeds_the_source_and_refuses_incomplete_files(tmp_path):
    out = tmp_path/'embedded.qvf'
    report = import_outcar(FIXTURES/'OUTCAR', out, embed_source=True)
    assert run(out)['ok'] and report['source_embedded']
    with Reader(out) as reader:
        section = next(s for s in reader.raw_manifest['sections'] if s['id'] == 'run_record')
        files = reader.json('run_record', 'files')
    assert section['program'] == 'vasp' and section['program_version'] == '6.3.0'
    assert section['members']['log']['sha256'] == report['source']['sha256']
    assert files == {'log': {'filename': 'OUTCAR'}}
    text = (FIXTURES/'OUTCAR').read_text()
    cut = text[:text.index('FREE ENERGIE')]
    with pytest.raises(ValueError, match='no completed ionic step'):
        import_outcar(write(tmp_path, cut, 'OUTCAR.cut'), tmp_path/'cut.qvf')
    assert not (tmp_path/'cut.qvf').exists()
    # A second, interrupted step is dropped and reported.
    first = text.index('POSITION')
    second = text.index('POSITION', first + 1)
    partial = text[:text.index('FREE ENERGIE', second)]
    report = import_outcar(write(tmp_path, partial, 'OUTCAR.partial'), tmp_path/'partial.qvf')
    assert report['frames'] == 1 and report['incomplete_last_step_omitted']
    assert report['energy_ev'] == -10.0
    bad = text.replace('XX          YY          ZZ          XY          YZ          ZX',
                       'XX          YY          ZZ          XY          XZ          YZ')
    with pytest.raises(ValueError, match='XX YY ZZ XY YZ ZX'):
        import_outcar(write(tmp_path, bad, 'OUTCAR.bad'), tmp_path/'bad.qvf')


def test_vasprun_steps_bands_and_dos(tmp_path):
    out = tmp_path/'vasprun.qvf'
    report = import_vasprun(FIXTURES/'vasprun.xml', out)
    assert run(out)['ok']
    assert report['program_version'] == '6.3.0' and report['frames'] == 2
    assert report['sections'] == ['structure', 'forces', 'trajectory', 'bands', 'dos_total',
                                  'dos_projected']
    assert report['energies_ev'] == {'e_fr_energy': -10.5, 'e_wo_entrp': -10.501,
                                     'e_0_energy': -10.5005}
    assert report['trajectory_kind'] == 'optimization'
    assert report['frozen_atoms'] == 1 and report['partially_fixed_atoms_omitted'] == 1
    assert report['finalpos_differs_from_last_step'] is False
    assert report['elements_not_converted'] == ['dynmat']
    # sum_k w_k sum_b occ = 0.25 * 2 + 0.75 * 2 = 2 = NELECT / 2: one state holds 2 electrons.
    assert report['occupation_sum'] == pytest.approx(2.0) and report['occupation_factor'] == 2.0
    with Reader(out) as reader:
        manifest = reader.raw_manifest
        structure = reader.json('structure', 'structure')
        metadata = reader.json('trajectory', 'metadata')
        _, gradient = floats(reader, 'forces', 'gradient')
        _, stress = floats(reader, 'forces', 'stress')
        _, coords = floats(reader, 'trajectory', 'coords')
        kpath = reader.json('bands', 'kpath')
        shape, eigenvalues = floats(reader, 'bands', 'eigenvalues')
        _, occupations = floats(reader, 'bands', 'occupations')
        _, energies = floats(reader, 'dos_total', 'energies')
        dos_shape, dos = floats(reader, 'dos_total', 'dos')
        projected_shape, projected = floats(reader, 'dos_projected', 'projections')
        sections = {s['id']: s for s in manifest['sections']}
    # Fractional (0.5, 0.5, 0.5) in the last basis (4.2,0,0), (0,5,0), (1,0,6).
    assert structure['atoms'][1]['position'] == pytest.approx([2.6, 2.5, 3.0])
    assert structure['lattice_vectors'][2] == [1.0, 0.0, 6.0]
    assert manifest['constraints'] == {'frozen_atoms': [0]}
    assert manifest['energies']['total']['value'] == pytest.approx(-10.5 / HARTREE)
    assert manifest['provenance']['fermi_energy'] == {'value': 1.5, 'units': 'ev'}
    assert gradient == pytest.approx([-0.01 * FORCE, 0, 0, 0.01 * FORCE, 0, -0.02 * FORCE])
    assert stress == pytest.approx([-1 * KB, 0, 0, 0, -2 * KB, -0.5 * KB, 0, -0.5 * KB, -3 * KB],
                                   rel=1e-9)
    assert coords[3:6] == pytest.approx([2.0, 2.5, 3.0])
    assert metadata['kind'] == 'optimization' and 'timestep_fs' not in metadata
    assert metadata['energies'] == pytest.approx([-10.0 / HARTREE, -10.5 / HARTREE])
    assert kpath['kpoints'] == [[0, 0, 0], [0.5, 0, 0]] and kpath['fermi'] == 1.5
    assert (kpath['n_spin'], kpath['n_kpoints'], kpath['n_bands']) == (1, 2, 3)
    assert shape == [1, 2, 3] and eigenvalues == [-6.0, 1.0, 4.0, -5.0, 1.2, 4.5]
    assert occupations == [2.0, 2.0, 0.0, 2.0, 2.0, 0.0]
    # DOS energies are relative to E_F = 1.5 eV.
    assert energies == [-7.5, -2.5, 0.0, 2.5]
    assert dos_shape == [1, 4] and dos == [0.0, 0.8, 0.4, 0.2]
    assert sections['dos_total']['fermi_energy_ev'] == 1.5 and sections['dos_total']['n_spin'] == 1
    channels = sections['dos_projected']['channels']
    assert channels[0] == {'atom': 0, 'label': 'Si1 s', 'l': 0}
    assert channels[1] == {'atom': 0, 'label': 'Si1 py', 'l': 1, 'm': -1}
    assert channels[7] == {'atom': 1, 'label': 'C2 px', 'l': 1, 'm': 1}
    assert projected_shape == [1, 8, 4]
    assert projected[4:8] == [0.0, 0.01, 0.04, 0.07]       # Si1 py
    assert projected[28:32] == [0.0, 0.13, 0.16, 0.19]     # C2 px


def test_vasprun_variants(tmp_path):
    text = (FIXTURES/'vasprun.xml').read_text()
    # An occupation sum that matches neither NELECT nor NELECT / 2: not stored.
    odd = text.replace('<i name="NELECT">      4.00000000</i>', '<i name="NELECT">      5.00000000</i>')
    report = import_vasprun(write(tmp_path, odd, 'odd.xml'), tmp_path/'odd.qvf')
    assert report['occupations'] is False
    with Reader(tmp_path/'odd.qvf') as reader:
        assert reader.section('bands').member('occupations') is None
    # Molecular dynamics: the time step is POTIM in fs.
    md = text.replace('name="IBRION">     2<', 'name="IBRION">     0<')
    report = import_vasprun(write(tmp_path, md, 'md.xml'), tmp_path/'md.qvf', embed_source=True)
    assert run(tmp_path/'md.qvf')['ok']
    with Reader(tmp_path/'md.qvf') as reader:
        metadata = reader.json('trajectory', 'metadata')
        section = next(s for s in reader.raw_manifest['sections'] if s['id'] == 'run_record')
    assert metadata['kind'] == 'md' and metadata['timestep_fs'] == 0.5
    assert section['members']['log']['sha256'] == report['source']['sha256']
    # VASP writes stresses with numerical noise: the symmetric part is stored.
    noisy = text.replace('<v>       0.00000000       0.50000000       3.00000000 </v>',
                         '<v>       0.00000000       0.80000000       3.00000000 </v>')
    assert noisy != text
    report = import_vasprun(write(tmp_path, noisy, 'noisy.xml'), tmp_path/'noisy.qvf')
    assert run(tmp_path/'noisy.qvf')['ok']
    assert report['stress_asymmetry_kb'] == pytest.approx(0.3)
    with Reader(tmp_path/'noisy.qvf') as reader:
        _, stress = floats(reader, 'forces', 'stress')
    assert stress[5] == stress[7] == pytest.approx(-0.65 * KB)
    # With PSTRESS, e_fr_energy is E + P V; the volume of the last cell is 126 cubic angstrom.
    pressed = text.replace('<i name="NELECT">', '<i name="PSTRESS">     10.00000000</i>\n   <i name="NELECT">')
    report = import_vasprun(write(tmp_path, pressed, 'pressed.xml'), tmp_path/'pressed.qvf')
    assert report['pstress_kb'] == 10.0 and report['energies_ev']['e_fr_energy'] == -10.5
    with Reader(tmp_path/'pressed.qvf') as reader:
        total = reader.raw_manifest['energies']['total']['value']
        energies = reader.json('trajectory', 'metadata')['energies']
    assert total == pytest.approx((-10.5 - 10.0 * 126.0 / 1602.176634) / HARTREE)
    assert energies[-1] == pytest.approx(total)
    # A noncollinear run: density of states, then its x, y and z magnetization.
    start = text.index('<dos>')
    four = text[:start] + re.sub(
        r'<set comment="spin 1">(.*?)</set>',
        lambda m: m[0] + ''.join(
            f'<set comment="spin {k}">'
            + re.sub(r'<r>\s*(\S+)[^<]*', lambda row: re.sub(
                r'(?<=\s)-?[0-9.]+(?=\s)', '-0.0300', row[0]).replace('-0.0300', row[1], 1), m[1])
            + '</set>' for k in (2, 3, 4)),
        text[start:], flags=re.S)
    report = import_vasprun(write(tmp_path, four, 'four.xml'), tmp_path/'four.qvf')
    assert run(tmp_path/'four.qvf')['ok']
    assert report['dos_magnetization_omitted_max'] == pytest.approx(0.03)
    assert report['projected_dos'] and report['projected_dos_omitted'] is None
    import_vasprun(FIXTURES/'vasprun.xml', tmp_path/'one.qvf')
    with Reader(tmp_path/'four.qvf') as noncollinear, Reader(tmp_path/'one.qvf') as plain:
        for member in (('dos_total', 'dos'), ('dos_projected', 'projections')):
            assert floats(noncollinear, *member) == floats(plain, *member)
    # A final structure that is not the last step is reported, not stored.
    moved = text[:text.index('<structure name="finalpos"')] + text[text.index(
        '<structure name="finalpos"'):].replace('0.50000000       0.50000000       0.50000000',
                                               '0.50000000       0.50000000       0.60000000')
    report = import_vasprun(write(tmp_path, moved, 'moved.xml'), tmp_path/'moved.qvf')
    assert report['finalpos_differs_from_last_step'] is True
    for bad, message in ((text.replace('<modeling>', '<other>').replace('</modeling>', '</other>'),
                          'modeling root'),
                         ('<!DOCTYPE x [<!ENTITY a "b">]>' + text, 'DOCTYPE'),
                         (text.replace('<field>occ</field>', '<field>weight</field>'), 'fields'),
                         (text.replace('<v>       5.00000000      20.00000000       0.00000000 </v>',
                                       '<v>       7.00000000      20.00000000       0.00000000 </v>'),
                          'not symmetric')):
        with pytest.raises(ValueError, match=message):
            import_vasprun(write(tmp_path, bad, 'bad.xml'), tmp_path/'bad.qvf')
        assert not (tmp_path/'bad.qvf').exists()


def test_cli_imports_and_refuses_export(tmp_path, capsys):
    out = tmp_path/'cli.qvf'
    assert main(['convert', str(FIXTURES/'OUTCAR'), '--from', 'vasp-outcar', '--to', 'qvf',
                 '-o', str(out), '--embed-source']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['format'] == 'vasp-outcar' and report['source_embedded'] and run(out)['ok']
    assert main(['convert', str(FIXTURES/'vasprun.xml'), '--from', 'vasprun', '--to', 'qvf',
                 '-o', str(tmp_path/'v.qvf')]) == 0
    locpot = write(tmp_path, HEAD.replace('Si\n', '') + grid_text(), 'LOCPOT')
    assert main(['convert', str(locpot), '--from', 'vasp-locpot', '--to', 'qvf',
                 '-o', str(tmp_path/'l.qvf'), '--species', 'Si']) == 0
    assert main(['convert', str(locpot), '--from', 'vasp-elfcar', '--to', 'qvf',
                 '-o', str(tmp_path/'e.qvf'), '--species', 'Si']) == 0
    capsys.readouterr()
    assert main(['convert', str(out), '--from', 'qvf', '--to', 'vasprun',
                 '-o', str(tmp_path/'x.xml')]) == 2
    assert 'import-only' in capsys.readouterr().err
    assert main(['convert', str(locpot), '--from', 'vasp-locpot', '--to', 'qvf',
                 '-o', str(tmp_path/'n.qvf'), '--species', 'Si', '--embed-source']) == 2
