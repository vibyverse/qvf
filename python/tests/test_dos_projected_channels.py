"""A dos.projected section without a channel is a warning (spec § 5.6, issue #42).

``W_DOS_CHANNELS_EMPTY``: the section's ``channels`` is an empty array, or
the channel axis of ``projections`` has length 0. The archive stays valid.
"""
import struct

import pytest

from qvf.validate import run
from qvf.writer import Writer

CODE = 'W_DOS_CHANNELS_EMPTY'


def archive(path, shape, channels=None, kind='dos.projected', role='projections'):
    count = 1
    for extent in shape:
        count *= extent
    with Writer(path, 'test', '0', 'projected DOS') as writer:
        section = {'id': 'pdos', 'kind': kind}
        if channels is not None:
            section['channels'] = channels
        writer.add_section(section)
        writer.add_binary('pdos', 'energies', struct.pack('<3d', -1.0, 0.0, 1.0), 'float64', [3])
        writer.add_binary('pdos', role, struct.pack(f'<{count}d', *([0.5] * count)),
                          'float64', shape)
    return run(path)


@pytest.mark.parametrize('shape, channels, where', [
    ([2, 3], [], ['/sections/0/channels']),
    ([0, 3], None, ['/sections/0/members/projections']),
    ([2, 0, 3], None, ['/sections/0/members/projections']),
    ([0, 3], [], ['/sections/0/channels', '/sections/0/members/projections']),
])
def test_no_channel_is_a_warning_and_the_archive_stays_valid(tmp_path, shape, channels, where):
    report = archive(tmp_path/'a.qvf', shape, channels)
    assert report['ok'] is True
    found = [f for f in report['findings'] if f['code'] == CODE]
    assert [f['where'] for f in found] == where
    assert all(f['severity'] == 'warning' for f in found)
    assert [f for f in report['findings'] if f['code'] != CODE] == []


@pytest.mark.parametrize('shape, channels', [
    ([2, 3], None),                                 # channels is optional
    ([2, 3], [{'label': 'a'}, {'label': 'b'}]),
    ([1, 2, 3], [{'label': 'a'}, {'label': 'b'}]),
    ([0, 2, 3], None),                              # the spin axis is not the channel axis
])
def test_a_section_with_channels_has_no_finding(tmp_path, shape, channels):
    assert archive(tmp_path/'a.qvf', shape, channels)['findings'] == []


def test_the_rule_is_about_dos_projected_only(tmp_path):
    # dos.total has no channels; its rank-2 dos is [n_spin, n_points].
    assert archive(tmp_path/'a.qvf', [1, 3], kind='dos.total', role='dos')['findings'] == []
