import pytest

from usage.core.config import Config
from usage.core.store import Store
from usage.core.versions import pinned_version
from usage.steps.compare import gather


def test_exact_pins_are_not_version_ranges():
    assert pinned_version({"requirements.txt": "sample-sdk==1.2.3"}, "sample_sdk")[0] == "1.2.3"
    assert pinned_version({"requirements.txt": "sample-sdk>=1.2"}, "sample-sdk")[0] is None
    assert pinned_version({"requirements.txt": "sample-sdk==1.*"}, "sample-sdk")[0] is None
    assert (
        pinned_version({"requirements.txt": "sample-sdk==1.2\nsample-sdk==2.0"}, "sample-sdk")[0]
        is None
    )


def test_project_and_lock_pins():
    project = '[project]\ndependencies = ["sample-sdk==1.2.3"]'
    lock = '[[package]]\nname = "sample_sdk"\nversion = "1.2.3"'
    assert pinned_version({"pyproject.toml": project, "uv.lock": lock}, "sample-sdk")[0] == "1.2.3"


def test_versioned_docs_need_explicit_ref():
    with pytest.raises(ValueError, match="docs_ref"):
        Config(package="sample-sdk", package_version="1.0")
    with pytest.raises(ValueError):
        Config(package="sample-sdk", docs_ref="--bad")


def test_version_mismatches_and_unknown_versions_are_excluded(tmp_path):
    store = Store(tmp_path / "test.db")
    store.set_metadata("package_version", "1.0")
    for repo, version in [("a/b", "1.0"), ("a/c", "2.0"), ("a/d", None)]:
        store.execute("INSERT INTO dependencies VALUES (?,?,?)", (repo, version, "test"))
        store.execute(
            "INSERT INTO usage (source,repo,symbol,resolved) VALUES ('wild',?,'sample.Client','certain')",
            (repo,),
        )
    assert gather(store)["wild"]["sample.Client"]["repos"] == {"a/b"}
    store.close()


def test_documentation_offsets_use_source_lines():
    from usage.steps.canon import harvest

    class Documentation:
        def prefetch(self, paths):
            pass

        def read(self, path, ref="HEAD"):
            return "# Usage\n\n```python\n$ pip install example\nfrom sample_sdk import Client\nclient = Client()\n```\n"

    result = harvest(Documentation(), ["README.md"], ["sample_sdk"], ref="frozen")
    assert result["records"][0]["line"] == 6


def test_source_links_use_snapshot_and_escape_paths():
    from usage.steps.report import source_link

    link = source_link("owner/project", "a" * 40, "my file.py", 2)
    assert "/my%20file.py#L2" in link
    assert source_link("owner/project", None, "a.py", 2) is None


def test_canon_reads_pinned_revision_and_records_source_lines(tmp_path, monkeypatch):
    from usage.steps import canon

    class PinnedRepo:
        exists = True

        def __init__(self, name):
            pass

        def resolve(self, ref):
            assert ref == "v1.0"
            return "a" * 40

        def files(self, ref="HEAD"):
            assert ref == "a" * 40
            return ["README.md"]

        def prefetch(self, paths):
            pass

        def read(self, path, ref="HEAD"):
            assert ref == "a" * 40
            return "# Example\n\n```python\nfrom sample_sdk import Client\nclient = Client()\n```\n"

    monkeypatch.setattr(canon, "Repo", PinnedRepo)
    store = Store(tmp_path / "canon.db")
    config = Config(
        package="sample-sdk", source_repo="owner/library", package_version="1.0", docs_ref="v1.0"
    )
    canon.run(config, store, ["sample_sdk"])
    row = store.one("SELECT * FROM usage WHERE source='docs'")
    assert row["commit_sha"] == "a" * 40
    assert row["line"] == 5
    assert store.metadata("package_version") == "1.0"
    store.close()


def test_packaged_agent_markers_are_available():
    from usage.core.authors import Markers

    assert Markers().version != "none"


def test_argument_table_uses_the_same_version_filter(tmp_path):
    from usage.steps.report import _argument_table

    store = Store(tmp_path / "arguments.db")
    store.set_metadata("package_version", "1.0")
    for repo, version in [("a/b", "1.0"), ("a/c", "2.0")]:
        store.execute("INSERT INTO dependencies VALUES (?,?,?)", (repo, version, "test"))
        store.execute(
            "INSERT INTO usage (source,repo,symbol,resolved,args) VALUES ('wild',?,'sample.Client','certain',?)",
            (repo, '[{"name":"token"}]'),
        )
    table = _argument_table(store, "sample.Client")
    assert table[0]["wild_calls"] == 1
    assert table[0]["wild"] == 1
    store.close()
