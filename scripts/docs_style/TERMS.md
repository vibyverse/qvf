# Term list for the Vibyverse manuals

Approved on 30 December 2026. Part of the [style guide](STYLE-GUIDE.md). Names in
code, commands, options, paths, addresses and quoted output keep their spelling.

## Products

| Use | Do not use | Note |
|---|---|---|
| vibe-qc | QC, Vibe-QC; `vibeqc` in prose | `vibeqc` is the Python package |
| vibe-viewer; then "the viewer" | Viewer, View, vibe-view | `vibe-view` only where compatibility is explained |
| vibe-sketcher; then "the sketcher" | Sketcher, Sketch, vibe-sketch | as above |
| vibe-scheduler | Scheduler, vibe-queue; "vq" as the product | `vq` in code font is the command |
| QVF | qvf in prose | `qvf` is the command and the Python package |
| the Vibyverse programs | family, toolset, ecosystem, companions, tools | "Vibyverse suite" only for the installable suite |

## Work and machines

| Use | Meaning | Do not use |
|---|---|---|
| calculation | The scientific task: one method applied to one structure | computation, simulation (except molecular dynamics) |
| job | One submission to vibe-scheduler, with its own job ID | task, run |
| run | One execution of a program; "to run" as a verb | |
| task | Only a Slurm task | |
| step | One part of a campaign | node |
| host | A computer that is configured in vibe-scheduler | box, remote, machine (in reference text) |
| computer | Any computer, including the reader's | machine, box |
| login node, compute node | The two kinds of node of a cluster | head node, submit host |
| batch system | Slurm or PBS | batch scheduler, queue system |
| Slurm; PBS; Torque/PBS for Torque | | SLURM, PBS/Torque |
| program | Software that calculates: vibe-qc, ORCA, CP2K | engine, calculator, code, backend |
| runtime | A program version that vibe-scheduler installed and checked | build, generation (except in runtime reference pages) |
| environment | A Python environment, or shell variables | venv |

"Engine" stays for the internal modules of vibe-qc, such as JAN. "Backend" stays
where an option has that name.

## Files and structures

| Use | Meaning | Do not use |
|---|---|---|
| QVF archive; then "the archive" | One `.qvf` file | QVF file, container, document |
| section, member | A part of a QVF archive; one entry in it | |
| job archive | The stored workspace of a finished job in vibe-scheduler | archive alone |
| runtime bundle | A runtime that can be moved to another host | bundle alone |
| document | A drawing in vibe-sketcher (`.qvf` or `.vsk`) | |
| input file | What a program reads | deck, input deck |
| structure | Elements, positions, cell and, if present, bonds | |
| geometry | Only the positions, as in "geometry optimization" | geometry for the whole structure |
| geometry optimization | Changes the positions, and the cell if stated | relaxation (except "cell relaxation" for solids) |
| directory | | folder (except in a graphical file dialog) |
| command line | | CLI, console, shell (unless the shell itself is meant) |
| basis set; auxiliary basis set | "basis" alone after the first mention | aux basis, fit basis |
| k-point, k-point mesh | | k point, k-grid |
| unit cell, primitive cell | "cell" alone after the first mention | |
| closed-shell, open-shell | Hyphen before a noun | |

## Spelling

American English: analyze, artifact, behavior, canceled, catalog, center, color,
gray, labeled, license, modeling, neighbor, normalize, optimize, program,
stereocenter. Also: 2D, 3D.

| Subject | Write |
|---|---|
| Methods | Hartree-Fock, Kohn-Sham, DFT, TDDFT, MP2, CCSD(T), DLPNO-CCSD(T), D3(BJ) |
| Functionals | B3LYP, PBE, PBE0, ωB97X-D3, r²SCAN |
| Basis sets | def2-SVP, def2-TZVP, cc-pVTZ, 6-31G*, STO-3G, pob-TZVP-rev2 |
| Energy | Ha, mHa, eV, kcal/mol, kJ/mol. In words: hartree |
| Length | Å, bohr. In words: angstrom |
| Other | cm⁻¹, K, MiB, GiB |

`E_h` in equations and `hartree` in data fields stay as they are. A quoted input
such as `b3lyp` or `6-31g*` stays as the program expects it.

## Internal words to replace on public pages

| Instead of | Write |
|---|---|
| fails closed | stops with an error |
| receipt | record |
| lane, route | way, method, or the name of the option |
| front door | the name of the function, such as `run_job` |
| qualified, acceptance | tested, and what was tested |
| validation envelope | tested range |
| provenance | origin, or "how it was made" (the QVF field keeps its name) |
| fleet | your hosts (except in the name "fleet broker") |
| internal decisions and issue numbers | leave out |

Check each case. "Route", "qualified" or "candidate" can carry a scientific or
legal limit. Then the sentence keeps that limit.

## German

| English | German |
|---|---|
| structure; geometry | Struktur; Geometrie (Startgeometrie) |
| calculation; run | Rechnung; Lauf |
| job (vibe-scheduler) | Job (new; the pages have no word for it now) |
| input file | Eingabedatei |
| basis set | Basissatz (now "Basis") |
| archive; document; file | Archiv; Dokument; Datei |
| drawing; species | Zeichnung; Spezies |
