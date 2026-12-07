# Environment & Host Diagnostics

- **On host failure only:** Run `python3 TOOL doctor --profile full --json` (or `--smoke --work-dir NEW_DIR --json`). Reinstall if the workspace moved (`runtime.json` uses relative venv paths).
- **Platform requirements:**
  - **macOS:** Logged-in GUI session + CoreAudio output selected once in REAPER Preferences (`rac init` seeds CoreAudio & VST caches). Surface sandbox errors so the user can allow local host execution.
  - **Linux:** `RAC_REAPER_BIN` must point to the real `reaper` binary next to `libSwell.so`, with GTK3/ALSA and `DISPLAY` or `xvfb-run` + `Xvfb` + `xauth` (unset stale `DISPLAY` if startup hangs).
  - **Windows:** Offline RPP parser only; `rac` host runner unsupported.
- **Overrides:** Set `RAC_LUAC_BIN` for Lua 5.3/5.4 `luac` (5.5 unsupported). Never invoke `reaper --version`; query `reaper.GetAppVersion()` via `TOOL run` if needed.
