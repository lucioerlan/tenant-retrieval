# Deployment and incident response

## Prerequisites

Provision the database, run the migration once, grant the runtime role to a dedicated login and verify it has no owner privileges. The migration creates a cluster-wide role. Coordinate its creation across databases or provision it centrally. The schema owner must remain outside the application workload.

Build the image from this repository. Lock the dependency resolution in your build system, scan the result and deploy the resulting immutable digest. Create two externally managed Kubernetes Secrets.

| Secret | Keys | Purpose |
| --- | --- | --- |
| Runtime connection | `database.dsn`, optionally `ca.crt` | PostgreSQL URI using `sslmode=verify-full` and `sslrootcert=/keys/db/ca.crt` |
| Issuer verification | `public.pem` | PEM-encoded RSA public key of at least 2048 bits. The process validates it at startup. |

Use your issuer's real signing policy. The demonstration signer is exclusively for isolated tests. The process reads keys at startup. Change `configRevision` on rotation. For zero-downtime rotation across different signing keys, introduce a multi-key verifier first. Otherwise drain requests and switch issuers and verification keys during a maintenance window.

```sh
helm upgrade --install evidence ./chart --namespace knowledge --atomic --wait \
  --set-string image="$IMAGE_DIGEST" --set-string issuer="$ISSUER" \
  --set-string databaseSecret=search-db --set-string verificationSecret=issuer-key
```

The Service is internal. Require TLS from the client through the gateway, protect workload hops with an authenticated mesh and disable request body and authorization-header logging everywhere. Enforce body size, request timeouts, rate limits and tenant quotas at the gateway. Route only application endpoints to port 8080. Ensure a policy-enforcing CNI, matching namespaces, CoreDNS labels, PostgreSQL pod labels and a working metrics API. Managed external databases and node-local DNS need different egress rules.

## Capacity and signals

A single API process owns a pool of eight connections with 16 queued borrowers. At eight replicas plus one surge pod, reserve at least 72 database sessions plus capacity for maintenance and terminating pods. Set a database-side connection limit on the login. The pool waits one second, lock wait is bounded at 800 ms and statements get three seconds each. Set upstream deadlines for the complete request and retry only transient errors with jitter. Never amplify congestion with unbounded retries.

Scrape each pod on port 9090, path `/metrics`. Import [alert rules](../deploy/alerts.yml) into a Prometheus rule group scoped to this service. Tune thresholds from baseline traffic. Monitor target disappearance separately. The application histogram buckets by route template and HTTP status. Completed searches count evidence and abstention. Neither metric includes tenant identifiers or text. Early request-size and media-type rejections occur before histogram recording. Include gateway counters for complete HTTP accounting.

```promql
histogram_quantile(0.95, sum by (le) (
  rate(retrieval_duration_seconds_bucket{route="/v1/search"}[5m])
))
```

## Failure handling

| Signal | First checks | Recovery |
| --- | --- | --- |
| Readiness fails while liveness stays healthy | Database reachability, role grants, active row policies | Restore credentials and policy enforcement before routing requests |
| Sustained 503s | Connection count, queue depth, active locks, tenant collection size | Shed expensive queries, reduce writer concurrency and inspect query plans |
| Abstentions rise | Ingestion commits, content minimization, corpus vocabulary and feature version | Compare a known synthetic query with its expected passage before changing thresholds |
| Revision conflicts rise | Duplicate writers holding stale revisions | Serialize updates at the source and reconcile the last acknowledged revision |
| Unexpected cross-tenant result | Remove the affected deployment from traffic | Preserve request metadata, revoke the runtime login, validate role and row policies, reproduce with synthetic data before restoring service |

Rollback an application release with Helm only while its schema and projection format remain compatible. Restore backups into an isolated environment. Replay deletions from the upstream source of truth and verify tenant isolation before cutover. The chart performs neither database migration nor automatic destructive rollback.

## Citation resolution

Deploy the API before enabling the final lookup in consumers. No schema or permission change is required. A 404 from an older pod during rollout is a failed check. Retry on a compatible pod before releasing a draft.

Use `retrieval_resolutions_total{outcome="stale"}` to correlate stale drafts with queue age, bulk reindexing and erasure activity. A rise can reflect normal publication churn. Investigate producer retries before increasing any freshness budget. Bound regeneration retries to prevent a hot document from saturating the queue. Keep saved text out of logs and never fall back to a cached passage after a stale result or failed lookup.
