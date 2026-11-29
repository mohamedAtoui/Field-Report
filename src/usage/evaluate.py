"""Evaluate call extraction against explicit (line, symbol) reference labels."""

import argparse
import hashlib
import json
from pathlib import Path

from .core.extract import ADAPTER, extract


def evaluate(fixtures: Path) -> dict:
    labels = json.loads((fixtures / "labels.json").read_text())
    counts = {
        "true_positive": 0,
        "false_positive": 0,
        "false_negative": 0,
        "unknown": 0,
        "parse_failures": 0,
    }
    rows = []
    for case in labels["cases"]:
        path = (fixtures / case["path"]).resolve()
        if not path.is_relative_to(fixtures.resolve()):
            raise ValueError("Fixture path escapes the label directory")
        source = path.read_bytes()
        records, error = extract(source.decode(), labels["packages"])
        expected = {tuple(item) for item in case["expected"]}
        predicted = {
            (record["line"], record["symbol"])
            for record in records
            if record["resolved"] == "certain"
        }
        counts["true_positive"] += len(expected & predicted)
        counts["false_positive"] += len(predicted - expected)
        counts["false_negative"] += len(expected - predicted)
        counts["unknown"] += sum(record["resolved"] == "unknown" for record in records)
        counts["parse_failures"] += error is not None
        rows.append(
            {
                "path": case["path"],
                "sha256": hashlib.sha256(source).hexdigest(),
                "missed": sorted(expected - predicted),
                "extra": sorted(predicted - expected),
                "parse_error": error,
            }
        )
    tp, fp, fn = (counts[name] for name in ("true_positive", "false_positive", "false_negative"))
    return {
        "adapter": ADAPTER,
        "label_origin": labels["label_origin"],
        "n_files": len(rows),
        **counts,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=Path("tests/fixtures/extraction"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    text = json.dumps(evaluate(args.fixtures), indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
