# Resolve a saved set of citations

A draft can wait in a queue after search. Between drafting and release a source may have changed, disappeared or been re-created. A consumer needs one decision for the entire citation set before showing evidence.

## Contract

A reader sends one to eight unique triples of document UUID, positive revision and zero-based passage to `POST /v1/citations/resolve`. The signed tenant identifies the collection. The endpoint accepts coordinates only. It returns current minimized text in request order if every coordinate still matches. On a miss it returns an empty list and the state `stale`. It discloses neither the failed coordinate nor a newer revision.

## Acceptance criteria

- Two readers using identical coordinates see only their own collection. The caller must partition saved coordinates by tenant.
- A publication committed before resolution changes the revision. A single invalid passage, missing document, tombstone or replaced revision invalidates the entire set. Re-creation never revives old coordinates.
- One SQL statement supplies one visibility snapshot without locking documents or running ranking again.
- Reject duplicate coordinates, oversized batches, invalid UUIDs, out-of-range integers and extra fields with 422.
- Expose aggregate ready and stale counts. No document or tenant labels.
- The API makes no promise about changes committed after the snapshot. Consumers must bound the time between resolution and display.
