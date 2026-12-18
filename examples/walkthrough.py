"""Uses only an already configured local API and two short-lived test identities."""
import json
import os
from urllib.request import Request, urlopen
from uuid import uuid4

a, b = os.environ["TOKEN_A"], os.environ["TOKEN_B"]
path = "/v1/documents/" + str(uuid4())


def call(token, method, route, data=None):
    request = Request("http://127.0.0.1:8080" + route, method=method,
                      headers={"Authorization": f"Bearer {token}",
                               "Content-Type": "application/json"},
                      data=json.dumps(data).encode() if data else None)
    with urlopen(request, timeout=6) as response:
        return json.load(response)


body = {"expected_revision": 0, "text": "Orchard dispatch on Thursdays. Contact demo@example.org"}
question = {"query": "Orchard dispatch"}
created = call(a, "PUT", path, body)
if created["revision"] != 1:
    raise RuntimeError("Expected initial revision 1")
try:
    if call(a, "PUT", path, body)["revision"] != 1:
        raise RuntimeError("A retry created a second revision")
    hit = call(a, "POST", "/v1/search", question)["sources"][0]
    if hit["document"] != path.split("/")[-1] or hit["revision"] != 1:
        raise RuntimeError("Unexpected citation")
    if "Thursdays" not in hit["text"] or "demo@" in hit["text"]:
        raise RuntimeError("Unexpected passage after minimization")
    if call(b, "POST", "/v1/search", question)["state"] != "abstain":
        raise RuntimeError("Expected abstention for tenant B")
    saved = {"citations": [{key: hit[key] for key in ("document", "revision", "passage")}]}
    resolved = call(a, "POST", "/v1/citations/resolve", saved)
    if resolved["state"] != "ready" or resolved["sources"][0]["text"] != hit["text"]:
        raise RuntimeError("Could not resolve fresh evidence")
    print("Revision 1 cited in A and absent in B")
finally:
    result = call(a, "DELETE", path + "?expected_revision=1")
    if result["revision"] != 2:
        raise RuntimeError("Expected tombstone revision 2")
if call(a, "POST", "/v1/search", question)["state"] != "abstain":
    raise RuntimeError("Expected abstention after deleting the document")
if call(a, "POST", "/v1/citations/resolve", saved) != {"state": "stale", "sources": []}:
    raise RuntimeError("Saved citation survived deletion")
