# AGENTS.md

Coding-agent contract for contributing to **Rea-Cli** (`reacli` / `rac` + `reaper-parser`).
If you are operating REAPER as a user task rather than developing this repository, use [SKILL.md](integrations/agents/reaper-agent-cli/SKILL.md).

## Commands

```bash
python -m pip install -e ./packages/reaper-parser -e './packages/reacli[audio,dev]'
python tools/generate_schema.py --check
python -m pytest -m 'not live' -q
RAC_TEST_LIVE=1 python -m pytest -q
npm --prefix apps/reaperdoc run check && npm --prefix apps/reaperdoc run build
python tools/build_release.py --output dist/candidate
```

## Non-Obvious Architecture & Provenance Boundaries

- **Single RPP schema source:** Edit only [schema/rpp/spec.json](schema/rpp/spec.json), then regenerate consumers with `python tools/generate_schema.py`. Never hand-edit generated JSONs.
- **Lossless RPP editing:** Preserve untouched lines, unknown tokens, line endings, and opaque plugin/render blobs. Never depend on a developer's personal REAPER INI, audio hardware, or desktop session in offline tests.
- **Upstream licensing & provenance:** Project code is MIT, while imported reference/schema material retains upstream terms (including Cockos, ReaTeam, and Ultraschall `cc-by-nc` noncommercial restrictions). Preserve attributions in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [reference/SOURCES.md](reference/SOURCES.md), and sync hashes in [reference/source-manifest.json](reference/source-manifest.json) when updating tracked reference/agent docs.
- **Packaging boundary:** `reference/`, `schema/rpp/evidence/`, and `integrations/agents/` are Git-only and excluded from wheels/sdists (`reaper-agent-cli.zip` is packaged separately by `tools/build_release.py`).

## Automated Gates (Enforced by `pytest`)

Do not duplicate mechanical rules in prose; every commit must pass:
- [tests/test_code_quality_gates.py](tests/test_code_quality_gates.py): zero code comments/docstrings across tracked code, `<=1000` lines/file, production & package LOC ceilings.
- [tests/test_agentic_repo_gates.py](tests/test_agentic_repo_gates.py): binary-asset allowlist, public path/secret hygiene, no `sys.path` hacks, EN/zh-CN heading parity, standalone skill bundle hygiene, and prose byte budgets.
- [tests/test_repository_docs.py](tests/test_repository_docs.py): local Markdown link targets and `reference/source-manifest.json` SHA-256 digests.
