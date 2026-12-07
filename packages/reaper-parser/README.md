# reaper-parser

Standalone, dependency-free REAPER `.rpp` parser with lossless emission, schema-backed field metadata, and shared Python views.

## Installation

```sh
python -m pip install reaper-parser
# Reproducible pinned 0.2.0 version:
python -m pip install "reaper-parser==0.2.0"
```

This distribution has zero runtime dependencies and runs on Linux, macOS, and Windows.
Install [`reacli`](https://pypi.org/project/reacli/) separately when REAPER execution, Lua API preflight, and audio helpers are needed.

## Quick Example

```python
from reaper_parser import parse

project = parse("session.rpp")
for track in project.project.tracks:
    print(track.name, track.volume)
project.save("copy.rpp")  # refuses overwrite by default
```

`fields()` exposes original values and field-level evidence status; unknown semantics remain raw and untouched chunks/line endings are preserved losslessly.
The raw tree is not an `rppxml` object. REAPER is required only by the separate `reacli` execution layer.

## Documentation & Source Development

From the monorepo root: `python -m pip install -e ./packages/reaper-parser`, then
install `pytest` and run `python -m pytest tests/conformance -q`.

- [API and Field Contracts](https://github.com/DDDPG/Rea-Cli/blob/main/docs/ecosystem/api.md) ([中文](https://github.com/DDDPG/Rea-Cli/blob/main/docs/ecosystem/api.zh-CN.md))
- [Contributor Guide](https://github.com/DDDPG/Rea-Cli/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/DDDPG/Rea-Cli/blob/main/CHANGELOG.md)
- [Repository](https://github.com/DDDPG/Rea-Cli)

`doc.tracks()` returns raw elements; `doc.project.tracks` returns shared views.
Use `raw()` to distinguish missing fields from convenience-property fallbacks.
`fields()` indexes are 1-based, `set_raw()` indexes are 0-based, and `set_field()`
requires a verified write contract. Host audio interpretation belongs to `rac.media`.

## License

Project-owned parser code and original documentation are [MIT licensed](https://github.com/DDDPG/Rea-Cli/blob/main/LICENSE).
Bundled reference descriptions retain their own source terms and attribution. See
[THIRD_PARTY_NOTICES.md](https://github.com/DDDPG/Rea-Cli/blob/main/packages/reaper-parser/THIRD_PARTY_NOTICES.md) for provenance and redistribution information.
