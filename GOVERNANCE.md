# Governance

OpenCurator is maintained by the administrators of this repository. Decisions about defaults, releases, and what may be merged are theirs.

## Changes

- Bug fixes and documentation can be merged when CI is green.
- A change that weakens the write gate, retries a write, or adds a default host needs an explicit maintainer decision.
- Sample data stays fictional.

## Conduct and security

Conduct reports and vulnerability reports both go through GitHub private vulnerability reporting (Security tab, **Report a vulnerability**). See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md).

## Releases

Maintainers tag `vX.Y.Z`. Publishing requires the one-time PyPI trusted publisher described in [docs/releasing.md](docs/releasing.md).
