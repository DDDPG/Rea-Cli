---
name: reaper-agent-cli
description: Operate local REAPER through the ReaCli CLI toolkit. Use for RPP editing, MIDI arrangement, native Lua/ReaScript or JSFX coding, isolated host execution, rendering, audio processing and saved-project verification.
---
# REAPER CLI Toolkit (`TOOL` = path to `scripts/toolkit.py`)

`TOOL` binds a pre-verified Python venv (`rac`, `reaper_parser`, `numpy`, `soundfile`) and isolated `RAC_REAPER_RESOURCE`.
**Efficiency rule:** Do **NOT** run `doctor` or read `reference/*.md` up front; consult [coding](reference/coding.md), [media](reference/media.md), [verification](reference/verification.md), or [setup](reference/setup.md) only on errors. Verify once (`rac rpp inspect` for `.rpp`, `TOOL check` for `.lua`, `rac verify audio` for `.wav`), then **stop immediately** — never write separate verify scripts or launch REAPER for static RPP checks. Never invoke `reaper --version` or kill other processes.

## 1. One-Command Fast Paths

- **Inspect `.rpp` offline:** `python3 TOOL rac rpp inspect input.rpp` -> JSON with `samplerate`, `tempo`, `render`, `markers`, `master_fx`, and per-track `volume` (linear), `volume_db`, `pan`, `muted`, `solo`, `mutesolo`, `folder_depth`, `receives`, `fx`, `envelopes`, `items`/`mute_values`/`takes`/`midi_notes`. Direct token read (0-based): `python3 TOOL rac rpp get input.rpp track:0:item:0:MUTE` or `project:TEMPO`.
- **Query/search specs (batch):**
  `python3 TOOL rac knowledge api CountTracks InsertTrackAtIndex AddProjectMarker --compact`
  `python3 TOOL rac knowledge rpp MUTESOLO` | `python3 TOOL rac knowledge search envelope`
- **Static Lua preflight (<20 ms, syntax + 855 APIs + arity):** `python3 TOOL check answer.lua [--headless]`
- **One-step headless REAPER run + save + render (`--project` optional, defaults to `minimal.rpp`; `--include FILE.lua` loads helper/authored Lua before `--code`):**
  `python3 TOOL run [--project input.rpp] [--include answer.lua] --code 'RUN.result={tempo=reaper.Master_GetTempo()}' [--save-as output/project.rpp] [--render output/out.wav --srate 48000 --channels 2]`
  Or ops: `python3 TOOL run --ops '[{"op":"track.create","args":[0,"L"]},{"op":"track.set_pan","args":[0,-0.5]}]' --save-as output/project.rpp`
- **Render `.rpp` to `.wav` & verify offline:** `python3 TOOL render project.rpp output/out.wav [--srate 48000] [--channels 2]` | `python3 TOOL rac verify audio output/out.wav duration=2.0 tol=0.1 not_silent no_clipping`

## 2. Static Python RPP Editing (`python3 TOOL python -c "..."`)

Use offline `rac.rpp` whenever host DSP/MIDI/FX evaluation is unnecessary (preserves untouched bytes):
```python
from pathlib import Path
from rac.resources import read_text
from rac.rpp import parse, emit, patch

doc = parse("input.rpp")
tr = doc.project.tracks[0]
tr.volume = 10 ** (-6.0 / 20.0)
tr.items[0].position = 2.0
patch.set_value(doc, patch.ensure_line(doc, doc.root, "TEMPO", ["120", "4", "4"]), 0, "140", section="project")
patch.set_marker(doc, 1, 4.0, "Chorus")
Path("output").mkdir(parents=True, exist_ok=True)
doc.save("output/project.rpp", overwrite=True)
```
- Blank RPP: `parse(read_text("examples/minimal.rpp"))`. Views: `Track` (`.name`, `.volume` linear `10**(db/20)`, `.pan` `-1..1`, `.muted`, `.items`), `Item` (`.position`, `.length`, `.takes`, `.set_raw("MUTE",0,"1")`). Raw AST (`doc.root`, `doc.tracks()[i]`): `Element` has `.tag`, `.attrs`, `.children`, `.find_line(k)`, `.find_lines(k)`, `.find_chunk(t)`, `.find_chunks(t)`; `Line` has `.key`, `.values` (`list[str]`), `.raw`.
- Whitelisted `--ops` (`OP_REGISTRY`): `track.create(idx,name)`, `track.set_volume_db(idx,db)`, `track.set_pan(idx,pan)`, `track.set_mute(idx,bool)`, `track.set_name(idx,name)`, `track.set_color(idx,r,g,b)`, `item.insert_media(ti,abs_path,pos)`, `item.set_position(ti,ii,pos)`, `item.set_length(ti,ii,len)`, `item.set_fade(ti,ii,in,out)`, `item.set_mute(ti,ii,bool)`, `item.split_at(ti,ii,sec)`, `midi.create_item(ti,t0,t1)`, `midi.insert_note(ti,ii,pitch,vel,t0,t1)`, `fx.add_by_name(ti,name)`, `fx.set_param_normalized(ti,fi,pi,norm)`, `fx.set_enabled(ti,fi,bool)`, `env.set_points_db(ti,env_name,[[t,db,shape],...])`, `marker.add(id,pos,name)`, `marker.add_region(id,t0,t1,name)`, `routing.create_send(src_ti,dst_ti)`, `project.set_tempo(bpm)`, `project.set_notes(str)`, `render.set_config(dict)`.

## 3. Canonical ReaScript Lua Signatures & Anti-Hallucination Rules

**NEVER guess `reaper.*` names** (no `SetTrackVolume`, `AddTrack`, `AddMarker`, `SetFXParam`, `RenderProject`, `GetMediaSource`, and **NEVER** `reaper.defer()` in headless runs). Batch-verify unfamiliar APIs via `rac knowledge api ... --compact` and validate `.lua` files with `TOOL check`.

- **Tracks (0-based `idx`):** `reaper.CountTracks(0)` | `reaper.GetTrack(0, idx)` | `reaper.GetMasterTrack(0)` | `reaper.InsertTrackAtIndex(idx, true)` | `reaper.DeleteTrack(tr)` | `reaper.GetMediaTrackInfo_Value(tr, parm)` / `reaper.SetMediaTrackInfo_Value(tr, parm, val)` (`"D_VOL"` linear, `"D_PAN"` -1..1, `"B_MUTE"` 0/1, `"I_SOLO"` 0/1/2, `"I_FOLDERDEPTH"` 1=open,0=normal,-N=close, `"I_CUSTOMCOLOR"` `reaper.ColorToNative(r,g,b)|0x1000000`) | `local ok, s = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", val, is_set)`.
- **Items, Takes & Sources:** `reaper.CountTrackMediaItems(tr)` | `reaper.GetTrackMediaItem(tr, idx)` | `reaper.AddMediaItemToTrack(tr)` | `reaper.DeleteTrackMediaItem(tr, it)` | `reaper.SplitMediaItem(it, pos)` | `Get/SetMediaItemInfo_Value(it, parm[, val])` (`"D_POSITION"`, `"D_LENGTH"`, `"D_SNAPOFFSET"`, `"B_MUTE"`, `"D_FADEINLEN"`, `"D_FADEOUTLEN"`) | `reaper.GetActiveTake(it)` | `reaper.CountTakes(it)` | `reaper.GetTake(it, k)` | `reaper.AddTakeToMediaItem(it)` | `reaper.SetActiveTake(tk)` | `reaper.TakeIsMIDI(tk)` | `reaper.GetMediaItemTake_Source(tk)` | `reaper.GetMediaSourceType(src, "")` | `reaper.GetMediaSourceFileName(src, "")` | `Get/SetMediaItemTakeInfo_Value(tk, parm[, val])` (`"D_STARTOFFS"`, `"D_PLAYRATE"`, `"D_VOL"`).
- **MIDI (always PPQ!):** `local it = reaper.CreateNewMIDIItemInProj(tr, t0_sec, t1_sec, false)` | `local ppq = reaper.MIDI_GetPPQPosFromProjTime(tk, sec)` | `local sec = reaper.MIDI_GetProjTimeFromPPQPos(tk, ppq)` | `reaper.MIDI_InsertNote(tk, sel, muted, startppq, endppq, chan, pitch, vel, true)` -> call `reaper.MIDI_Sort(tk)` after edits | `local _, notes, ccs, syx = reaper.MIDI_CountEvts(tk)` | `local ok, sel, muted, sp, ep, ch, pitch, vel = reaper.MIDI_GetNote(tk, idx)` | `reaper.MIDI_InsertCC(tk, sel, muted, ppqpos, chanmsg, chan, msg2, msg3)`.
- **FX & Params:** `local fx = reaper.TrackFX_AddByName(tr, "VST: ReaEQ (Cockos)", false, -1)` (assert `fx >= 0`; built-ins: `ReaEQ`, `ReaComp`, `ReaLimit`, `ReaSynth`, `ReaVerbate`, or `"JS: effect_name"`) | `reaper.TrackFX_GetCount(tr)` | `local _, name = reaper.TrackFX_GetFXName(tr, fx, "")` | `reaper.TrackFX_GetNumParams(tr, fx)` | `local _, pn = reaper.TrackFX_GetParamName(tr, fx, p, "")` | `local _, fmt = reaper.TrackFX_GetFormattedParamValue(tr, fx, p, "")` | `reaper.TrackFX_GetParamNormalized(tr, fx, p)` / `reaper.TrackFX_SetParamNormalized(tr, fx, p, norm01)` (binary-search `norm01` against `GetFormattedParamValue` for exact dB/Hz!).
- **Envelopes:** `local env = reaper.GetTrackEnvelopeByName(tr, "Volume")` (to create on headless track: `reaper.SetOnlyTrackSelected(tr); reaper.Main_OnCommand(40406, 0)` — `40406`=Volume, `40407`=Pan, `40867`=Mute) | `local mode = reaper.GetEnvelopeScalingMode(env)` | `local raw = reaper.ScaleToEnvelopeMode(mode, linear)` / `reaper.ScaleFromEnvelopeMode(mode, raw)` | `reaper.InsertEnvelopePoint(env, time, raw, shape, tension, selected, true)` -> `reaper.Envelope_SortPoints(env)` | `local _, raw = reaper.Envelope_Evaluate(env, time, 0, 0)`.
- **Markers, Regions, Routing, Project:** `local _, nmk, nrgn = reaper.CountProjectMarkers(0)` | `local retval, isrgn, pos, rgnend, name, markrgnindexnumber = reaper.EnumProjectMarkers(i)` (`i` is `0..nmk+nrgn-1`; returns `0` when done) | `reaper.AddProjectMarker(0, isrgn_bool, pos, rgnend, name, wantidx)` | `reaper.SetProjectMarker4(0, idx, isrgn, pos, rgnend, name, 0, flags)` | `reaper.DeleteProjectMarker(0, idx, isrgn)` | `local si = reaper.CreateTrackSend(src_tr, dst_tr)` | `reaper.SetTrackSendInfo_Value(tr, 0, si, "D_VOL", lin)` (`"P_DESTTRACK"`, `"B_MUTE"`, `"I_SENDMODE"`) | `reaper.Master_GetTempo()` | `reaper.SetCurrentBPM(0, bpm, true)` | `reaper.GetSetProjectInfo(0, "RENDER_SRATE", 48000, true)` | `reaper.GetSetProjectInfo_String(0, "RENDER_FILE", dir, true)` | `reaper.Main_SaveProjectEx(0, abs_path, 0)`.

## 4. JSFX (EEL2) & Audio Data (`rac.media`)

- **JSFX is EEL2 (not Lua):** `desc:Name`, `slider1:0<-60,12,0.1>Gain (dB)`, `@init`, `@slider` (`gain = 10 ^ (slider1 / 20);`), `@sample` (`spl0 *= gain; spl1 *= gain;`, `srate`). EEL2 `function f(x) (...)` definitions are valid **only** inside `@init` (never inside `@sample`/`@slider`, which silences output!); control flow uses `cond ? a : b` and `while (cond) (...)`. Save custom `.jsfx` in `$RAC_REAPER_RESOURCE/Effects/`, render with `TOOL render project.rpp out.wav`, and verify audio.
- **Python Audio (`from rac.media import read_source, render, import_audio`):** `read_source(x)` -> `AudioData(samples=(frames,ch) float32, sample_rate=int, metadata)`. `render(rpp, work_dir=NEW_DIR, sample_rate=48000, channels=2, time_range=(t0,t1))` copies `Effects/` from `RAC_REAPER_RESOURCE`. `import_audio(rpp, abs_wav, work_dir=NEW_DIR, name=..., position=0)` writes saved RPP at `result.path`.
- **Direct Headless REAPER CLI:** `xvfb-run -a $RAC_REAPER_BIN -cfgfile $RAC_REAPER_RESOURCE/reaper.ini -nosplash -ignoreerrors project.rpp [script.lua]` or `-renderproject project.rpp` (`reaper.ini`: `audiodev=dummy, mode=0, audiocfgopen=0`; macOS: `-newinst ... -ApplePersistence NO`). `script.lua` is positional (no `-script`/`--version` flags).
