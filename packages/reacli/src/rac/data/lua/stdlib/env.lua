std_env = std_env or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local ENV_ACTIONS = { Volume = 40406, Pan = 40407, Mute = 40867 }
local NON_DB_ENVS = { Pan = true, Mute = true }

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _track(idx)
  if type(idx) ~= "number" or math.type(idx) ~= "integer" or idx < 0 then
    return nil
  end
  return reaper.GetTrack(0, idx)
end

local function _save_selected_tracks()
  local sel = {}
  local n = reaper.CountSelectedTracks2(0, true)
  for i = 0, n - 1 do
    sel[#sel + 1] = reaper.GetSelectedTrack2(0, i, true)
  end
  return sel
end

local function _restore_selected_tracks(sel)
  reaper.Main_OnCommand(40297, 0)
  reaper.SetTrackSelected(reaper.GetMasterTrack(0), false)
  for _, t in ipairs(sel) do
    reaper.SetTrackSelected(t, true)
  end
end

function std_env.get_or_create(track_idx, env_name, log)
  local tr = _track(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if type(env_name) ~= "string" or env_name == "" then
    return { ok = false, reason = "blocked:unknown_env_name" }
  end
  local env = reaper.GetTrackEnvelopeByName(tr, env_name)
  if not env then
    local action = ENV_ACTIONS[env_name]
    if not action then return { ok = false, reason = "blocked:unknown_env_name" } end
    local prev_sel = _save_selected_tracks()
    reaper.SetOnlyTrackSelected(tr)
    reaper.Main_OnCommand(action, 0)
    env = reaper.GetTrackEnvelopeByName(tr, env_name)
    _restore_selected_tracks(prev_sel)
  end
  if not env then return { ok = false, reason = "blocked:env_create_failed" } end
  _log(log, "info", "env.get_or_create track=" .. track_idx .. " " .. env_name)
  return { ok = true, value = { track = track_idx, name = env_name } }
end

local function _resolve(track_idx, env_name)
  local tr = _track(track_idx)
  if not tr then return nil end
  return reaper.GetTrackEnvelopeByName(tr, env_name)
end

local function _db_to_linear(db)
  if db <= -150 then return 0.0 end
  return 10 ^ (db / 20)
end

function std_env.set_points_db(track_idx, env_name, points, log)
  if NON_DB_ENVS[env_name] then
    return { ok = false, reason = "blocked:non_db_envelope" }
  end
  if type(points) ~= "table" then
    return { ok = false, reason = "blocked:invalid_envelope_point" }
  end
  for _, p in ipairs(points) do
    if type(p) ~= "table" then
      return { ok = false, reason = "blocked:invalid_envelope_point" }
    end
    local t, db, shape = p[1], p[2], p[3] == nil and 0 or p[3]
    if not _finite(t) or t < 0 or not _finite(db) or db > 120 then
      return { ok = false, reason = "blocked:invalid_envelope_point" }
    end
    if type(shape) ~= "number" or math.type(shape) ~= "integer" or shape < 0 or shape > 5 then
      return { ok = false, reason = "blocked:invalid_envelope_point" }
    end
  end
  local r = std_env.get_or_create(track_idx, env_name, log)
  if not r.ok then return r end
  local env = _resolve(track_idx, env_name)
  if not env then return { ok = false, reason = "blocked:env_not_found" } end
  reaper.DeleteEnvelopePointRange(env, -1e9, 1e12)
  while reaper.CountEnvelopePoints(env) > 0 do
    reaper.DeleteEnvelopePointEx(env, -1, 0)
  end
  local scaling = reaper.GetEnvelopeScalingMode(env)
  for _, p in ipairs(points) do
    local t, db, shape = p[1], p[2], p[3] or 0
    local val = reaper.ScaleToEnvelopeMode(scaling, _db_to_linear(db))
    reaper.InsertEnvelopePoint(env, t, val, shape, 0, false, true)
  end
  reaper.Envelope_SortPoints(env)
  _log(log, "info", "env.set_points_db " .. env_name .. " n=" .. #points)
  return { ok = true, affected = { { kind = "envelope", track = track_idx, name = env_name } } }
end

function std_env.evaluate(track_idx, env_name, time, log)
  if not _finite(time) then
    return { ok = false, reason = "blocked:invalid_time" }
  end
  local tr = _track(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local env = reaper.GetTrackEnvelopeByName(tr, env_name)
  if not env then return { ok = false, reason = "blocked:env_not_found" } end
  local _, raw = reaper.Envelope_Evaluate(env, time, 0, 0)
  if NON_DB_ENVS[env_name] then
    local null_v = rawget(_G, "RAC_JSON_NULL")
    return { ok = true, value = { raw = raw, linear = raw, db = null_v } }
  end
  local scaling = reaper.GetEnvelopeScalingMode(env)
  local linear = reaper.ScaleFromEnvelopeMode(scaling, raw)
  local db = linear > 0 and 20 * math.log(linear, 10) or -150.0
  return { ok = true, value = { raw = raw, linear = linear, db = db } }
end

function std_env.db_to_raw(track_idx, env_name, db, log)
  if NON_DB_ENVS[env_name] then
    return { ok = false, reason = "blocked:non_db_envelope" }
  end
  if not _finite(db) or db > 120 then
    return { ok = false, reason = "blocked:invalid_db" }
  end
  local tr = _track(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local env = reaper.GetTrackEnvelopeByName(tr, env_name)
  if not env then return { ok = false, reason = "blocked:env_not_found" } end
  local scaling = reaper.GetEnvelopeScalingMode(env)
  return { ok = true, value = reaper.ScaleToEnvelopeMode(scaling, _db_to_linear(db)) }
end

function std_env.delete_range(track_idx, env_name, t1, t2, log)
  if not _finite(t1) or not _finite(t2) or t1 >= t2 then
    return { ok = false, reason = "blocked:invalid_time_range" }
  end
  local tr = _track(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local env = reaper.GetTrackEnvelopeByName(tr, env_name)
  if not env then return { ok = false, reason = "blocked:env_not_found" } end
  reaper.DeleteEnvelopePointRange(env, t1, t2)
  _log(log, "info", "env.delete_range " .. env_name .. " [" .. t1 .. "," .. t2 .. "]")
  return { ok = true, affected = { { kind = "envelope", track = track_idx, name = env_name } } }
end

function std_env.count_points(track_idx, env_name, log)
  local tr = _track(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local env = reaper.GetTrackEnvelopeByName(tr, env_name)
  if not env then return { ok = false, reason = "blocked:env_not_found" } end
  return { ok = true, value = reaper.CountEnvelopePoints(env) }
end
