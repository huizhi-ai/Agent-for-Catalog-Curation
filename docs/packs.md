# Rule packs

A pack is YAML. The name `travel_ticket` loads `src/opencurator/bundled/travel_ticket.yaml`. A path ending in `.yaml` loads that file. An installed entry point in `opencurator.packs` can return a path instead.

`opencurator check` validates the pack at startup. `--set pack.limits.evidence_min_keep=0.6` deep-merges into the document and appends `+local` to `version`.

## Document

| Key | Meaning |
| --- | --- |
| `name`, `version`, `description` | Identity shown in `run.json`. |
| `fields` | `{name, capability, instructions}`. Capability is `write`, `register_only`, or `unsupported`. |
| `cancellation_field` | Field that receives the refund gates. Must be one of `fields`. |
| `venue_fields` | Body fields checked against the title and the `attraction` value. |
| `toggles` | `evidence`, `cancellation`, `venue`, `reseller_strip`. All default to true. |
| `limits.evidence_min_keep` | Minimum fraction of normalized length to keep when the source is long enough. |
| `limits.evidence_min_source_chars` | Sources shorter than this skip the length check. |
| `prompts.system`, `prompts.user` | `user` must contain the literal `{payload}`. |
| `lexicon` | Phrase lists. The engine does not ship its own benefit or supplier list. |
| `venues` | Groups of zones that must not be mixed. The sample group is fictional. |

## Lexicon

- `benefits`: clusters of equivalent phrases. A new cluster in the draft is `evidence_benefit` when the source has none of that cluster.
- `reseller_claims`: removed during normalize when `reseller_strip` is true. Phrases that remain are `reseller_claim`.
- `refund_no`, `refund_yes`, `refund_conditions`: sentence-level cancellation checks. An unconditional no-refund sentence together with an unconditional full-refund sentence is `refund_conflict` and is not written. Both sides conditional is `cancel_review` (informational).
- `cancel_markers`: ids that must survive from the source into the draft (`cancel_marker_lost`).

## Numbers

The evidence gate compares a token set, not the raw string. Integer commas and leading zeros fold together. `6:00 PM` and `18:00` share tokens. A small set of Chinese clock forms and measure words (`两人`) fold into the same set so a bilingual listing can be rewritten without looking like a new fact.

## What the sample demonstrates

`examples/attractions.json` is the same file as the bundled catalog.

- Messy HTML and a reseller sentence are cleaned and written.
- A fixture that adds "private transfer" is blocked as a new benefit.
- A policy that is both non-refundable and fully refundable is blocked.
- A North Jetty title whose summary names South Lagoon is a venue mismatch.
- Conditional refund language is registered for a person and may still be written.
- One item's city is changed after the snapshot by `demo_scenario.yaml`, and that write is skipped.
