# Coding Troubleshooting (`rac.rpp`, Lua, JSFX)

- **Index units:** `fields()` / `set_field()` use **1-based** schema indexes; `raw()`, `set_raw()`, `patch.set_value()`, and track/item slices are **0-based**. Marker IDs are explicit project IDs, not list positions.
- **`API_PREFLIGHT` errors:** `TOOL check` and `TOOL compose` reject unknown `reaper.*` names, wrong arities, and headless `reaper.defer`/`runloop`. Check signatures via `TOOL rac knowledge api Fn1 Fn2 --compact` or `search QUERY`. Pass `validate(path, check_reaper_api=False)` only for third-party extensions.
- **JSFX EEL2 silence:** Place helper `function f(x) (...)` blocks inside `@init` only (never `@sample`/`@slider`). Starter: `assets/gain_simple.jsfx` in `$RAC_REAPER_RESOURCE/Effects/`; assert `TrackFX_AddByName >= 0`.
