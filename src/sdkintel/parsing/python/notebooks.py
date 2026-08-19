"""Jupyter notebooks, with stdlib json + ast only.

Notebooks matter: on SDK corpora they carry a large share of usage, and they are
peripheral by definition, so keeping them separable is the point.

Two wrinkles handled here:
  * ``%magic`` and ``!shell`` lines are not Python - they are blanked, keeping
    line counts intact so reported line numbers still point at the right place.
  * cells are parsed individually to drop broken ones, then the survivors are
    concatenated so a client created in cell 1 still resolves in cell 5.
"""
from __future__ import annotations

import ast
import json
import re

_MAGIC = re.compile(r"^\s*[%!]")


def _clean(source: str) -> str:
    return "\n".join("" if _MAGIC.match(line) else line for line in source.splitlines())


def notebook_to_python(text: str) -> tuple[str, dict[int, int], int]:
    """Return (python source, line->cell map, dropped cell count)."""
    try:
        nb = json.loads(text)
    except json.JSONDecodeError:
        return "", {}, 0
    out_lines: list[str] = []
    line_to_cell: dict[int, int] = {}
    dropped = 0
    for idx, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        src = cell.get("source", "")
        if isinstance(src, list):
            src = "".join(src)
        cleaned = _clean(src)
        try:
            ast.parse(cleaned)
        except SyntaxError:
            dropped += 1
            continue
        for line in cleaned.splitlines():
            out_lines.append(line)
            line_to_cell[len(out_lines)] = idx
        out_lines.append("")
        line_to_cell[len(out_lines)] = idx
    return "\n".join(out_lines), line_to_cell, dropped
