"""Turn Python source into call-site records.

Pure: source text in, records out. No git, no database, no network. Both the
wild-code stage and the documentation stage call this same function, which is
what makes comparing them a diff rather than a judgement call.

**The precision rule.** To say `client.users.get()` belongs to the library, the
name `client` has to be traceable back to the library - an import, a constructor
call, a type annotation, a factory return. When it cannot be traced, the record
is emitted with `resolved="unknown"` and is never counted as usage. An
unannotated parameter is not evidence:

    def handler(client):        # could be anything
        client.users.get(...)   # -> unknown, not attributed

Getting this wrong is the fastest way to make every number downstream false, so
the default is always to refuse.

Two deliberate limits, both to keep this small:

  * Scope is the file, not the block. If one name is bound to two different
    things anywhere in a file, it becomes ambiguous and resolves to `unknown`
    rather than guessing which one a call meant.
  * Attribute chains are not followed off a *method* result. `resp.data.items()`
    is a dict method on returned data, not library surface; treating it as
    surface invents symbols that do not exist.
"""
from __future__ import annotations

import ast
import json

ADAPTER = "python-ast-1"

# A call whose final name starts with a capital is treated as a constructor, so
# its result carries library surface. A heuristic, but it is the convention
# every Python library in practice follows, and the alternative is importing the
# library to ask - which this tool never does.
def _is_constructor(symbol: str) -> bool:
    last = symbol.rsplit(".", 1)[-1]
    return bool(last) and last[0].isupper()


def _chain(node: ast.AST) -> tuple[str | None, list[str]]:
    """Flatten `a.b.c` into ("a", ["b", "c"]). Anything not a plain name at the
    root - a subscript, a call result - returns no root."""
    attrs: list[str] = []
    while isinstance(node, ast.Attribute):
        attrs.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return node.id, list(reversed(attrs))
    if isinstance(node, ast.Attribute):
        return None, []
    return None, []


def _self_key(node: ast.AST) -> str | None:
    """`self.client` is a binding target like any other."""
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "self"):
        return f"self.{node.attr}"
    return None


def _annotation_symbol(node: ast.AST, bindings: dict) -> str | None:
    """`c: Client` and `c: Optional[Client]` both point at Client."""
    if isinstance(node, ast.Name):
        return bindings.get(node.id)
    if isinstance(node, ast.Attribute):
        root, attrs = _chain(node)
        base = bindings.get(root) if root else None
        return ".".join([base, *attrs]) if base else None
    if isinstance(node, ast.Subscript):
        inner = node.slice
        if isinstance(inner, ast.Tuple):
            for element in inner.elts:
                found = _annotation_symbol(element, bindings)
                if found:
                    return found
            return None
        return _annotation_symbol(inner, bindings)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bindings.get(node.value)
    return None


class _Bindings(ast.NodeVisitor):
    """Pass one: which names in this file refer to the library."""

    def __init__(self, packages: list[str], relaxed: bool):
        self.packages = packages
        self.relaxed = relaxed
        self.map: dict[str, str] = {}
        self.ambiguous: set[str] = set()
        self.exported: set[str] = set()      # names imported directly from the library
        self.non_library: set[str] = set()   # names seen holding something else

    def bind(self, name: str | None, symbol: str | None) -> None:
        """Record what a name means, or that it means too many things.

        A name assigned the library in one place and something else in another
        is ambiguous, and ambiguous resolves to unknown. Silently keeping the
        library meaning would attribute the *other* thing's calls to the
        library, which is the exact false positive this tool cannot afford.
        """
        if not name:
            return
        if symbol is None:
            if name in self.map:
                self.ambiguous.add(name)
            else:
                self.non_library.add(name)
            return
        if name in self.non_library or (name in self.map and self.map[name] != symbol):
            self.ambiguous.add(name)
            return
        self.map[name] = symbol

    def _owned(self, module: str | None) -> str | None:
        if not module:
            return None
        for package in self.packages:
            if module == package or module.startswith(package + "."):
                return module
        return None

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            owned = self._owned(alias.name)
            if owned:
                self.bind(alias.asname or alias.name.split(".")[0], owned)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        owned = self._owned(node.module)
        if not owned:
            return
        for alias in node.names:
            local = alias.asname or alias.name
            self.bind(local, f"{owned}.{alias.name}")
            self.exported.add(local)

    def visit_Assign(self, node: ast.Assign) -> None:
        # `client = None` up top, then `client = Library()` later, is a very
        # common initialiser pattern. None is not a competing meaning - it is
        # "nothing yet" - and treating it as one costs real, correct usage.
        # Anything else assigned to the name still makes it ambiguous.
        if isinstance(node.value, ast.Constant) and node.value.value is None:
            return
        symbol = self._value_symbol(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.bind(target.id, symbol)
            elif key := _self_key(target):
                self.bind(key, symbol)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        symbol = (self._value_symbol(node.value) if node.value else None) \
            or _annotation_symbol(node.annotation, self.map)
        if isinstance(node.target, ast.Name):
            self.bind(node.target.id, symbol)
        elif key := _self_key(node.target):
            self.bind(key, symbol)
        self.generic_visit(node)

    def visit_With(self, node) -> None:
        """`with Library() as client:` binds just like an assignment.

        Missed entirely at first, and it is not a rare shape - it is what
        generated SDKs put in every documentation example, so the whole
        documentation yardstick came out nearly empty. A context manager's
        __enter__ can in principle return something else, but for a client
        object it conventionally returns itself, which is the same class of
        assumption as treating a capitalised call as a constructor.
        """
        for item in node.items:
            symbol = self._value_symbol(item.context_expr)
            target = item.optional_vars
            if isinstance(target, ast.Name):
                self.bind(target.id, symbol)
            elif key := _self_key(target):
                self.bind(key, symbol)
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    def _visit_function(self, node) -> None:
        args = node.args
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            # Only an annotated parameter is evidence. This is the precision case.
            self.bind(arg.arg, _annotation_symbol(arg.annotation, self.map))
        # A function returning a library object is a factory, so names assigned
        # from calling it carry the library through.
        for child in ast.walk(node):
            if isinstance(child, ast.Return) and child.value is not None:
                symbol = self._value_symbol(child.value)
                if symbol:
                    self.bind(node.name, symbol)
                    break
        self.generic_visit(node)

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def _value_symbol(self, node: ast.AST | None) -> str | None:
        """What library thing, if any, does this expression produce?"""
        if node is None:
            return None
        if isinstance(node, ast.Await):
            node = node.value
        if isinstance(node, ast.Call):
            root, attrs = _chain(node.func)
            if root is None:
                return None
            base = self.map.get(root)
            if base is None:
                # In documentation, a bare `Client(...)` naming something the
                # library exports is the library - see `relaxed` below.
                if self.relaxed and root and root[0].isupper():
                    return f"{self.packages[0]}.{root}"
                return None
            symbol = ".".join([base, *attrs])
            # Only a constructor's result carries library surface. A method
            # returns data, and following attributes off it invents symbols.
            return symbol if _is_constructor(symbol) else None
        if isinstance(node, (ast.Name, ast.Attribute)):
            root, attrs = _chain(node)
            if not root:
                return None
            base, attrs = _lookup(self.map, root, attrs)
            return ".".join([base, *attrs]) if base else None
        return None


def _lookup(bindings: dict, root: str, attrs: list[str]) -> tuple[str | None, list[str]]:
    """Resolve the root of a chain, consuming one attribute for `self.x`.

    `self.client.users.get()` flattens to root "self" with attrs
    [client, users, get], but the binding was stored under "self.client" - so
    the first attribute has to be folded into the key before looking it up.
    """
    if root == "self" and attrs:
        found = bindings.get(f"self.{attrs[0]}")
        if found:
            return found, attrs[1:]
    return bindings.get(root), attrs


class _Calls(ast.NodeVisitor):
    """Pass two: every call, resolved against the bindings."""

    def __init__(self, bindings: _Bindings):
        self.b = bindings
        self.records: list[dict] = []
        self.loop_depth = 0
        self.try_depth = 0
        self.async_depth = 0
        self.retry_decorated = False

    # -- context that changes how a call behaves --------------------------
    def visit_For(self, node):
        self.loop_depth += 1
        self.generic_visit(node)
        self.loop_depth -= 1

    visit_AsyncFor = visit_For

    def visit_While(self, node):
        self.loop_depth += 1
        self.generic_visit(node)
        self.loop_depth -= 1

    def visit_Try(self, node):
        self.try_depth += 1
        self.generic_visit(node)
        self.try_depth -= 1

    def _function(self, node, is_async: bool):
        was = self.retry_decorated
        if any("retry" in ast.unparse(d).lower() for d in node.decorator_list):
            self.retry_decorated = True
        if is_async:
            self.async_depth += 1
        self.generic_visit(node)
        if is_async:
            self.async_depth -= 1
        self.retry_decorated = was

    def visit_FunctionDef(self, node):
        self._function(node, False)

    def visit_AsyncFunctionDef(self, node):
        self._function(node, True)

    # -- the calls themselves ---------------------------------------------
    def visit_Call(self, node: ast.Call):
        root, attrs = _chain(node.func)
        if root is not None:
            self._record(node, root, attrs)
        self.generic_visit(node)

    def _record(self, node: ast.Call, root: str, attrs: list[str]) -> None:
        base, attrs = _lookup(self.b.map, root, attrs)
        ambiguous = root in self.b.ambiguous or (
            root == "self" and f"self.{attrs[0]}" in self.b.ambiguous if attrs else False)

        if base and not ambiguous:
            symbol, resolved = ".".join([base, *attrs]), "certain"
        elif self.b.relaxed and root and root[0].isupper() and not ambiguous:
            symbol = ".".join([f"{self.b.packages[0]}.{root}", *attrs])
            resolved = "certain"
        elif ambiguous or self._looks_like_ours(root, attrs):
            symbol, resolved = None, "unknown"
        else:
            return                      # not about this library at all

        args = []
        for i, arg in enumerate(node.args):
            args.append({"position": i, **_value(arg)})
        for kw in node.keywords:
            args.append({"name": kw.arg or "**kwargs", **_value(kw.value)})

        self.records.append({
            "symbol": symbol,
            "kind": "constructor" if symbol and _is_constructor(symbol) else "method",
            "resolved": resolved,
            "how": "binding" if base else ("assumed" if resolved == "certain" else "unknown"),
            "line": node.lineno,
            "args": json.dumps(args),
            "shape": json.dumps({
                "is_async": self.async_depth > 0,
                "in_loop": self.loop_depth > 0,
                "in_try": self.try_depth > 0,
                "retry": self.retry_decorated,
            }),
        })

    def _looks_like_ours(self, root: str, attrs: list[str]) -> bool:
        """Worth recording as `unknown` rather than ignoring: the receiver might
        be the library but cannot be proven. Counting these is how the report
        stays honest about what it could not resolve."""
        return bool(attrs) and (root in self.b.ambiguous
                                or f"self.{attrs[0]}" in self.b.ambiguous)


def _value(node: ast.AST) -> dict:
    """Literal values are recorded; everything else is recorded as a kind only.
    Comparing values across repositories would mostly compare API keys."""
    if isinstance(node, ast.Constant):
        return {"value": node.value if not isinstance(node.value, bytes) else "<bytes>",
                "kind": type(node.value).__name__}
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return {"kind": "collection"}
    if isinstance(node, ast.Dict):
        return {"kind": "dict"}
    if isinstance(node, ast.Call):
        return {"kind": "call"}
    if isinstance(node, ast.JoinedStr):
        return {"kind": "fstring"}
    return {"kind": "expression"}


def extract(source: str, packages: list[str], *, relaxed: bool = False):
    """Records for one file.

    `relaxed` loosens the evidence standard for documentation snippets, which
    routinely omit their imports: there, a bare `Client(...)` matching a name the
    library exports is taken to be the library. That is sound because the
    snippet's subject is known, and it is unsound for arbitrary repository code -
    hence the flag rather than always-on behaviour.

    Returns (records, error). A syntax error yields ([], message) rather than
    raising: unparseable files are counted, never silently dropped.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        return [], f"{type(exc).__name__}: {exc}"

    bindings = _Bindings(packages, relaxed)
    bindings.visit(tree)
    # Two passes: every binding in the file is known before any call is judged,
    # so a client created at the bottom still resolves a call at the top.
    calls = _Calls(bindings)
    calls.visit(tree)
    return calls.records, None
