-- KnobView -- what every knob and switch does, and where it is right now.
-- Radio: RadioMaster TX15 / TX15 Max (480x320), EdgeTX 3.0
-- Path : /WIDGETS/KnobView/main.lua   Names: /WIDGETS/KnobView/config.lua
--
-- The model is scanned a few lines per frame because EdgeTX limits how much
-- Lua may run in one refresh.

local POTS     = { { "S1", "s1" }, { "S2", "s2" } }
local SWITCHES = { "SA", "SB", "SC", "SD", "SE", "SF" }
local CUSTOM   = { "SW1", "SW2", "SW3", "SW4", "SW5", "SW6" }
local POS      = { "up", "mid", "down" }

local ADD, MUL     = 0, 1   -- MLTPX_* in EdgeTX myeeprom.h
local SW_NONE      = 0      -- switch types
local SW_3POS      = 3
local CHANNELS     = 32
local CFNS         = 64
local PER_FRAME    = 4      -- channels or functions scanned per frame
local RESCAN       = 500    -- 5 s, in 10 ms ticks
local HOT          = 150    -- highlight a moved control for 1.5 s

local LED_NAME = {
  gimbal = "LED std", gblblu = "LED blue", gblgre = "LED green",
  gblred = "LED red", rainbw = "Rainbow", runner = "Runner",
  rgbLop = "LED loop", Bfwrd = "LED chase",
}
local MODE = {
  ACRO = "ACRO", AIR = "ACRO", STAB = "ANGLE", ANGL = "ANGLE",
  HOR = "HORIZON", MANU = "MANUAL", RTH = "RESCUE",
  ["!ERR"] = "CANT ARM", ["!FS!"] = "FAILSAFE",
}

local BG    = lcd.RGB(0, 0, 0)
local PANEL = lcd.RGB(26, 30, 36)
local EDGE  = lcd.RGB(62, 70, 80)
local TEXT  = lcd.RGB(255, 255, 255)
local DIM   = lcd.RGB(150, 158, 168)
local ON    = lcd.RGB(0, 200, 230)
local HOTC  = lcd.RGB(255, 190, 0)
local GOOD  = lcd.RGB(0, 220, 90)
local RED   = lcd.RGB(255, 60, 60)

local function fill(x, y, w, h, c)
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawFilledRectangle(x, y, w, h, CUSTOM_COLOR)
end
local function box(x, y, w, h, c, t)
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawRectangle(x, y, w, h, CUSTOM_COLOR, t or 1)
end
local function text(x, y, s, f, c)
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawText(x, y, s, f + CUSTOM_COLOR)
end
local function round(v) return math.floor(v + 0.5) end

-- ---------- reading the model ----------

local function newMap() return { channel = {}, limiter = {}, action = {}, rank = {} } end

-- A knob that multiplies/offsets another source caps that channel. Returns the
-- lines needed to work out the cap, or nil when the mix is anything fancier.
local function limiterOf(lines)
  if #lines < 2 or lines[1].switch ~= 0 or lines[1].curveValue ~= 0 then return nil end
  local pot
  for i = 2, #lines do
    local m = lines[i]
    if m.switch ~= 0 or m.curveValue ~= 0 or m.multiplex > MUL then return nil end
    if pot and pot ~= m.source then return nil end
    pot = m.source
  end
  if pot == lines[1].source then return nil end
  return pot
end

-- Channel output with the stick at full, as 0-100%.
local function capPercent(lines, potValue)
  local acc = lines[1].weight + lines[1].offset
  for i = 2, #lines do
    local m = lines[i]
    local v = potValue * m.weight / 100 + m.offset
    if m.multiplex == MUL then acc = acc * v / 100 else acc = acc + v end
  end
  return math.max(0, math.min(100, (acc + 100) / 2))
end

local function scanChannel(map, ch)
  local n = model.getMixesCount(ch)
  if n == 0 then return end
  local lines = {}
  for i = 0, n - 1 do lines[#lines + 1] = model.getMix(ch, i) end
  if #lines == 1 and not map.channel[lines[1].source] then
    map.channel[lines[1].source] = ch + 1
  end
  local pot = limiterOf(lines)
  if pot then map.limiter[pot] = { ch = ch + 1, lines = lines } end
end

local function scanFunction(map, i)
  local cf = model.getCustomFunction(i)
  if not cf or cf.switch <= 0 or cf.active == 0 then return end
  local rank, what
  if cf.func == FUNC_RGB_LED then
    rank, what = 3, LED_NAME[cf.name] or cf.name
  elseif cf.func == FUNC_PLAY_SCRIPT then rank, what = 2, cf.name
  elseif cf.func == FUNC_PLAY_TRACK then rank, what = 1, cf.name
  end
  if what and rank > (map.rank[cf.switch] or 0) then
    map.rank[cf.switch], map.action[cf.switch] = rank, what
  end
end

local function scanStep(w)
  local now = getTime()
  if not w.next then
    if w.map and now - w.scanned < RESCAN then return end
    w.next, w.step = newMap(), 0
  end
  for _ = 1, PER_FRAME do
    if w.step < CHANNELS then scanChannel(w.next, w.step)
    else scanFunction(w.next, w.step - CHANNELS) end
    w.step = w.step + 1
    if w.step >= CHANNELS + CFNS then
      w.map, w.next, w.scanned = w.next, nil, now
      return
    end
  end
end

-- ---------- live values ----------

local function posOf(id)
  local v = getValue(id)
  if type(v) ~= "number" then return 1 end
  return (v < -300 and 1) or (v > 300 and 3) or 2
end

local function touch(w, name, v, tolerance)
  local last = w.last[name]
  if last == nil then w.last[name] = v
  elseif math.abs(v - last) > tolerance then
    w.last[name], w.hot[name] = v, getTime()
  end
end
local function isHot(w, name)
  local t = w.hot[name]
  return t ~= nil and getTime() - t < HOT
end

local function auxName(ch)
  if not ch then return "" end
  if ch > 4 then return "AUX" .. (ch - 4) end
  return "CH" .. ch
end

-- Is the knob currently switched out of use? (config "off" rule)
local function offText(w, cfg)
  local r = cfg.off
  if not r or not w.ids[r.switch] then return nil end
  if POS[posOf(w.ids[r.switch])] ~= r.pos then return nil end
  if r.unless and w.ids[r.unless] and posOf(w.ids[r.unless]) == 3 then return nil end
  return r.text
end

local function readPot(w, name)
  local id  = w.ids[name]
  local raw = getValue(id)
  local v   = (type(raw) == "number" and raw or 0) / 10.24
  local cfg = w.names[name] or {}
  touch(w, name, v, 2)
  local r = { name = name, aux = auxName(w.map.channel[id]), off = offText(w, cfg) }
  local lim = w.map.limiter[id]
  if lim then
    r.pct   = capPercent(lim.lines, v)
    r.label = cfg.label or (lim.ch == 3 and "MAX THROTTLE" or ("CH" .. lim.ch .. " LIMIT"))
    r.value = round(r.pct) .. "%"
  elseif cfg.unit == "percent" then
    r.pct   = (v + 100) / 2
    r.label = cfg.label or r.aux
    r.value = round(r.pct) .. "%"
  else
    r.pct   = (v + 100) / 2
    r.label = cfg.label or (r.aux ~= "" and r.aux or "NOT USED")
    r.value = tostring(round(v))
  end
  return r
end

local function rowText(w, name, id, pos)
  local cfg = w.names[name]
  if cfg and cfg[POS[pos]] then return cfg[POS[pos]] end
  -- SWSRC numbering: three positions per switch, starting at 1
  return w.map.action[1 + (id - w.ids.SA) * 3 + pos - 1] or "-"
end

-- ---------- drawing ----------

local function drawHeader(w, width)
  text(8, 5, w.model, 0, TEXT)
  local linked = getRSSI() > 0
  local s, c = "NO LINK", DIM
  if linked then
    local fm = getValue("FM")
    if type(fm) == "string" and fm ~= "" then
      local safe = string.find(fm, "*", 1, true)
      local bare = string.gsub(fm, "[%*%s]", "")
      s = (MODE[bare] or bare) .. (safe and "  disarmed" or "  ARMED")
      c = safe and GOOD or RED
    else s, c = "LINKED", GOOD end
  end
  text(width - 8, 5, s, RIGHT, c)
end

local function drawPot(w, r, x, y, pw, ph)
  local hot = isHot(w, r.name)
  local vc  = (r.off and DIM) or (hot and HOTC) or TEXT
  fill(x, y, pw, ph, PANEL)
  box(x, y, pw, ph, hot and HOTC or EDGE, hot and 3 or 1)
  fill(x + 8, y + 8, 32, 20, hot and HOTC or ON)
  text(x + 24, y + 9, r.name, CENTER, BG)
  text(x + 48, y + 9, r.label, 0, TEXT)
  local big = ph >= 108 and XXLSIZE or DBLSIZE
  text(x + 10, y + 26, r.value, big, vc)
  if r.off then text(x + pw - 10, y + ph - 38, r.off, SMLSIZE + RIGHT, HOTC)
  else text(x + pw - 10, y + ph - 38, r.aux, SMLSIZE + RIGHT, DIM) end
  local bw = pw - 20
  fill(x + 10, y + ph - 18, bw, 10, EDGE)
  fill(x + 10, y + ph - 18, round(bw * r.pct / 100), 10, r.off and DIM or (hot and HOTC or ON))
  fill(x + 10 + math.floor(bw / 2), y + ph - 21, 2, 16, TEXT)
end

local function drawSwitch(w, name, x, y, sw, sh)
  local id  = w.ids[name]
  local pos = posOf(id)
  local hot = isHot(w, name)
  fill(x, y, sw, sh, PANEL)
  text(x + 6, y + 5, name, 0, TEXT)
  text(x + sw - 5, y + 7, auxName(w.map.channel[id]), SMLSIZE + RIGHT, DIM)
  local three = w.types[name] == SW_3POS
  local rows  = three and 3 or 2
  local rh    = math.floor((sh - 28) / rows)
  for i = 1, rows do
    local p  = three and i or (i == 1 and 1 or 3)
    local ry = y + 26 + (i - 1) * rh
    local active = p == pos
    if active then fill(x + 3, ry, sw - 6, rh - 2, hot and HOTC or ON) end
    text(x + math.floor(sw / 2), ry + math.floor((rh - 16) / 2),
         rowText(w, name, id, p), SMLSIZE + CENTER, active and BG or DIM)
  end
  box(x, y, sw, sh, hot and HOTC or EDGE, hot and 3 or 1)
end

local function drawCustom(w, y, width, h)
  local cw = math.floor((width - 8) / #w.custom)
  for i, c in ipairs(w.custom) do
    local x, on = 4 + (i - 1) * cw, posOf(c.id) == 3
    fill(x, y, cw - 4, h, on and ON or PANEL)
    box(x, y, cw - 4, h, isHot(w, c.name) and HOTC or EDGE)
    text(x + 8, y + 5, c.label, SMLSIZE, on and BG or DIM)
    text(x + cw - 12, y + 5, on and "ON" or "OFF", SMLSIZE + RIGHT, on and BG or DIM)
  end
end

local function drawFull(w, width, height)
  drawHeader(w, width)
  local ph = math.floor((height - 34) * 0.41)
  local pw = math.floor((width - 12) / 2)
  for i, p in ipairs(w.pots) do
    drawPot(w, readPot(w, p), 4 + (i - 1) * (pw + 4), 28, pw, ph)
  end
  local sy = 28 + ph + 4
  local ch = #w.custom > 0 and 24 or 0
  local sh = height - sy - 4 - (ch > 0 and ch + 4 or 0)
  local cw = math.floor((width - 4) / math.max(1, #w.switches))
  for i, s in ipairs(w.switches) do
    drawSwitch(w, s, 4 + (i - 1) * cw, sy, cw - 4, sh)
  end
  if ch > 0 then drawCustom(w, height - ch - 4, width, ch) end
end

-- Small zones: just the knob values
local function drawTile(w, width, height)
  local rh = math.floor(height / math.max(1, #w.pots))
  for i, p in ipairs(w.pots) do
    local r = readPot(w, p)
    local y = (i - 1) * rh
    if rh >= 40 then
      text(4, y + 2, r.name .. " " .. r.label, SMLSIZE, DIM)
      text(4, y + 16, r.value, MIDSIZE, r.off and DIM or TEXT)
    else
      text(4, y + 2, r.name .. " " .. r.value, SMLSIZE, r.off and DIM or TEXT)
    end
  end
end

-- ---------- lifecycle ----------

local function loadNames(modelName)
  local names = {}
  local chunk = loadScript("/WIDGETS/KnobView/config.lua")
  local ok, cfg = pcall(chunk)
  if not ok or type(cfg) ~= "table" then return names end
  for k, v in pairs(cfg.default or {}) do names[k] = v end
  for k, v in pairs((cfg.models or {})[modelName] or {}) do names[k] = v end
  return names
end

local function setup(w)
  w.model = model.getInfo().name
  w.names = loadNames(w.model)
  w.ids, w.types, w.pots, w.switches, w.custom = {}, {}, {}, {}, {}
  w.last, w.hot, w.map, w.next = {}, {}, nil, nil
  for _, p in ipairs(POTS) do
    local f = getFieldInfo(p[2])
    if f then w.ids[p[1]] = f.id; w.pots[#w.pots + 1] = p[1] end
  end
  for _, s in ipairs(SWITCHES) do
    local f = getFieldInfo(s)
    if f then
      w.ids[s] = f.id
      w.types[s] = getSwitchInfo(f.id).type
      if w.types[s] ~= SW_NONE then w.switches[#w.switches + 1] = s end
    end
  end
  for _, s in ipairs(CUSTOM) do
    local f = getFieldInfo(s)
    local info = f and getSwitchInfo(f.id)
    if info and info.type ~= SW_NONE then
      local label = (info.name and info.name ~= "" and info.name ~= s)
                    and (s .. " " .. info.name) or s
      w.custom[#w.custom + 1] = { name = s, id = f.id, label = label }
    end
  end
end

local function create(zone, options)
  local w = { zone = zone, options = options }
  setup(w)
  return w
end

local function update(w, options)
  w.options = options
  setup(w)
end

local function refresh(w, event)
  scanStep(w)
  local width, height = w.zone.w, w.zone.h
  if event ~= nil then width, height = LCD_W, LCD_H end
  if height >= 200 then fill(0, 0, width, height, BG) end
  if not w.map then
    text(8, 5, "Reading model...", 0, DIM)
    return
  end
  for _, s in ipairs(w.switches) do touch(w, s, posOf(w.ids[s]), 0) end
  for _, c in ipairs(w.custom) do touch(w, c.name, posOf(c.id), 0) end
  if height >= 200 then drawFull(w, width, height) else drawTile(w, width, height) end
end

return { name = "KnobView", options = {}, create = create, update = update, refresh = refresh }
