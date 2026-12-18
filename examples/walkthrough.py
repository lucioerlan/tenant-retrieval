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
try:
    assert call(a, "PUT", path, body)["revision"] == 1
    assert call(a, "PUT", path, body)["revision"] == 1
    hit = call(a, "POST", "/v1/search", question)["sources"][0]
    assert hit["document"] == path.split("/")[-1]
    assert "Thursdays" in hit["text"] and "demo@" not in hit["text"]
    assert call(b, "POST", "/v1/search", question)["state"] == "abstain"
    print("Revision 1 cited in A and absent in B")
finally:
    result = call(a, "DELETE", path + "?expected_revision=1")
    assert result["revision"] == 2
assert call(a, "POST", "/v1/search", question)["state"] == "abstain"
