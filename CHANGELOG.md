# Changelog

## 0.2.0 — 2026-12-07

Major agent-efficiency, anti-hallucination, bug-hardening, and codebase compaction release (100% backward-compatible with `0.1.0`; see [docs/migration-0.2.0.md](docs/migration-0.2.0.md) / [中文](docs/migration-0.2.0.zh-CN.md)).

- **Packages:** `reacli==0.2.0` and `reaper-parser==0.2.0`.
- **Static ReaScript API preflight (`rac.luagen.check_api`, `suggest_api`, `validate`, `reacli check [--headless]`):** Strips Lua comments/strings and validates native `reaper.*` function names and call arities against all 855 official signatures in `<20 ms`, blocks headless `reaper.defer`/`runloop` hangs, and returns ranked official signature suggestions on unknown APIs.
- **Single-command CLI & toolkit fast paths:** Added `reacli rpp inspect`, nested `reacli rpp get` (`project:KEY` and `track:N:item:M:KEY`), batch/fuzzy `reacli knowledge api ... --compact` / `reacli knowledge rpp KEY` / `reacli knowledge search QUERY`, one-step `reacli run` (`--project` optional defaulting to `minimal.rpp`, `--include`, `--code`/`--ops`/`--body`, `--save-as`, `--render`), `reacli render` (`media render`), and `toolkit.py compose --force`.
- **Optimized self-contained `reaper-agent-cli` skill (`SKILL.md`):** Inline canonical 0-based ReaScript signatures, PPQ/envelope scaling contracts, EEL2 `@init` rules, and proportional single-pass verification, cutting agent operational tokens by `>57%` and API/CLI hallucinations by `>7.8x` on end-to-end REAPER coding benchmarks.
- **100 bug fixes & >50% codebase reduction:** Fixed 100 edge-case bugs across RPP parsing/patching, Lua stdlib, isolated REAPER runner/pool, WAV verification, ReaperDoc, and release tooling — all guarded by executable regression gates with explicit failure reasons and fix hints while reducing production code by over 50%.

## 0.1.0 — 2026-09-17

First public alpha.

- `reacli==0.1.0`: CLI and Python library (`rac`) for RPP inspection, Lua generation, isolated REAPER execution, and project/audio checks.
- `reaper-parser==0.1.0a1`: standalone lossless RPP parser used by `reacli`.
- Offline parser support on macOS, Linux and Windows. REAPER execution on macOS and Linux only.
