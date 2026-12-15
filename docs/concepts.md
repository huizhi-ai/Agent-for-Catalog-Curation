# Concepts

A **run** is one pass over a list of catalog items. Each item moves through stages:

1. **prerun** saves a snapshot.
2. **draft** asks the model for JSON and runs the rule pack.
3. **propose** writes a proposal and an approval fingerprint.
4. **write** re-reads the live record, skips a stale item, and sends each new field once.
5. **readback** checks the live record and restores this run's fields when something else moved.
6. **register** exports the review queue.

A **rule pack** declares fields, phrases, prompts, and thresholds. The engine does not ship a private list of suppliers or venues.

An **adapter** reads or writes items. JSON and CSV are files. HTTP is a configurable REST client with no default host.

An **asset provider** returns image metadata: URL, license name, attribution, and creator. The mock provider is offline. The stock provider calls a URL you configure.

A **plan** splits ids into batches and shards. `opencurator plan --execute` runs that plan in a worker pool with a concurrency cap, a start rate, a checkpoint, and a stop signal.
