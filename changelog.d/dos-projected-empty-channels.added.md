Accepted by the maintainer on 2026-12-10 (GOVERNANCE.md, record of 2026-12-09
on a `dos.projected` section without a channel, #42): the four validators
report a `dos.projected` section whose `channels` is an empty array, or whose
`projections` has a channel axis of length 0, as the new warning
`W_DOS_CHANNELS_EMPTY` (spec § 5.6, § 6, Appendix B). The archive stays
valid: the released text makes `channels` optional and sets no minimum, so
an error would reject archives that validate today. The negative corpus gains
three warning-only archives. No schema, registry or `qvf_version` change.
