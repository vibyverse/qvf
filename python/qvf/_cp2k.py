"""CP2K result import: cube files, XYZ trajectories and the output log; see docs/converters.md.

Written from the CP2K manual and documentation (print keys E_DENSITY_CUBE,
V_HARTREE_CUBE and ELF_CUBE, MOTION/PRINT/TRAJECTORY, FORCE_EVAL/PRINT/FORCES
and the getting-started guide) and from the labels the files carry
themselves. CP2K prints atomic units unless a line says otherwise: cube
files are in bohr, the trajectory in angstrom (the default UNIT) with
energies in hartree, the log's coordinates and cell in angstrom, its total
energy in hartree and its forces in hartree/bohr. Content that is not
converted is named in the report of each importer.
"""
from __future__ import annotations

import math
import re
import struct

from . import __version__
from ._legacy_writer import BOHR_PER_ANGSTROM, _ELEMENT_SYMBOLS
from ._vasp import _FLOAT, _embed, _provenance, _run_report, _source, _write_run
from .convert import _binary, _new_output, _number, _validated
from .reader import Reader
from .units import HARTREE_IN_EV
from .writer import Writer

_EV_ANGSTROM_PER_AU = HARTREE_IN_EV * BOHR_PER_ANGSTROM      # hartree/bohr -> eV/angstrom


# -- cube --------------------------------------------------------------------

def import_cp2k_cube(source, destination, *, kind="volume.generic", periodic=True):
    from .convert import import_cube
    if kind == "volume.potential":
        raise ValueError("a CP2K V_HARTREE_CUBE has the opposite sign of the electrostatic "
                         "potential (CP2K manual), so it is not stored as volume.potential; "
                         "import it as volume.generic")
    if type(periodic) is not bool:
        raise ValueError("periodic requires a boolean")
    raw, entry = _source(source)
    title = [line.strip() for line in raw.decode("utf-8").splitlines()[:2]]
    report = import_cube(source, destination, kind=kind, periodic=(periodic,) * 3,
                         includes_endpoint=False)
    with Reader(destination) as reader:
        grid = reader.json("volume", "grid")
        lattice = reader.json("structure", "structure").get("lattice_vectors")
        total = sum(v for (v,) in struct.iter_unpack("<d", reader.tensor("volume", "data").data))
    a, b, c = grid["voxel_vectors"]
    voxel = abs(a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0]))
    report.update({
        "format": "cp2k-cube", "source": entry, "title_lines": title,
        "shape": grid["shape"], "periodic": periodic, "cell_angstrom": lattice,
        "cell_volume_angstrom3": voxel * math.prod(grid["shape"]) / BOHR_PER_ANGSTROM ** 3,
        "integral": total * voxel,
        "program_version_omitted": True,
        "scope": "Atoms and one scalar grid, values as written. With periodic, the cell is "
                 "each voxel vector times its point count (the grid spans the cell without "
                 "a repeated end plane, also when written with STRIDE) and the structure "
                 "and grid are periodic on all three axes; without, the cell is not stored. "
                 "The quantity is the caller's kind; the title lines are in this report "
                 "only. The file states neither the CP2K version nor the periodicity."})
    return report


# -- XYZ trajectory ------------------------------------------------------------

_XYZ_COMMENT = re.compile(
    rf"\s*i\s*=\s*([0-9]+)\s*,(?:\s*time\s*=\s*({_FLOAT})\s*,)?\s*E\s*=\s*({_FLOAT})\s*")


def import_cp2k_xyz(source, destination):
    raw, entry = _source(source)
    lines = raw.decode("utf-8").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    frames, steps, times, hartree, symbols, index = [], [], [], [], None, 0
    while index < len(lines):
        if not re.fullmatch(r"\s*[0-9]+\s*", lines[index]) or int(lines[index]) < 1:
            raise ValueError("CP2K XYZ frame needs a positive atom count")
        n = int(lines[index])
        if index + 2 + n > len(lines):
            raise ValueError("CP2K XYZ frame is truncated")
        match = _XYZ_COMMENT.fullmatch(lines[index + 1])
        if not match:
            raise ValueError("CP2K XYZ comment line must be 'i = N, E = energy' or "
                             "'i = N, time = t, E = energy'")
        found, positions = [], []
        for line in lines[index + 2:index + 2 + n]:
            tokens = line.split()
            if len(tokens) != 4 or tokens[0] not in _ELEMENT_SYMBOLS[1:]:
                raise ValueError("CP2K XYZ atom line needs an element symbol and x, y, z")
            found.append(tokens[0])
            positions.append([_number(t) for t in tokens[1:]])
        if symbols is None:
            symbols = found
        elif found != symbols:
            raise ValueError("CP2K XYZ frames need the same atoms in the same order")
        steps.append(int(match.group(1)))
        times.append(_number(match.group(2)) if match.group(2) is not None else None)
        hartree.append(_number(match.group(3)))
        frames.append({"lattice": None, "positions": positions, "forces": None,
                       "stress": None, "energy": hartree[-1] * HARTREE_IN_EV})
        index += 2 + n
    if not frames:
        raise ValueError("CP2K XYZ file has no frame")
    timed = all(t is not None for t in times)
    if not timed and any(t is not None for t in times):
        raise ValueError("CP2K XYZ frames need a time in every comment line or in none")
    pbc = [False] * 3
    energy = hartree[-1]
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "CP2K XYZ trajectory import") as writer:
            sections = _write_run(writer, None, symbols, frames, pbc=pbc,
                                  kind="md" if timed else None)
            if timed and len(frames) > 1:
                _binary(writer, "trajectory", "times", times, [len(frames)])
            writer.set_energies(energy)
            _provenance(writer, "CP2K", None)
        findings = _validated(temporary)
    report = _run_report(frames, pbc)
    report.pop("energy_ev")
    report.update({
        "format": "cp2k-xyz", "output": str(destination), "source": entry, "program": "CP2K",
        "sections": sections, "energy_hartree": energy, "first_step": steps[0],
        "last_step": steps[-1], "times_fs": timed, "cell_omitted": True,
        "program_version_omitted": True, "findings": findings,
        "scope": "Frames of a CP2K XMOL trajectory (MOTION/PRINT/TRAJECTORY, FORMAT XMOL) "
                 "with positions taken as angstrom, the default UNIT, and the energy E of "
                 "each comment line as hartree; a time as fs. The last frame is the "
                 "structure. The file has no cell, so the frames are stored as "
                 "non-periodic; it states neither its unit nor the CP2K version. Step "
                 "numbers are in this report only."})
    return report


# -- output log ----------------------------------------------------------------

_ENERGY = re.compile(
    rf"\s*ENERGY\|\s+Total FORCE_EVAL \(\s*(\w+)\s*\) energy\s*"
    rf"(?:\(a\.u\.\)|\[a\.u\.\]|\[hartree\])\s*:?\s+({_FLOAT})\s*")
_CELL = re.compile(rf"\s*CELL\|\s+Vector ([abc]) \[angstrom\]:\s+({_FLOAT})\s+({_FLOAT})\s+"
                   rf"({_FLOAT})\s+\|[abc]\|\s*=\s*{_FLOAT}\s*")
_ATOM = re.compile(rf"\s*([0-9]+)\s+([0-9]+)\s+([A-Za-z]{{1,2}})\s+([0-9]+)\s+({_FLOAT})\s+"
                   rf"({_FLOAT})\s+({_FLOAT})\s+{_FLOAT}\s+{_FLOAT}\s*")
_FORCE = re.compile(rf"\s*([0-9]+)\s+([0-9]+)\s+([A-Za-z]{{1,2}})\s+({_FLOAT})\s+({_FLOAT})\s+"
                    rf"({_FLOAT})\s*")
_PERIODIC = {"NONE": "", "X": "x", "Y": "y", "Z": "z", "XY": "xy", "XZ": "xz", "YZ": "yz",
             "XYZ": "xyz"}
_SINGLE_POINT = ("ENERGY", "ENERGY_FORCE")


def _block(lines, index, pattern, label):
    """Rows matching ``pattern`` after ``index``, skipping blank and heading
    lines before the first row; returns (matches, index after them)."""
    rows = []
    while index < len(lines):
        match = pattern.fullmatch(lines[index])
        if match:
            rows.append(match)
        elif rows:
            break
        elif lines[index].strip() and not re.match(r"\s*#?\s*Atom\s+Kind\s+Element", lines[index]):
            raise ValueError(f"CP2K {label} block has an unexpected line before its rows")
        index += 1
    return rows, index


def import_cp2k_out(source, destination, *, embed_source=False):
    raw, entry = _source(source)
    lines = raw.decode("utf-8").splitlines()
    version = run_type = periodicity = atoms = forces = None
    cell, energies, methods = {}, [], set()
    converged = True
    unread = set()
    index = 0
    while index < len(lines):
        line = lines[index]
        text = line.strip()
        index += 1
        if text.startswith("CP2K| version string:"):
            match = re.fullmatch(r"CP2K\|\s+version string:\s+CP2K version\s+(\S.*)", text)
            if match and version is None:
                version = match.group(1).strip()
        elif text.startswith("GLOBAL| Run type"):
            run_type = text.split()[-1].upper()
        elif text.startswith("CELL| Vector"):
            match = _CELL.fullmatch(line)
            if not match:
                raise ValueError("CP2K 'CELL| Vector' line needs three components in angstrom")
            cell.setdefault(match.group(1), [_number(match.group(k)) for k in (2, 3, 4)])
        elif text.startswith("CELL| Periodicity"):
            if periodicity is None:
                periodicity = text.split()[-1].upper()
                if periodicity not in _PERIODIC:
                    raise ValueError("CP2K 'CELL| Periodicity' value is not recognised")
        elif re.match(r"MODULE \w+:\s+ATOMIC COORDINATES IN ", text, re.IGNORECASE):
            if text.split()[-1].lower() != "angstrom":
                raise ValueError("CP2K atomic coordinates must be printed in angstrom")
            rows, index = _block(lines, index, _ATOM, "atomic coordinates")
            if atoms is None:
                atoms = []
                for row in rows:
                    number = int(row.group(4))
                    symbol = row.group(3).capitalize()
                    if not 1 <= number < len(_ELEMENT_SYMBOLS) or \
                            _ELEMENT_SYMBOLS[number] != symbol:
                        raise ValueError("CP2K atomic coordinates need an element symbol "
                                         "that agrees with its atomic number")
                    atoms.append((symbol, [_number(row.group(k)) for k in (5, 6, 7)]))
        elif text.startswith("ENERGY| Total FORCE_EVAL"):
            match = _ENERGY.fullmatch(line)
            if not match:
                raise ValueError("CP2K total energy line must be in atomic units "
                                 "((a.u.), [a.u.] or [hartree])")
            methods.add(match.group(1))
            energies.append(_number(match.group(2)))
        elif text == "ATOMIC FORCES in [a.u.]":
            rows, index = _block(lines, index, _FORCE, "atomic forces")
            forces = [[_number(row.group(k)) for k in (4, 5, 6)] for row in rows]
        elif "SCF run NOT converged" in text:
            converged = False
        else:
            for key, name in (("VIB|", "vibrational analysis"), ("STRESS|", "stress tensor"),
                              ("FORCES|", "forces in the FORCES| layout"),
                              ("MD|", "molecular-dynamics steps"),
                              ("OPTIMIZATION STEP:", "optimization steps"),
                              ("Mulliken Population Analysis", "Mulliken populations"),
                              ("Hirshfeld Charges", "Hirshfeld charges"),
                              ("Dipole moment [Debye]", "dipole moment")):
                if key in text:
                    unread.add(name)
    if not atoms:
        raise ValueError(
            "CP2K output has no 'ATOMIC COORDINATES IN angstrom' block, so it holds no "
            "geometry to convert. CP2K prints that block at PRINT_LEVEL MEDIUM or higher, "
            "not at LOW; convert the run's trajectory file (*-pos-1.xyz, cp2k-xyz) instead")
    stated = periodicity is not None
    axes = _PERIODIC.get(periodicity or "NONE")
    pbc = [axis in axes for axis in "xyz"]
    lattice = [cell[k] for k in "abc"] if len(cell) == 3 else None
    if any(pbc) and lattice is None:
        raise ValueError("CP2K output states a periodic cell without its three vectors")
    single = run_type in _SINGLE_POINT
    results = single and converged and bool(energies)
    if forces is not None and len(forces) != len(atoms):
        raise ValueError("CP2K atomic forces need one row per atom")
    symbols = [s for s, _ in atoms]
    frame = {"lattice": lattice if any(pbc) else None, "positions": [x for _, x in atoms],
             "forces": [[v * _EV_ANGSTROM_PER_AU for v in row] for row in forces]
             if results and forces is not None else None,
             "stress": None, "energy": energies[-1] * HARTREE_IN_EV if results else None}
    label = "Geometry of the CP2K run" if single else "Input geometry of the CP2K run"
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "CP2K output import") as writer:
            sections = _write_run(writer, label, symbols, [frame], pbc=pbc)
            if results:
                writer.set_energies(energies[-1])
            _provenance(writer, "CP2K", version)
            if embed_source:
                _embed(writer, raw, entry, "cp2k", version, "log")
                sections.append("run_record")
        findings = _validated(temporary)
    return {"format": "cp2k-out", "output": str(destination), "source": entry,
            "program": "CP2K", "program_version": version, "run_type": run_type,
            "sections": sections, "atoms": len(atoms), "periodicity": periodicity,
            "periodicity_stated": stated, "cell_angstrom": lattice,
            "cell_stored": any(pbc), "force_eval_methods": sorted(methods),
            "energies_in_file": len(energies),
            "energy_hartree": energies[-1] if results else None,
            "forces": frame["forces"] is not None,
            "forces_omitted": forces is not None and frame["forces"] is None,
            "results_omitted_run_type": bool(energies) and not single,
            "results_omitted_unconverged": single and not converged,
            "blocks_not_converted": sorted(unread), "source_embedded": bool(embed_source),
            "findings": findings,
            "scope": "The CP2K version, the first printed cell and atomic coordinates "
                     "(angstrom) and, for RUN_TYPE ENERGY or ENERGY_FORCE with a converged "
                     "SCF, the last total energy (hartree) and the 'ATOMIC FORCES in "
                     "[a.u.]' table. For other run types the log does not print the "
                     "geometry its energies belong to, so only the input geometry is "
                     "stored: convert the trajectory with cp2k-xyz. A cell without a "
                     "'CELL| Periodicity' line is not stored. Vibrational analysis, stress, "
                     "populations, dipoles and SCF details are not stored. Keep the "
                     "original output."}
