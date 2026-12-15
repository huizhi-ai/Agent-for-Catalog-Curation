# Releasing

Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Notable changes go in `CHANGELOG.md` using [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Tagging a Release

```bash
git tag v0.2.0
git push origin v0.2.0
```

Pushing a semantic version tag (`v*.*.*`) triggers `.github/workflows/release.yml`, which runs tests, builds wheel/sdist distributions, and publishes a GitHub Release with attached artifacts and generated release notes.

## Optional PyPI Trusted Publishing

To also publish to PyPI automatically after GitHub Release creation:

1. Create the `opencurator` project on PyPI and configure a trusted publisher (`huizhi-ai/OpenCurator`, workflow `release.yml`, environment `pypi`).
2. Create a GitHub environment named `pypi`.
3. Set the repository variable `ENABLE_PYPI_PUBLISH` to `true`.
