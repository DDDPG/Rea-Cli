std_snapshot = std_snapshot or {}

function std_snapshot.tracks()
  local out = {}
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local _, name = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
    local items = {}
    for j = 0, reaper.CountTrackMediaItems(tr) - 1 do
      local it = reaper.GetTrackMediaItem(tr, j)
      items[#items + 1] = {
        index = j,
        position = reaper.GetMediaItemInfo_Value(it, "D_POSITION"),
        length = reaper.GetMediaItemInfo_Value(it, "D_LENGTH"),
        mute = reaper.GetMediaItemInfo_Value(it, "B_MUTE") == 1,
      }
    end
    out[#out + 1] = {
      index = i,
      name = name,
      volume = reaper.GetMediaTrackInfo_Value(tr, "D_VOL"),
      pan = reaper.GetMediaTrackInfo_Value(tr, "D_PAN"),
      mute = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1,
      solo = reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0,
      guid = reaper.GetTrackGUID(tr),
      items = items,
    }
  end
  return { ok = true, value = out }
end

function std_snapshot.project()
  local _, projfn = reaper.EnumProjects(-1, "")
  local markers = {}
  local null_v = rawget(_G, "RAC_JSON_NULL")
  local _, nmk, nrgn = reaper.CountProjectMarkers(0)
  for i = 0, nmk + nrgn - 1 do
    local _, isrgn, pos, rgnend, name, midx = reaper.EnumProjectMarkers(i)
    markers[#markers + 1] = {
      index = midx,
      pos = pos,
      name = name,
      is_region = isrgn,
      region_end = isrgn and rgnend or (null_v ~= nil and null_v or false),
    }
  end
  return {
    ok = true,
    value = {
      path = projfn,
      tempo = reaper.Master_GetTempo(),
      track_count = reaper.CountTracks(0),
      markers = markers,
      dirty = reaper.IsProjectDirty(0) == 1,
    },
  }
end
