# Release process

The monorepo builds independent `reaper-parser` and `reacli` distributions.
Follow [the ecosystem guide](ecosystem/README.md) for installation and validation.

## Published versions

Target ecosystem release pair: `reacli==0.2.0` and `reaper-parser==0.2.0` (first
public alpha uploaded `reacli==0.1.0` and `reaper-parser==0.1.0a1`). Published
archives are immutable. A source checkout may contain later fixes; do not
re-upload the same version numbers.

## Version bump checklist

Update every version reference in the same change:

- `packages/reacli/src/rac/__init__.py` (`__version__`, the source for `reacli`)
- `packages/reaper-parser/pyproject.toml` (`[project] version`)
- `packages/reacli/pyproject.toml` (the `reaper-parser` dependency pin)
- `integrations/agents/reaper-agent-cli/compatibility.json`
- `CHANGELOG.md` and both package READMEs
- `docs/ecosystem/publication.json` (gate flags and published version numbers)

`reacli` pins `reaper-parser>=0.2.0,<0.3`. Bump both packages together so the
pair stays aligned. `tests/test_distribution.py` and `scripts/check_dist.py`
verify that package metadata stays tied to `rac.__version__`.

## Build a candidate

1. Install both packages and their development/audio extras; run the offline suite.
2. Run `python tools/generate_schema.py --check`.
3. Install website dependencies with `npm ci --prefix apps/reaperdoc`.
4. Run `python tools/build_release.py --output dist/NEW_CANDIDATE`.
5. Install both wheels in a fresh environment outside this repository and run a
   live smoke check on a prepared host.

```bash
python tools/build_release.py --output dist/new-candidate
python -m twine check dist/new-candidate/reacli/* dist/new-candidate/reaper-parser/*
python scripts/check_dist.py dist/new-candidate/reacli
```

Candidate builds write `manifest.json` plus `SHA256SUMS.txt` and never upload
packages. Verify checksums locally with `(cd dist/new-candidate && sha256sum -c SHA256SUMS.txt)`.

## Publish to TestPyPI / PyPI and GitHub Releases

Production publication requires an `ecosystem-vX.Y.Z` tag whose version matches
both `rac.__version__` and `reaper-parser` (enforced by `tools/check_publish.py`),
plus the prerequisites in `docs/ecosystem/publication.json`.

1. Dry-run the publication gate locally:
   `TARGET=pypi PACKAGE=all MODE=normal GITHUB_REF_TYPE=tag GITHUB_REF_NAME=ecosystem-v0.2.0 python tools/check_publish.py`
2. Trigger `.github/workflows/publish.yml` manually on the target ref with
   `target=testpypi`, `package=all` first, then on the `ecosystem-v0.2.0` tag
   with `target=pypi`, `package=all`, `create_github_release=true`.
3. Selecting `package=all` publishes `reaper-parser` before `reacli`, smoke-tests
   installation from the target index in a clean venv, and creates/updates the
   GitHub Release with `reaper-agent-cli.zip`, `reaperdoc-site.zip`,
   `examples.zip`, `rpp-schema.json`, `manifest.json`, and `SHA256SUMS.txt`.
