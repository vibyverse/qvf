"""CP2K runs from several files: intensities, cells, DCD, logs and .wfn (issue #37).

The fixtures are real CP2K 2026.2 and 2024.1 output; the README of each
folder says how they were made. Expected numbers are read off the files or
recomputed from other quantities the same run printed.
"""
from pathlib import Path
import json
import math
import re
import struct

import pytest

from qvf import Reader
from qvf._cp2k import _basis_library, _basis_sets
from qvf.cli import main
from qvf.convert import (import_cp2k_dcd, import_cp2k_out, import_cp2k_wfn,
                         import_cp2k_xyz)
from qvf.validate import run

FIXTURES = Path(__file__).parent/'fixtures'/'cp2k'
NEW = FIXTURES/'cp2k-2026.2'
OLD = FIXTURES/'cp2k-2024.1-steps'
BOHR = 0.529177210903


def floats(archive, sid, role):
    with Reader(archive) as reader:
        tensor = reader.tensor(sid, role)
        return list(tensor.shape), [v for (v,) in struct.iter_unpack('<d', tensor.data)]


def payload(archive, sid, role):
    with Reader(archive) as reader:
        return reader.json(sid, role)


# -- intensities ----------------------------------------------------------------

def replicas(text, label, pattern):
    """Quantity printed after each '+ D' displacement: (atom, axis) -> values."""
    found, key, lines = {}, None, text.splitlines()
    for number, line in enumerate(lines):
        match = re.search(r'particle:\s+(\d+)\s+coordinate: (\w) ([+-]) D', line)
        if match:
            key = (int(match[1]) - 1, 'XYZ'.index(match[2])) if match[3] == '+' else None
        if label in line and key is not None:
            found[key] = [float(v) for v in re.findall(pattern, lines[number + 1])][:3]
    return found


def test_ir_intensities_are_km_per_mol(tmp_path):
    """Recomputed from the finite-difference dipoles (Debye, displacement 0.01
    bohr) and the modes of the same log: 42.2561 km/mol per (D/A)^2/amu."""
    log = NEW/'water-ir.out'
    report = import_cp2k_out(log, tmp_path/'ir.qvf')
    assert run(tmp_path/'ir.qvf')['ok'] and report['ir_intensities']
    assert not report['intensities_of_a_periodic_cell'] and not report['mode_values_not_stored']
    metadata = payload(tmp_path/'ir.qvf', 'vibrations', 'metadata')
    assert metadata['ir_intensities'] == [70.250653750, 19.530016275, 96.646276784]
    _, modes = floats(tmp_path/'ir.qvf', 'vibrations', 'displacements')
    dipole = replicas(log.read_text(), 'Dipole moment [Debye]', r'=\s*(-?[\d.]+)')
    for k, stored in enumerate(metadata['ir_intensities']):
        mode = modes[9 * k:9 * k + 9]
        norm = math.sqrt(sum(v * v for v in mode))
        change = [0.0] * 3
        for axis in range(3):
            # A rigid shift leaves the dipole of a neutral molecule unchanged.
            rest = [sum(dipole[a, axis][x] for a in range(3)) / 3 for x in range(3)]
            for atom in range(3):
                for x in range(3):
                    change[x] += (dipole[atom, axis][x] - rest[x]) / (0.01 * BOHR) \
                        * mode[3 * atom + axis] / norm
        value = 42.2561 * sum(v * v for v in change) / metadata['reduced_masses'][k]
        assert value == pytest.approx(stored, rel=0.05)       # one-sided differences


def test_raman_activities_are_a4_per_amu(tmp_path):
    """45 a'^2 + 7 g'^2 from the polarizabilities (bohr^3) H2's log prints."""
    log = NEW/'h2-raman.out'
    assert import_cp2k_out(log, tmp_path/'r.qvf')['raman_activities']
    assert run(tmp_path/'r.qvf')['ok']
    stored = payload(tmp_path/'r.qvf', 'vibrations', 'metadata')['raman_activities'][0]
    polar = replicas(log.read_text(), 'POLAR| Polarizability tensor', r'-?\d+\.\d+')
    xx, yy, zz = ((b - a) / 0.02 * BOHR ** 2 / math.sqrt(1.00794 / 2)
                  for a, b in zip(polar[0, 2], polar[1, 2]))
    mean = (xx + yy + zz) / 3
    spread = ((xx - yy) ** 2 + (yy - zz) ** 2 + (zz - xx) ** 2) / 2
    assert 45 * mean ** 2 + 7 * spread == pytest.approx(stored, rel=1e-5)


def test_an_overflowed_intensity_is_left_out(tmp_path):
    text = (NEW/'water-ir.out').read_text()
    line = next(row for row in text.splitlines() if 'IR int' in row)
    (tmp_path/'stars.out').write_text(text.replace(line, line[:22] + '  ************' * 3))
    report = import_cp2k_out(tmp_path/'stars.out', tmp_path/'s.qvf')
    assert report['modes'] == 3 and not report['ir_intensities']


# -- cells and DCD ---------------------------------------------------------------

def npt(tmp_path, **options):
    out = tmp_path/'npt.qvf'
    return out, import_cp2k_xyz(NEW/'si-npt-pos-1.xyz', out, cell=NEW/'si-npt-1.cell',
                                cell_format='cp2k-cell', **options)


def test_a_variable_cell_run_with_every_file(tmp_path):
    out, report = npt(tmp_path, log=NEW/'si-npt.out', energies=NEW/'si-npt-1.ener',
                      forces=NEW/'si-npt-frc-1.xyz', velocities=NEW/'si-npt-vel-1.xyz')
    assert run(out)['ok'] and report['cell_varies'] and report['log_steps_matched']
    assert report['program_version'] == '2026.2' and report['temperatures']
    metadata = payload(out, 'trajectory', 'metadata')
    assert (metadata['kind'], metadata['ensemble'], metadata['timestep_fs']) == ('md', 'npt', 1.0)
    shape, lattice = floats(out, 'trajectory', 'lattice')
    assert shape == [5, 3, 3] and lattice[:3] == [0.0, 2.7, 2.7]
    assert lattice[-9:-6] == [-0.3448920422, 3.6185154959, 3.3662398200]
    assert payload(out, 'structure', 'structure')['lattice_vectors'][0] == lattice[-9:-6]
    # ' Si  0.0001762957 ...' in bohr per atomic time unit, 21.8769 A/fs.
    _, velocities = floats(out, 'trajectory', 'velocities')
    assert velocities[0] == pytest.approx(0.0001762957 * 21.876912636)
    _, gradient = floats(out, 'trajectory', 'gradient')
    assert gradient[0] == pytest.approx(0.0005412501, abs=1e-12)     # minus the force


@pytest.mark.parametrize("error", ["duplicate", "time", "volume"])
def test_cell_history_rejects_mismatches(tmp_path, error):
    lines = (NEW / "si-npt-1.cell").read_text().splitlines()
    if error == "duplicate":
        lines.append(lines[2])
    else:
        row = lines[2].split()
        row[1 if error == "time" else -1] = "2.5"
        lines[2] = " ".join(row)
    path = tmp_path / "run.cell"
    path.write_text("\n".join(lines) + "\n")
    output = tmp_path / "run.qvf"
    with pytest.raises(ValueError, match=error):
        import_cp2k_xyz(NEW / "si-npt-pos-1.xyz", output, cell=path, cell_format="cp2k-cell")
    assert not output.exists()


def test_forces_of_the_log_are_those_of_the_force_file(tmp_path):
    _, first = npt(tmp_path, log=NEW/'si-npt.out')
    assert first['trajectory_forces']
    _, from_log = floats(tmp_path/'npt.qvf', 'trajectory', 'gradient')
    (tmp_path/'npt.qvf').unlink()
    npt(tmp_path, forces=NEW/'si-npt-frc-1.xyz')
    _, from_file = floats(tmp_path/'npt.qvf', 'trajectory', 'gradient')
    assert from_log == pytest.approx(from_file, abs=1e-9)


@pytest.mark.parametrize('source, fmt', [('si-npt.out', 'cp2k-out'),
                                         ('si-npt-1.restart', 'cp2k-inp')])
def test_one_cell_is_refused_for_a_run_that_changes_it(tmp_path, source, fmt):
    with pytest.raises(ValueError, match='changes its cell'):
        import_cp2k_xyz(NEW/'si-npt-pos-1.xyz', tmp_path/'x.qvf', cell=NEW/source,
                        cell_format=fmt)
    assert not (tmp_path/'x.qvf').exists()


@pytest.mark.parametrize("mismatch", [None, "cell", "ener"])
def test_dcd_rounded_times(tmp_path, mismatch):
    # The first CP2K DCD record has a four-byte length prefix. Its time
    # step is a single precision float at byte 40 in the record.
    data = bytearray((NEW / "si-npt-dcd-pos-1.dcd").read_bytes())
    struct.pack_into("<f", data, 4 + 40, 0.0625)
    dcd = tmp_path / "run.dcd"
    dcd.write_bytes(data)
    for suffix in ("cell", "ener"):
        rows = (NEW / f"si-npt-1.{suffix}").read_text().splitlines()
        for i in range(1, len(rows)):
            values = rows[i].split()
            step = int(values[0])
            values[1] = f"{step * 0.0625:.3f}"
            if step == 1 and suffix == mismatch:
                values[1] = "0.064"
            rows[i] = " ".join(values)
        (tmp_path / f"run.{suffix}").write_text("\n".join(rows) + "\n")

    out = tmp_path / "run.qvf"
    options = {
        "structure": NEW / "si-npt-dcd.inp",
        "structure_format": "cp2k-inp",
        "cell": tmp_path / "run.cell",
        "cell_format": "cp2k-cell",
        "energies": tmp_path / "run.ener",
    }
    if mismatch:
        message = "cell time" if mismatch == "cell" else "energy file"
        with pytest.raises(ValueError, match=message + ".*disagrees.*step 1"):
            import_cp2k_dcd(dcd, out, **options)
        assert not out.exists()
    else:
        report = import_cp2k_dcd(dcd, out, **options)
        assert report["frames"] == 5 and run(out)["ok"]


def test_dcd_trajectories_are_the_xyz_trajectory(tmp_path):
    """The three runs differ only in FORMAT (XMOL, DCD, DCD_ALIGNED_CELL)."""
    npt(tmp_path)
    _, xyz = floats(tmp_path/'npt.qvf', 'trajectory', 'coords')
    report = import_cp2k_dcd(NEW/'si-npt-dcd-pos-1.dcd', tmp_path/'d.qvf',
                             structure=NEW/'si-npt-dcd.inp', structure_format='cp2k-inp',
                             cell=NEW/'si-npt-1.cell', cell_format='cp2k-cell')
    assert run(tmp_path/'d.qvf')['ok'] and report['times_fs'] and report['last_step'] == 4
    _, dcd = floats(tmp_path/'d.qvf', 'trajectory', 'coords')
    assert dcd == pytest.approx(xyz, abs=5e-7)                       # single precision
    report = import_cp2k_dcd(NEW/'si-npt-dcda-pos-1.dcd', tmp_path/'a.qvf', aligned_cell=True,
                             structure=NEW/'si-npt-dcda.inp', structure_format='cp2k-inp',
                             log=NEW/'si-npt.out')
    assert run(tmp_path/'a.qvf')['ok'] and report['cell_varies']
    # Energies come from the log; its forces are in the unrotated axes.
    assert report['energy_hartree'] == pytest.approx(-7.5179532633)
    assert not report['trajectory_forces'] and not report['forces']
    _, aligned = floats(tmp_path/'a.qvf', 'trajectory', 'coords')
    for k in range(5):
        a, b = aligned[6 * k:6 * k + 6], xyz[6 * k:6 * k + 6]
        assert math.dist(a[:3], a[3:]) == pytest.approx(math.dist(b[:3], b[3:]), abs=5e-7)
    _, lattice = floats(tmp_path/'a.qvf', 'trajectory', 'lattice')
    assert lattice[1:3] == [0.0, 0.0] and lattice[5] == 0.0


def test_dcd_refusals(tmp_path):
    source = dict(structure=NEW/'si-npt-dcd.inp', structure_format='cp2k-inp')
    with pytest.raises(ValueError, match='disagrees with the cell of frame 2'):
        import_cp2k_dcd(NEW/'si-npt-dcd-pos-1.dcd', tmp_path/'x.qvf', **source)
    with pytest.raises(ValueError, match='has 2 atoms, the structure source 3'):
        import_cp2k_dcd(NEW/'si-npt-dcd-pos-1.dcd', tmp_path/'x.qvf',
                        structure=NEW/'water-md.inp', structure_format='cp2k-inp')
    raw = (NEW/'si-npt-dcd-pos-1.dcd').read_bytes()
    for name, data, message in (('cut', raw[:-10], 'truncated'), ('text', b'no dcd', 'not a CP2K')):
        (tmp_path/name).write_bytes(data)
        with pytest.raises(ValueError, match=message):
            import_cp2k_dcd(tmp_path/name, tmp_path/'x.qvf', **source)


# -- steps of the log --------------------------------------------------------------

@pytest.mark.parametrize('folder, version', [(NEW, '2026.2'), (OLD, '2024.1')])
def test_optimization_steps_in_both_log_layouts(tmp_path, folder, version):
    """'OPT| Maximum gradient' (2025 on) and ' Max. gradient =' (to 2024)."""
    out = tmp_path/'geo.qvf'
    report = import_cp2k_xyz(folder/'water-geo-pos-1.xyz', out, log=folder/'water-geo.out')
    assert run(out)['ok'] and report['program_version'] == version
    assert report['optimization_completed'] and report['trajectory_forces']
    assert report['cell'] == {'filename': 'water-geo.out', 'format': 'cp2k-out'}
    metadata = payload(out, 'trajectory', 'metadata')
    steps = metadata['x_cp2k_optimization']
    assert metadata['kind'] == 'optimization' and steps['steps'] == list(range(1, 9))
    assert steps['max_gradient'][0] == pytest.approx(0.00239377, abs=1e-7)
    assert steps['max_gradient_limit'] == 0.00045 and steps['max_step_limit'] == 0.003
    assert steps['rms_gradient'][6] < steps['rms_gradient_limit']
    # The populations of the last evaluation belong to the last frame.
    assert report['atom_properties'] == ['hirshfeld_charge', 'mulliken_charge']


def test_md_settings_and_temperatures_from_the_log(tmp_path):
    report = import_cp2k_xyz(NEW/'water-md-pos-1.xyz', tmp_path/'md.qvf', log=NEW/'water-md.out')
    assert run(tmp_path/'md.qvf')['ok'] and report['temperatures']
    metadata = payload(tmp_path/'md.qvf', 'trajectory', 'metadata')
    assert (metadata['ensemble'], metadata['timestep_fs']) == ('nve', 0.5)
    _, temperatures = floats(tmp_path/'md.qvf', 'trajectory', 'temperatures')
    assert temperatures[:2] == [300.0, 304.88958]


def test_a_log_of_another_run_is_not_matched(tmp_path):
    report = import_cp2k_xyz(NEW/'water-geo-pos-1.xyz', tmp_path/'x.qvf', log=NEW/'water-md.out')
    assert report['log_frames_unmatched'] and not report['trajectory_forces']
    with pytest.raises(ValueError, match='other atoms'):
        import_cp2k_xyz(NEW/'water-geo-pos-1.xyz', tmp_path/'y.qvf', log=NEW/'si-npt.out')


@pytest.mark.parametrize('folder', [NEW, OLD])
def test_a_low_log_takes_its_geometry_from_the_input(tmp_path, folder):
    with pytest.raises(ValueError, match='PRINT_LEVEL MEDIUM'):
        import_cp2k_out(folder/'ef-low.out', tmp_path/'x.qvf')
    report = import_cp2k_out(folder/'ef-low.out', tmp_path/'low.qvf',
                             structure=folder/'ef-low.inp', structure_format='cp2k-inp')
    assert run(tmp_path/'low.qvf')['ok'] and report['forces'] and report['stress']
    assert report['energy_hartree'] == pytest.approx(-17.2198066971597, abs=1e-12)
    with pytest.raises(ValueError, match='one row per atom'):
        import_cp2k_out(folder/'ef-low.out', tmp_path/'y.qvf', structure=NEW/'si-npt.inp',
                        structure_format='cp2k-inp')


# -- wavefunction --------------------------------------------------------------------

def molden(path):
    """(library text, orbitals) of a CP2K Molden file."""
    head, tail = path.read_text().split('[MO]')
    atoms = [line.split()[0] for line in head.split('[GTO]')[0].splitlines()[2:] if line.strip()]
    blocks, shells = {}, None
    for line in head.split('[GTO]')[1].splitlines():
        words = line.split()
        if len(words) == 2 and words[1] == '0':
            shells = blocks[atoms[int(words[0]) - 1]] = []
        elif len(words) == 3:
            shells.append(('spdfg'.index(words[0]), []))
        elif len(words) == 2:
            shells[-1][1].append(words)
    library = ''
    for element, shells in blocks.items():
        angular = [l for l, _ in shells]
        counts = [angular.count(l) for l in range(max(angular) + 1)]
        exponents = [row[0] for row in shells[0][1]]
        library += f"{element} DZVP-MOLOPT-SR-GTH ALIAS\n 1\n 2 0 {max(angular)} " \
            f"{len(exponents)} {' '.join(map(str, counts))}\n"
        for k, exponent in enumerate(exponents):
            library += ' '.join([exponent, *(rows[k][1] for _, rows in shells)]) + '\n'
    orbitals = []
    for line in tail.splitlines():
        if '=' in line:
            key, value = line.split('=')
            if key.strip() == 'Ene':
                orbitals.append({'c': {}})
            orbitals[-1][key.strip()] = value.strip()
        elif line.strip():
            index, value = line.split()
            orbitals[-1]['c'][int(index)] = float(value)
    return library, orbitals


@pytest.mark.parametrize('name, channels', [
    ('water-ef', {'mo_coefficients': 'Alpha'}),
    ('oh-uks-ef', {'mo_coefficients_alpha': 'Alpha', 'mo_coefficients_beta': 'Beta'})])
def test_wfn_orbitals_are_those_of_the_molden_file(tmp_path, name, channels):
    library, orbitals = molden(NEW/f'{name}-MOS-1_0.molden')
    (tmp_path/'BASIS').write_text('# from the Molden file\n' + library)
    out = tmp_path/'w.qvf'
    report = import_cp2k_wfn(NEW/f'{name}-RESTART.wfn', out, input_file=NEW/f'{name}.inp',
                             basis_files=tmp_path/'BASIS')
    assert run(out)['ok'] and report['findings'] == []
    basis = payload(out, 'wavefunction', 'basis')
    assert basis['ecp'] == [{'center': 0, 'n_core_electrons': 2, 'label': 'GTH-PBE-q6'}]
    order, start = [], 0                    # Molden position -> CP2K position
    for shell in basis['shells']:
        l = shell['l']
        ms = [1, -1, 0] if l == 1 else [0] + [m for k in range(1, l + 1) for m in (k, -k)]
        order += [start + l + m for m in ms]
        start += 2 * l + 1
    for role, spin in channels.items():
        (count, nao), values = floats(out, 'wavefunction', role)
        expected = [o for o in orbitals if o['Spin'] == spin]
        assert count == len(expected) and nao == len(order)
        for k, orbital in enumerate(expected):
            row = [values[k * nao + i] for i in order]
            other = [orbital['c'].get(i + 1, 0.0) for i in range(nao)]
            sign = math.copysign(1, sum(a * b for a, b in zip(row, other)))
            assert [sign * v for v in row] == pytest.approx(other, abs=1e-6)


def test_wfn_needs_the_basis_it_was_written_with(tmp_path, monkeypatch):
    library, _ = molden(NEW/'water-ef-MOS-1_0.molden')
    wfn, inp = NEW/'water-ef-RESTART.wfn', NEW/'water-ef.inp'
    monkeypatch.delenv('CP2K_DATA_DIR', raising=False)
    with pytest.raises(ValueError, match='BASIS_MOLOPT is not beside the input'):
        import_cp2k_wfn(wfn, tmp_path/'x.qvf', input_file=inp)
    (tmp_path/'BASIS_MOLOPT').write_text(library)
    monkeypatch.setenv('CP2K_DATA_DIR', str(tmp_path))
    assert import_cp2k_wfn(wfn, tmp_path/'ok.qvf', input_file=inp)['n_ao'] == 23
    (tmp_path/'other').write_text(library.replace('SR-GTH', 'XX'))
    with pytest.raises(ValueError, match='is not in other'):
        import_cp2k_wfn(wfn, tmp_path/'x.qvf', input_file=inp, basis_files=tmp_path/'other')
    (tmp_path/'small').write_text('O DZVP-MOLOPT-SR-GTH\n1\n1 0 0 1 1\n1.0 1.0\n'
                                  'H DZVP-MOLOPT-SR-GTH\n1\n1 0 0 1 1\n1.0 1.0\n')
    with pytest.raises(ValueError, match='does not have the shells'):
        import_cp2k_wfn(wfn, tmp_path/'x.qvf', input_file=inp, basis_files=tmp_path/'small')
    with pytest.raises(ValueError, match='has 3 atoms, the input 2'):
        import_cp2k_wfn(wfn, tmp_path/'x.qvf', input_file=NEW/'oh-uks-ef.inp')
    (tmp_path/'aim.wfn').write_text('GAUSSIAN  5 MOL ORBITALS\n')
    with pytest.raises(ValueError, match='not a CP2K wavefunction'):
        import_cp2k_wfn(tmp_path/'aim.wfn', tmp_path/'x.qvf', input_file=inp)


def test_a_malformed_library_entry_matters_only_when_used(tmp_path):
    (tmp_path/'B').write_text('U BAD\n1\n6 0 1 1 1 1 6s 7s\n1.0 1.0\nH GOOD\n1\n1 0 0 1 1\n2.0 1\n')
    library = _basis_library([tmp_path/'B'])
    assert _basis_sets(library['H', 'GOOD'], 'H GOOD')[0][0]['exponents'] == [2.0]
    with pytest.raises(ValueError, match='U BAD is malformed'):
        _basis_sets(library['U', 'BAD'], 'U BAD')


def test_cli(tmp_path, capsys):
    def convert(name, fmt, *options):
        code = main(['convert', str(NEW/name), '--from', fmt, '--to', 'qvf', '-o',
                     str(tmp_path/f'{len(list(tmp_path.iterdir()))}.qvf'), *map(str, options)])
        out = capsys.readouterr().out
        return code, json.loads(out) if code == 0 else None

    structure = ('--structure', NEW/'si-npt-dcda.inp', '--structure-from', 'cp2k-inp')
    code, report = convert('si-npt-dcda-pos-1.dcd', 'cp2k-dcd', *structure, '--aligned-cell')
    assert code == 0 and report['aligned_cell']
    assert convert('si-npt-dcda-pos-1.dcd', 'cp2k-dcd')[0] == 2
    code, report = convert('water-geo-pos-1.xyz', 'cp2k-xyz', '--log', NEW/'water-geo.out')
    assert code == 0 and report['optimization_completed']
    library, _ = molden(NEW/'water-ef-MOS-1_0.molden')
    (tmp_path/'BASIS').write_text(library)
    code, report = convert('water-ef-RESTART.wfn', 'cp2k-wfn', '--input-file', NEW/'water-ef.inp',
                           '--basis-file', tmp_path/'BASIS')
    assert code == 0 and report['orbitals'] == [4]
    assert convert('water-ef-RESTART.wfn', 'cp2k-wfn')[0] == 2
    assert convert('water-ef.out', 'cp2k-out', '--log', NEW/'water-ef.out')[0] == 2


def test_a_2024_dcd_file(tmp_path):
    report = import_cp2k_dcd(OLD/'si-npt-dcd-pos-1.dcd', tmp_path/'d.qvf',
                             structure=OLD/'si-npt-dcd.inp', structure_format='cp2k-inp',
                             cell=OLD/'si-npt-dcd-1.cell', cell_format='cp2k-cell')
    assert run(tmp_path/'d.qvf')['ok'] and report['frames'] == 5 and report['cell_varies']
