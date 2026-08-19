"""Repo-level pass: resolve SDK clients shared across modules.

The one binding idiom single-file analysis genuinely cannot see is the shared
singleton:

    # app/clients.py
    clerk = Clerk(bearer_auth=...)
    # app/routes.py
    from app.clients import clerk

Pass 1 already computes each module's export table, so this is just: index every
module, then let importers look up sibling modules by their dotted path.
"""
from __future__ import annotations

from .extractor import index_module


def module_name(path: str) -> str:
    name = path[:-3] if path.endswith(".py") else path
    name = name.replace("/", ".")
    for prefix in ("src.", "lib."):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name.removesuffix(".__init__")


def build_repo_index(files: dict[str, str], packages: list[str]) -> dict[str, dict]:
    """{module name -> {exported name -> sdk path}} for modules exporting SDK objects."""
    exports: dict[str, dict] = {}
    for path, source in files.items():
        idx = index_module(source, packages)
        if idx and idx.exports:
            exports[module_name(path)] = dict(idx.exports)
    return exports


def cross_module_bindings(source: str, repo_exports: dict[str, dict]) -> dict:
    """SDK-typed names this file imports from its own repo."""
    import ast

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            table = repo_exports.get(node.module)
            if not table:
                # tolerate src/ prefixes and relative-ish paths
                for mod, tbl in repo_exports.items():
                    if mod.endswith("." + node.module) or node.module.endswith("." + mod):
                        table = tbl
                        break
            if table:
                for alias in node.names:
                    if alias.name in table:
                        out[alias.asname or alias.name] = table[alias.name]
    return out
