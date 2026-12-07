<p align="center"><img src="docs/assets/reacli-icon.png" width="160" alt="Rea-Cli icon"></p>
<h1 align="center">Rea-Cli</h1>

<p align="center"><strong>REAPER coding. REAPER executing. REAPER verifying.</strong></p>
<p align="center">RPP as code · Lua/ReaScript · Agent integration · Project/audio verification</p>
<p align="center">
  <a href="https://github.com/DDDPG/Rea-Cli/actions/workflows/ci.yml"><img src="https://github.com/DDDPG/Rea-Cli/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/reacli/"><img src="https://img.shields.io/pypi/v/reacli.svg?label=reacli" alt="PyPI reacli"></a>
  <a href="https://pypi.org/project/reaper-parser/"><img src="https://img.shields.io/pypi/v/reaper-parser.svg?label=reaper-parser" alt="PyPI reaper-parser"></a>
  <a href="https://pypi.org/project/reacli/"><img src="https://img.shields.io/pypi/pyversions/reacli.svg" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License"></a>
</p>
<p align="center">
  English · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="docs/migration-0.2.0.md">Migrating from 0.1.0</a> ·
  <a href="examples/fastpath_020.py">0.2.0 Fast-Path Example</a>
</p>

---

Rea-Cli is a Python library, CLI, and reference environment that can be plugged
into mainstream agentic harnesses for [REAPER](https://www.reaper.fm/). Treat RPP
files as project source: an agent can author or modify them, `rac` can pre-check
and inspect them, and REAPER remains the authoritative parser and execution
environment. The library also supports Lua ReaScript authoring, isolated
execution, and checks of the saved project or rendered audio.

Rea-Cli is not a complete agent harness or a persistent REAPER control server.
Use the Python library for code-driven workflows, the CLI for checks and
isolated execution, and the repository skill to inject Rea-Cli's project-specific
knowledge into an agent.

Rea-Cli drives REAPER's **native ReaScript API only**. It does not require the
**SWS extension**, **ReaPack**, or any other REAPER add-on, and it installs none
of them. Bundled historical references and example projects may mention SWS
actions; those are lookup data, not runtime dependencies.

## Quick start

If you have not installed Rea-Cli yet, choose a path in [Installation](#installation)
below and then run the commands that match your workflow.

### Offline quick start (no REAPER)

Inspect a bundled empty project and query the packaged knowledge indexes:

```bash
reacli doctor --profile offline --json
reacli resources --output ./quickstart
reacli rpp validate ./quickstart/minimal.rpp
reacli knowledge api GetTrack
```

Validation reports `ok: true` and zero tracks. Resource export protects existing
files; use a fresh output directory on reruns. This path needs Python only.

### Build a playable session (requires REAPER)

![From blank to a playable REAPER session, 52 numbered build states](https://res.cloudinary.com/ybukqfxy/image/upload/v1789647834/showcase_compressed.gif)

This walkthrough builds a self-contained, playable REAPER session from a blank
project. After installing from a source checkout and configuring REAPER with the
[environment guide](docs/environment.md), run from the repository root:

```bash
reacli init
reacli doctor --json
python examples/show_session.py ./demo/my-first-session
```

Open **`demo/my-first-session/Show-Session.rpp`** in REAPER and press Play. The
project uses embedded MIDI and REAPER's built-in **ReaSynth**, so it needs no
audio assets or third-party instruments. Use a new output directory on each run.
Add `--render` when you also want a local WAV preview. If ReaSynth discovery
fails, prepare the dedicated VST index as described in the
[environment guide](docs/environment.md#plugin-discovery-and-macos-window-restoration).

`examples/show_session.py` and `examples/create_project.py` export their own
resources into the output directory, so they do not need the `quickstart` export
above. Both need a source checkout, because the examples live in the repository
rather than in the wheel.

For the session layout, effect settings, verification boundaries and the 52
build checkpoints behind the GIF, see the [playable show demo guide](examples/README.md#playable-show-demo).

### Harness quick start

Already using **Claude Code, Codex or Qwen Code**? Give your agent this instruction:

> Read https://github.com/DDDPG/Rea-Cli and its `docs/harness/README.md` installation guide. Install the ReaCli CLI toolkit and `reaper-agent-cli` skill for the harness I am using into a new `my-reaper-work` project. Check Python, CLI, Lua and local REAPER availability, and tell me how to start using it.

This installs a project-level **CLI toolkit + skill** using the harness's existing
shell tools. See the [full installation guide](docs/harness/README.md) for each
harness's skill location, prerequisites and candidate-bundle installation.

**Prefer installing it yourself?** From a local checkout's root, run with Python 3.10+:

```sh
python integrations/agents/reaper-agent-cli/scripts/install.py --source . --project ../my-reaper-work --harness all
```

Open Claude Code, Codex or Qwen Code in that directory and ask:
“Use the reaper-agent-cli skill to check my environment, create a new REAPER session,
save it and verify the rendered audio.” The project-local skill uses shell tools and
an isolated Python runtime; it requires no MCP service. REAPER/Lua and harness login
are separate prerequisites. Candidate wheels from a release bundle also work without
a checkout.

See the [three-harness quick start](docs/harness/README.md) and the
[one-instruction showcase brief](integrations/agents/acceptance/showcase-brief.md).

## What's new in 0.2.0: fast paths, API validator & optimized skill

**Upgrading from `0.1.0`?** Every `0.1.0` Python module and CLI subcommand remains
100% backward-compatible. See **[Migrating from 0.1.0 to 0.2.0](docs/migration-0.2.0.md)**
for side-by-side workflow upgrades, behavioral refinements (`validate()` API preflight),
and refreshing an existing `.claude` / `.agents` / `.qwen` workspace skill in place.

### Case 1 — One-shot offline RPP inspection & batch knowledge lookup (no REAPER)

Inspect an entire `.rpp` project (tempo, sample rate, render settings, markers,
master FX, tracks, dB/linear volume, pan, mute/solo, receives, envelopes, items
and MIDI notes) or batch-query native APIs in a single call:

```bash
reacli rpp inspect ./quickstart/minimal.rpp
reacli rpp get ./quickstart/minimal.rpp project:TEMPO
reacli knowledge api CountTracks InsertTrackAtIndex AddProjectMarker --compact
reacli knowledge rpp MUTESOLO
reacli knowledge search envelope
```

### Case 2 — Static ReaScript Lua preflight (<20 ms, syntax + 855 APIs + arity)

Catch hallucinated `reaper.*` function names, wrong argument counts, and headless
`reaper.defer()` hangs before launching REAPER:

```bash
reacli check ./authored.lua --headless
```

Or directly from Python:

```python
from rac.luagen import check_api

issues = check_api(
    'local tr = reaper.GetTrack(0, 0)\n'
    'reaper.SetTrackVolume(tr, 0.5)\n',
    allow_defer=False,
)
print(issues[0]["code"], [s["lua_signature"] for s in issues[0]["suggestions"][:2]])
```

### Case 3 — One-step headless REAPER execution, helper inclusion & WAV render

`reacli run` seeds a blank `minimal.rpp` automatically when `--project` is omitted,
validates `--code` / `--ops` / `--include`, runs isolated headless REAPER, saves
the updated `.rpp`, and optionally renders PCM WAV in one command:

```bash
reacli run \
  --code 'reaper.SetCurrentBPM(0, 128, true); reaper.InsertTrackAtIndex(0, true); local tr = reaper.GetTrack(0, 0); reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "Lead", true); RUN.result = {tracks = reaper.CountTracks(0)}' \
  --save-as ./demo/fast/session.rpp \
  --render ./demo/fast/preview.wav --srate 48000 --channels 2

reacli render ./demo/fast/session.rpp ./demo/fast/master.wav --srate 48000 --channels 2
reacli verify audio ./demo/fast/preview.wav duration=1.0 tol=0.5 no_clipping
```

Run the end-to-end `0.2.0` walkthrough script offline or with live REAPER:

```bash
python examples/fastpath_020.py ./demo/fastpath-offline --offline-only
python examples/fastpath_020.py ./demo/fastpath-live
```

### Companion `reaper-agent-cli` skill & ready-to-use prompts

The `0.2.0` [reaper-agent-cli skill](integrations/agents/reaper-agent-cli/SKILL.md)
is a compact, self-contained 57-line contract paired with `scripts/toolkit.py`
(`TOOL`). Installing it into a workspace (`--harness claude|codex|qwen|all`) binds
an isolated Python environment (`rac`, `reaper_parser`, `numpy`, `soundfile`) and
dedicated `RAC_REAPER_RESOURCE`:

- **`TOOL` fast paths:** `TOOL rac rpp inspect`, `TOOL rac knowledge api ... --compact`,
  `TOOL check script.lua --headless`, `TOOL run [--project P] [--include helper.lua] --code '...' [--save-as out.rpp] [--render out.wav]`, and `TOOL render in.rpp out.wav`.
- **Anti-hallucination & low-token discipline:** Skips upfront `doctor` and
  reference-reading ceremonies, embeds canonical 0-based ReaScript signatures and
  EEL2 `@init` rules inline, and enforces proportional single-pass verification.

Ready-to-copy prompts after installing the skill into your project workspace:

| Scenario | Example prompt (Claude Code `/reaper-agent-cli`, Codex `$reaper-agent-cli`, or Qwen Code) |
|---|---|
| **Surgical offline RPP edit** | `Use reaper-agent-cli to inspect session.rpp offline, set tempo to 132 BPM, attenuate Track 0 by 3 dB, add a "Drop" marker at 8.0 s, save output/edited.rpp preserving untouched chunks, and verify with rpp inspect.` |
| **Headless MIDI + FX + WAV** | `Use reaper-agent-cli to build a 4-bar 120 BPM C-minor ReaSynth + ReaEQ bassline from scratch in one run, save output/bass.rpp, render output/bass.wav at 48 kHz stereo, and verify non-silent unclipped audio.` |
| **Lua ReaScript module + test** | `Use reaper-agent-cli to write a reusable Lua helper normalize_pans.lua using native ReaScript APIs, preflight it with TOOL check --headless, test it via TOOL run --include normalize_pans.lua, and save JSON readback.` |
| **Custom JSFX DSP authoring** | `Use reaper-agent-cli to write an EEL2 soft-clipper JSFX into $RAC_REAPER_RESOURCE/Effects/, insert it on a 440 Hz tone track, render output/clipped.wav via TOOL render, and verify peak ceiling and dominant frequency.` |

## Names at a glance

The project uses several names. They map as follows:

| Name | Kind | Where it appears |
|---|---|---|
| `reacli` | PyPI distribution and primary CLI command | `pip install reacli`, `reacli doctor` |
| `rac` | Python import package **and** CLI alias | `import rac`, `rac doctor` |
| `reaper-parser` | PyPI distribution for the standalone parser | `pip install reaper-parser` |
| `reaper_parser` | Python import package of that parser | `from reaper_parser import parse` |
| `reacli[audio]` | Optional extra for WAV checks and rendering | `pip install './packages/reacli[audio]'` |

`reacli` and `rac` are the same command-line program: the distribution registers
both entry points. `reacli` declares `reaper-parser` as a dependency, so
installing the pair in one command keeps their versions aligned.

## Installation

Use **Python 3.10+**. REAPER, Lua and all system libraries are installed
separately; see [prerequisites](#prerequisites).

### Path A — install the released packages

For using the CLI and the Python API without this repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install reacli
reacli --version
```

Reacli's WAV and render checks need the optional audio extra (or pin the `0.2.0` pair for reproducible environments):

```bash
python -m pip install "reacli[audio]"
python -m pip install "reacli==0.2.0" "reaper-parser==0.2.0"
```

See [`reacli` on PyPI](https://pypi.org/project/reacli/) and
[`reaper-parser` on PyPI](https://pypi.org/project/reaper-parser/).

### Path B — work from a source checkout

Needed for the runnable examples, the `reference/` handbook, and development:

```bash
git clone https://github.com/DDDPG/Rea-Cli.git
cd Rea-Cli
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install ./packages/reaper-parser ./packages/reacli
reacli --version
```

### Which version should I install?

**Status:** `0.2.0`. Install from PyPI for the published packages, or from
a source checkout for the current repository code. A checkout may be newer than
the last PyPI upload. The API may still change. The distribution and CLI are
named `reacli`; Python imports use `rac`.

## Prerequisites

Installing `reacli` does not install REAPER, Lua or system libraries. Choose only
what your workflow needs:

| Requirement | Needed for | Notes |
|---|---|---|
| Python 3.10+ | everything | A system interpreter reporting 3.9 cannot run this package. On macOS check `python3 --version`. |
| REAPER 7.x, official build | execution, rendering, live checks | Not certified to a minimum minor version. Download from [reaper.fm](https://www.reaper.fm/download.php) and install it separately; REAPER is proprietary and supplied under [Cockos's terms](https://www.reaper.fm/purchase.php). |
| A graphical session | execution, rendering | macOS runs on the **logged-in desktop session** — a desktop-less service or CI runner is not supported. Linux needs a reachable `DISPLAY`, or `xvfb-run`, `Xvfb` and `xauth`. |
| macOS: first launch done | execution, rendering | Open REAPER once and pick an output in **Preferences > Audio > Device**. A configured CoreAudio output is required **even for offline rendering**. |
| Linux: GTK3, ALSA, Xvfb, xauth | execution, rendering | See the [Linux commands](docs/environment.md#linux) for Debian/Ubuntu and Fedora package names. |
| Lua 5.3 or 5.4 `luac` | generating Lua from the CLI | Syntax pre-check only — REAPER executes scripts with its embedded Lua. Lua 5.5 is not supported. |
| SWS, ReaPack, MCP server | — | **Not required.** Rea-Cli uses REAPER's native ReaScript API and installs no add-ons. |

**Operating systems:** execution supports macOS and Linux. Windows currently
supports the offline parser and RPP checks but **not** REAPER execution through
`rac`.

On macOS, Homebrew users can install a newer Python and `lua@5.4`:

```bash
brew install python lua@5.4
```

See the [environment guide](docs/environment.md) for platform setup, executable
discovery and troubleshooting.

## A small Python example

This example uses the `quickstart` resources exported in the offline quick start
above. It creates a **Vocal** track at **−6 dB**, saves a copy and checks the
saved state:

```python
from pathlib import Path
from rac.luagen import generate
from rac.rpp import parse
from rac.runner import run
from rac.verify import expect

root = Path("quickstart")
script = generate({"ops": [
    {"op": "track.create", "args": [0, "Vocal"]},
    {"op": "track.set_volume_db", "args": [0, -6.0]},
]}, root / "create.lua")

proof = run(
    root / "minimal.rpp", script,
    save_as=root / "created.rpp",
    run_root=root / "runs",
)
assert proof.ok, proof.to_dict()
expect(parse(root / "created.rpp")).track_count(1).track(0) \
    .name("Vocal").volume(10 ** (-6 / 20))
print(proof.run_dir)
```

`generate(...)` writes `quickstart/create.lua`. The CLI can then run that same
generated script — the file has to exist first, so run the snippet above before
copying this command:

```bash
reacli exec --project ./quickstart/minimal.rpp \
  --script ./quickstart/create.lua --save-as ./quickstart/created.rpp \
  --run-root ./quickstart/runs
```

A complete runnable example that exports its own resources is available in
[examples/create_project.py](examples/create_project.py).

## Highlights

| Focus | Rea-Cli | Compared with common alternatives |
|---|---|---|
| Turn-based agents | Designed for explicit agent turns: source in, isolated execution, artifacts and verification out | [`reapy`](https://github.com/RomeoDespres/reapy), [`reaper-daemon`](https://github.com/wretcher207/reaper-daemon), OSC and similar projects are better suited to continuous live sessions, which also carry more implicit session state |
| REAPER API access | Keeps native Lua/ReaScript as the escape hatch. Reference material lets an agent author host-native operations without waiting for every API to become a wrapped tool | High-level wrappers and tool catalogs such as [`reaper-cli`](https://github.com/EmNudge/reaper-cli) offer ready-made commands, but their breadth becomes another maintenance surface |
| RPP as code | Treats RPP as project source / a declarative project language. `rac` provides pre-checks, queries and diffs; REAPER is the authoritative parser and executor | RPP libraries such as [`rpp`](https://github.com/Perlence/rpp) focus on parsing and emitting files; live-control tools focus on sending host commands |
| Verification | Connects syntax checks, saved-project assertions, execution proof and rendered-audio checks | In many live-control integrations, command transport and acceptance checks are separate concerns |
| Harness integration | Python library, CLI and repository skill can be added to an existing agent harness; Rea-Cli does not try to replace that harness | MCP servers, daemons and standalone agents usually provide their own control surface and lifecycle |
| Execution model | One-shot isolated runs do not require an always-on bridge for each task, while `Pool` supports independent jobs | Persistent bridges and OSC are preferable when low-latency interactive control is the actual requirement |

In this workflow, large-scale RPP changes are authored by the agent or its
surrounding harness. `rac` is the pre-check and verification layer; it does not
replace REAPER's parser, project semantics or execution environment.

## What you can do

- **Work with RPP source.** Pre-check, inspect and compare tracks, items and markers;
  preserve untouched text and opaque plugin data while the agent authors project changes.
- **Author scripts.** Build standalone Lua from supported operations, including
  track edits, MIDI notes, effects, sends and markers.
- **Run REAPER.** Use isolated resources and concurrent workers, save a project
  copy, and retain input snapshots, logs and execution proofs.
- **Check the result.** Assert project properties and test PCM WAV duration,
  silence, clipping and the dominant frequency of a test tone.
- **Look up APIs and formats.** Query bundled indexes or explore the repository's
  [developer handbook](reference/README.md).

The workflow is simple:

```text
Agent / Python / CLI → RPP or Lua source → rac pre-check → REAPER → saved project / audio → verification
```

## Default startup behavior

Existing `run()` and `Pool.map()` calls need no additional parameters:

- Missing VST scan preferences default to **no startup rescan**. On macOS, missing
  VST indexes are seeded from the local REAPER installation.
- Missing macOS CLAP paths use a directory inside the isolated resource.
- macOS automation disables window restoration to avoid the reopen dialog after
  a forced stop.

Explicit plugin preferences are preserved. New plugins need an intentional scan;
custom CLAP paths can still trigger discovery. These defaults do not prevent
plugins used by a project from loading their own dialogs. See
[plugin setup](docs/environment.md#plugin-discovery-and-macos-window-restoration).

## Behavior and limits

- A completed process does not prove that every requested operation succeeded.
  Inspect `proof.result` and logs, then assert the project or audio you need.
- Scripts run with the current user's permissions. The runner opens the original
  path to preserve relative media references; generated scripts support saving a
  copy. Use copies when experimenting with important projects.
- Execution supports macOS and Linux. Windows execution is not implemented.
  Third-party plugins and different REAPER versions need local verification.
- Audio checks support mono/stereo 16/24-bit PCM WAV. Loudness is approximate;
  project-structure comparison does not prove identical sound.
- Rea-Cli calls REAPER's native ReaScript API. It does not install, load or
  require SWS, ReaPack or any other extension, so scripts that depend on a
  third-party extension are outside the verified scope.

See [validation evidence](docs/validation.md) for tested systems and boundaries.

## Development

```bash
python -m pip install -e ./packages/reaper-parser -e './packages/reacli[audio,dev]'
python -m pytest                         # offline suite; live tests opt out
RAC_TEST_LIVE=1 python -m pytest -m live  # requires the prepared REAPER host
npm ci --prefix apps/reaperdoc
python tools/build_release.py --output dist/new-candidate
python -m twine check dist/new-candidate/reacli/* dist/new-candidate/reaper-parser/*
python scripts/check_dist.py dist/new-candidate/reacli
```

The repository keeps runtime code, examples and Git-only reference material separate:

```text
packages/reacli/src/rac/     Python library, CLI and bundled runtime resources
packages/reaper-parser/     Host-independent lossless parser
apps/reaperdoc/             Integration copy of independent ReaperDoc
schema/rpp/                Versioned specification, evidence and generated data
tools/                     Cross-component generation and build tools
examples/    Runnable workflows
tests/      Offline tests, opt-in live tests and synthetic fixtures
docs/       Setup, API, validation and release documentation
reference/   Bilingual developer handbook and historical evidence; Git-only
integrations/agents/  Standalone agent bundle source
scripts/     Host bootstrap and distribution checks
.github/     CI, issue templates and manual publishing workflow
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for development conventions.
Virtual environments, REAPER run artifacts and local configuration are ignored by Git.

## Rea-Cli agent skill

The [agent bundle source](integrations/agents/reaper-agent-cli/SKILL.md) packages a
self-contained skill, concise reference and examples. Candidate releases include
`reaper-agent-cli.zip`; install the matching Python wheels and configure REAPER/Lua
separately. No checkout or persistent MCP server is required by the installed bundle.

## Documentation

- [Migrating from 0.1.0 to 0.2.0](docs/migration-0.2.0.md) · [从 0.1.0 迁移到 0.2.0](docs/migration-0.2.0.zh-CN.md)
- [Setup and prerequisites](docs/environment.md)
- [Python API and CLI behavior](docs/api.md)
- [Validation records](docs/validation.md)
- [Shared parser and media API](docs/ecosystem/api.md)
- [Automation developer handbook](reference/README.md): [Invocation](reference/workflow/README.md) · [RPP](reference/rpp/README.md) · [ReaScript](reference/reascript/README.md) · [Lua](reference/lua/README.md) · [JSFX](reference/jsfx/README.md)
- [REAPER agent skill](integrations/agents/reaper-agent-cli/SKILL.md) · [Repository skill usage](integrations/agents/README.md) · [中文使用说明](integrations/agents/reaper-agent-cli/GUIDE.zh-CN.md)
- [Changelog](CHANGELOG.md) · [Release process](docs/releasing.md)

## License

Project-owned code and original documentation are [MIT licensed](LICENSE).
Imported reference data and other upstream materials remain under their own
licenses and terms; the MIT license does not relicense them. `reference/` and
`schema/rpp/evidence/` are Git-tracked reference material, so they are included
when this repository is cloned even though they are excluded from wheels, sdists,
the documentation site and the agent bundle. Retained upstream material keeps
its attribution and source link.

Cockos API and JSFX reference material is included with its source links under
the applicable upstream terms. ReaTeam-derived schema material retains the
applicable ReaTeam, IXix and Cockos Wiki attribution and terms. The Ultraschall
render note retains Meo-Ada Mespotine/Ultraschall attribution and its
[source file](https://github.com/Ultraschall/ultraschall-lua-api-for-reaper/blob/main-branch/ultraschall_api/Documentation/misc_docs/RENDER_How_RenderCFG-Base64-strings_are_encoded.txt);
the `cc-by-nc` condition, including noncommercial use, applies to that material.
The historical action index retains its [Ultraschall API repository citation](https://github.com/Ultraschall/ultraschall-lua-api-for-reaper),
the REAPER/SWS version and its source link.
Imported Lua resources likewise retain their original source attribution and
terms. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and
[reference/SOURCES.md](reference/SOURCES.md) for the per-source record.

The already-published wheel metadata still carries `License-Expression: MIT` and
cannot be rewritten. The current checkout keeps the project MIT scope and the
upstream notices separate; REAPER and third-party plugins are not included and
remain subject to their own licenses. This project is independent of Cockos.
