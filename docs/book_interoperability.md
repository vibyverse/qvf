# Scientific interoperability checks

A valid archive can describe a failed calculation. Verify the observable
and its reference before using the result. The [worked examples](../conformance/book/README.md)
use synthetic inputs and public conformance vectors. Keep independent
replay data, derived values and reports in their source project.

## Retained steps and restarts

Under §5.5, match each coordinate frame with its own energy, gradient,
cell and time when present. Forces are the negative of the gradient.
Compare the stopping criterion only on free coordinates, using the
declared norm and units. A final gradient cannot fill missing frames.

Frame indices count stored samples. Use explicit times when present.
An integration step, save interval and retained sample time describe
different quantities. An optimizer may reject a step or restart from
an earlier geometry. Preserve this distinction in an external selection
until a portable representation is agreed. Bind the selection to the
archive digest and record stable atom identifiers, step numbers, restart
segments, constraints, acceptance and the reason for termination.

## Related calculations

Compare the requested job with effective settings separately. An absent
setting may leave a choice to the engine. A method name cannot establish
that two runs share a basis, spin state, solvent, cutoff, mesh or seed.

Before subtracting energies, verify each input digest, role, geometry,
atom map, units and energy convention. For counterpoise calculations
retain the basis centers of ghost atoms while excluding their nuclear
charges. Distinguish an included correction from a separate additive term.

Keep process exit, output completeness, SCF convergence, geometry
convergence and electronic stability separate. An unreported stability
channel stays unknown. Independent review determines suitability for a
specific purpose. A finite difference tests a local derivative at a stated
displacement. It cannot establish convergence with respect to a cutoff.

## Periodic exchange

Use the periodic axes of the declared cell. Check the sampling convention,
weights, spin ordering, energy zero and relative complex phase. A band
path does not define an integration mesh. A match between two densities
does not establish an absent orbital label. Keep inferred associations
separate from explicit producer declarations.

Synthetic examples exercise the implementation. Promotion of a provisional
kind still requires the production evidence described in the governance
process.
