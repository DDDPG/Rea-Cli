local RUN_DIR = os.getenv("RAC_RUN_DIR") or "/tmp"
local SAVE_AS = os.getenv("RAC_SAVE_AS")
local EXPECT_HASH = os.getenv("RAC_EXPECT_STATE_HASH")
local RUN = { t0 = reaper.time_precise(), log = {}, result = nil }

local JSON_NULL = setmetatable({}, { __tostring = function() return "null" end })
local JSON_EMPTY_OBJECT = setmetatable({}, { __tostring = function() return "{}" end })

local function log(level, msg)
  RUN.log[#RUN.log + 1] = {
    t_ms = math.floor((reaper.time_precise() - RUN.t0) * 1000),
    level = level, msg = tostring(msg),
  }
end

local function json_encode(v, buf)
  buf = buf or {}
  if v == JSON_NULL then
    buf[#buf + 1] = "null"
    return table.concat(buf)
  end
  if v == JSON_EMPTY_OBJECT then
    buf[#buf + 1] = "{}"
    return table.concat(buf)
  end
  local t = type(v)
  if t == "nil" then
    buf[#buf + 1] = "null"
  elseif t == "boolean" then
    buf[#buf + 1] = tostring(v)
  elseif t == "number" then
    if v ~= v then
      buf[#buf + 1] = '"NaN"'
    elseif v == math.huge then
      buf[#buf + 1] = '"Infinity"'
    elseif v == -math.huge then
      buf[#buf + 1] = '"-Infinity"'
    else
      buf[#buf + 1] = tostring(v)
    end
  elseif t == "string" then
    local s = v:gsub('[%z\1-\31\\"]', function(c)
      local m = { ['"'] = '\\"', ['\\'] = '\\\\', ['\n'] = '\\n',
                  ['\r'] = '\\r', ['\t'] = '\\t' }
      return m[c] or string.format('\\u%04x', c:byte())
    end)
    buf[#buf + 1] = '"' .. s .. '"'
  elseif t == "table" then
    local n = #v
    if n > 0 then
      buf[#buf + 1] = "["
      for i = 1, n do
        if i > 1 then buf[#buf + 1] = "," end
        json_encode(v[i], buf)
      end
      buf[#buf + 1] = "]"
    elseif next(v) == nil then
      buf[#buf + 1] = "[]"
    else
      local keys, map = {}, {}
      for k, val in pairs(v) do
        local sk = tostring(k)
        keys[#keys + 1] = sk
        map[sk] = val
      end
      table.sort(keys)
      buf[#buf + 1] = "{"
      for i, k in ipairs(keys) do
        if i > 1 then buf[#buf + 1] = "," end
        json_encode(k, buf)
        buf[#buf + 1] = ":"
        json_encode(map[k], buf)
      end
      buf[#buf + 1] = "}"
    end
  else
    buf[#buf + 1] = '"' .. t .. ':unsupported"'
  end
  return table.concat(buf)
end

local function fnv1a(str)
  local hash = 2166136261
  for i = 1, #str do
    hash = (hash ~ str:byte(i)) * 16777619 & 0xFFFFFFFF
  end
  return string.format("%08x", hash)
end

local function collect_state()
  local tracks, n = {}, reaper.CountTracks(0)
  for i = 0, math.min(n, 50) - 1 do
    local tr = reaper.GetTrack(0, i)
    local _, name = reaper.GetTrackName(tr)
    tracks[#tracks + 1] = {
      index = i, name = name,
      n_items = reaper.CountTrackMediaItems(tr),
      n_fx = reaper.TrackFX_GetCount(tr),
      volume = reaper.GetMediaTrackInfo_Value(tr, "D_VOL"),
      mute = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1,
    }
  end
  local _, projfn = reaper.EnumProjects(-1, "")
  local markers = {}
  local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  local n_total = nmk + nrgn
  for i = 0, math.min(n_total, 50) - 1 do
    local _, isrgn, pos, rgnend, name, midx = reaper.EnumProjectMarkers(i)
    markers[#markers + 1] = {
      index = midx, pos = pos, name = name,
      is_region = isrgn, region_end = isrgn and rgnend or JSON_NULL,
    }
  end
  return {
    project_path = projfn,
    track_count = n,
    tracks_summary = tracks,
    tracks_truncated = n > 50,
    marker_count = nmk,
    region_count = nrgn,
    markers = markers,
    markers_truncated = n_total > 50,
    cursor_pos = reaper.GetCursorPosition(),
    dirty = reaper.IsProjectDirty(0) == 1,
  }
end

local function body()
  reaper.InsertTrackAtIndex(0, true)
  local tr = reaper.GetTrack(0, 0)
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "smoke_vox", true)
  reaper.SetMediaTrackInfo_Value(tr, "D_VOL", 0.501187)
  reaper.AddProjectMarker(0, false, 30.0, 0.0, "冒烟marker", 1)
  RUN.result = { track = 0, marker_idx = 1 }
end

local ok, err = pcall(body)

local state = collect_state()
local hash_state = {}
for k, v in pairs(state) do
  if k ~= "project_path" and k ~= "dirty" then hash_state[k] = v end
end
local state_hash = fnv1a(json_encode(hash_state))

local save_field = JSON_NULL
if SAVE_AS and ok then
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
    saved = saved, path = SAVE_AS,
    error = saved and JSON_NULL or tostring(
      (not ok_save and save_err)
      or (not tmp_exists and "temp save target not produced (save silently failed)")
      or (not renamed and "rename to final path failed")
      or "unknown save failure"),
  }
  if not saved then
    ok = false
    err = save_field.error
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

local proof = {
  status = ok and "ok" or "error",
  reason_code = reason,
  duration_ms = duration,
  log = RUN.log,
  state = state,
  state_hash = state_hash,
  result = RUN.result or JSON_NULL,
  save = save_field,
  error = err_field,
}

local f = io.open(RUN_DIR .. "/proof.json", "w")
if f then
  f:write(json_encode(proof))
  f:close()
end

reaper.Main_OnCommand(40004, 0)
