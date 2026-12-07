# Contributing to Rea-Cli

Focused changes that improve REAPER automation reproducibility, static preflight, and verification are welcome. Describe any user-visible CLI, Python API, or proof-contract change explicitly and update [CHANGELOG.md](CHANGELOG.md).

## Development & Verification

Use Python 3.10+ (with Lua 5.3/5.4 `luac` for Lua generation/preflight tests; see [docs/environment.md](docs/environment.md)):

```bash
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -e ./packages/reaper-parser -e './packages/reacli[audio,dev]'
python tools/generate_schema.py --check
python -m pytest -m 'not live' -q
```

For live host integration on a prepared official REAPER 7.x installation:

```bash
reacli init
reacli doctor --json
RAC_TEST_LIVE=1 python -m pytest -m live -q
reacli doctor --render --work-dir ./smoke-artifacts --json
```

Use dedicated automation resource directories and synthetic fixtures; never target a user's live REAPER configuration or personal projects. When modifying packaging, resources, ReaperDoc, or skill assets, verify a full release candidate bundle as documented in [docs/releasing.md](docs/releasing.md) and read the [ReaperDoc maintenance boundary](docs/ecosystem/reaperdoc-maintenance.md).

## Implementation & Review Expectations

- **RPP fidelity:** Preserve untouched RPP text, unknown tokens, line endings, and opaque chunks.
- **Verification over exit codes:** Process exit `0` or `proof.ok` alone does not prove musical or structural intent; assert saved RPP state or rendered PCM WAV metrics.
- **Regression gates:** Every bug fix or recurring failure mode must ship with an automated regression gate carrying an explicit failure reason and fix hint (see [AGENTS.md](AGENTS.md) for enforced code-quality, bilingual-parity, hygiene, and link/manifest gates).
- **Platform isolation:** Mock native home/resource paths in offline tests. Keep legacy macOS `copy_app=True` unvalidated behavior separate from the default shared-executable `Pool`.
- **Read-only diagnostics:** Keep `reacli doctor` read-only unless `--smoke` or `--render` is explicitly passed.

## Licensing, Attribution & Provenance

Project-owned code and original documentation are [MIT licensed](LICENSE), while imported reference and schema materials remain under their upstream terms — including Cockos, ReaTeam, and the `cc-by-nc` noncommercial condition on Ultraschall rendering notes. Before adding or editing reference data:

1. Confirm redistribution permission and record source links and terms in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [reference/SOURCES.md](reference/SOURCES.md).
2. Edit RPP field definitions only in [schema/rpp/spec.json](schema/rpp/spec.json) and run `python tools/generate_schema.py`.
3. Update `destination_sha256` / `current_sha256` in [reference/source-manifest.json](reference/source-manifest.json) while keeping historical `source_sha256` immutable.

## Reporting Issues & Security

Include a minimal reproduction, `reacli --version`, Python/OS/Lua/REAPER versions, and sanitized `reacli doctor --json` output when reporting bugs. Follow [SECURITY.md](SECURITY.md) for private vulnerability disclosure and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) in all project spaces.
