"""The manual keeps the shared documentation style (scripts/docs_style/)."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "scripts/docs_style/check_docs_style.py"


@pytest.mark.skipif(not CHECK.is_file(), reason="needs the repository checkout")
def test_converted_pages_follow_the_style_guide():
    spec = importlib.util.spec_from_file_location("check_docs_style", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    settings = json.loads((ROOT / "scripts/docs_style.json").read_text(encoding="utf-8"))
    problems, checked = module.check(ROOT, settings)
    assert not problems, "\n".join(problems)
    assert checked
