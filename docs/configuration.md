# Configuration

Layers, lowest first: packaged defaults, a `--config` file, `OPENCURATOR_PACK` and `OPENCURATOR_WORKSPACE`, then `--set key=value`. Values are YAML. `pack.` keys patch the rule pack and append `+local` to its version.

`opencurator check` loads the result, builds the adapters, and counts items. It does not call the network.

## Default keys

```yaml
pack: travel_ticket
workspace: .opencurator
language: en
limits:
  max_items_per_run: 50
review:
  required: true
llm:
  provider: mock
  model: ""
  api_url: ""
  api_key_env: OPENCURATOR_LLM_API_KEY
  timeout_sec: 30
  temperature: 0
adapters:
  target_name: sample
  source:
    name: json
    options:
      path: examples/attractions.json
  target:
    name: json
    options:
      path: examples/attractions.json
gates:
  - rules
```

| Key | Meaning |
| --- | --- |
| `pack` | Pack name or path to a YAML file. |
| `workspace` | Directory for the SQLite store and run files. |
| `language` | `en` or `zh` for short CLI messages. |
| `limits.max_items_per_run` | Refuse larger selections unless `--allow-bulk`. |
| `review.required` | Writes need an approved proposal. |
| `llm.provider` | `mock` or `openai`. |
| `llm.model` | Required for `openai`. Empty for the mock. |
| `llm.api_url` | Required for `openai`. No default host. |
| `llm.api_key_env` | Environment variable that holds the key. The key is not stored. |
| `llm.timeout_sec` | HTTP timeout for the model call. |
| `llm.temperature` | Sampling temperature. |
| `llm.fixtures` | Optional item-id map of field overrides for the mock. |
| `llm.fixtures_file` | YAML file of the same shape. |
| `adapters.target_name` | Prefix of idempotency keys. |
| `adapters.source.name` | `json`, `csv`, or `http`. |
| `adapters.source.options` | Passed to the adapter constructor. `path` for files. |
| `adapters.target.name` | Usually the same adapter as the source. |
| `adapters.target.options` | Same shape as the source options. |
| `gates` | Gate entry-point names. `rules` is built in. |

## Optional assets

```yaml
assets:
  provider: mock
  query_field: title
  limit: 3
  base_url: ""
  api_key_env: ""
```

`provider: stock` requires `base_url` and `api_key_env`. There is no default host and no default key. Search results, including `license_name` and `attribution`, are saved next to the draft.

## HTTP adapter options

`base_url` is required. Also: `auth_header_env`, `auth_header_name`, `item_path`, `list_path`, `id_field`, `page_param`, `page_size_param`, `page_size`, `items_key`, `next_key`, `timeout_sec`, `read_retries`, `backoff_sec`, and `field_map`.

Reads retry on 429 and 5xx with exponential backoff. Writes do not retry.

## Logging

`--log-level` accepts `DEBUG`, `INFO`, `WARNING`, and `ERROR`. The default is `WARNING`.
