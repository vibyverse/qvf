"""Optional cross-project tests. Run explicitly with pytest and separate runtimes."""
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest

from test_collection import write_retained_steps

from qvf import Reader, Writer
from qvf.operations import repack
from qvf.validate import validate_qvf

HERE = Path(__file__).parent


def invoke(runtime, script, *args, omission=None):
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    result = subprocess.run([env[runtime], HERE / script, *args], env=env)
    if omission and result.returncode == 42:
        pytest.xfail(omission)
    result.check_returncode()


@pytest.fixture(scope="module")
def attempt(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("attempt")
    invoke("PRODUCER_PYTHON", "producer.py", "write", tmp_path / "attempt")
    source = tmp_path / "attempt.qvf"
    assert validate_qvf(source)["ok"]
    target = tmp_path / "repacked.qvf"
    repack(source, target)
    with Reader(target) as reader:
        manifest = reader.raw_manifest
        run = next(s for s in manifest["sections"] if s["kind"] == "run.record")
        assert run["exit_status"] == 1 and run["run_status"] == "failed"
        assert reader.json(run["job_ref"], "spec")["solvation"]["solvent"] == "water"
        assert "scf_converged" not in manifest["provenance"]
    return target


def test_attempt(attempt):
    invoke("VIEWER_PYTHON", "consumer.py", "attempt", attempt)


def test_rerun(attempt):
    invoke("PRODUCER_PYTHON", "producer.py", "inspect", attempt,
           omission="vibe-qc #2957: typed water request lost in runner arguments")


def test_retained(tmp_path):
    path, _ = write_retained_steps(tmp_path)
    invoke("VIEWER_PYTHON", "consumer.py", "retained", path)


def test_missing_frame(tmp_path):
    path = tmp_path / "sparse.qvf"
    with Writer(path, "example", "1", "md") as writer:
        writer.set_provenance(resolved_settings={"integration_dt_fs": .5, "save_stride": 5})
        writer.add_trajectory({"kind": "md", "symbols": ["He"]},
                              np.arange(9.).reshape(3, 1, 3), times=[0., 2.5, 7.5],
                              energies=[-1., -.8, -.9], gradient=np.arange(-4., 5.).reshape(3, 1, 3) / 100)
    assert validate_qvf(path)["ok"]
    invoke("VIEWER_PYTHON", "consumer.py", "sparse", path,
           omission="Viewer #543: binary energy series absent from plot")


def test_meshes():
    invoke("VIEWER_PYTHON", "consumer.py", "meshes", Path(os.environ["BOOK_ROOT"]))


def test_shifted_mesh(tmp_path):
    """Use synthetic orbitals in a KUHF container, without running an SCF."""
    from pyscf.pbc import gto, scf
    from qvf.adapters.pyscf import add_bloch_wavefunction, add_structure

    cell = gto.M(atom="H 0 0 0; H 1.6 0 0", a=np.diag([4., 8., 8.]), unit="Bohr",
                 basis={"H": [[0, [.6, 1.]]]}, precision=1e-12, verbose=0)
    kpts = cell.get_abs_kpts(np.array([[.25, 0., 0.], [-.25, 0., 0.]]))
    mf = scf.KUHF(cell, kpts=kpts)
    values, vectors = np.linalg.eigh(cell.pbc_intor("int1e_ovlp", hermi=1, kpts=kpts))
    coeff = vectors / np.sqrt(values[:, None, :])
    mf.mo_coeff = np.stack([coeff, 1j * coeff[:, :, ::-1]])
    mf.mo_energy = np.array([[[-.5, .2], [-.5, .2]], [[-.4, .3], [-.4, .3]]])
    mf.mo_occ = np.broadcast_to([1., 0.], (2, 2, 2))
    path = tmp_path / "shifted.qvf"
    with Writer(path, "example", "1", "synthetic orbitals") as w:
        add_structure(w, cell)
        add_bloch_wavefunction(w, mf)
    assert validate_qvf(path)["ok"]
    # Independent AO evaluation along the first cell vector, including both
    # endpoints. Viewer uses the two-cell Born-von Karman normalization.
    points = np.zeros((5, 3))
    points[:, 0] = np.arange(5.)
    ao = cell.pbc_eval_gto("GTOval_sph", points, kpts=kpts)
    fields = np.einsum("kxa,skam->ksmx", ao, mf.mo_coeff) / np.sqrt(2)
    np.save(path.with_suffix(".npy"), fields)
    invoke("VIEWER_PYTHON", "consumer.py", "shifted", path)


def test_producer_evidence(tmp_path):
    invoke("PRODUCER_PYTHON", "producer.py", "evidence", tmp_path / "lih")
    path = tmp_path / "lih.qvf"
    assert validate_qvf(path)["ok"]
    with Reader(path) as reader:
        basis = reader.json("wf", "basis")
        assert basis["ecp"] == [{"center": 0, "n_core_electrons": 2}]
        assert basis["n_electrons"] == reader.raw_manifest["provenance"]["n_electrons"] == 2
        assert reader.json("scf_hist0", "iterations") == {"iterations": [
            {"iter": 1, "energy_eh": -1., "x_vibeqc_grad_max": .03},
            {"iter": 2, "energy_eh": -1.1, "delta_e": -.1, "x_vibeqc_fock_mixing": 0.}]}
    invoke("VIEWER_PYTHON", "consumer.py", "evidence", path)


def test_chain_viewer(tmp_path):
    from test_periodic import write_chain

    invoke("VIEWER_PYTHON", "consumer.py", "chain", write_chain(tmp_path / "chain.qvf"))


def test_companion_link(tmp_path):
    """Send only orbital and density data to the producer's link checker."""
    directory = Path(os.environ["BOOK_ROOT"]) / "calculations/Volume-III/Chapter-15"
    for index, suffix in enumerate(("", "-relaxed")):
        path = directory / ("N2-Fe111" + suffix) / "fehb.qvf"
        with Reader(path) as reader:
            wf = reader.json("wf", "mo_metadata")
            assert "k_point" not in wf
            sid = "wf_bloch_kpoints"
            assert reader.json("wf", "basis") == reader.json(sid, "basis")
            blocks = reader.json(sid, "mo_metadata")["blocks"]
            # Reverse the storage order to catch an assumed first Gamma block.
            arrays = {"points": [block["k_point"] for block in reversed(blocks)]}
            for spin in ("alpha", "beta"):
                arrays[spin] = wf[spin]["occupations"]
                key = "mo_coefficients_" + spin
                arrays[key] = reader.tensor("wf", key).numpy()
                key = "density_" + spin
                arrays[key] = np.stack([reader.tensor(sid, b[key]).numpy() for b in reversed(blocks)])
            np.savez(tmp_path / f"{index}.npz", **arrays)
    invoke("PRODUCER_PYTHON", "producer.py", "companion", tmp_path)


def test_periodic_request(tmp_path):
    """Use unequal axes to detect a permuted request before any SCF work."""
    from qvf.jobs import prepare_job

    source = tmp_path / "cell.qvf"
    target = tmp_path / "request.qvf"
    with Writer(source, "example", "1", "geometry") as writer:
        writer.add_structure([{"symbol": "Si", "position": [0., 0., 0.]}],
                             lattice_vectors=np.diag([5., 6., 7.]).tolist(), pbc=[True] * 3)
    prepare_job(source, target, job_type="periodic", task="single_point", method="rks",
                basis="sto-3g", functional="pbe", kpoints=[2, 3, 4])
    invoke("PRODUCER_PYTHON", "producer.py", "periodic", target)


def test_stability_viewer():
    invoke("VIEWER_PYTHON", "consumer.py", "stability", Path(os.environ["BOOK_ROOT"]))
