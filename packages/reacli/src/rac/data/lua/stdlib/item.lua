std_item = std_item or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end
local function _get(ti, ii) local tr = (_int(ti) and ti >= 0 and _int(ii) and ii >= 0) and reaper.GetTrack(0, ti) or nil; return tr and reaper.GetTrackMediaItem(tr, ii) or nil end
local function _find_idx(tr, target) for i = 0, reaper.CountTrackMediaItems(tr) - 1 do if reaper.GetTrackMediaItem(tr, i) == target then return i end end; return nil end
local function _aff(ti, ii) return { ok = true, affected = { { kind = "item", track = ti, item = ii } } } end

function std_item.get_info(ti, ii, log)
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  return { ok = true, value = { track = ti, item = ii, position = reaper.GetMediaItemInfo_Value(it, "D_POSITION"), length = reaper.GetMediaItemInfo_Value(it, "D_LENGTH"), mute = reaper.GetMediaItemInfo_Value(it, "B_MUTE") == 1, fade_in = reaper.GetMediaItemInfo_Value(it, "D_FADEINLEN"), fade_out = reaper.GetMediaItemInfo_Value(it, "D_FADEOUTLEN") } }
end

function std_item.set_position(ti, ii, pos, log)
  if not _fin(pos) or pos < 0 then return _bad("invalid_position") end
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  reaper.SetMediaItemInfo_Value(it, "D_POSITION", pos); _log(log, "info", "item.set_position [" .. ti .. "," .. ii .. "] -> " .. pos); return _aff(ti, ii)
end

function std_item.set_length(ti, ii, len, log)
  if not _fin(len) or len <= 0 then return _bad("length_nonpositive") end
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  reaper.SetMediaItemInfo_Value(it, "D_LENGTH", len); _log(log, "info", "item.set_length [" .. ti .. "," .. ii .. "] -> " .. len); return _aff(ti, ii)
end

function std_item.set_fade(ti, ii, fi, fo, log)
  if not _fin(fi) or not _fin(fo) or fi < 0 or fo < 0 then return _bad("invalid_fade") end
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  reaper.SetMediaItemInfo_Value(it, "D_FADEINLEN", fi); reaper.SetMediaItemInfo_Value(it, "D_FADEOUTLEN", fo)
  _log(log, "info", "item.set_fade [" .. ti .. "," .. ii .. "] in=" .. fi .. " out=" .. fo); return _aff(ti, ii)
end

function std_item.set_mute(ti, ii, muted, log)
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  reaper.SetMediaItemInfo_Value(it, "B_MUTE", muted and 1 or 0); _log(log, "info", "item.set_mute [" .. ti .. "," .. ii .. "] -> " .. tostring(muted)); return _aff(ti, ii)
end

function std_item.split_at(ti, ii, abs_time, log)
  if not _fin(abs_time) then return _bad("split_outside_item") end
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  local pos, len = reaper.GetMediaItemInfo_Value(it, "D_POSITION"), reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
  if abs_time <= pos or abs_time >= pos + len then return _bad("split_outside_item") end
  local right = reaper.SplitMediaItem(it, abs_time); if not right then return _bad("split_failed") end
  local tr = reaper.GetTrack(0, ti); local li = _find_idx(tr, it) or ii; local ri = _find_idx(tr, right) or (li + 1)
  _log(log, "info", "item.split_at [" .. ti .. "," .. ii .. "] @ " .. abs_time)
  return { ok = true, value = { right_item_index = ri }, affected = { { kind = "item", track = ti, item = li }, { kind = "item", track = ti, item = ri } } }
end

function std_item.delete(ti, ii, log)
  local it = _get(ti, ii); if not it then return _bad("item_not_found") end
  reaper.DeleteTrackMediaItem(reaper.GetTrack(0, ti), it); _log(log, "info", "item.delete [" .. ti .. "," .. ii .. "]"); return _aff(ti, ii)
end

function std_item.insert_media(ti, abs_path, abs_pos, log)
  if type(abs_path) ~= "string" or (abs_path:sub(1, 1) ~= "/" and not abs_path:match("^%a:[/\\]")) then return _bad("path_not_absolute") end
  if not _fin(abs_pos) or abs_pos < 0 then return _bad("invalid_position") end
  local want_base = abs_path:match("[^/\\]+$"); if not want_base or want_base == "" then return _bad("invalid_media_path") end
  local tr = (_int(ti) and ti >= 0) and reaper.GetTrack(0, ti) or nil; if not tr then return _bad("no_track_at_index") end
  local tsrc = reaper.PCM_Source_CreateFromFile(abs_path); local wlen = tsrc and reaper.GetMediaSourceLength(tsrc) or nil; if tsrc then reaper.PCM_Source_Destroy(tsrc) end
  local before, nb = {}, reaper.CountTrackMediaItems(tr)
  for i = 0, nb - 1 do
    local it = reaper.GetTrackMediaItem(tr, i); before[it] = true
    local tk = math.abs(reaper.GetMediaItemInfo_Value(it, "D_POSITION") - abs_pos) < 0.001 and reaper.GetActiveTake(it) or nil
    local src = (tk and not reaper.TakeIsMIDI(tk)) and reaper.GetMediaItemTake_Source(tk) or nil
    if (src and reaper.GetMediaSourceFileName(src, ""):match("[^/\\]+$")) == want_base and ((not wlen) or math.abs(reaper.GetMediaSourceLength(src) - wlen) < 0.001) then
      _log(log, "info", "item.insert_media: found existing at item[" .. i .. "]"); return { ok = true, value = { item_index = i, existed = true }, affected = { { kind = "item", track = ti, item = i } } }
    end
  end
  local cur, sel = reaper.GetCursorPosition(), {}
  for i = 0, reaper.CountSelectedTracks2(0, true) - 1 do sel[#sel + 1] = reaper.GetSelectedTrack2(0, i, true) end
  reaper.SetOnlyTrackSelected(tr); reaper.SetEditCurPos(abs_pos, false, false); reaper.InsertMedia(abs_path, 0)
  local na = reaper.CountTrackMediaItems(tr); reaper.SetEditCurPos(cur, false, false); reaper.Main_OnCommand(40297, 0); reaper.SetTrackSelected(reaper.GetMasterTrack(0), false)
  for _, t in ipairs(sel) do reaper.SetTrackSelected(t, true) end
  if na <= nb then return _bad("insert_media_failed") end
  local ni = na - 1; for i = 0, na - 1 do if not before[reaper.GetTrackMediaItem(tr, i)] then ni = i; break end end
  _log(log, "info", "item.insert_media track=" .. ti .. " @" .. abs_pos .. " " .. abs_path)
  return { ok = true, value = { item_index = ni, existed = false }, affected = { { kind = "item", track = ti, item = ni } } }
end

function std_item.list_on_track(ti, log)
  local tr = (_int(ti) and ti >= 0) and reaper.GetTrack(0, ti) or nil; if not tr then return _bad("no_track_at_index") end
  local out = {}; for i = 0, reaper.CountTrackMediaItems(tr) - 1 do local info = std_item.get_info(ti, i); if info.ok then out[#out + 1] = info.value end end
  return { ok = true, value = out }
end
