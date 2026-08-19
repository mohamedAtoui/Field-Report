"""Python usage extraction.

Turns source into normalised UsageRecords. The hard part is not finding
``client.users.get(...)`` - it is proving that ``client`` came from the SDK.
That is done with a two-pass symbol table:

  pass 1 (index): imports, module-level SDK-typed names, class attributes
                  assigned in __init__, and factory functions returning an SDK
                  object. Also produces this module's export table so another
                  module can resolve ``from myapp.clients import shared_client``.
  pass 2 (extract): walk the tree with a scope stack and a context stack,
                  resolving each receiver against the symbol table.

When a receiver cannot be resolved it is recorded as ``unknown`` with the raw
chain kept as a fingerprint. It is never guessed: matching ``*.users.get`` on an
unannotated parameter is exactly how a static tool ends up accusing code that
has nothing to do with the SDK.
"""
from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass, field

ADAPTER_VERSION = "py-1"
SCHEMA_VERSION = "1"

RETRY_HINTS = ("retry", "retries", "backoff", "tenacity", "reraise", "repeat")
CONCURRENT_HINTS = ("gather", "as_completed", "ThreadPoolExecutor", "ProcessPoolExecutor",
                    "create_task", "TaskGroup", "map_async", "spawn")


def _hash(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:20]


@dataclass
class Binding:
    """A name known to hold something from the SDK."""
    symbol: str                 # usage-style path, e.g. clerk.Clerk
    how: str                    # direct_import | alias_import | assignment | ...


@dataclass
class ModuleIndex:
    """Pass-1 result for one module."""
    aliases: dict = field(default_factory=dict)      # local name -> sdk path
    exports: dict = field(default_factory=dict)      # module-level name -> sdk path
    class_attrs: dict = field(default_factory=dict)  # (class, attr) -> sdk path
    factories: dict = field(default_factory=dict)    # function name -> sdk path
    imports_sdk: bool = False


class _Indexer(ast.NodeVisitor):
    def __init__(self, packages: list[str]):
        self.packages = packages
        self.idx = ModuleIndex()
        self._class: str | None = None
        self._func: str | None = None

    # -- imports ----------------------------------------------------------
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            root = alias.name.split(".")[0]
            if root in self.packages:
                self.idx.imports_sdk = True
                local = alias.asname or alias.name.split(".")[0]
                self.idx.aliases[local] = alias.name if alias.asname else root

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        mod = node.module or ""
        root = mod.split(".")[0]
        if root in self.packages:
            self.idx.imports_sdk = True
            for alias in node.names:
                local = alias.asname or alias.name
                self.idx.aliases[local] = f"{mod}.{alias.name}"

    # -- definitions ------------------------------------------------------
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        prev, self._class = self._class, node.name
        self.generic_visit(node)
        self._class = prev

    def _visit_func(self, node) -> None:
        prev, self._func = self._func, node.name
        # a function whose return annotation is an SDK type is a factory
        ann = _annotation_path(node.returns, self.idx.aliases)
        if ann:
            self.idx.factories[node.name] = ann
        self.generic_visit(node)
        self._func = prev

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    # -- assignments ------------------------------------------------------
    def visit_Assign(self, node: ast.Assign) -> None:
        sym = _resolve_expr(node.value, self.idx.aliases, self.idx.factories)
        if sym:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.idx.aliases[target.id] = sym
                    if self._class is None and self._func is None:
                        self.idx.exports[target.id] = sym
                elif (isinstance(target, ast.Attribute)
                      and isinstance(target.value, ast.Name)
                      and target.value.id == "self" and self._class):
                    self.idx.class_attrs[(self._class, target.attr)] = sym
        # `def make(): return Clerk()` -- factory detected by returned expression
        self.generic_visit(node)

    def visit_Return(self, node: ast.Return) -> None:
        if self._func:
            sym = _resolve_expr(node.value, self.idx.aliases, self.idx.factories)
            if sym:
                self.idx.factories[self._func] = sym
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        sym = _annotation_path(node.annotation, self.idx.aliases)
        if sym and isinstance(node.target, ast.Name):
            self.idx.aliases[node.target.id] = sym
            if self._class is None and self._func is None:
                self.idx.exports[node.target.id] = sym
        self.generic_visit(node)


def _attr_chain(node) -> list[str] | None:
    """Flatten a.b.c into ['a','b','c']; None if the base is not a plain name."""
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return list(reversed(parts))
    return None


def _annotation_path(node, aliases: dict) -> str | None:
    """Resolve `client: Clerk` / `Optional[Clerk]` to an SDK path."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            node = ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return None
    if isinstance(node, ast.Subscript):          # Optional[Clerk], list[Clerk]
        return _annotation_path(node.slice, aliases)
    if isinstance(node, ast.Tuple):
        for elt in node.elts:
            got = _annotation_path(elt, aliases)
            if got:
                return got
        return None
    chain = _attr_chain(node) if isinstance(node, (ast.Attribute, ast.Name)) else None
    if not chain:
        return None
    return _resolve_chain(chain, aliases)


def _is_constructor_path(path: str) -> bool:
    """A path whose last segment names a class, i.e. calling it builds an object."""
    last = path.split(".")[-1]
    return bool(last) and last[0].isupper()


def _resolve_chain(chain: list[str], aliases: dict) -> str | None:
    base = aliases.get(chain[0])
    if not base:
        return None
    return ".".join([base, *chain[1:]]) if len(chain) > 1 else base


def _resolve_expr(node, aliases: dict, factories: dict) -> str | None:
    """What SDK type does this expression produce, if any?"""
    if node is None:
        return None
    if isinstance(node, ast.Call):
        func = node.func
        chain = _attr_chain(func)
        if chain:
            if chain[0] in factories and len(chain) == 1:
                return factories[chain[0]]
            resolved = _resolve_chain(chain, aliases)
            # Only a constructor call yields something that is itself SDK surface.
            # A method call returns data: following attribute chains off it would
            # invent symbols that do not exist (Clerk.authenticate_request.payload.get).
            if resolved and _is_constructor_path(resolved):
                return resolved
        return None
    if isinstance(node, ast.Await):
        return _resolve_expr(node.value, aliases, factories)
    if isinstance(node, (ast.Name, ast.Attribute)):
        chain = _attr_chain(node)
        return _resolve_chain(chain, aliases) if chain else None
    return None


class Extractor(ast.NodeVisitor):
    """Pass 2: emit one record per SDK usage site."""

    def __init__(self, packages: list[str], index: ModuleIndex, *,
                 repo_id: str, file_path: str, path_class: str,
                 cross_module: dict | None = None, cell_index: int | None = None):
        self.packages = packages
        self.idx = index
        self.repo_id = repo_id
        self.file_path = file_path
        self.path_class = path_class
        self.cell_index = cell_index
        self.records: list[dict] = []
        self.scopes: list[dict] = [dict(index.aliases)]
        if cross_module:
            self.scopes[0].update(cross_module)
        self.ctx_stack: list[dict] = []
        self._class: str | None = None
        self._seen: set = set()

    # -- scope helpers ----------------------------------------------------
    def _lookup(self, name: str) -> str | None:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def _bind(self, name: str, symbol: str) -> None:
        self.scopes[-1][name] = symbol

    def _context(self) -> dict:
        """Abstract, language-neutral context features (rules read only these)."""
        enclosing = self.ctx_stack[-1] if self.ctx_stack else {}
        in_loop = any(c.get("loop") for c in self.ctx_stack)
        loop_depth = sum(1 for c in self.ctx_stack if c.get("loop"))
        in_try = any(c.get("try") for c in self.ctx_stack)
        catches = "no"
        for c in reversed(self.ctx_stack):
            if c.get("try"):
                catches = c.get("catches", "no")
                break
        decorators = []
        for c in self.ctx_stack:
            decorators.extend(c.get("decorators", []))
        retry_wrapped = any(
            any(h in d.lower() for h in RETRY_HINTS) for d in decorators
        ) or any(c.get("retry_call") for c in self.ctx_stack)
        return {
            "enclosing_kind": enclosing.get("kind", "module"),
            "enclosing_name": enclosing.get("name"),
            "is_async": any(c.get("kind") == "async_function" for c in self.ctx_stack),
            "in_loop": in_loop,
            "loop_depth": loop_depth,
            "in_try": in_try,
            "except_catches_sdk": catches,
            "retry_wrapped": retry_wrapped,
            "error_handled": "sdk" if catches == "yes" else ("broad" if catches == "broad" else "none"),
            "in_concurrent_construct": any(c.get("concurrent") for c in self.ctx_stack),
            "class_name": self._class,
            "cell_index": self.cell_index,
        }

    # -- structure --------------------------------------------------------
    def visit_ClassDef(self, node):
        prev, self._class = self._class, node.name
        self.scopes.append({})
        self.generic_visit(node)
        self.scopes.pop()
        self._class = prev

    def _func(self, node, kind: str):
        decorators = []
        for d in node.decorator_list:
            chain = _attr_chain(d.func if isinstance(d, ast.Call) else d)
            if chain:
                decorators.append(".".join(chain))
        self.ctx_stack.append({"kind": kind, "name": node.name, "decorators": decorators})
        self.scopes.append({})
        # parameters annotated with an SDK type are resolvable receivers
        args = node.args
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            sym = _annotation_path(arg.annotation, self.scopes[0])
            if sym:
                self._bind(arg.arg, sym)
        self.generic_visit(node)
        self.scopes.pop()
        self.ctx_stack.pop()

    def visit_FunctionDef(self, node):
        self._func(node, "function")

    def visit_AsyncFunctionDef(self, node):
        self._func(node, "async_function")

    def _loop(self, node):
        self.ctx_stack.append({"kind": "loop", "loop": True})
        self.generic_visit(node)
        self.ctx_stack.pop()

    visit_For = _loop
    visit_AsyncFor = _loop
    visit_While = _loop

    def visit_Try(self, node):
        catches = "no"
        for handler in node.handlers:
            if handler.type is None:
                catches = "broad"
                continue
            names = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
            for n in names:
                chain = _attr_chain(n)
                resolved = _resolve_chain(chain, self.scopes[0]) if chain else None
                if resolved and self._is_sdk(resolved):
                    catches = "yes"
                elif catches == "no" and chain and chain[-1] in ("Exception", "BaseException"):
                    catches = "broad"
        self.ctx_stack.append({"kind": "try", "try": True, "catches": catches})
        self.generic_visit(node)
        self.ctx_stack.pop()

    def visit_With(self, node):
        for item in node.items:
            sym = _resolve_expr(item.context_expr, self.scopes[-1], self.idx.factories) \
                or _resolve_expr(item.context_expr, self.scopes[0], self.idx.factories)
            if sym and item.optional_vars and isinstance(item.optional_vars, ast.Name):
                self._bind(item.optional_vars.id, sym)
            if sym and self._is_sdk(sym):
                self._emit(node, sym, "context_manager", [], "assignment", "certain",
                           ".".join(_attr_chain(item.context_expr.func) or [])
                           if isinstance(item.context_expr, ast.Call) else "")
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    # -- bindings ---------------------------------------------------------
    def visit_Assign(self, node):
        sym = self._resolve(node.value)
        if sym:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self._bind(target.id, sym)
                elif (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                      and target.value.id == "self" and self._class):
                    self.idx.class_attrs[(self._class, target.attr)] = sym
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        sym = _annotation_path(node.annotation, self.scopes[0])
        if sym and isinstance(node.target, ast.Name):
            self._bind(node.target.id, sym)
        self.generic_visit(node)

    # -- the usage sites --------------------------------------------------
    def visit_Call(self, node):
        chain = _attr_chain(node.func)
        if chain:
            symbol, how, conf = self._resolve_receiver(chain)
            if symbol and self._is_sdk(symbol):
                kind = "constructor" if self._looks_constructor(symbol, chain) else (
                    "method" if len(chain) > 1 else "function")
                self._emit(node, symbol, kind, self._args(node), how, conf,
                           ".".join(chain))
            elif symbol is None and len(chain) > 1 and self._chain_is_suspicious(chain):
                # receiver could not be proven to be the SDK: record it honestly
                self._emit(node, None, "method", self._args(node), "unknown", "unknown",
                           ".".join(chain))
        # a call whose callee mentions retry marks its arguments as retry-wrapped
        if chain and any(h in ".".join(chain).lower() for h in RETRY_HINTS):
            self.ctx_stack.append({"kind": "call", "retry_call": True})
            self.generic_visit(node)
            self.ctx_stack.pop()
            return
        if chain and any(h in ".".join(chain) for h in CONCURRENT_HINTS):
            self.ctx_stack.append({"kind": "call", "concurrent": True})
            self.generic_visit(node)
            self.ctx_stack.pop()
            return
        self.generic_visit(node)

    def visit_Import(self, node):
        for alias in node.names:
            root = alias.name.split(".")[0]
            if root in self.packages:
                self._emit(node, alias.name, "import_only", [], "direct_import",
                           "certain", alias.name)
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        mod = node.module or ""
        if mod.split(".")[0] in self.packages:
            for alias in node.names:
                self._emit(node, f"{mod}.{alias.name}", "import_only", [],
                           "direct_import", "certain", f"{mod}.{alias.name}")
        self.generic_visit(node)

    # -- helpers ----------------------------------------------------------
    def _resolve(self, expr):
        return (_resolve_expr(expr, self.scopes[-1], self.idx.factories)
                or _resolve_expr(expr, self.scopes[0], self.idx.factories)
                or self._resolve_self_attr(expr))

    def _resolve_self_attr(self, expr):
        if isinstance(expr, ast.Call):
            expr = expr.func
        chain = _attr_chain(expr)
        if chain and chain[0] == "self" and self._class and len(chain) > 1:
            return self.idx.class_attrs.get((self._class, chain[1]))
        return None

    def _resolve_receiver(self, chain: list[str]) -> tuple[str | None, str, str]:
        """Resolve a call chain to an SDK symbol. Returns (symbol, how, confidence)."""
        # self.<attr>....
        if chain[0] == "self" and self._class and len(chain) > 1:
            base = self.idx.class_attrs.get((self._class, chain[1]))
            if base:
                return ".".join([base, *chain[2:]]), "class_attribute", "certain"
            return None, "unknown", "unknown"
        base = self._lookup(chain[0])
        if base:
            how = "direct_import" if base == chain[0] else "alias_import"
            if chain[0] not in self.idx.aliases:
                how = "assignment"
            return ".".join([base, *chain[1:]]), how, "certain"
        return None, "unknown", "unknown"

    def _is_sdk(self, symbol: str | None) -> bool:
        return bool(symbol) and symbol.split(".")[0] in self.packages

    def _looks_constructor(self, symbol: str, chain: list[str]) -> bool:
        last = symbol.split(".")[-1]
        return bool(last[:1].isupper()) and len(chain) <= 2

    def _chain_is_suspicious(self, chain: list[str]) -> bool:
        """Only record unknown-receiver calls that plausibly relate to the SDK.

        Matching on a bare method name is far too loose: ``get``, ``list`` and
        ``create`` are the most common method names in any codebase, so every
        ``response.get(...)`` would be logged as unresolved SDK usage and make the
        honesty numbers meaningless.

        Instead we require a distinctive resource+method pair the SDK actually
        exposes - ``users.get``, ``sessions.verify`` - which is specific enough to
        be worth reporting as "this might be SDK usage we could not resolve".
        """
        pairs = getattr(self, "sdk_call_pairs", None)
        if not pairs or len(chain) < 3:
            return False
        return ".".join(chain[-2:]) in pairs

    def _args(self, node: ast.Call) -> list[dict]:
        out = []
        for i, arg in enumerate(node.args):
            out.append({"position": i, **_value_of(arg)})
        for kw in node.keywords:
            out.append({"name": kw.arg, **_value_of(kw.value)})
        return out

    def _emit(self, node, symbol, kind, args, how, confidence, chain) -> None:
        line = getattr(node, "lineno", 0)
        key = (symbol, chain, line)
        if key in self._seen:
            return
        self._seen.add(key)
        ctx = self._context()
        self.records.append({
            "record_id": _hash(self.repo_id, self.file_path, line, chain, symbol),
            "repo_id": self.repo_id,
            "file_path": self.file_path,
            "language": "python",
            "adapter_version": ADAPTER_VERSION,
            "schema_version": SCHEMA_VERSION,
            "path_class": self.path_class,
            "symbol": symbol,
            "symbol_kind": kind,
            "receiver_chain": chain,
            "receiver_resolution": how,
            "resolution_confidence": confidence,
            "line": line,
            "end_line": getattr(node, "end_lineno", line),
            "args_json": json.dumps(args),
            "context_json": json.dumps(ctx),
            "language_detail_json": json.dumps(
                {"decorators": [d for c in self.ctx_stack for d in c.get("decorators", [])]}),
        })


def _value_of(node) -> dict:
    if isinstance(node, ast.Constant):
        return {"value_kind": "literal", "literal_value": node.value,
                "literal_type": type(node.value).__name__}
    if isinstance(node, ast.Name):
        return {"value_kind": "variable", "literal_value": None, "literal_type": None}
    if isinstance(node, ast.Call):
        return {"value_kind": "call", "literal_value": None, "literal_type": None}
    if isinstance(node, ast.JoinedStr):
        return {"value_kind": "fstring", "literal_value": None, "literal_type": None}
    if isinstance(node, (ast.List, ast.Dict, ast.Tuple, ast.Set)):
        return {"value_kind": "collection", "literal_value": None, "literal_type": None}
    if isinstance(node, ast.Attribute):
        return {"value_kind": "constant_ref", "literal_value": None, "literal_type": None}
    return {"value_kind": "unknown", "literal_value": None, "literal_type": None}


def index_module(source: str, packages: list[str]) -> ModuleIndex | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    indexer = _Indexer(packages)
    indexer.visit(tree)
    return indexer.idx


def extract(source: str, packages: list[str], *, repo_id: str, file_path: str,
            path_class: str, cross_module: dict | None = None,
            sdk_call_pairs: set | None = None,
            cell_index: int | None = None) -> tuple[list[dict], str | None]:
    """Extract usage records from one Python source file.

    Returns (records, parse_error). A file that does not import the SDK produces
    no records - that check is cheap and avoids walking the whole repo.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [], f"SyntaxError: {exc.msg} at line {exc.lineno}"
    except (ValueError, RecursionError) as exc:
        return [], f"{type(exc).__name__}: {exc}"

    indexer = _Indexer(packages)
    indexer.visit(tree)
    idx = indexer.idx
    if not idx.imports_sdk and not (cross_module and any(
            v.split(".")[0] in packages for v in cross_module.values())):
        return [], None

    ex = Extractor(packages, idx, repo_id=repo_id, file_path=file_path,
                   path_class=path_class, cross_module=cross_module,
                   cell_index=cell_index)
    ex.sdk_call_pairs = sdk_call_pairs or set()
    try:
        ex.visit(tree)
    except RecursionError:
        return ex.records, "RecursionError during walk"
    return ex.records, None
