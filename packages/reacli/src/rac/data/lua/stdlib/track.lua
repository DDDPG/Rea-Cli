std_track = std_track or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _is_int(x)
  return type(x) == "number" and math.type(x) == "integer"
end

local function _get(idx)
  if not _is_int(idx) or idx < 0 then return nil end
  local tr = reaper.GetTrack(0, idx)
  if not tr then return nil end
  return tr
end

function std_track.count()
  return { ok = true, value = reaper.CountTracks(0) }
end

function std_track.get_info(idx, log)
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local _, name = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
  return {
    ok = true,
    value = {
      index = idx,
      name = name,
      volume = reaper.GetMediaTrackInfo_Value(tr, "D_VOL"),
      pan = reaper.GetMediaTrackInfo_Value(tr, "D_PAN"),
      mute = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1,
      solo = reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0,
      n_items = reaper.CountTrackMediaItems(tr),
      guid = reaper.GetTrackGUID(tr),
    },
  }
end

function std_track.list_all(log)
  local out = {}
  for i = 0, reaper.CountTracks(0) - 1 do
    local info = std_track.get_info(i)
    if info.ok then out[#out + 1] = info.value end
  end
  return { ok = true, value = out }
end

function std_track.create(idx, name, log)
  local n_tracks = reaper.CountTracks(0)
  if not _is_int(idx) or idx < 0 or idx > n_tracks then
    return { ok = false, reason = "blocked:track_index_out_of_range" }
  end
  if name ~= nil and type(name) ~= "string" then
    return { ok = false, reason = "blocked:invalid_track_name" }
  end
  if name and name ~= "" then
    for i = 0, n_tracks - 1 do
      local _, n = reaper.GetSetMediaTrackInfo_String(reaper.GetTrack(0, i), "P_NAME", "", false)
      if n == name then
        _log(log, "info", "track.create: found existing name=" .. name .. " at " .. i)
        return {
          ok = true,
          value = { existed = true, index = i },
          affected = { { kind = "track", index = i } },
        }
      end
    end
  end
  reaper.InsertTrackAtIndex(idx, true)
  local tr = reaper.GetTrack(0, idx)
  if not tr then
    return { ok = false, reason = "blocked:track_create_failed" }
  end
  if name and name ~= "" then
    reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", name, true)
  end
  _log(log, "info", "track.create idx=" .. idx .. " name=" .. tostring(name))
  return {
    ok = true,
    value = { existed = false, index = idx },
    affected = { { kind = "track", index = idx } },
  }
end

function std_track.delete(idx, log)
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  reaper.DeleteTrack(tr)
  _log(log, "info", "track.delete idx=" .. idx)
  return { ok = true, affected = { { kind = "track", index = idx } } }
end

function std_track.set_name(idx, name, log)
  if type(name) ~= "string" then
    return { ok = false, reason = "blocked:invalid_track_name" }
  end
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", name, true)
  _log(log, "info", "track.set_name idx=" .. idx .. " -> " .. name)
  return { ok = true, affected = { { kind = "track", index = idx } } }
end

function std_track.set_volume_db(idx, db, log)
  if not _finite(db) or db > 120 then
    return { ok = false, reason = "blocked:volume_db_out_of_range" }
  end
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local linear = db <= -150 and 0.0 or (10 ^ (db / 20))
  reaper.SetMediaTrackInfo_Value(tr, "D_VOL", linear)
  _log(log, "info", string.format("track.set_volume_db idx=%d -> %.2fdB (%.6f linear)", idx, db, linear))
  return {
    ok = true,
    value = { linear = linear },
    affected = { { kind = "track", index = idx } },
  }
end

function std_track.set_pan(idx, pan, log)
  if not _finite(pan) or pan < -1 or pan > 1 then
    return { ok = false, reason = "blocked:pan_out_of_range" }
  end
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  reaper.SetMediaTrackInfo_Value(tr, "D_PAN", pan)
  _log(log, "info", "track.set_pan idx=" .. idx .. " -> " .. pan)
  return { ok = true, affected = { { kind = "track", index = idx } } }
end

function std_track.set_mute(idx, muted, log)
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  reaper.SetMediaTrackInfo_Value(tr, "B_MUTE", muted and 1 or 0)
  _log(log, "info", "track.set_mute idx=" .. idx .. " -> " .. tostring(muted))
  return { ok = true, affected = { { kind = "track", index = idx } } }
end

function std_track.set_solo(idx, soloed, log)
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  reaper.SetMediaTrackInfo_Value(tr, "I_SOLO", soloed and 1 or 0)
  _log(log, "info", "track.set_solo idx=" .. idx .. " -> " .. tostring(soloed))
  return { ok = true, affected = { { kind = "track", index = idx } } }
end

function std_track.set_color(idx, r, g, b, log)
  if not (_is_int(r) and _is_int(g) and _is_int(b)) or r < 0 or r > 255 or g < 0 or g > 255 or b < 0 or b > 255 then
    return { ok = false, reason = "blocked:color_out_of_range" }
  end
  local tr = _get(idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local native = reaper.ColorToNative(r, g, b) | 0x1000000
  reaper.SetMediaTrackInfo_Value(tr, "I_CUSTOMCOLOR", native)
  _log(log, "info", "track.set_color idx=" .. idx)
  return { ok = true, affected = { { kind = "track", index = idx } } }
end
