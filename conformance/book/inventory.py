"""Read-only book census. Emit aggregates, never archive paths or logs."""
import csv
import hashlib
import json
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from qvf.validate import validate_qvf


def rows(path):
    with path.open(encoding="utf-8") as stream:
        yield from csv.DictReader(stream)


def inventory(root):
    calc = root / "calculations"
    counts = defaultdict(Counter)
    studies = {}
    for row in rows(calc / "review/chapter-coverage.csv"):
        counts[row["volume"], int(row["chapter"]), "-"]
    for row in rows(calc / "index.csv"):
        path = calc / row["file"]
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
                raise ValueError(f"Digest mismatch in {row['series']}")
        key = row["volume"], int(row["chapter"]), row["series"]
        counts[key][path.suffix] += 1
        studies[path] = key
    files = subprocess.check_output(["git", "ls-files", "-z", "*.qvf"], cwd=root)
    for name in files.decode().split("\0"):
        if not name:
            continue
        path = root / name
        if path in studies:
            key = studies[path]
        else:
            parts = path.relative_to(root).parts
            if (len(parts) >= 5 and parts[:2] == ("calculations", "diagnostics")
                    and parts[2].startswith("Volume-") and parts[3].startswith("Chapter-")):
                key = parts[2][7:], int(parts[3][8:]), "diagnostics"
            elif len(parts) >= 3 and parts[1].startswith("Volume-") and parts[2].startswith("Chapter-"):
                key = parts[1][7:], int(parts[2][8:]), "supplement"
            else:
                key = "other", 0, parts[0]
            counts[key][".qvf"] += 1
        c = counts[key]
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            c["format=" + str(manifest["qvf_version"])] += 1
            c["producer=" + manifest["source"]["version"]] += 1
            for kind in {s["kind"] for s in manifest["sections"]}:
                c[kind] += 1
            for field in ("run_status", "resolved_settings", "optimization", "verdict",
                          "scf_converged", "git_commit", "n_electrons"):
                if field in manifest.get("provenance", {}):
                    c["p." + field] += 1
        report = validate_qvf(str(path))
        c["accepted" if report["ok"] else "rejected"] += 1
        c.update({f["code"] for f in report["findings"]})
    for key in sorted(counts):
        v, chapter, series = key
        if series == "-" and any(k[:2] == key[:2] and k != key for k in counts):
            continue
        yield [v, chapter, series, dict(sorted(counts[key].items()))]


if __name__ == "__main__":
    import jsonschema  # noqa: F401  require schema checks for comparable results

    print("volume,chapter,series,counts")
    out = csv.writer(sys.stdout, lineterminator="\n")
    for volume, chapter, series, counts in inventory(Path(sys.argv[1]).resolve()):
        out.writerow([volume, chapter, series, " ".join(f"{k}:{v}" for k, v in counts.items())])
