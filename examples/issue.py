"""Test issuer for a disposable environment only. Prints a short-lived test token."""
import sys
import time
from pathlib import Path
from uuid import UUID

import jwt

now = int(time.time())
print(jwt.encode({
    "iat": now, "exp": now + 600, "iss": "urn:example:issuer",
    "aud": "tenant-retrieval", "sub": "walkthrough",
    "tenant": str(UUID(sys.argv[1])), "scope": "evidence:read evidence:write evidence:delete",
}, Path(".local/private.pem").read_bytes(), algorithm="RS256"))
