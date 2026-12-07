# REAPER automation developer handbook

[中文](README.zh-CN.md) · [Project](../README.md) · [API signatures](../docs/api.md) · [Agent skill](../integrations/agents/reaper-agent-cli/SKILL.md)

Domain contracts for choosing, implementing, and verifying REAPER automation with `reacli` (`0.2.0`). Exact Python/CLI signatures live in [docs/api.md](../docs/api.md) and the packaged indexes.

## Topics

| Guide | Focus | 中文 |
|---|---|---|
| [Invocation and delivery](workflow/README.md) | Path selection, `0.2.0` fast paths, proof, retry, concurrency | [调用规范](workflow/README.zh-CN.md) |
| [RPP](rpp/README.md) | Context, units, lossless patches, opaque chunks, semantic diff | [RPP 规范](rpp/README.zh-CN.md) |
| [ReaScript](reascript/README.md) | Track/folder/item/take/envelope/MIDI, FX units, actions, render | [宿主 API 规范](reascript/README.zh-CN.md) |
| [Lua](lua/README.md) | Generator registry, static 855-API preflight, custom bodies, stdlib | [Lua 规范](lua/README.zh-CN.md) |
| [JSFX](jsfx/README.md) | EEL2 `@init` rules, instance state, DSP verification, examples | [JSFX 规范](jsfx/README.zh-CN.md) |
| [Evidence archive](knowledge/README.md) | Imported notes/indexes, versions, and known gaps | [资料目录](knowledge/README.zh-CN.md) |

See [examples/README.md](../examples/README.md) for runnable scripts and [SKILL.md](../integrations/agents/reaper-agent-cli/SKILL.md) for the compact agent contract.

## Source of truth

- **Current contract:** [environment](../docs/environment.md), [API guide](../docs/api.md), `packages/reacli/src/rac/`, and these paired guides.
- **Test evidence:** [validation](../docs/validation.md). Prose never substitutes for a live host test.
- **Historical evidence:** `knowledge/` preserves imported experiments, dates, and attributions without certifying the local host.

## Canonical resources and distribution

`rac knowledge api ...` reads [api_index.json](../packages/reacli/src/rac/data/knowledge/api_index.json); `rac knowledge rpp ...` reads [rpp_schema.json](../packages/reacli/src/rac/data/knowledge/rpp_schema.json); `rac resources` exports [entry.lua](../packages/reacli/src/rac/data/lua/entry.lua), `minimal.rpp`, and 11 [stdlib](../packages/reacli/src/rac/data/lua/stdlib/) snippets. `reference/` and `integrations/agents/` are Git-only (excluded from wheels/sdists); `reaper-agent-cli.zip` installs standalone alongside release wheels or a source checkout.

## Maintenance

Keep `source_sha256` immutable and update `destination_sha256` / `current_sha256` in [source-manifest.json](source-manifest.json) when editing tracked files. Follow [SOURCES.md](SOURCES.md) and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for provenance and redistribution terms.
