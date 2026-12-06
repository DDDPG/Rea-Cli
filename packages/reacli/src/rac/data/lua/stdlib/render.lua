std_render = std_render or {}

local function _log(log, level, msg) if log then log(level, msg) end end

local function _finite(x)
  return type(x) == "number" and x == x and math.abs(x) ~= math.huge
end

local function _is_int(x)
  return type(x) == "number" and math.type(x) == "integer"
end

function std_render.set_config(config, log)
  if type(config) ~= "table" then
    return { ok = false, reason = "blocked:invalid_render_config" }
  end
  if config.bounds ~= nil and (not _is_int(config.bounds) or config.bounds < 0 or config.bounds > 5) then
    return { ok = false, reason = "blocked:invalid_render_bounds" }
  end
  if config.channels ~= nil and (not _is_int(config.channels) or config.channels < 1) then
    return { ok = false, reason = "blocked:invalid_render_channels" }
  end
  if config.srate ~= nil and (not _is_int(config.srate) or config.srate <= 0) then
    return { ok = false, reason = "blocked:invalid_render_srate" }
  end
  if (config.t0 ~= nil) ~= (config.t1 ~= nil) then
    return { ok = false, reason = "blocked:invalid_render_range" }
  end
  if config.t0 ~= nil and (not _finite(config.t0) or not _finite(config.t1) or config.t0 < 0 or config.t1 <= config.t0) then
    return { ok = false, reason = "blocked:invalid_render_range" }
  end
  local set = {
    RENDER_BOUNDSFLAG = config.bounds,
    RENDER_CHANNELS = config.channels,
    RENDER_SRATE = config.srate,
    RENDER_TAILFLAG = config.tail_flag,
    RENDER_TAILMS = config.tail_ms,
    RENDER_DITHER = config.dither,
  }
  for key, val in pairs(set) do
    if val ~= nil then reaper.GetSetProjectInfo(0, key, val, true) end
  end
  if config.output_file ~= nil then
    reaper.GetSetProjectInfo_String(0, "RENDER_FILE", tostring(config.output_file), true)
    if config.pattern == nil and tostring(config.output_file):match("%.[A-Za-z0-9]+$") then
      reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "", true)
    end
  end
  if config.pattern ~= nil then
    reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", tostring(config.pattern), true)
  end
  if config.t0 ~= nil and config.t1 ~= nil then
    reaper.GetSetProjectInfo(0, "RENDER_STARTPOS", config.t0, true)
    reaper.GetSetProjectInfo(0, "RENDER_ENDPOS", config.t1, true)
    reaper.GetSet_LoopTimeRange(true, false, config.t0, config.t1, false)
  end
  _log(log, "info", "render.set_config applied")
  return { ok = true, affected = { { kind = "render_config" } } }
end

function std_render.render_project(log)
  reaper.Main_OnCommand(41824, 0)
  _log(log, "info", "render.render_project triggered (41824)")
  return { ok = true, affected = { { kind = "render" } } }
end

function std_render.get_config(log)
  local _, rf = reaper.GetSetProjectInfo_String(0, "RENDER_FILE", "", false)
  local _, rp = reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "", false)
  return {
    ok = true,
    value = {
      bounds = reaper.GetSetProjectInfo(0, "RENDER_BOUNDSFLAG", 0, false),
      channels = reaper.GetSetProjectInfo(0, "RENDER_CHANNELS", 0, false),
      srate = reaper.GetSetProjectInfo(0, "RENDER_SRATE", 0, false),
      start_pos = reaper.GetSetProjectInfo(0, "RENDER_STARTPOS", 0, false),
      end_pos = reaper.GetSetProjectInfo(0, "RENDER_ENDPOS", 0, false),
      output_file = rf,
      pattern = rp,
    },
  }
end
