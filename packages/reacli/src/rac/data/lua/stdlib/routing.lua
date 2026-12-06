std_routing = std_routing or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _is_int(x)
  return type(x) == "number" and math.type(x) == "integer"
end

function std_routing.create_send(src_track_idx, dst_track_idx, log)
  if not _is_int(src_track_idx) or src_track_idx < 0 or not _is_int(dst_track_idx) or dst_track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  if src_track_idx == dst_track_idx then
    return { ok = false, reason = "blocked:self_send_forbidden" }
  end
  local src = reaper.GetTrack(0, src_track_idx)
  local dst = reaper.GetTrack(0, dst_track_idx)
  if not src or not dst then return { ok = false, reason = "blocked:no_track_at_index" } end
  for i = 0, reaper.GetTrackNumSends(src, 0) - 1 do
    local dst_ptr = reaper.GetTrackSendInfo_Value(src, 0, i, "P_DESTTRACK")
    if dst_ptr == dst then
      _log(log, "info", "routing.create_send: found existing at send[" .. i .. "]")
      return {
        ok = true,
        value = { send_index = i, existed = true },
        affected = { { kind = "send", src = src_track_idx, dst = dst_track_idx } },
      }
    end
  end
  local send_idx = reaper.CreateTrackSend(src, dst)
  if send_idx < 0 then return { ok = false, reason = "blocked:create_send_failed" } end
  _log(log, "info", "routing.create_send " .. src_track_idx .. " -> " .. dst_track_idx)
  return {
    ok = true,
    value = { send_index = send_idx, existed = false },
    affected = { { kind = "send", src = src_track_idx, dst = dst_track_idx } },
  }
end

function std_routing.set_send_volume(track_idx, send_idx, linear, log)
  if not _is_int(track_idx) or track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  if not _finite(linear) or linear < 0 then
    return { ok = false, reason = "blocked:invalid_send_volume" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if not _is_int(send_idx) or send_idx < 0 or send_idx >= reaper.GetTrackNumSends(tr, 0) then
    return { ok = false, reason = "blocked:send_index_out_of_range" }
  end
  reaper.SetTrackSendInfo_Value(tr, 0, send_idx, "D_VOL", linear)
  _log(log, "info", "routing.set_send_volume [" .. track_idx .. "," .. send_idx .. "] -> " .. linear)
  return { ok = true, affected = { { kind = "send", track = track_idx, send = send_idx } } }
end

function std_routing.remove_send(track_idx, send_idx, log)
  if not _is_int(track_idx) or track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  if not _is_int(send_idx) or send_idx < 0 or send_idx >= reaper.GetTrackNumSends(tr, 0) then
    return { ok = false, reason = "blocked:send_index_out_of_range" }
  end
  if not reaper.RemoveTrackSend(tr, 0, send_idx) then
    return { ok = false, reason = "blocked:remove_send_failed" }
  end
  _log(log, "info", "routing.remove_send [" .. track_idx .. "," .. send_idx .. "]")
  return { ok = true, affected = { { kind = "send", track = track_idx, send = send_idx } } }
end

function std_routing.list_sends(track_idx, log)
  if not _is_int(track_idx) or track_idx < 0 then
    return { ok = false, reason = "blocked:no_track_at_index" }
  end
  local tr = reaper.GetTrack(0, track_idx)
  if not tr then return { ok = false, reason = "blocked:no_track_at_index" } end
  local out = {}
  local null_v = rawget(_G, "RAC_JSON_NULL")
  for i = 0, reaper.GetTrackNumSends(tr, 0) - 1 do
    local dst = reaper.GetTrackSendInfo_Value(tr, 0, i, "P_DESTTRACK")
    local dst_idx = (dst and reaper.ValidatePtr(dst, "MediaTrack*"))
      and math.floor(reaper.GetMediaTrackInfo_Value(dst, "IP_TRACKNUMBER") - 1)
      or (null_v ~= nil and null_v or -1)
    out[#out + 1] = {
      index = i,
      dst_track = dst_idx,
      vol = reaper.GetTrackSendInfo_Value(tr, 0, i, "D_VOL"),
    }
  end
  return { ok = true, value = out }
end
