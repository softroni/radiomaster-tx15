-- KnobView -- every control and battery at a glance, for the ground and the air.
-- Radio: RadioMaster TX15 / TX15 Max (480x320), EdgeTX 3.0
-- Path : /WIDGETS/KnobView/main.lua   Names: /WIDGETS/KnobView/config.lua
--
-- Disarmed: setup view, with every switch position. Armed: flight view, with
-- only what matters in the air. Spoken alerts work in both, and off screen.
--
-- The model is scanned a few channels per frame because EdgeTX limits how much
-- Lua may run in one refresh.

local POTS     = { { "S1", "s1" }, { "S2", "s2" } }
local SWITCHES = { "SA", "SB", "SC", "SD", "SE", "SF" }
local VIDEO    = { "SW1", "SW2", "SW3", "SW4", "SW5" }
local TALK     = "SW6"
local POS      = { "up", "mid", "down" }

local MUL       = 1      -- MLTPX_MUL in EdgeTX myeeprom.h (ADD is 0)
local SW_NONE   = 0      -- switch types
local SW_3POS   = 3
local CHANNELS  = 32
local PER_FRAME = 4      -- channels scanned per frame
local RESCAN    = 500    -- 5 s, in 10 ms ticks
local HOT       = 150    -- show a moved control large for 1.5 s
local REPEAT    = 1000   -- repeat the "land now" warning every 10 s
local SWAP      = 80     -- take-off and landing, 0.8 s
local EDGE      = 15     -- opening and closing of the "moved" banner
local MIN_FLIGHT = 5     -- seconds; shorter is not a flight
local ASK       = 300    -- ask the drone for its temperature every 3 s
local STALE     = 1500   -- and forget the last answer after 15 s

-- Betaflight 4.5 says STAB, newer versions ANGL
local MODE = {
  ACRO = "Acro", AIR = "Air", STAB = "Angle", ANGL = "Angle", HOR = "Horizon",
  MANU = "Manual", PASS = "Manual", RTH = "Rescue", ["!FS!"] = "Failsafe",
}

local BG     = lcd.RGB(12, 16, 22)
local PANEL  = lcd.RGB(26, 32, 41)
local TRACK  = lcd.RGB(51, 64, 77)
local TEXT   = lcd.RGB(243, 246, 248)
local DIM    = lcd.RGB(163, 175, 187)
local ON     = lcd.RGB(93, 202, 165)
local AMBER  = lcd.RGB(250, 190, 80)
local RED    = lcd.RGB(245, 115, 110)
local ONTEXT = lcd.RGB(4, 40, 34)     -- dark text on any of the three above

local function fill(x, y, w, h, c)
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawFilledRectangle(x, y, w, h, CUSTOM_COLOR)
end
-- A block with its corners cut by 2 px, which reads as rounded
local function panel(x, y, w, h, c)
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawFilledRectangle(x + 2, y, w - 4, h, CUSTOM_COLOR)
  lcd.drawFilledRectangle(x, y + 2, w, h - 4, CUSTOM_COLOR)
end
local function text(x, y, s, f, c)
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawText(x, y, s, f + CUSTOM_COLOR)
end
local function round(v) return math.floor(v + 0.5) end

-- Panel colour, 0 to 28% of the way towards a warning colour
local SHADES = 8
local function shades(r, g, b)
  local s = {}
  for i = 0, SHADES do
    local k = 0.28 * i / SHADES
    s[i] = lcd.RGB(round(26 + (r - 26) * k), round(32 + (g - 32) * k), round(41 + (b - 41) * k))
  end
  return s
end
local GLOW = { [AMBER] = shades(250, 190, 80), [RED] = shades(245, 115, 110) }
local function clamp(v) return math.max(0, math.min(100, v)) end
local function clock(s) return string.format("%d:%02d", math.floor(s / 60), math.floor(s % 60)) end

-- ---------- reading the model ----------

-- A knob that multiplies/offsets another source caps that channel. Returns the
-- knob, or nil when the mix is anything fancier.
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
  return clamp((acc + 100) / 2)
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

local function scanStep(w)
  local now = getTime()
  if not w.next then
    if w.map and now - w.scanned < RESCAN then return end
    w.next, w.step = { channel = {}, limiter = {} }, 0
  end
  for _ = 1, PER_FRAME do
    scanChannel(w.next, w.step)
    w.step = w.step + 1
    if w.step >= CHANNELS then
      w.map, w.next, w.scanned = w.next, nil, now
      return
    end
  end
end

-- ---------- live values ----------

local function number(source)
  local v = getValue(source)
  return type(v) == "number" and v or 0
end

local function posOf(id)
  local v = number(id)
  return (v < -300 and 1) or (v > 300 and 3) or 2
end

local function nameOf(w, name, pos)
  local cfg = w.names[name]
  if cfg then return cfg[POS[pos]] or "-" end
  return w.map.channel[w.ids[name]] and "?" or "-"
end

-- Slides a drawn position to its target in about 0.2 s. Only shapes move: numbers
-- always show the exact value. `from` is where it starts the first time.
local function glide(w, key, target, from)
  local at = w.at[key] or from
  if not at or not w.cfg.animate then at = target end
  at = target + (at - target) * w.decay
  if math.abs(at - target) < 0.02 then at = target end
  w.at[key] = at
  return at
end

-- A panel that needs attention breathes, about once a second. It never flashes.
local function alive(w, c)
  local s = w.cfg.animate and GLOW[c]
  if not s then return PANEL end
  local wave = 0.5 - 0.5 * math.cos(getTime() * 6.283 / (c == RED and 90 or 140))
  return s[round(wave * SHADES)]
end

local function speak(w, key)
  local file = w.cfg.voice and w.cfg.voice[key]
  if file then playFile(file) end
end

-- Remember a control's value; when it changes, highlight it and say it.
local function watch(w, name, value, label, quiet)
  local last = w.last[name]
  w.last[name] = value
  if last == nil or last == value then return end
  local now = getTime()
  w.hot[name] = now
  if not quiet then
    -- Already open: change the words without opening it again
    local open = w.pop and now - w.pop.t < HOT - EDGE
    w.pop = { name = name, label = label, t = open and now - EDGE or now }
  end
  speak(w, w.cfg.voice and w.cfg.voice[name .. " " .. label] and (name .. " " .. label) or label)
end
local function isHot(w, name)
  local t = w.hot[name]
  return t ~= nil and getTime() - t < HOT
end

local function readKnob(w, name)
  local id  = w.ids[name]
  local v   = number(id) / 10.24
  local cfg = w.names[name] or {}
  local lim = w.map.limiter[id]
  local r   = { name = name, pct = clamp((v + 100) / 2) }
  if cfg.steps then
    -- Betaflight splits 900-2100 us in three: below 1300, 1300-1700, above
    r.step  = (v < -39 and 1) or (v < 39 and 2) or 3
    r.label, r.value = cfg.label, cfg.steps[r.step]
    watch(w, name, r.step, r.value)
  else
    if lim then
      r.pct   = capPercent(lim.lines, v)
      r.label = cfg.label or (lim.ch == 3 and "Max throttle" or "CH" .. lim.ch .. " limit")
    else
      r.label = cfg.label or (w.map.channel[id] and "CH" .. w.map.channel[id] or "Not used")
    end
    r.value = round(r.pct) .. "%"
    -- Highlight only: a turning knob would fill the screen with pop-ups
    local last = w.last[name]
    if last == nil or math.abs(v - last) > 2 then
      if last then w.hot[name] = getTime() end
      w.last[name] = v
    end
  end
  return r
end

-- Li-ion stays near 3.7 V for most of its charge, so percent is a lookup
local CURVE = { { 4.20, 100 }, { 4.05, 90 }, { 3.95, 80 }, { 3.87, 70 }, { 3.80, 60 },
  { 3.73, 50 }, { 3.68, 40 }, { 3.62, 30 }, { 3.55, 20 }, { 3.45, 10 }, { 3.30, 5 }, { 3.00, 0 } }
local function curvePercent(v)
  if v >= CURVE[1][1] then return 100 end
  for i = 2, #CURVE do
    local hi, lo = CURVE[i - 1], CURVE[i]
    if v >= lo[1] then return lo[2] + (v - lo[1]) * (hi[2] - lo[2]) / (hi[1] - lo[1]) end
  end
  return 0
end

local function level(v, limits)
  return (v <= limits.land and RED) or (v <= limits.low and AMBER) or ON
end

-- "ANGL" armed; "ANGL*" disarmed; "ANGL!" disarmed and arming is blocked
local function flightMode()
  local fm = getValue("FM")
  if type(fm) ~= "string" or fm == "" then return nil, false end
  local bare = string.sub(fm, 1, 4) == "!FS!" and "!FS!" or string.match(fm, "^(%w+)") or fm
  return MODE[bare] or bare, #bare == #fm
end

-- No telemetry sensor carries the drone's temperature, so ask Betaflight for its
-- status (MSP over CRSF, as SCRIPTS/BF does). Read-only. The reply fits one frame:
-- radio, drone, header, size, command, then the status itself.
local MSP_STATUS_EX = 150
local function readHeat(w)
  if not crossfireTelemetryPop then return nil end
  local now = getTime()
  for _ = 1, 4 do
    local kind, f = crossfireTelemetryPop()
    if not kind then break end
    -- 0x30: first chunk, MSP v1, no error
    if kind == 0x7B and f[1] == 0xEA and f[2] == 0xC8 and (f[3] & 0xF0) == 0x30
       and f[5] == MSP_STATUS_EX and #f >= 21 then
      local at = 5 + 16 + f[21] + 6 + 1          -- f[21]: how many extra flag bytes follow
      if f[at + 1] and at + 1 <= 5 + f[4] then
        w.heat, w.heatAt = f[at] + f[at + 1] * 256, now
      end
    end
  end
  if getRSSI() > 0 and now - (w.asked or -ASK) >= ASK then
    w.asked = now
    crossfireTelemetryPush(0x7A, { 0xC8, 0xEA, 0x30, 0, MSP_STATUS_EX, MSP_STATUS_EX })
  end
  -- 0 means this board cannot measure it
  return w.heat and w.heat > 0 and now - w.heatAt < STALE and w.heat or nil
end

local function readState(w)
  local c, d = w.cfg, {}
  d.linked = getRSSI() > 0
  if d.linked then d.mode, d.armed = flightMode() end
  local ready = w.names.SE and w.ids.SE and posOf(w.ids.SE) == 3

  local flying
  if d.linked and d.mode then flying = d.armed
  elseif d.linked then flying = ready              -- telemetry is off: trust SE
  else flying = w.flying and ready end             -- link lost in the air
  local now = getTime()
  if flying and not w.flying then
    w.start, w.minute, w.said = now, 0, nil
  elseif w.flying and not flying and w.secs >= MIN_FLIGHT then
    w.lastFlight = w.secs
  end
  if flying ~= w.flying then w.swap = now end
  w.flying = flying
  if flying then w.secs = (now - w.start) / 100 end

  if flying and not d.linked then d.state, d.color = "Link lost", RED
  elseif flying and d.mode then d.state, d.color = "Armed", RED
  elseif flying then d.state, d.color = "SE down", AMBER
  elseif not d.linked then d.state, d.color = "No link", TRACK
  elseif ready then d.state, d.color = "Not armed", AMBER
  else d.state, d.color = "Safe", ON end

  -- Smoothed, so a throttle punch does not call out a low battery
  local v = d.linked and number("RxBt") or 0
  if v > 2.5 then w.volts = w.volts and w.volts * 0.95 + v * 0.05 or v end
  d.volts = w.volts
  if d.volts then
    d.pct = clamp((d.volts - c.drone.land) / (c.drone.full - c.drone.land) * 100)
    d.vcolor = d.linked and level(d.volts, c.drone) or DIM
  end
  d.radio  = number("tx-voltage")
  d.rpct   = curvePercent(d.radio / c.radio.cells)
  d.rcolor = level(d.radio, c.radio)
  d.lq     = d.linked and number("RQly") or 0
  d.lcolor = level(d.lq, c.link)
  d.heat   = readHeat(w)
  if d.heat then
    d.hcolor = (not d.linked and DIM) or (d.heat >= c.heat.hot and RED) or (d.heat >= c.heat.warm and AMBER) or DIM
  end

  -- What the drone's panel should warn about: its battery first, then its heat
  d.alarm = GLOW[d.vcolor or 0] and d.vcolor or d.hcolor

  d.extras = {}
  for _, s in ipairs(w.switches) do
    local pos  = posOf(w.ids[s])
    local name = nameOf(w, s, pos)
    watch(w, s, pos, name, s == "SE")   -- arming has its own animation
    if s ~= "SA" and s ~= "SE" and w.names[s] and not c.resting[name] then
      d.extras[#d.extras + 1] = name
      if c.caution[name] then d.caution = true end
    end
  end
  if w.video then
    for i, id in ipairs(w.video) do if posOf(id) == 3 then d.power = i end end
    if d.power then watch(w, "Video", d.power, w.names.video[d.power]) end
  end
  return d
end

local function sayVolts(v) playNumber(round(v * 10), UNIT_VOLTS, PREC1) end

local function alerts(w, d)
  if w.talk then
    local pos = posOf(w.talk)
    if pos == 3 and w.talkPos and w.talkPos ~= 3 then
      if d.linked and d.volts then sayVolts(d.volts) end
      playDuration(round(w.flying and w.secs or w.lastFlight or 0))
    end
    w.talkPos = pos
  end
  local now, c = getTime(), w.cfg.drone
  -- On the ground too: without airflow is when a small drone gets hottest
  if d.linked and d.heat and d.heat >= w.cfg.heat.hot and now - (w.heatSaid or -REPEAT) >= REPEAT then
    playFile("danger.wav"); playNumber(d.heat, UNIT_CELSIUS)
    w.heatSaid = now
  end
  if not w.flying then return end
  if d.linked and d.volts and d.volts <= c.land then
    if w.said ~= "land" or now - w.saidAt >= REPEAT then
      playFile("danger.wav"); playFile("lowbat.wav")
      w.said, w.saidAt = "land", now
    end
  elseif d.linked and d.volts and d.volts <= c.low and not w.said then
    playFile("lowbat.wav"); sayVolts(d.volts)
    w.said, w.saidAt = "low", now
  end
  local minute = math.floor(w.secs / 60)
  if minute > w.minute then
    w.minute = minute
    playDuration(minute * 60)
  end
end

-- ---------- drawing ----------

local function meter(x, y, w, h, pct, c)
  fill(x, y, w, h, TRACK)
  if pct > 0 then fill(x, y, math.max(2, round(w * pct / 100)), h, c) end
end

-- The drone from above: four ducts round a body, blades turned by `turn`
local function drawWhoop(cx, cy, s, turn, c)
  local d, r, b = round(s * 0.55), round(s * 0.42), round(s * 0.2)
  lcd.setColor(CUSTOM_COLOR, c)
  for i = 0, 3 do
    local x, y = cx + (i % 2 == 0 and -d or d), cy + (i < 2 and -d or d)
    local a    = ((i == 0 or i == 3) and turn or -turn) + i
    local bx, by = round(math.cos(a) * (r - 1)), round(math.sin(a) * (r - 1))
    lcd.drawCircle(x, y, r, CUSTOM_COLOR)
    if r > 10 then lcd.drawCircle(x, y, r - 1, CUSTOM_COLOR) end
    lcd.drawLine(x - bx, y - by, x + bx, y + by, SOLID, CUSTOM_COLOR)
  end
  lcd.drawFilledRectangle(cx - b, cy - b - 1, 2 * b, 2 * b + 2, CUSTOM_COLOR)
end
local function bladeAngle(w, moving)
  return moving and w.cfg.animate and getTime() * 0.17 or 0.6
end

local function pill(right, y, s, c)
  local w = lcd.sizeText(s, 0) + 20
  panel(right - w, y, w, 24, c)
  text(right - math.floor(w / 2), y + 3, s, CENTER, c == TRACK and TEXT or ONTEXT)
end

local function heatText(d) return d.heat .. "°C" end
local function voltText(v) return v and string.format("%.2f", v) or "--" end

local function drawBattery(x, y, w, label, volts, digits, bar, c, back, exact)
  panel(x, y, w, 54, back)
  text(x + 10, y + 5, label, SMLSIZE, DIM)
  text(x + 10, y + 23, volts and round(exact) .. "%" or "No data", SMLSIZE, DIM)
  text(x + w - 10, y + 8, volts and string.format(digits, volts) .. " V" or "--",
       MIDSIZE + RIGHT, (c == ON or not volts) and TEXT or c)
  meter(x + 10, y + 43, w - 20, 5, bar, c or TRACK)
end

local function drawKnobCard(w, r, x, y, cw)
  local hot = isHot(w, r.name)
  panel(x, y, cw, 50, PANEL)
  text(x + 10, y + 10, r.name, 0, hot and AMBER or ON)
  text(x + 36, y + 10, r.label, 0, TEXT)
  text(x + cw - 10, y + 6, r.value, MIDSIZE + RIGHT, hot and AMBER or TEXT)
  local bw = cw - 20
  if r.step then
    local sw = math.floor((bw - 8) / 3)
    for i = 0, 2 do fill(x + 10 + i * (sw + 4), y + 38, sw, 5, TRACK) end
    local at = glide(w, r.name, r.step) - 1
    fill(x + 10 + round(at * (sw + 4)), y + 38, sw, 5, hot and AMBER or ON)
  else
    meter(x + 10, y + 38, bw, 5, glide(w, r.name, r.pct, 0), hot and AMBER or ON)
  end
end

local function drawSwitch(w, name, x, y, cw, h)
  panel(x, y, cw, h, PANEL)
  local mid = x + math.floor(cw / 2)
  text(mid, y + 4, name, CENTER, TEXT)
  local now   = posOf(w.ids[name])
  local list  = w.types[name] == SW_3POS and { 1, 2, 3 } or { 1, 3 }
  local rh    = math.floor((h - 28) / #list)
  local row   = 1
  for i, pos in ipairs(list) do if pos == now then row = i end end
  local at    = glide(w, name, row)
  local c     = (isHot(w, name) or w.cfg.caution[nameOf(w, name, now)]) and AMBER or ON
  panel(x + 4, y + 25 + round((at - 1) * rh), cw - 8, rh - 2, c)
  for i, pos in ipairs(list) do
    text(mid, y + 25 + (i - 1) * rh + math.floor((rh - 18) / 2), nameOf(w, name, pos),
         SMLSIZE + CENTER, math.abs(at - i) < 0.5 and ONTEXT or DIM)
  end
end

local function drawVideo(w, d, x, y, width, h)
  panel(x, y, width, h, PANEL)
  local mid = y + math.floor((h - 16) / 2)
  text(x + 10, mid, "Video mW", SMLSIZE, DIM)
  local sw = math.floor((width - 84) / #w.video)
  local at = d.power and glide(w, "Video", d.power) or 0
  if d.power then
    -- Pit in the air means no picture
    local c = (isHot(w, "Video") or (w.flying and d.power == 1)) and AMBER or ON
    panel(x + 80 + round((at - 1) * sw), y + 5, sw - 4, h - 10, c)
  end
  for i, label in ipairs(w.names.video) do
    text(x + 80 + (i - 1) * sw + math.floor((sw - 4) / 2), mid - 2, label, CENTER,
         math.abs(at - i) < 0.5 and ONTEXT or DIM)
  end
end

-- How open the "moved" banner is, 0 to 1
local function popSize(w)
  local age = w.pop and getTime() - w.pop.t or HOT
  if age >= HOT then return 0 end
  return w.cfg.animate and math.min(1, (age + 5) / EDGE, (HOT - age) / EDGE) or 1
end

local function drawPop(w, x, y, width, h, size)
  if size <= 0 then return end
  local open = math.max(5, round(h * size))
  panel(x, y + math.floor((h - open) / 2), width, open, AMBER)
  if size < 0.7 then return end
  local label = w.pop.label .. ((w.pop.name == "Video" and tonumber(w.pop.label)) and " mW" or "")
  panel(x, y, width, h, AMBER)
  text(x + 16, y + math.floor((h - 26) / 2), w.pop.name, MIDSIZE, ONTEXT)
  text(x + math.floor(width / 2), y + math.floor((h - 36) / 2), label, DBLSIZE + CENTER, ONTEXT)
end

local function drawSetup(w, d, width, height)
  local half  = math.floor((width - 20) / 2)
  local right = width - 8 - half
  drawWhoop(21, 17, 13, bladeAngle(w, false), d.linked and ON or TRACK)
  text(42, 7, w.model, 0, TEXT)
  local pw = lcd.sizeText(d.state, 0) + 20
  pill(width - 8, 5, d.state, d.color)
  local note = d.linked and "Link " .. round(d.lq) .. "%" or ""
  if w.lastFlight then note = "Last " .. clock(w.lastFlight) .. "    " .. note end
  text(width - 20 - pw, 9, note, SMLSIZE + RIGHT, DIM)

  drawBattery(8, 38, half, "Drone battery", d.volts, "%.2f",
              glide(w, "drone", d.volts and d.pct or 0, 0), d.vcolor, alive(w, d.alarm), d.pct)
  if d.heat then text(60, 61, heatText(d), SMLSIZE, d.hcolor) end
  drawBattery(right, 38, half, "Radio battery", d.radio, "%.1f",
              glide(w, "radio", d.rpct, 0), d.rcolor, alive(w, d.rcolor), d.rpct)

  local pop = popSize(w)
  if pop < 1 then
    for i, r in ipairs(w.knobs) do drawKnobCard(w, r, i == 1 and 8 or right, 97, half) end
  end
  drawPop(w, 8, 97, width - 16, 50, pop)

  local vh = w.video and 42 or 0
  local cw = math.floor((width - 12) / math.max(1, #w.switches))
  for i, s in ipairs(w.switches) do
    drawSwitch(w, s, 8 + (i - 1) * cw, 152, cw - 4, height - 152 - 8 - vh)
  end
  if w.video then drawVideo(w, d, 8, height - 46, width - 16, 38) end
end

local function drawTile(x, y, w, h, label, value, c, back)
  panel(x, y, w, h, back or PANEL)
  text(x + 10, y + 6, label, SMLSIZE, DIM)
  text(x + 10, y + math.floor((h - 36) / 2) + 9, value, #value > 5 and MIDSIZE or DBLSIZE, c)
end

local function drawFlight(w, d, width, height)
  drawWhoop(21, 17, 13, bladeAngle(w, d.linked), d.linked and TEXT or RED)
  text(42, 7, w.model, 0, TEXT)
  text(math.floor(width / 2), 3, d.mode or "", MIDSIZE + CENTER, TEXT)
  pill(width - 8, 6, d.state, d.color)

  -- Shorter zones (with the top bar) give up space here and in the tiles
  local cut  = math.floor(math.max(0, 320 - height) / 2)
  local vh   = w.video and 54 or 0
  local hero = 132 - cut + (w.video and 0 or 27)
  local bw   = math.floor(width * 0.61)
  panel(8, 40, bw, hero, alive(w, d.alarm))
  text(20, 46, "Drone", SMLSIZE, DIM)
  if d.heat then text(bw - 4, 43, heatText(d), MIDSIZE + RIGHT, d.hcolor) end
  local vc = (d.vcolor == ON and TEXT) or d.vcolor or DIM
  local s  = voltText(d.volts)
  text(18, 40 + math.floor((hero - 74) / 2), s, XXLSIZE, vc)
  text(24 + lcd.sizeText(s, XXLSIZE), 72 + math.floor((hero - 74) / 2), "V", MIDSIZE, DIM)
  if d.pct then text(bw - 4, 64 + math.floor((hero - 74) / 2), round(d.pct) .. "%", DBLSIZE + RIGHT, vc) end
  meter(20, 40 + hero - 20, bw - 24, 11, glide(w, "drone", d.pct or 0, 0), d.vcolor or TRACK)

  local tx = 8 + bw + 6
  local tw = width - 8 - tx
  panel(tx, 40, tw, hero, PANEL)
  text(tx + 12, 46, "Flight time", SMLSIZE, DIM)
  local t = clock(w.secs)
  text(tx + math.floor(tw / 2), 40 + math.floor((hero - 74) / 2), t,
       (#t > 4 and DBLSIZE or XXLSIZE) + CENTER, TEXT)
  text(tx + math.floor(tw / 2), 40 + hero - 24, table.concat(d.extras, ", "),
       SMLSIZE + CENTER, d.caution and AMBER or ON)

  local y  = 40 + hero + 6
  local th = height - y - 8 - vh
  local pop = popSize(w)
  if pop < 1 then
    local tile = math.floor((width - 12) / 4)
    drawTile(8, y, tile - 4, th, "Radio", round(d.rpct) .. "%", d.rcolor == ON and TEXT or d.rcolor,
             alive(w, d.rcolor))
    drawTile(8 + tile, y, tile - 4, th, "Link", d.linked and round(d.lq) .. "%" or "Lost",
             d.lcolor == ON and TEXT or d.lcolor, alive(w, d.lcolor))
    for i, r in ipairs(w.knobs) do
      drawTile(8 + tile * (i + 1), y, tile - 4, th, r.name .. " " .. r.label, r.value,
               isHot(w, r.name) and AMBER or TEXT)
    end
  end
  drawPop(w, 8, y, width - 16, th, pop)
  if w.video then drawVideo(w, d, 8, height - 56, width - 16, 48) end
end

-- Arming flies the drone up the screen and leaves the flight view behind it;
-- disarming lands it on the setup view, with the length of the flight. The first
-- half covers the old view, the second half uncovers the new one.
local function drawSwap(w, d, width, height)
  local t = w.swap and w.cfg.animate and (getTime() - w.swap) / SWAP or 1
  if t >= 1 then w.swap = nil end
  local view = w.flying
  if t < 0.5 then view = not view end
  if view then drawFlight(w, d, width, height) else drawSetup(w, d, width, height) end
  if t >= 1 then return end

  local covering = t < 0.5
  local p    = covering and (2 * t) ^ 2 or 1 - (2 - 2 * t) ^ 2
  local gone = round(height * p)
  local top  = covering == w.flying and height - gone or 0
  if not covering and not w.flying then top = gone end
  local size = covering and gone or height - gone
  fill(0, top, width, size, BG)

  local mid = math.floor(height / 2)
  if covering then
    local y = w.flying and height - gone or gone
    drawWhoop(math.floor(width / 2), math.max(44, math.min(height - 44, y)), 40,
              bladeAngle(w, true), d.color == TRACK and TEXT or d.color)
  end
  if size > height * 0.75 then
    local s = w.flying and d.state or (w.secs >= MIN_FLIGHT and "Flew " .. clock(w.secs)) or d.state
    local y = covering and (w.flying and mid + 40 or mid - 76) or mid - 18
    text(math.floor(width / 2), y, s, DBLSIZE + CENTER, TEXT)
  end
end

-- Small zones: the drone's battery, and flight time if it fits
local function drawSmall(w, d, height)
  text(4, 2, voltText(d.volts) .. " V", height >= 40 and MIDSIZE or SMLSIZE,
       (d.vcolor == ON and TEXT) or d.vcolor or DIM)
  if height >= 60 then
    text(4, 34, clock(w.flying and w.secs or w.lastFlight or 0) .. "  " .. d.state, SMLSIZE, DIM)
  end
end

-- ---------- lifecycle ----------

local function loadConfig()
  local ok, cfg = pcall(loadScript("/WIDGETS/KnobView/config.lua"))
  if ok and type(cfg) == "table" then return cfg end
  return nil
end

local function setup(w)
  w.cfg = loadConfig()
  if not w.cfg then return end
  w.model = model.getInfo().name
  w.names = w.cfg.models[w.model] or {}
  w.ids, w.types, w.pots, w.switches = {}, {}, {}, {}
  w.last, w.hot, w.pop, w.map, w.next = {}, {}, nil, nil, nil
  w.at, w.decay, w.drawn, w.swap = {}, 1, nil, nil
  w.video, w.talk, w.talkPos = nil, nil, nil
  for _, p in ipairs(POTS) do
    local f = getFieldInfo(p[2])
    if f then w.ids[p[1]] = f.id; w.pots[#w.pots + 1] = p[1] end
  end
  for _, s in ipairs(SWITCHES) do
    local f = getFieldInfo(s)
    if f then
      w.ids[s], w.types[s] = f.id, getSwitchInfo(f.id).type
      if w.types[s] ~= SW_NONE then w.switches[#w.switches + 1] = s end
    end
  end
  local function button(s)
    local f = getFieldInfo(s)
    local info = f and getSwitchInfo(f.id)
    return info and info.type ~= SW_NONE and f.id or nil
  end
  if w.names.video then
    local ids = {}
    for i, s in ipairs(VIDEO) do ids[i] = button(s) end
    local all = true
    for i = 1, #VIDEO do all = all and ids[i] ~= nil end
    if all then w.video = ids end
    w.talk = button(TALK)
  end
end

local function create(zone, options)
  local w = { zone = zone, options = options, secs = 0, minute = 0, flying = false }
  setup(w)
  return w
end

local function update(w, options)
  w.options = options
  setup(w)
end

-- Runs whether or not the widget is on screen, so alerts are never missed
local function tick(w)
  scanStep(w)
  if not w.map then return nil end
  w.knobs = {}
  for i, p in ipairs(w.pots) do w.knobs[i] = readKnob(w, p) end
  local d = readState(w)
  alerts(w, d)
  return d
end

local function background(w)
  if w.cfg then tick(w) end
end

local function refresh(w, event)
  local width, height = w.zone.w, w.zone.h
  if event ~= nil then width, height = LCD_W, LCD_H end
  local full = height >= 200 and width >= 400
  if full then fill(0, 0, width, height, BG) end
  if not w.cfg then
    text(8, 5, "KnobView: config.lua has an error", SMLSIZE, RED)
    return
  end
  -- How much of the distance is left after this frame: half every 40 ms
  local now = getTime()
  w.decay = 0.5 ^ ((now - (w.drawn or now)) / 4)
  w.drawn = now
  local d = tick(w)
  if not d then text(8, 5, "Reading model...", SMLSIZE, DIM)
  elseif not full then drawSmall(w, d, height)
  else drawSwap(w, d, width, height) end
end

return { name = "KnobView", options = {}, create = create, update = update,
         refresh = refresh, background = background }
