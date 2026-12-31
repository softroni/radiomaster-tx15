-- KnobView -- every control and battery at a glance, for the ground and the air.
-- Radio: RadioMaster TX15 / TX15 Max (480x320), EdgeTX 3.0
-- Path : /WIDGETS/KnobView/main.lua   Names: config.lua   Icons: icons.lua
--
-- Disarmed: setup view, with every switch position. Armed: flight view, with
-- only what matters in the air. Spoken alerts work in both, and off screen.
--
-- The model is scanned a few channels per frame because EdgeTX limits how much
-- Lua may run in one refresh.

local POTS     = { { "S1", "s1" }, { "S2", "s2" } }
local SWITCHES = { "SA", "SB", "SC", "SD", "SE", "SF" }
local TWO_WAY  = { SE = true, SF = true }   -- the others have three positions
local BUTTONS  = 6      -- SW1 to SW6
local POS      = { "up", "mid", "down" }

local MUL       = 1      -- MLTPX_MUL in EdgeTX myeeprom.h (ADD is 0)
local CHANNELS  = 32
local PER_FRAME = 2      -- channels scanned per frame
local RESCAN    = 500    -- 5 s, in 10 ms ticks
local HOT       = 150    -- show a moved control large for 1.5 s
local REPEAT    = 1000   -- repeat the "land now" warning every 10 s
local SWAP      = 80     -- take-off and landing, 0.8 s
local PIT_HOLD  = 100    -- SW5 must be held for 1 s, see tools/setup_radio.py
local EDGE      = 15     -- opening and closing of the "moved" banner
local MIN_FLIGHT = 5     -- seconds; shorter is not a flight
local GAP       = 300    -- a link that was away for 3 s may come back with another battery
local SETTLE    = 200    -- its reports take up to 2 s to arrive
local METER     = 3      -- mAh; a drone that never reports as much has no current meter
local ASK       = 1000   -- on the ground, ask the drone for its temperature every 10 s
local STALE     = 3500   -- and forget the last answer after 35 s
local SAVE      = 100    -- save the time 1 s after landing, when the animation is over
local WAIT      = 1500   -- the drone's reports can be slow: allow 15 s to confirm arming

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
local BLUE   = lcd.RGB(110, 178, 245)
local VIOLET = lcd.RGB(184, 160, 248)
local YELLOW = lcd.RGB(238, 222, 104)
local ORANGE = lcd.RGB(250, 158, 84)
local ONTEXT = lcd.RGB(4, 40, 34)     -- dark text on any of the seven above
-- Green is where a switch rests. Video power has the colours of the lights on SW1 to SW5
local BY_POS   = { ON, BLUE, VIOLET }
local BY_POWER = { ON, YELLOW, ORANGE, RED, BLUE }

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

-- Icons are optional: without icons.lua, or for a name it does not know, only the words show
local SMALL, BIG = 18, 28
local icons = nil
local function icon(x, y, name, c, big)
  local art = (big and icons.big or icons.small)[name]
  if not art then return 0 end
  lcd.setColor(CUSTOM_COLOR, c)
  lcd.drawBitmapPattern(art, x, y, CUSTOM_COLOR)
  return big and BIG or SMALL
end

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

-- EdgeTX hands out a mix's weight and offset as it stores them: ten bits with a sign, so
-- -25 arrives as 999. An eleventh bit means "use another source", which gives nil here.
local function stored(v)
  if v >= 1024 then return nil end
  v = v % 1024
  return v < 512 and v or v - 1024
end

-- A knob that multiplies/offsets another source caps that channel. Returns the
-- knob, or nil when the mix is anything fancier.
local function limiterOf(lines)
  if #lines < 2 or lines[1].switch ~= 0 or lines[1].curveValue ~= 0 then return nil end
  for _, m in ipairs(lines) do
    if not (m.weight and m.offset) then return nil end
  end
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
  for i = 0, n - 1 do
    local m = model.getMix(ch, i)
    m.weight, m.offset = stored(m.weight), stored(m.offset)
    map.used[m.source] = true
    -- The student's stick may stand in for the first one: same range, so the same limit
    local standIn = #lines == 1 and m.switch ~= 0 and m.multiplex > MUL
                    and m.weight == lines[1].weight and m.offset == lines[1].offset
    if not standIn then lines[#lines + 1] = m end
  end
  if #lines == 1 and not map.channel[lines[1].source] then
    map.channel[lines[1].source] = ch + 1
  end
  local pot = limiterOf(lines)
  if pot then map.limiter[pot] = { ch = ch + 1, lines = lines } end
end

local function scanStep(w)
  local now = getTime()
  -- The model does not change in the air, and an animation needs the time for drawing
  if w.map and (w.flying or w.swap) then return end
  if not w.next then
    if w.map and now - w.scanned < RESCAN then return end
    w.next, w.step = { channel = {}, limiter = {}, used = {} }, 0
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

-- A position has the icon of its name; a knob, a video power and "Off" need some help
local function iconOf(w, name, label)
  local names = w.names[name]
  if label == "Off" then return w.names.off and w.names.off[name] end
  return names and names.steps and names.label or icons.small[label] and label or name
end

-- The colour of a switch position: green where it rests, amber for a warning
local function colorOf(w, name, label, pos)
  if w.cfg.caution[label] then return AMBER end
  return name == "SE" and pos == 3 and RED or BY_POS[pos]
end

-- Remember a control's value; when it changes, highlight it and say it.
local function watch(w, name, value, label, quiet, c)
  local last = w.last[name]
  w.last[name] = value
  if last == nil or last == value then return end
  local now = getTime()
  w.hot[name] = now
  if not quiet then
    -- Already open: change the words without opening it again
    local open = w.pop and now - w.pop.t < HOT - EDGE
    w.pop = { name = name, label = label, t = open and now - EDGE or now, c = c or AMBER }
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
-- Only with `may`, which is never in the air: while ExpressLRS sends a request, it takes
-- the place of every second stick update, and the answer holds up battery and mode.
local MSP_STATUS_EX = 150
local function readHeat(w, may)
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
  if may and now - (w.asked or -ASK) >= ASK then
    w.asked = now
    crossfireTelemetryPush(0x7A, { 0xC8, 0xEA, 0x30, 0, MSP_STATUS_EX, MSP_STATUS_EX })
  end
  -- 0 means this board cannot measure it
  return not w.flying and w.heat and w.heat > 0 and now - w.heatAt < STALE and w.heat or nil
end

-- ---------- time flown on a battery ----------

-- Counts while armed and starts again with every battery. The drone reports the mAh it has used:
-- after a lost signal they go on, but a drone that got a new battery starts again near zero.
-- Without a current meter they stay at zero, and then a new link on the ground is a new battery.

-- A file per drone in /LOGS, where an update of the widget cannot delete it. Each landing adds a
-- line, and the last whole line counts, so if the power goes while saving, only that flight is lost.
local TAIL = 300         -- more than enough for the last few lines

local function logPath(w)
  return "/LOGS/KnobView " .. string.gsub(w.model, "[^%w%-_ ]", "_") .. ".csv"
end

local function readBattery(w)
  w.batt, w.mah, w.before, w.unsaved = 0, 0, nil, 0
  local path = logPath(w)
  local info = fstat(path)
  local f = info and io.open(path, "r")
  if not f then return end
  if info.size > TAIL then io.seek(f, info.size - TAIL) end
  local s = io.read(f, TAIL)
  io.close(f)
  for batt, before, mah in string.gmatch(s, ",(%d+),(%d+),(%d+)\r?\n") do
    w.batt, w.before, w.mah = tonumber(batt), tonumber(before), tonumber(mah)
  end
  if w.before == 0 then w.before = nil end
end

local function saveBattery(w)
  local path = logPath(w)
  local old, t = fstat(path), getDateTime()
  local line = string.format("%d-%02d-%02d,%02d:%02d,%d,%d,%d,%d\n", t.year, t.mon, t.day, t.hour, t.min,
                             w.unsaved, w.batt, w.before or 0, math.floor(w.mah))
  if not old then line = "date,time,seconds flown,this battery,battery before,mAh used\n" .. line end
  local f = io.open(path, "a")
  if f then io.write(f, line); io.close(f) end
  -- Only the size tells whether it reached the card
  local new = fstat(path)
  if new and new.size >= (old and old.size or 0) + #line then w.unsaved = 0 end
end

local function newBattery(w)
  if w.batt >= MIN_FLIGHT then w.before = w.batt end
  w.batt, w.mah, w.minute, w.volts, w.fell = 0, 0, 0, nil, nil
end

local function watchBattery(w, now)
  if not w.seen or now - w.seen > GAP then w.linkAt, w.fresh = now, not w.flying end
  w.seen = now
  local v, mah = number("RxBt"), number("Capa")
  if v > 0 and v <= 2.5 then return end            -- no battery yet: it runs on the computer's USB
  if v > 0 and w.mah >= METER and mah < w.mah / 2 then
    w.fell = w.fell or now
    if now - w.fell > 50 then newBattery(w) end
  else
    w.fell, w.mah = nil, math.max(w.mah, mah)
  end
  if w.fresh and now - w.linkAt > SETTLE then
    w.fresh = false
    if w.mah < METER then newBattery(w) end
  end
end

local function readState(w)
  local c, d = w.cfg, {}
  d.linked = getRSSI() > 0
  if d.linked then d.mode, d.armed = flightMode() end
  local now = getTime()
  if d.linked then watchBattery(w, now) end

  -- SE arms the drone, so the view and the timer follow it at once. The drone's own report
  -- comes seconds later: it confirms, or shows that the drone refused or stopped itself.
  local ready                                      -- SE is down; nil if this model has no SE
  if w.names.SE and w.ids.SE then ready = posOf(w.ids.SE) == 3 end
  if ready and w.ready == false then w.armAt, w.sure, w.sawOff = d.linked and now or nil, false, false end
  w.ready = ready
  local waiting = false
  if ready and d.mode and w.armAt then
    -- "Armed" counts as fresh news only after a "disarmed", or it may be from last time
    if not d.armed then w.sawOff = true elseif w.sawOff then w.sure = true end
    waiting = not w.sure and now - w.armAt < WAIT
  end

  local flying
  if ready == false then flying = false
  elseif not d.linked then flying = w.flying and ready or false   -- link lost in the air
  elseif not d.mode then flying = ready or false                  -- telemetry is off: trust SE
  else flying = d.armed or waiting end
  if flying and not w.flying then
    w.start, w.said, w.real = ready and w.armAt or now, nil, false
  elseif w.flying and not flying then
    if not w.real then w.secs = 0 end              -- the drone never armed: not a flight
    local secs = math.floor(w.secs)
    w.batt, w.unsaved, w.landed = w.batt + secs, w.unsaved + secs, now
  end
  if flying ~= w.flying then w.swap = now end
  w.flying = flying
  if flying then
    w.secs = (now - w.start) / 100
    if d.linked and (d.armed or not d.mode) then w.real = true end
  elseif w.unsaved > 0 and now - w.landed > SAVE then
    w.landed = now + 9 * SAVE                      -- if this fails, try again in 10 s
    saveBattery(w)
  end
  -- Once the drone is gone, its battery is the last one
  if flying or w.seen and now - w.seen <= GAP and now - w.linkAt > SETTLE then
    d.flown, d.last = w.batt + (flying and math.floor(w.secs) or 0), w.before
  else
    d.flown, d.last = 0, w.batt >= MIN_FLIGHT and w.batt or w.before
  end

  if flying and not d.linked then d.state, d.color = "Link lost", RED
  elseif flying and d.armed then d.state, d.color = "Armed", RED
  elseif flying and d.mode then d.state, d.color = "Arming", AMBER
  elseif flying then d.state, d.color = "SE down", AMBER
  elseif not d.linked then d.state, d.color = "No link", TRACK
  elseif ready then d.state, d.color = w.armAt and not w.sure and "Not confirmed" or "Not armed", AMBER
  elseif d.armed then d.state, d.color = "Disarming", AMBER
  else d.state, d.color = "Safe", ON end

  -- Smoothed, so a throttle punch does not call out a low battery
  local v = d.linked and number("RxBt") or 0
  if v > 2.5 then w.volts = w.volts and w.volts * 0.95 + v * 0.05 or v
  elseif v > 0 and not flying then w.volts = nil end   -- the battery was taken off
  d.volts = w.volts
  d.usb   = not d.volts and v > 0   -- too low for a battery: it runs on the computer's USB
  if d.volts then
    d.pct = clamp((d.volts - c.drone.land) / (c.drone.full - c.drone.land) * 100)
    d.vcolor = d.linked and level(d.volts, c.drone) or DIM
  end
  d.radio  = number("tx-voltage")
  d.rpct   = curvePercent(d.radio / c.radio.cells)
  d.rcolor = level(d.radio, c.radio)
  d.lq     = d.linked and number("RQly") or 0
  d.lcolor = level(d.lq, c.link)
  d.heat   = readHeat(w, d.state == "Safe")
  if d.heat then
    d.hcolor = (not d.linked and DIM) or (d.heat >= c.heat.hot and RED) or (d.heat >= c.heat.warm and AMBER) or DIM
  end

  -- What the drone's panel should warn about: its battery first, then its heat
  d.alarm = GLOW[d.vcolor or 0] and d.vcolor or d.hcolor

  d.extras = {}
  for _, s in ipairs(w.switches) do
    local pos  = posOf(w.ids[s])
    local name = nameOf(w, s, pos)
    if s == w.names.student and pos == 2 then
      -- EdgeTX: 1 connected, 3 connected again. Otherwise it ignores the switch, and only you fly
      local t = getTrainerStatus()
      d.student = t == 1 or t == 3
      if not d.student then name = "No student" end
    end
    local k = colorOf(w, s, name, pos)
    watch(w, s, name, name, s == "SE", k)   -- arming has its own animation
    if s ~= "SA" and s ~= "SE" and w.names[s] and not c.resting[name] then
      d.extras[#d.extras + 1] = { name = name, icon = iconOf(w, s, name), c = k }
    end
  end
  if w.video then
    d.power = 1                                    -- also when no button is on
    for i = 2, #w.video - 1 do if posOf(w.video[i]) == 3 then d.power = i end end
    if getLogicalSwitchValue(w.names.pit - 1) then d.power, w.hold = #w.video, nil
    elseif posOf(w.video[#w.video]) == 3 then
      w.hold = w.hold or now
      d.hold = math.min(1, (now - w.hold) / PIT_HOLD)
    else w.hold = nil end
    -- Pit in the air means no picture
    d.pcolor = w.flying and d.power == #w.video and AMBER or BY_POWER[d.power]
    watch(w, "Video", d.power, w.names.video[d.power], false, d.pcolor)
  end
  return d
end

local function sayVolts(v) playNumber(round(v * 10), UNIT_VOLTS, PREC1) end

local function alerts(w, d)
  if w.talk then
    local pos = posOf(w.talk)
    if pos == 3 and w.talkPos and w.talkPos ~= 3 then
      if d.linked and d.volts then sayVolts(d.volts) end
      playDuration(d.flown > 0 and d.flown or d.last or 0)
    end
    w.talkPos = pos
  end
  local now, c = getTime(), w.cfg.drone
  -- Known on the ground only, which is where a small drone gets hottest: no airflow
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
  local minute = math.floor(d.flown / 60)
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
  local i = icons.small[s] and SMALL + 4 or 0
  local w = lcd.sizeText(s, 0) + 20 + i
  local k = c == TRACK and TEXT or ONTEXT
  panel(right - w, y, w, 24, c)
  icon(right - w + 9, y + 3, s, k)
  text(right - 10, y + 3, s, RIGHT, k)
  return right - w
end
-- Small text with its icon, ending at `right`; gives where it starts
local function note(right, y, name, s)
  text(right, y, s, SMLSIZE + RIGHT, DIM)
  local x = right - lcd.sizeText(s, SMLSIZE) - SMALL - 5
  icon(x, y - 2, name, DIM)
  return x
end

local function heatText(d) return d.heat .. "°C" end
local function voltText(v) return v and string.format("%.2f", v) or "--" end

local function drawBattery(x, y, w, name, volts, digits, bar, c, back, exact, none)
  panel(x, y, w, 54, back)
  icon(x + 9, y + 8, name, volts and c or DIM, true)
  text(x + 46, y + 5, name .. " battery", SMLSIZE, DIM)
  local s = volts and round(exact) .. "%" or none
  text(x + 46, y + 23, s, SMLSIZE, DIM)
  text(x + w - 10, y + 8, volts and string.format(digits, volts) .. " V" or "--",
       MIDSIZE + RIGHT, (c == ON or not volts) and TEXT or c)
  meter(x + 10, y + 43, w - 20, 5, bar, c or TRACK)
  return x + 46 + lcd.sizeText(s, SMLSIZE)   -- where that small text ends
end

local function drawKnobCard(w, r, x, y, cw)
  local hot = isHot(w, r.name)
  panel(x, y, cw, 50, PANEL)
  local c   = hot and AMBER or ON
  local at  = x + 10 + icon(x + 9, y + 10, r.label, c)
  at = at > x + 10 and at + 4 or at
  text(at, y + 10, r.name, 0, c)
  text(at + 25, y + 10, r.label, 0, TEXT)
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

local TWO, THREE = { 1, 3 }, { 1, 2, 3 }
local function drawSwitch(w, name, x, y, cw, h)
  panel(x, y, cw, h, PANEL)
  local mid = x + math.floor(cw / 2)
  local now   = posOf(w.ids[name])
  local two   = TWO_WAY[name]
  local list  = two and TWO or THREE
  local rh    = math.floor((h - 28) / #list)
  local at    = glide(w, name, two and (now == 3 and 2 or 1) or now)
  local top   = y + 25 + math.floor((rh - 18) / 2)
  local c     = colorOf(w, name, w.last[name], now)
  local i     = icon(x + 13, y + 4, iconOf(w, name, w.last[name]), c)
  text(i > 0 and x + cw - 14 or mid, y + 4, name, i > 0 and RIGHT or CENTER, TEXT)
  panel(x + 4, y + 25 + round((at - 1) * rh), cw - 8, rh - 2, c)
  for i = 1, #list do
    local near = at - i < 0.5 and i - at < 0.5
    text(mid, top + (i - 1) * rh, nameOf(w, name, list[i]), SMLSIZE + CENTER, near and ONTEXT or DIM)
  end
end

local function drawVideo(w, d, x, y, width, h)
  panel(x, y, width, h, PANEL)
  local mid = y + math.floor((h - 16) / 2)
  icon(x + 9, mid - 2, d.power == #w.video and "Pit" or "Video", d.pcolor)
  text(x + 31, mid, "Video mW", SMLSIZE, DIM)
  local sw = math.floor((width - 98) / #w.video)
  local at = glide(w, "Video", d.power)
  panel(x + 94 + round((at - 1) * sw), y + 5, sw - 4, h - 10, d.pcolor)
  -- Holding the Pit button fills a bar under its name
  if d.hold then fill(x + 94 + (#w.video - 1) * sw, y + h - 8, math.max(2, round((sw - 4) * d.hold)), 3, BLUE) end
  for i, label in ipairs(w.names.video) do
    if i == #w.video and d.power ~= i then label = "Hold: " .. label end
    text(x + 94 + (i - 1) * sw + math.floor((sw - 4) / 2), mid - 2, label, CENTER,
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
  panel(x, y + math.floor((h - open) / 2), width, open, w.pop.c)
  if size < 0.7 then return end
  local label = w.pop.label .. ((w.pop.name == "Video" and tonumber(w.pop.label)) and " mW" or "")
  panel(x, y, width, h, w.pop.c)
  text(x + 16, y + math.floor((h - 26) / 2), w.pop.name, MIDSIZE, ONTEXT)
  text(x + math.floor(width / 2), y + math.floor((h - 36) / 2), label, DBLSIZE + CENTER, ONTEXT)
  icon(x + math.floor((width - lcd.sizeText(label, DBLSIZE)) / 2) - BIG - 12, y + math.floor((h - BIG) / 2),
       iconOf(w, w.pop.name, w.pop.label), ONTEXT, true)
end

local function drawSetup(w, d, width, height)
  local half  = math.floor((width - 20) / 2)
  local right = width - 8 - half
  drawWhoop(21, 17, 13, bladeAngle(w, false), d.linked and ON or TRACK)
  text(42, 7, w.model, 0, TEXT)
  local at = pill(width - 8, 5, d.state, d.color) - 12
  if d.linked then at = note(at, 9, "Link", "Link " .. round(d.lq) .. "%") - 14 end
  -- Time on this battery and the last one: the longest way to say it that the name leaves room for
  local flown = d.flown > 0 and "Flown " .. clock(d.flown)
  local last  = d.last and "Last " .. clock(d.last)
  local room  = at - 42 - lcd.sizeText(w.model, 0) - SMALL - 17
  for _, s in ipairs(flown and { last and flown .. "    " .. last or flown, flown }
                     or last and { "Last battery " .. clock(d.last), last } or {}) do
    if lcd.sizeText(s, SMLSIZE) <= room then note(at, 9, "Clock", s) break end
  end

  local x = drawBattery(8, 38, half, "Drone", d.volts, "%.2f",
                        glide(w, "drone", d.volts and d.pct or 0, 0), d.vcolor, alive(w, d.alarm), d.pct,
                        d.usb and "No battery" or "No data")
  if d.heat then
    x = math.max(82, x + 4)
    text(x + SMALL + 3, 61, heatText(d), SMLSIZE, d.hcolor)
    icon(x, 59, "Heat", d.hcolor)
  end
  drawBattery(right, 38, half, "Radio", d.radio, "%.1f",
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

local function drawTile(x, y, w, h, label, value, c, back, name)
  panel(x, y, w, h, back or PANEL)
  text(x + 10, y + 6, label, SMLSIZE, DIM)
  text(x + 10, y + math.floor((h - 36) / 2) + 9, value, #value > 5 and MIDSIZE or DBLSIZE, c)
  icon(x + w - SMALL - 7, y + h - SMALL - 6, name, DIM)
end

-- The switches that are not at rest, each in its own colour: icon and name, or only the
-- icons when there are too many for that
local function drawExtras(list, mid, y, room)
  local words, wide = true, -10
  for _, e in ipairs(list) do wide = wide + SMALL + 14 + lcd.sizeText(e.name, SMLSIZE) end
  if wide > room then words, wide = false, #list * (SMALL + 10) - 10 end
  local x = mid - math.floor(wide / 2)
  for _, e in ipairs(list) do
    x = x + icon(x, y - 2, e.icon, e.c) + 4
    if words then text(x, y, e.name, SMLSIZE, e.c); x = x + lcd.sizeText(e.name, SMLSIZE) + 10
    else x = x + 6 end
  end
end

local function drawFlight(w, d, width, height)
  drawWhoop(21, 17, 13, bladeAngle(w, d.linked), d.linked and TEXT or RED)
  text(42, 7, d.student and "Student flying" or w.model, 0, d.student and BLUE or TEXT)
  if d.mode then
    text(math.floor(width / 2), 3, d.mode, MIDSIZE + CENTER, TEXT)
    icon(math.floor((width - lcd.sizeText(d.mode, MIDSIZE)) / 2) - SMALL - 6, 9, d.mode, TEXT)
  end
  pill(width - 8, 6, d.state, d.color)

  -- Shorter zones (with the top bar) give up space here and in the tiles
  local cut  = math.floor(math.max(0, 320 - height) / 2)
  local vh   = w.video and 54 or 0
  local hero = 132 - cut + (w.video and 0 or 27)
  local bw   = math.floor(width * 0.61)
  panel(8, 40, bw, hero, alive(w, d.alarm))
  text(20 + 4 + icon(18, 44, "Drone", DIM), 46, "Drone", SMLSIZE, DIM)
  local vc = (d.vcolor == ON and TEXT) or d.vcolor or DIM
  local s  = voltText(d.volts)
  text(18, 40 + math.floor((hero - 74) / 2), s, XXLSIZE, vc)
  text(24 + lcd.sizeText(s, XXLSIZE), 72 + math.floor((hero - 74) / 2), "V", MIDSIZE, DIM)
  if d.pct then text(bw - 4, 64 + math.floor((hero - 74) / 2), round(d.pct) .. "%", DBLSIZE + RIGHT, vc) end
  meter(20, 40 + hero - 20, bw - 24, 11, glide(w, "drone", d.pct or 0, 0), d.vcolor or TRACK)

  local tx = 8 + bw + 6
  local tw = width - 8 - tx
  panel(tx, 40, tw, hero, PANEL)
  text(tx + 14 + icon(tx + 10, 44, "Clock", DIM), 46, "Flown", SMLSIZE, DIM)
  if d.last then
    local s = clock(d.last)
    text(tx + tw - 10, 46, s, SMLSIZE + RIGHT, TEXT)
    text(tx + tw - 14 - lcd.sizeText(s, SMLSIZE), 46, "Last", SMLSIZE + RIGHT, DIM)
  end
  local t = clock(d.flown)
  text(tx + math.floor(tw / 2), 40 + math.floor((hero - 74) / 2), t,
       (#t > 4 and DBLSIZE or XXLSIZE) + CENTER, TEXT)
  drawExtras(d.extras, tx + math.floor(tw / 2), 40 + hero - 24, tw - 16)

  local y  = 40 + hero + 6
  local th = height - y - 8 - vh
  local pop = popSize(w)
  if pop < 1 then
    local tile = math.floor((width - 12) / 4)
    drawTile(8, y, tile - 4, th, "Radio", round(d.rpct) .. "%", d.rcolor == ON and TEXT or d.rcolor,
             alive(w, d.rcolor), "Radio")
    drawTile(8 + tile, y, tile - 4, th, "Link", d.linked and round(d.lq) .. "%" or "Lost",
             d.lcolor == ON and TEXT or d.lcolor, alive(w, d.lcolor), "Link")
    for i, r in ipairs(w.knobs) do
      drawTile(8 + tile * (i + 1), y, tile - 4, th, r.name .. " " .. r.label, r.value,
               isHot(w, r.name) and AMBER or TEXT, nil, r.label)
    end
  end
  drawPop(w, 8, y, width - 16, th, pop)
  if w.video then drawVideo(w, d, 8, height - 56, width - 16, 48) end
end

-- Arming flies the drone up the screen and leaves the flight view behind it;
-- disarming lands it on the setup view, with the time flown on this battery. The first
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
    local s = w.flying and d.state or (w.secs >= MIN_FLIGHT and "Flown " .. clock(w.batt)) or d.state
    local y = covering and (w.flying and mid + 40 or mid - 76) or mid - 18
    text(math.floor(width / 2), y, s, DBLSIZE + CENTER, TEXT)
  end
end

-- Small zones: the drone's battery, and flight time if it fits
local function drawSmall(w, d, height)
  text(4, 2, voltText(d.volts) .. " V", height >= 40 and MIDSIZE or SMLSIZE,
       (d.vcolor == ON and TEXT) or d.vcolor or DIM)
  if height >= 60 then
    text(4, 34, clock(d.flown > 0 and d.flown or d.last or 0) .. "  " .. d.state, SMLSIZE, DIM)
  end
end

-- ---------- lifecycle ----------

local function load(name)
  local ok, t = pcall(loadScript("/WIDGETS/KnobView/" .. name))
  return ok and type(t) == "table" and t or nil
end

local function setup(w)
  w.cfg = load("config.lua")
  icons = icons or load("icons.lua") or { small = {}, big = {} }
  if not w.cfg then return end
  w.model = model.getInfo().name
  w.names = w.cfg.models[w.model] or {}
  w.ids, w.pots, w.switches = {}, {}, {}
  w.last, w.hot, w.pop, w.map, w.next = {}, {}, nil, nil, nil
  w.at, w.decay, w.drawn, w.swap = {}, 1, nil, nil
  w.buttons, w.video, w.talk, w.talkPos = nil, nil, nil, nil
  w.ready, w.armAt, w.hold = nil, nil, nil
  if not w.batt then readBattery(w) end
  w.minute = math.floor(w.batt / 60)
  for _, p in ipairs(POTS) do
    local f = getFieldInfo(p[2])
    if f then w.ids[p[1]] = f.id; w.pots[#w.pots + 1] = p[1] end
  end
  for _, s in ipairs(SWITCHES) do
    local f = getFieldInfo(s)
    if f then w.ids[s] = f.id; w.switches[#w.switches + 1] = s end
  end
  -- EdgeTX cannot look the buttons up by name, but they directly follow the switches
  if w.names.video and w.ids.SA then
    w.buttons = {}
    for i = 1, BUTTONS do w.buttons[i] = w.ids.SA + #SWITCHES + i - 1 end
  end
end

local function create(zone, options)
  local w = { zone = zone, options = options, secs = 0, flying = false }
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
  -- Use the buttons only when the model really sends them to the drone
  local b = w.buttons
  if b and w.map.used[b[2]] and w.map.used[b[4]] then
    w.video, w.talk = { b[1], b[2], b[3], b[4], b[5] }, b[6]
  end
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
