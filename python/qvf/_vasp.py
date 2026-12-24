"""VASP result import: LOCPOT, ELFCAR, OUTCAR and vasprun.xml; see docs/converters.md.

Written from the VASP wiki (pages LOCPOT, ELFCAR, CHGCAR, ISIF, Vasprun.xml
and Phonons_from_finite_differences) and from the labels the files carry
themselves. Units of the files: energies eV, forces eV/angstrom, stress kB
with VASP's sign (the wiki's ISIF page: the negative strain derivative of the
energy, positive when the cell is compressed), LOCPOT values eV and ELFCAR
values dimensionless, neither multiplied by the cell volume. Content that is
not converted is named in the report of each importer.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from . import __version__
from ._chgcar import _grids, _volume
from ._legacy_writer import BOHR_PER_ANGSTROM, _ELEMENT_SYMBOLS
from ._poscar import _header, _header_report, _write_structure
from .convert import (_EV_PER_ANGSTROM, _EV_PER_ANGSTROM3, _MAX_TEXT, _MAX_VALUES, _atom,
                      _binary, _new_output, _number, _validated)
from .units import HARTREE_IN_EV
from .writer import Writer

# 1 eV / angstrom^3 = 1.602176634e11 Pa = 1602.176634 kB (exact, 1 kB = 1e8 Pa).
_KB_PER_EV_ANGSTROM3 = 1602.176634
_FLOAT = r"[-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?"
_FIXED = re.compile(r"[-+]?[0-9]+\.[0-9]+")


def _source(path):
    """(text, report entry) of a source file: its base name, size and SHA-256."""
    with open(path, "rb") as stream:
        raw = stream.read(_MAX_TEXT + 1)
    if len(raw) > _MAX_TEXT:
        raise ValueError("converter text limit exceeded (64 MiB)")
    return raw, {"filename": Path(path).name, "bytes": len(raw),
                 "sha256": hashlib.sha256(raw).hexdigest()}


def _embed(writer, raw, entry, program, version, role, media_type=None):
    """Store the source file verbatim as a ``run.record`` member, so the
    manifest carries its SHA-256 and the ``files`` index its base name."""
    section = {"id": "run_record", "kind": "run.record", "program": program}
    if version:
        section["program_version"] = version
    writer.add_section(section)
    writer.add_opaque("run_record", role, raw, media_type=media_type)
    item = {"filename": entry["filename"]}
    if media_type:
        item["media_type"] = media_type
    writer.add_json("run_record", "files", {role: item})


def _provenance(writer, program, version, fermi=None):
    software = {"name": program}
    if version:
        software["version"] = version
    fields = {"software": [software]}
    if fermi is not None:
        fields["fermi_energy_ev"] = fermi
    writer.set_provenance(**fields)


def _cartesian(fractional, lattice):
    return [sum(fractional[i] * lattice[i][j] for i in range(3)) for j in range(3)]


def _write_run(writer, label, symbols, frames, *, pbc, frozen=(), kind=None, timestep_fs=None,
               extra=None):
    """Write the last frame as the structure with its energy, forces and
    stress, and all frames as a trajectory when there are several. A frame is
    a dict of ``lattice`` (rows, angstrom, or None), ``positions`` (angstrom),
    ``energy`` (eV), ``forces`` (eV/angstrom or None) and ``stress`` (3x3 kB with VASP's sign, or None). Returns the
    section ids written."""
    last, n = frames[-1], len(symbols)
    section = {"id": "structure", "kind": "structure"}
    if label:
        section["label"] = label
    writer.add_section(section)
    payload = {"atoms": [_atom(s, x) for s, x in zip(symbols, last["positions"])], "pbc": pbc}
    if last["lattice"] is not None:
        payload["lattice_vectors"] = last["lattice"]
    writer.add_json("structure", "structure", payload)
    if frozen:
        writer.set_constraints(frozen_atoms=list(frozen))
    sections = ["structure"]
    if last["forces"] is not None:
        writer.add_section({"id": "forces", "kind": "forces", "structure_ref": "structure"})
        _binary(writer, "forces", "gradient",
                (-v * _EV_PER_ANGSTROM for row in last["forces"] for v in row), [n, 3])
        if last["stress"] is not None and all(pbc):
            _binary(writer, "forces", "stress",
                    (-v / _KB_PER_EV_ANGSTROM3 * _EV_PER_ANGSTROM3
                     for row in last["stress"] for v in row), [3, 3])
        sections.append("forces")
    if len(frames) > 1:
        writer.add_section({"id": "trajectory", "kind": "trajectory",
                            "structure_ref": "structure"})
        metadata = {"symbols": list(symbols), "n_frames": len(frames)}
        if all(f["lattice"] is not None for f in frames):
            metadata["pbc"] = pbc
        if kind:
            metadata["kind"] = kind
        if timestep_fs is not None:
            metadata["timestep_fs"] = timestep_fs
        if all(f["energy"] is not None for f in frames):
            metadata["energies"] = [f["energy"] / HARTREE_IN_EV for f in frames]
        metadata.update(extra or {})
        writer.add_json("trajectory", "metadata", metadata)
        _binary(writer, "trajectory", "coords",
                (v for f in frames for x in f["positions"] for v in x), [len(frames), n, 3])
        if "pbc" in metadata:
            _binary(writer, "trajectory", "lattice",
                    (v for f in frames for row in f["lattice"] for v in row),
                    [len(frames), 3, 3])
        if all(f["forces"] is not None for f in frames):
            _binary(writer, "trajectory", "gradient",
                    (-v * _EV_PER_ANGSTROM for f in frames for row in f["forces"] for v in row),
                    [len(frames), n, 3])
        sections.append("trajectory")
    return sections


def _run_report(frames, pbc):
    last = frames[-1]
    return {"frames": len(frames), "atoms": len(last["positions"]),
            "energy_ev": last["energy"],
            "forces": last["forces"] is not None,
            "stress": last["forces"] is not None and last["stress"] is not None and all(pbc),
            "stress_omitted_without_forces": last["forces"] is None
            and last["stress"] is not None,
            "trajectory_stress_frames_omitted":
                sum(f["stress"] is not None for f in frames) if len(frames) > 1 else 0}


# -- LOCPOT and ELFCAR -----------------------------------------------------

def _scalar_grids(source, destination, species, name, sections, unit, calculation):
    """Import a CHGCAR-layout file whose grids are stored as written.
    ``sections`` maps each accepted number of grids to the (id, kind, label)
    of the grids that are stored; further grids are counted as omitted."""
    raw, entry = _source(source)
    lines = raw.decode("utf-8").splitlines()
    head = _header(lines, species)
    shape, grids, skipped = _grids(lines, head["index"])
    lattice = head["lattice"]
    nx, ny, nz = shape
    grid = {"origin": [0.0, 0.0, 0.0],
            "voxel_vectors": [[v * BOHR_PER_ANGSTROM / shape[a] for v in row]
                              for a, row in enumerate(lattice)],
            "shape": shape, "periodic": [True] * 3, "includes_endpoint": False,
            "structure_ref": "structure", "units": {"data": unit}}
    # File index x + nx*(y + ny*z); QVF index z + nz*(y + ny*x).
    order = [x + nx * (y + ny * z) for x in range(nx) for y in range(ny) for z in range(nz)]
    if len(grids) not in sections:
        raise ValueError(f"{name} import accepts {sorted(sections)} grids, not {len(grids)}")
    chosen = sections[len(grids)]
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, calculation) as writer:
            _write_structure(writer, head)
            for (sid, kind, label), values in zip(chosen, grids):
                writer.add_section({"id": sid, "kind": kind, "label": label,
                                    "structure_ref": "structure"})
                writer.add_json(sid, "grid", grid)
                _binary(writer, sid, "data", (values[i] for i in order), shape)
            _provenance(writer, "VASP", None)
        findings = _validated(temporary)
    written = grids[:len(chosen)]
    return {"format": name, "output": str(destination), "source": entry,
            **_header_report(head), "sections": ["structure"] + [s[0] for s in chosen],
            "shape": shape, "grids": len(grids), "grids_omitted": len(grids) - len(written),
            "units": unit, "cell_volume_angstrom3": _volume(lattice),
            "minimum": [min(g) for g in written], "maximum": [max(g) for g in written],
            "mean": [sum(g) / len(g) for g in written],
            "lines_skipped": skipped, "program_version_omitted": True, "findings": findings}


def import_locpot(source, destination, *, species=None):
    report = _scalar_grids(
        source, destination, species, "vasp-locpot",
        {1: [("potential", "volume.generic", "Local potential (VASP LOCPOT), eV as written")],
         2: [("potential_up", "volume.generic",
              "Local potential, spin up (VASP LOCPOT), eV as written"),
             ("potential_down", "volume.generic",
              "Local potential, spin down (VASP LOCPOT), eV as written")],
         4: [("potential", "volume.generic",
              "Scalar local potential of a noncollinear run (VASP LOCPOT), eV as written")]},
        "ev", "VASP LOCPOT import")
    report["scope"] = (
        "Structure and the local potential in eV exactly as written (not divided by the "
        "cell volume), as volume.generic: the file does not say which contributions it "
        "holds (LVTOT, LVHAR, WRT_POTENTIAL) or its sign convention, so it is not stored "
        "as volume.potential. One grid, or two for spin up and spin down; of the four "
        "grids of a noncollinear file only the first is stored. The VASP version is not "
        "in the file.")
    return report


def import_elfcar(source, destination, *, species=None):
    report = _scalar_grids(
        source, destination, species, "vasp-elfcar",
        {1: [("elf", "volume.elf", "Electron localization function (VASP ELFCAR)")],
         2: [("elf_up", "volume.elf", "Electron localization function, spin up (VASP ELFCAR)"),
             ("elf_down", "volume.elf",
              "Electron localization function, spin down (VASP ELFCAR)")]},
        "dimensionless", "VASP ELFCAR import")
    report["scope"] = (
        "Structure and the electron localization function as written (dimensionless, not "
        "divided by the cell volume); one grid, or ELF-up then ELF-down of a "
        "spin-polarized run. The VASP version is not in the file.")
    return report


# -- OUTCAR ------------------------------------------------------------------

_OUTCAR_MODE = re.compile(
    rf"\s*([0-9]+)\s+(f|f/i)\s*=\s*({_FLOAT})\s+THz\s+({_FLOAT})\s+2PiTHz\s*({_FLOAT})\s+cm-1"
    rf"\s+({_FLOAT})\s+meV\s*")


def _rows(lines, index, columns, label):
    """Numeric rows of ``columns`` values from ``index`` to the next dashed
    line or blank line; returns (rows, index after them)."""
    rows = []
    while index < len(lines) and lines[index].strip() and not lines[index].lstrip().startswith("--"):
        tokens = lines[index].split()
        if len(tokens) != columns:
            raise ValueError(f"OUTCAR {label} row needs {columns} numbers")
        rows.append([_number(t) for t in tokens])
        index += 1
    return rows, index


def _outcar(lines):
    version = None
    match = re.match(r"\s*vasp\.([0-9][^\s]*)", lines[0]) if lines else None
    if match:
        version = match.group(1)
    species, counts = [], None
    lattice, stress, pending, fermi = None, None, None, None
    frames, modes, unread = [], [], set()
    index = 0
    while index < len(lines):
        line = lines[index]
        text = line.strip()
        index += 1
        if text.startswith("VRHFIN"):
            match = re.match(r"VRHFIN\s*=\s*([A-Z][a-z]?)\s*:", text)
            if not match or match.group(1) not in _ELEMENT_SYMBOLS[1:]:
                raise ValueError("OUTCAR VRHFIN line does not name an element")
            species.append(match.group(1))
        elif text.startswith("ions per type"):
            match = re.fullmatch(r"ions per type\s*=\s*([0-9 ]+)", text)
            if not match:
                raise ValueError("OUTCAR 'ions per type' needs integer counts")
            counts = [int(t) for t in match.group(1).split()]
        elif text.startswith("direct lattice vectors"):
            rows, index = _rows(lines, index, 6, "lattice")
            if len(rows) != 3:
                raise ValueError("OUTCAR lattice block needs three vectors")
            lattice = [row[:3] for row in rows]
        elif text.startswith("FORCE on cell =-STRESS in cart. coord."):
            if index >= len(lines) or lines[index].split() != [
                    "Direction", "XX", "YY", "ZZ", "XY", "YZ", "ZX"]:
                raise ValueError("OUTCAR stress block needs the XX YY ZZ XY YZ ZX header")
            while index < len(lines) and not lines[index].strip().startswith("in kB"):
                if not lines[index].strip():
                    raise ValueError("OUTCAR stress block has no 'in kB' line")
                index += 1
            values = _FIXED.findall(lines[index][lines[index].index("in kB") + 5:]) \
                if index < len(lines) else []
            if len(values) != 6:
                raise ValueError("OUTCAR 'in kB' line needs six components")
            xx, yy, zz, xy, yz, zx = (_number(v) for v in values)
            stress = [[xx, xy, zx], [xy, yy, yz], [zx, yz, zz]]
            index += 1
        elif text.startswith("POSITION") and text.endswith("TOTAL-FORCE (eV/Angst)"):
            index += 1                                    # dashed line
            rows, index = _rows(lines, index, 6, "POSITION / TOTAL-FORCE")
            pending = {"lattice": lattice, "positions": [r[:3] for r in rows],
                       "forces": [r[3:] for r in rows], "stress": stress, "energy": None}
            stress = None
        elif text.startswith("FREE ENERGIE OF THE ION-ELECTRON SYSTEM (eV)"):
            match = None
            for offset in range(index, min(index + 3, len(lines))):
                match = re.fullmatch(rf"\s*free\s+energy\s+TOTEN\s*=\s*({_FLOAT})\s+eV\s*",
                                     lines[offset])
                if match:
                    break
            if not match:
                raise ValueError("OUTCAR free-energy block has no 'free energy TOTEN = ... eV'")
            if pending is not None:
                pending["energy"] = _number(match.group(1))
                frames.append(pending)
                pending = None
        elif text.startswith("E-fermi"):
            match = re.match(rf"E-fermi\s*:\s*({_FLOAT})", text)
            if match:
                fermi = _number(match.group(1))
        elif text == "Eigenvectors and eigenvalues of the dynamical matrix":
            modes = []
            while index < len(lines):
                match = _OUTCAR_MODE.fullmatch(lines[index])
                if match:
                    if index + 1 >= len(lines) or lines[index + 1].split() != [
                            "X", "Y", "Z", "dx", "dy", "dz"]:
                        raise ValueError("OUTCAR mode needs the X Y Z dx dy dz header")
                    rows, index = _rows(lines, index + 2, 6, "mode")
                    sign = -1.0 if match.group(2) == "f/i" else 1.0
                    modes.append({"frequency": sign * _number(match.group(5)),
                                  "positions": [r[:3] for r in rows],
                                  "displacements": [r[3:] for r in rows]})
                elif lines[index].strip() and not lines[index].lstrip().startswith("--"):
                    break
                else:
                    index += 1
        else:
            for key, name in (("Eigenvectors after division by SQRT(mass)",
                               "eigenvectors after division by SQRT(mass)"),
                              ("magnetization (x)", "per-atom magnetization"),
                              ("total charge ", "per-atom charges"),
                              ("BORN EFFECTIVE CHARGES", "Born effective charges"),
                              ("MACROSCOPIC STATIC DIELECTRIC TENSOR", "dielectric tensor"),
                              ("ELASTIC MODULI", "elastic moduli"),
                              ("band No.  band energies     occupation",
                               "band energies and occupations"),
                              ("PIEZOELECTRIC TENSOR", "piezoelectric tensor")):
                if (text + " ").startswith(key):
                    unread.add(name)
    return {"version": version, "species": species, "counts": counts, "frames": frames,
            "incomplete_step": pending is not None, "fermi": fermi, "modes": modes,
            "unread": sorted(unread)}


def import_outcar(source, destination, *, embed_source=False):
    raw, entry = _source(source)
    lines = raw.decode("utf-8").splitlines()
    data = _outcar(lines)
    frames, counts = data["frames"], data["counts"]
    if not frames:
        raise ValueError("OUTCAR has no completed ionic step (POSITION / TOTAL-FORCE table "
                         "followed by 'free  energy   TOTEN')")
    if counts is None or len(data["species"]) < len(counts):
        raise ValueError("OUTCAR needs a VRHFIN line for each entry of 'ions per type'")
    species = data["species"][:len(counts)]
    symbols = [s for s, c in zip(species, counts) for _ in range(c)]
    n = len(symbols)
    for frame in frames:
        if frame["lattice"] is None:
            raise ValueError("OUTCAR has no 'direct lattice vectors' block before the positions")
        if len(frame["positions"]) != n:
            raise ValueError("OUTCAR position table does not have one row per atom")
        if _volume(frame["lattice"]) < 1e-12:
            raise ValueError("OUTCAR lattice vectors are linearly dependent")
    modes = data["modes"]
    if any(len(m["displacements"]) != n for m in modes):
        raise ValueError("OUTCAR mode does not have one row per atom")
    pbc = [True] * 3
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "VASP OUTCAR import") as writer:
            sections = _write_run(writer, None, symbols, frames, pbc=pbc)
            writer.set_energies(frames[-1]["energy"] / HARTREE_IN_EV,
                                units_note="VASP free energy TOTEN, converted from eV")
            if modes:
                writer.add_section({"id": "vibrations", "kind": "vibrations",
                                    "structure_ref": "structure"})
                frequencies = [m["frequency"] for m in modes]
                writer.add_json("vibrations", "metadata", {
                    "frequencies": frequencies, "imaginary": [f < 0 for f in frequencies],
                    "n_modes": len(modes), "symbols": symbols,
                    "atoms": [_atom(s, x) for s, x in zip(symbols, modes[0]["positions"])]})
                _binary(writer, "vibrations", "displacements",
                        (v for m in modes for row in m["displacements"] for v in row),
                        [len(modes), n, 3])
                sections.append("vibrations")
            _provenance(writer, "VASP", data["version"], data["fermi"])
            if embed_source:
                _embed(writer, raw, entry, "vasp", data["version"], "log")
                sections.append("run_record")
        findings = _validated(temporary)
    return {"format": "vasp-outcar", "output": str(destination), "source": entry,
            "program": "VASP", "program_version": data["version"], "sections": sections,
            "species": species, "counts": counts, **_run_report(frames, pbc),
            "fermi_energy_ev": data["fermi"], "modes": len(modes),
            "imaginary_modes": sum(m["frequency"] < 0 for m in modes),
            "incomplete_last_step_omitted": data["incomplete_step"],
            "blocks_not_converted": data["unread"], "source_embedded": bool(embed_source),
            "findings": findings,
            "scope": "Ionic steps (lattice, Cartesian positions, TOTAL-FORCE, 'in kB' stress "
                     "and free energy TOTEN), the last E-fermi and the modes of the dynamical "
                     "matrix (cm-1, f/i as negative; eigenvectors as printed, convention not "
                     "declared). The energy without entropy, energy(sigma->0), electronic "
                     "steps, band energies, magnetization, charges, Selective dynamics and "
                     "response tensors are not stored. Keep the original OUTCAR."}


# -- vasprun.xml -------------------------------------------------------------

# Field names of the partial DOS -> (l, m); m as in spec Appendix A.2.
_ORBITALS = {"s": (0, None), "p": (1, None), "d": (2, None), "f": (3, None),
             "py": (1, -1), "pz": (1, 0), "px": (1, 1),
             "dxy": (2, -2), "dyz": (2, -1), "dz2": (2, 0), "dxz": (2, 1),
             "x2-y2": (2, 2), "dx2-y2": (2, 2), "dx2": (2, 2)}


def _vectors(node, name, columns=3):
    found = None if node is None else node.find(f"varray[@name='{name}']")
    if found is None:
        return None
    rows = [[_number(t) for t in (v.text or "").split()] for v in found.findall("v")]
    if any(len(row) != columns for row in rows):
        raise ValueError(f"vasprun.xml varray {name} needs {columns} numbers per row")
    return rows


def _named(node, name):
    """The text of the first <i name=...> below ``node``, else None."""
    if node is None:
        return None
    for item in node.iter("i"):
        if item.get("name") == name:
            return (item.text or "").strip()
    return None


def _xml_structure(node):
    basis = _vectors(node.find("crystal"), "basis")
    positions = _vectors(node, "positions")
    if basis is None or len(basis) != 3 or positions is None:
        raise ValueError("vasprun.xml structure needs a basis and positions")
    if _volume(basis) < 1e-12:
        raise ValueError("vasprun.xml lattice vectors are linearly dependent")
    return basis, [_cartesian(x, basis) for x in positions]


def _sets(node, fields, label):
    """(field names, <set> element) of the <array> below ``node``."""
    array = node.find("array") if node is not None else None
    if array is None or array.find("set") is None:
        raise ValueError(f"vasprun.xml {label} needs an array with a set")
    names = [(f.text or "").strip() for f in array.findall("field")]
    if fields is not None and names != fields:
        raise ValueError(f"vasprun.xml {label} fields are {names}, not {fields}")
    return names, array.find("set")


def _table(node):
    return [[_number(t) for t in (r.text or "").split()] for r in node.findall("r")]


def _eigenvalues(node):
    """[spin][kpoint][band] -> (eigenvalue eV, occupation as written)."""
    _, outer = _sets(node, ["eigene", "occ"], "eigenvalues")
    spins = []
    for spin in outer.findall("set"):
        kpoints = [_table(k) for k in spin.findall("set")]
        if not kpoints or any(len(k) != len(kpoints[0]) or any(len(r) != 2 for r in k)
                              for k in kpoints) or not kpoints[0]:
            raise ValueError("vasprun.xml eigenvalues need the same bands at every k-point")
        spins.append(kpoints)
    if len(spins) not in (1, 2) or any(len(s) != len(spins[0]) for s in spins):
        raise ValueError("vasprun.xml eigenvalues need one or two spin sets of equal size")
    return spins


def _dos(node, efermi):
    """Total and projected DOS of a <dos> element, energies relative to E_F."""
    _, outer = _sets(node.find("total"), ["energy", "total", "integrated"], "total DOS")
    spins = [_table(s) for s in outer.findall("set")]
    if len(spins) not in (1, 2, 4) or not spins[0] or any(
            len(s) != len(spins[0]) or any(len(r) != 3 for r in s) for s in spins):
        raise ValueError("vasprun.xml total DOS needs one, two or four spin sets of equal size")
    grid = [row[0] for row in spins[0]]
    if any(abs(row[0] - e) > 1e-6 for s in spins for row, e in zip(s, grid)):
        raise ValueError("vasprun.xml total DOS spin sets need one energy grid")
    # A noncollinear run has four sets: the density of states and its x, y and z magnetization.
    noncollinear = len(spins) == 4
    magnetization = max(abs(row[1]) for s in spins[1:] for row in s) if noncollinear else None
    if noncollinear:
        spins = spins[:1]
    result = {"energies": [e - efermi for e in grid],
              "total": [[row[1] for row in s] for s in spins], "partial": None,
              "partial_omitted": None, "magnetization_omitted": magnetization}
    partial = node.find("partial")
    if partial is not None:
        names, outer = _sets(partial, None, "partial DOS")
        if not names or names[0] != "energy":
            raise ValueError("vasprun.xml partial DOS needs energy as its first field")
        ions = [[_table(s) for s in ion.findall("set")] for ion in outer.findall("set")]
        if not ions or any(len(ion) != len(ions[0]) for ion in ions):
            raise ValueError("vasprun.xml partial DOS needs the same spin sets for every ion")
        if noncollinear and len(ions[0]) == 4:
            ions = [ion[:1] for ion in ions]
        if len(ions[0]) != len(spins):
            result["partial_omitted"] = (f"{len(ions[0])} spin sets per ion beside "
                                         f"{len(spins)} of the total DOS")
        else:
            for ion in ions:
                for table in ion:
                    if len(table) != len(grid) or any(
                            len(row) != len(names) or abs(row[0] - e) > 1e-6
                            for row, e in zip(table, grid)):
                        raise ValueError("vasprun.xml partial DOS needs the total DOS grid")
            result["partial"] = {"fields": names[1:], "ions": ions}
    return result


def import_vasprun(source, destination, *, embed_source=False):
    raw, entry = _source(source)
    text = raw.decode("utf-8")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ValueError("vasprun.xml must not contain a DOCTYPE or entity declarations")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"vasprun.xml is not well-formed: {error}") from None
    if root.tag != "modeling":
        raise ValueError("vasprun.xml requires the modeling root element")
    generator = root.find("generator")
    version = _named(generator, "version") or None
    atoms = root.find("atominfo/array[@name='atoms']/set")
    if atoms is None:
        raise ValueError("vasprun.xml requires atominfo with the atoms array")
    symbols = []
    for row in atoms.findall("rc"):
        cells = row.findall("c")
        symbol = (cells[0].text or "").strip() if cells else ""
        if symbol not in _ELEMENT_SYMBOLS[1:]:
            raise ValueError(f"vasprun.xml atom {symbol!r} is not an element")
        symbols.append(symbol)
    n = len(symbols)
    if not n:
        raise ValueError("vasprun.xml requires at least one atom")
    frames, bands, dos, efermi, asymmetry = [], None, None, None, None
    calculations = root.findall("calculation")
    for calculation in calculations:
        structure = calculation.find("structure")
        if structure is None:
            raise ValueError("vasprun.xml calculation needs a structure")
        lattice, positions = _xml_structure(structure)
        if len(positions) != n:
            raise ValueError("vasprun.xml structure does not have one position per atom")
        forces = _vectors(calculation, "forces")
        stress = _vectors(calculation, "stress")
        if forces is not None and len(forces) != n:
            raise ValueError("vasprun.xml forces need one row per atom")
        if stress is not None and len(stress) != 3:
            raise ValueError("vasprun.xml stress needs three rows")
        if stress is not None:
            # VASP's own numerical noise: up to 0.64 kB in real runs (#37).
            scale = max(abs(v) for row in stress for v in row)
            difference = max(abs(stress[i][j] - stress[j][i]) for i in range(3) for j in range(i))
            if difference > 0.01 * scale + 1.0:
                raise ValueError("vasprun.xml stress is not symmetric")
            asymmetry = max(asymmetry or 0.0, difference)
            stress = [[(stress[i][j] + stress[j][i]) / 2 for j in range(3)] for i in range(3)]
        energy = calculation.find("energy")
        value = None
        if energy is not None:
            for item in energy.findall("i"):
                if item.get("name") == "e_fr_energy":
                    value = _number((item.text or "").strip())
        frames.append({"lattice": lattice, "positions": positions, "forces": forces,
                       "stress": stress, "energy": value})
        if calculation.find("eigenvalues") is not None:
            bands = _eigenvalues(calculation.find("eigenvalues"))
        node = calculation.find("dos")
        if node is not None:
            fermi_text = _named(node, "efermi")
            efermi = _number(fermi_text) if fermi_text else None
            dos = _dos(node, efermi) if efermi is not None and node.find("total") is not None \
                else None
    if not frames:
        raise ValueError("vasprun.xml has no calculation element (no ionic step)")
    if frames[-1]["energy"] is None:
        if len(frames) == 1:
            raise ValueError("vasprun.xml calculation has no e_fr_energy")
        frames.pop()                       # an interrupted last ionic step
        incomplete = True
    else:
        incomplete = False
    if any(f["energy"] is None for f in frames):
        raise ValueError("vasprun.xml calculation has no e_fr_energy")
    # Selective dynamics of the initial structure.
    frozen, partial = [], 0
    initial = root.find("structure[@name='initialpos']")
    selective = initial.find("varray[@name='selective']") if initial is not None else None
    if selective is not None:
        flags = [(v.text or "").split() for v in selective.findall("v")]
        if len(flags) != n or any(len(f) != 3 or set(f) - {"T", "F"} for f in flags):
            raise ValueError("vasprun.xml selective needs T or F for each coordinate")
        frozen = [k for k, f in enumerate(flags) if f == ["F"] * 3]
        partial = sum("F" in f and f != ["F"] * 3 for f in flags)
    final = root.find("structure[@name='finalpos']")
    final_differs = None
    if final is not None:
        lattice, positions = _xml_structure(final)
        last = frames[-1]
        final_differs = len(positions) != n or any(
            abs(a - b) > 1e-6 for p, q in zip(positions + lattice,
                                              last["positions"] + last["lattice"])
            for a, b in zip(p, q))
    parameters, incar = root.find("parameters"), root.find("incar")

    def setting(name):
        value = _named(incar, name)
        return value if value is not None else _named(parameters, name)

    ibrion = setting("IBRION")
    kind = {"0": "md", "1": "optimization", "2": "optimization",
            "3": "optimization"}.get(ibrion or "")
    potim = setting("POTIM")
    timestep = _number(potim) if kind == "md" and potim else None
    spinor = (setting("LNONCOLLINEAR") or "F").upper().startswith("T")
    nelect = setting("NELECT")
    nelect = _number(nelect) if nelect else None
    kpoints = _vectors(root.find("kpoints"), "kpointlist")
    weights = _vectors(root.find("kpoints"), "weights", 1)
    pbc = [True] * 3
    report = {"stress_asymmetry_kb": asymmetry}
    # With an external pressure, e_fr_energy is the enthalpy E + PSTRESS * V.
    pressure = _named(parameters, "PSTRESS") or _named(incar, "PSTRESS")
    pressure = _number(pressure) if pressure else 0.0
    if pressure:
        for frame in frames:
            frame["energy"] -= pressure * _volume(frame["lattice"]) / _KB_PER_EV_ANGSTROM3
    report["pstress_kb"] = pressure
    occupation_factor = None
    if bands is not None:
        if kpoints is None or len(kpoints) != len(bands[0]):
            raise ValueError("vasprun.xml kpointlist needs one row per eigenvalue k-point")
        if spinor and len(bands) != 1:
            raise ValueError("vasprun.xml noncollinear eigenvalues need one spin set")
        if len(bands) * len(kpoints) * len(bands[0][0]) > _MAX_VALUES:
            raise ValueError("vasprun.xml eigenvalues exceed the value limit")
        if weights is not None and len(weights) == len(kpoints) and nelect:
            total = sum(w[0] * row[1] for s in bands for w, k in zip(weights, s) for row in k)
            report["occupation_sum"] = total
            tolerance = 1e-3 * max(1.0, nelect)
            if len(bands) == 2 or spinor:
                occupation_factor = 1.0 if abs(total - nelect) < tolerance else None
            elif abs(2 * total - nelect) < tolerance:
                occupation_factor = 2.0
            elif abs(total - nelect) < tolerance:
                occupation_factor = 1.0
    with _new_output(destination) as temporary:
        with Writer(temporary, "qvf.convert", __version__, "VASP vasprun.xml import") as writer:
            sections = _write_run(writer, None, symbols, frames, pbc=pbc, frozen=frozen,
                                  kind=kind, timestep_fs=timestep)
            writer.set_energies(frames[-1]["energy"] / HARTREE_IN_EV,
                                units_note="VASP free energy (e_fr_energy), converted from eV"
                                + ("; PSTRESS * volume subtracted" if pressure else ""))
            if bands is not None:
                shape = [len(bands), len(kpoints), len(bands[0][0])]
                writer.add_section({"id": "bands", "kind": "bands",
                                    "label": "Eigenvalues at the k-points of the calculation",
                                    "structure_ref": "structure"})
                kpath = {"kpoints": kpoints, "n_spin": shape[0], "n_kpoints": shape[1],
                         "n_bands": shape[2], "spinor": spinor}
                if efermi is not None:
                    kpath["fermi"] = efermi
                writer.add_json("bands", "kpath", kpath)
                _binary(writer, "bands", "eigenvalues",
                        (row[0] for s in bands for k in s for row in k), shape)
                if occupation_factor is not None:
                    _binary(writer, "bands", "occupations",
                            (row[1] * occupation_factor for s in bands for k in s for row in k),
                            shape)
                sections.append("bands")
            if dos is not None:
                fields = {"n_spin": len(dos["total"]), "fermi_energy_ev": efermi,
                          "structure_ref": "structure"}
                points = len(dos["energies"])
                writer.add_section({"id": "dos_total", "kind": "dos.total", **fields})
                _binary(writer, "dos_total", "energies", dos["energies"], [points])
                _binary(writer, "dos_total", "dos", (v for s in dos["total"] for v in s),
                        [len(dos["total"]), points])
                sections.append("dos_total")
                if dos["partial"] is not None:
                    names, ions = dos["partial"]["fields"], dos["partial"]["ions"]
                    channels = []
                    for a in range(len(ions)):
                        for name in names:
                            channel = {"atom": a, "label": f"{symbols[a]}{a + 1} {name}"} \
                                if a < n else {"label": f"ion {a + 1} {name}"}
                            if name in _ORBITALS:
                                l, m = _ORBITALS[name]
                                channel["l"] = l
                                if m is not None:
                                    channel["m"] = m
                            channels.append(channel)
                    writer.add_section({"id": "dos_projected", "kind": "dos.projected",
                                        "channels": channels, **fields})
                    _binary(writer, "dos_projected", "energies", dos["energies"], [points])
                    _binary(writer, "dos_projected", "projections",
                            (row[c + 1] for s in range(len(dos["total"])) for ion in ions
                             for c in range(len(names)) for row in ion[s]),
                            [len(dos["total"]), len(channels), points])
                    sections.append("dos_projected")
            _provenance(writer, "VASP", version, efermi)
            if embed_source:
                _embed(writer, raw, entry, "vasp", version, "log", "application/xml")
                sections.append("run_record")
        findings = _validated(temporary)
    used = {"generator", "incar", "kpoints", "parameters", "atominfo", "structure",
            "calculation"}
    last = calculations[len(frames) - 1]
    energies = {i.get("name"): _number((i.text or "").strip())
                for i in last.find("energy").findall("i")}
    report.update({
        "format": "vasprun", "output": str(destination), "source": entry, "program": "VASP",
        "program_version": version, "sections": sections, **_run_report(frames, pbc),
        "energies_ev": energies, "trajectory_kind": kind, "fermi_energy_ev": efermi,
        "kpoints": len(kpoints) if bands is not None else 0,
        "bands": len(bands[0][0]) if bands is not None else 0,
        "spin_channels": len(bands) if bands is not None else None, "spinor": spinor,
        "occupations": occupation_factor is not None, "occupation_factor": occupation_factor,
        "kpoint_weights_omitted": bands is not None and weights is not None,
        "dos_points": len(dos["energies"]) if dos else 0,
        "projected_dos": bool(dos and dos["partial"]),
        "projected_dos_omitted": dos["partial_omitted"] if dos else None,
        "integrated_dos_omitted": dos is not None,
        "dos_magnetization_omitted_max": dos["magnetization_omitted"] if dos else None,
        "frozen_atoms": len(frozen), "partially_fixed_atoms_omitted": partial,
        "finalpos_differs_from_last_step": final_differs,
        "incomplete_last_step_omitted": incomplete,
        "elements_not_converted": sorted({c.tag for c in root} - used)
        + sorted({"calculation/" + c.tag for calc in calculations for c in calc}
                 - {"calculation/" + t for t in ("structure", "varray", "energy", "eigenvalues",
                                                 "dos", "scstep", "time")}),
        "source_embedded": bool(embed_source), "findings": findings,
        "scope": "Ionic steps (lattice, positions, forces, stress, free energy e_fr_energy), "
                 "fully fixed atoms, and the eigenvalues, occupations and DOS of the last "
                 "step that has them. e_wo_entrp and e_0_energy are in this report only. "
                 "K-point weights, the integrated DOS, electronic steps, the dynamical "
                 "matrix (dynmat), dielectric data, magnetization, a finalpos that differs "
                 "from the last step, INCAR settings and POTCAR information are not stored. "
                 "Keep the original vasprun.xml."})
    return report
