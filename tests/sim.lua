-- A stand-in for the radio's Lua API, shared by the tests and the preview. It may only
-- offer what the radio's own firmware has: see firmware_api.txt.
-- The host provides host_rect(x,y,w,h,rgb), host_text(x,y,s,px,align,rgb),
-- host_width(s,px), host_circle(x,y,r,rgb), host_mask(id,w,h,pixels), host_icon(id,x,y,rgb),
-- host_line(x1,y1,x2,y2,rgb) and host_say(what).
SIM = { logic = {}, heat = 43, asked = 0, replies = {}, t = 0, val = {}, sensor = {}, link = true, fm = "AIR*" }
LCD_W, LCD_H = 480, 320
SMLSIZE, MIDSIZE, DBLSIZE, XXLSIZE = 2, 3, 4, 5
CENTER, RIGHT, CUSTOM_COLOR = 16, 32, 64
UNIT_VOLTS, UNIT_CELSIUS, PREC1 = 1, 11, 32
local PX = { [0] = 16, [2] = 13, [3] = 24, [4] = 32, [5] = 64 }
local color = 0
SOLID = 255
local known, count, HEX = {}, 0, {}
for i = 0, 15 do HEX[string.char(i * 17)] = string.format("%x", i) end
lcd = {
  RGB = function(r, g, b) return r * 65536 + g * 256 + b end,
  setColor = function(_, c) color = c end,
  drawFilledRectangle = function(x, y, w, h) host_rect(x, y, w, h, color) end,
  drawCircle = function(x, y, r) host_circle(x, y, r, color) end,
  drawLine = function(a, b, c, d) host_line(a, b, c, d, color) end,
  drawBitmapPattern = function(m, x, y) host_icon(known[m], x, y, color) end,
  drawText = function(x, y, s, f)
    host_text(x, y, tostring(s), PX[f % 16], (f // 16) % 4, color)
  end,
  sizeText = function(s, f) return math.floor(host_width(s, PX[f % 16])), PX[f % 16] end,
}
function playFile(f) host_say(f) end
function playNumber(n, unit)
  host_say(unit == UNIT_CELSIUS and n .. " degrees" or string.format("%.1f volts", n / 10))
end
-- Betaflight's MSP_STATUS_EX reply, laid out as in msp.c (4.5.3 and later)
function crossfireTelemetryPush(kind, f)
  assert(kind == 0x7A and f[5] == 150 and f[4] == 0, "only a status request is allowed")
  SIM.asked = SIM.asked + 1
  if not SIM.heat then return true end
  local extra = SIM.flagBytes or 1
  local p = { 125,0, 0,0, 33,0, 0,0,0,0, 0, 51,0, 4, 0, extra }
  for _ = 1, extra do p[#p + 1] = 0 end
  for _, b in ipairs { 29, 0,0,0,0, 0, SIM.heat % 256, SIM.heat // 256, 4 } do p[#p + 1] = b end
  local r = { 0xEA, 0xC8, 0x30 + SIM.asked % 16, #p, 150 }
  for _, b in ipairs(p) do r[#r + 1] = b end
  SIM.replies[#SIM.replies + 1] = r
  return true
end
function crossfireTelemetryPop()
  local r = table.remove(SIM.replies, 1)
  if r then return 0x7B, r end
end
function playDuration(s)
  local m = s // 60
  host_say((m > 0 and m .. (m == 1 and " minute " or " minutes ") or "")
           .. ((s % 60 > 0 or m == 0) and s % 60 .. " seconds" or ""))
end
local SRC = { s1 = 100, s2 = 101 }
for i, n in ipairs { "SA","SB","SC","SD","SE","SF","SW1","SW2","SW3","SW4","SW5","SW6" } do
  SRC[n] = 199 + i
end
local function srcId(raw)
  if raw == "P1" then return SRC.s1 elseif raw == "P2" then return SRC.s2 end
  local input = string.match(raw, "^I(%d+)$")
  return input and 1 + tonumber(input) or SRC[raw] or 300
end
function SIM.set(name, v) SIM.val[SRC[name]] = v end
function getTime() return SIM.t end
function getDateTime() return { year = 2026, mon = 12, day = 31, hour = 14, min = 5, sec = 0 } end
-- The radio's card: the same few functions as EdgeTX's liolib.c, on files kept in SIM.files.
-- SIM.card = "gone" fails to open files; a number is how many characters still get written.
SIM.files, SIM.writes = {}, 0
function fstat(path) return SIM.files[path] and { size = #SIM.files[path] } end
io = {
  open = function(path, mode)
    if SIM.card == "gone" or mode == "r" and not SIM.files[path] then return nil, "error" end
    SIM.files[path] = mode ~= "w" and SIM.files[path] or ""
    return { path = path, at = 0 }
  end,
  seek = function(f, to) f.at = to; return 0 end,
  read = function(f, n)
    local s = string.sub(SIM.files[f.path], f.at + 1, f.at + n); f.at = f.at + #s; return s
  end,
  write = function(f, s)
    SIM.writes = SIM.writes + 1
    SIM.files[f.path] = SIM.files[f.path] .. (type(SIM.card) == "number" and string.sub(s, 1, SIM.card) or s)
    return f
  end,
  close = function() end,
}
function getRSSI() return SIM.link and 90 or 0 end
-- Like the radio: SA to SF have names here, SW1 to SW6 do not
function getFieldInfo(n)
  if SRC[n] and not string.find(n, "^SW") then return { id = SRC[n], name = n } end
end
function getValue(id)
  if id == "FM" then return SIM.fm or 0 end   -- EdgeTX gives 0 for an unknown sensor
  if type(id) == "string" then return SIM.sensor[id] or 0 end
  return SIM.val[id] or -1024
end
function getTrainerStatus() return SIM.trainer or 0 end
function getLogicalSwitchValue(i) return SIM.logic[i + 1] or false end
model = {
  getInfo = function() return { name = SIM.model.name } end,
  getMixesCount = function(ch) return #(SIM.model.mixes[ch + 1] or {}) end,
  getMix = function(ch, i)
    local m = SIM.model.mixes[ch + 1][i + 1]
    -- As stored, like the radio: ten bits, so -25 is handed out as 999
    return { source = srcId(m.src), weight = m.weight % 1024, offset = m.offset % 1024,
             multiplex = m.mltpx, switch = m.switch, curveValue = 0 }
  end,
}
-- Hands every icon to the host while loading, so that drawing one costs as little as on the radio.
-- DENSE: the preview has icons with twice the pixels, like the rest of its picture
local function learn(m)
  local w, h = string.byte(m, 1) + 256 * string.byte(m, 2), string.byte(m, 3) + 256 * string.byte(m, 4)
  assert(#m == 4 + w * h, "not an icon")
  count = count + 1; known[m] = count
  host_mask(count, w // (DENSE or 1), h // (DENSE or 1), (string.gsub(string.sub(m, 5), ".", HEX)))
end
function loadScript(path)
  if string.find(path, "icons") then
    return ICONS_CHUNK and function()
      local icons = ICONS_CHUNK()
      for _, m in pairs(icons.small) do learn(m) end
      for _, m in pairs(icons.big) do learn(m) end
      return icons
    end
  end
  return CONFIG_CHUNK
end
