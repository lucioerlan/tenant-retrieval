from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from .features import minimize, passages, tokens, vector

SEARCH = Path(__file__).with_name("search.sql").read_text(encoding="utf-8")


class Conflict(Exception):
    pass


class EmptyInput(Exception):
    pass


@contextmanager
def scoped(pool, tenant: UUID):
    with pool.connection(timeout=1) as db, db.transaction():
        db.execute("SELECT set_config('retrieval.tenant', %s, true)", (str(tenant),))
        db.execute("SET LOCAL statement_timeout = '3000ms'")
        db.execute("SET LOCAL lock_timeout = '800ms'")
        yield db


def replace(pool, tenant: UUID, doc: UUID, expected: int, text: str | None):
    digest, pieces = None, []
    if text is not None:
        clean = minimize(text)
        if len(clean) > 30000:
            raise EmptyInput
        pieces = list(passages(clean))
        if not pieces:
            raise EmptyInput
        digest = sha256(clean.encode()).digest()
    with scoped(pool, tenant) as db:
        # Only a create may allocate a row. The composite key serializes competing creates.
        if expected == 0 and digest is not None:
            created = db.execute(
                """INSERT INTO retrieval.documents(tenant,document,revision,digest)
                   VALUES (%s,%s,1,%s) ON CONFLICT DO NOTHING RETURNING revision""",
                (tenant, doc, digest),
            ).fetchone()
        else:
            created = None
        if created:
            revision = 1
        else:
            row = db.execute(
                """SELECT revision,digest FROM retrieval.documents
                   WHERE tenant=%s AND document=%s FOR UPDATE""", (tenant, doc),
            ).fetchone()
            if row is None:
                raise Conflict
            current, previous = row
            if previous == digest and expected in {current - 1, current}:
                return current
            if current != expected:
                raise Conflict
            revision = current + 1
            db.execute(
                """UPDATE retrieval.documents SET digest=%s, revision=%s,
                          updated_at=statement_timestamp() WHERE tenant=%s AND document=%s""",
                (digest, revision, tenant, doc),
            )
            db.execute("DELETE FROM retrieval.passages WHERE tenant=%s AND document=%s",
                       (tenant, doc))
        if pieces:
            with db.cursor() as cur:
                cur.executemany(
                    """INSERT INTO retrieval.passages(tenant,document,position,body,features)
                       VALUES (%s,%s,%s,%s,%s::vector)""",
                    [(tenant, doc, i, body, values) for i, (body, values) in enumerate(pieces)],
                )
        return revision


def retrieve(pool, tenant: UUID, query: str, k: int):
    words = tokens(minimize(query))
    if not words or len(words) > 40:
        raise EmptyInput
    needles = set(words)
    evidence = []
    with scoped(pool, tenant) as db:
        rows = db.execute(SEARCH, {"text": " ".join(words), "tenant": tenant,
                                   "vector": vector(words)}).fetchall()
    for doc, rev, index, body, score in rows:
        if needles.isdisjoint(tokens(body)):
            continue
        evidence.append({"document": str(doc), "revision": rev, "passage": index,
                         "text": body, "rank_score": round(float(score), 7)})
        if len(evidence) >= k:
            break
    return {"state": "evidence" if evidence else "abstain", "sources": evidence}
