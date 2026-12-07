# ReaScript object and FX contract

[中文](README.zh-CN.md) · [Handbook](../README.md)

External `import rac` orchestrates isolated REAPER processes; inside REAPER, Lua scripts call native `reaper.FunctionName(...)` signatures ([official reference](https://www.reaper.fm/sdk/reascript/reascripthelp.html)). Batch-query bundled signatures via `rac knowledge api Fn1 Fn2 --compact` and preflight `.lua` files with `reacli check script.lua --headless` before launching REAPER.

## Resolve objects before edits

Track and item indexes are 0-based and shift on insertion/deletion; re-resolve pointers after structural edits and check nil returns:
- **Tracks & folders:** Fetch master via `GetMasterTrack(0)` (never `GetTrack(0, -1)`). Folder structure spans tracks via `I_FOLDERDEPTH` (`1` open, `0` normal, `-N` close); verify closing balance and routing.
- **Items, takes & MIDI:** Many helpers target `GetActiveTake(item)`; enumerate `CountTakes`/`GetTake` for multi-take items. Convert MIDI seconds <-> PPQ via `MIDI_GetPPQPosFromProjTime` / `MIDI_GetProjTimeFromPPQPos` and call `MIDI_Sort(take)` after edits.
- **Envelopes & markers:** Check nil on `GetTrackEnvelopeByName`, apply `ScaleToEnvelopeMode`/`ScaleFromEnvelopeMode`, and call `Envelope_SortPoints`. `EnumProjectMarkers(i)` iterates `0..n-1`, distinct from explicit marker/region IDs.

For operations outside [OP_REGISTRY](../../packages/reacli/src/rac/luagen/generator.py) (folders, multi-take MIDI, master FX), see [examples/show_session.lua](../../examples/show_session.lua) and [examples/show_session.py](../../examples/show_session.py).

## FX: identify, set, read back

1. Assert `TrackFX_AddByName(...) >= 0` and verify `TrackFX_GetFXName` before setting parameters.
2. Never hardcode machine-specific parameter indexes without checking `TrackFX_GetParamName`.
3. `TrackFX_SetParamNormalized` takes `0..1`, not Hz or dB. Use `TrackFX_SetEQParam` for ReaEQ when applicable, or calibrate normalized values against `TrackFX_GetFormattedParamValue` on monotonic controls and read back after save/reopen.

## Actions and state persistence

Prefer direct native APIs over numeric action IDs (`NamedCommandLookup` resolves named commands only; the archived [actions_index.json](../knowledge/reascript/actions_index.json) is historical REAPER 5.941 / SWS 2.9.7 lookup data). Persist edits explicitly with `save_as` rather than dirty flags, and avoid `reaper.defer()` in synchronous headless runs.

## Rendering

Render into fresh paths with explicit sample rate, channel count, and reverb/delay tail (`reacli render` or `rac.media.render`). API `RENDER_FORMAT` differs from RPP `<RENDER_CFG>` lines — never fabricate base64 format blobs by hand. Verify actual output WAVs alongside [workflow contract](../workflow/README.md), [render_internals.md](../knowledge/reascript/render_internals.md), and [api_pitfalls.json](../knowledge/reascript/api_pitfalls.json).
