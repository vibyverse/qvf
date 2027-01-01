"""Cross-member checks shared by the reader and writer (spec §5.5)."""


def extent_errors(metadata, n_frames, n_atoms, *, binary_energies):
    """Leave dual energy arrays to the dedicated frame-by-frame check."""
    if "n_frames" in metadata and metadata["n_frames"] != n_frames:
        yield f"metadata.n_frames must match the {n_frames} frames of coords"
    for field in ("symbols", "atomic_numbers", "atoms"):
        values = metadata.get(field)
        if isinstance(values, (list, tuple)) and len(values) != n_atoms:
            yield f"metadata.{field} must match the {n_atoms} atoms of coords"
    energies = metadata.get("energies")
    if not binary_energies and isinstance(energies, (list, tuple)) and len(energies) != n_frames:
        yield f"metadata.energies must match the {n_frames} frames of coords"
