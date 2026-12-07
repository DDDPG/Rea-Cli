# RPP editing contract

[中文](README.zh-CN.md) · [Handbook](../README.md)

RPP is a context-sensitive nested text format containing opaque binary/plugin blobs. Use [rac.rpp / reaper_parser](../../docs/api.md#read-edit-and-compare-rpp-files) rather than global regex replacements across tracks, items, and takes.

## Read, patch, preserve

Pass `Path("input.rpp")` (never a missing string that could parse as literal RPP text), mutate via `doc.project` views or `rac.rpp.patch`, and save copies with `doc.save(path, overwrite=True)` or UTF-8 bytes to preserve untouched lines, unknown tokens, line endings, and opaque chunks. Inspect projects offline in one call with `rac rpp inspect output.rpp`, query specific tokens via `rac rpp get output.rpp project:TEMPO` / `track:0:item:0:MUTE`, or review edits with `rac rpp diff input.rpp output.rpp` (exit `2` when differences exist). The [annotated tree](../knowledge/rpp/annotated_tree.md) is illustrative prose, not a runnable fixture.

## Units and context

| Property | RPP token & 1-based field | Host ReaScript equivalent |
|---|---|---|
| Track gain | `track:VOLPAN` field 1 (`linear = 10**(dB/20)`, `0` = `-inf dB`) | `D_VOL` (linear amplitude) |
| Track pan | `track:VOLPAN` field 2 (`-1..1`) | `D_PAN` (`-1..1`) |
| Track mute / solo | `track:MUTESOLO` fields 1 & 2 | `B_MUTE` (`0/1`), `I_SOLO` (`0/1/2`) |
| Item timing & mute | `item:POSITION`, `item:LENGTH` (seconds), `item:MUTE` | `D_POSITION`, `D_LENGTH`, `B_MUTE` |
| Take offset & rate | active take `SOFFS`, `PLAYRATE` | `D_STARTOFFS`, `D_PLAYRATE` |

Schema `fields()` / `set_field()` indexes are **1-based**; Python track/item slices and `raw()` / `set_raw()` / `patch.set_value()` are **0-based**. Multi-take items contain per-take `NAME`/`VOLPAN` segments; marker IDs are explicit project IDs rather than list positions. Volume-envelope ReaScript points depend on `GetEnvelopeScalingMode` + `ScaleToEnvelopeMode` — never write raw fader-scaled numbers blindly into RPP `PT` lines (see [semantics_formulas.md](../knowledge/rpp/semantics_formulas.md)). MIDI PPQ resolution is source-dependent rather than hardcoded to 960.

## Opaque data and object identity

Preserve `<VST>`, `<AU>`, `<CLAP>`, `<JS>`, `<RENDER_CFG>`, `<RECORD_CFG>`, metronome blobs, SysEx, and unknown sources verbatim. Changing `PRESETNAME` alone does not load a plugin preset, and replacing `FXID`/GUIDs breaks parameter-envelope bindings. Delegate plugin parameter edits, folder routing, and uncertain chunks to headless REAPER APIs. See [blob_denylist.md](../knowledge/rpp/blob_denylist.md), [gap_registry.md](../knowledge/rpp/gap_registry.md), [rpp_schema.json](../../packages/reacli/src/rac/data/knowledge/rpp_schema.json), and [extract_report.json](../knowledge/rpp/extract_report.json).
