# Release notes

## 1.1.0

- Readers can verify up to eight citation coordinates against a single database snapshot.
- Introduces the resolution outcome counter and a deletion check in the example client.
- The release uses the existing schema and scopes. Roll out the new image to every replica before enabling the new consumer request.

The [acceptance criteria](docs/specs/citation-resolution.md) describe the intended behavior. This change received static review only. Run both suites against a disposable deployment before rollout.
