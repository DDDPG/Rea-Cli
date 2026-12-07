# Lua composition contract

[中文](README.zh-CN.md) · [Handbook](../README.md)

The packaged [entry.lua](../../packages/reacli/src/rac/data/lua/entry.lua) and 11 [stdlib](../../packages/reacli/src/rac/data/lua/stdlib/) files are the single canonical Lua runtime (`rac resources --output ./templates` or `rac.resources.read_text`). Never vendor duplicate copies into skills.

## Generated operations

`rac.luagen.generate(intent, out_path=None)` creates missing parent directories automatically, validates operation names/arguments against [OP_REGISTRY](../../packages/reacli/src/rac/luagen/generator.py), embeds only needed `std_*` snippets, and runs `luac -p` plus static ReaScript API validation. Always inspect `proof.result` for `op_N_error` keys because rejected stdlib edits record structured errors without aborting the whole script.

## Custom bodies

For operations outside `OP_REGISTRY`, run inline code via `reacli run [--include helper.lua] --code '...'` or replace `body()` in `entry.lua` (keeping its `pcall`, `RUN.result`, `save_as`, proof, and exit protocol). Preflight standalone or composed scripts with `reacli check script.lua --headless` or `rac.luagen.validate(path, allow_defer=False)`:

- `validate()` checks Lua 5.3/5.4 syntax **and** validates all `reaper.*` function names and call arities against the 855 bundled REAPER 7.77 signatures (pass `check_reaper_api=False` only for third-party extensions).
- `stdlib/*.lua` snippets define `std_*` tables (`track`, `item`, `take`, `fx`, `env`, `midi`, `marker`, `routing`, `project`, `render`, `snapshot`) by text inclusion rather than `require()`, returning `{ok=true, value=...}` or `{ok=false, reason=...}`.

## Working inspector and complete examples

Build and run the standalone read-only project inspector without modifying the target project:

```bash
python reference/lua/examples/build_inspector.py ./inspect-project.lua
```

[build_inspector.py](examples/build_inspector.py) composes [inspect_project.body.lua](examples/inspect_project.body.lua) into `entry.lua` with syntax validation and exclusive file creation. See [examples/fastpath_020.py](../../examples/fastpath_020.py), [examples/create_project.py](../../examples/create_project.py), and [examples/README.md](../../examples/README.md) for end-to-end host runs. The synchronous `entry.lua` template exits after `body()` completes and must never invoke `reaper.defer()` in headless automation.
