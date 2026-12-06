std_routing = std_routing or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end
local function _tr(idx) return (_int(idx) and idx >= 0) and reaper.GetTrack(0, idx) or nil end

function std_routing.create_send(si, di, log)
  if not _int(si) or si < 0 or not _int(di) or di < 0 then return _bad("no_track_at_index") end
  if si == di then return _bad("self_send_forbidden") end
  local src, dst = reaper.GetTrack(0, si), reaper.GetTrack(0, di); if not src or not dst then return _bad("no_track_at_index") end
  for i = 0, reaper.GetTrackNumSends(src, 0) - 1 do
    if reaper.GetTrackSendInfo_Value(src, 0, i, "P_DESTTRACK") == dst then
      _log(log, "info", "routing.create_send: found existing at send[" .. i .. "]"); return { ok = true, value = { send_index = i, existed = true }, affected = { { kind = "send", src = si, dst = di } } }
    end
  end
  local idx = reaper.CreateTrackSend(src, dst); if idx < 0 then return _bad("create_send_failed") end
  _log(log, "info", "routing.create_send " .. si .. " -> " .. di); return { ok = true, value = { send_index = idx, existed = false }, affected = { { kind = "send", src = si, dst = di } } }
end

function std_routing.set_send_volume(ti, send_idx, linear, log)
  local tr = _tr(ti); if not tr then return _bad("no_track_at_index") end
  if not _fin(linear) or linear < 0 then return _bad("invalid_send_volume") end
  if not _int(send_idx) or send_idx < 0 or send_idx >= reaper.GetTrackNumSends(tr, 0) then return _bad("send_index_out_of_range") end
  reaper.SetTrackSendInfo_Value(tr, 0, send_idx, "D_VOL", linear); _log(log, "info", "routing.set_send_volume [" .. ti .. "," .. send_idx .. "] -> " .. linear)
  return { ok = true, affected = { { kind = "send", track = ti, send = send_idx } } }
end

function std_routing.remove_send(ti, send_idx, log)
  local tr = _tr(ti); if not tr then return _bad("no_track_at_index") end
  if not _int(send_idx) or send_idx < 0 or send_idx >= reaper.GetTrackNumSends(tr, 0) then return _bad("send_index_out_of_range") end
  if not reaper.RemoveTrackSend(tr, 0, send_idx) then return _bad("remove_send_failed") end
  _log(log, "info", "routing.remove_send [" .. ti .. "," .. send_idx .. "]"); return { ok = true, affected = { { kind = "send", track = ti, send = send_idx } } }
end

function std_routing.list_sends(ti, log)
  local tr = _tr(ti); if not tr then return _bad("no_track_at_index") end
  local out, nv = {}, rawget(_G, "RAC_JSON_NULL")
  for i = 0, reaper.GetTrackNumSends(tr, 0) - 1 do
    local dst = reaper.GetTrackSendInfo_Value(tr, 0, i, "P_DESTTRACK")
    local di = (dst and reaper.ValidatePtr(dst, "MediaTrack*")) and math.floor(reaper.GetMediaTrackInfo_Value(dst, "IP_TRACKNUMBER") - 1) or (nv ~= nil and nv or -1)
    out[#out + 1] = { index = i, dst_track = di, vol = reaper.GetTrackSendInfo_Value(tr, 0, i, "D_VOL") }
  end
  return { ok = true, value = out }
end
