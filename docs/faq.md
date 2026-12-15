# FAQ

## Does the demo call the network?

No. It uses the mock model and the bundled JSON catalog.

## Can I point this at a real catalog?

Use the HTTP adapter with your base URL, or write an adapter that implements the source and target protocols. Do not put that host in the repository defaults.

## Why was a write skipped?

`opencurator status` and the register CSV name the reason. `stale_snapshot` means the live record changed outside the drafted fields. `not_approved` means `--write` ran before approval. `refund_conflict`, `evidence_benefit`, and `venue_mismatch` mean the rule pack blocked a field.

## Where is the license of a suggested photo?

On the asset record saved beside the draft: `license_name`, `attribution`, and `creator`.

## How do I publish a release?

Tag `vX.Y.Z`. The release workflow builds and publishes with PyPI trusted publishing. See [Releasing](releasing.md). The workflow does not run on a branch push.
