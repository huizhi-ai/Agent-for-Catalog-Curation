# Security policy

## Reporting

Use GitHub private vulnerability reporting. Open the Security tab of this repository and choose **Report a vulnerability**. Include the version, the command you ran, and whether a write was attempted. Do not open a public issue for a suspected vulnerability.

A maintainer has to enable private vulnerability reporting once in the repository settings. Until that switch is on, the Security tab will not accept a report.

## What we will do

We will acknowledge a report when a maintainer sees it. This project does not publish a response-time guarantee in 0.1.0.

## Safety model

OpenCurator is built so a model cannot publish on its own.

- Target writes do nothing unless the process was started with `--write`.
- With review required, the write also needs an approved proposal. The approval fingerprint is a hash of the field values, not a credential.
- The live record is read again immediately before the write. A change outside the drafted fields skips that item (`stale_snapshot`).
- A failed write is not retried. The live record is read once to see whether the write landed. A third value is left as-is.
- Restore refuses to overwrite a field that no longer equals the value this run wrote.
- API keys are read from the environment variable named in configuration. They are not written into run JSON. Error text redacts assignment-style secrets and bearer values before they are stored.

## Scope

The JSON and CSV adapters read and write local files you point them at. Treat those paths like any other local catalog. The mock provider does not use the network. The OpenAI-compatible provider calls only the URL you set, and it rejects URLs that embed userinfo.

The bundled catalog and rule pack are examples. They are not a production content policy for any operator.
