std_fx = std_fx or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _tr(idx)
  if type(idx) ~= "number" or math.type(idx) ~= "integer" or idx < 0 then
    return nil
  end
  return reaper.GetTrack(0, idx)
end

function std_fx.add_by_name(track_idx, fx_name, log)
  local tr = _tr(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if type(fx_name) ~= "string" or fx_name == "" then
    return { ok = false, reason = "blocked:fx_not_found" }
  end
  local existing = reaper.TrackFX_AddByName(tr, fx_name, false, 0)
  if existing < 0 then
    existing = reaper.TrackFX_GetByName(tr, fx_name, false)
  end
  if existing >= 0 then
    _log(log, "info", "fx.add_by_name: found existing " .. fx_name .. " at fx[" .. existing .. "]")
    return {
      ok = true,
      value = { fx_index = existing, existed = true },
      affected = { { kind = "fx", track = track_idx, fx = existing } },
    }
  end
  local idx = reaper.TrackFX_AddByName(tr, fx_name, false, -1)
  if idx < 0 then return { ok = false, reason = "blocked:fx_not_found" } end
  _log(log, "info", "fx.add_by_name track=" .. track_idx .. " " .. fx_name .. " -> fx[" .. idx .. "]")
  return {
    ok = true,
    value = { fx_index = idx, existed = false },
    affected = { { kind = "fx", track = track_idx, fx = idx } },
  }
end

function std_fx.probe(track_idx, log)
  local tr = _tr(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local chain = {}
  for i = 0, reaper.TrackFX_GetCount(tr) - 1 do
    local _, name = reaper.TrackFX_GetFXName(tr, i, "")
    local params = {}
    for p = 0, reaper.TrackFX_GetNumParams(tr, i) - 1 do
      local _, pname = reaper.TrackFX_GetParamName(tr, i, p, "")
      local val, minv, maxv = reaper.TrackFX_GetParam(tr, i, p)
      params[#params + 1] = { index = p, name = pname, value = val, min = minv, max = maxv }
    end
    chain[#chain + 1] = {
      index = i,
      name = name,
      enabled = reaper.TrackFX_GetEnabled(tr, i),
      offline = reaper.TrackFX_GetOffline(tr, i),
      params = params,
    }
  end
  return { ok = true, value = chain }
end

function std_fx.set_param_normalized(track_idx, fx_idx, param_idx, norm, log)
  local tr = _tr(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if type(fx_idx) ~= "number" or math.type(fx_idx) ~= "integer" or fx_idx < 0 or reaper.TrackFX_GetCount(tr) <= fx_idx then
    return { ok = false, reason = "blocked:fx_index_out_of_range" }
  end
  if type(param_idx) ~= "number" or math.type(param_idx) ~= "integer" or param_idx < 0 or reaper.TrackFX_GetNumParams(tr, fx_idx) <= param_idx then
    return { ok = false, reason = "blocked:param_index_out_of_range" }
  end
  if not _finite(norm) or norm < 0 or norm > 1 then
    return { ok = false, reason = "blocked:norm_out_of_range" }
  end
  if not reaper.TrackFX_SetParamNormalized(tr, fx_idx, param_idx, norm) then
    return { ok = false, reason = "blocked:set_param_failed" }
  end
  _log(log, "info", "fx.set_param_normalized [" .. track_idx .. "," .. fx_idx .. "," .. param_idx .. "] -> " .. norm)
  return { ok = true, affected = { { kind = "fx", track = track_idx, fx = fx_idx } } }
end

function std_fx.set_enabled(track_idx, fx_idx, enabled, log)
  local tr = _tr(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if type(fx_idx) ~= "number" or math.type(fx_idx) ~= "integer" or fx_idx < 0 or reaper.TrackFX_GetCount(tr) <= fx_idx then
    return { ok = false, reason = "blocked:fx_index_out_of_range" }
  end
  reaper.TrackFX_SetEnabled(tr, fx_idx, enabled == true)
  _log(log, "info", "fx.set_enabled [" .. track_idx .. "," .. fx_idx .. "] -> " .. tostring(enabled))
  return { ok = true, affected = { { kind = "fx", track = track_idx, fx = fx_idx } } }
end

function std_fx.set_preset(track_idx, fx_idx, preset_name, log)
  local tr = _tr(track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if type(fx_idx) ~= "number" or math.type(fx_idx) ~= "integer" or fx_idx < 0 or reaper.TrackFX_GetCount(tr) <= fx_idx then
    return { ok = false, reason = "blocked:fx_index_out_of_range" }
  end
  local okp = reaper.TrackFX_SetPreset(tr, fx_idx, preset_name)
  if not okp then return { ok = false, reason = "blocked:preset_not_found" } end
  _log(log, "info", "fx.set_preset [" .. track_idx .. "," .. fx_idx .. "] -> " .. preset_name)
  return { ok = true, affected = { { kind = "fx", track = track_idx, fx = fx_idx } } }
end
