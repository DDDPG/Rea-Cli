std_env = std_env or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end
local function _tr(idx) return (_int(idx) and idx >= 0) and reaper.GetTrack(0, idx) or nil end
local function _db2lin(db) return db <= -150 and 0.0 or (10 ^ (db / 20)) end
local ENV_ACTIONS, NON_DB_ENVS = { Volume = 40406, Pan = 40407, Mute = 40867 }, { Pan = true, Mute = true }
local function _resolve(ti, en) local tr = _tr(ti); if not tr then return nil, "no_track_at_index" end; local e = reaper.GetTrackEnvelopeByName(tr, en); return e, e and nil or "env_not_found" end

function std_env.get_or_create(ti, env_name, log)
  local tr = _tr(ti); if not tr then return _bad("no_track_at_index") end
  if type(env_name) ~= "string" or env_name == "" then return _bad("unknown_env_name") end
  local env = reaper.GetTrackEnvelopeByName(tr, env_name)
  if not env then
    local act = ENV_ACTIONS[env_name]; if not act then return _bad("unknown_env_name") end
    local sel = {}; for i = 0, reaper.CountSelectedTracks2(0, true) - 1 do sel[#sel + 1] = reaper.GetSelectedTrack2(0, i, true) end
    reaper.SetOnlyTrackSelected(tr); reaper.Main_OnCommand(act, 0); env = reaper.GetTrackEnvelopeByName(tr, env_name)
    reaper.Main_OnCommand(40297, 0); reaper.SetTrackSelected(reaper.GetMasterTrack(0), false); for _, t in ipairs(sel) do reaper.SetTrackSelected(t, true) end
  end
  if not env then return _bad("env_create_failed") end
  _log(log, "info", "env.get_or_create track=" .. ti .. " " .. env_name); return { ok = true, value = { track = ti, name = env_name } }
end

function std_env.set_points_db(ti, env_name, points, log)
  if NON_DB_ENVS[env_name] then return _bad("non_db_envelope") end
  if type(points) ~= "table" then return _bad("invalid_envelope_point") end
  for _, p in ipairs(points) do
    local s = type(p) == "table" and (p[3] == nil and 0 or p[3]) or nil
    if type(p) ~= "table" or not _fin(p[1]) or p[1] < 0 or not _fin(p[2]) or p[2] > 120 or not _int(s) or s < 0 or s > 5 then return _bad("invalid_envelope_point") end
  end
  local r = std_env.get_or_create(ti, env_name, log); if not r.ok then return r end
  local env, err = _resolve(ti, env_name); if not env then return _bad(err) end
  reaper.DeleteEnvelopePointRange(env, -1e9, 1e12); while reaper.CountEnvelopePoints(env) > 0 do reaper.DeleteEnvelopePointEx(env, -1, 0) end
  local sc = reaper.GetEnvelopeScalingMode(env); for _, p in ipairs(points) do reaper.InsertEnvelopePoint(env, p[1], reaper.ScaleToEnvelopeMode(sc, _db2lin(p[2])), p[3] or 0, 0, false, true) end
  reaper.Envelope_SortPoints(env); _log(log, "info", "env.set_points_db " .. env_name .. " n=" .. #points); return { ok = true, affected = { { kind = "envelope", track = ti, name = env_name } } }
end

function std_env.evaluate(ti, env_name, time, log)
  if not _fin(time) then return _bad("invalid_time") end
  local env, err = _resolve(ti, env_name); if not env then return _bad(err) end
  local _, raw = reaper.Envelope_Evaluate(env, time, 0, 0)
  if NON_DB_ENVS[env_name] then return { ok = true, value = { raw = raw, linear = raw, db = rawget(_G, "RAC_JSON_NULL") } } end
  local lin = reaper.ScaleFromEnvelopeMode(reaper.GetEnvelopeScalingMode(env), raw)
  return { ok = true, value = { raw = raw, linear = lin, db = lin > 0 and 20 * math.log(lin, 10) or -150.0 } }
end

function std_env.db_to_raw(ti, env_name, db, log)
  if NON_DB_ENVS[env_name] then return _bad("non_db_envelope") end
  if not _fin(db) or db > 120 then return _bad("invalid_db") end
  local env, err = _resolve(ti, env_name); if not env then return _bad(err) end
  return { ok = true, value = reaper.ScaleToEnvelopeMode(reaper.GetEnvelopeScalingMode(env), _db2lin(db)) }
end

function std_env.delete_range(ti, env_name, t1, t2, log)
  if not _fin(t1) or not _fin(t2) or t1 >= t2 then return _bad("invalid_time_range") end
  local env, err = _resolve(ti, env_name); if not env then return _bad(err) end
  reaper.DeleteEnvelopePointRange(env, t1, t2); _log(log, "info", "env.delete_range " .. env_name .. " [" .. t1 .. "," .. t2 .. "]"); return { ok = true, affected = { { kind = "envelope", track = ti, name = env_name } } }
end

function std_env.count_points(ti, env_name, log)
  local env, err = _resolve(ti, env_name); return env and { ok = true, value = reaper.CountEnvelopePoints(env) } or _bad(err)
end
