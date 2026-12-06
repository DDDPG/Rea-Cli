std_marker = std_marker or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

function std_marker.add(index, pos, name, log)
  if type(index) ~= "number" or math.type(index) ~= "integer" or index < 0 then
    return { ok = false, reason = "blocked:invalid_marker_index" }
  end
  if not _finite(pos) or pos < 0 then
    return { ok = false, reason = "blocked:invalid_marker_pos" }
  end
  if type(name) ~= "string" then
    return { ok = false, reason = "blocked:invalid_marker_name" }
  end
  if index > 0 then
    local _, nmk, nrgn = reaper.CountProjectMarkers(0)
    for i = 0, nmk + nrgn - 1 do
      local _, isrgn, _, _, _, midx = reaper.EnumProjectMarkers(i)
      if not isrgn and midx == index then
        reaper.SetProjectMarker4(0, index, false, pos, 0, name, 0, name == "" and 1 or 0)
        _log(log, "info", "marker.add: update existing index=" .. index)
        return { ok = true, value = { updated = true, index = index }, affected = { { kind = "marker", index = index } } }
      end
    end
  end
  local assigned = reaper.AddProjectMarker(0, false, pos, 0, name, index)
  local final_idx = index > 0 and index or assigned
  _log(log, "info", "marker.add index=" .. final_idx .. " pos=" .. pos .. " name=" .. tostring(name))
  return { ok = true, value = { updated = false, index = final_idx }, affected = { { kind = "marker", index = final_idx } } }
end

function std_marker.add_batch(markers, log)
  if type(markers) ~= "table" then
    return { ok = false, reason = "blocked:invalid_marker_batch" }
  end
  local affected = {}
  for _, m in ipairs(markers) do
    if type(m) ~= "table" then
      return { ok = false, reason = "blocked:invalid_marker_batch" }
    end
    local r = std_marker.add(m[1], m[2], m[3], log)
    if not r.ok then return r end
    affected[#affected + 1] = { kind = "marker", index = r.value.index }
  end
  return { ok = true, affected = affected }
end

function std_marker.delete(index, log)
  if type(index) ~= "number" or math.type(index) ~= "integer" or index < 0 then
    return { ok = false, reason = "blocked:invalid_marker_index" }
  end
  local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  for i = 0, nmk + nrgn - 1 do
    local _, isrgn, _, _, _, midx = reaper.EnumProjectMarkers(i)
    if not isrgn and midx == index then
      reaper.DeleteProjectMarkerByIndex(0, i)
      _log(log, "info", "marker.delete index=" .. index)
      return { ok = true, affected = { { kind = "marker", index = index } } }
    end
  end
  return { ok = false, reason = "blocked:marker_not_found" }
end

function std_marker.get_all(log)
  local out = {}
  local null_v = rawget(_G, "RAC_JSON_NULL")
  local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  for i = 0, nmk + nrgn - 1 do
    local _, isrgn, pos, rgnend, name, midx = reaper.EnumProjectMarkers(i)
    out[#out + 1] = {
      index = midx,
      pos = pos,
      name = name,
      is_region = isrgn,
      region_end = isrgn and rgnend or (null_v ~= nil and null_v or false),
    }
  end
  return { ok = true, value = out }
end

function std_marker.add_region(index, pos_start, pos_end, name, log)
  if type(index) ~= "number" or math.type(index) ~= "integer" or index < 0 then
    return { ok = false, reason = "blocked:invalid_marker_index" }
  end
  if not _finite(pos_start) or not _finite(pos_end) or pos_start < 0 or pos_end <= pos_start then
    return { ok = false, reason = "blocked:invalid_region_bounds" }
  end
  if type(name) ~= "string" then
    return { ok = false, reason = "blocked:invalid_marker_name" }
  end
  if index > 0 then
    local _, nmk, nrgn = reaper.CountProjectMarkers(0)
    for i = 0, nmk + nrgn - 1 do
      local _, isrgn, _, _, _, midx = reaper.EnumProjectMarkers(i)
      if isrgn and midx == index then
        reaper.SetProjectMarker4(0, index, true, pos_start, pos_end, name, 0, name == "" and 1 or 0)
        _log(log, "info", "marker.add_region: update existing index=" .. index)
        return { ok = true, value = { updated = true, index = index }, affected = { { kind = "region", index = index } } }
      end
    end
  end
  local assigned = reaper.AddProjectMarker(0, true, pos_start, pos_end, name, index)
  local final_idx = index > 0 and index or assigned
  _log(log, "info", "marker.add_region index=" .. final_idx)
  return { ok = true, value = { updated = false, index = final_idx }, affected = { { kind = "region", index = final_idx } } }
end
