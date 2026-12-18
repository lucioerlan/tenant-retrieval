-- Run on a dedicated database as the migration owner. Provision the login separately.
BEGIN;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE ROLE retrieval_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE SCHEMA retrieval;
GRANT USAGE ON SCHEMA retrieval, public TO retrieval_runtime;

CREATE TABLE retrieval.documents (
    tenant uuid NOT NULL,
    document uuid NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    digest bytea,
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (tenant, document),
    CHECK (digest IS NULL OR octet_length(digest) = 32)
);
CREATE TABLE retrieval.passages (
    tenant uuid NOT NULL,
    document uuid NOT NULL,
    position smallint NOT NULL CHECK (position >= 0),
    body text NOT NULL CHECK (length(body) BETWEEN 1 AND 900),
    features public.vector(384) NOT NULL,
    terms tsvector GENERATED ALWAYS AS (to_tsvector('simple', body)) STORED,
    PRIMARY KEY (tenant, document, position),
    FOREIGN KEY (tenant, document) REFERENCES retrieval.documents ON DELETE CASCADE
);
CREATE INDEX passages_terms ON retrieval.passages USING gin (terms);

ALTER TABLE retrieval.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE retrieval.documents FORCE ROW LEVEL SECURITY;
ALTER TABLE retrieval.passages ENABLE ROW LEVEL SECURITY;
ALTER TABLE retrieval.passages FORCE ROW LEVEL SECURITY;
CREATE POLICY documents_by_tenant ON retrieval.documents TO retrieval_runtime
    USING (tenant = nullif(current_setting('retrieval.tenant', true), '')::uuid)
    WITH CHECK (tenant = nullif(current_setting('retrieval.tenant', true), '')::uuid);
CREATE POLICY passages_by_tenant ON retrieval.passages TO retrieval_runtime
    USING (tenant = nullif(current_setting('retrieval.tenant', true), '')::uuid)
    WITH CHECK (tenant = nullif(current_setting('retrieval.tenant', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE ON retrieval.documents TO retrieval_runtime;
GRANT SELECT, INSERT, DELETE ON retrieval.passages TO retrieval_runtime;
COMMIT;
