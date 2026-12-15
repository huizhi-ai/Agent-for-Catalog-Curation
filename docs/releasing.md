# Releasing

Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Notable changes go in `CHANGELOG.md` using [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Tag

```bash
git tag v0.1.0
git push origin v0.1.0
```

`.github/workflows/release.yml` runs only on tags that look like `v1.2.3`. A push to a branch does not publish.

The workflow uses PyPI trusted publishing (`pypa/gh-action-pypi-publish`) with `id-token: write` and the GitHub environment `pypi`.

## One-time PyPI setup

A maintainer does this once. The workflow cannot do it.

1. Create the `opencurator` project on PyPI.
2. In PyPI, add a trusted publisher:
   - Owner: the GitHub organization that hosts this repository
   - Repository: `OpenCurator`
   - Workflow: `release.yml`
   - Environment: `pypi`
3. In GitHub, create an environment named `pypi`. Protect it if you want a reviewer on each release.

Until that publisher exists, a tag build will fail at the publish step. That is expected.
