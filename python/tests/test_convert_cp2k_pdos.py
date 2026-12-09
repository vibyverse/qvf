"""The CP2K projected-DOS importer on real CP2K 2024.1 files (qvf.convert, issue #41).

fixtures/cp2k/cp2k-2024.1-pdos holds unmodified .pdos files and
fixtures/cp2k/cp2k-2026.2-pdos files cut from real CP2K 2026.2 output; their
READMEs describe the runs and the cut. The expected numbers are read off those files: the tests
check that the importer keeps what CP2K printed, not that the calculation
is right.
"""
import json
import os
from pathlib import Path
import struct

import pytest

from qvf import Reader
from qvf.cli import main
from qvf.convert import import_cp2k_cube, import_cp2k_pdos
from qvf.units import HARTREE_IN_EV
from qvf.validate import run

CP2K = Path(__file__).parent/'fixtures'/'cp2k'
REAL = CP2K/'cp2k-2024.1-pdos'
SI = REAL/'Si-pdos-k1-1.pdos'
SI_COMPONENTS = REAL/'Si-pdos-comp-k1-1.pdos'
LDOS = [REAL/'Si-ldos-k1-1.pdos', REAL/'Si-ldos-list1-1.pdos']
ALPHA = REAL/'O2-triplet-pdos-ALPHA_k1-1.pdos'
BETA = REAL/'O2-triplet-pdos-BETA_k1-1.pdos'
COMPONENTS = ['s', 'py', 'pz', 'px', 'd-2', 'd-1', 'd0', 'd+1', 'd+2']
MOF5 = [CP2K/'cp2k-2026.2-pdos'/f'mof5-cut-k{k}-1.pdos' for k in (1, 2, 3, 4)]
MOF5_CHANNELS = ['Zn s', 'Zn p', 'Zn d', 'Zn f', 'O s', 'O p', 'O d', 'C s', 'C p', 'C d',
                 'H s', 'H p']
# The uncut files of the MOF-5 run, when this machine has them.
MOF5_ORIGINAL = Path(os.environ.get(
    'QVF_CP2K_MOF5_PDOS_DIR',
    Path.home()/'gitlab'/'articles'/'vibe-viewer-article'/'build'/'freeze'/'runs'/'mof5'/'final'))


def table(path):
    """(eigenvalues, occupations, weight rows) of a .pdos file, as printed."""
    rows = [line.split() for line in path.read_text().splitlines()[2:]]
    return ([float(r[1]) for r in rows], [float(r[2]) for r in rows],
            [[float(v) for v in r[3:]] for r in rows])


def floats(reader, sid, role):
    tensor = reader.tensor(sid, role)
    return list(tensor.shape), [v for (v,) in struct.iter_unpack('<d', tensor.data)]


def integral(values, step):
    return step * (sum(values) - 0.5 * (values[0] + values[-1]))


def test_closed_shell_curves_integrate_to_the_columns(tmp_path):
    out = tmp_path/'si.qvf'
    report = import_cp2k_pdos(SI, out)
    assert run(out)['ok'] and report['findings'] == []
    assert report['sections'] == ['dos_total', 'dos_projected', 'states']
    assert report['n_spin'] == 1 and report['states'] == [12]
    assert report['iteration_step'] == 0 and report['structure_omitted'] is True
    assert report['channels'] == ['Si s', 'Si p', 'Si d']
    # E(Fermi) =     0.283520 a.u.
    assert report['fermi_energy_hartree'] == [0.283520]
    assert report['fermi_energy_ev'] == pytest.approx(0.283520 * HARTREE_IN_EV, abs=1e-12)
    width, step = report['broadening']['width_ev'], report['broadening']['step_ev']
    assert (report['broadening']['function'], width, step) == ('gaussian', 0.1, 0.02)
    eigenvalues, _, weights = table(SI)
    with Reader(out) as reader:
        manifest = reader.raw_manifest
        _, energies = floats(reader, 'dos_projected', 'energies')
        shape, curves = floats(reader, 'dos_projected', 'projections')
        total_shape, total = floats(reader, 'dos_total', 'dos')
    section = next(s for s in manifest['sections'] if s['id'] == 'dos_projected')
    assert section['n_spin'] == 1 and section['smearing'] == 0.1
    assert section['smearing_type'] == 'gaussian' and 'structure_ref' not in section
    assert section['fermi_energy_ev'] == report['fermi_energy_ev']
    assert section['channels'] == [
        {'label': 'Si s', 'l': 0, 'x_cp2k_kind': 'Si'},
        {'label': 'Si p', 'l': 1, 'x_cp2k_kind': 'Si'},
        {'label': 'Si d', 'l': 2, 'x_cp2k_kind': 'Si'}]
    n = len(energies)
    assert shape == [1, 3, n] and total_shape == [1, n]
    assert energies[1] - energies[0] == pytest.approx(step, abs=1e-12)
    # The grid is relative to the Fermi energy and reaches five widths past the states.
    assert energies[0] == pytest.approx((eigenvalues[0] - 0.283520) * HARTREE_IN_EV - 0.5)
    assert energies[-1] >= (eigenvalues[-1] - 0.283520) * HARTREE_IN_EV + 0.5
    # Each channel integrates to the sum of its column; the total DOS to the state count.
    for c in range(3):
        assert integral(curves[c * n:(c + 1) * n], step) == pytest.approx(
            sum(row[c] for row in weights), rel=1e-5)
    assert integral(total, step) == pytest.approx(12, rel=1e-5)
    # The projections of a state sum to 1 in the file, so the channels sum to the total.
    assert [sum(curves[c * n + i] for c in range(3)) for i in range(n)] == pytest.approx(
        total, abs=1e-6)
    # State 1 is the only s state below the Fermi energy: the s curve peaks there.
    below = [i for i in range(n) if energies[i] < 0]
    peak = max(below, key=lambda i: curves[i])
    assert energies[peak] == pytest.approx((eigenvalues[0] - 0.283520) * HARTREE_IN_EV,
                                           abs=step / 2)
    assert curves[peak] == pytest.approx(1 / (width * (2 * 3.141592653589793) ** 0.5), rel=1e-2)


def test_states_are_kept_as_written(tmp_path):
    out = tmp_path/'si.qvf'
    report = import_cp2k_pdos(SI_COMPONENTS, out)
    assert run(out)['ok'] and report['raw_states'] == "stored in the bands section 'states'"
    assert report['columns_not_converted'] == [
        'MO (the states keep their order, not their numbers)']
    eigenvalues, occupations, weights = table(SI_COMPONENTS)
    with Reader(out) as reader:
        kpath = reader.json('states', 'kpath')
        shape, stored = floats(reader, 'states', 'eigenvalues')
        _, electrons = floats(reader, 'states', 'occupations')
        projection_shape, projections = floats(reader, 'states', 'projections')
    assert shape == [1, 1, 12] and projection_shape == [1, 1, 12, 9]
    assert stored == [e * HARTREE_IN_EV for e in eigenvalues]
    assert electrons == occupations and sum(electrons) == 8.0
    assert projections == [w for row in weights for w in row]
    assert kpath['n_kpoints'] == 1 and kpath['n_bands'] == 12 and 'kpoints' not in kpath
    assert kpath['fermi'] == report['fermi_energy_ev']
    assert [c['label'] for c in kpath['channels']] == ['Si ' + name for name in COMPONENTS]
    assert [(c['l'], c.get('m')) for c in kpath['channels']] == [
        (0, None), (1, -1), (1, 0), (1, 1), (2, -2), (2, -1), (2, 0), (2, 1), (2, 2)]


def test_components_sum_to_the_shell_columns_of_the_other_run(tmp_path):
    # Si-pdos and Si-pdos-comp are the same calculation printed without and
    # with COMPONENTS: py + pz + px is the p column, to the printed digits.
    eigenvalues, _, shells = table(SI)
    again, _, components = table(SI_COMPONENTS)
    assert again == eigenvalues
    for shell, row in zip(shells, components):
        assert [row[0], sum(row[1:4]), sum(row[4:])] == pytest.approx(shell, abs=2e-8)
    step = import_cp2k_pdos(SI, tmp_path/'a.qvf')['broadening']['step_ev']
    import_cp2k_pdos(SI_COMPONENTS, tmp_path/'b.qvf')
    with Reader(tmp_path/'a.qvf') as reader:
        (_, _, n), by_shell = floats(reader, 'dos_projected', 'projections')
    with Reader(tmp_path/'b.qvf') as reader:
        _, by_component = floats(reader, 'dos_projected', 'projections')
    p = [sum(by_component[c * n + i] for c in (1, 2, 3)) for i in range(n)]
    assert p == pytest.approx(by_shell[n:2 * n], abs=1e-6)
    assert integral(p, step) == pytest.approx(sum(row[1] for row in shells), rel=1e-5)


def test_spin_polarised_run_gives_alpha_and_beta(tmp_path):
    out = tmp_path/'o2.qvf'
    report = import_cp2k_pdos([BETA, ALPHA], out)           # any order
    assert run(out)['ok']
    assert report['n_spin'] == 2 and report['states'] == [11, 9]
    assert [s['spin'] for s in report['sources']] == ['beta', 'alpha']
    # The files state -0.249267 (alpha) and -0.420876 (beta); the higher one is the reference.
    assert report['fermi_energy_hartree'] == [-0.249267, -0.420876]
    assert report['fermi_reference'] == 'the higher E(Fermi) of the two spin files'
    assert report['fermi_energy_ev'] == pytest.approx(-0.249267 * HARTREE_IN_EV, abs=1e-12)
    # bands needs one state count for both spins, so the states are not stored, and it says so.
    assert report['sections'] == ['dos_total', 'dos_projected']
    assert '11 and 9 states' in report['raw_states']
    assert 'Occupation' in report['columns_not_converted']
    step = report['broadening']['step_ev']
    with Reader(out) as reader:
        section = next(s for s in reader.raw_manifest['sections'] if s['id'] == 'dos_projected')
        _, energies = floats(reader, 'dos_projected', 'energies')
        shape, curves = floats(reader, 'dos_projected', 'projections')
        total_shape, total = floats(reader, 'dos_total', 'dos')
    n = len(energies)
    assert section['n_spin'] == 2 and shape == [2, 9, n] and total_shape == [2, n]
    assert [c['label'] for c in section['channels']] == ['O ' + name for name in COMPONENTS]
    assert all('spin' not in c and 'atom' not in c for c in section['channels'])
    for s, path in enumerate((ALPHA, BETA)):
        eigenvalues, _, weights = table(path)
        for c in range(9):
            start = (s * 9 + c) * n
            assert integral(curves[start:start + n], step) == pytest.approx(
                sum(row[c] for row in weights), rel=1e-5, abs=1e-9)
        assert integral(total[s * n:(s + 1) * n], step) == pytest.approx(
            len(eigenvalues), rel=1e-5)
    # The highest occupied alpha state is the zero of the energy axis: the alpha
    # px and py curves (states 6 and 7) have their last occupied peak there.
    zero = min(range(n), key=lambda i: abs(energies[i]))
    assert curves[1 * n + zero] + curves[3 * n + zero] > 5.0
    # No beta state lies within five widths of it (the nearest are 2.55 eV away).
    assert total[n + zero] == 0.0


def test_ldos_list_is_a_channel_group_without_atom_indices(tmp_path):
    out = tmp_path/'ldos.qvf'
    report = import_cp2k_pdos(LDOS, out)
    assert run(out)['ok']
    assert report['sources'][1]['list'] == 1 and report['sources'][1]['atoms'] == 1
    assert list(report['columns']) == ['Si', 'list 1 (1 atom)']
    with Reader(out) as reader:
        kpath = reader.json('states', 'kpath')
        (_, _, n_states, n_channels), weights = floats(reader, 'states', 'projections')
    assert (n_states, n_channels) == (12, 18)
    listed = kpath['channels'][9:]
    assert [c['label'] for c in listed] == ['list 1 (1 atom) ' + name for name in COMPONENTS]
    assert all(c['x_cp2k_list'] == 1 and c['x_cp2k_list_atoms'] == 1 and 'atom' not in c
               and 'x_cp2k_kind' not in c for c in listed)
    assert all(c['x_cp2k_kind'] == 'Si' for c in kpath['channels'][:9])
    # One of the two equivalent atoms: its s weight in state 1 is half the kind's.
    assert weights[0] == 1.0 and weights[9] == 0.49999996


def write(tmp_path, name, text):
    path = tmp_path/name
    path.write_text(text)
    return path


def test_files_of_different_runs_are_refused(tmp_path):
    text = SI.read_text()
    out = tmp_path/'no.qvf'
    other = write(tmp_path, 'other-k2-1.pdos', text.replace('kind Si', 'kind Ge'))
    assert import_cp2k_pdos([SI, other], tmp_path/'two-kinds.qvf')['channels'][3] == 'Ge s'
    for changed, reason in (
            (text.replace('-0.212338', '-0.212339'), 'different runs: the eigenvalues'),
            (text.replace('i = 0', 'i = 3'), 'different runs: the iteration step'),
            (text.replace('0.283520 a.u.', '0.283521 a.u.'), 'different runs: the Fermi energy'),
            (text.rsplit('\n', 2)[0] + '\n', 'different runs: the MO count'),
            (text, 'repeat a kind or list')):
        with pytest.raises(ValueError, match=reason):
            import_cp2k_pdos([SI, write(tmp_path, 'other-k2-1.pdos',
                                        changed.replace('kind Si', 'kind Ge')
                                        if changed is not text else changed)], out)
    with pytest.raises(ValueError, match='different runs: the iteration step'):
        import_cp2k_pdos([ALPHA, write(tmp_path, 'x-BETA_k1-3.pdos',
                                       BETA.read_text().replace('i = 0', 'i = 3'))], out)
    with pytest.raises(ValueError, match='with and without ALPHA_/BETA_'):
        import_cp2k_pdos([SI, ALPHA], out)
    with pytest.raises(ValueError, match='needs its ALPHA and its BETA'):
        import_cp2k_pdos([ALPHA], out)
    with pytest.raises(ValueError, match='same kinds, lists and columns'):
        import_cp2k_pdos([ALPHA, write(tmp_path, 'x-BETA_k1-1.pdos',
                                       BETA.read_text().replace('kind O', 'kind N'))], out)
    assert not out.exists()


def test_unexpected_layouts_are_refused(tmp_path):
    text = SI.read_text()
    out = tmp_path/'no.qvf'
    for changed, reason in (
            (text.replace('a.u.\n', 'eV\n', 1), 'CP2K 2024.1 form.*CP2K 2026.2 form'),
            (text.replace('Eigenvalue [a.u.]', 'Eigenvalue [eV]'), 'header this importer does'),
            (text.replace('  0.29034224', ''), 'each state needs'),
            (text.replace('  p  ', '  s  '), 'repeats a column label'),
            ('\n'.join(text.splitlines()[:2]) + '\n', 'its header lines and a state')):
        with pytest.raises(ValueError, match=reason):
            import_cp2k_pdos(write(tmp_path, 'bad-k1-1.pdos', changed), out)
    for options, reason in (({'broadening': 0}, 'positive Gaussian width'),
                            ({'step': 0.2}, 'no larger than the broadening'),
                            ({'structure': SI}, 'given together'),
                            ({'structure': SI, 'structure_format': 'xyz'},
                             'structure_format must be one of')):
        with pytest.raises(ValueError, match=reason):
            import_cp2k_pdos(SI, out, **options)
    with pytest.raises(ValueError, match='at least one file'):
        import_cp2k_pdos([], out)
    assert not out.exists()


def test_a_column_it_does_not_know_is_kept_and_named(tmp_path):
    report = import_cp2k_pdos(write(tmp_path, 'odd-k1-1.pdos',
                                    SI.read_text().replace('    d\n', '    q\n')),
                              tmp_path/'odd.qvf')
    assert report['columns_without_angular_momentum'] == ['Si q']
    with Reader(tmp_path/'odd.qvf') as reader:
        assert reader.json('states', 'kpath')['channels'][2] == {
            'label': 'Si q', 'x_cp2k_kind': 'Si'}


def test_structure_source_and_broadening_options(tmp_path):
    # The density cube of the #37 fixtures is the same two-atom silicon cell.
    cube = CP2K/'cp2k-2024.1'/'Si-cubes-ELECTRON_DENSITY-1_0.cube'
    out = tmp_path/'si.qvf'
    report = import_cp2k_pdos(SI, out, structure=cube, structure_format='cp2k-cube',
                              broadening=0.2, step=0.05, states=False)
    assert run(out)['ok']
    assert report['sections'] == ['structure', 'dos_total', 'dos_projected']
    assert report['structure']['format'] == 'cp2k-cube' and not report['structure_omitted']
    assert report['structure']['filename'] == cube.name and len(report['structure']['sha256']) == 64
    assert report['raw_states'] == 'not stored (states=False)'
    assert report['broadening']['width_ev'] == 0.2 and report['broadening']['step_ev'] == 0.05
    with Reader(out) as reader:
        sections = {s['id']: s for s in reader.raw_manifest['sections']}
        structure = reader.json('structure', 'structure')
        _, energies = floats(reader, 'dos_total', 'energies')
    assert [atom['symbol'] for atom in structure['atoms']] == ['Si', 'Si']
    assert structure['pbc'] == [True] * 3
    for sid in ('dos_total', 'dos_projected'):
        assert sections[sid]['structure_ref'] == 'structure' and sections[sid]['smearing'] == 0.2
    assert energies[1] - energies[0] == pytest.approx(0.05, abs=1e-12)
    # A QVF is a structure source too, if it has exactly one structure.
    geometry = tmp_path/'geometry.qvf'
    import_cp2k_cube(cube, geometry)
    again = import_cp2k_pdos(SI, tmp_path/'again.qvf', structure=geometry, structure_format='qvf')
    assert again['sections'] == ['structure', 'dos_total', 'dos_projected', 'states']
    with Reader(tmp_path/'again.qvf') as reader:
        assert reader.json('structure', 'structure') == structure
        assert next(s for s in reader.raw_manifest['sections']
                    if s['id'] == 'states')['structure_ref'] == 'structure'


def test_cli_takes_the_files_of_one_run(tmp_path, capsys):
    out = tmp_path/'o2.qvf'
    assert main(['convert', str(ALPHA), str(BETA), '--from', 'cp2k-pdos', '--to', 'qvf',
                 '-o', str(out), '--broadening', '0.05', '--energy-step', '0.01']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['format'] == 'cp2k-pdos' and report['n_spin'] == 2
    assert report['broadening']['width_ev'] == 0.05 and run(out)['ok']
    cube = CP2K/'cp2k-2024.1'/'Si-cubes-ELECTRON_DENSITY-1_0.cube'
    assert main(['convert', str(SI), '--from', 'cp2k-pdos', '--to', 'qvf', '-o',
                 str(tmp_path/'si.qvf'), '--structure', str(cube), '--structure-from',
                 'cp2k-cube', '--no-states']) == 0
    assert json.loads(capsys.readouterr().out)['sections'] == [
        'structure', 'dos_total', 'dos_projected']
    assert main(['convert', str(tmp_path/'si.qvf'), '--from', 'qvf', '--to', 'cp2k-pdos',
                 '-o', str(tmp_path/'back.pdos')]) == 2
    assert 'import-only' in capsys.readouterr().err
    assert main(['convert', str(SI), str(SI), '--from', 'xyz', '--to', 'qvf',
                 '-o', str(tmp_path/'no.qvf')]) == 2
    assert 'only cp2k-pdos import takes more than one input' in capsys.readouterr().err
    assert main(['convert', str(SI), '--from', 'cp2k-out', '--to', 'qvf', '--no-states',
                 '-o', str(tmp_path/'no.qvf')]) == 2
    assert 'apply only to cp2k-pdos import' in capsys.readouterr().err
    assert not (tmp_path/'no.qvf').exists()


def new_table(path):
    """(eigenvalues, occupations, totals, weight rows) of a CP2K 2026.2 file."""
    rows = [line.split() for line in path.read_text().splitlines()[4:]]
    return ([float(r[1]) for r in rows], [float(r[2]) for r in rows],
            [float(r[3]) for r in rows], [[float(v) for v in r[4:]] for r in rows])


def test_cp2k_2026_header_with_hoco_and_total_column(tmp_path):
    out = tmp_path/'mof5.qvf'
    report = import_cp2k_pdos(MOF5, out)
    assert run(out)['ok'] and report['findings'] == []
    assert report['header_layout'] == 'multi-line'
    assert report['sections'] == ['dos_total', 'dos_projected', 'states']
    assert report['n_spin'] == 1 and report['states'] == [40]
    # Total is not a channel; the report says it was checked and not converted.
    assert report['channels'] == MOF5_CHANNELS
    assert report['columns'] == {'Zn': ['s', 'p', 'd', 'f'], 'O': ['s', 'p', 'd'],
                                 'C': ['s', 'p', 'd'], 'H': ['s', 'p']}
    assert any(item.startswith('Total') for item in report['columns_not_converted'])
    # E(Fermi) =    -0.184562 a.u.; E(HOCO) the same, the eigenvalue of state 234.
    assert report['fermi_energy_hartree'] == [-0.184562]
    assert report['hoco_energy_hartree'] == [-0.184562]
    assert report['hoco_is_highest_occupied_eigenvalue'] == [True]
    assert report['fermi_energy_ev'] == pytest.approx(-0.184562 * HARTREE_IN_EV, abs=1e-12)
    # CP2K prints -5.022195 eV with its own conversion factor.
    assert report['fermi_energy_ev'] == pytest.approx(-5.022195, abs=2e-5)
    # The Total columns of the four kinds sum to 1 for every state, to the printed digits.
    assert report['kind_totals_sum']['min'] == pytest.approx(1, abs=2.5e-8)
    assert report['kind_totals_sum']['max'] == pytest.approx(1, abs=2.5e-8)
    tables = [new_table(path) for path in MOF5]
    for state in range(40):
        assert sum(t[2][state] for t in tables) == pytest.approx(1, abs=2.5e-8)
        for _, _, totals, weights in tables:
            assert sum(weights[state]) == pytest.approx(totals[state], abs=3e-8)
    step = report['broadening']['step_ev']
    with Reader(out) as reader:
        section = next(s for s in reader.raw_manifest['sections'] if s['id'] == 'dos_projected')
        (_, n_channels, n), curves = floats(reader, 'dos_projected', 'projections')
        _, total = floats(reader, 'dos_total', 'dos')
        _, eigenvalues = floats(reader, 'states', 'eigenvalues')
        shape, projections = floats(reader, 'states', 'projections')
    assert n_channels == 12 and shape == [1, 1, 40, 12]
    assert [(c['label'], c['l'], c['x_cp2k_kind']) for c in section['channels']][:5] == [
        ('Zn s', 0, 'Zn'), ('Zn p', 1, 'Zn'), ('Zn d', 2, 'Zn'), ('Zn f', 3, 'Zn'), ('O s', 0, 'O')]
    assert eigenvalues == [e * HARTREE_IN_EV for e in tables[0][0]]
    assert projections == [w for state in range(40) for t in tables for w in t[3][state]]
    columns = [[row[c] for row in t[3]] for t in tables for c in range(len(t[3][0]))]
    for c, column in enumerate(columns):
        assert integral(curves[c * n:(c + 1) * n], step) == pytest.approx(sum(column), rel=1e-5)
    assert integral(total, step) == pytest.approx(40, rel=1e-5)


def test_cp2k_2026_layout_refusals(tmp_path):
    text = MOF5[3].read_text()
    out = tmp_path/'no.qvf'
    both = 'CP2K 2024.1 form.*CP2K 2026.2 form'
    for changed, reason in (
            (text.replace('# E(HOCO)', '# E(LUCO)'), both),
            (text.replace('# E(HOCO)  =    -0.184562 a.u. =    -5.022195 eV\n', ''), both),
            (text.replace('Energy[a.u.]', 'Energy[eV]'), both),
            (text.replace('  Total  ', '  Sum    '), both),
            (text.replace('=    -5.022195 eV', '=    -5.122195 eV', 1),
             'a.u. and eV values of E\\(Fermi\\) disagree'),
            (text.replace('0.00748438', '0.00748538', 1),
             'Total of state 1 is not the sum of its projection columns'),
            ('\n'.join(text.splitlines()[:4]) + '\n', 'its header lines and a state')):
        assert changed != text
        with pytest.raises(ValueError, match=reason):
            import_cp2k_pdos(write(tmp_path, 'bad-k4-1.pdos', changed), out)
    with pytest.raises(ValueError, match='different runs: their header layouts differ'):
        import_cp2k_pdos([SI, MOF5[3]], out)
    with pytest.raises(ValueError, match=r'different runs: the E\(HOCO\)'):
        import_cp2k_pdos([MOF5[0], write(tmp_path, 'other-k4-1.pdos', text.replace(
            '# E(HOCO)  =    -0.184562 a.u. =    -5.022195 eV',
            '# E(HOCO)  =    -0.184563 a.u. =    -5.022222 eV'))], out)
    assert not out.exists()


def test_a_single_line_header_reports_no_hoco_or_total(tmp_path):
    report = import_cp2k_pdos(SI, tmp_path/'si.qvf')
    assert report['header_layout'] == 'single-line'
    assert report['hoco_energy_hartree'] is None and report['kind_totals_sum'] is None
    assert report['hoco_is_highest_occupied_eigenvalue'] is None


@pytest.mark.skipif(not all((MOF5_ORIGINAL/f'mof5-final-k{k}-1.pdos').is_file()
                            for k in (1, 2, 3, 4)),
                    reason='the uncut CP2K 2026.2 MOF-5 .pdos files are not on this machine')
def test_the_uncut_mof5_files_convert(tmp_path):
    sources = [MOF5_ORIGINAL/f'mof5-final-k{k}-1.pdos' for k in (1, 2, 3, 4)]
    out = tmp_path/'mof5.qvf'
    report = import_cp2k_pdos(sources, out)
    assert run(out)['ok'] and report['findings'] == []
    assert report['header_layout'] == 'multi-line' and report['channels'] == MOF5_CHANNELS
    assert report['sections'] == ['dos_total', 'dos_projected', 'states']
    tables = [new_table(path) for path in sources]
    states = len(tables[0][0])
    assert report['states'] == [states] and states > 40
    for state in range(states):
        assert sum(t[2][state] for t in tables) == pytest.approx(1, abs=2.5e-8)
    assert report['kind_totals_sum']['min'] == pytest.approx(1, abs=2.5e-8)
    assert report['kind_totals_sum']['max'] == pytest.approx(1, abs=2.5e-8)
    assert report['hoco_is_highest_occupied_eigenvalue'] == [True]
