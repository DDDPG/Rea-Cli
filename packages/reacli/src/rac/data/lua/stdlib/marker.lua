std_marker = std_marker or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end

local function _upsert(is_rgn, index, pos, rgn_end, name, log, label, kind)
  if type(name) ~= "string" then return _bad("invalid_marker_name") end
  if index > 0 then
    local _, nmk, nrgn = reaper.CountProjectMarkers(0)
    for i = 0, nmk + nrgn - 1 do
      local _, isrgn, _, _, _, midx = reaper.EnumProjectMarkers(i)
      if isrgn == is_rgn and midx == index then
        reaper.SetProjectMarker4(0, index, is_rgn, pos, rgn_end, name, 0, name == "" and 1 or 0); _log(log, "info", label .. ": update existing index=" .. index)
        return { ok = true, value = { updated = true, index = index }, affected = { { kind = kind, index = index } } }
      end
    end
  end
  local assigned = reaper.AddProjectMarker(0, is_rgn, pos, rgn_end, name, index); local fi = index > 0 and index or assigned
  _log(log, "info", label .. " index=" .. fi); return { ok = true, value = { updated = false, index = fi }, affected = { { kind = kind, index = fi } } }
end

function std_marker.add(index, pos, name, log)
  if not _int(index) or index < 0 then return _bad("invalid_marker_index") end
  if not _fin(pos) or pos < 0 then return _bad("invalid_marker_pos") end
  return _upsert(false, index, pos, 0, name, log, "marker.add", "marker")
end

function std_marker.add_batch(markers, log)
  if type(markers) ~= "table" then return _bad("invalid_marker_batch") end
  local aff = {}
  for _, m in ipairs(markers) do
    if type(m) ~= "table" then return _bad("invalid_marker_batch") end
    local r = std_marker.add(m[1], m[2], m[3], log); if not r.ok then return r end; aff[#aff + 1] = { kind = "marker", index = r.value.index }
  end
  return { ok = true, affected = aff }
end

function std_marker.delete(index, log)
  if not _int(index) or index < 0 then return _bad("invalid_marker_index") end
  local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  for i = 0, nmk + nrgn - 1 do
    local _, isrgn, _, _, _, midx = reaper.EnumProjectMarkers(i)
    if not isrgn and midx == index then reaper.DeleteProjectMarkerByIndex(0, i); _log(log, "info", "marker.delete index=" .. index); return { ok = true, affected = { { kind = "marker", index = index } } } end
  end
  return _bad("marker_not_found")
end

function std_marker.get_all(log)
  local out, nv = {}, rawget(_G, "RAC_JSON_NULL"); local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  for i = 0, nmk + nrgn - 1 do
    local _, isrgn, pos, rgnend, name, midx = reaper.EnumProjectMarkers(i)
    out[#out + 1] = { index = midx, pos = pos, name = name, is_region = isrgn, region_end = isrgn and rgnend or (nv ~= nil and nv or false) }
  end
  return { ok = true, value = out }
end

function std_marker.add_region(index, s0, s1, name, log)
  if not _int(index) or index < 0 then return _bad("invalid_marker_index") end
  if not _fin(s0) or not _fin(s1) or s0 < 0 or s1 <= s0 then return _bad("invalid_region_bounds") end
  return _upsert(true, index, s0, s1, name, log, "marker.add_region", "region")
end
