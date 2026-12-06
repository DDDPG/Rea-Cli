std_project = std_project or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end

function std_project.save_as(abs_path, log)
  if type(abs_path) ~= "string" or (abs_path:sub(1, 1) ~= "/" and not abs_path:match("^%a:[/\\]")) then return _bad("path_not_absolute") end
  local tmp = abs_path .. ".racpart_" .. tostring(math.floor(reaper.time_precise() * 1000)); os.remove(tmp); reaper.Main_SaveProjectEx(0, tmp, 4)
  local f = io.open(tmp, "r"); if not f then return _bad("save_produced_no_file") end; f:close()
  if not os.rename(tmp, abs_path) then os.remove(tmp); return _bad("rename_failed") end
  _log(log, "info", "project.save_as -> " .. abs_path); return { ok = true, affected = { { kind = "project", path = abs_path } } }
end

function std_project.save(log)
  local _, projfn = reaper.EnumProjects(-1, ""); if not projfn or projfn == "" then return _bad("project_untitled") end
  reaper.Main_SaveProject(0, false); _log(log, "info", "project.save"); return { ok = true, affected = { { kind = "project", path = projfn } } }
end

function std_project.set_tempo(bpm, log)
  if not _fin(bpm) or bpm <= 0 or bpm > 960 then return _bad("invalid_tempo") end
  reaper.SetCurrentBPM(0, bpm, false); _log(log, "info", "project.set_tempo -> " .. bpm); return { ok = true, affected = { { kind = "project" } } }
end

function std_project.set_notes(text, log)
  if type(text) ~= "string" then return _bad("invalid_notes") end
  reaper.GetSetProjectNotes(0, true, text); _log(log, "info", "project.set_notes len=" .. #text); return { ok = true, affected = { { kind = "project" } } }
end

function std_project.get_notes(log) return { ok = true, value = reaper.GetSetProjectNotes(0, false, "") } end

function std_project.set_ext_state(key, value, log)
  if type(key) ~= "string" or key == "" then return _bad("empty_ext_state_key") end
  if type(value) ~= "string" then return _bad("invalid_ext_state_value") end
  reaper.SetProjExtState(0, "rac", key, value); _log(log, "info", "project.set_ext_state rac/" .. key); return { ok = true, affected = { { kind = "ext_state", key = key } } }
end

function std_project.get_ext_state(key, log)
  if type(key) ~= "string" or key == "" then return _bad("empty_ext_state_key") end
  local ret, val = reaper.GetProjExtState(0, "rac", key)
  return ret == 0 and { ok = true, value = rawget(_G, "RAC_JSON_NULL"), exists = false } or { ok = true, value = val, exists = true }
end
