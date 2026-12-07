# Quickstart Fallbacks

Use [SKILL.md](../SKILL.md) fast paths first. Fall back here only if `TOOL` fails:
- Export raw templates (`entry.lua`, `minimal.rpp`, `stdlib/*.lua`, `coding/*`) into a fresh directory: `python3 TOOL templates ./starters`.
- Compose a reusable `local function body() ... end` file: `python3 TOOL compose [--force] body.lua out.lua`.
