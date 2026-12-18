# Data and trust boundaries

## One collection per tenant

The API accepts RS256 identities from one configured issuer, audience and public key. Each token must carry a subject, a tenant UUID, an issued-at time, an expiry within 15 minutes of issue, and space-separated scopes. The identity service owns membership. The API has no operation to assign identities or change a tenant. A token with read scope can see every document in that tenant.

The database connection sets a transaction-local tenant before accessing rows. Every query also constrains the tenant. Composite foreign keys prevent cross-tenant passage links. Row-level policies apply to reads and writes and return no rows for a missing or reset setting. Each request releases its connection after commit or rollback. The application login must inherit only the restricted role, with neither superuser nor bypass privileges.

The setting guards against accidentally omitted predicates. A compromised application with arbitrary SQL access could change it. Isolate higher-trust tenants in separate databases when that threat matters. Use a separate read policy or collection if documents have individual sharing requirements. The current API does not implement per-document grants.

## Publication and erasure

The writer normalizes text before acquiring a database connection. It drops common contact and bearer patterns before producing passages of up to 900 characters with 100 characters of overlap. These pattern rules miss some identifiers and can remove valid numbers. Classify and redact regulated material before sending it. This service does not keep the original input, query history or document names.

A composite primary key resolves concurrent creates. For replacements, a row lock serializes the comparison of revisions. A retry with the immediately preceding expected revision succeeds if the current digest already matches. A write of identical minimized text at the current revision is also a no-op. Any different stale request conflicts. An insert failure rolls back both the new revision and passage deletion.

Deletion replaces the digest with NULL, increments the revision and removes the passages in the same commit. A subsequent matching delete is idempotent. A client can recreate the document by explicitly supplying the tombstone revision. The row retains opaque identifiers, time and revision to prevent stale recreation. A search started before deletion may finish with an older snapshot. WAL, old row versions and backups follow their own retention periods. A restore needs deletion reconciliation before traffic resumes.

## Ranking choices

1. Normalize the query, ignore short words and a small list of English and Portuguese stop words. Keep at most 40 searchable tokens by rejecting longer queries.
2. PostgreSQL full-text search uses the simple dictionary and an AND query. A GIN index can reduce the candidate set. The top 40 matches vote.
3. Build a 384-dimensional vector from hashed character trigrams weighted by the square root of frequency divided by token length. Rank by exact pgvector cosine distance within the tenant. Retain up to 40 candidates below distance 0.80.
4. Each candidate receives one vote of `1 / (60 + rank)` per branch. Stable document and passage keys break ties. Require at least one exact normalized word in common before returning up to eight citations.

Repeated terms and nearby spellings affect the projection. Hash collisions, punctuation and unseen synonyms can degrade results. A candidate seen in both branches receives more weight. The rank score has no probabilistic interpretation. Passage spans can overlap, so several results may cite one document. Consumers should treat text as untrusted evidence, keep it separate from instructions and preserve the citation coordinates through generation.

Exact cosine search scans tenant passages. This preserves deterministic recall under tenant filters at the cost of linear work. Before replacing it, measure latency, empty-result rates and recall at k against a held-out corpus, stratified by collection size. Changing the projection requires a new feature version and reindex. A safe migration builds a parallel index, mirrors writes and tombstones, compares rankings and switches reads after parity checks.
