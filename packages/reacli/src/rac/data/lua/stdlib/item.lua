std_item = std_item or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _get(track_idx, item_idx)
  if type(track_idx) ~= "number" or math.type(track_idx) ~= "integer" or track_idx < 0 then
    return nil
  end
  if type(item_idx) ~= "number" or math.type(item_idx) ~= "integer" or item_idx < 0 then
    return nil
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return nil end
  return reaper.GetTrackMediaItem(tr, item_idx)
end

local function _find_item_index(tr, target)
  for i = 0, reaper.CountTrackMediaItems(tr) - 1 do
    if reaper.GetTrackMediaItem(tr, i) == target then
      return i
    end
  end
  return nil
end

function std_item.get_info(track_idx, item_idx, log)
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  return {
    ok = true,
    value = {
      track = track_idx,
      item = item_idx,
      position = reaper.GetMediaItemInfo_Value(it, "D_POSITION"),
      length = reaper.GetMediaItemInfo_Value(it, "D_LENGTH"),
      mute = reaper.GetMediaItemInfo_Value(it, "B_MUTE") == 1,
      fade_in = reaper.GetMediaItemInfo_Value(it, "D_FADEINLEN"),
      fade_out = reaper.GetMediaItemInfo_Value(it, "D_FADEOUTLEN"),
    },
  }
end

function std_item.set_position(track_idx, item_idx, pos, log)
  if not _finite(pos) or pos < 0 then
    return { ok = false, reason = "blocked:invalid_position" }
  end
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  reaper.SetMediaItemInfo_Value(it, "D_POSITION", pos)
  _log(log, "info", "item.set_position [" .. track_idx .. "," .. item_idx .. "] -> " .. pos)
  return { ok = true, affected = { { kind = "item", track = track_idx, item = item_idx } } }
end

function std_item.set_length(track_idx, item_idx, len, log)
  if not _finite(len) or len <= 0 then
    return { ok = false, reason = "blocked:length_nonpositive" }
  end
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  reaper.SetMediaItemInfo_Value(it, "D_LENGTH", len)
  _log(log, "info", "item.set_length [" .. track_idx .. "," .. item_idx .. "] -> " .. len)
  return { ok = true, affected = { { kind = "item", track = track_idx, item = item_idx } } }
end

function std_item.set_fade(track_idx, item_idx, fade_in, fade_out, log)
  if not _finite(fade_in) or not _finite(fade_out) or fade_in < 0 or fade_out < 0 then
    return { ok = false, reason = "blocked:invalid_fade" }
  end
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  reaper.SetMediaItemInfo_Value(it, "D_FADEINLEN", fade_in)
  reaper.SetMediaItemInfo_Value(it, "D_FADEOUTLEN", fade_out)
  _log(log, "info", "item.set_fade [" .. track_idx .. "," .. item_idx .. "] in=" .. fade_in .. " out=" .. fade_out)
  return { ok = true, affected = { { kind = "item", track = track_idx, item = item_idx } } }
end

function std_item.set_mute(track_idx, item_idx, muted, log)
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  reaper.SetMediaItemInfo_Value(it, "B_MUTE", muted and 1 or 0)
  _log(log, "info", "item.set_mute [" .. track_idx .. "," .. item_idx .. "] -> " .. tostring(muted))
  return { ok = true, affected = { { kind = "item", track = track_idx, item = item_idx } } }
end

function std_item.split_at(track_idx, item_idx, abs_time, log)
  if not _finite(abs_time) then
    return { ok = false, reason = "blocked:split_outside_item" }
  end
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
  local len = reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
  if abs_time <= pos or abs_time >= pos + len then
    return { ok = false, reason = "blocked:split_outside_item" }
  end
  local right = reaper.SplitMediaItem(it, abs_time)
  if not right then
    return { ok = false, reason = "blocked:split_failed" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  local left_idx = _find_item_index(tr, it) or item_idx
  local right_idx = _find_item_index(tr, right) or (left_idx + 1)
  _log(log, "info", "item.split_at [" .. track_idx .. "," .. item_idx .. "] @ " .. abs_time)
  return {
    ok = true,
    value = { right_item_index = right_idx },
    affected = {
      { kind = "item", track = track_idx, item = left_idx },
      { kind = "item", track = track_idx, item = right_idx },
    },
  }
end

function std_item.delete(track_idx, item_idx, log)
  local it = _get(track_idx, item_idx)
  if not it then return { ok = false, reason = "blocked:item_not_found" } end
  local tr = reaper.GetTrack(0, track_idx)
  reaper.DeleteTrackMediaItem(tr, it)
  _log(log, "info", "item.delete [" .. track_idx .. "," .. item_idx .. "]")
  return { ok = true, affected = { { kind = "item", track = track_idx, item = item_idx } } }
end

function std_item.insert_media(track_idx, abs_path, abs_pos, log)
  if type(abs_path) ~= "string" or (abs_path:sub(1, 1) ~= "/" and not abs_path:match("^%a:[/\\]")) then
    return { ok = false, reason = "blocked:path_not_absolute" }
  end
  if not _finite(abs_pos) or abs_pos < 0 then
    return { ok = false, reason = "blocked:invalid_position" }
  end
  local want_base = abs_path:match("[^/\\]+$")
  if not want_base or want_base == "" then
    return { ok = false, reason = "blocked:invalid_media_path" }
  end
  if type(track_idx) ~= "number" or math.type(track_idx) ~= "integer" or track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local target_src = reaper.PCM_Source_CreateFromFile(abs_path)
  local want_len = target_src and reaper.GetMediaSourceLength(target_src) or nil
  if target_src then reaper.PCM_Source_Destroy(target_src) end
  local before_items = {}
  local n_before = reaper.CountTrackMediaItems(tr)
  for i = 0, n_before - 1 do
    local it = reaper.GetTrackMediaItem(tr, i)
    before_items[it] = true
    local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
    if math.abs(pos - abs_pos) < 0.001 then
      local take = reaper.GetActiveTake(it)
      if take and not reaper.TakeIsMIDI(take) then
        local src = reaper.GetMediaItemTake_Source(take)
        if src then
          local src_file = reaper.GetMediaSourceFileName(src, "")
          local src_base = src_file:match("[^/\\]+$")
          local len_ok = (not want_len) or math.abs(reaper.GetMediaSourceLength(src) - want_len) < 0.001
          if src_base ~= nil and src_base == want_base and len_ok then
            _log(log, "info", "item.insert_media: found existing at item[" .. i .. "]")
            return {
              ok = true,
              value = { item_index = i, existed = true },
              affected = { { kind = "item", track = track_idx, item = i } },
            }
          end
        end
      end
    end
  end
  local prev_cursor = reaper.GetCursorPosition()
  local prev_sel = {}
  for i = 0, reaper.CountSelectedTracks2(0, true) - 1 do
    prev_sel[#prev_sel + 1] = reaper.GetSelectedTrack2(0, i, true)
  end
  reaper.SetOnlyTrackSelected(tr)
  reaper.SetEditCurPos(abs_pos, false, false)
  reaper.InsertMedia(abs_path, 0)
  local n_after = reaper.CountTrackMediaItems(tr)
  reaper.SetEditCurPos(prev_cursor, false, false)
  reaper.Main_OnCommand(40297, 0)
  reaper.SetTrackSelected(reaper.GetMasterTrack(0), false)
  for _, t in ipairs(prev_sel) do reaper.SetTrackSelected(t, true) end
  if n_after <= n_before then
    return { ok = false, reason = "blocked:insert_media_failed" }
  end
  local new_idx = n_after - 1
  for i = 0, n_after - 1 do
    local it = reaper.GetTrackMediaItem(tr, i)
    if not before_items[it] then
      new_idx = i
      break
    end
  end
  _log(log, "info", "item.insert_media track=" .. track_idx .. " @" .. abs_pos .. " " .. abs_path)
  return {
    ok = true,
    value = { item_index = new_idx, existed = false },
    affected = { { kind = "item", track = track_idx, item = new_idx } },
  }
end

function std_item.list_on_track(track_idx, log)
  if type(track_idx) ~= "number" or math.type(track_idx) ~= "integer" or track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local out = {}
  for i = 0, reaper.CountTrackMediaItems(tr) - 1 do
    local info = std_item.get_info(track_idx, i)
    if info.ok then out[#out + 1] = info.value end
  end
  return { ok = true, value = out }
end
