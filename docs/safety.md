# Safety model

- A config file cannot turn writes on. The CLI flag `--write`, or MCP `write: true`, is required.
- With `review.required`, the proposal must be approved and the draft values must still match.
- Before a write, non-target fields are compared with the snapshot. Any difference is `stale_snapshot` and that item is skipped.
- A failed write is not retried. The live record is read once. A third value is left in place.
- Restore only rewrites a field that still equals the value this run wrote.
- HTTP reads may retry. HTTP writes are one attempt.
- API keys and auth header values are read from the environment at call time and are not written into run JSON.
- The approval fingerprint is a hash of the approved field values. It is not a credential.
- The worker pool stops starting new items after SIGINT. The item already running is allowed to finish. The checkpoint lists completed ids so a later `--execute` resumes.
