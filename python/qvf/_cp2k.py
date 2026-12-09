"""CP2K result import: cube files, XYZ trajectories, the output log and projected-DOS
files; see docs/converters.md.

Written from the CP2K manual and documentation (print keys E_DENSITY_CUBE,
V_HARTREE_CUBE and ELF_CUBE, MOTION/PRINT/TRAJECTORY, FORCE_EVAL/PRINT/FORCES
and the getting-started guide) and from the labels the files carry
themselves. CP2K prints atomic units unless a line says otherwise: cube
files are in bohr, the trajectory in angstrom (the default UNIT) with
energies in hartree, the log's coordinates and cell in angstrom, its total
energy in hartree and its forces in hartree/bohr. Content that is not
converted is named in the report of each importer. The projected-DOS files
(FORCE_EVAL/DFT/PRINT/PDOS with NLUMO, COMPONENTS and LDOS; CP2K 2024.1 manual,
https://manual.cp2k.org/cp2k-2024_1-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/PDOS.html)
state their eigenvalues and Fermi energy in a.u. Two header layouts are read,
that of CP2K 2024.1 and that of CP2K 2026.2 (PRINT/DOS/PDOS: E(Fermi) and
E(HOCO) lines and a Total column); E(HOCO) is the highest eigenvalue with a
non-zero occupation (CP2K source, src/qs_pdos.F).
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import struct
import tempfile

from . import __version__
from ._legacy_writer import BOHR_PER_ANGSTROM, _ELEMENT_SYMBOLS
from ._vasp import _FLOAT, _embed, _provenance, _run_report, _source, _write_run
from .convert import _MAX_VALUES, _binary, _new_output, _number, _validated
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


# -- projected DOS ---------------------------------------------------------------

_PDOS_KIND = re.compile(
    rf"#\s*Projected DOS for atomic kind\s+(\S+)\s+at iteration step i\s*=\s*([0-9]+)\s*,"
    rf"\s*E\(Fermi\)\s*=\s*({_FLOAT})\s+a\.u\.\s*")
_PDOS_LIST = re.compile(
    rf"#\s*Projected DOS for list\s+([0-9]+)\s+of\s+([0-9]+)\s+atoms\s*,\s*at iteration step "
    rf"i\s*=\s*([0-9]+)\s*,\s*E\(Fermi\)\s*=\s*({_FLOAT})\s+a\.u\.\s*")
# CP2K 2026.2 writes the Fermi energy on a line of its own, an E(HOCO) line and
# a Total column before the projections.
_PDOS_KIND_HEAD = re.compile(
    r"#\s*Projected DOS for atomic kind\s+(\S+)\s+at iteration step i\s*=\s*([0-9]+)\s*")
_PDOS_LIST_HEAD = re.compile(
    r"#\s*Projected DOS for list\s+([0-9]+)\s+of\s+([0-9]+)\s+atoms\s*,\s*at iteration step "
    r"i\s*=\s*([0-9]+)\s*")
_PDOS_LEVEL = r"#\s*E\({}\)\s*=\s*(" + _FLOAT + r")\s+a\.u\.\s*=\s*(" + _FLOAT + r")\s+eV\s*"
_PDOS_FERMI = re.compile(_PDOS_LEVEL.format("Fermi"))
_PDOS_HOCO = re.compile(_PDOS_LEVEL.format("HOCO"))
_PDOS_LAYOUTS = (
    "the CP2K 2024.1 form: '# Projected DOS for atomic kind K at iteration step i = N, "
    "E(Fermi) = value a.u.' (or 'for list L of M atoms, at iteration step ...'), then "
    "'# MO Eigenvalue [a.u.] Occupation' and the projection columns; or the CP2K 2026.2 "
    "form: '# Projected DOS for atomic kind K at iteration step i = N' (or 'for list L of M "
    "atoms, at iteration step i = N'), '# E(Fermi) = value a.u. = value eV', '# E(HOCO) = "
    "value a.u. = value eV', then '# MO Energy[a.u.] Occupation Total' and the projection "
    "columns")
_PDOS_SPIN = re.compile(r"(ALPHA|BETA)_(?:k|list)[0-9]+-[0-9]+\.pdos")
_PDOS_L = "spdfghi"
# Real solid harmonics in the order m = -l..l (spec Appendix A.2): a p shell is y, z, x.
_PDOS_P = {"py": -1, "pz": 0, "px": 1}
_PDOS_M = re.compile(r"([dfghi])([-+][0-9]|0)")
_PDOS_STRUCTURES = ("cp2k-cube", "cp2k-xyz", "cp2k-out", "qvf")
_PDOS_TAILS = 5          # the Gaussians are cut, and the grid padded, at this many widths


def _pdos_column(name):
    """(l, m) of a .pdos column label; m is None for a whole shell and both
    are None for a label this importer does not know."""
    if name in _PDOS_L:
        return _PDOS_L.index(name), None
    if name in _PDOS_P:
        return 1, _PDOS_P[name]
    match = _PDOS_M.fullmatch(name)
    if match:
        l, m = _PDOS_L.index(match.group(1)), int(match.group(2))
        if abs(m) <= l:
            return l, m
    return None, None


def _pdos_level(match, name, what):
    """The a.u. value of an 'E(...) = x a.u. = y eV' line, after checking that
    the two printed values agree to their six decimals."""
    hartree, ev = _number(match.group(1)), _number(match.group(2))
    if abs(hartree * HARTREE_IN_EV - ev) > 2e-5:
        raise ValueError(f"CP2K .pdos file {name!r}: the a.u. and eV values of {what} disagree")
    return hartree


def _pdos_file(path):
    raw, entry = _source(path)
    name = entry["filename"]
    lines = raw.decode("utf-8").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    refusal = f"CP2K .pdos file {name!r} has a header this importer does not know. It reads " \
        + _PDOS_LAYOUTS
    if not lines:
        raise ValueError(refusal)
    kind, by_list = _PDOS_KIND.fullmatch(lines[0]), _PDOS_LIST.fullmatch(lines[0])
    kind_head, list_head = _PDOS_KIND_HEAD.fullmatch(lines[0]), _PDOS_LIST_HEAD.fullmatch(lines[0])
    hoco = None
    if kind or by_list:
        layout, first = "single-line", 2
        if kind:
            target, step, fermi = {"kind": kind.group(1)}, kind.group(2), kind.group(3)
        else:
            target = {"list": int(by_list.group(1)), "atoms": int(by_list.group(2))}
            step, fermi = by_list.group(3), by_list.group(4)
        fermi = _number(fermi)
        expected = ["#", "MO", "Eigenvalue", "[a.u.]", "Occupation"]
    elif kind_head or list_head:
        layout, first = "multi-line", 4
        if kind_head:
            target, step = {"kind": kind_head.group(1)}, kind_head.group(2)
        else:
            target = {"list": int(list_head.group(1)), "atoms": int(list_head.group(2))}
            step = list_head.group(3)
        levels = [pattern.fullmatch(line)
                  for pattern, line in zip((_PDOS_FERMI, _PDOS_HOCO), lines[1:3])]
        if len(levels) != 2 or not all(levels):
            raise ValueError(refusal)
        fermi = _pdos_level(levels[0], name, "E(Fermi)")
        hoco = _pdos_level(levels[1], name, "E(HOCO)")
        expected = ["#", "MO", "Energy[a.u.]", "Occupation", "Total"]
    else:
        raise ValueError(refusal)
    if len(lines) <= first:
        raise ValueError(f"CP2K .pdos file {name!r} needs its header lines and a state")
    head = lines[first - 1].split()
    if head[:len(expected)] != expected or len(head) <= len(expected):
        raise ValueError(refusal)
    columns = head[len(expected):]
    if len(set(columns)) != len(columns) or "Total" in columns:
        raise ValueError(f"CP2K .pdos file {name!r} repeats a column label")
    extra = 1 if layout == "multi-line" else 0
    indices, eigenvalues, occupations, weights, totals = [], [], [], [], []
    for line in lines[first:]:
        tokens = line.split()
        if len(tokens) != 3 + extra + len(columns) or not tokens[0].isdigit():
            raise ValueError(f"CP2K .pdos file {name!r}: each state needs an MO index, an "
                             f"eigenvalue, an occupation and {extra + len(columns)} projections")
        indices.append(int(tokens[0]))
        eigenvalues.append(_number(tokens[1]))
        occupations.append(_number(tokens[2]))
        weights.append([_number(t) for t in tokens[3 + extra:]])
        if extra:
            # Total is the sum of the row's projections, each printed to eight decimals.
            totals.append(_number(tokens[3]))
            if abs(totals[-1] - sum(weights[-1])) > 0.5e-8 * (len(columns) + 1) + 1e-12:
                raise ValueError(f"CP2K .pdos file {name!r}: the Total of state {tokens[0]} is "
                                 "not the sum of its projection columns")
    spin = _PDOS_SPIN.search(name)
    return {"entry": entry, "name": name, "target": target, "step": int(step),
            "fermi": fermi, "hoco": hoco, "layout": layout, "columns": columns,
            "indices": indices, "eigenvalues": eigenvalues, "occupations": occupations,
            "weights": weights, "totals": totals or None,
            "spin": spin.group(1).lower() if spin else None}


def _pdos_label(target):
    if "kind" in target:
        return target["kind"]
    return f"list {target['list']} ({target['atoms']} atom{'s' if target['atoms'] != 1 else ''})"


def _pdos_structure(path, fmt):
    """The structure payload of a geometry source and its report entry."""
    if fmt not in _PDOS_STRUCTURES:
        raise ValueError("structure_format must be one of " + ", ".join(_PDOS_STRUCTURES))
    _, entry = _source(path) if fmt != "qvf" else (None, {"filename": Path(path).name})
    entry["format"] = fmt
    with tempfile.TemporaryDirectory() as scratch:
        archive = path
        if fmt != "qvf":
            archive = Path(scratch)/"structure.qvf"
            {"cp2k-cube": import_cp2k_cube, "cp2k-xyz": import_cp2k_xyz,
             "cp2k-out": import_cp2k_out}[fmt](path, archive)
        with Reader(archive) as reader:
            found = [s.id for s in reader.sections if s.kind == "structure"]
            if len(found) != 1:
                raise ValueError(f"the structure source needs exactly one structure section, "
                                 f"found {len(found)}")
            return reader.json(found[0], "structure"), entry


def import_cp2k_pdos(sources, destination, *, structure=None, structure_format=None,
                     broadening=0.1, step=None, states=True):
    if isinstance(sources, (str, bytes)) or hasattr(sources, "__fspath__"):
        sources = [sources]
    sources = list(sources)
    if not sources:
        raise ValueError("CP2K .pdos import needs at least one file")
    if (structure is None) != (structure_format is None):
        raise ValueError("structure and structure_format are given together")
    sigma = _number(broadening)
    if not sigma > 0:
        raise ValueError("broadening must be a positive Gaussian width in eV")
    spacing = sigma / 5 if step is None else _number(step)
    if not 0 < spacing <= sigma:
        raise ValueError("step must be positive and no larger than the broadening, in eV")
    files = [_pdos_file(path) for path in sources]
    first = files[0]
    if any(f["step"] != first["step"] for f in files):
        raise ValueError("CP2K .pdos files are from different runs: the iteration step differs "
                         "(" + ", ".join(f"{f['name']}: {f['step']}" for f in files) + ")")
    if any(f["layout"] != first["layout"] for f in files):
        raise ValueError("CP2K .pdos files are from different runs: their header layouts "
                         "differ (" + ", ".join(f"{f['name']}: {f['layout']}" for f in files)
                         + ")")
    tagged = [f["spin"] for f in files]
    if any(tagged) and not all(tagged):
        raise ValueError("CP2K .pdos files mix names with and without ALPHA_/BETA_; the spin "
                         "of a file is known from its name only")
    spins = ["alpha", "beta"] if any(tagged) else [None]
    groups = [[f for f in files if f["spin"] == spin] for spin in spins]
    if not all(groups):
        raise ValueError("a spin-polarised CP2K run needs its ALPHA and its BETA .pdos files")
    for spin, group in zip(spins, groups):
        head = group[0]
        for f in group[1:]:
            for key, what in (("indices", "MO count or numbering"),
                              ("eigenvalues", "eigenvalues"), ("occupations", "occupations"),
                              ("fermi", "Fermi energy"), ("hoco", "E(HOCO)")):
                if f[key] != head[key]:
                    raise ValueError(f"CP2K .pdos files are from different runs: the {what} of "
                                     f"{f['name']!r} and {head['name']!r} differ")
        labels = [_pdos_label(f["target"]) for f in group]
        if len(set(labels)) != len(labels):
            raise ValueError("CP2K .pdos files repeat a kind or list"
                             + (f" for spin {spin}" if spin else ""))
    layout = [[(_pdos_label(f["target"]), f["columns"]) for f in group] for group in groups]
    if any(item != layout[0] for item in layout[1:]):
        raise ValueError("the ALPHA and BETA .pdos files need the same kinds, lists and "
                         "columns in the same order")
    channels, unknown = [], []
    for f in groups[0]:
        label = _pdos_label(f["target"])
        for column in f["columns"]:
            channel = {"label": f"{label} {column}"}
            l, m = _pdos_column(column)
            if l is None:
                unknown.append(f"{label} {column}")
            else:
                channel["l"] = l
                if m is not None:
                    channel["m"] = m
            if "kind" in f["target"]:
                channel["x_cp2k_kind"] = f["target"]["kind"]
            else:
                channel["x_cp2k_list"] = f["target"]["list"]
                channel["x_cp2k_list_atoms"] = f["target"]["atoms"]
            channels.append(channel)
    n_spin, n_channels = len(spins), len(channels)
    fermi_by_spin = [group[0]["fermi"] for group in groups]
    hoco_by_spin = highest_occupied = kind_totals = None
    if first["layout"] == "multi-line":
        hoco_by_spin = [group[0]["hoco"] for group in groups]
        # CP2K prints E(HOCO) beside E(Fermi); say whether it is what its name suggests.
        highest_occupied = [
            any(o > 0 for o in group[0]["occupations"]) and group[0]["hoco"] == max(
                e for e, o in zip(group[0]["eigenvalues"], group[0]["occupations"]) if o > 0)
            for group in groups]
        sums = [sum(f["totals"][state] for f in group if "kind" in f["target"])
                for group in groups for state in range(len(group[0]["indices"]))
                if any("kind" in f["target"] for f in group)]
        if sums:
            kind_totals = {"min": min(sums), "max": max(sums)}
    fermi = max(fermi_by_spin)                         # hartree; see docs/converters.md
    fermi_ev = fermi * HARTREE_IN_EV
    levels = [[(e - fermi) * HARTREE_IN_EV for e in group[0]["eigenvalues"]] for group in groups]
    pad = _PDOS_TAILS * sigma
    low = min(min(row) for row in levels) - pad
    points = math.ceil((max(max(row) for row in levels) + pad - low) / spacing) + 1
    if points * n_channels * n_spin > _MAX_VALUES:
        raise ValueError(f"the projected DOS would need {points} energy points for "
                         f"{n_channels} channels; raise step or broadening")
    grid = [low + i * spacing for i in range(points)]
    norm = 1 / (sigma * math.sqrt(2 * math.pi))
    total = [[0.0] * points for _ in spins]
    curves = [[[0.0] * points for _ in channels] for _ in spins]
    for s, group in enumerate(groups):
        for state, level in enumerate(levels[s]):
            weights = [w for f in group for w in f["weights"][state]]
            start = max(0, math.ceil((level - pad - low) / spacing))
            stop = min(points, math.floor((level + pad - low) / spacing) + 1)
            for i in range(start, stop):
                value = norm * math.exp(-0.5 * ((grid[i] - level) / sigma) ** 2)
                total[s][i] += value
                for c, weight in enumerate(weights):
                    if weight:
                        curves[s][c][i] += weight * value
    counts = [len(row) for row in levels]
    keep_states = bool(states) and len(set(counts)) == 1
    payload = entry = None
    if structure is not None:
        payload, entry = _pdos_structure(structure, structure_format)
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__,
                    "CP2K projected DOS import") as writer:
            sections = []
            fields = {"n_spin": n_spin, "smearing": sigma, "smearing_type": "gaussian",
                      "fermi_energy_ev": fermi_ev}
            if payload is not None:
                writer.add_section({"id": "structure", "kind": "structure"})
                writer.add_json("structure", "structure", payload)
                sections.append("structure")
                fields["structure_ref"] = "structure"
            writer.add_section({"id": "dos_total", "kind": "dos.total", **fields})
            _binary(writer, "dos_total", "energies", grid, [points])
            _binary(writer, "dos_total", "dos", (v for row in total for v in row),
                    [n_spin, points])
            writer.add_section({"id": "dos_projected", "kind": "dos.projected",
                                "channels": channels, **fields})
            _binary(writer, "dos_projected", "energies", grid, [points])
            _binary(writer, "dos_projected", "projections",
                    (v for spin in curves for row in spin for v in row),
                    [n_spin, n_channels, points])
            sections += ["dos_total", "dos_projected"]
            if keep_states:
                section = {"id": "states", "kind": "bands",
                           "label": "CP2K states with their projections, as written"}
                if payload is not None:
                    section["structure_ref"] = "structure"
                writer.add_section(section)
                writer.add_json("states", "kpath", {
                    "n_spin": n_spin, "n_kpoints": 1, "n_bands": counts[0],
                    "fermi": fermi_ev, "channels": channels})
                shape = [n_spin, 1, counts[0]]
                _binary(writer, "states", "eigenvalues",
                        (e * HARTREE_IN_EV for group in groups for e in group[0]["eigenvalues"]),
                        shape)
                _binary(writer, "states", "occupations",
                        (o for group in groups for o in group[0]["occupations"]), shape)
                _binary(writer, "states", "projections",
                        (w for group in groups for state in range(counts[0])
                         for f in group for w in f["weights"][state]), shape + [n_channels])
                sections.append("states")
            _provenance(writer, "CP2K", None, fermi=fermi_ev)
        findings = _validated(temporary)
    if keep_states:
        raw_states = "stored in the bands section 'states'"
    elif not states:
        raw_states = "not stored (states=False)"
    else:
        raw_states = ("not stored: the spin files list " + " and ".join(map(str, counts))
                      + " states, and bands needs one count for both spins")
    return {
        "format": "cp2k-pdos", "output": str(destination),
        "sources": [dict(f["entry"], spin=f["spin"], **f["target"]) for f in files],
        "program": "CP2K", "program_version_omitted": True, "sections": sections,
        "iteration_step": first["step"], "n_spin": n_spin, "states": counts,
        "columns": {_pdos_label(f["target"]): f["columns"] for f in groups[0]},
        "channels": [c["label"] for c in channels],
        "columns_without_angular_momentum": unknown,
        "columns_not_converted": ["MO (the states keep their order, not their numbers)"]
        + ([] if keep_states else ["Occupation"])
        + (["Total (the sum of the file's projection columns, checked for every state)"]
           if first["layout"] == "multi-line" else []),
        "header_layout": first["layout"],
        "hoco_energy_hartree": hoco_by_spin,
        "hoco_is_highest_occupied_eigenvalue": highest_occupied,
        "kind_totals_sum": kind_totals,
        "fermi_energy_hartree": fermi_by_spin, "fermi_energy_ev": fermi_ev,
        "fermi_reference": "E(Fermi) of the files" if len(set(fermi_by_spin)) == 1
        else "the higher E(Fermi) of the two spin files",
        "broadening": {"function": "gaussian", "width_ev": sigma, "step_ev": spacing,
                       "cut_at_widths": _PDOS_TAILS, "points": points,
                       "energy_min_ev": grid[0], "energy_max_ev": grid[-1]},
        "raw_states": raw_states, "structure": entry, "structure_omitted": entry is None,
        "findings": findings,
        "scope": "CP2K .pdos files of one run (PRINT/PDOS: one file per atomic kind, one per "
                 "LDOS list, ALPHA and BETA files of a spin-polarised run). A file lists "
                 "states, not a curve; dos.projected and dos.total are sampled curves, so "
                 "each state is broadened with a normalised Gaussian of the reported width "
                 "on the reported grid, energies in eV relative to E(Fermi) of the files, "
                 "also when they state an E(HOCO). A "
                 "state counts once per file row: the curves of a closed-shell file are not "
                 "doubled for spin. The spin of a file is read from ALPHA_ or BETA_ in its "
                 "name; the files state it nowhere else. A kind's channel sums over the "
                 "atoms of that kind and an LDOS list's over its atoms, which the file "
                 "counts but does not name, so no channel has an atom index. The files "
                 "hold no geometry: without a structure source the archive has no "
                 "structure. They state neither the CP2K version nor the k-point. Keep "
                 "the original files."}
