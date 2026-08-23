"""The extractor is the foundation: if receiver resolution is wrong, every
number downstream is wrong. Half of these tests are about refusing to resolve.

Fixtures use a made-up library, because nothing in this package may know about
a real one.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from usage.core.extract import extract

PKGS = ["madeup_sdk"]


def syms(source, **kw):
    records, err = extract(source, PKGS, **kw)
    assert err is None, err
    return sorted(r["symbol"] for r in records if r["resolved"] == "certain")


# ---------------------------------------------------------------- resolution
def test_module_import_and_call():
    assert "madeup_sdk.Widget" in syms("""
import madeup_sdk
c = madeup_sdk.Widget(key="x")
""")


def test_aliased_module():
    assert "madeup_sdk.Widget.users.get" in syms("""
import madeup_sdk as sdk
c = sdk.Widget()
c.users.get(id=1)
""")


def test_from_import():
    assert "madeup_sdk.Widget.users.list" in syms("""
from madeup_sdk import Widget
c = Widget()
c.users.list()
""")


def test_assignment_chain():
    """A client passed through another name still resolves."""
    assert "madeup_sdk.Widget.sessions.verify" in syms("""
from madeup_sdk import Widget
first = Widget()
second = first
second.sessions.verify()
""")


def test_annotated_parameter():
    assert "madeup_sdk.Widget.users.get" in syms("""
from madeup_sdk import Widget
def handler(client: Widget):
    client.users.get()
""")


def test_optional_annotation():
    assert "madeup_sdk.Widget.users.get" in syms("""
from madeup_sdk import Widget
from typing import Optional
def handler(client: Optional[Widget]):
    client.users.get()
""")


def test_self_attribute_across_methods():
    assert "madeup_sdk.Widget.users.get" in syms("""
from madeup_sdk import Widget
class Service:
    def __init__(self):
        self.client = Widget()
    def run(self):
        self.client.users.get()
""")


def test_factory_return():
    assert "madeup_sdk.Widget.users.list" in syms("""
from madeup_sdk import Widget
def make():
    return Widget()
client = make()
client.users.list()
""")


def test_binding_below_the_call_still_resolves():
    """Two passes: bindings are all collected before any call is judged."""
    assert "madeup_sdk.Widget.users.get" in syms("""
from madeup_sdk import Widget
def go():
    client.users.get()
client = Widget()
""")


def test_context_manager_binding():
    """`with Library() as client:` is how generated SDKs write every example."""
    assert "madeup_sdk.Widget.users.get" in syms("""
from madeup_sdk import Widget
with Widget(api_key="x") as client:
    client.users.get(user_id="u_1")
""")


def test_async_context_manager_binding():
    assert "madeup_sdk.Widget.users.list" in syms("""
from madeup_sdk import Widget
async def go():
    async with Widget() as client:
        await client.users.list()
""")


# ---------------------------------------------------------------- refusals
def test_unannotated_parameter_is_never_attributed():
    """The precision case. An unannotated client could be anything."""
    assert syms("""
def handler(client):
    client.users.get()
""") == []


def test_unrelated_library_is_ignored():
    assert syms("""
import requests
requests.get("https://example.com")
""") == []


def test_method_results_are_not_library_surface():
    """`state.payload.get()` is a dict method on returned data. Following it
    invents symbols that do not exist and pollutes the never-used list."""
    found = syms("""
from madeup_sdk import Widget
client = Widget()
state = client.verify(request)
value = state.payload.get("sub")
""")
    assert "madeup_sdk.Widget.verify" in found
    assert not any(".payload." in s for s in found), found


def test_constructor_results_do_carry_surface():
    """The other side of the same rule."""
    assert "madeup_sdk.Widget.users.list" in syms("""
from madeup_sdk import Widget
client = Widget()
client.users.list()
""")


def test_a_name_meaning_two_things_resolves_to_neither():
    """File-level scope is a deliberate simplification, so a reused name must
    become ambiguous rather than pick a winner.

    The `Widget()` construction is still resolved - `Widget` itself is never
    ambiguous. It is `client` that has two meanings, so its calls are refused.
    """
    found = syms("""
from madeup_sdk import Widget
def one():
    client = Widget()
    client.users.get()
def two():
    client = SomethingElse()
    client.users.get()
""")
    assert not any("users.get" in s for s in found), found
    assert found == ["madeup_sdk.Widget"], "the constructor itself is unambiguous"


def test_a_none_placeholder_does_not_make_a_name_ambiguous():
    """`client = None` then `client = Widget()` is an initialiser, not two
    meanings. Found in real code, where it was costing correct results."""
    assert "madeup_sdk.Widget.sessions.verify" in syms("""
client = None
def setup():
    global client
    from madeup_sdk import Widget
    client = Widget()
def use():
    client.sessions.verify("token")
""")


def test_a_real_second_meaning_still_makes_it_ambiguous():
    """The narrowing above must not weaken the ambiguity rule itself."""
    found = syms("""
from madeup_sdk import Widget
client = Widget()
client = SomethingElse()
client.sessions.verify()
""")
    assert not any("sessions.verify" in s for s in found), found


# ---------------------------------------------------------------- doc snippets
def test_docs_snippets_resolve_without_imports():
    """README examples routinely omit their imports. Under `relaxed`, a bare
    Widget(...) is the library - sound because the snippet's subject is known."""
    assert "madeup_sdk.Widget.users.get" in syms("""
client = Widget(api_key="<your-key>")
client.users.get(user_id="usr_123")
""", relaxed=True)


def test_relaxed_is_off_for_repository_code():
    """The same snippet in a random repo proves nothing."""
    assert syms("""
client = Widget(api_key="x")
client.users.get(user_id="1")
""") == []


# ---------------------------------------------------------------- data captured
def test_arguments_are_captured_with_literal_values():
    records, err = extract("""
from madeup_sdk import Widget
c = Widget()
c.users.list(limit=100, order="desc", token=SOME_CONST)
""", PKGS)
    assert err is None
    call = [r for r in records if r["symbol"].endswith("users.list")][0]
    args = {a["name"]: a for a in json.loads(call["args"]) if a.get("name")}
    assert args["limit"]["value"] == 100
    assert args["order"]["value"] == "desc"
    assert args["token"]["kind"] == "expression", "non-literals record a kind, not a value"


def test_call_shape_is_captured():
    records, err = extract("""
from madeup_sdk import Widget
from tenacity import retry
client = Widget()

@retry
async def sync_all(ids):
    for i in ids:
        try:
            await client.users.get(id=i)
        except Exception:
            pass
""", PKGS)
    assert err is None
    call = [r for r in records if r["symbol"].endswith("users.get")][0]
    shape = json.loads(call["shape"])
    assert shape == {"is_async": True, "in_loop": True, "in_try": True, "retry": True}


def test_syntax_errors_are_reported_not_raised():
    records, err = extract("def broken(:\n  pass", PKGS)
    assert records == []
    assert "SyntaxError" in err
