std_render = std_render or {}
local function _log(l, k, m) if l then l(k, m) end end
local function _fin(x) return type(x) == "number" and x == x and math.abs(x) ~= math.huge end
local function _int(x) return type(x) == "number" and math.type(x) == "integer" end
local function _bad(r) return { ok = false, reason = "blocked:" .. r } end

function std_render.set_config(c, log)
  if type(c) ~= "table" then return _bad("invalid_render_config") end
  if c.bounds ~= nil and (not _int(c.bounds) or c.bounds < 0 or c.bounds > 5) then return _bad("invalid_render_bounds") end
  if c.channels ~= nil and (not _int(c.channels) or c.channels < 1) then return _bad("invalid_render_channels") end
  if c.srate ~= nil and (not _int(c.srate) or c.srate <= 0) then return _bad("invalid_render_srate") end
  if (c.t0 ~= nil) ~= (c.t1 ~= nil) or (c.t0 ~= nil and (not _fin(c.t0) or not _fin(c.t1) or c.t0 < 0 or c.t1 <= c.t0)) then return _bad("invalid_render_range") end
  for k, v in pairs({ RENDER_BOUNDSFLAG = c.bounds, RENDER_CHANNELS = c.channels, RENDER_SRATE = c.srate, RENDER_TAILFLAG = c.tail_flag, RENDER_TAILMS = c.tail_ms, RENDER_DITHER = c.dither }) do if v ~= nil then reaper.GetSetProjectInfo(0, k, v, true) end end
  if c.output_file ~= nil then
    reaper.GetSetProjectInfo_String(0, "RENDER_FILE", tostring(c.output_file), true)
    if c.pattern == nil and tostring(c.output_file):match("%.[A-Za-z0-9]+$") then reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "", true) end
  end
  if c.pattern ~= nil then reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", tostring(c.pattern), true) end
  if c.t0 ~= nil and c.t1 ~= nil then reaper.GetSetProjectInfo(0, "RENDER_STARTPOS", c.t0, true); reaper.GetSetProjectInfo(0, "RENDER_ENDPOS", c.t1, true); reaper.GetSet_LoopTimeRange(true, false, c.t0, c.t1, false) end
  _log(log, "info", "render.set_config applied"); return { ok = true, affected = { { kind = "render_config" } } }
end

function std_render.render_project(log) reaper.Main_OnCommand(41824, 0); _log(log, "info", "render.render_project triggered (41824)"); return { ok = true, affected = { { kind = "render" } } } end

function std_render.get_config(log)
  local _, rf = reaper.GetSetProjectInfo_String(0, "RENDER_FILE", "", false); local _, rp = reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", "", false)
  return { ok = true, value = { bounds = reaper.GetSetProjectInfo(0, "RENDER_BOUNDSFLAG", 0, false), channels = reaper.GetSetProjectInfo(0, "RENDER_CHANNELS", 0, false), srate = reaper.GetSetProjectInfo(0, "RENDER_SRATE", 0, false), start_pos = reaper.GetSetProjectInfo(0, "RENDER_STARTPOS", 0, false), end_pos = reaper.GetSetProjectInfo(0, "RENDER_ENDPOS", 0, false), output_file = rf, pattern = rp } }
end
