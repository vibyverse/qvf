"""CP2K result import: cube files, XYZ trajectories, the output log, projected-DOS
and band-structure files, and input or restart files; see docs/converters.md.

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
import os
from pathlib import Path
import re
import struct
import tempfile

from . import __version__
from ._legacy_writer import BOHR_PER_ANGSTROM, _ELEMENT_SYMBOLS
from ._vasp import (_FLOAT, _cartesian, _embed, _provenance, _run_report, _source,
                    _write_run)
from ._molden import _shell_norm
from .convert import _MAX_VALUES, _atom, _binary, _new_output, _number, _validated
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


# Three decimals in a CP2K cell time can round by 0.0005 fs. Leave
# headroom for the difference from a DCD step times its binary time step.
_TIME_TOLERANCE_FS = 6e-4
_ENER_HEAD = re.compile(r"#\s*Step Nr\.\s+Time\[fs\]\s+Kin\.\[a\.u\.\]\s+Temp\[K\]\s+"
                        r"Pot\.\[a\.u\.\]\s+Cons Qty\[a\.u\.\]\s+UsedTime\[s\]\s*")
_CELL_SOURCES = ("cp2k-out", "cp2k-inp", "cp2k-cell")


def _ener_rows(path):
    """Step -> (time fs, kinetic, temperature K, potential, conserved) of a
    CP2K MD energy file (MOTION/MD/PRINT/ENERGY, '<project>-1.ener')."""
    raw, entry = _source(path)
    lines = [line for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not lines or not _ENER_HEAD.fullmatch(lines[0]):
        raise ValueError("CP2K energy file needs the '# Step Nr. Time[fs] Kin.[a.u.] Temp[K] "
                         "Pot.[a.u.] Cons Qty[a.u.] UsedTime[s]' heading")
    rows = {}
    for line in lines[1:]:
        tokens = line.split()
        if len(tokens) != 7 or not tokens[0].isdigit():
            raise ValueError("CP2K energy file row needs a step and six numbers")
        rows[int(tokens[0])] = [_number(t) for t in tokens[1:6]]
    return rows, entry


_CELL_HEAD = re.compile(r"#\s*Step\s+Time \[fs\]\s+Ax \[Angstrom\].*Volume \[Angstrom\^3\]\s*")
_ANGSTROM_FS_PER_AU = 21.876912636          # bohr per atomic time unit (CODATA 2018)
_SAME_ENERGY = 1e-9                         # hartree; the trajectory prints 10 decimals


def _cell_rows(path):
    """Step -> cell rows (angstrom) of a CP2K cell file (MOTION/PRINT/CELL,
    '<project>-1.cell': step, time, Ax Ay Az Bx By Bz Cx Cy Cz, volume)."""
    lines = [line for line in _source(path)[0].decode("utf-8").splitlines() if line.strip()]
    if not lines or not _CELL_HEAD.fullmatch(lines[0].strip()):
        raise ValueError("CP2K cell file needs the '# Step Time [fs] Ax [Angstrom] ... "
                         "Volume [Angstrom^3]' heading")
    rows = {}
    for line in lines[1:]:
        tokens = line.split()
        if len(tokens) != 12 or not tokens[0].isdigit():
            raise ValueError("CP2K cell file row needs a step and eleven numbers")
        step = int(tokens[0])
        if step in rows:
            raise ValueError(f"duplicate CP2K cell row for step {step}")
        time, *v, volume = [_number(t) for t in tokens[1:]]
        a, b, c = v[0:3], v[3:6], v[6:9]
        det = (a[0] * (b[1]*c[2] - b[2]*c[1]) - a[1] * (b[0]*c[2] - b[2]*c[0])
               + a[2] * (b[0]*c[1] - b[1]*c[0]))
        if volume <= 0 or det == 0 or not math.isclose(abs(det), volume, rel_tol=1e-8):
            raise ValueError(f"inconsistent CP2K cell volume at step {step}")
        rows[step] = time, [a, b, c]
    return rows


def _cell_source(path, fmt):
    """(rows in angstrom or None, pbc, atoms) of the cell a CP2K log or input states."""
    if fmt not in _CELL_SOURCES:
        raise ValueError("cell_format must be one of " + ", ".join(_CELL_SOURCES))
    lines = _source(path)[0].decode("utf-8").splitlines()
    if fmt == "cp2k-out":
        log = _read_log(lines)
        run_type, ensemble = log["run_type"], log["settings"].get("ensemble")
    else:
        run_type, ensemble = _input_run(_input_tree(lines))
    if run_type == "CELL_OPT" or (run_type == "MD" and (ensemble or "").startswith("np")):
        raise ValueError("this run changes its cell: name its .cell file (cp2k-cell, "
                         "MOTION/PRINT/CELL) as the cell source")
    payload, _ = _pdos_structure(path, fmt)
    if not any(payload["pbc"]):
        raise ValueError("the cell source states no periodic cell")
    return payload["lattice_vectors"], payload["pbc"], payload["atoms"]


def _xyz_frames(raw, what="CP2K XYZ"):
    """(symbols, vectors of each frame, steps, times or None, energies) of a
    CP2K XMOL file: positions, velocities and forces share the layout."""
    lines = raw.decode("utf-8").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    frames, steps, times, hartree, symbols, index = [], [], [], [], None, 0
    while index < len(lines):
        if not re.fullmatch(r"\s*[0-9]+\s*", lines[index]) or int(lines[index]) < 1:
            raise ValueError(f"{what} frame needs a positive atom count")
        n = int(lines[index])
        if index + 2 + n > len(lines):
            raise ValueError(f"{what} frame is truncated")
        match = _XYZ_COMMENT.fullmatch(lines[index + 1])
        if not match:
            raise ValueError(f"{what} comment line must be 'i = N, E = energy' or "
                             "'i = N, time = t, E = energy'")
        found, vectors = [], []
        for line in lines[index + 2:index + 2 + n]:
            tokens = line.split()
            if len(tokens) != 4 or tokens[0] not in _ELEMENT_SYMBOLS[1:]:
                raise ValueError(f"{what} atom line needs an element symbol and x, y, z")
            found.append(tokens[0])
            vectors.append([_number(t) for t in tokens[1:]])
        if symbols is None:
            symbols = found
        elif found != symbols:
            raise ValueError(f"{what} frames need the same atoms in the same order")
        steps.append(int(match.group(1)))
        times.append(_number(match.group(2)) if match.group(2) is not None else None)
        hartree.append(_number(match.group(3)))
        frames.append(vectors)
        index += 2 + n
    if not frames:
        raise ValueError(f"{what} file has no frame")
    timed = all(t is not None for t in times)
    if not timed and any(t is not None for t in times):
        raise ValueError(f"{what} frames need a time in every comment line or in none")
    return symbols, frames, steps, times if timed else None, hartree


def _companion(path, what, symbols, steps, scale):
    """Per-frame vectors of a force or velocity file of the same run, by step."""
    found, frames, own, _, _ = _xyz_frames(_source(path)[0], f"CP2K {what} file")
    if found != symbols:
        raise ValueError(f"the CP2K {what} file has other atoms than the trajectory")
    rows = dict(zip(own, frames))
    missing = [step for step in steps if step not in rows]
    if missing:
        raise ValueError(f"the CP2K {what} file has no frame for step {missing[0]}")
    return [[[v * scale for v in row] for row in rows[step]] for step in steps]


def _match_evaluations(hartree, evaluations):
    """The log evaluation of each frame, matched by total energy in order, or
    None when a frame has none (a line search evaluates more geometries than
    the trajectory keeps)."""
    found, index = [], 0
    for energy in hartree:
        while index < len(evaluations) and \
                abs(evaluations[index]["energy"] - energy) > _SAME_ENERGY:
            index += 1
        if index == len(evaluations):
            return None
        found.append(evaluations[index])
        index += 1
    return found


def _import_trajectory(destination, report, scope, *, symbols, positions, steps, times, hartree,
                       lattices=None, pbc=None, cell=None, cell_format=None, energies=None,
                       log=None, forces=None, velocities=None, rotated=False):
    """Write a CP2K trajectory with what its run's other files add to it."""
    if (cell is None) != (cell_format is None):
        raise ValueError("cell and cell_format are given together")
    pbc = pbc or [False] * 3
    frames = [{"lattice": None, "positions": x, "forces": None, "stress": None, "energy": None}
              for x in positions]
    log_data = log_entry = cell_entry = temperatures = ener_entry = None
    if log is not None:
        raw, log_entry = _source(log)
        log_data = _read_log(raw.decode("utf-8").splitlines())
        if log_data["atoms"] is not None and [s for s, _ in log_data["atoms"]] != symbols:
            raise ValueError("the CP2K log has other atoms than the trajectory")
    if cell is not None:
        cell_entry = {"filename": Path(cell).name, "format": cell_format}
        if cell_format == "cp2k-cell":
            rows = _cell_rows(cell)
            missing = [step for step in steps if step not in rows]
            if missing:
                raise ValueError(f"the CP2K cell file has no row for step {missing[0]}")
            if times is not None:
                for step, time in zip(steps, times):
                    if abs(rows[step][0] - time) > _TIME_TOLERANCE_FS:
                        raise ValueError(f"CP2K cell time disagrees with trajectory at step {step}")
            given = [rows[step][1] for step in steps]
            if lattices is not None:
                _check_cells(lattices, given)
            lattices = given
            if not any(pbc):
                axes = _PERIODIC.get((log_data or {}).get("periodicity") or "XYZ", "xyz")
                pbc = [axis in axes for axis in "xyz"]
            if not any(pbc):
                raise ValueError("the CP2K log states no periodic cell")
        else:
            lattice, pbc, cell_atoms = _cell_source(cell, cell_format)
            if [a["symbol"] for a in cell_atoms] != symbols:
                raise ValueError("the cell source has other atoms than the trajectory")
            given = [lattice] * len(frames)
            if lattices is not None:
                _check_cells(lattices, given)
            lattices = given
    elif log_data is not None and lattices is None and _constant_cell(log_data):
        axes = _PERIODIC.get(log_data["periodicity"] or "NONE")
        if axes and len(log_data["cell"]) == 3:
            pbc = [axis in axes for axis in "xyz"]
            lattices = [[log_data["cell"][k] for k in "abc"]] * len(frames)
            cell_entry = {"filename": Path(log).name, "format": "cp2k-out"}
    if lattices is not None and any(pbc):
        for frame, lattice in zip(frames, lattices):
            frame["lattice"] = lattice
    if energies is not None:
        if times is None:
            raise ValueError("an MD energy file belongs to an MD trajectory (with times)")
        rows, ener_entry = _ener_rows(energies)
        missing = [step for step in steps if step not in rows]
        if missing:
            raise ValueError(f"the MD energy file has no row for step {missing[0]}")
        if hartree is None:
            hartree = [rows[step][3] for step in steps]
        for step, time, energy in zip(steps, times, hartree):
            row = rows[step]
            if abs(row[0] - time) > _TIME_TOLERANCE_FS or abs(row[3] - energy) > 1e-8 * max(1.0, abs(energy)):
                raise ValueError(f"the MD energy file disagrees with the trajectory at step "
                                 f"{step} (time or potential energy)")
        temperatures = [rows[step][2] for step in steps]
    kind = "md" if times is not None else None
    ensemble = timestep = matched = optimization = None
    if log_data is not None:
        reports = {r["step"]: r for r in log_data["optimization"]}
        for table in (reports, log_data["dynamics"]):
            if hartree is None and all("energy" in table.get(step, {}) for step in steps):
                hartree = [table[step]["energy"] for step in steps]
        if log_data["run_type"] in ("GEO_OPT", "CELL_OPT"):
            kind = "optimization"
        if kind == "md":
            ensemble = {"nve": "nve", "nvt": "nvt", "npt_i": "npt", "npt_f": "npt",
                        "npt_ia": "npt", "nph": "nph"}.get(
                            log_data["settings"].get("ensemble"), "custom") \
                if log_data["settings"].get("ensemble") else None
            timestep = log_data["settings"].get("timestep_fs")
            dynamics = log_data["dynamics"]
            if temperatures is None and all("temperature" in dynamics.get(step, {})
                                            for step in steps):
                temperatures = [dynamics[step]["temperature"] for step in steps]
        if hartree is not None:
            matched = _match_evaluations(hartree, log_data["evaluations"])
        if reports:
            kept = [reports.get(step, {}) for step in steps]
            optimization = {"steps": steps, **({"completed": log_data["completed"]}
                                               if log_data["completed"] is not None else {})}
            for key in ("max_step", "rms_step", "max_gradient", "rms_gradient", "pressure_bar"):
                if any(key in r for r in kept):
                    optimization[key] = [r.get(key) for r in kept]
            for key in ("max_step", "rms_step", "max_gradient", "rms_gradient"):
                limits = {r[key + "_limit"] for r in kept if key + "_limit" in r}
                if len(limits) == 1:
                    optimization[key + "_limit"] = limits.pop()
    if hartree is not None:
        for frame, energy in zip(frames, hartree):
            frame["energy"] = energy * HARTREE_IN_EV
    n = len(symbols)
    if matched is not None:
        for frame, evaluation in zip(frames, matched):
            if rotated:
                continue          # the log's vectors are in the run's own axes
            if evaluation["forces"] is not None and len(evaluation["forces"]) == n:
                frame["forces"] = [[v * _EV_ANGSTROM_PER_AU for v in row]
                                   for row in evaluation["forces"]]
            frame["stress"] = evaluation["stress"]
        for before, frame in zip(frames, frames[1:]):
            # An optimization ends with the energy of the converged geometry
            # evaluated once more, without forces.
            if frame["forces"] is None and frame["positions"] == before["positions"] and \
                    frame["lattice"] == before["lattice"]:
                frame["forces"], frame["stress"] = before["forces"], before["stress"]
    if forces is not None:
        for frame, rows in zip(frames, _companion(forces, "force", symbols, steps,
                                                  _EV_ANGSTROM_PER_AU)):
            frame["forces"] = rows
    speeds = None if velocities is None else \
        _companion(velocities, "velocity", symbols, steps, _ANGSTROM_FS_PER_AU)
    charges = _charges({"Mulliken": matched[-1]["mulliken"],
                        "Hirshfeld": matched[-1]["hirshfeld"]}, symbols) \
        if matched is not None and matched[-1]["converged"] else {}
    version = log_data["version"] if log_data else None
    energy = hartree[-1] if hartree is not None else None
    many = len(frames) > 1
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, report.pop("title")) as writer:
            sections = _write_run(writer, None, symbols, frames, pbc=pbc, kind=kind,
                                  timestep_fs=timestep, extra={
                                      **({"ensemble": ensemble} if ensemble else {}),
                                      **({"x_cp2k_optimization": optimization}
                                         if optimization else {})})
            if many:
                for role, values in (("times", times), ("temperatures", temperatures)):
                    if values is not None:
                        _binary(writer, "trajectory", role, values, [len(frames)])
                if speeds is not None:
                    _binary(writer, "trajectory", "velocities",
                            (v for frame in speeds for row in frame for v in row),
                            [len(frames), n, 3])
            if charges:
                _write_charges(writer, charges, n)
                sections.append("atom_properties")
            if energy is not None:
                writer.set_energies(energy)
            _provenance(writer, "CP2K", version)
        findings = _validated(temporary)
    summary = _run_report(frames, pbc)
    summary.pop("energy_ev")
    return {**summary, **report, "output": str(destination), "program": "CP2K",
            "program_version": version, "program_version_omitted": version is None,
            "sections": sections, "energy_hartree": energy, "first_step": steps[0],
            "last_step": steps[-1], "times_fs": times is not None, "kind": kind,
            "cell_omitted": not any(pbc), "cell": cell_entry,
            "cell_varies": bool(any(pbc) and any(f["lattice"] != frames[0]["lattice"]
                                                 for f in frames)),
            "temperatures": temperatures is not None and many, "energies_file": ener_entry,
            "log": log_entry, "log_steps_matched": matched is not None,
            "log_frames_unmatched": log_data is not None and matched is None,
            "trajectory_forces": many and all(f["forces"] is not None for f in frames),
            "velocities": speeds is not None and many, "atom_properties": sorted(charges),
            "optimization_completed": log_data["completed"] if log_data else None,
            "findings": findings, "scope": scope}


def _constant_cell(log):
    """Whether the run type keeps the cell: GEO_OPT, or MD in NVE or NVT."""
    return log["run_type"] == "GEO_OPT" or (
        log["run_type"] == "MD" and log["settings"].get("ensemble") in ("nve", "nvt"))


def _cell_shape(rows):
    a, b, c = (math.sqrt(sum(v * v for v in row)) for row in rows)
    dot = lambda x, y: sum(i * j for i, j in zip(x, y))           # noqa: E731
    return (a, b, c, *(math.degrees(math.acos(max(-1.0, min(1.0, v)))) for v in (
        dot(rows[1], rows[2]) / (b * c), dot(rows[0], rows[2]) / (a * c),
        dot(rows[0], rows[1]) / (a * b))))


def _check_cells(own, given):
    """The trajectory's own cell parameters must be those of the cell source."""
    for k, (mine, rows) in enumerate(zip(own, given)):
        if any(abs(x - y) > (1e-3 if i < 3 else 1e-2)
               for i, (x, y) in enumerate(zip(_cell_shape(mine), _cell_shape(rows)))):
            raise ValueError(f"the cell source disagrees with the cell of frame {k + 1}; a "
                             "variable-cell run needs its .cell file (cp2k-cell)")


def import_cp2k_xyz(source, destination, *, cell=None, cell_format=None, energies=None,
                    log=None, forces=None, velocities=None):
    raw, entry = _source(source)
    symbols, positions, steps, times, hartree = _xyz_frames(raw)
    return _import_trajectory(
        destination, {"format": "cp2k-xyz", "source": entry,
                      "title": "CP2K XYZ trajectory import"},
        "Frames of a CP2K XMOL trajectory (MOTION/PRINT/TRAJECTORY, FORMAT XMOL) with "
        "positions taken as angstrom, the default UNIT, and the energy E of each comment line "
        "as hartree; a time as fs. The last frame is the structure. " + _COMPANION_SCOPE,
        symbols=symbols, positions=positions, steps=steps, times=times, hartree=hartree,
        cell=cell, cell_format=cell_format, energies=energies, log=log, forces=forces,
        velocities=velocities)


_COMPANION_SCOPE = (
    "Without a cell source an XYZ trajectory is stored as non-periodic. A log or input as cell "
    "source gives one fixed cell; a cell file (.cell) gives each frame its own, by step. An MD "
    "energy file (.ener) adds temperatures after its times and potential energies are checked. "
    "The run's log adds the CP2K version, the fixed cell of a GEO_OPT, NVE or NVT run, the "
    "forces it prints for each frame and the charges of the last one (matched by total energy, "
    "in order), MD temperatures, ensemble and time step, and the convergence values of an "
    "optimization (metadata x_cp2k_optimization; steps in bohr, gradients in hartree/bohr). "
    "Force and velocity files are taken in their default units, hartree/bohr and bohr per "
    "atomic time unit. Kinetic and conserved energies are not stored; step numbers are in this "
    "report.")


# -- DCD trajectory ------------------------------------------------------------

def _records(raw, order):
    """The records of a sequential unformatted Fortran file (4-byte markers)."""
    records, index = [], 0
    while index < len(raw):
        if index + 4 > len(raw):
            raise ValueError("Fortran record marker is truncated")
        size, = struct.unpack_from(order + "i", raw, index)
        end = index + 4 + size
        if size < 0 or end + 4 > len(raw) or struct.unpack_from(order + "i", raw, end)[0] != size:
            raise ValueError("Fortran record is truncated or its length markers disagree")
        records.append(raw[index + 4:end])
        index = end + 4
    return records


def _dcd(raw):
    """(steps, time step in fs, cells (a, gamma, b, beta, alpha, c), positions)."""
    order = next((o for o in "<>" if len(raw) > 4 and struct.unpack_from(o + "i", raw)[0] == 84),
                 None)
    if order is None or raw[4:8] != b"CORD":
        raise ValueError("not a CP2K coordinate DCD file (84-byte 'CORD' header record)")
    records = _records(raw, order)
    header = records[0]
    first, skip = struct.unpack_from(order + "2i", header, 8)
    step, = struct.unpack_from(order + "f", header, 40)
    if struct.unpack_from(order + "i", header, 44)[0] != 1 or len(records) < 3 or \
            b"DCD file created by CP2K" not in records[1] or len(records[2]) != 4:
        raise ValueError("the DCD file does not name CP2K as its writer")
    n, = struct.unpack(order + "i", records[2])
    body = records[3:]
    if n < 1 or not body or len(body) % 4:
        raise ValueError("CP2K DCD file needs a cell and x, y, z records for every frame")
    cells, frames = [], []
    for k in range(0, len(body), 4):
        if len(body[k]) != 48 or any(len(r) != 4 * n for r in body[k + 1:k + 4]):
            raise ValueError("CP2K DCD frame has records of the wrong size")
        cells.append(struct.unpack(order + "6d", body[k]))
        axes = [struct.unpack(f"{order}{n}f", r) for r in body[k + 1:k + 4]]
        frames.append([list(row) for row in zip(*axes)])
    if not all(math.isfinite(v) for f in frames for row in f for v in row):
        raise ValueError("CP2K DCD positions must be finite")
    return [first + k * max(skip, 1) for k in range(len(frames))], step, cells, frames


def import_cp2k_dcd(source, destination, *, structure, structure_format, aligned_cell=False,
                    cell=None, cell_format=None, energies=None, log=None, forces=None,
                    velocities=None):
    raw, entry = _source(source)
    steps, step_fs, cells, positions = _dcd(raw)
    payload, structure_entry = _pdos_structure(structure, structure_format)
    symbols = [a["symbol"] for a in payload["atoms"]]
    if len(symbols) != len(positions[0]):
        raise ValueError(f"the DCD file has {len(positions[0])} atoms, the structure source "
                         f"{len(symbols)}")
    standard = [_lattice_rows((a, b, c), (alpha, beta, gamma))
                for a, gamma, b, beta, alpha, c in cells]
    pbc, lattices = payload["pbc"], standard
    if cell is None and any(pbc) and not aligned_cell and \
            any(abs(v - 90.0) > 1e-6 for c in cells for v in (c[1], c[3], c[4])):
        # The file states lengths and angles only. Coordinates are in the
        # run's own axes, so the orientation must come from the structure.
        lattice = payload["lattice_vectors"]
        _check_cells(standard, [lattice] * len(cells))
        lattices = [lattice] * len(cells)
    if aligned_cell and cell is not None:
        raise ValueError("an aligned DCD file carries its cell; do not name a cell source")
    if aligned_cell and (forces is not None or velocities is not None):
        raise ValueError("force and velocity files are in the run's own axes, an aligned DCD "
                         "file is not")
    timed = step_fs > 0
    report = _import_trajectory(
        destination, {"format": "cp2k-dcd", "source": entry, "structure": structure_entry,
                      "title": "CP2K DCD trajectory import"},
        "Frames of a CP2K DCD trajectory (MOTION/PRINT/TRAJECTORY, FORMAT DCD or "
        "DCD_ALIGNED_CELL): single-precision positions in angstrom, the default UNIT, and each "
        "frame's cell lengths and angles. The file names no elements; they and the periodicity "
        "come from the structure source. A right-angled cell lies along the axes. For another "
        "cell the file does not state the orientation: with aligned_cell it is CP2K's standard "
        "one (a along x, b in the xy plane), otherwise it comes from the structure source, or "
        "from a .cell file when it changes. The file has no energies; the log or the MD energy "
        "file gives them. The log's forces are in the run's axes and are left out of an aligned "
        "file. " + _COMPANION_SCOPE,
        symbols=symbols, positions=positions, steps=steps,
        times=[s * step_fs for s in steps] if timed else None, hartree=None,
        lattices=lattices if any(pbc) else None, pbc=pbc, cell=cell, cell_format=cell_format,
        energies=energies, log=log, forces=forces, velocities=velocities,
        rotated=aligned_cell)
    report["aligned_cell"] = bool(aligned_cell)
    return report


# -- output log ----------------------------------------------------------------

_ENERGY = re.compile(
    rf"\s*ENERGY\|\s+Total FORCE_EVAL \(\s*(\w+)\s*\) energy\s*"
    rf"(?:\(a\.u\.\)|\[a\.u\.\]|\[hartree\])\s*:?\s+({_FLOAT})\s*")
_CELL = re.compile(rf"\s*CELL\|\s+Vector ([abc]) \[angstrom\]:\s+({_FLOAT})\s+({_FLOAT})\s+"
                   rf"({_FLOAT})\s+\|[abc]\|\s*=\s*{_FLOAT}\s*")
# CIAAW abridged weights, or a long-lived isotope's mass number where no
# standard weight is defined. Only a plausibility check, never an assignment.
# https://ciaaw.org/abridged-atomic-weights.htm
# https://ciaaw.org/radioactive-elements.htm
_FIST_MASS = dict(zip(_ELEMENT_SYMBOLS[1:], (
    1.008, 4.0026, 6.94, 9.0122, 10.81, 12.011, 14.007, 15.999, 18.998, 20.18,  # H to Ne
    22.99, 24.305, 26.982, 28.085, 30.974, 32.06, 35.45, 39.95, 39.098, 40.078,  # Na to Ca
    44.956, 47.867, 50.942, 51.996, 54.938, 55.845, 58.933, 58.693, 63.546, 65.38,  # Sc to Zn
    69.723, 72.63, 74.922, 78.971, 79.904, 83.798, 85.468, 87.62, 88.906, 91.222,  # Ga to Zr
    92.906, 95.95, 97, 101.07, 102.91, 106.42, 107.87, 112.41, 114.82, 118.71,  # Nb to Sn
    121.76, 127.6, 126.9, 131.29, 132.91, 137.33, 138.91, 140.12, 140.91, 144.24,  # Sb to Nd
    145, 150.36, 151.96, 157.25, 158.93, 162.5, 164.93, 167.26, 168.93, 173.05,  # Pm to Yb
    174.97, 178.49, 180.95, 183.84, 186.21, 190.23, 192.22, 195.08, 196.97, 200.59,  # Lu to Hg
    204.38, 207.2, 208.98, 209, 210, 222, 223, 226, 227, 232.04,  # Tl to Th
    231.04, 238.03, 237, 244, 243, 247, 247, 251, 252, 257,  # Pa to Fm
    258, 259, 262, 267, 268, 267, 270, 269, 276, 281,  # Md to Ds
    282, 285, 285, 289, 286, 291, 294, 295,  # Rg to Og
)))

# EIP and NNP print eight asterisks for the unused effective charge.
_FIST_ATOM = re.compile(rf"\s*([0-9]+)\s+([0-9]+)\s+(?:_QM_)?([A-Za-z]{{1,2}})\s+({_FLOAT})\s+"
                        rf"({_FLOAT})\s+({_FLOAT})\s+(?:{_FLOAT}|\*{{8}})\s+({_FLOAT})\s*")
_ATOM = re.compile(rf"\s*([0-9]+)\s+([0-9]+)\s+([A-Za-z]{{1,2}})\s+([0-9]+)\s+({_FLOAT})\s+"
                   rf"({_FLOAT})\s+({_FLOAT})\s+{_FLOAT}\s+{_FLOAT}\s*")
_FORCE = re.compile(rf"\s*([0-9]+)\s+([0-9]+)\s+([A-Za-z]{{1,2}})\s+({_FLOAT})\s+({_FLOAT})\s+"
                    rf"({_FLOAT})\s*")
_FORCES_ROW = re.compile(rf"\s*FORCES\|\s+([0-9]+)\s+({_FLOAT})\s+({_FLOAT})\s+({_FLOAT})\s+"
                         rf"{_FLOAT}\s*")
_STRESS_ROW = re.compile(rf"\s*STRESS\|\s+([xyz])\s+({_FLOAT})\s+({_FLOAT})\s+({_FLOAT})\s*")
_POPULATION_ROW = re.compile(rf"\s*([0-9]+)\s+([A-Za-z]{{1,2}})\s+([0-9]+)((?:\s+{_FLOAT})+)\s*")
_DIPOLE = re.compile(rf"\s*X=\s*({_FLOAT})\s+Y=\s*({_FLOAT})\s+Z=\s*({_FLOAT})\s+"
                     rf"Total=\s*({_FLOAT})\s*")
_VIB_ROW = re.compile(rf"\s*VIB\|\s*(Frequency \(cm\^-1\)|Red\.Masses \(a\.u\.\)|"
                      rf"Frc consts \(a\.u\.\)|IR int \(KM/Mole\)|Raman \(A\^4/amu\)|Depol Ratio \([PU]\))"
                      rf"((?:\s+{_FLOAT})+)\s*")
_VIB_ATOM = re.compile(rf"\s*([0-9]+)\s+([A-Za-z]{{1,2}})((?:\s+{_FLOAT})+)\s*")
# 1 hartree/bohr^2 in mdyn/angstrom: E_h / a0^2 = 1556.893 N/m (CODATA 2018).
_MDYN_PER_HARTREE_BOHR2 = 15.56893
# The pressure-sign stress CP2K prints in bar, as kbar for _write_run (which
# takes VASP's 'in kB' sign: positive when the cell is compressed). Checked
# on CP2K 2026.2: two-atom silicon at a = 5.20 A prints a 1/3 trace of
# +2.1e5 bar, at a = 5.80 A -1.0e5 bar.
# CP2K's PRESSURE_UNIT (default bar since 2026; 2024.1 printed GPa).
_KBAR_PER_UNIT = {"bar": 1e-3, "kbar": 1.0, "GPa": 10.0, "MPa": 1e-2, "Pa": 1e-8,
                  "atm": 1.01325e-3}
# Optimization step reports: 'OPT| label  value' (CP2K 2025 and later) and
# ' label = value' between '--------  Informations at step = N' and a dashed
# line (up to 2024; src/motion/gopt_f_methods.F). Steps are in bohr and
# gradients in hartree/bohr.
_OPT_OLD_HEAD = re.compile(r"-+\s+Informations at step =\s*([0-9]+)\s+-+")
_OPT_OLD = re.compile(rf"(\S.*?)\s*=\s*({_FLOAT})")
_OPT_NEW = re.compile(rf"OPT\|\s+(\S.*?)\s{{2,}}({_FLOAT})")
_OPT_KEYS = {
    "total energy [hartree]": "energy", "total energy": "energy",
    "internal pressure [bar]": "pressure_bar",
    "maximum step size": "max_step", "max. step size": "max_step",
    "convergence limit for maximum step size": "max_step_limit",
    "conv. limit for step size": "max_step_limit",
    "rms step size": "rms_step", "convergence limit for rms step size": "rms_step_limit",
    "conv. limit for rms step": "rms_step_limit",
    "maximum gradient": "max_gradient", "max. gradient": "max_gradient",
    "convergence limit for maximum gradient": "max_gradient_limit",
    "conv. limit for gradients": "max_gradient_limit",
    "rms gradient": "rms_gradient",
    "convergence limit for rms gradient": "rms_gradient_limit",
    "conv. limit for rms grad.": "rms_gradient_limit"}
# Value columns of the population tables -> (net charge, spin moment or None).
_POPULATION_COLUMNS = {"Mulliken": {2: (1, None), 4: (2, 3)},
                       "Hirshfeld": {3: (2, None), 5: (4, 3)}}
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
            if pattern is _FIST_ATOM and re.match(r"\s*\d+\s+", lines[index]):
                raise ValueError("Malformed CP2K FIST coordinate row")
            break
        elif lines[index].strip() and not re.match(r"\s*#?\s*Atom\s+Kind\s+(?:Element|Name)", lines[index]):
            raise ValueError(f"CP2K {label} block has an unexpected line before its rows")
        index += 1
    return rows, index


def _populations(lines, index, label):
    """Rows of a Mulliken or Hirshfeld table after its title line: (numbers
    of each row, index after them)."""
    rows = []
    while index < len(lines):
        text = lines[index].strip()
        match = _POPULATION_ROW.fullmatch(lines[index])
        if match:
            rows.append((int(match.group(1)), match.group(2).capitalize(),
                         [_number(t) for t in match.group(4).split()]))
        elif rows:
            break
        elif text and not text.startswith("#"):
            raise ValueError(f"CP2K {label} table has an unexpected line before its rows")
        index += 1
    if [r[0] for r in rows] != list(range(1, len(rows) + 1)):
        raise ValueError(f"CP2K {label} rows must number the atoms from 1")
    return rows, index


def _vibrations(lines, index):
    """The NORMAL MODES - CARTESIAN DISPLACEMENTS block of a vibrational
    analysis: frequencies, reduced masses, force constants and displacements."""
    fields = {"Frequency (cm^-1)": [], "Red.Masses (a.u.)": [], "Frc consts (a.u.)": [],
              "IR int (KM/Mole)": [], "Raman (A^4/amu)": []}
    other = set()
    displacements, current = [], None
    while index < len(lines):
        line = lines[index]
        match = _VIB_ROW.fullmatch(line)
        atom = _VIB_ATOM.fullmatch(line)
        if match:
            values = [_number(t) for t in match.group(2).split()]
            if match.group(1).startswith("Frequency"):
                current = [[] for _ in values]
                displacements.extend(current)
            if match.group(1) in fields:
                fields[match.group(1)].extend(values)
            else:
                other.add(match.group(1))
        elif atom and current is not None:
            values = [_number(t) for t in atom.group(3).split()]
            if len(values) != 3 * len(current):
                raise ValueError("CP2K normal-mode row needs x, y, z for every mode of its group")
            for k, mode in enumerate(current):
                mode.append(values[3 * k:3 * k + 3])
        elif line.strip().startswith("ATOM") or line.strip() in ("VIB|", ""):
            pass
        elif not line.strip().startswith("VIB|"):
            break
        index += 1
    frequencies = fields["Frequency (cm^-1)"]
    if not frequencies:
        raise ValueError("CP2K vibrational analysis has no 'VIB|Frequency (cm^-1)' line")
    for name in ("IR int (KM/Mole)", "Raman (A^4/amu)"):
        # A value too large for CP2K's format prints as asterisks; then the
        # list is incomplete and is not stored.
        if len(fields[name]) != len(frequencies):
            if fields[name]:
                other.add(name)
            fields[name] = []
    for name in ("Red.Masses (a.u.)", "Frc consts (a.u.)"):
        if fields[name] and len(fields[name]) != len(frequencies):
            raise ValueError(f"CP2K vibrational analysis needs one '{name}' value per mode")
    return {"frequencies": frequencies, "reduced_masses": fields["Red.Masses (a.u.)"],
            "force_constants": fields["Frc consts (a.u.)"], "displacements": displacements,
            "ir_intensities": fields["IR int (KM/Mole)"],
            "raman_activities": fields["Raman (A^4/amu)"], "not_stored": other}, index


def _read_log(lines):
    """Everything the importers take from a CP2K output log.

    ``evaluations`` has one entry per printed total energy, in file order,
    with the populations printed before it and the forces and stress printed
    after it; ``optimization`` and ``dynamics`` hold the step reports."""
    version = run_type = periodicity = atoms = forces = None
    stress = mulliken = hirshfeld = dipole = vib = minimum_energy = None
    cell, energies, methods = {}, [], set()
    converged = True
    unread = set()
    evaluations, pending = [], {}
    optimization, dynamics, settings = [], {}, {}
    completed = None
    old_block = False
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
        elif re.match(r"MODULE (?:\w+|PWDFT/SIRIUS):\s+ATOMIC COORDINATES IN ", text, re.IGNORECASE):
            if text.split()[-1].lower() != "angstrom":
                raise ValueError("CP2K atomic coordinates must be printed in angstrom")
            fist = text.upper().startswith("MODULE FIST:")
            rows, index = _block(lines, index, _FIST_ATOM if fist else _ATOM, "atomic coordinates")
            if atoms is None:
                atoms = []
                for row in rows:
                    symbol = row.group(3).capitalize()
                    if fist:
                        if symbol not in _ELEMENT_SYMBOLS[1:] or int(row.group(1)) != len(atoms) + 1:
                            raise ValueError("CP2K FIST requires element names and ordered atom indices")
                        # FIST prints a kind name. A label such as CA may mean carbon.
                        mass = _number(row.group(7))
                        expected = _FIST_MASS[symbol]
                        if mass <= 0 or abs(mass - expected) > max(2.1, 0.1 * expected):
                            raise ValueError(f"CP2K FIST kind {row.group(3)!r} has mass {mass} u, "
                                             f"incompatible with {symbol} ({expected} u)")
                        atoms.append((symbol, [_number(row.group(k)) for k in (4, 5, 6)]))
                        continue
                    number = int(row.group(4))
                    if not 1 <= number < len(_ELEMENT_SYMBOLS) or \
                            _ELEMENT_SYMBOLS[number] != symbol:
                        raise ValueError("CP2K atomic coordinates need an element symbol "
                                         "that agrees with its atomic number")
                    atoms.append((symbol, [_number(row.group(k)) for k in (5, 6, 7)]))
        elif (observable := re.match(
                r"ENERGY\|\s+Total FORCE_EVAL \(\s*SIRIUS\s*\) (gap|free energy)\s+\[", text)):
            unread.add(f"SIRIUS {observable.group(1)}")
        elif text.startswith("ENERGY| Total FORCE_EVAL"):
            match = _ENERGY.fullmatch(line)
            if not match:
                raise ValueError("CP2K total energy line must be in atomic units "
                                 "((a.u.), [a.u.] or [hartree])")
            methods.add(match.group(1))
            energies.append(_number(match.group(2)))
            evaluations.append({"energy": energies[-1], "forces": None, "stress": None,
                                "mulliken": None, "hirshfeld": None, "converged": True,
                                **pending})
            pending = {}
        elif text == "ATOMIC FORCES in [a.u.]":
            rows, index = _block(lines, index, _FORCE, "atomic forces")
            forces = [[_number(row.group(k)) for k in (4, 5, 6)] for row in rows]
            if evaluations:
                evaluations[-1]["forces"] = forces
        elif text.startswith("FORCES| Atomic forces"):
            # CP2K 2026.2 layout: 'FORCES| Atomic forces [hartree/bohr]', a
            # column heading, one 'FORCES| i fx fy fz |f|' row per atom.
            if not text.endswith("[hartree/bohr]"):
                raise ValueError("CP2K 'FORCES| Atomic forces' must be in [hartree/bohr]")
            rows = []
            while index < len(lines) and lines[index].strip().startswith("FORCES|"):
                match = _FORCES_ROW.fullmatch(lines[index])
                if match:
                    rows.append(match)
                index += 1
            if [int(r.group(1)) for r in rows] != list(range(1, len(rows) + 1)):
                raise ValueError("CP2K 'FORCES|' rows must number the atoms from 1")
            forces = [[_number(row.group(k)) for k in (2, 3, 4)] for row in rows]
            if evaluations:
                evaluations[-1]["forces"] = forces
        elif re.fullmatch(r"STRESS\|\s+(Analytical|Numerical) stress tensor \[\w+\]", text):
            unit = text.rsplit("[", 1)[1].rstrip("]")
            if unit not in _KBAR_PER_UNIT:
                raise ValueError("CP2K stress tensor unit must be one of "
                                 + ", ".join(_KBAR_PER_UNIT))
            rows = []
            while index < len(lines) and len(rows) < 3 and \
                    lines[index].strip().startswith("STRESS|"):
                match = _STRESS_ROW.fullmatch(lines[index])
                if match:
                    rows.append(match)
                index += 1
            if [r.group(1) for r in rows] != ["x", "y", "z"]:
                raise ValueError("CP2K stress tensor needs its x, y and z rows")
            stress = [[_number(r.group(k)) * _KBAR_PER_UNIT[unit] for k in (2, 3, 4)]
                      for r in rows]
            if evaluations:
                evaluations[-1]["stress"] = stress
        elif text == "Mulliken Population Analysis":
            mulliken, index = _populations(lines, index, "Mulliken population")
            pending["mulliken"] = mulliken
        elif text == "Hirshfeld Charges":
            hirshfeld, index = _populations(lines, index, "Hirshfeld charge")
            pending["hirshfeld"] = hirshfeld
        elif text == "Dipole moment [Debye]":
            match = _DIPOLE.fullmatch(lines[index]) if index < len(lines) else None
            if not match:
                raise ValueError("CP2K dipole moment needs an 'X= Y= Z= Total=' line")
            dipole = [_number(match.group(k)) for k in (1, 2, 3, 4)]
            index += 1
        elif text == "Minimum Structure - Energy and Forces:":
            match = re.fullmatch(rf"VIB\|\s+Total energy:\s+({_FLOAT})",
                                 lines[index].strip()) if index < len(lines) else None
            if match:
                minimum_energy = _number(match.group(1))
        elif re.fullmatch(r"VIB\|\s+NORMAL MODES - CARTESIAN DISPLACEMENTS", text):
            vib, index = _vibrations(lines, index)
        elif "SCF run NOT converged" in text:
            converged = False
            pending["converged"] = False
        elif text.startswith("GLOBAL| Project name"):
            settings["project"] = text.split("Project name", 1)[1].strip()
        elif text.startswith("OPT| Step number") or _OPT_OLD_HEAD.match(text):
            number = text.split()[-1] if text.startswith("OPT|") else \
                _OPT_OLD_HEAD.match(text).group(1)
            optimization.append({"step": int(number)})
            old_block = not text.startswith("OPT|")
        elif optimization and (text.startswith("OPT|") or old_block):
            if old_block and re.fullmatch(r"-{20,}", text):
                old_block = False
            match = (_OPT_OLD if old_block else _OPT_NEW).fullmatch(text)
            key = _OPT_KEYS.get(match.group(1).lower()) if match else None
            if key:
                optimization[-1][key] = _number(match.group(2))
        elif "OPTIMIZATION COMPLETED" in text:
            completed = True
        elif "MAXIMUM NUMBER OF OPTIMIZATION STEPS REACHED" in text:
            completed = False
        elif text.startswith("MD_PAR| Ensemble type"):
            settings["ensemble"] = text.split()[-1].lower()
        elif text.startswith("MD_PAR| Time step [fs]"):
            settings["timestep_fs"] = _number(text.split()[-1])
        elif text.startswith("MD| Step number"):
            settings["step"] = int(text.split()[-1])
            dynamics[settings["step"]] = {}
        elif text.startswith("MD_INI| Temperature [K]"):
            dynamics.setdefault(0, {})["temperature"] = _number(text.split()[3])
        elif text.startswith("MD_INI| Potential energy [hartree]"):
            dynamics.setdefault(0, {})["energy"] = _number(text.split()[4])
        elif text.startswith("MD| Potential energy [hartree]") and dynamics:
            dynamics[max(dynamics)]["energy"] = _number(text.split()[4])
        elif text.startswith("MD| Temperature [K]") and dynamics:
            dynamics[max(dynamics)]["temperature"] = _number(text.split()[3])
        else:
            if "Loewdin Population Analysis" in text:
                unread.add("Loewdin populations")
    # The quantum subsystem may have its own ordering and fewer atoms.
    # Do not publish subsystem properties as whole-system observables.
    if "QMMM" in methods:
        for name, block in (("Mulliken", mulliken), ("Hirshfeld", hirshfeld), ("dipole", dipole)):
            if block is not None:
                unread.add(f"QM/MM {name}")
        mulliken = hirshfeld = dipole = None
        for evaluation in evaluations:
            evaluation["mulliken"] = evaluation["hirshfeld"] = None
    settings.pop("step", None)
    return {"version": version, "run_type": run_type, "periodicity": periodicity,
            "atoms": atoms, "forces": forces, "stress": stress, "mulliken": mulliken,
            "hirshfeld": hirshfeld, "dipole": dipole, "vib": vib,
            "minimum_energy": minimum_energy, "cell": cell, "energies": energies,
            "methods": methods, "converged": converged, "unread": unread,
            "evaluations": evaluations, "optimization": optimization, "dynamics": dynamics,
            "completed": completed, "settings": settings}


def _charges(tables, symbols):
    """atom_properties roles of the population tables {'Mulliken': rows, ...}."""
    charges = {}
    for name, rows in tables.items():
        if rows is None:
            continue
        if len(rows) != len(symbols) or any(r[1] != s for r, s in zip(rows, symbols)):
            raise ValueError(f"CP2K {name} table needs one row per atom, in atom order")
        columns = {len(r[2]) for r in rows}
        layout = _POPULATION_COLUMNS[name]
        if len(columns) != 1 or next(iter(columns)) not in layout:
            raise ValueError(f"CP2K {name} rows need the restricted or the unrestricted columns")
        net, spin = layout[next(iter(columns))]
        charges[f"{name.lower()}_charge"] = [r[2][net] for r in rows]
        if spin is not None:
            charges.setdefault("spin_population", [r[2][spin] for r in rows])
    return charges


def _write_charges(writer, charges, n):
    writer.add_section({"id": "atom_properties", "kind": "atom_properties",
                        "structure_ref": "structure"})
    for role, values in charges.items():
        _binary(writer, "atom_properties", role, values, [n])


def import_cp2k_out(source, destination, *, structure=None, structure_format=None,
                    embed_source=False):
    if (structure is None) != (structure_format is None):
        raise ValueError("structure and structure_format are given together")
    raw, entry = _source(source)
    log = _read_log(raw.decode("utf-8").splitlines())
    version, run_type, periodicity = log["version"], log["run_type"], log["periodicity"]
    atoms, cell, energies, methods = log["atoms"], log["cell"], log["energies"], log["methods"]
    forces, stress, dipole, vib = log["forces"], log["stress"], log["dipole"], log["vib"]
    mulliken, hirshfeld = log["mulliken"], log["hirshfeld"]
    minimum_energy, converged, unread = log["minimum_energy"], log["converged"], log["unread"]
    supplied = structure_entry = None
    if structure is not None:
        supplied, structure_entry = _pdos_structure(structure, structure_format)
        given = [a["symbol"] for a in supplied["atoms"]]
        if atoms is not None and [s for s, _ in atoms] != given:
            raise ValueError("the structure source has other atoms than the CP2K output")
        if atoms is None:
            atoms = [(a["symbol"], a["position"]) for a in supplied["atoms"]]
        else:
            supplied = structure_entry = None      # the log's own geometry is used
    if not atoms:
        raise ValueError(
            "CP2K output has no 'ATOMIC COORDINATES IN angstrom' block, so it holds no "
            "geometry to convert. CP2K prints that block at PRINT_LEVEL MEDIUM or higher, "
            "not at LOW; name the run's input as the structure source (cp2k-inp), or "
            "convert the run's trajectory file (*-pos-1.xyz, cp2k-xyz) instead")
    stated = periodicity is not None
    axes = _PERIODIC.get(periodicity or "NONE")
    pbc = [axis in axes for axis in "xyz"]
    lattice = [cell[k] for k in "abc"] if len(cell) == 3 else None
    if supplied is not None:
        pbc = supplied["pbc"]
        lattice = supplied.get("lattice_vectors")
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
             "stress": stress if results else None,
             "energy": energies[-1] * HARTREE_IN_EV if results else None}
    charges = _charges({"Mulliken": mulliken, "Hirshfeld": hirshfeld}, symbols) \
        if results else {}
    vibrations = vib if run_type == "VIBRATIONAL_ANALYSIS" else None
    if vibrations is not None and any(len(m) != len(atoms) for m in vibrations["displacements"]):
        raise ValueError("CP2K normal mode needs one row per atom")
    dipole_stored = dipole is not None and results and not any(pbc)
    label = "Geometry of the CP2K run" if single or vibrations else \
        "Input geometry of the CP2K run"
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "CP2K output import") as writer:
            sections = _write_run(writer, label, symbols, [frame], pbc=pbc)
            if results:
                writer.set_energies(energies[-1])
            elif vibrations is not None and minimum_energy is not None:
                writer.set_energies(minimum_energy)
            if charges:
                _write_charges(writer, charges, len(atoms))
                sections.append("atom_properties")
            if dipole_stored:
                writer.set_dipole_moment(total_debye=dipole[3], vector_debye=dipole[:3])
            if vibrations is not None:
                writer.add_section({"id": "vibrations", "kind": "vibrations",
                                    "structure_ref": "structure"})
                frequencies = vibrations["frequencies"]
                metadata = {"frequencies": frequencies,
                            "imaginary": [f < 0 for f in frequencies],
                            "n_modes": len(frequencies), "symbols": symbols,
                            "atoms": [_atom(s, x) for s, x in atoms]}
                if vibrations["reduced_masses"]:
                    metadata["reduced_masses"] = vibrations["reduced_masses"]
                if vibrations["force_constants"]:
                    metadata["force_constants"] = [
                        v * _MDYN_PER_HARTREE_BOHR2 for v in vibrations["force_constants"]]
                for key in ("ir_intensities", "raman_activities"):
                    if vibrations[key]:
                        metadata[key] = vibrations[key]
                writer.add_json("vibrations", "metadata", metadata)
                _binary(writer, "vibrations", "displacements",
                        (v for m in vibrations["displacements"] for row in m for v in row),
                        [len(frequencies), len(atoms), 3])
                sections.append("vibrations")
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
            "stress": frame["forces"] is not None and stress is not None and all(pbc),
            "stress_omitted": stress is not None and not (
                frame["forces"] is not None and results and all(pbc)),
            "atom_properties": sorted(charges),
            "populations_omitted": not charges and (
                mulliken is not None or hirshfeld is not None
                or not unread.isdisjoint({"QM/MM Mulliken", "QM/MM Hirshfeld"})),
            "dipole_debye": dipole[3] if dipole_stored else None,
            "dipole_omitted_periodic": dipole is not None and results and any(pbc),
            "modes": len(vibrations["frequencies"]) if vibrations else 0,
            "imaginary_modes": sum(f < 0 for f in vibrations["frequencies"])
            if vibrations else 0,
            "mode_values_not_stored": sorted(vibrations["not_stored"]) if vibrations else [],
            "energy_minimum_structure_hartree": minimum_energy if vibrations else None,
            "structure": structure_entry,
            "optimization_steps": len(log["optimization"]), "md_steps": len(log["dynamics"]),
            "optimization_completed": log["completed"],
            "ir_intensities": bool(vibrations and vibrations["ir_intensities"]),
            "raman_activities": bool(vibrations and vibrations["raman_activities"]),
            "intensities_of_a_periodic_cell": bool(
                vibrations and vibrations["ir_intensities"] and any(pbc)),
            "blocks_not_converted": sorted(unread), "source_embedded": bool(embed_source),
            "findings": findings,
            "scope": "The CP2K version, the first printed cell and atomic coordinates "
                     "(angstrom) and, for RUN_TYPE ENERGY or ENERGY_FORCE with a converged "
                     "SCF, the last total energy (hartree), the forces ('ATOMIC FORCES in "
                     "[a.u.]' or, from CP2K 2026, 'FORCES| Atomic forces [hartree/bohr]'), "
                     "the stress tensor of a cell periodic on all three axes (in its printed unit, printed "
                     "with the pressure sign and stored as the stress), the Mulliken and "
                     "Hirshfeld net charges with the Mulliken spin moments, and the dipole "
                     "of a non-periodic run. For RUN_TYPE VIBRATIONAL_ANALYSIS, the "
                     "frequencies (cm-1, imaginary as negative), reduced masses (amu), force "
                     "constants (converted from hartree/bohr^2 to mdyn/angstrom) and the "
                     "Cartesian displacements as the log prints them (two decimals, "
                     "convention not declared; MOLDEN_VIB writes them with more digits) at "
                     "the input geometry, with the energy of that structure. IR "
                     "intensities (km/mol) and Raman activities (A^4/amu) are stored as "
                     "printed; in a periodic cell the IR values are only meaningful for a "
                     "Berry-phase dipole (MOMENTS PERIODIC T). For other run types the log does not "
                     "print the geometry its energies belong to, so only the input geometry "
                     "is stored: convert the trajectory with cp2k-xyz and this log (log=). A log at "
                     "PRINT_LEVEL LOW has no coordinates and takes them from a structure "
                     "source. A cell without a "
                     "'CELL| Periodicity' line is not stored. SCF details are not stored. "
                     "Keep the original output."}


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
_PDOS_STRUCTURES = ("cp2k-cube", "cp2k-xyz", "cp2k-out", "cp2k-inp", "qvf")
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
             "cp2k-out": import_cp2k_out, "cp2k-inp": import_cp2k_inp}[fmt](path, archive)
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


# -- band structure ----------------------------------------------------------------

_BS_SET = re.compile(r"#\s*Set\s+([0-9]+):\s+([0-9]+)\s+special points,\s+([0-9]+)\s+k-points,"
                     r"\s+([0-9]+)\s+bands\s*")
_BS_SPECIAL = re.compile(rf"#\s*Special point\s+([0-9]+)\s+({_FLOAT})\s+({_FLOAT})\s+({_FLOAT})"
                         rf"\s+(\S+)\s*")
_BS_POINT = re.compile(rf"#\s*Point\s+([0-9]+)\s+Spin\s+([12]):\s+({_FLOAT})\s+({_FLOAT})\s+"
                       rf"({_FLOAT})\s+({_FLOAT})\s*")
_BS_HEAD = re.compile(r"#\s*Band\s+Energy \[eV\]\s+Occupation\s*")
_BS_ROW = re.compile(rf"\s*([0-9]+)\s+({_FLOAT})\s+({_FLOAT})\s*")
_FERMI_LOG = re.compile(rf"\s*Fermi energy:\s+({_FLOAT})\s*")
_BS_SAME = 1e-6          # fractional coordinates that name the same special point


def _bs_sets(lines):
    """The k-point sets of a CP2K .bs file: special points and, per point,
    its coordinates and the (energies, occupations) of each spin."""
    sets, index = [], 0
    while index < len(lines):
        text = lines[index]
        if not text.strip():
            index += 1
            continue
        head = _BS_SET.fullmatch(text)
        if not head:
            raise ValueError("CP2K band structure needs a '# Set N: S special points, K "
                             "k-points, B bands' line before its points")
        n_special, n_k, n_bands = (int(head.group(k)) for k in (2, 3, 4))
        index += 1
        special = []
        while index < len(lines) and _BS_SPECIAL.fullmatch(lines[index]):
            match = _BS_SPECIAL.fullmatch(lines[index])
            special.append(([_number(match.group(k)) for k in (2, 3, 4)], match.group(5)))
            index += 1
        if len(special) != n_special:
            raise ValueError("CP2K band structure set does not list its special points")
        points = []
        while index < len(lines) and _BS_POINT.fullmatch(lines[index]):
            match = _BS_POINT.fullmatch(lines[index])
            number, spin = int(match.group(1)), int(match.group(2))
            k = [_number(match.group(j)) for j in (3, 4, 5)]
            index += 1
            if index >= len(lines) or not _BS_HEAD.fullmatch(lines[index]):
                raise ValueError("CP2K band structure point needs the 'Band Energy [eV] "
                                 "Occupation' heading")
            index += 1
            rows = []
            while index < len(lines) and _BS_ROW.fullmatch(lines[index]):
                match = _BS_ROW.fullmatch(lines[index])
                rows.append((_number(match.group(2)), _number(match.group(3))))
                index += 1
            if len(rows) != n_bands:
                raise ValueError("CP2K band structure point needs one row per band")
            if spin == 1:
                if number != len(points) + 1:
                    raise ValueError("CP2K band structure points must be numbered from 1")
                points.append({"k": k, "spins": [rows]})
            elif not points or number != len(points) or points[-1]["k"] != k \
                    or len(points[-1]["spins"]) != 1:
                raise ValueError("CP2K band structure Spin 2 block must follow the Spin 1 "
                                 "block of the same point")
            else:
                points[-1]["spins"].append(rows)
        if len(points) != n_k:
            raise ValueError("CP2K band structure set does not hold the k-points it announces")
        sets.append({"special": special, "points": points, "n_bands": n_bands})
    if not sets:
        raise ValueError("CP2K band structure file has no set")
    return sets


def import_cp2k_bs(source, destination, *, structure=None, structure_format=None):
    if (structure is None) != (structure_format is None):
        raise ValueError("structure and structure_format are given together")
    raw, entry = _source(source)
    sets = _bs_sets(raw.decode("utf-8").splitlines())
    n_bands = {s["n_bands"] for s in sets}
    n_spin = {len(p["spins"]) for s in sets for p in s["points"]}
    if len(n_bands) != 1 or len(n_spin) != 1:
        raise ValueError("CP2K band structure sets need the same bands and spins")
    n_bands, n_spin = n_bands.pop(), n_spin.pop()
    kpoints, labels, segments = [], [], []
    for number, kset in enumerate(sets):
        first = len(kpoints)
        marks = []
        for point in kset["points"]:
            name = next((label for k, label in kset["special"]
                         if max(abs(a - b) for a, b in zip(k, point["k"])) < _BS_SAME), "")
            if name:
                marks.append(len(kpoints))
            kpoints.append(point["k"])
            labels.append(name)
        for a, b in zip(marks, marks[1:]):
            segment = {"n_points": b - a + 1, "label_start": labels[a], "label_end": labels[b],
                       "k_start": kpoints[a], "k_end": kpoints[b]}
            if a == marks[0] and number:
                segment["start"] = first
            segments.append(segment)
    n_k = len(kpoints)
    if n_spin * n_k * n_bands > _MAX_VALUES:
        raise ValueError("CP2K band structure exceeds the value limit")
    points = [p for s in sets for p in s["points"]]
    fermi = None
    payload = None
    if structure is not None:
        payload, structure_entry = _pdos_structure(structure, structure_format)
        if structure_format == "cp2k-out":
            text = Path(structure).read_text(encoding="utf-8").splitlines()
            found = [_FERMI_LOG.fullmatch(line) for line in text]
            found = [m for m in found if m]
            if found:
                fermi = _number(found[-1].group(1)) * HARTREE_IN_EV
    else:
        structure_entry = None
    kpath = {"kpoints": kpoints, "labels": labels, "n_spin": n_spin, "n_kpoints": n_k,
             "n_bands": n_bands}
    if segments:
        kpath["segments"] = segments
    if fermi is not None:
        kpath["fermi"] = fermi
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "CP2K band structure import") \
                as writer:
            sections = []
            section = {"id": "bands", "kind": "bands", "label": "CP2K band structure"}
            if payload is not None:
                writer.add_section({"id": "structure", "kind": "structure"})
                writer.add_json("structure", "structure", payload)
                sections.append("structure")
                section["structure_ref"] = "structure"
            writer.add_section(section)
            writer.add_json("bands", "kpath", kpath)
            _binary(writer, "bands", "eigenvalues",
                    (row[0] for s in range(n_spin) for p in points for row in p["spins"][s]),
                    [n_spin, n_k, n_bands])
            _binary(writer, "bands", "occupations",
                    (row[1] for s in range(n_spin) for p in points for row in p["spins"][s]),
                    [n_spin, n_k, n_bands])
            sections.append("bands")
            _provenance(writer, "CP2K", None, fermi=fermi)
        findings = _validated(temporary)
    return {"format": "cp2k-bs", "output": str(destination), "source": entry,
            "program": "CP2K", "sections": sections, "sets": len(sets), "kpoints": n_k,
            "bands": n_bands, "spin_channels": n_spin,
            "special_points": [label for label in labels if label],
            "fermi_energy_ev": fermi, "structure": structure_entry,
            "structure_omitted": structure_entry is None, "program_version_omitted": True,
            "findings": findings,
            "scope": "The k-point sets of FORCE_EVAL/DFT/PRINT/BAND_STRUCTURE: every point in "
                     "file order as fractional reciprocal-lattice coordinates, the special "
                     "points as labels and segments (each set after the first starts a new "
                     "segment), and the band energies (eV) and occupations of each spin. The "
                     "k-point weights are in the file only. The file has no geometry and no "
                     "Fermi level: with a structure source both come from it, the Fermi "
                     "level only from a CP2K output log ('Fermi energy:', hartree). It does "
                     "not state the CP2K version."}


# -- input and restart files ------------------------------------------------------------

_BOOL_TRUE = {"T", "TRUE", ".TRUE.", "ON", "YES", "Y"}
_BOOL_FALSE = {"F", "FALSE", ".FALSE.", "OFF", "NO", "N"}
_LENGTH = {"ANGSTROM": 1.0, "BOHR": 1.0 / BOHR_PER_ANGSTROM, "NM": 10.0, "PM": 0.01}


def _input_tree(lines):
    """A CP2K input as nested sections: {'name', 'parameter', 'keywords', 'children'}.

    The syntax is that of the CP2K manual (input reference, 'Input file
    syntax'): '&NAME [parameter]' opens a section, '&END [NAME]' closes it,
    other lines are 'KEYWORD values'; '!' and '#' start comments. Preprocessor
    directives (@INCLUDE, @SET, @IF) are not expanded, so a file that uses
    them is refused."""
    root = {"name": "", "parameter": "", "keywords": [], "children": []}
    stack = [root]
    for number, raw_line in enumerate(lines, 1):
        line = re.split(r"[!#]", raw_line, maxsplit=1)[0].strip()
        if not line:
            continue
        if line.startswith("@"):
            raise ValueError(f"CP2K input line {number} is a preprocessor directive "
                             f"({line.split()[0]}); expand it before converting")
        if "${" in line or re.search(r"\$\w", line):
            raise ValueError(f"CP2K input line {number} uses a preprocessor variable")
        if line.startswith("&"):
            words = line[1:].split(None, 1)
            if not words:
                raise ValueError(f"CP2K input line {number} has '&' without a section name")
            name = words[0].upper()
            if name == "END":
                if len(stack) == 1:
                    raise ValueError(f"CP2K input line {number} closes a section never opened")
                closed = words[1].split()[0].upper() if len(words) > 1 else None
                if closed is not None and closed != stack[-1]["name"]:
                    raise ValueError(f"CP2K input line {number}: &END {closed} closes "
                                     f"&{stack[-1]['name']}")
                stack.pop()
                continue
            node = {"name": name, "parameter": words[1].strip() if len(words) > 1 else "",
                    "keywords": [], "children": []}
            stack[-1]["children"].append(node)
            stack.append(node)
        else:
            words = line.split(None, 1)
            stack[-1]["keywords"].append((words[0].upper(), words[1] if len(words) > 1 else "",
                                          number))
    if len(stack) != 1:
        raise ValueError(f"CP2K input section &{stack[-1]['name']} is never closed")
    return root


def _child(node, name):
    found = [c for c in node["children"] if c["name"] == name]
    if len(found) > 1:
        raise ValueError(f"CP2K input has more than one &{name} section here")
    return found[0] if found else None


def _keyword(node, name):
    found = [(value, number) for key, value, number in node["keywords"] if key == name]
    if len(found) > 1:
        raise ValueError(f"CP2K input keyword {name} is given twice in &{node['name']}")
    return found[0] if found else (None, None)


def _flag(value, default):
    if value is None:
        return default
    word = value.strip().upper() or "T"
    if word in _BOOL_TRUE:
        return True
    if word in _BOOL_FALSE:
        return False
    raise ValueError(f"CP2K input logical value '{value}' is not recognised")


def _unit_numbers(value, count, default_unit, number, what):
    """'[unit] v1 v2 ...' with a CP2K unit prefix: numbers in angstrom (or as
    given for angles) and the unit name."""
    unit = default_unit
    text = value.strip()
    match = re.match(r"\[([^\]]+)\]\s*(.*)", text)
    if match:
        unit, text = match.group(1).strip(), match.group(2)
    tokens = text.split()
    if len(tokens) != count:
        raise ValueError(f"CP2K input line {number}: {what} needs {count} numbers")
    return [_number(t) for t in tokens], unit


def _length_scale(unit, number):
    scale = _LENGTH.get(unit.upper())
    if scale is None:
        raise ValueError(f"CP2K input line {number}: length unit '{unit}' is not supported "
                         "(angstrom, bohr, nm, pm)")
    return scale


def _input_cell(cell):
    """Rows of the cell in angstrom and the periodic axes of a &CELL section."""
    if _keyword(cell, "CELL_FILE_NAME")[0] is not None:
        raise ValueError("CP2K &CELL reads CELL_FILE_NAME; convert that file's cell instead")
    vectors = {}
    for key in ("A", "B", "C"):
        value, number = _keyword(cell, key)
        if value is not None:
            numbers, unit = _unit_numbers(value, 3, "angstrom", number, f"cell vector {key}")
            vectors[key] = [v * _length_scale(unit, number) for v in numbers]
    abc, number = _keyword(cell, "ABC")
    if vectors and abc is not None:
        raise ValueError("CP2K &CELL gives both A/B/C and ABC")
    if abc is not None:
        lengths, unit = _unit_numbers(abc, 3, "angstrom", number, "ABC")
        lengths = [v * _length_scale(unit, number) for v in lengths]
        angles_value, angle_number = _keyword(cell, "ALPHA_BETA_GAMMA")
        angles = [90.0, 90.0, 90.0]
        if angles_value is not None:
            angles, angle_unit = _unit_numbers(angles_value, 3, "deg", angle_number,
                                               "ALPHA_BETA_GAMMA")
            if angle_unit.lower() not in ("deg", "degree", "degrees"):
                raise ValueError("CP2K ALPHA_BETA_GAMMA must be in degrees")
        rows = _lattice_rows(lengths, angles)
    elif len(vectors) == 3:
        rows = [vectors[k] for k in "ABC"]
    else:
        raise ValueError("CP2K &CELL needs A, B and C or ABC")
    multiple, number = _keyword(cell, "MULTIPLE_UNIT_CELL")
    if multiple is not None and [int(_number(t)) for t in multiple.split()] != [1, 1, 1]:
        raise ValueError("CP2K MULTIPLE_UNIT_CELL other than 1 1 1 is not expanded")
    periodic = (_keyword(cell, "PERIODIC")[0] or "XYZ").strip().upper()
    if periodic not in _PERIODIC:
        raise ValueError("CP2K &CELL PERIODIC value is not recognised")
    return rows, [axis in _PERIODIC[periodic] for axis in "xyz"], periodic


def _exact_cos(degrees):
    """cos of an angle in degrees, exactly 0 at 90 and 270 (math.cos gives 6e-17)."""
    return 0.0 if (degrees - 90.0) % 180.0 == 0.0 else math.cos(math.radians(degrees))


def _lattice_rows(lengths, angles):
    """Cell rows from a, b, c and alpha, beta, gamma in CP2K's orientation
    (cell_types.F): a along x, b in the xy plane."""
    cos_a, cos_b, cos_g = (_exact_cos(v) for v in angles)
    sin_g = math.sqrt(max(0.0, 1.0 - cos_g * cos_g))
    a, b, c = lengths
    cx = c * cos_b
    cy = c * (cos_a - cos_b * cos_g) / sin_g if sin_g else math.inf
    cz2 = c * c - cx * cx - cy * cy
    if not math.isfinite(cy) or cz2 <= 0:
        raise ValueError("CP2K cell lengths and angles do not form a cell")
    return [[a, 0.0, 0.0], [b * cos_g, b * sin_g, 0.0], [cx, cy, math.sqrt(cz2)]]


def _input_run(tree):
    """(RUN_TYPE, MD ensemble in lower case) of an input, None where not given."""
    section = _child(tree, "GLOBAL")
    run_type = _keyword(section, "RUN_TYPE")[0] if section else None
    motion = _child(tree, "MOTION")
    md = _child(motion, "MD") if motion else None
    ensemble = _keyword(md, "ENSEMBLE")[0] if md else None
    run_type = {"GEOMETRY_OPTIMIZATION": "GEO_OPT", "MOLECULAR_DYNAMICS": "MD"}.get(
        (run_type or "").strip().upper(), (run_type or "").strip().upper()) or None
    return run_type, (ensemble or "").strip().lower() or None


def _kind_elements(subsys):
    elements = {}
    for kind in (c for c in subsys["children"] if c["name"] == "KIND"):
        name = kind["parameter"].split()[0] if kind["parameter"] else ""
        element = _keyword(kind, "ELEMENT")[0]
        if name and element:
            elements[name.upper()] = element.strip().capitalize()
    return elements


def _element(label, elements, number):
    """The element of a &COORD kind label: its &KIND ELEMENT, else the
    label's leading letters (CP2K takes the element from the kind name when
    ELEMENT is not given): the whole run of letters, then two, then one."""
    symbol = elements.get(label.upper())
    if symbol is None:
        letters = re.match(r"[A-Za-z]*", label).group(0)
        for candidate in (letters, letters[:2], letters[:1]):
            if candidate and candidate.capitalize() in _ELEMENT_SYMBOLS[1:]:
                symbol = candidate.capitalize()
                break
    if symbol not in _ELEMENT_SYMBOLS[1:]:
        raise ValueError(f"CP2K input line {number}: kind '{label}' names no element; "
                         "give it an ELEMENT in its &KIND section")
    return symbol


def _input_geometry(tree):
    """Atoms (symbol, position, kind label), cell and &FORCE_EVAL of an input."""
    evals = [c for c in tree["children"] if c["name"] == "FORCE_EVAL"]
    with_subsys = [f for f in evals if _child(f, "SUBSYS") is not None]
    if not with_subsys:
        raise ValueError("CP2K input has no &FORCE_EVAL with a &SUBSYS")
    force_eval = with_subsys[0]
    subsys = _child(force_eval, "SUBSYS")
    topology = _child(subsys, "TOPOLOGY")
    if topology is not None and _keyword(topology, "COORD_FILE_NAME")[0] is not None:
        raise ValueError("CP2K &TOPOLOGY reads COORD_FILE_NAME; open that coordinate file "
                         "instead")
    coord = _child(subsys, "COORD")
    if coord is None:
        raise ValueError("CP2K input has no &COORD section")
    cell = _child(subsys, "CELL")
    lattice, pbc, periodic = (None, [False] * 3, None)
    if cell is not None:
        lattice, pbc, periodic = _input_cell(cell)
    scaled = _flag(_keyword(coord, "SCALED")[0], False)
    unit_value, unit_number = _keyword(coord, "UNIT")
    scale = _length_scale(unit_value.strip(), unit_number) if unit_value else 1.0
    elements = _kind_elements(subsys)
    symbols, positions, labels = [], [], []
    for line_number, row in _coord_rows(coord):
        tokens = row.split()
        if len(tokens) < 4:
            raise ValueError(f"CP2K input line {line_number}: a &COORD row needs a kind and "
                             "x, y, z")
        symbols.append(_element(tokens[0], elements, line_number))
        labels.append(tokens[0])
        values = [_number(t) for t in tokens[1:4]]
        if scaled:
            if lattice is None:
                raise ValueError("CP2K &COORD SCALED needs a &CELL")
            values = _cartesian(values, lattice)
        else:
            values = [v * scale for v in values]
        positions.append(values)
    if not symbols:
        raise ValueError("CP2K &COORD lists no atom")
    return {"symbols": symbols, "positions": positions, "labels": labels, "lattice": lattice,
            "pbc": pbc, "periodic": periodic, "scaled": scaled, "force_eval": force_eval,
            "subsys": subsys}


def import_cp2k_inp(source, destination):
    raw, entry = _source(source)
    tree = _input_tree(raw.decode("utf-8").splitlines())
    geometry = _input_geometry(tree)
    symbols, positions, lattice = (geometry[k] for k in ("symbols", "positions", "lattice"))
    pbc, periodic, scaled = (geometry[k] for k in ("pbc", "periodic", "scaled"))
    force_eval = geometry["force_eval"]
    dft = _child(force_eval, "DFT")
    charge = multiplicity = None
    if dft is not None:
        value, number = _keyword(dft, "CHARGE")
        if value is not None:
            charge = int(_number(value))
        value = _keyword(dft, "MULTIPLICITY")[0] or _keyword(dft, "MULTIP")[0]
        if value is not None:
            multiplicity = int(_number(value))
    project = None
    global_section = _child(tree, "GLOBAL")
    if global_section is not None:
        project = (_keyword(global_section, "PROJECT")[0] or
                   _keyword(global_section, "PROJECT_NAME")[0])
        run_type = _keyword(global_section, "RUN_TYPE")[0]
    else:
        run_type = None
    frame = {"lattice": lattice if any(pbc) else None, "positions": positions,
             "forces": None, "stress": None, "energy": None}
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "CP2K input import") as writer:
            sections = _write_run(writer, "Geometry of the CP2K input", symbols, [frame],
                                  pbc=pbc)
            fields = {}
            if charge is not None:
                fields["charge"] = charge
            if multiplicity is not None:
                fields["multiplicity"] = multiplicity
            writer.set_provenance(software=[{"name": "CP2K"}], **fields)
        findings = _validated(temporary)
    return {"format": "cp2k-inp", "output": str(destination), "source": entry,
            "program": "CP2K", "sections": sections, "atoms": len(symbols),
            "project": project.strip() if project else None,
            "run_type": run_type.strip().upper() if run_type else None,
            "periodicity": periodic, "cell_angstrom": lattice, "cell_stored": any(pbc),
            "scaled": scaled, "charge": charge, "multiplicity": multiplicity,
            "findings": findings,
            "scope": "The geometry of the first &FORCE_EVAL with a &SUBSYS: &COORD (kinds "
                     "mapped to elements through &KIND ELEMENT or their leading letters, "
                     "SCALED and UNIT honoured) and &CELL (A/B/C or ABC with "
                     "ALPHA_BETA_GAMMA, unit prefixes, PERIODIC), with &DFT CHARGE and "
                     "MULTIPLICITY. Restart files have the same syntax. The method, basis, "
                     "velocities and other sections are not stored; preprocessor directives, "
                     "COORD_FILE_NAME, CELL_FILE_NAME and MULTIPLE_UNIT_CELL are refused."}


def _coord_rows(coord):
    """The data lines of a &COORD section with their line numbers; its keyword
    lines (SCALED, UNIT) are not atoms."""
    for key, value, number in coord["keywords"]:
        if key in ("SCALED", "UNIT"):
            continue
        yield number, f"{key} {value}"


# -- wavefunction restart ------------------------------------------------------

def _wfn(raw):
    """A CP2K wavefunction restart file (<project>-RESTART.wfn; written by
    write_mo_set_low in src/qs_mo_io.F): the shells of every atom, as a list
    of sets of numbers of functions, and the orbitals of each spin."""
    order = next((o for o in "<>" if len(raw) > 4 and struct.unpack_from(o + "i", raw)[0] == 20),
                 None)
    if order is None:
        raise ValueError("not a CP2K wavefunction file (its first record holds five integers); "
                         "k-point (.kp) and RTP restarts are not read")
    records = _records(raw, order)
    natom, nspin, nao, nset_max, nshell_max = struct.unpack(order + "5i", records[0])
    if min(natom, nao, nset_max, nshell_max) < 1 or nspin not in (1, 2) or len(records) < 4:
        raise ValueError("CP2K wavefunction header is not valid")

    def integers(record, count, what):
        if len(record) != 4 * count:
            raise ValueError(f"CP2K wavefunction {what} record has the wrong size")
        return struct.unpack(f"{order}{count}i", record)

    nset = integers(records[1], natom, "set")
    nshell = integers(records[2], natom * nset_max, "shell")
    nso = integers(records[3], natom * nset_max * nshell_max, "function")
    # Fortran order: nshell(iset, iatom) and nso(ishell, iset, iatom).
    shells = [[[nso[(a * nset_max + i) * nshell_max + k] for k in range(nshell[a * nset_max + i])]
               for i in range(nset[a])] for a in range(natom)]
    if sum(n for atom in shells for block in atom for n in block) != nao:
        raise ValueError("CP2K wavefunction shells do not add up to its number of functions")
    index, spins = 4, []
    for _ in range(nspin):
        if index + 2 > len(records) or len(records[index]) != 16:
            raise ValueError("CP2K wavefunction file has no orbital header for every spin")
        nmo, _, _, nelectron = struct.unpack(order + "4i", records[index])
        if nmo < 1 or len(records) < index + 2 + nmo or len(records[index + 1]) != 16 * nmo or \
                any(len(r) != 8 * nao for r in records[index + 2:index + 2 + nmo]):
            raise ValueError("CP2K wavefunction orbitals are truncated or of the wrong size")
        if nmo * nao > _MAX_VALUES:
            raise ValueError("CP2K wavefunction exceeds the value limit")
        values = struct.unpack(f"{order}{2 * nmo}d", records[index + 1])
        spins.append({"energies": list(values[:nmo]), "occupations": list(values[nmo:]),
                      "electrons": nelectron, "coefficients": [
                          struct.unpack(f"{order}{nao}d", r)
                          for r in records[index + 2:index + 2 + nmo]]})
        index += 2 + nmo
    if index != len(records):
        raise ValueError("CP2K wavefunction file has records after its orbitals (an RTP restart "
                         "is not read)")
    if any(not math.isfinite(v) for spin in spins
           for row in (spin["energies"], spin["occupations"], *spin["coefficients"])
           for v in row):
        raise ValueError("CP2K wavefunction values must be finite")
    return nao, shells, spins


def _basis_library(paths):
    """(ELEMENT, NAME) -> the lines of each entry of a CP2K basis set library (the GTH format of
    data/BASIS_MOLOPT): 'El NAME [alias ...]', the number of sets, then per
    set 'n lmin lmax nexp nshell(lmin..lmax)' and nexp rows of an exponent and
    one coefficient per shell, shells in increasing l."""
    library = {}
    for path in paths:
        block = None
        for line in _source(path)[0].decode("utf-8").splitlines():
            words = re.split(r"[!#]", line, maxsplit=1)[0].split()
            if len(words) > 1 and words[0].capitalize() in _ELEMENT_SYMBOLS[1:]:
                block = []
                for name in words[1:]:
                    library.setdefault((words[0].capitalize(), name.upper()), block)
            elif words and block is not None:
                block.append(words)
    return library


def _basis_sets(rows, name):
    """The sets of one library entry: per set, its shells."""
    try:
        count, index, sets = int(rows[0][0]), 1, []
        for _ in range(count):
            _, lmin, lmax, nexp, *shells = (int(t) for t in rows[index])
            angular = [lmin + k for k, n in enumerate(shells) for _ in range(n)]
            values = [[_number(t) for t in row] for row in rows[index + 1:index + 1 + nexp]]
            if len(shells) != lmax - lmin + 1 or len(values) != nexp or \
                    any(len(row) != 1 + len(angular) for row in values):
                raise ValueError
            sets.append([{"l": l, "exponents": [row[0] for row in values],
                          "coefficients": [row[1 + k] for row in values]}
                         for k, l in enumerate(angular)])
            index += 1 + nexp
        if index != len(rows):
            raise ValueError
    except (IndexError, ValueError):
        raise ValueError(f"the CP2K basis set library entry {name} is malformed") from None
    return sets


def _basis_files(given, dft, folder):
    """The basis set files: those given, else the input's BASIS_SET_FILE_NAME
    looked up beside the input and in $CP2K_DATA_DIR."""
    if given:
        return [Path(p) for p in ([given] if isinstance(given, (str, Path)) else given)]
    names = [value.strip().strip("\"'") for key, value, _ in (dft or {"keywords": []})["keywords"]
             if key == "BASIS_SET_FILE_NAME"] or ["BASIS_SET"]
    folders = [folder] + ([Path(os.environ["CP2K_DATA_DIR"])]
                          if os.environ.get("CP2K_DATA_DIR") else [])
    found = []
    for name in names:
        path = next((f/name for f in folders if (f/name).is_file()), None)
        if path is None:
            raise ValueError(f"the CP2K basis set file {name} is not beside the input or in "
                             "$CP2K_DATA_DIR; name it (basis_files, --basis-file)")
        found.append(path)
    return found


def import_cp2k_wfn(source, destination, *, input_file, basis_files=None):
    raw, entry = _source(source)
    nao, layout, spins = _wfn(raw)
    text, input_entry = _source(input_file)
    geometry = _input_geometry(_input_tree(text.decode("utf-8").splitlines()))
    symbols, labels = geometry["symbols"], geometry["labels"]
    if len(layout) != len(symbols):
        raise ValueError(f"the wavefunction has {len(layout)} atoms, the input {len(symbols)}")
    dft = _child(geometry["force_eval"], "DFT")
    paths = _basis_files(basis_files, dft, Path(input_file).parent)
    library = _basis_library(paths)
    kinds = {(k["parameter"].split() or [""])[0].upper(): k
             for k in geometry["subsys"]["children"] if k["name"] == "KIND"}
    shells, ecp, names = [], [], {}
    for atom, (symbol, label) in enumerate(zip(symbols, labels)):
        kind = kinds.get(label.upper()) or kinds.get(symbol.upper()) or kinds.get("DEFAULT")
        if kind is None:
            raise ValueError(f"the CP2K input has no &KIND for {label}")
        if any(key == "GHOST" for key, _, _ in kind["keywords"]) or _child(kind, "BASIS"):
            raise ValueError(f"&KIND {label}: ghost atoms and inline &BASIS sections are not read")
        orbital = [words[-1] for words in (value.split() for key, value, _ in kind["keywords"]
                                           if key in ("BASIS_SET", "BASIS")) if words
                   and (len(words) == 1 or words[0].upper() == "ORB")]
        if len(orbital) != 1:
            raise ValueError(f"&KIND {label} needs one orbital BASIS_SET")
        sets = library.get((symbol, orbital[0].upper()))
        if sets is not None:
            sets = _basis_sets(sets, f"{symbol} {orbital[0]}")
        else:
            raise ValueError(f"basis set {orbital[0]} of {symbol} is not in "
                             + ", ".join(path.name for path in paths))
        if [[2 * shell["l"] + 1 for shell in block] for block in sets] != layout[atom]:
            raise ValueError(f"basis set {orbital[0]} of {symbol} does not have the shells the "
                             "wavefunction was written with")
        names[label] = orbital[0]
        for shell in (shell for block in sets for shell in block):
            item = {"center": atom, "l": shell["l"], "pure": True,
                    "exponents": shell["exponents"], "coefficients": shell["coefficients"]}
            norm = _shell_norm(item)
            item["coefficients"] = [c / norm for c in item["coefficients"]]
            shells.append(item)
        potential = _keyword(kind, "POTENTIAL")[0] or _keyword(kind, "POT")[0] or ""
        valence = re.search(r"-q([0-9]+)\s*$", potential, re.IGNORECASE)
        if valence:
            core = _ELEMENT_SYMBOLS.index(symbol) - int(valence.group(1))
            if core > 0:
                ecp.append({"center": atom, "n_core_electrons": core,
                            "label": potential.split()[-1]})
    unrestricted = len(spins) == 2
    metadata = {"spin": "unrestricted" if unrestricted else "restricted",
                "orbital_kind": "canonical", "n_ao": nao}
    pbc = geometry["pbc"]
    frame = {"lattice": geometry["lattice"] if any(pbc) else None,
             "positions": geometry["positions"], "forces": None, "stress": None, "energy": None}
    basis = {"structure_ref": "structure", "n_ao": nao, "shells": shells}
    if ecp:
        basis["ecp"] = ecp
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "CP2K wavefunction import") as writer:
            sections = _write_run(writer, None, symbols, [frame], pbc=pbc)
            writer.add_section({"id": "wavefunction", "kind": "wavefunction.gto",
                                "structure_ref": "structure"})
            writer.add_json("wavefunction", "basis", basis)
            for channel, spin in zip(("alpha", "beta"), spins):
                values = {"n_mo": len(spin["energies"]), "energies": spin["energies"],
                          "occupations": spin["occupations"]}
                if unrestricted:
                    metadata[channel] = values
                else:
                    metadata.update(values)
                _binary(writer, "wavefunction",
                        "mo_coefficients" + (f"_{channel}" if unrestricted else ""),
                        (v for row in spin["coefficients"] for v in row),
                        [len(spin["energies"]), nao])
            writer.add_json("wavefunction", "mo_metadata", metadata)
            sections.append("wavefunction")
            _provenance(writer, "CP2K", None)
        findings = _validated(temporary)
    return {"format": "cp2k-wfn", "output": str(destination), "source": entry, "program": "CP2K",
            "program_version_omitted": True, "sections": sections, "atoms": len(symbols),
            "input": input_entry, "basis_files": [path.name for path in paths],
            "basis_sets": names, "n_ao": nao, "spin": metadata["spin"],
            "orbitals": [len(spin["energies"]) for spin in spins],
            "electrons": [spin["electrons"] for spin in spins], "cell_stored": any(pbc),
            "findings": findings,
            "scope": "The orbitals of a CP2K wavefunction restart file (<project>-RESTART.wfn): "
                     "coefficients over the spherical basis functions in CP2K's order (atom, "
                     "set, shell, m = -l..l), energies (hartree) and occupations. The file holds "
                     "neither the geometry nor the basis set: they come from the input or, for a "
                     "run that moved the atoms, its -1.restart file, and from the basis set "
                     "library, whose shells must match the file's. For a periodic cell these are "
                     "the Gamma-point orbitals over lattice-summed functions (spec 5.3). The "
                     "orbitals hold the valence electrons of the pseudopotentials; a -qN "
                     "potential name gives the core count. K-point (.kp) and RTP restarts, ghost "
                     "atoms and inline basis sets are not read."}
