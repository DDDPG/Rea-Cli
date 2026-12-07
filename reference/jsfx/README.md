# JSFX authoring and integration

[中文](README.zh-CN.md) · [Handbook](../README.md)

JSFX plugins use Cockos **EEL2** ([official SDK](https://www.reaper.fm/sdk/js/)), not Lua or Python. `luac -p` cannot validate JSFX, and RPP parsing never tests DSP.

## Source and instance are separate

Write custom `.jsfx` files into `$RAC_REAPER_RESOURCE/Effects/` under a distinct filename, instantiate on a track via `TrackFX_AddByName(tr, "JS: effect_name.jsfx", false, -1)` (assert `>= 0`), and treat saved RPP `<JS>` chunks as opaque host-serialized instance state ([RPP boundaries](../rpp/README.md)).

## Development checks

- **Critical EEL2 syntax rule:** Helper `function f(x) (...)` definitions are valid **only** inside `@init` — defining functions inside `@sample` or `@slider` fails EEL2 compilation and silences audio output. Use `cond ? a : b` and `while (cond) (...)` for control flow.
- **DSP lifecycle & verification:** Separate `@init` state, `@slider` coefficient updates, `@block`, and `@sample` (`spl0`, `spl1`, `srate`), accounting for sample-rate changes, channel counts, parameter extremes, and feedback tails. Render via `reacli render` / `rac.media.render` in a disposable project and verify non-silence, gain/frequency response, clipping, and reload persistence.

## Existing learning material

- [Historical handbook](../knowledge/reascript/jsfx/README.md) & [jsfx_reference.json](../knowledge/reascript/jsfx/jsfx_reference.json): REAPER 7.78-era EEL2 reference snapshot.
- Illustrative starters (with upstream attribution in [SOURCES.md](../SOURCES.md)): [gain_simple.jsfx](../knowledge/reascript/jsfx/examples/gain_simple.jsfx) (unsmoothed stereo gain), [delay_basic.jsfx](../knowledge/reascript/jsfx/examples/delay_basic.jsfx) (illustrates buffer indexing; fix zero-delay slot & tail before production), and [midi_monitor.jsfx](../knowledge/reascript/jsfx/examples/midi_monitor.jsfx).
