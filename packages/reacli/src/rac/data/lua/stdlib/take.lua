std_take = std_take or {}

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _is_int(x)
  return type(x) == "number" and math.type(x) == "integer"
end

local function _get(track_idx, item_idx)
  if not _is_int(track_idx) or track_idx < 0 or not _is_int(item_idx) or item_idx < 0 then
    return nil
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return nil end
  local it = reaper.GetTrackMediaItem(tr, item_idx)
  if not it then return nil end
  return reaper.GetActiveTake(it)
end

function std_take.source_info(track_idx, item_idx, log)
  local take = _get(track_idx, item_idx)
  if not take then return { ok = false, reason = "blocked:take_not_found" } end
  local src = reaper.GetMediaItemTake_Source(take)
  if not src then return { ok = false, reason = "blocked:source_not_found" } end
  local _, name = reaper.GetSetMediaItemTakeInfo_String(take, "P_NAME", "", false)
  local len, length_is_qn = reaper.GetMediaSourceLength(src)
  return {
    ok = true,
    value = {
      name = name,
      file = reaper.GetMediaSourceFileName(src, ""),
      type = reaper.GetMediaSourceType(src, ""),
      length = len,
      length_is_qn = length_is_qn == true,
      samplerate = reaper.GetMediaSourceSampleRate(src),
      channels = reaper.GetMediaSourceNumChannels(src),
      playrate = reaper.GetMediaItemTakeInfo_Value(take, "D_PLAYRATE"),
      start_offset = reaper.GetMediaItemTakeInfo_Value(take, "D_STARTOFFS"),
    },
  }
end

function std_take.set_name(track_idx, item_idx, name, log)
  if type(name) ~= "string" then
    return { ok = false, reason = "blocked:invalid_take_name" }
  end
  local take = _get(track_idx, item_idx)
  if not take then return { ok = false, reason = "blocked:take_not_found" } end
  reaper.GetSetMediaItemTakeInfo_String(take, "P_NAME", name, true)
  return { ok = true, affected = { { kind = "take", track = track_idx, item = item_idx } } }
end

function std_take.set_rate(track_idx, item_idx, rate, log)
  if not _finite(rate) or rate <= 0 then
    return { ok = false, reason = "blocked:rate_nonpositive" }
  end
  local take = _get(track_idx, item_idx)
  if not take then return { ok = false, reason = "blocked:take_not_found" } end
  reaper.SetMediaItemTakeInfo_Value(take, "D_PLAYRATE", rate)
  return { ok = true, affected = { { kind = "take", track = track_idx, item = item_idx } } }
end

function std_take.set_start_offset(track_idx, item_idx, offset, log)
  if not _finite(offset) then
    return { ok = false, reason = "blocked:invalid_start_offset" }
  end
  local take = _get(track_idx, item_idx)
  if not take then return { ok = false, reason = "blocked:take_not_found" } end
  reaper.SetMediaItemTakeInfo_Value(take, "D_STARTOFFS", offset)
  return { ok = true, affected = { { kind = "take", track = track_idx, item = item_idx } } }
end
