# Acceptance layers

Match verification strictly to the deliverable and stop immediately once verified:
- **Static RPP edit / Q&A:** verify in one offline call via `python3 TOOL rac rpp inspect OUTPUT.rpp` (do not launch REAPER for static RPP checks).
- **Standalone Lua script:** run `python3 TOOL check SCRIPT.lua` (plus one `TOOL run` check only when host runtime state must be proven).
- **Host / FX / MIDI / Audio render:** inspect `TOOL run` JSON result and check rendered WAV with `python3 TOOL rac verify audio OUT.wav ...` or `rac.media.read_source`.
