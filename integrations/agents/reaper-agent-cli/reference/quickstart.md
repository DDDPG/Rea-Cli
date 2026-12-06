# Quickstart

Inspect projects in one call with `python3 TOOL rac rpp inspect session.rpp`.
Run host edits/renders in one call with `python3 TOOL run --project session.rpp --code '...' --save-as out.rpp [--render out.wav]`.
Validate standalone Lua scripts with `python3 TOOL check script.lua`.

```python
from rac.rpp import parse, patch
from rac.luagen import check_api, generate, validate
from rac.runner import run
from rac.media import read_source, render, import_audio
```

RPP values use native units (linear gain `10**(db/20)`, not dB). Prefer `doc.project` views or `rac.rpp.patch` helpers over manual `Line.values` edits, and save with `doc.save(path, overwrite=True)`.
Media arrays have shape `(frames, channels)` in `float32`. `render()` copies `Effects/` from `RAC_REAPER_RESOURCE` into its isolated `work_dir` and produces `rendered.wav`, `manifest.json`, and `proof.json`.
