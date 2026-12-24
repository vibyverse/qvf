# Additional CP2K output layouts

The cp2k-out converter reads FIST coordinate blocks with element labels, including the optional _QM_
prefix and the unused effective-charge placeholder. Atom numbers must run consecutively from one.
Force-field labels whose element cannot be established are outside this mapping. Inspect the element
assignments before using a model with custom kind names.

For PWDFT/SIRIUS, the converter accepts the module's slash-separated header and reads the total
FORCE_EVAL energy. Gap and free-energy rows are separate observables and are skipped. The importer
keeps the existing rules for supported atomic units and coordinate units. The small synthetic
examples in python/tests/test_cp2k_layouts.py illustrate the layouts.

QM/MM population analyses and dipoles can describe only the quantum subsystem. The importer reports
these blocks as omitted. It preserves the native log and avoids assigning subsystem properties to
full-system atom indices.
