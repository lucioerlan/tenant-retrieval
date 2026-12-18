# Tenant Retrieval

A search API for retrieval-augmented generation. Two teams can use the same document ID, replace their own content and receive different evidence for the same question. A caller gets revisioned citations or an explicit abstention. Generation stays downstream.

[Ranking and isolation](docs/design.md) · [Deployment and incidents](docs/operations.md) · [Helm chart](chart) · [Alert rules](deploy/alerts.yml)

```mermaid
flowchart LR
  A[Application] -->|Signed tenant and scopes| API[Retrieval API]
  API -->|Normalize and minimize| W[Revision check]
  W -->|One transaction| DB[(PostgreSQL and pgvector)]
  API -->|Tenant-scoped query| DB
  DB --> L[Full-text ranking]
  DB --> V[Trigram cosine ranking]
  L --> R[Reciprocal rank fusion]
  V --> R
  R --> E[Evidence check]
  E -->|Citations or abstention| A
  P[Prometheus] -->|Port 9090| API
```

## Can we still show the answer?

At 09:00 an application saves two sources for a draft. At 09:02 an editor corrects the dispatch day in one document. At 09:05 a queue delivers the draft. Before displaying it, send the saved coordinates to `POST /v1/citations/resolve` with the same tenant identity.

```json
{
  "citations": [
    {"document":"9c225509-f5d8-4656-95a3-360c09cea505","revision":4,"passage":1},
    {"document":"fc15b335-6b21-4cc5-b71e-0bfca8fe0643","revision":2,"passage":0}
  ]
}
```

If one reference has changed, the API returns `{"state":"stale","sources":[]}`. Discard the draft and search again. A `ready` response includes every passage in input order, with text read from storage. The check covers the instant of the lookup. It cannot protect an answer cached after that check.

[Resolution contract](docs/specs/citation-resolution.md) · [Snapshot lookup](retrieval/citations.py)

## Rehearse a stale retry

Use a fresh PostgreSQL 16+ database with pgvector available. The [migration](migrations/001_initial.sql) creates a cluster role and changes the public schema grants. Use a dedicated development cluster. Supply two connection strings via your secret manager. The owner needs permission to install the extension and create roles. Provision a separate unprivileged login named `evidence_app` before granting it membership.

```sh
psql "$OWNER_DSN" -v ON_ERROR_STOP=1 -f migrations/001_initial.sql
psql "$OWNER_DSN" -c 'GRANT retrieval_runtime TO evidence_app'
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
umask 077
mkdir .local
printf '%s' "$APP_DSN" > .local/database.dsn
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out .local/private.pem
openssl pkey -in .local/private.pem -pubout -out .local/public.pem
export VERIFY_KEY_FILE=.local/public.pem DATABASE_DSN_FILE=.local/database.dsn
export JWT_ISSUER=urn:example:issuer JWT_AUDIENCE=tenant-retrieval
uvicorn retrieval.api:app --host 127.0.0.1 --port 8080 --no-access-log
```

The metrics process listens on port 9090 on all interfaces. Use a private environment. In a second shell, issue two disposable identities and run the [walkthrough](examples/walkthrough.py).

```sh
. .venv/bin/activate
export TOKEN_A="$(python examples/issue.py 00aeff25-6dac-4919-9273-7679f3d414d0)"
export TOKEN_B="$(python examples/issue.py 5fcbc6be-6b92-49ad-ab8d-630a32751564)"
python examples/walkthrough.py
unset TOKEN_A TOKEN_B
```

| Operation | Expected result |
| --- | --- |
| Write a dispatch note twice with expected revision 0 | Both responses cite revision 1 |
| Search as the writer | Passage includes dispatch day and omits the email |
| Search as the other tenant | Abstention |
| Delete with expected revision 1 | Revision 2 records a tombstone |
| Search again after commit | Abstention |
| Resolve the earlier citation | Stale with no evidence |

## HTTP contract

All document IDs are UUIDs. The API derives the collection from the signed identity. Requests carrying JSON require a content length and are limited to 128 KiB.

| Method and path | Scope | Input |
| --- | --- | --- |
| `PUT /v1/documents/{id}` | `evidence:write` | `{"expected_revision":0,"text":"Orchard dispatch on Thursdays."}` |
| `POST /v1/search` | `evidence:read` | `{"query":"Orchard dispatch","k":3}` |
| `POST /v1/citations/resolve` | `evidence:read` | One to eight distinct citation coordinates |
| `DELETE /v1/documents/{id}?expected_revision=1` | `evidence:delete` | Empty body |

A search returns `state` and `sources`. Each source carries a document ID, revision, zero-based passage, minimized text and rank score. A conflicting revision returns 409. Invalid input returns 422. A storage timeout or saturated pool returns 503. Clients must retain the last acknowledged revision. A lost write response can be retried with the original payload.

## Verification

```sh
python -m unittest discover -s tests
RETRIEVAL_TEST_DSN="$APP_DSN" python -m unittest discover -s tests
```

The storage suite needs a disposable database. It exercises concurrent replacements, overlapping IDs, pooled connections and deletion. The deterministic features require no model downloads. The [design notes](docs/design.md) explain why their scores do not establish semantic relevance.
