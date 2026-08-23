"""The promise that makes this a tool rather than a one-off script:

    pointing it at a new library is configuration, never a code change.

Easy to claim and easy to break by accident - one convenient special case for
whichever library you happen to be testing against - so it is enforced here.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from usage.core.config import Config
from usage.core.extract import extract
from usage.core.store import Store

SRC = Path(__file__).parent.parent / "src" / "usage"

# Libraries the project has been pointed at. None of them may appear in the code.
FORBIDDEN = ["clerk", "openai", "anthropic", "stripe", "django", "requests"]


@pytest.mark.parametrize("name", FORBIDDEN)
def test_no_library_is_named_in_the_code(name):
    offenders = []
    for path in SRC.rglob("*.py"):
        for i, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(rf"\b{name}\b", line, re.I):
                offenders.append(f"{path.name}:{i}: {line.strip()}")
    assert not offenders, (
        f"'{name}' is named inside the engine - that belongs in a config:\n"
        + "\n".join(offenders))


def test_a_library_never_seen_before_needs_only_a_config():
    """A package the code has never heard of parses and resolves unchanged."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "unheard.json"
        path.write_text(json.dumps({"package": "totally-unheard-of-lib"}))
        cfg = Config.load(path)
        assert cfg.package == "totally-unheard-of-lib"

        records, err = extract("""
from totally_unheard_of_lib import Thing
t = Thing()
t.things.create(name="x")
""", ["totally_unheard_of_lib"])
        assert err is None
        symbols = [r["symbol"] for r in records if r["resolved"] == "certain"]
        assert "totally_unheard_of_lib.Thing.things.create" in symbols


def test_config_requires_a_package():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "empty.json"
        path.write_text("{}")
        with pytest.raises(SystemExit):
            Config.load(path)


def test_config_rejects_unknown_keys():
    """A typo in a config should say so, not be silently ignored."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "typo.json"
        path.write_text(json.dumps({"package": "x", "pakcage": "y"}))
        with pytest.raises(SystemExit, match="pakcage"):
            Config.load(path)


def test_problems_are_recorded_not_raised():
    """One repository failing must never end a run, and must never vanish."""
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "t.db")
        store.problem("fetch", "a/b", "clone_failed", "network unreachable")
        store.commit()
        rows = store.query("SELECT * FROM problems")
        assert len(rows) == 1
        assert rows[0]["subject"] == "a/b"
        store.close()
