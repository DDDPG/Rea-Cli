# ReaCli

REAPER coding, isolated execution, static ReaScript API preflight, and project/audio verification built on [`reaper-parser`](https://pypi.org/project/reaper-parser/).

## Installation

```sh
python -m pip install reacli
# Optional WAV / render verification helpers:
python -m pip install "reacli[audio]"
# Reproducible pinned 0.2.0 pair:
python -m pip install "reacli==0.2.0" "reaper-parser==0.2.0"
```

`reacli` and `rac` are equivalent CLI entry points; Python code imports `rac`.
Offline RPP inspection and Lua API preflight require Python 3.10+ only. Headless REAPER execution requires REAPER 7.x on macOS or Linux (see the [environment guide](https://github.com/DDDPG/Rea-Cli/blob/main/docs/environment.md)).

## 0.2.0 Fast Paths

```sh
# Offline environment check, full RPP inspection, and batch native API lookup
reacli doctor --profile offline --json
reacli rpp inspect session.rpp
reacli knowledge api CountTracks InsertTrackAtIndex AddProjectMarker --compact
reacli knowledge search envelope

# <20 ms static Lua preflight across all 855 native ReaScript APIs + arity
reacli check ./authored.lua --headless

# One-step isolated REAPER execution, project save, and WAV render
reacli run --code 'reaper.SetCurrentBPM(0, 128, true); RUN.result = {bpm = reaper.Master_GetTempo()}' \
  --save-as ./out/session.rpp --render ./out/preview.wav --srate 48000 --channels 2
reacli render ./out/session.rpp ./out/master.wav --srate 48000 --channels 2
reacli verify audio ./out/preview.wav duration=1.0 tol=0.5 no_clipping
```

```python
from rac.luagen import check_api
from rac.rpp import parse

issues = check_api('local tr = reaper.GetTrack(0, 0)\nreaper.SetTrackVolume(tr, 0.5)\n', allow_defer=False)
print(issues[0]["code"], [s["lua_signature"] for s in issues[0]["suggestions"][:2]])
doc = parse("session.rpp")
print([(t.name, t.volume) for t in doc.project.tracks])
```

## Documentation & Agent Integration

- [Repository & Full README](https://github.com/DDDPG/Rea-Cli) ([简体中文](https://github.com/DDDPG/Rea-Cli/blob/main/README.zh-CN.md))
- [Migrating from 0.1.0 to 0.2.0](https://github.com/DDDPG/Rea-Cli/blob/main/docs/migration-0.2.0.md) ([中文迁移指南](https://github.com/DDDPG/Rea-Cli/blob/main/docs/migration-0.2.0.zh-CN.md))
- [Python API & CLI Guide](https://github.com/DDDPG/Rea-Cli/blob/main/docs/api.md) · [Shared Parser & Media API](https://github.com/DDDPG/Rea-Cli/blob/main/docs/ecosystem/api.md)
- [Claude Code / Codex / Qwen Code Skill Setup](https://github.com/DDDPG/Rea-Cli/blob/main/docs/harness/README.md) · [Changelog](https://github.com/DDDPG/Rea-Cli/blob/main/CHANGELOG.md)

For source development, install `./packages/reaper-parser` and `./packages/reacli` from the monorepo root instead of mixing a checkout with a published wheel.

## License

Project-owned code and original documentation are [MIT licensed](https://github.com/DDDPG/Rea-Cli/blob/main/LICENSE).
Bundled reference data retains its source terms and attribution. Cockos API reference material is included with its source links under the applicable upstream terms. See [THIRD_PARTY_NOTICES.md](https://github.com/DDDPG/Rea-Cli/blob/main/packages/reacli/THIRD_PARTY_NOTICES.md) for provenance and redistribution conditions.
