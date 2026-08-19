"""The extractor is the foundation: if receiver resolution is wrong, every
number downstream is wrong. These cases are the ones that actually occur."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sdkintel.parsing.python.extractor import extract

PKGS = ["clerk_backend_api"]


def run(src, **kw):
    recs, err = extract(src, PKGS, repo_id="r", file_path="f.py",
                        path_class="executed", **kw)
    assert err is None, err
    return recs


def syms(recs, kind=None):
    return sorted(r["symbol"] for r in recs
                  if r["symbol"] and (kind is None or r["symbol_kind"] == kind))


def test_alias_import_and_constructor_chain():
    recs = run("""
import clerk_backend_api as sdk
client = sdk.Clerk(bearer_auth="x")
client.users.get(user_id="u_1")
""")
    assert "clerk_backend_api.Clerk" in syms(recs)
    assert "clerk_backend_api.Clerk.users.get" in syms(recs)


def test_from_import():
    recs = run("""
from clerk_backend_api import Clerk
c = Clerk()
c.users.list()
""")
    assert "clerk_backend_api.Clerk.users.list" in syms(recs)


def test_alias_chain_through_assignment():
    recs = run("""
from clerk_backend_api import Clerk
c = Clerk()
x = c
x.sessions.verify(token="t")
""")
    assert "clerk_backend_api.Clerk.sessions.verify" in syms(recs)


def test_parameter_annotation():
    recs = run("""
from clerk_backend_api import Clerk
def handler(client: Clerk):
    client.users.get(user_id="u")
""")
    assert "clerk_backend_api.Clerk.users.get" in syms(recs)


def test_self_attribute_across_methods():
    recs = run("""
from clerk_backend_api import Clerk
class Service:
    def __init__(self):
        self.client = Clerk(bearer_auth="k")
    def load(self, uid):
        return self.client.users.get(user_id=uid)
""")
    assert "clerk_backend_api.Clerk.users.get" in syms(recs)


def test_factory_function():
    recs = run("""
from clerk_backend_api import Clerk
def make():
    return Clerk()
c = make()
c.users.list()
""")
    assert "clerk_backend_api.Clerk.users.list" in syms(recs)


def test_cross_module_singleton():
    recs = run("""
from myapp.clients import shared
shared.users.get(user_id="u")
""", cross_module={"shared": "clerk_backend_api.Clerk"})
    assert "clerk_backend_api.Clerk.users.get" in syms(recs)


def test_unannotated_parameter_is_never_guessed():
    """The precision test: an unknown receiver must not be attributed to the SDK."""
    recs = run("""
from clerk_backend_api import Clerk
def handler(client):
    client.users.get(user_id="u")
""", sdk_call_pairs={"users.get"})
    resolved = [r for r in recs if r["symbol"] and r["symbol_kind"] == "method"]
    assert resolved == [], f"falsely attributed: {resolved}"
    unknown = [r for r in recs if r["receiver_resolution"] == "unknown"]
    assert unknown and unknown[0]["receiver_chain"] == "client.users.get"
    assert unknown[0]["resolution_confidence"] == "unknown"


def test_unrelated_code_produces_nothing():
    recs = run("""
import requests
data = requests.get("https://example.com").json()
items = []
items.append(data)
""")
    assert recs == []


def test_context_features():
    recs = run("""
import asyncio
from clerk_backend_api import Clerk
from tenacity import retry

client = Clerk()

@retry
async def sync_all(ids):
    for uid in ids:
        try:
            await client.users.get_async(user_id=uid)
        except Exception:
            pass
""")
    import json
    rec = [r for r in recs if r["symbol"] and r["symbol"].endswith("get_async")][0]
    ctx = json.loads(rec["context_json"])
    assert ctx["is_async"] and ctx["in_loop"] and ctx["loop_depth"] == 1
    assert ctx["in_try"] and ctx["retry_wrapped"]
    assert ctx["except_catches_sdk"] == "broad"
    assert ctx["error_handled"] == "broad"


def test_arguments_captured():
    import json
    recs = run("""
from clerk_backend_api import Clerk
c = Clerk()
c.users.list(limit=100, offset=0, order_by="-created_at")
""")
    rec = [r for r in recs if r["symbol"].endswith("users.list")][0]
    args = {a["name"]: a for a in json.loads(rec["args_json"]) if a.get("name")}
    assert args["limit"]["literal_value"] == 100
    assert args["order_by"]["literal_value"] == "-created_at"


def test_syntax_error_is_reported_not_swallowed():
    recs, err = extract("def broken(:\n  pass", PKGS, repo_id="r",
                        file_path="f.py", path_class="executed")
    assert recs == [] and "SyntaxError" in err


def test_method_results_are_not_treated_as_sdk_surface():
    """A method returns data, not SDK surface.

    Following attribute chains off a call result invents symbols that do not
    exist in the SDK - e.g. Clerk.authenticate_request.payload.get - and they
    then pollute coverage and 'never used' lists.
    """
    recs = run("""
from clerk_backend_api import Clerk
client = Clerk()
state = client.authenticate_request(request, options)
value = state.payload.get("sub")
""", sdk_call_pairs={"payload.get"})
    symbols = syms(recs)
    assert "clerk_backend_api.Clerk.authenticate_request" in symbols
    assert not any(".payload." in s for s in symbols), \
        f"invented symbol from a call result: {symbols}"


def test_constructor_results_still_resolve():
    """The flip side: a constructor call really does yield SDK surface."""
    recs = run("""
from clerk_backend_api import Clerk
client = Clerk()
client.users.list()
""")
    assert "clerk_backend_api.Clerk.users.list" in syms(recs)
