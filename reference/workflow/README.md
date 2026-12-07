# Invocation and delivery contract

[中文](README.zh-CN.md) · [Handbook](../README.md)

`reacli` and `rac` are CLI aliases over the `rac` Python package. External Python orchestrates isolated REAPER runs rather than holding a persistent live `reaper.*` bridge.

## Choose an execution path

| Task | Preferred `0.2.0` path | Required evidence |
|---|---|---|
| Inspect or patch known static RPP fields | `reacli rpp inspect` / offline `rac.rpp` | Single reparse/inspect or reviewed semantic diff |
| Whitelisted generator operations | `reacli run --ops '[...]'` or `luagen.generate` → `runner.run` | Proof without `*_error` + saved-project assertion |
| Arbitrary native ReaScript (folders, takes, master FX, routing) | `reacli check --headless` + `reacli run [--include] --code '...'` | Static API preflight + host readback / saved RPP |
| Offline render of an `.rpp` session | `reacli render in.rpp out.wav` or `rac.media.render` | Output WAV existence + `verify audio` metrics |
| Custom audio/MIDI DSP | JSFX EEL2 in `$RAC_REAPER_RESOURCE/Effects/` + host render | `TrackFX_AddByName >= 0` + rendered WAV DSP check |

Prefer offline `rac.rpp` when host DSP/MIDI evaluation is unnecessary; switch to headless REAPER whenever field semantics or audio output depend on the host.

## Prepare the environment

See [environment setup](../../docs/environment.md) for Python 3.10+, Lua 5.3/5.4 `luac`, REAPER 7.x, Linux Xvfb/dummy-audio, and macOS CoreAudio/`-ApplePersistence NO` isolation. Runner defaults suppress startup VST rescans (`vst_scan=2`) and never require `killall` or app-bundle copying.

## Execute and inspect

1. **Preflight first:** `reacli run` and `rac.luagen.validate()` check both `luac -p` syntax and 855 native `reaper.*` API signatures/arities (blocking `reaper.defer` in headless mode). Direct `runner.run()` / `reacli exec` callers must call `validate()` beforehand.
2. **Preserve inputs:** The runner opens the input `.rpp` in place so relative media paths resolve; always write persistent edits via `save_as` to a distinct path.
3. **Check operation results:** Inspect `proof.ok`, `proof_check(proof)`, and any `*_error` keys in `proof.result` before asserting output `.rpp` or `.wav` properties.

## Failure, retry and concurrency

`timeout`, `reaper_crash`, and `proof_missing` are `retriable`, though direct `run()` never retries automatically — inspect `stdout.log`/`stderr.log` for modal dialogs or script faults first. `Pool` isolates per-worker resource directories, rejects conflicting `save_as` targets, and rebuilds/retries once on crash or missing proof.

## Deliver evidence proportional to the task

Verify each deliverable once (`rpp inspect` for static RPP, `reacli check` for standalone Lua, `verify audio` for 16/24-bit mono/stereo PCM WAV). `state_hash` is a bounded 50-track/50-marker summary, and `semantic_diff` checks structure rather than identical audio. Exit codes (`0` ok, `2` data/validation/diff/non-retriable error, `3` retriable error, `4` setup/doctor error) are detailed in [docs/api.md](../../docs/api.md) and [docs/validation.md](../../docs/validation.md).
