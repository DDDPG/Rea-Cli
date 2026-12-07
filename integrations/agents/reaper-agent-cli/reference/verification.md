# Verification Boundaries

- `proof.ok` proves script completion, not operation success — inspect `proof.result` for `*_error` keys and check the actual output artifact once:
  - `.rpp` -> `python3 TOOL rac rpp inspect OUT.rpp`
  - `.lua` -> `python3 TOOL check SCRIPT.lua [--headless]`
  - `.wav` (mono/stereo 16/24-bit PCM) -> `python3 TOOL rac verify audio OUT.wav ...` (`lufs` and `dominant_freq` are approximate test-signal metrics, not mastering compliance meters).
