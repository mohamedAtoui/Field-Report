"""Git plumbing, and one bug that was worth the whole parallel detour.

`grep_files` used to return an empty set for both "nothing matched" and "this
timed out". A repository that was merely slow therefore looked exactly like one
that does not use the library. The counts moved between runs - 111, then 117, on
the same corpus - and nothing in the output said why.

So: a failure must be distinguishable from an absence.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from usage.core.gitio import Repo


def _repo(tmp: str, files: dict[str, str]) -> Repo:
    path = Path(tmp) / "r.git"
    path.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=path, capture_output=True, check=True)
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    for name, body in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
    run("add", "-A")
    run("commit", "-qm", "one")
    repo = Repo("x/y")
    repo.path = path
    return repo


def test_a_match_is_found():
    with tempfile.TemporaryDirectory() as tmp:
        repo = _repo(tmp, {"app.py": "import madeup_sdk\n"})
        files, error = repo.grep_files(r"^[[:space:]]*import[[:space:]]+madeup_sdk")
        assert files == {"app.py"}
        assert error == ""


def test_no_match_is_not_an_error():
    """git grep exits non-zero when nothing matched. That is an absence, not a
    failure, and reporting it as one would bury the real failures in noise."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = _repo(tmp, {"app.py": "import something_else\n"})
        files, error = repo.grep_files(r"^import[[:space:]]+madeup_sdk")
        assert files == set()
        assert error == "", "an absence of matches must not be reported as an error"


def test_only_source_files_are_searched():
    """An import line inside a README is documentation, not usage. Counting it
    marked a repository as using a library it never imports, and then handed the
    markdown to a Python parser."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = _repo(tmp, {
            "docs/guide.md": "```python\nimport madeup_sdk\n```\n",
            "app.py": "print('nothing here')\n",
        })
        files, error = repo.grep_files(r"^[[:space:]]*import[[:space:]]+madeup_sdk")
        assert files == set(), f"markdown must not count as usage: {files}"
        assert error == ""


def test_a_failure_is_reported_rather_than_looking_empty():
    """The regression guard. A broken search must never be indistinguishable
    from a repository that simply does not use the library."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = _repo(tmp, {"app.py": "import madeup_sdk\n"})
        files, error = repo.grep_files("[unterminated", ref="HEAD")
        assert files == set()
        assert error, "a failed search must report why, not return silence"
