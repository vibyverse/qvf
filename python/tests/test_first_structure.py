"""Section order and viewer selection can name different structures (§4.1)."""
import pytest

from qvf import Writer, validate_qvf
from qvf.convert import export_aims, export_espresso_in, export_pdb, export_poscar, export_xyz


def make_archive(path, *, ref=None, auto_open=("links", "model", "start"), image=False, decomposition=False):
    atoms = [{"symbol": "H", "position": [i, 0, 0]} for i in range(2)]
    cell = [[5, 0, 0], [0, 5, 0], [0, 0, 5]]
    with Writer(path, "example", "1", "model") as writer:
        writer.add_structure(atoms[:1] if decomposition else atoms, section_id="start",
                             pbc=[True] * 3, lattice_vectors=cell)
        writer.add_structure(atoms, section_id="model",
                             pbc=[True, True, not image], lattice_vectors=cell)
        pair = {"i": 0, "j": 1}
        if image:
            pair["image"] = [0, 0, 1]
        writer.add_bonds([pair], section_id="links", structure_ref="model" if decomposition else ref)
        writer.set_viewer_defaults({"auto_open": list(auto_open)})
        writer.set_constraints(frozen_atoms=[0])
        writer.set_energies(-1.)
        if decomposition:
            writer.add_energy_decomposition({
                "scheme": "ziegler-rauk", "fragments": [{"label": "a", "atoms": [0]}, {"label": "b", "atoms": [1]}],
                "terms": [{"name": "interaction", "energy": -.1}]}, structure_ref=ref)
    return path


@pytest.mark.parametrize("ref,expected", [(None, "model"), ("start", "start")])
def test_connectivity(tmp_path, ref, expected):
    archive = make_archive(tmp_path / "input.qvf", ref=ref)
    for sid in ("start", "model"):
        path = tmp_path / (sid + ".pdb")
        export_pdb(archive, path, section=sid)
        assert any(line.startswith("CONECT") for line in path.read_text().splitlines()) == (sid == expected)


@pytest.mark.parametrize("export", [export_poscar, export_aims, export_espresso_in, export_xyz])
def test_first_structure_export(tmp_path, export):
    archive = make_archive(tmp_path / "input.qvf")
    for sid in ("start", "model"):
        report = export(archive, tmp_path / sid, section=sid)
        assert report["energy" if export is export_xyz else "frozen_atoms"] == (sid == "model")


def test_bond_image_uses_selected_axes(tmp_path):
    bad = make_archive(tmp_path / "bad.qvf", image=True)
    good = make_archive(tmp_path / "good.qvf", image=True, ref="start")
    assert validate_qvf(good)["ok"]
    assert [f["code"] for f in validate_qvf(bad)["findings"]] == ["E_MEMBER_MALFORMED"]


def test_fragment_indices_use_selected_structure(tmp_path):
    selected = make_archive(tmp_path / "selected.qvf", decomposition=True)
    assert validate_qvf(selected)["ok"], validate_qvf(selected)["errors"]
    for name, options in [("explicit", {"ref": "start"}), ("fallback", {"auto_open": ["links"]})]:
        path = make_archive(tmp_path / (name + ".qvf"), decomposition=True, **options)
        assert [(f["code"], f["where"]) for f in validate_qvf(path)["findings"]] == [
            ("E_MEMBER_MALFORMED", "/sections/3/members/decomposition")]
