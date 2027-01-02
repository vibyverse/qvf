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


def write_evidence(stem):
    """Synthetic LiH. Exercise serialization without an electronic structure job."""
    import numpy as np

    molecule = vq.Molecule([vq.Atom(3, [0., 0., 0.]), vq.Atom(1, [0., 0., 3.])])
    plan = OutputPlan(stem, "molecular_scf", "rhf", "example", None, ())
    wf = {"basis": [{"center": i, "l": 0, "exponents": [1.], "coefficients": [1.]} for i in range(2)],
          "ecp": [{"center": 0, "n_core_electrons": 2}], "n_electrons": 2,
          "mo_metadata": {"n_ao": 2, "n_mo": 2, "spin": "restricted", "orbital_kind": "canonical",
                          "occupation_semantics": "electron_occupation", "occupations": [2., 0.],
                          "energies": [-.5, .2]},
          "mo_coefficients": np.eye(2)}
    write_qvf(stem, plan, molecule=molecule, wf_data=wf, ecp_total_ncore=2,
              scf_history_data=[{"iter": 1, "energy_eh": -1., "grad_max": .03},
                                {"iter": 2, "energy_eh": -1.1, "delta_e": -.1, "fock_mixing": 0.}])


def check_companions(directory):
    import numpy as np
    from vibeqc.output.formats.qvf import qvf_link_companion_orbitals

    for index in range(2):
        with np.load(directory / f"{index}.npz", allow_pickle=False) as arrays:
            blocks = [{"k_index": i, "k_point": point.tolist()} for i, point in enumerate(arrays["points"])]
            wf = {"mo_metadata": {"spin": "unrestricted"}}
            bloch = {"mo_metadata": {"blocks": blocks}}
            for spin in ("alpha", "beta"):
                wf["mo_metadata"][spin] = {"occupations": arrays[spin].tolist()}
                wf["mo_coefficients_" + spin] = arrays["mo_coefficients_" + spin]
                bloch["density_" + spin] = arrays["density_" + spin]
        # An absent source label stays unknown. Test the Gamma hypothesis
        # only on this in-memory projection, including a reciprocal shift.
        assert qvf_link_companion_orbitals(wf, bloch)["k_index"] is None
        wf["mo_metadata"]["k_point"] = [1., 0., 0.]
        link = qvf_link_companion_orbitals(wf, bloch)
        assert link["k_index"] == 3 and link["matches_density"]
        assert link["max_density_difference"] <= 1e-8
        bloch["density_beta"][3, 0, 0, 0] += .001
        assert not qvf_link_companion_orbitals(wf, bloch)["matches_density"]


if __name__ == "__main__":
    if sys.argv[1] == "write":
        write_attempt(Path(sys.argv[2]))
    elif sys.argv[1] == "companion":
        check_companions(Path(sys.argv[2]))
    elif sys.argv[1] == "evidence":
        write_evidence(Path(sys.argv[2]))
    elif sys.argv[1] == "periodic":
        from vibeqc.qvf_job import _runner_kwargs, load_job_container

        job = load_job_container(Path(sys.argv[2]))
        assert job.spec["kpoints"] == [2, 3, 4]
        assert _runner_kwargs(job, vq.run_periodic_job)["kpoints"] == [2, 3, 4]
    else:
        from vibeqc.qvf_job import _runner_kwargs, load_job_container

        job = load_job_container(Path(sys.argv[2]))
        assert job.spec["solvation"] == {"model": "cpcm", "solvent": "water"}
        options = _runner_kwargs(job, vq.run_job)
        if not {"solvation", "solvent"}.intersection(options):
            sys.exit(42)  # No solvent argument reaches the runner.
        value = options.get("solvation") or options.get("solvent")
        assert "water" in str(value).lower()
