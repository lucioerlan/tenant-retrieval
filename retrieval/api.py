from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from time import monotonic
from typing import Annotated
from uuid import UUID

import jwt
import psycopg
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import Counter, Histogram, start_http_server
from psycopg_pool import ConnectionPool, PoolTimeout, TooManyRequests
from pydantic import BaseModel, ConfigDict, Field

from .citations import ResolutionRequest, resolve
from .store import Conflict, EmptyInput, replace, retrieve

LATENCY = Histogram("retrieval_duration_seconds", "API time", ["route", "status"])
HITS = Counter("retrieval_queries_total", "Completed queries", ["outcome"])
RESOLUTIONS = Counter("retrieval_resolutions_total", "Saved citation checks", ["outcome"])
AUTH = HTTPBearer(auto_error=False)
MAX_BYTES = 131072


@asynccontextmanager
async def lifespan(app):
    logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)
    state = app.state
    state.key = load_pem_public_key(Path(os.environ["VERIFY_KEY_FILE"]).read_bytes())
    if not isinstance(state.key, RSAPublicKey) or state.key.key_size < 2048:
        raise RuntimeError("Expected an RSA verification key of at least 2048 bits")
    state.issuer = os.environ["JWT_ISSUER"]
    state.audience = os.environ["JWT_AUDIENCE"]
    dsn = Path(os.environ["DATABASE_DSN_FILE"]).read_text().strip()
    if not state.issuer or not state.audience or not dsn:
        raise RuntimeError("Missing trust configuration")
    with ConnectionPool(dsn, min_size=1, max_size=8, max_waiting=16,
                        timeout=1, kwargs={"connect_timeout": 3},
                        open=False) as pool:
        state.pool = pool
        httpd, thread = start_http_server(9090)
        try:
            yield
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=2)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def problem(status, error):
    return JSONResponse({"error": error}, status_code=status,
                        headers={"Cache-Control": "no-store"})


@app.middleware("http")
async def observe(request: Request, call_next):
    started = monotonic()
    if request.method in ("PUT", "POST"):
        size = request.headers.get("content-length", "")
        if not size.isascii() or not size.isdigit() or len(size) > 10 or int(size) > MAX_BYTES:
            return problem(413, "content_length_required_or_too_large")
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return problem(415, "json_required")
    try:
        response = await call_next(request)
    except Exception:
        response = problem(500, "internal_error")
    route = getattr(request.scope.get("route"), "path", "unknown")
    LATENCY.labels(route, str(response.status_code)).observe(monotonic() - started)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
@app.exception_handler(EmptyInput)
async def invalid(request, exc):
    return problem(422, "invalid_input")


@app.exception_handler(Conflict)
async def conflict(request, exc):
    return problem(409, "revision_conflict")


@app.exception_handler(PoolTimeout)
@app.exception_handler(TooManyRequests)
@app.exception_handler(psycopg.Error)
async def unavailable(request, exc):
    return problem(503, "storage_unavailable")


def authorize(permission):
    def resolve(request: Request, auth: Annotated[HTTPAuthorizationCredentials | None,
                                                  Depends(AUTH)]):
        if auth is None or len(auth.credentials) > 8192:
            raise HTTPException(401, "invalid_identity")
        state = request.app.state
        try:
            claims = jwt.decode(
                auth.credentials, state.key, algorithms=["RS256"], issuer=state.issuer,
                audience=state.audience,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "tenant", "scope"]},
            )
            if type(claims["iat"]) is not int or type(claims["exp"]) is not int:
                raise ValueError
            if not 0 < claims["exp"] - claims["iat"] <= 900 or not claims["sub"]:
                raise ValueError
            tenant = UUID(claims["tenant"])
            scopes = claims["scope"].split()
        except (jwt.InvalidTokenError, ValueError, AttributeError, TypeError, OverflowError):
            raise HTTPException(401, "invalid_identity") from None
        if permission not in scopes:
            raise HTTPException(403, "missing_scope")
        return tenant
    return resolve


Reader = Annotated[UUID, Depends(authorize("evidence:read"))]
Writer = Annotated[UUID, Depends(authorize("evidence:write"))]
Eraser = Annotated[UUID, Depends(authorize("evidence:delete"))]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Document(Input):
    expected_revision: int = Field(ge=0, lt=2**63-1)
    text: str = Field(min_length=3, max_length=30000)


class Search(Input):
    query: str = Field(min_length=3, max_length=600)
    k: int = Field(default=3, ge=1, le=8)


@app.get("/live")
def live():
    return {"ok": True}


@app.get("/ready")
def ready():
    with app.state.pool.connection(timeout=1) as db:
        db.execute("SET LOCAL statement_timeout = '1000ms'")
        row = db.execute("""SELECT row_security_active('retrieval.documents'::regclass)
                            AND row_security_active('retrieval.passages'::regclass)
                            AND pg_has_role(current_user, 'retrieval_runtime', 'USAGE')""").fetchone()
        if not row[0]:
            raise HTTPException(503, "storage_role")
    return {"ok": True}


@app.put("/v1/documents/{document}")
def put(document: UUID, payload: Document, tenant: Writer):
    revision = replace(app.state.pool, tenant, document, payload.expected_revision, payload.text)
    return {"document": str(document), "revision": revision}


@app.delete("/v1/documents/{document}")
def erase(document: UUID, expected_revision: Annotated[int, Query(ge=1, lt=2**63-1)],
          tenant: Eraser):
    revision = replace(app.state.pool, tenant, document, expected_revision, None)
    return {"document": str(document), "revision": revision, "deleted": True}


@app.post("/v1/search")
def search(payload: Search, tenant: Reader):
    result = retrieve(app.state.pool, tenant, payload.query, payload.k)
    HITS.labels(result["state"]).inc()
    return result


@app.post("/v1/citations/resolve")
def resolve_citations(payload: ResolutionRequest, tenant: Reader):
    result = resolve(app.state.pool, tenant, payload)
    RESOLUTIONS.labels(result["state"]).inc()
    return result
