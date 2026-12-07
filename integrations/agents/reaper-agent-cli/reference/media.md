# Media & Host Render Troubleshooting

- **`read_source` vs `render`:** `read_source(src, project=..., path_map=...)` decodes raw media (`float32` `(frames, channels)`, max 256 MiB) **without** track FX, fades, item offsets, or routing; MIDI/SECTION sources require `render()` or `TOOL render`.
- **`import_audio` return path:** `import_audio(project, abs_wav, work_dir=NEW_DIR, ...).path` points to the **newly saved `.rpp`** (with zeroed default fades), not an audio file; `abs_wav` must be an existing absolute path, and `work_dir` must not pre-exist.
