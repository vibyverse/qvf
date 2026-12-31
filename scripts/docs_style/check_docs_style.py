#!/usr/bin/env python3
"""Check a manual against the rules of STYLE-GUIDE.md that a program can test.

    python scripts/docs_style/check_docs_style.py            check the converted pages
    python scripts/docs_style/check_docs_style.py --all      check the pending pages too

The settings are in ``scripts/docs_style.json`` of the repository:

    pages       glob patterns of the pages, relative to the repository
    pending     {pattern: reason}: pages that are not converted yet, or never will be
    exceptions  [{"page", "text", "reason"}]: text that may stay as it is

The check reads prose only. It skips code blocks, inline code, formulas, link
targets, comments and HTML tags. It also reports an exception that no page needs,
and a copy of the guide that was edited here instead of at its source.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
LOCK = "docs_style.lock.json"

OLD_NAMES = {"vibe-view": "vibe-viewer", "vibe-sketch": "vibe-sketcher",
             "vibe-queue": "vibe-scheduler"}
TERMS = {
    "SLURM": "Slurm", "fails closed": "stops with an error", "fail closed": "stop with an error",
    "front door": "the name of the function", "first-class": "say what it does",
    "TD-DFT": "TDDFT", "Hartree Fock": "Hartree-Fock", "Kohn Sham": "Kohn-Sham",
}
CASE_SENSITIVE = {"SLURM"}
BRITISH = {
    "analyse": "analyze", "analysed": "analyzed", "analyses the": "analyzes the",
    "artefact": "artifact", "artefacts": "artifacts", "behaviour": "behavior",
    "behaviours": "behaviors", "cancelled": "canceled", "catalogue": "catalog",
    "centre": "center", "centres": "centers", "centred": "centered", "colour": "color",
    "colours": "colors", "coloured": "colored", "grey": "gray", "initialise": "initialize",
    "labelled": "labeled", "licence": "license", "modelling": "modeling",
    "neighbour": "neighbor", "neighbours": "neighbors", "neighbouring": "neighboring",
    "normalise": "normalize", "normalised": "normalized", "normalisation": "normalization",
    "optimise": "optimize", "optimised": "optimized", "optimisation": "optimization",
    "organise": "organize", "recognise": "recognize", "recognised": "recognized",
    "serialise": "serialize", "serialised": "serialized", "stereocentre": "stereocenter",
    "summarise": "summarize", "visualise": "visualize", "visualisation": "visualization",
}
BOXES = {"note", "warning", "tip"}
OTHER_BOXES = {"important", "caution", "danger", "attention", "hint", "error", "admonition"}
SHELLS = {"sh", "bash", "shell", "console", "zsh"}
FENCE = re.compile(r"^[ \t>]*(`{3,}|~{3,}|:{3,})[ \t]*(\{?[\w+:-]*\}?)")


def blank(match):
    """Replace a match by spaces, so that line numbers stay right."""
    return re.sub(r"[^\n]", " ", match.group(0))


def split(text):
    """Return (prose, [(line number, language, line)], [(line number, box)])."""
    prose, code, boxes, stack = [], [], [], []
    for number, line in enumerate(text.split("\n"), 1):
        match = FENCE.match(line)
        if match and (not stack or stack[-1][2]):
            mark, info = match.groups()
            if stack and not info and mark[0] == stack[-1][0] and len(mark) >= stack[-1][1]:
                stack.pop()
            elif info or mark[0] != ":":
                name = info.strip("{}").lower()
                is_box = info.startswith("{") and name in BOXES | OTHER_BOXES
                if is_box:
                    boxes.append((number, name))
                # A directive in colons holds prose, and so does a box.
                stack.append((mark[0], len(mark), is_box or mark[0] == ":", name))
            prose.append("")
        elif match and not match.group(2) and match.group(1)[0] == stack[-1][0] \
                and len(match.group(1)) >= stack[-1][1]:
            stack.pop()
            prose.append("")
        elif stack and not stack[-1][2]:
            code.append((number, stack[-1][3], line))
            prose.append("")
        else:
            box = re.match(r"^\s*(?:!!!\s+(\w+)|\.\. (\w+)::)", line)
            if box and (box[1] or box[2]) in BOXES | OTHER_BOXES:
                boxes.append((number, box[1] or box[2]))
            prose.append(line)
    text = "\n".join(prose)
    for pattern in (r"<!--.*?-->", r"\$\$.*?\$\$", r"(`+)(?!`).+?(?<!`)\1(?!`)",
                    r"(?<![\\$])\$[^$\n]+\$", r"\]\([^)\s]*(?:\s+\"[^\"]*\")?\)",
                    r"^\[[^\]]+\]:[^\n]*$", r"^\([\w.:-]+\)=$", r"<[^<>\n]+>", r"https?://\S+"):
        text = re.sub(pattern, blank, text, flags=re.S | re.M)
    return text, code, boxes


def findings(text):
    """Yield (line number, found text, advice) for one page."""
    prose, code, boxes = split(text)
    for number, line in enumerate(prose.split("\n"), 1):
        for mark in re.findall("[\u2013\u2014]", line):
            yield number, mark, "use a comma, a colon, parentheses, a hyphen or a new sentence"
        for table in (OLD_NAMES, TERMS, BRITISH):
            for word, better in table.items():
                flags = 0 if word in CASE_SENSITIVE else re.I
                pattern = r"(?<![\w/.-])" + re.escape(word) + r"(?![\w/-])"
                for match in re.finditer(pattern, line, flags):
                    yield number, match.group(0), "write: " + better
    for number, language, line in code:
        if language in SHELLS and re.match(r"\s*[$%] \S", line):
            yield number, line.strip(), "leave out the prompt; put output in a text block"
    for number, name in boxes:
        if name in OTHER_BOXES:
            yield number, name, "use note, warning or tip"


def local_edits():
    lock = HERE / LOCK
    if not lock.is_file():
        return []                       # the source itself has no lock file
    files = json.loads(lock.read_text(encoding="utf-8"))["files"]
    return [name for name, digest in files.items() if not (HERE / name).is_file()
            or hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest]


def check(root, settings, everything=False):
    """Return the list of problems of one repository."""
    problems = [f"{name}: edited here; change it in vibyverse/vibyverse" for name in local_edits()]
    pending, exceptions = settings.get("pending", {}), settings.get("exceptions", [])
    used, checked = set(), 0
    pages = sorted({p for pattern in settings["pages"] for p in root.glob(pattern) if p.is_file()})
    names = [p.relative_to(root).as_posix() for p in pages]
    for pattern in pending:
        if not any(fnmatch.fnmatch(name, pattern) for name in names):
            problems.append(f"pending pattern matches no page: {pattern}")
    for page, name in zip(pages, names):
        if not everything and any(fnmatch.fnmatch(name, pattern) for pattern in pending):
            continue
        checked += 1
        lines = page.read_text(encoding="utf-8").split("\n")
        for number, found, advice in findings("\n".join(lines)):
            excused = [i for i, e in enumerate(exceptions)
                       if fnmatch.fnmatch(name, e["page"]) and e["text"] in lines[number - 1]
                       and found in e["text"]]
            used.update(excused)
            if not excused:
                problems.append(f"{name}:{number}: {found!r}: {advice}")
    if not everything:
        problems += [f"exception is not needed: {e['page']}: {e['text']!r}"
                     for i, e in enumerate(exceptions) if i not in used]
    if not checked and not everything:
        problems.append("no page was checked")
    return problems, checked


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=HERE.parents[1])
    parser.add_argument("--all", action="store_true", help="check the pending pages too")
    args = parser.parse_args()
    settings = json.loads((args.root / "scripts/docs_style.json").read_text(encoding="utf-8"))
    problems, checked = check(args.root, settings, args.all)
    print("\n".join(problems + [f"{checked} pages checked, {len(problems)} problems"]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
