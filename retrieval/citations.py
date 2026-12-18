"""Check a bounded set of saved coordinates at one database snapshot."""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .store import scoped


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    # JSON bodies reach FastAPI as Python strings.
    document: UUID = Field(strict=False)
    revision: int = Field(ge=1, le=2**63 - 1)
    passage: int = Field(ge=0, le=32767)


class ResolutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    citations: list[Citation] = Field(min_length=1, max_length=8)

    @field_validator("citations")
    @classmethod
    def distinct(cls, items):
        if len(set(items)) != len(items):
            raise ValueError("duplicate coordinate")
        return items


def resolve(pool, tenant: UUID, request: ResolutionRequest):
    refs = request.citations
    with scoped(pool, tenant) as db:
        rows = db.execute(
            """
            SELECT p.body
              FROM unnest(%s::uuid[], %s::bigint[], %s::smallint[])
                   WITH ORDINALITY AS c(document, revision, position, ord)
              JOIN retrieval.documents d
                ON d.tenant = %s AND d.document = c.document
               AND d.revision = c.revision AND d.digest IS NOT NULL
              JOIN retrieval.passages p
                ON p.tenant = d.tenant AND p.document = d.document
               AND p.position = c.position
             ORDER BY c.ord
            """,
            ([c.document for c in refs], [c.revision for c in refs],
             [c.passage for c in refs], tenant),
        ).fetchall()

    # Each coordinate can contribute at most one row under both primary keys.
    if len(rows) != len(refs):
        return {"state": "stale", "sources": []}
    return {
        "state": "ready",
        "sources": [
            {**ref.model_dump(mode="json"), "text": row[0]}
            for ref, row in zip(refs, rows, strict=True)
        ],
    }
