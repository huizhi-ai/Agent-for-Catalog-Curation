# Architecture

OpenCurator is a short pipeline around one invariant: a model may suggest text, and only a reviewed, still-fresh field value may be written.

## Stages

1. **prerun** copies each selected item from `SourceAdapter.fetch_snapshot`.
2. **draft** sends the writable fields to `LLMProvider.complete` and runs `Gate.assess`. The built-in gate normalizes text, then applies the pack: numbers, benefits, length, reseller phrases, cancellation conflicts, and venue zones. Blocked fields are registered and removed from the change set. Informational findings, such as mixed conditional cancellation language, are registered and may still be written.
3. **propose** stores `proposals/<item>.json` with old, new, blocked notes, and an approval fingerprint of the new values.
4. **write** loads the proposal. If review is required and the proposal is not approved, the item waits. With `--write` and no approval, the register records `not_approved`. Approved drafts are compared with the proposal; a mismatch is `draft_changed`. The live record comes from `fetch_live`. `drift_keys` reports every field that changed except the fields about to be written and `item_id`. A non-empty drift is `stale_snapshot` and the write is skipped. Fields whose idempotency key is already in SQLite are skipped. Remaining fields are sent once through `TargetAdapter.write`.
5. **readback** reads the live record and `readback`. Target fields must match the write, and every other field must match the pre-write copy. A mismatch registers `readback_mismatch` and restores fields that still equal the write.
6. **restore** is the same restore rule, started on purpose. It requires `--write`.
7. **register** exports the SQLite register to CSV.

## Failure during write

The adapter must not retry. If `write` raises:

- Live fetch fails: `write_uncertain`. Nothing is rolled forward or back.
- Every desired field equals the live value: treat the write as applied and store idempotency keys.
- Some live value is neither the draft nor the previous text: `write_uncertain`. Do not overwrite.
- Live values are still the previous text: `write_failed`. Nothing to restore.

## State

- `.opencurator/state.sqlite` holds events, register rows, and applied keys.
- `.opencurator/runs/<run_id>/` holds snapshots, drafts, proposals, `live_before`, `written`, and `readback` JSON.
- `.opencurator/register/<run_id>.csv` is the exported queue.

Run metadata records the pack name and version, the stages, and whether `--write` was set. It does not record environment values.

## Extension

Register an entry point and implement the protocol. The core does not import private adapters. See [adapters.md](adapters.md) and [packs.md](packs.md).
