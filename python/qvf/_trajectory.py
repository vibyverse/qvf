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
    yield from _identity_errors(metadata, n_atoms)


def _identity_errors(metadata, n_atoms):
    """Compare identities in coordinate order. Leave malformed types to the schema."""
    from ._legacy_writer import _ELEMENT_SYMBOLS

    fields = ("symbols", "atomic_numbers", "atoms")
    if any(key in metadata and (not isinstance(metadata[key], (list, tuple))
                                or len(metadata[key]) != n_atoms) for key in fields):
        return
    symbols = metadata.get("symbols")
    numbers = metadata.get("atomic_numbers")
    atoms = metadata.get("atoms")
    if atoms is None and (symbols is None or numbers is None):
        return
    elements = {s: z for z, s in enumerate(_ELEMENT_SYMBOLS) if z}
    for i in range(n_atoms):
        atom = atoms[i] if atoms is not None else {}
        if not isinstance(atom, dict):
            continue
        symbol = symbols[i] if symbols is not None else atom.get("symbol")
        number = numbers[i] if numbers is not None else atom.get("atomic_number")
        if not isinstance(symbol, str) or number is None:
            continue
        if (symbol != atom.get("symbol", symbol) or number != atom.get("atomic_number", number)
                or elements.get(symbol, number) != number):
            yield f"metadata atom {i} has conflicting symbols or atomic numbers"
            return
