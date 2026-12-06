local RUN_DIR = os.getenv("RAC_RUN_DIR") or "/tmp"
local SAVE_AS = os.getenv("RAC_SAVE_AS")
if SAVE_AS == "" then SAVE_AS = nil end
local EXPECT_HASH = os.getenv("RAC_EXPECT_STATE_HASH")
if EXPECT_HASH == "" then EXPECT_HASH = nil end
local RUN = { t0 = reaper.time_precise(), log = {}, result = nil }

local JSON_NULL = setmetatable({}, { __tostring = function() return "null" end })
local JSON_EMPTY_OBJECT = setmetatable({}, { __tostring = function() return "{}" end })
_G.RAC_JSON_NULL = JSON_NULL
_G.RAC_JSON_EMPTY_OBJECT = JSON_EMPTY_OBJECT

local function log(level, msg)
  RUN.log[#RUN.log + 1] = {
    t_ms = math.floor((reaper.time_precise() - RUN.t0) * 1000),
    level = tostring(level),
    msg = tostring(msg),
  }
end

local ESCAPE_MAP = {
  ['"'] = '\\"',
  ['\\'] = '\\\\',
  ['\b'] = '\\b',
  ['\f'] = '\\f',
  ['\n'] = '\\n',
  ['\r'] = '\\r',
  ['\t'] = '\\t',
}

local function encode_into(v, buf, seen)
  if v == JSON_NULL or v == nil then
    buf[#buf + 1] = "null"
    return
  end
  if v == JSON_EMPTY_OBJECT then
    buf[#buf + 1] = "{}"
    return
  end
  local t = type(v)
  if t == "boolean" then
    buf[#buf + 1] = v and "true" or "false"
  elseif t == "number" then
    if v ~= v then
      buf[#buf + 1] = '"NaN"'
    elseif v == math.huge then
      buf[#buf + 1] = '"Infinity"'
    elseif v == -math.huge then
      buf[#buf + 1] = '"-Infinity"'
    else
      local s = tostring(v):gsub(",", ".")
      buf[#buf + 1] = s
    end
  elseif t == "string" then
    local s = v:gsub('[%z\1-\31\\"]', function(c)
      return ESCAPE_MAP[c] or string.format('\\u%04x', c:byte())
    end)
    buf[#buf + 1] = '"' .. s .. '"'
  elseif t == "table" then
    if seen[v] then
      error("json_encode: circular table reference")
    end
    if next(v) == nil then
      buf[#buf + 1] = "[]"
      return
    end
    seen[v] = true
    local count = 0
    local is_array = true
    for k in pairs(v) do
      count = count + 1
      if math.type(k) ~= "integer" or k < 1 then
        is_array = false
      end
    end
    if is_array then
      for i = 1, count do
        if v[i] == nil then
          is_array = false
          break
        end
      end
    end
    if is_array then
      buf[#buf + 1] = "["
      for i = 1, count do
        if i > 1 then buf[#buf + 1] = "," end
        encode_into(v[i], buf, seen)
      end
      buf[#buf + 1] = "]"
    else
      local keys, map = {}, {}
      for k, val in pairs(v) do
        local kt = type(k)
        if kt ~= "string" and kt ~= "number" and kt ~= "boolean" then
          seen[v] = nil
          error("json_encode: unsupported object key type: " .. kt)
        end
        local sk = kt == "number" and tostring(k):gsub(",", ".") or tostring(k)
        if map[sk] ~= nil then
          seen[v] = nil
          error("json_encode: duplicate stringified key: " .. sk)
        end
        keys[#keys + 1] = sk
        map[sk] = val
      end
      table.sort(keys)
      buf[#buf + 1] = "{"
      for i = 1, #keys do
        local k = keys[i]
        if i > 1 then buf[#buf + 1] = "," end
        encode_into(k, buf, seen)
        buf[#buf + 1] = ":"
        encode_into(map[k], buf, seen)
      end
      buf[#buf + 1] = "}"
    end
    seen[v] = nil
  else
    buf[#buf + 1] = '"' .. t .. ':unsupported"'
  end
end

local function json_encode(v)
  local buf = {}
  encode_into(v, buf, {})
  return table.concat(buf)
end

local function fnv1a(str)
  local hash = 2166136261
  for i = 1, #str do
    hash = (hash ~ str:byte(i)) * 16777619 & 0xFFFFFFFF
  end
  return string.format("%08x", hash)
end

local function is_abs_path(p)
  return type(p) == "string" and (p:sub(1, 1) == "/" or p:match("^%a:[/\\]") ~= nil)
end

local function track_content_digest(tr)
  local parts = {}
  local n_items = reaper.CountTrackMediaItems(tr)
  for j = 0, math.min(n_items, 64) - 1 do
    local it = reaper.GetTrackMediaItem(tr, j)
    parts[#parts + 1] = string.format(
      "I:%d:%.6f:%.6f:%d:%.6f:%.6f",
      j,
      reaper.GetMediaItemInfo_Value(it, "D_POSITION"),
      reaper.GetMediaItemInfo_Value(it, "D_LENGTH"),
      math.floor(reaper.GetMediaItemInfo_Value(it, "B_MUTE")),
      reaper.GetMediaItemInfo_Value(it, "D_FADEINLEN"),
      reaper.GetMediaItemInfo_Value(it, "D_FADEOUTLEN")
    )
    local take = reaper.GetActiveTake(it)
    if take then
      local _, tname = reaper.GetSetMediaItemTakeInfo_String(take, "P_NAME", "", false)
      local src = reaper.GetMediaItemTake_Source(take)
      local sfile = src and reaper.GetMediaSourceFileName(src, "") or ""
      parts[#parts + 1] = string.format(
        "T:%s:%s:%.6f:%.6f",
        tname,
        sfile,
        reaper.GetMediaItemTakeInfo_Value(take, "D_PLAYRATE"),
        reaper.GetMediaItemTakeInfo_Value(take, "D_STARTOFFS")
      )
      if reaper.TakeIsMIDI(take) then
        local _, notes, ccs, texts = reaper.MIDI_CountEvts(take)
        parts[#parts + 1] = string.format("M:%d:%d:%d", notes, ccs, texts)
        for ni = 0, math.min(notes, 64) - 1 do
          local _, sel, muted, sp, ep, ch, pitch, vel = reaper.MIDI_GetNote(take, ni)
          parts[#parts + 1] = string.format(
            "N:%d:%d:%d:%.3f:%.3f:%d:%d:%d",
            ni, sel and 1 or 0, muted and 1 or 0, sp, ep, ch, pitch, vel
          )
        end
        for ci = 0, math.min(ccs, 64) - 1 do
          local _, sel, muted, ppq, msg, ch, msg2, msg3 = reaper.MIDI_GetCC(take, ci)
          parts[#parts + 1] = string.format(
            "C:%d:%d:%d:%.3f:%d:%d:%d:%d",
            ci, sel and 1 or 0, muted and 1 or 0, ppq, msg, ch, msg2, msg3
          )
        end
      end
    end
  end
  local n_fx = reaper.TrackFX_GetCount(tr)
  for fi = 0, math.min(n_fx, 32) - 1 do
    local _, fxname = reaper.TrackFX_GetFXName(tr, fi, "")
    parts[#parts + 1] = string.format(
      "F:%d:%s:%d:%d",
      fi,
      fxname,
      reaper.TrackFX_GetEnabled(tr, fi) and 1 or 0,
      reaper.TrackFX_GetOffline(tr, fi) and 1 or 0
    )
    local np = reaper.TrackFX_GetNumParams(tr, fi)
    for pi = 0, math.min(np, 32) - 1 do
      local pv = reaper.TrackFX_GetParamNormalized(tr, fi, pi)
      parts[#parts + 1] = string.format("P:%d:%.6f", pi, pv)
    end
  end
  local n_env = reaper.CountTrackEnvelopes(tr)
  for ei = 0, math.min(n_env, 16) - 1 do
    local env = reaper.GetTrackEnvelope(tr, ei)
    local _, ename = reaper.GetEnvelopeName(env)
    local npt = reaper.CountEnvelopePoints(env)
    parts[#parts + 1] = string.format("E:%d:%s:%d", ei, ename, npt)
    for pi = 0, math.min(npt, 64) - 1 do
      local _, pt_time, pt_val, pt_shape, pt_tens, pt_sel = reaper.GetEnvelopePoint(env, pi)
      parts[#parts + 1] = string.format(
        "Q:%d:%.6f:%.6f:%d:%.4f:%d",
        pi, pt_time, pt_val, pt_shape, pt_tens, pt_sel and 1 or 0
      )
    end
  end
  local n_sends = reaper.GetTrackNumSends(tr, 0)
  for si = 0, math.min(n_sends, 32) - 1 do
    local dst = reaper.GetTrackSendInfo_Value(tr, 0, si, "P_DESTTRACK")
    local dst_num = dst and reaper.GetMediaTrackInfo_Value(dst, "IP_TRACKNUMBER") or 0
    parts[#parts + 1] = string.format(
      "S:%d:%d:%.6f:%d",
      si,
      math.floor(dst_num),
      reaper.GetTrackSendInfo_Value(tr, 0, si, "D_VOL"),
      math.floor(reaper.GetTrackSendInfo_Value(tr, 0, si, "B_MUTE"))
    )
  end
  return fnv1a(table.concat(parts, "|"))
end

local function collect_state()
  local tracks, n = {}, reaper.CountTracks(0)
  for i = 0, math.min(n, 50) - 1 do
    local tr = reaper.GetTrack(0, i)
    local _, name = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
    tracks[#tracks + 1] = {
      index = i,
      name = name,
      n_items = reaper.CountTrackMediaItems(tr),
      n_fx = reaper.TrackFX_GetCount(tr),
      n_envelopes = reaper.CountTrackEnvelopes(tr),
      n_sends = reaper.GetTrackNumSends(tr, 0),
      volume = reaper.GetMediaTrackInfo_Value(tr, "D_VOL"),
      pan = reaper.GetMediaTrackInfo_Value(tr, "D_PAN"),
      color = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_CUSTOMCOLOR")),
      mute = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1,
      solo = reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0,
      content_hash = track_content_digest(tr),
    }
  end
  local _, projfn = reaper.EnumProjects(-1, "")
  local markers = {}
  local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  local n_total = nmk + nrgn
  for i = 0, math.min(n_total, 50) - 1 do
    local _, isrgn, pos, rgnend, name, midx = reaper.EnumProjectMarkers(i)
    markers[#markers + 1] = {
      index = midx,
      pos = pos,
      name = name,
      is_region = isrgn,
      region_end = isrgn and rgnend or JSON_NULL,
    }
  end
  local _, rfile = reaper.GetSetProjectInfo_String(0, "RENDER_FILE", "", false)
  local _, rpat = reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "", false)
  local _, rfmt = reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", "", false)
  local loop_s, loop_e = reaper.GetSet_LoopTimeRange(false, false, 0, 0, false)
  local render_sig = table.concat({
    tostring(reaper.GetSetProjectInfo(0, "RENDER_BOUNDSFLAG", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_CHANNELS", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_SRATE", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_STARTPOS", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_ENDPOS", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_TAILFLAG", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_TAILMS", 0, false)),
    tostring(reaper.GetSetProjectInfo(0, "RENDER_DITHER", 0, false)),
    rfile,
    rpat,
    rfmt,
    string.format("%.6f:%.6f", loop_s, loop_e),
  }, "|")
  local notes = reaper.GetSetProjectNotes(0, false, "")
  local master_fx = track_content_digest(reaper.GetMasterTrack(0))
  return {
    project_path = projfn,
    tempo = reaper.Master_GetTempo(),
    track_count = n,
    tracks_summary = tracks,
    tracks_truncated = n > 50,
    marker_count = nmk,
    region_count = nrgn,
    markers = markers,
    markers_truncated = n_total > 50,
    cursor_pos = reaper.GetCursorPosition(),
    notes_hash = fnv1a(notes),
    render_hash = fnv1a(render_sig),
    master_hash = master_fx,
    dirty = reaper.IsProjectDirty(0) == 1,
  }
end

local function body()
  log("info", "entry.lua template running")
end

local ok, err = pcall(body)

local state = collect_state()
local hash_state = {}
for k, v in pairs(state) do
  if k ~= "project_path" and k ~= "dirty" then hash_state[k] = v end
end
local state_hash = fnv1a(json_encode(hash_state))

local save_field = JSON_NULL
if SAVE_AS ~= nil and ok then
  if not is_abs_path(SAVE_AS) then
    save_field = {
      saved = false,
      path = SAVE_AS,
      error = "RAC_SAVE_AS must be an absolute path",
    }
    ok = false
    err = save_field.error
  else
    local tmp = SAVE_AS .. ".racpart_" .. tostring(math.floor(reaper.time_precise() * 1000))
    os.remove(tmp)
    local ok_save, save_err = pcall(reaper.Main_SaveProjectEx, 0, tmp, 4)
    local fcheck = io.open(tmp, "r")
    local tmp_exists = fcheck ~= nil
    if fcheck then fcheck:close() end
    local renamed = false
    if ok_save and tmp_exists then
      renamed = os.rename(tmp, SAVE_AS) == true
      if not renamed then
        os.remove(tmp)
      end
    end
    local saved = ok_save and tmp_exists and renamed
    save_field = {
      saved = saved,
      path = SAVE_AS,
      error = saved and JSON_NULL or tostring(
        (not ok_save and save_err)
        or (not tmp_exists and "temp save target not produced (save silently failed)")
        or (not renamed and "rename to final path failed")
        or "unknown save failure"
      ),
    }
    if not saved then
      ok = false
      err = save_field.error
    end
  end
end

local err_field = JSON_NULL
if not ok then
  err_field = {
    class = save_field ~= JSON_NULL and "save" or "lua_runtime",
    message = tostring(err),
    retriable = false,
    lua_traceback = save_field ~= JSON_NULL and JSON_NULL or debug.traceback(tostring(err)),
  }
end

local reason
if ok then
  reason = (EXPECT_HASH and EXPECT_HASH == state_hash) and "completed_noop" or "completed"
elseif save_field ~= JSON_NULL then
  reason = "save_failed"
else
  reason = "lua_error"
end

local duration = math.floor((reaper.time_precise() - RUN.t0) * 1000)
local result_field = RUN.result
if result_field == nil then
  result_field = JSON_NULL
end

local proof = {
  status = ok and "ok" or "error",
  reason_code = reason,
  duration_ms = duration,
  log = RUN.log,
  state = state,
  state_hash = state_hash,
  result = result_field,
  save = save_field,
  error = err_field,
}

local ok_enc, payload = pcall(json_encode, proof)
if not ok_enc then
  proof.status = "error"
  proof.reason_code = "lua_error"
  proof.result = JSON_NULL
  proof.error = {
    class = "lua_runtime",
    message = tostring(payload),
    retriable = false,
    lua_traceback = JSON_NULL,
  }
  payload = json_encode(proof)
end

local proof_final = RUN_DIR .. "/proof.json"
local proof_tmp = proof_final .. ".tmp"
local f = io.open(proof_tmp, "w")
if f then
  f:write(payload)
  f:flush()
  f:close()
  if not os.rename(proof_tmp, proof_final) then
    os.remove(proof_tmp)
    local fb = io.open(proof_final, "w")
    if fb then
      fb:write(payload)
      fb:flush()
      fb:close()
    end
  end
else
  local fb = io.open(proof_final, "w")
  if fb then
    fb:write(payload)
    fb:flush()
    fb:close()
  end
end

pcall(reaper.Main_openProject, "noprompt:")
reaper.Main_OnCommand(40004, 0)
