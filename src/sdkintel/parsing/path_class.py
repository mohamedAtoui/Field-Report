"""Where does a usage site sit: an executed path, or a peripheral one?

Findings from tests, examples and notebooks must always be reportable
separately - a missing timeout in an example is not the same defect as a
missing timeout in production code.
"""
from __future__ import annotations

import re

_TEST = re.compile(r"(^|/)(tests?|testing|spec|specs|__tests__)(/|$)|(^|/)(test_[^/]*|[^/]*_test)\.py$", re.I)
_EXAMPLE = re.compile(r"(^|/)(examples?|samples?|demos?|cookbook|tutorials?|quickstarts?|playground|sandbox)(/|$)", re.I)
_DOCS = re.compile(r"(^|/)(docs?|documentation|website|site)(/|$)", re.I)
# main.py / app.py are entry points of real applications: executed, not peripheral.
_SCRIPT = re.compile(r"(^|/)(scripts?|tooling|bin)(/|$)|(^|/)(manage|setup)\.py$", re.I)


def classify_path(path: str) -> str:
    if path.endswith(".ipynb"):
        return "notebook"
    if _TEST.search(path):
        return "test"
    if _EXAMPLE.search(path):
        return "example"
    if _DOCS.search(path):
        return "docs"
    if _SCRIPT.search(path):
        return "script"
    if path.endswith(".py"):
        return "executed"
    return "unknown"


def is_peripheral(path_class: str) -> bool:
    return path_class in ("test", "example", "notebook", "docs", "script")
