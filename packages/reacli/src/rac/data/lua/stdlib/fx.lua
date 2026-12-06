std_fx = std_fx or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end
local function _tr(idx) return (_int(idx) and idx >= 0) and reaper.GetTrack(0, idx) or nil end
local function _tr_fx(ti, fi) local tr = _tr(ti); if not tr then return nil, _bad("no_track_at_index") end; if not _int(fi) or fi < 0 or reaper.TrackFX_GetCount(tr) <= fi then return nil, _bad("fx_index_out_of_range") end; return tr, nil end

function std_fx.add_by_name(ti, fx_name, log)
  local tr = _tr(ti); if not tr then return _bad("no_track_at_index") end
  if type(fx_name) ~= "string" or fx_name == "" then return _bad("fx_not_found") end
  local ex = reaper.TrackFX_AddByName(tr, fx_name, false, 0); if ex < 0 then ex = reaper.TrackFX_GetByName(tr, fx_name, false) end
  if ex >= 0 then _log(log, "info", "fx.add_by_name: found existing " .. fx_name .. " at fx[" .. ex .. "]"); return { ok = true, value = { fx_index = ex, existed = true }, affected = { { kind = "fx", track = ti, fx = ex } } } end
  local idx = reaper.TrackFX_AddByName(tr, fx_name, false, -1); if idx < 0 then return _bad("fx_not_found") end
  _log(log, "info", "fx.add_by_name track=" .. ti .. " " .. fx_name .. " -> fx[" .. idx .. "]"); return { ok = true, value = { fx_index = idx, existed = false }, affected = { { kind = "fx", track = ti, fx = idx } } }
end

function std_fx.probe(ti, log)
  local tr = _tr(ti); if not tr then return _bad("no_track_at_index") end
  local chain = {}
  for i = 0, reaper.TrackFX_GetCount(tr) - 1 do
    local _, name = reaper.TrackFX_GetFXName(tr, i, ""); local params = {}
    for p = 0, reaper.TrackFX_GetNumParams(tr, i) - 1 do local _, pn = reaper.TrackFX_GetParamName(tr, i, p, ""); local v, mn, mx = reaper.TrackFX_GetParam(tr, i, p); params[#params + 1] = { index = p, name = pn, value = v, min = mn, max = mx } end
    chain[#chain + 1] = { index = i, name = name, enabled = reaper.TrackFX_GetEnabled(tr, i), offline = reaper.TrackFX_GetOffline(tr, i), params = params }
  end
  return { ok = true, value = chain }
end

function std_fx.set_param_normalized(ti, fi, pi, norm, log)
  local tr, err = _tr_fx(ti, fi); if not tr then return err end
  if not _int(pi) or pi < 0 or reaper.TrackFX_GetNumParams(tr, fi) <= pi then return _bad("param_index_out_of_range") end
  if not _fin(norm) or norm < 0 or norm > 1 then return _bad("norm_out_of_range") end
  if not reaper.TrackFX_SetParamNormalized(tr, fi, pi, norm) then return _bad("set_param_failed") end
  _log(log, "info", "fx.set_param_normalized [" .. ti .. "," .. fi .. "," .. pi .. "] -> " .. norm); return { ok = true, affected = { { kind = "fx", track = ti, fx = fi } } }
end

function std_fx.set_enabled(ti, fi, enabled, log)
  local tr, err = _tr_fx(ti, fi); if not tr then return err end
  reaper.TrackFX_SetEnabled(tr, fi, enabled == true); _log(log, "info", "fx.set_enabled [" .. ti .. "," .. fi .. "] -> " .. tostring(enabled)); return { ok = true, affected = { { kind = "fx", track = ti, fx = fi } } }
end

function std_fx.set_preset(ti, fi, preset_name, log)
  local tr, err = _tr_fx(ti, fi); if not tr then return err end
  if not reaper.TrackFX_SetPreset(tr, fi, preset_name) then return _bad("preset_not_found") end
  _log(log, "info", "fx.set_preset [" .. ti .. "," .. fi .. "] -> " .. preset_name); return { ok = true, affected = { { kind = "fx", track = ti, fx = fi } } }
end
