"""Rebuild the saved historical example report without network access."""

import argparse
import gzip
import json
import tempfile
from pathlib import Path

from usage.core.store import Store
from usage.steps.report import build


def generate(destination):
    snapshot = Path(__file__).with_name("clerk-snapshot.json.gz")
    data = json.loads(gzip.decompress(snapshot.read_bytes()))
    with tempfile.TemporaryDirectory() as directory:
        store = Store(Path(directory) / "sample.db")
        for table in ("repos", "usage", "problems"):
            for row in data[table]:
                columns = ",".join(row)
                slots = ",".join("?" for _ in row)
                store.execute(
                    f"INSERT INTO {table} ({columns}) VALUES ({slots})", tuple(row.values())
                )
        build(store, data["package"], destination, generated_at="historical scan replay")
        store.close()
    text = destination.read_text()
    destination.write_text(text.replace("# How", "> " + data["provenance"] + "\n\n# How", 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs/sample-report.md"))
    generate(parser.parse_args().out)
