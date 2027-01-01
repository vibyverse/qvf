"""Optional LiH comparison. Run with the Viewer Python environment."""
from pathlib import Path
import sys

import numpy as np
from vibeviewer.qvf import QVFReader
from vibeviewer.renderers.bloch import BlochWavefunctionRenderer


def sample(path, section):
    with QVFReader(path) as reader:
        orbitals = reader.read_wavefunction_bloch(section)
        renderer = BlochWavefunctionRenderer(reader.get_section(section), reader)
        _, field, _ = renderer.evaluate(1, 0, 1, n_per_dim=12)
        return orbitals, field


if __name__ == "__main__":
    source = Path(sys.argv[1]) / "calculations/Volume-III/Chapter-03/Lithium-hydride/lih_rhf_k222.qvf"
    old, reference = sample(source, "wf_bloch_kpoints")
    new, projection = sample(Path(sys.argv[2]), "wf_bloch")
    for key in ("coefficients", "energies", "occupations", "kpoints", "weights"):
        np.testing.assert_array_equal(getattr(old, key), getattr(new, key))
    assert np.isfinite(reference).all() and np.max(np.abs(reference)) > .1
    np.testing.assert_allclose(reference, projection, atol=1e-10, rtol=0)
