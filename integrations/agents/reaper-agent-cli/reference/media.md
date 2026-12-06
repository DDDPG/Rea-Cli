# Audio data and host operations

```python
from rac.media import read_source, render, import_audio
raw = read_source("media.wav", project="session.rpp")
result = render("session.rpp", work_dir="new-render", time_range=(0, 1), sample_rate=48000, channels=2, tail_seconds=0, timeout=60)
audio = read_source(result)
assert audio.metadata["level"] == "rendered"
```

`AudioData.samples` is `float32` `(frames, channels)` and `AudioData.sample_rate` is `int`. Raw `read_source` reads media files directly without track FX/fades/routing; use `render()` (or `python3 TOOL run ... --render out.wav`) for audible playback.
`import_audio(project, absolute_audio, work_dir="new-import", name="Processed", position=0)` writes a saved RPP at `result.path`.
Custom `.jsfx` files placed in `$RAC_REAPER_RESOURCE/Effects/` are automatically copied into `render()`'s isolated resource directory; always assert `TrackFX_AddByName >= 0` and verify rendered audio response.
