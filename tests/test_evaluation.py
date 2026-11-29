from pathlib import Path

from usage.evaluate import evaluate


def test_reference_evaluation_reports_known_inline_limit():
    fixtures = Path(__file__).parent / "fixtures/extraction"
    result = evaluate(fixtures)
    assert result["false_positive"] == 0
    assert result["false_negative"] >= 1
    assert result["precision"] == 1
    assert result["recall"] < 1
    assert result["label_origin"].startswith("Authored synthetic")
    assert next(row for row in result["cases"] if row["path"] == "inline.py")["missed"]
