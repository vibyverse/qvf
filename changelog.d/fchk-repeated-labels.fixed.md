`qvf convert --from fchk` no longer refuses a Gaussian 16 formatted
checkpoint because a label occurs twice (#40). Gaussian 16 writes
`Force Field` once with the atom data and once with the ONIOM layer data;
the import stopped with `fchk field 'Force Field' is repeated`. The first
occurrence of a repeated label is now kept and the label is listed in the
new report entry `repeated_fields`. A label the import reads may repeat
only with the same type and values; with different content the file is
still refused and the error names the label. A checkpoint with effective
core potentials is refused as before, and the message now says ECPs and
names the cube route (`cubegen`, then `--from cube`). Tested on a checkpoint
with ECPs written for qvf from a PySCF calculation in the Gaussian 16 field
order (`python/tests/fixtures/gaussian/README.md`). No format, schema or
validator change.
