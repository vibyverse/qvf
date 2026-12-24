# Additional CP2K output layouts

The cp2k-out converter reads FIST coordinate blocks with element labels, including the optional _QM_
prefix and the unused effective-charge placeholder. Atom numbers must run consecutively from one.
The last column must give a positive mass within 2.1 u or 10% of the element's reference mass,
whichever tolerance is larger. This allows common isotope substitutions including deuterium and
rejects labels such as CA with a carbon mass. The reference is the [CIAAW abridged atomic
weight](https://ciaaw.org/abridged-atomic-weights.htm) or, where unavailable, a [long-lived
isotope's mass number](https://ciaaw.org/radioactive-elements.htm). This check cannot disambiguate
similar masses. Inspect custom kind assignments before using them.

For PWDFT/SIRIUS, the converter accepts the module's slash-separated header and reads the total
FORCE_EVAL energy. Gap and free-energy rows are separate observables and appear in `blocks_not_converted`. The importer
keeps the existing rules for supported atomic units and coordinate units. The small synthetic
examples in python/tests/test_cp2k_layouts.py illustrate the layouts.

QM/MM population analyses and dipoles can describe only the quantum subsystem. The importer reports
these blocks as omitted. It preserves the native log and avoids assigning subsystem properties to
full-system atom indices.
