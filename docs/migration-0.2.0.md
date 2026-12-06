# Migrating from 0.1.0 to 0.2.0

[中文迁移指南](migration-0.2.0.zh-CN.md) · [Documentation](README.md) · [English README](../README.md) · [API & CLI Guide](api.md) · [Harness Guide](harness/README.md)

`0.2.0` is a **backward-compatible upgrade** over `0.1.0`. Every `0.1.0` Python import (`rac.rpp`, `rac.luagen`, `rac.runner`, `rac.media`, `rac.verify`) and every `0.1.0` CLI command (`rpp validate|diff|get`, `knowledge rpp|api`, `exec`, `pool exec`, `verify audio`, `resources`, `init`, `doctor`) continues to work without code changes.

At the same time, `0.2.0` cuts production codebase size by over 50%, fixes 100 edge-case bugs with regression gates, adds static ReaScript API preflight validation across all 855 native REAPER functions, and collapses multi-turn `0.1.0` agent workflows into single-command fast paths.

---

## 1. Upgrading Packages & Checkouts

### Python virtual environment (source checkout)

```bash
cd /path/to/Rea-Cli
git pull
source .venv/bin/activate
python -m pip install --upgrade ./packages/reaper-parser './packages/reacli[audio]'
reacli --version
```

### Python virtual environment (release wheels / PyPI)

```bash
python -m pip install --upgrade "reacli[audio]==0.2.0" "reaper-parser==0.1.0a1"
reacli --version
```

### Upgrading an existing Agent Harness workspace (`Claude Code`, `Codex`, `Qwen Code`)

By design, `integrations/agents/reaper-agent-cli/scripts/install.py` **never overwrites** an existing `.reacli-toolkit` or `<harness>/skills/reaper-agent-cli` directory so local project work is never clobbered accidentally. Choose either option below:

**Option A — Install into a fresh workspace (recommended):**

```bash
python /path/to/Rea-Cli/integrations/agents/reaper-agent-cli/scripts/install.py \
  --source /path/to/Rea-Cli \
  --project ./my-reaper-work-020 \
  --harness all
```

**Option B — Refresh the skill and bound toolkit in place inside an existing `0.1.0` workspace:**

Your authored `.rpp`, `.lua`, `.jsfx`, and `.wav` files outside `.reacli-toolkit` and `skills/reaper-agent-cli` remain untouched; custom `.claude/settings.json` or harness configs are also preserved:

```bash
cd ./my-reaper-work
rm -rf .reacli-toolkit \
       .claude/skills/reaper-agent-cli \
       .agents/skills/reaper-agent-cli \
       .qwen/skills/reaper-agent-cli

python /path/to/Rea-Cli/integrations/agents/reaper-agent-cli/scripts/install.py \
  --source /path/to/Rea-Cli \
  --project . \
  --harness all
```

If you previously seeded custom JSFX files under `.reacli-toolkit/resource/Effects/`, back up that `Effects/` folder before removing `.reacli-toolkit` and copy your `.jsfx` files back into `.reacli-toolkit/resource/Effects/` afterward.

---

## 2. Behavioral Refinements to Know When Upgrading

`0.2.0` preserves `0.1.0` public contracts while tightening preflight safety so errors fail fast offline (<20 ms) instead of hanging or failing inside REAPER:

| Area | `0.1.0` behavior | `0.2.0` behavior & migration note |
|---|---|---|
| `rac.luagen.validate(path)` | Checked `luac -p` syntax only; misspelled `reaper.*` names or wrong argument counts failed at REAPER runtime. | Validates **both** Lua syntax and native `reaper.*` API names/arity by default (`check_reaper_api=True, allow_defer=True`), raising `ValueError("API_PREFLIGHT: ...")` with ranked official signature suggestions. Pass `validate(path, check_reaper_api=False)` **only** if validating scripts targeting third-party extensions such as SWS (`reaper.CF_*`, `reaper.SNM_*`). |
| `toolkit.py compose` | Refused existing output paths; allowed `reaper.defer()` in composed bodies (which hung headless runs until timeout). | Rejects `reaper.defer` / `reaper.runloop` (`allow_defer=False`) up front, creates missing parent directories automatically, and supports `--force` (`overwrite=True`) for iterative edits. |
| `rac.luagen.generate(intent, out_path)` | Required `out_path.parent` to exist beforehand. | Automatically creates `out_path.parent` (`mkdir(parents=True, exist_ok=True)`). |
| `reacli rpp get` | Supported `tracks`, `markers`, and `track:N:KEY` (splitting naively on `:`). | Preserves all `0.1.0` queries, fixes track keys containing `:`, and adds `project:KEY` (e.g. `project:TEMPO`) plus `track:N:item:M:KEY` (e.g. `track:0:item:0:MUTE`). |
| `reacli verify audio` | Accepted `--expect k=v` flags only. | Accepts **both** `0.1.0` `--expect duration=1 not_silent=1` and compact positional tokens `duration=1.0 tol=0.05 not_silent no_clipping`. |
| Subcommand `--help` & `--json` | `reacli knowledge --help` or `reacli verify help` failed as unknown domain/command. | `-h`, `--help`, `help`, and `--json` work consistently across every subcommand (`rpp`, `knowledge`, `verify`, `media`, `pool`, `check`, `run`, `render`). |
| Hardened edge cases | 100 edge cases across RPP escaping, Lua stdlib bounds, runner locks, and WAV parsing. | Fixed and locked by regression gates (e.g., `track.set_volume_db <= -150` clamps to `0.0` linear silence; `marker.add` preserves explicit IDs; 24-bit WAV sign extension & NaN/Inf bounds hardened). |

---

## 3. Side-by-Side Workflow Upgrade (`0.1.0` -> `0.2.0`)

Existing `0.1.0` commands continue to work, but migrating scripts and prompts to `0.2.0` fast paths typically cuts shell round-trips and agent token usage by more than half:

| Task | `0.1.0` multi-step workflow | `0.2.0` single-command fast path |
|---|---|---|
| **Inspect an `.rpp` project** | `reacli rpp validate` + multiple `reacli rpp get` calls + custom Python `parse()` script | `reacli rpp inspect session.rpp` |
| **Read nested project / item tokens** | Custom Python AST traversal | `reacli rpp get session.rpp project:TEMPO` / `track:0:item:0:MUTE` |
| **Look up ReaScript APIs & RPP schema** | One `reacli knowledge api Fn` call per function; section-prefixed `knowledge rpp track:VOLPAN` | `reacli knowledge api CountTracks InsertTrackAtIndex AddProjectMarker --compact` · `reacli knowledge rpp MUTESOLO` · `reacli knowledge search envelope` |
| **Validate hand-written Lua** | `luac -p script.lua` (syntax only; missed fake `reaper.*` calls & `defer` hangs) | `reacli check script.lua --headless` (or `rac.luagen.check_api(code, allow_defer=False)`) |
| **Run Lua / ops + save + render** | `reacli resources` -> edit `entry.lua` / `compose` -> `reacli exec` -> custom Python `rac.media.render()` | `reacli run [--project in.rpp] [--include helper.lua] --code '...' --save-as out.rpp --render out.wav` |
| **Render an `.rpp` directly from CLI** | Write & run a custom Python `rac.media.render(...)` script | `reacli render session.rpp out.wav --srate 48000 --channels 2` |

---

## 4. Concrete Code Migration Examples

### Example A — Replacing `resources` + `compose` + `exec` + Python `render` with `reacli run`

**In `0.1.0` (4 steps + temporary files):**

```bash
reacli resources --output ./work
python .agents/skills/reaper-agent-cli/scripts/toolkit.py compose body.lua ./work/edit.lua
reacli exec --project ./work/minimal.rpp --script ./work/edit.lua --save-as ./out/session.rpp
python -c 'from rac.media import render; render("./out/session.rpp", work_dir="./out/render_work")'
```

**In `0.2.0` (1 command; `--project` defaults to bundled `minimal.rpp` when omitted):**

```bash
reacli run \
  --code 'reaper.InsertTrackAtIndex(0, true); local tr = reaper.GetTrack(0, 0); reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "Lead", true); RUN.result = {tracks = reaper.CountTracks(0)}' \
  --save-as ./out/session.rpp \
  --render ./out/preview.wav --srate 48000 --channels 2
```

When testing a standalone Lua helper or module in headless REAPER, pass `--include helper.lua` before `--code` — `reacli run` preflights both files and executes them in one isolated host run.

### Example B — Static ReaScript API Preflight in Python

```python
from rac.luagen import check_api, validate

issues = check_api(
    'local tr = reaper.GetTrack(0, 0)\n'
    'reaper.SetTrackVolume(tr, 0.5)\n',
    allow_defer=False,
)
for issue in issues:
    print(issue["code"], issue["fn"], [s["lua_signature"] for s in issue["suggestions"]])
```

`check_api` strips Lua comments and string literals, checks all 855 native `reaper.*` signatures (including optional string-return buffers), blocks headless `reaper.defer` loops when `allow_defer=False`, and suggests `reaper.SetMediaTrackInfo_Value(...)` before REAPER is ever launched.

See [examples/fastpath_020.py](../examples/fastpath_020.py) for a complete runnable `0.2.0` script covering offline preflight, one-step execution/rendering, `rpp inspect`, and `verify audio`, and see [SKILL.md](../integrations/agents/reaper-agent-cli/SKILL.md) for the updated compact agent skill contract.
