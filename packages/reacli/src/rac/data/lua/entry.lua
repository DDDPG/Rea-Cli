local RUN_DIR = os.getenv("RAC_RUN_DIR") or "/tmp"
local SAVE_AS = os.getenv("RAC_SAVE_AS"); if SAVE_AS == "" then SAVE_AS = nil end
local EXPECT_HASH = os.getenv("RAC_EXPECT_STATE_HASH"); if EXPECT_HASH == "" then EXPECT_HASH = nil end
local RUN = { t0 = reaper.time_precise(), log = {}, result = nil }
local JSON_NULL = setmetatable({}, { __tostring = function() return "null" end })
local JSON_EMPTY_OBJECT = setmetatable({}, { __tostring = function() return "{}" end })
_G.RAC_JSON_NULL, _G.RAC_JSON_EMPTY_OBJECT = JSON_NULL, JSON_EMPTY_OBJECT
local ESC = { ['"'] = '\\"', ['\\'] = '\\\\', ['\b'] = '\\b', ['\f'] = '\\f', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t' }

local function log(level, msg)
  RUN.log[#RUN.log + 1] = { t_ms = math.floor((reaper.time_precise() - RUN.t0) * 1000), level = tostring(level), msg = tostring(msg) }
end

local function encode_into(v, buf, seen)
  if v == JSON_NULL or v == nil then buf[#buf + 1] = "null"; return end
  if v == JSON_EMPTY_OBJECT then buf[#buf + 1] = "{}"; return end
  local t = type(v)
  if t == "boolean" then buf[#buf + 1] = v and "true" or "false"
  elseif t == "number" then buf[#buf + 1] = v ~= v and '"NaN"' or v == math.huge and '"Infinity"' or v == -math.huge and '"-Infinity"' or (tostring(v):gsub(",", "."))
  elseif t == "string" then buf[#buf + 1] = '"' .. v:gsub('[%z\1-\31\\"]', function(c) return ESC[c] or string.format('\\u%04x', c:byte()) end) .. '"'
  elseif t == "table" then
    if seen[v] then error("json_encode: circular table reference") end
    if next(v) == nil then buf[#buf + 1] = "[]"; return end
    seen[v] = true
    local n, is_arr = 0, true
    for k in pairs(v) do n = n + 1; if math.type(k) ~= "integer" or k < 1 then is_arr = false end end
    if is_arr then for i = 1, n do if v[i] == nil then is_arr = false; break end end end
    if is_arr then
      buf[#buf + 1] = "["
      for i = 1, n do if i > 1 then buf[#buf + 1] = "," end; encode_into(v[i], buf, seen) end
      buf[#buf + 1] = "]"
    else
      local keys, map = {}, {}
      for k, val in pairs(v) do
        local kt = type(k)
        if kt ~= "string" and kt ~= "number" and kt ~= "boolean" then seen[v] = nil; error("json_encode: unsupported object key type: " .. kt) end
        local sk = kt == "number" and (tostring(k):gsub(",", ".")) or tostring(k)
        if map[sk] ~= nil then seen[v] = nil; error("json_encode: duplicate stringified key: " .. sk) end
        keys[#keys + 1], map[sk] = sk, val
      end
      table.sort(keys); buf[#buf + 1] = "{"
      for i = 1, #keys do if i > 1 then buf[#buf + 1] = "," end; encode_into(keys[i], buf, seen); buf[#buf + 1] = ":"; encode_into(map[keys[i]], buf, seen) end
      buf[#buf + 1] = "}"
    end
    seen[v] = nil
  else buf[#buf + 1] = '"' .. t .. ':unsupported"' end
end

local function json_encode(v) local b = {}; encode_into(v, b, {}); return table.concat(b) end
local function fnv1a(s) local h = 2166136261; for i = 1, #s do h = (h ~ s:byte(i)) * 16777619 & 0xFFFFFFFF end; return string.format("%08x", h) end
local function is_abs_path(p) return type(p) == "string" and (p:sub(1, 1) == "/" or p:match("^%a:[/\\]") ~= nil) end

local function track_content_digest(tr)
  local p = {}
  for j = 0, math.min(reaper.CountTrackMediaItems(tr), 64) - 1 do
    local it = reaper.GetTrackMediaItem(tr, j)
    p[#p + 1] = string.format("I:%d:%.6f:%.6f:%d:%.6f:%.6f", j, reaper.GetMediaItemInfo_Value(it, "D_POSITION"), reaper.GetMediaItemInfo_Value(it, "D_LENGTH"), math.floor(reaper.GetMediaItemInfo_Value(it, "B_MUTE")), reaper.GetMediaItemInfo_Value(it, "D_FADEINLEN"), reaper.GetMediaItemInfo_Value(it, "D_FADEOUTLEN"))
    local tk = reaper.GetActiveTake(it)
    if tk then
      local _, tn = reaper.GetSetMediaItemTakeInfo_String(tk, "P_NAME", "", false)
      local src = reaper.GetMediaItemTake_Source(tk)
      p[#p + 1] = string.format("T:%s:%s:%.6f:%.6f", tn, src and reaper.GetMediaSourceFileName(src, "") or "", reaper.GetMediaItemTakeInfo_Value(tk, "D_PLAYRATE"), reaper.GetMediaItemTakeInfo_Value(tk, "D_STARTOFFS"))
      if reaper.TakeIsMIDI(tk) then
        local _, notes, ccs, txts = reaper.MIDI_CountEvts(tk); p[#p + 1] = string.format("M:%d:%d:%d", notes, ccs, txts)
        for ni = 0, math.min(notes, 64) - 1 do local _, s, m, sp, ep, ch, pt, vl = reaper.MIDI_GetNote(tk, ni); p[#p + 1] = string.format("N:%d:%d:%d:%.3f:%.3f:%d:%d:%d", ni, s and 1 or 0, m and 1 or 0, sp, ep, ch, pt, vl) end
        for ci = 0, math.min(ccs, 64) - 1 do local _, s, m, ppq, msg, ch, m2, m3 = reaper.MIDI_GetCC(tk, ci); p[#p + 1] = string.format("C:%d:%d:%d:%.3f:%d:%d:%d:%d", ci, s and 1 or 0, m and 1 or 0, ppq, msg, ch, m2, m3) end
      end
    end
  end
  for fi = 0, math.min(reaper.TrackFX_GetCount(tr), 32) - 1 do
    local _, fn = reaper.TrackFX_GetFXName(tr, fi, ""); p[#p + 1] = string.format("F:%d:%s:%d:%d", fi, fn, reaper.TrackFX_GetEnabled(tr, fi) and 1 or 0, reaper.TrackFX_GetOffline(tr, fi) and 1 or 0)
    for pi = 0, math.min(reaper.TrackFX_GetNumParams(tr, fi), 32) - 1 do p[#p + 1] = string.format("P:%d:%.6f", pi, reaper.TrackFX_GetParamNormalized(tr, fi, pi)) end
  end
  for ei = 0, math.min(reaper.CountTrackEnvelopes(tr), 16) - 1 do
    local env = reaper.GetTrackEnvelope(tr, ei); local _, en = reaper.GetEnvelopeName(env); local npt = reaper.CountEnvelopePoints(env)
    p[#p + 1] = string.format("E:%d:%s:%d", ei, en, npt)
    for pi = 0, math.min(npt, 64) - 1 do local _, tm, vl, sh, tn, sl = reaper.GetEnvelopePoint(env, pi); p[#p + 1] = string.format("Q:%d:%.6f:%.6f:%d:%.4f:%d", pi, tm, vl, sh, tn, sl and 1 or 0) end
  end
  for si = 0, math.min(reaper.GetTrackNumSends(tr, 0), 32) - 1 do
    local dst = reaper.GetTrackSendInfo_Value(tr, 0, si, "P_DESTTRACK")
    p[#p + 1] = string.format("S:%d:%d:%.6f:%d", si, math.floor(dst and reaper.GetMediaTrackInfo_Value(dst, "IP_TRACKNUMBER") or 0), reaper.GetTrackSendInfo_Value(tr, 0, si, "D_VOL"), math.floor(reaper.GetTrackSendInfo_Value(tr, 0, si, "B_MUTE")))
  end
  return fnv1a(table.concat(p, "|"))
end

local function collect_state()
  local tracks, n = {}, reaper.CountTracks(0)
  for i = 0, math.min(n, 50) - 1 do
    local tr = reaper.GetTrack(0, i); local _, name = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
    tracks[#tracks + 1] = { index = i, name = name, n_items = reaper.CountTrackMediaItems(tr), n_fx = reaper.TrackFX_GetCount(tr), n_envelopes = reaper.CountTrackEnvelopes(tr), n_sends = reaper.GetTrackNumSends(tr, 0), volume = reaper.GetMediaTrackInfo_Value(tr, "D_VOL"), pan = reaper.GetMediaTrackInfo_Value(tr, "D_PAN"), color = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_CUSTOMCOLOR")), mute = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1, solo = reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0, content_hash = track_content_digest(tr) }
  end
  local _, projfn = reaper.EnumProjects(-1, "")
  local markers, _, nmk, nrgn = {}, reaper.CountProjectMarkers(0)
  for i = 0, math.min(nmk + nrgn, 50) - 1 do
    local _, isrgn, pos, rgnend, name, midx = reaper.EnumProjectMarkers(i)
    markers[#markers + 1] = { index = midx, pos = pos, name = name, is_region = isrgn, region_end = isrgn and rgnend or JSON_NULL }
  end
  local _, rf = reaper.GetSetProjectInfo_String(0, "RENDER_FILE", "", false)
  local _, rp = reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "", false)
  local _, rfmt = reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", "", false)
  local ls, le = reaper.GetSet_LoopTimeRange(false, false, 0, 0, false)
  local rsig = { rf, rp, rfmt, string.format("%.6f:%.6f", ls, le) }
  for _, k in ipairs({ "RENDER_BOUNDSFLAG", "RENDER_CHANNELS", "RENDER_SRATE", "RENDER_STARTPOS", "RENDER_ENDPOS", "RENDER_TAILFLAG", "RENDER_TAILMS", "RENDER_DITHER" }) do rsig[#rsig + 1] = tostring(reaper.GetSetProjectInfo(0, k, 0, false)) end
  return { project_path = projfn, tempo = reaper.Master_GetTempo(), track_count = n, tracks_summary = tracks, tracks_truncated = n > 50, marker_count = nmk, region_count = nrgn, markers = markers, markers_truncated = (nmk + nrgn) > 50, cursor_pos = reaper.GetCursorPosition(), notes_hash = fnv1a(reaper.GetSetProjectNotes(0, false, "")), render_hash = fnv1a(table.concat(rsig, "|")), master_hash = track_content_digest(reaper.GetMasterTrack(0)), dirty = reaper.IsProjectDirty(0) == 1 }
end

local function body()
  log("info", "entry.lua template running")
end

local ok, err = pcall(body)

local state = collect_state()
local hash_state = {}; for k, v in pairs(state) do if k ~= "project_path" and k ~= "dirty" then hash_state[k] = v end end
local state_hash, save_field = fnv1a(json_encode(hash_state)), JSON_NULL
if SAVE_AS ~= nil and ok then
  if not is_abs_path(SAVE_AS) then
    save_field = { saved = false, path = SAVE_AS, error = "RAC_SAVE_AS must be an absolute path" }; ok, err = false, save_field.error
  else
    local tmp = SAVE_AS .. ".racpart_" .. tostring(math.floor(reaper.time_precise() * 1000)); os.remove(tmp)
    local ok_s, s_err = pcall(reaper.Main_SaveProjectEx, 0, tmp, 4)
    local fc = io.open(tmp, "r"); local ex = fc ~= nil; if fc then fc:close() end
    local ren = ok_s and ex and (os.rename(tmp, SAVE_AS) == true)
    if ok_s and ex and not ren then os.remove(tmp) end
    local saved = ok_s and ex and ren
    save_field = { saved = saved, path = SAVE_AS, error = saved and JSON_NULL or tostring((not ok_s and s_err) or (not ex and "temp save target not produced (save silently failed)") or (not ren and "rename to final path failed") or "unknown save failure") }
    if not saved then ok, err = false, save_field.error end
  end
end

local err_field = ok and JSON_NULL or { class = save_field ~= JSON_NULL and "save" or "lua_runtime", message = tostring(err), retriable = false, lua_traceback = save_field ~= JSON_NULL and JSON_NULL or debug.traceback(tostring(err)) }
local reason = ok and ((EXPECT_HASH and EXPECT_HASH == state_hash) and "completed_noop" or "completed") or (save_field ~= JSON_NULL and "save_failed" or "lua_error")
local proof = { status = ok and "ok" or "error", reason_code = reason, duration_ms = math.floor((reaper.time_precise() - RUN.t0) * 1000), log = RUN.log, state = state, state_hash = state_hash, result = RUN.result == nil and JSON_NULL or RUN.result, save = save_field, error = err_field }
local ok_enc, payload = pcall(json_encode, proof)
if not ok_enc then
  proof.status, proof.reason_code, proof.result = "error", "lua_error", JSON_NULL
  proof.error = { class = "lua_runtime", message = tostring(payload), retriable = false, lua_traceback = JSON_NULL }; payload = json_encode(proof)
end
local function wf(p, d) local f = io.open(p, "w"); if f then f:write(d); f:flush(); f:close(); return true end; return false end
local pf, pt = RUN_DIR .. "/proof.json", RUN_DIR .. "/proof.json.tmp"
if not (wf(pt, payload) and os.rename(pt, pf)) then os.remove(pt); wf(pf, payload) end
pcall(reaper.Main_openProject, "noprompt:"); reaper.Main_OnCommand(40004, 0)
