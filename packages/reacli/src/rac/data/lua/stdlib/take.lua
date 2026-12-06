std_take = std_take or {}
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end
local function _get(ti, ii) local tr = (_int(ti) and ti >= 0 and _int(ii) and ii >= 0) and reaper.GetTrack(0, ti) or nil; local it = tr and reaper.GetTrackMediaItem(tr, ii) or nil; return it and reaper.GetActiveTake(it) or nil end

function std_take.source_info(ti, ii, log)
  local tk = _get(ti, ii); if not tk then return _bad("take_not_found") end
  local src = reaper.GetMediaItemTake_Source(tk); if not src then return _bad("source_not_found") end
  local _, name = reaper.GetSetMediaItemTakeInfo_String(tk, "P_NAME", "", false); local len, is_qn = reaper.GetMediaSourceLength(src)
  return { ok = true, value = { name = name, file = reaper.GetMediaSourceFileName(src, ""), type = reaper.GetMediaSourceType(src, ""), length = len, length_is_qn = is_qn == true, samplerate = reaper.GetMediaSourceSampleRate(src), channels = reaper.GetMediaSourceNumChannels(src), playrate = reaper.GetMediaItemTakeInfo_Value(tk, "D_PLAYRATE"), start_offset = reaper.GetMediaItemTakeInfo_Value(tk, "D_STARTOFFS") } }
end

function std_take.set_name(ti, ii, name, log)
  if type(name) ~= "string" then return _bad("invalid_take_name") end
  local tk = _get(ti, ii); if not tk then return _bad("take_not_found") end
  reaper.GetSetMediaItemTakeInfo_String(tk, "P_NAME", name, true); return { ok = true, affected = { { kind = "take", track = ti, item = ii } } }
end

function std_take.set_rate(ti, ii, rate, log)
  if not _fin(rate) or rate <= 0 then return _bad("rate_nonpositive") end
  local tk = _get(ti, ii); if not tk then return _bad("take_not_found") end
  reaper.SetMediaItemTakeInfo_Value(tk, "D_PLAYRATE", rate); return { ok = true, affected = { { kind = "take", track = ti, item = ii } } }
end

function std_take.set_start_offset(ti, ii, offset, log)
  if not _fin(offset) then return _bad("invalid_start_offset") end
  local tk = _get(ti, ii); if not tk then return _bad("take_not_found") end
  reaper.SetMediaItemTakeInfo_Value(tk, "D_STARTOFFS", offset); return { ok = true, affected = { { kind = "take", track = ti, item = ii } } }
end
