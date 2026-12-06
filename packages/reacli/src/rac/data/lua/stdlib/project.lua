std_project = std_project or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

function std_project.save_as(abs_path, log)
  if type(abs_path) ~= "string" or (abs_path:sub(1, 1) ~= "/" and not abs_path:match("^%a:[/\\]")) then
    return { ok = false, reason = "blocked:path_not_absolute" }
  end
  local tmp = abs_path .. ".racpart_" .. tostring(math.floor(reaper.time_precise() * 1000))
  os.remove(tmp)
  reaper.Main_SaveProjectEx(0, tmp, 4)
  local f = io.open(tmp, "r")
  if not f then return { ok = false, reason = "blocked:save_produced_no_file" } end
  f:close()
  if not os.rename(tmp, abs_path) then
    os.remove(tmp)
    return { ok = false, reason = "blocked:rename_failed" }
  end
  _log(log, "info", "project.save_as -> " .. abs_path)
  return { ok = true, affected = { { kind = "project", path = abs_path } } }
end

function std_project.save(log)
  local _, projfn = reaper.EnumProjects(-1, "")
  if not projfn or projfn == "" then
    return { ok = false, reason = "blocked:project_untitled" }
  end
  reaper.Main_SaveProject(0, false)
  _log(log, "info", "project.save")
  return { ok = true, affected = { { kind = "project", path = projfn } } }
end

function std_project.set_tempo(bpm, log)
  if not _finite(bpm) or bpm <= 0 or bpm > 960 then
    return { ok = false, reason = "blocked:invalid_tempo" }
  end
  reaper.SetCurrentBPM(0, bpm, false)
  _log(log, "info", "project.set_tempo -> " .. bpm)
  return { ok = true, affected = { { kind = "project" } } }
end

function std_project.set_notes(text, log)
  if type(text) ~= "string" then
    return { ok = false, reason = "blocked:invalid_notes" }
  end
  reaper.GetSetProjectNotes(0, true, text)
  _log(log, "info", "project.set_notes len=" .. #text)
  return { ok = true, affected = { { kind = "project" } } }
end

function std_project.get_notes(log)
  return { ok = true, value = reaper.GetSetProjectNotes(0, false, "") }
end

function std_project.set_ext_state(key, value, log)
  if type(key) ~= "string" or key == "" then
    return { ok = false, reason = "blocked:empty_ext_state_key" }
  end
  if type(value) ~= "string" then
    return { ok = false, reason = "blocked:invalid_ext_state_value" }
  end
  reaper.SetProjExtState(0, "rac", key, value)
  _log(log, "info", "project.set_ext_state rac/" .. key)
  return { ok = true, affected = { { kind = "ext_state", key = key } } }
end

function std_project.get_ext_state(key, log)
  if type(key) ~= "string" or key == "" then
    return { ok = false, reason = "blocked:empty_ext_state_key" }
  end
  local ret, val = reaper.GetProjExtState(0, "rac", key)
  local null_v = rawget(_G, "RAC_JSON_NULL")
  if ret == 0 then
    return { ok = true, value = null_v, exists = false }
  end
  return { ok = true, value = val, exists = true }
end
