# Adapters

An adapter is a class registered on `opencurator.adapters`. OpenCurator constructs it with the mapping under `adapters.source.options` or `adapters.target.options`.

```toml
[project.entry-points."opencurator.adapters"]
json = "opencurator.adapters.json_catalog:JsonCatalog"
```

## Source

```python
def list_ids(self, scope: str | None = None) -> list[str]: ...
def fetch_snapshot(self, item_id: str) -> dict: ...
def fetch_live(self, item_id: str) -> dict: ...
```

`fetch_snapshot` is the draft baseline. `fetch_live` is the record as it exists at write time and at readback. Both should return copies. Item ids must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`.

If the source and the target use the same adapter name and the same `path`, OpenCurator builds one object and uses it for both roles.

## Target

```python
def write(self, item_id: str, changes: Mapping[str, str], idem_key: str) -> WriteResult: ...
def readback(self, item_id: str, fields: Sequence[str]) -> dict: ...
def restore(self, item_id: str, baseline: Mapping[str, str]) -> WriteResult: ...
```

`write` and `restore` run once. Do not retry inside the adapter. Raise if the call's outcome is unknown; the pipeline will read the live record and decide. `idem_key` is a fingerprint of this call. The durable idempotency record lives in SQLite, not in the adapter.

## Built-ins

### json

`options.path` is a UTF-8 file:

```json
{"catalog": "amber-coast-sample", "items": [{"item_id": "at-1001", "title": "..."}]}
```

Unknown keys are kept, so a field the pack does not draft still participates in the stale check. Scopes: empty for all ids, `city:NAME` for the `city` field, `id:a,b` for an explicit list. Saves are atomic and items are ordered by id.

### csv

Same path option. The header must include `item_id`. Every value is text. A reload therefore sees strings even if you previously stored numbers in JSON.

## http

`base_url` is required. There is no default host. Credentials belong in the environment variable named by `auth_header_env`, sent as `auth_header_name` (default `Authorization`).

`list_path` is paged with `page_param` and `page_size_param`. `next_key` must be a page number or empty. `field_map` renames remote keys to local names on read and back again on write.

GET requests retry on HTTP 429 and 5xx, waiting `backoff_sec * 2^attempt`, up to `read_retries` extra attempts. PUT from `write` and `restore` is a single attempt.

## Providers

LLM providers use `opencurator.llm_providers` and take a `ProviderConfig`.

- `mock` returns the source fields, then applies `llm.fixtures` or `llm.fixtures_file`. It does not open a socket.
- `openai` POSTs to `llm.api_url`. Set `llm.model` and the environment variable named by `llm.api_key_env`. The URL must be `http` or `https` and must not contain userinfo.

## Gates

`opencurator.gates` / `rules` is `RuleGate`. Its `assess` method is the pack engine. Another gate can be selected with `gates:` in configuration. It must accept no constructor arguments and implement `assess(item, model_fields, pack)`.
