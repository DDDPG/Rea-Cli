# RPP, Lua/ReaScript and JSFX coding

## Python and RPP

Run Python via `python3 TOOL python authored.py` or `-c "..."`.
`from rac.rpp import parse, emit, patch`; `doc.project` is the typed view over `doc`.
`doc.tracks()` returns raw `Element`s; `doc.project.tracks` returns typed `Track` views (`.name`, `.volume`, `.pan`, `.muted`, `.items`, `.fx_chain`, `.receives`, `.envelopes`).
Save copies with `doc.save(path, overwrite=True)`. Fields use native RPP units (volume is linear `10**(db/20)`). `fields()` uses 1-based field indexes; `raw()` / `set_raw()` / `patch.set_value()` use 0-based indexes.

## One-step and composed Lua

Run inline or file-backed Lua in one command:
`python3 TOOL run --project input.rpp --code 'RUN.result = {ok = true}' --save-as copy.rpp`
Or compose reusable scripts with `python3 TOOL compose [--force] authored.body.lua authored.lua` (`local function body() ... end`), which validates both Lua syntax (`luac -p`) and ReaScript API names/arity against `api_index.json` while blocking `reaper.defer()`.
Validate standalone Lua files with `python3 TOOL check authored.lua`.
Batch-query APIs with `python3 TOOL rac knowledge api Fn1 Fn2 --compact` or `rac knowledge search QUERY`.

## JSFX / EEL2

`assets/gain_simple.jsfx` is a minimal stereo dB-gain starter. Use `@init` for state and any helper `function f(x) (...)` definitions (defining functions inside `@sample` or `@slider` fails EEL2 compilation and mutes audio!), `@slider` for coefficient updates, and `@sample` for per-sample DSP (`spl0`, `spl1`, `srate`, `cond ? a : b`, `while (cond) (...)`). Install custom effects under `$RAC_REAPER_RESOURCE/Effects/`, instantiate via `TrackFX_AddByName(tr, "JS: name.jsfx", false, -1)` (assert `>= 0`), render via `python3 TOOL render project.rpp out.wav` or `rac.media.render`, and verify output audio metrics.
