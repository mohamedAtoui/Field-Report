"""The SDK's own API surface, per released version, extracted statically.

Two things depend on this:
  * surface coverage - which exported symbols are used, and which nobody touches
  * version conditioning - did this symbol exist / was it deprecated at version X

griffe reads the package without importing it, which matters: we never execute
SDK code, and versions with uninstallable dependencies still catalogue fine.

The important subtlety is path shape. griffe records definition sites
(``clerk_backend_api.users.Users.get``) while user code writes attribute chains
(``clerk_backend_api.Clerk.users.get``). Joining coverage on definition paths
would silently miss nearly every method call, so ``expand_usage_paths`` walks the
client's typed attributes and emits the usage-style paths as first-class symbols.
"""
from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_DEPTH = 3


@dataclass
class Release:
    version: str
    released_at: str | None
    yanked: bool
    wheel_url: str | None
    ordinal: int = 0


def list_releases(package: str, http) -> list[Release]:
    """All releases with dates, newest last. PyPI JSON API."""
    data = http.get_json(f"https://pypi.org/pypi/{package}/json")
    if not data:
        return []
    out = []
    for version, files in (data.get("releases") or {}).items():
        wheels = [f for f in files if f.get("filename", "").endswith(".whl")
                  and not f.get("yanked")]
        sdists = [f for f in files if f.get("packagetype") == "sdist"]
        chosen = wheels[0] if wheels else (sdists[0] if sdists else None)
        if not chosen:
            continue
        out.append(Release(
            version=version,
            released_at=chosen.get("upload_time_iso_8601"),
            yanked=bool(chosen.get("yanked")),
            wheel_url=chosen.get("url") if wheels else None,
        ))
    out.sort(key=lambda r: r.released_at or "")
    for i, rel in enumerate(out):
        rel.ordinal = i
    return out


def download_and_unpack(release: Release, package: str, cache: Path, http) -> Path | None:
    if not release.wheel_url:
        return None
    dest = cache / "wheels" / f"{package}-{release.version}.whl"
    if not http.download(release.wheel_url, dest):
        return None
    target = cache / "unpacked" / f"{package}-{release.version}"
    if target.exists():
        return target
    target.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(dest) as zf:
            zf.extractall(target)
    except zipfile.BadZipFile:
        return None
    return target


def import_names(unpacked: Path) -> list[str]:
    """Import names the distribution provides (not the PyPI project name)."""
    names = []
    for child in unpacked.iterdir():
        if child.is_dir() and not child.name.endswith((".dist-info", ".data")) \
                and (child / "__init__.py").exists():
            names.append(child.name)
        elif child.suffix == ".py" and child.stem != "setup":
            names.append(child.stem)
    return names


def load_surface(unpacked: Path, import_name: str):
    import griffe

    try:
        return griffe.load(import_name, search_paths=[str(unpacked)],
                           resolve_aliases=False, allow_inspection=False)
    except Exception:
        return None


def _is_public(name: str) -> bool:
    return not name.startswith("_")


TYPE_MODULE_HINTS = (".models.", ".types.", ".model.")


def _is_type_only(public_path: str, canonical_path: str) -> bool:
    """Generated request/response models, wherever they are re-exported from.

    Checking the public path alone misses them: SDKs commonly re-export every
    model at top level, which would inflate the coverage denominator with
    thousands of data classes nobody calls directly.
    """
    for path in (public_path, canonical_path or ""):
        if any(hint in path for hint in TYPE_MODULE_HINTS):
            return True
    return False


def _members(obj):
    try:
        return dict(obj.members)
    except Exception:
        return {}


def _annotation_target(annotation) -> str | None:
    """Class name referenced by an attribute annotation, e.g. users: "Users"."""
    if annotation is None:
        return None
    try:
        text = getattr(annotation, "canonical_path", None) or str(annotation)
    except Exception:
        text = str(annotation)
    text = text.strip().strip('"').strip("'")
    if not text or text in ("None", "Any"):
        return None
    return text.split("[")[0].strip()


def _alias_target(obj) -> str | None:
    """Where an alias points, WITHOUT resolving it.

    ``canonical_path`` triggers alias resolution, which for a generated SDK with
    thousands of cross-imported models is both slow and prone to raising on
    re-exports of dependency symbols. ``target_path`` is a plain stored string.
    """
    try:
        if getattr(obj, "is_alias", False):
            return getattr(obj, "target_path", None)
    except Exception:
        return None
    return None


def _belongs(obj, lexical_path: str, package_root: str) -> bool:
    """Is this the SDK's own surface, or a re-export from a dependency?"""
    target = _alias_target(obj)
    if target is not None:
        return target == package_root or target.startswith(package_root + ".")
    return lexical_path.startswith(package_root)


def _kind(obj) -> str:
    try:
        return getattr(getattr(obj, "kind", None), "value", "") or ""
    except Exception:
        return ""


def build_class_index(module, package_root: str) -> dict:
    """One pass over the package: class name (short and dotted) -> class object."""
    index: dict = {}
    stack, seen = [(module, package_root)], set()
    while stack:
        obj, path = stack.pop()
        # dedupe on what the object IS, not on the name we reached it by:
        # a generated SDK re-exports the same module under many names.
        key = _alias_target(obj) or path
        if key in seen:
            continue
        seen.add(key)
        for key, member in _members(obj).items():
            kind = _kind(member)
            if kind not in ("module", "class"):
                continue
            child = f"{path}.{key}"
            if not _belongs(member, child, package_root):
                continue
            if kind == "class":
                index.setdefault(key, member)
                index.setdefault(child, member)
                target = _alias_target(member)
                if target:
                    index.setdefault(target, member)
            stack.append((member, child))
    return index


def walk_symbols(module, package: str, unresolved: list | None = None) -> list[dict]:
    """Every public definition in the package: classes, methods, functions, attributes."""
    rows: list[dict] = []
    stack, seen = [(module, package)], set()
    while stack:
        obj, path = stack.pop()
        key = _alias_target(obj) or path
        if key in seen:
            continue
        seen.add(key)
        for name, member in _members(obj).items():
            kind = _kind(member)
            child_path = f"{path}.{name}"
            if not _belongs(member, child_path, package):
                if unresolved is not None and _alias_target(member):
                    unresolved.append(f"{child_path} -> {_alias_target(member)}")
                continue
            private = (not _is_public(name)) or any(
                not _is_public(part) for part in child_path.split("."))
            canonical = _alias_target(member) or child_path
            if kind == "module":
                stack.append((member, child_path))
            elif kind == "class":
                rows.append({"public_path": child_path, "canonical_path": canonical,
                             "kind": "class", "is_private": private,
                             "is_type_only": _is_type_only(child_path, canonical),
                             "params": None, "deprecated": _deprecated(member)})
                stack.append((member, child_path))
            elif kind in ("function", "method"):
                rows.append({"public_path": child_path, "canonical_path": canonical,
                             "kind": "function", "is_private": private,
                             "is_type_only": _is_type_only(child_path, canonical),
                             "params": _params(member),
                             "deprecated": _deprecated(member)})
            elif kind == "attribute":
                rows.append({"public_path": child_path, "canonical_path": canonical,
                             "kind": "attribute", "is_private": private,
                             "is_type_only": False, "params": None,
                             "deprecated": _deprecated(member)})
    return rows


def expand_usage_paths(module, package: str, class_index: dict) -> list[dict]:
    """Emit usage-style paths: clerk_backend_api.Clerk.users.get

    Walks typed attributes from each public entry-point class down to the methods
    a caller actually reaches. Without this, coverage joins miss every
    resource-tree method call - the dominant record type in generated SDKs,
    because griffe records where ``get`` is *defined* (users.Users.get), not the
    chain a user *writes* (Clerk.users.get).
    """
    rows: list[dict] = []
    entry_classes = [(name, member) for name, member in _members(module).items()
                     if _kind(member) == "class" and _is_public(name)
                     and _belongs(member, f"{package}.{name}", package)]

    def walk(cls, prefix: str, depth: int, seen_classes: frozenset):
        key = _alias_target(cls) or prefix
        if depth > MAX_DEPTH or key in seen_classes:
            return
        seen_classes = seen_classes | {key}
        for name, member in _members(cls).items():
            if not _is_public(name):
                continue
            kind = _kind(member)
            path = f"{prefix}.{name}"
            canonical = _alias_target(member) or path
            if kind in ("function", "method"):
                rows.append({"public_path": path, "canonical_path": canonical,
                             "kind": "function", "is_private": False,
                             "is_type_only": False, "params": _params(member),
                             "deprecated": _deprecated(member)})
            elif kind == "attribute":
                target = _annotation_target(getattr(member, "annotation", None))
                sub = None
                if target:
                    sub = class_index.get(target) or class_index.get(target.split(".")[-1])
                rows.append({"public_path": path, "canonical_path": canonical,
                             "kind": "resource" if sub is not None else "attribute",
                             "is_private": False, "is_type_only": False,
                             "params": None, "deprecated": _deprecated(member)})
                if sub is not None:
                    walk(sub, path, depth + 1, seen_classes)

    for name, cls in entry_classes:
        walk(cls, f"{package}.{name}", 1, frozenset())
    return rows


def _params(func) -> str | None:
    try:
        out = []
        for p in func.parameters:
            out.append({"name": p.name,
                        "default": None if p.default is None else str(p.default)[:80],
                        "required": p.default is None and p.name not in ("self", "cls")})
        return json.dumps(out)
    except Exception:
        return None


def _deprecated(obj) -> bool:
    """griffe captures decorators but does not interpret deprecation markers."""
    try:
        if getattr(obj, "deprecated", None):
            return True
        for dec in getattr(obj, "decorators", []) or []:
            path = (getattr(dec, "callable_path", "") or "").lower()
            if "deprecated" in path:
                return True
        doc = (getattr(getattr(obj, "docstring", None), "value", "") or "").lower()
        if "deprecated" in doc[:400]:
            return True
    except Exception:
        pass
    return False


def surface_of(unpacked: Path, import_name: str, package_label: str) -> tuple[list[dict], list[str]]:
    """All symbols for one version: definition paths + usage paths."""
    module = load_surface(unpacked, import_name)
    if module is None:
        return [], ["load_failed"]
    notes: list[str] = []
    class_index = build_class_index(module, package_label)
    unresolved: list[str] = []
    rows = walk_symbols(module, package_label, unresolved)
    if unresolved:
        notes.append(f"{len(unresolved)} external re-exports could not be resolved "
                     f"(e.g. {', '.join(sorted(unresolved)[:3])}) - not counted as SDK surface")
    usage = expand_usage_paths(module, package_label, class_index)
    by_path: dict[str, dict] = {}
    for row in [*rows, *usage]:
        by_path.setdefault(row["public_path"], row)
    src = (unpacked / import_name / "__init__.py")
    if src.exists() and "__getattr__" in src.read_text(errors="ignore"):
        notes.append("module __getattr__: some exports are resolved dynamically "
                     "and are invisible to static analysis")
    return list(by_path.values()), notes
