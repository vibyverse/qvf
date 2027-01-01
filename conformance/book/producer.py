"""Write a synthetic retained subset through the installed vibe-qc writer."""
from pathlib import Path
import sys

import vibeqc as vq
from vibeqc.output.formats.qvf import OutputPlan, write_qvf


def write_attempt(stem):
    frames = [vq.Molecule([vq.Atom(1, [0., 0., 0.]), vq.Atom(1, [0., 0., z])])
              for z in (1.5, 1.8, 1.4, 1.4)]
    plan = OutputPlan(stem, "opt", "rhf", "sto-3g", None, ())
    write_qvf(stem, plan, molecule=frames[-1], trajectory_frames=frames,
              trajectory_energies=[-1., -.9, -1.1, -1.1], run_status="failed",
              job_spec={"job_type": "molecular", "method": "rhf", "basis": "sto-3g",
                        "solvation": {"model": "cpcm", "solvent": "water"}},
              run_record={"program": "example", "input_text": "synthetic", "exit_status": 1})


if __name__ == "__main__":
    if sys.argv[1] == "write":
        write_attempt(Path(sys.argv[2]))
    else:
        from vibeqc.qvf_job import _runner_kwargs, load_job_container

        job = load_job_container(Path(sys.argv[2]))
        assert job.spec["solvation"] == {"model": "cpcm", "solvent": "water"}
        options = _runner_kwargs(job, vq.run_job)
        if not {"solvation", "solvent"}.intersection(options):
            sys.exit(42)  # No solvent argument reaches the runner.
        value = options.get("solvation") or options.get("solvent")
        assert "water" in str(value).lower()
