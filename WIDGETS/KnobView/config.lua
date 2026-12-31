-- KnobView names and limits. Edit this file to say what YOUR controls do.
--
-- The radio cannot see Betaflight's Modes tab, so the names live here. They must
-- match the drone: run tests/check_drones.py after changing either side.
--
-- Switch: { up = "...", mid = "...", down = "..." }  (about 10 letters each)
-- Knob:   { label = "...", steps = { low, middle, high } }
-- video:  names for the buttons SW1 to SW5, shown only when they are set up. The first is
--         also what the radio sends when no button is on. The last is Pit, which needs a
--         one-second hold; pit is the logical switch that is on in Pit (tools/setup_radio.py).
-- student: the switch whose middle position lets a student's radio fly too, on
--         the trainer cable (tools/setup_radio.py). The drone is not told about that position.
-- off:    the icon for a switch's "Off". Every other position has the icon of its name, if
--         tools/make_icons.py draws one.
-- A switch with no names shows "?" if it is sent to the drone, "-" if not.

local whoop = {
  SA = { up = "Angle",  mid = "Horizon",    down = "Air" },
  SB = { up = "Off",    mid = "Student fly", down = "Turtle" }, student = "SB",
  SC = { up = "Normal", mid = "Headfree",   down = "Set front" },
  SD = { up = "Off",    mid = "Clean view", down = "Trainer" },
  SE = { up = "Safe",   down = "Armed" },
  SF = { up = "Off",    down = "Beeper" },
  S2 = { label = "Rates", steps = { "Soft", "Normal", "Fast" } },
  video = { "25", "100", "200", "400", "Pit" }, pit = 4,
  off = { SB = "Pilot", SD = "Flight info", SF = "Quiet" },
}

-- What the Meteor does today. Use `whoop` for it once that drone has the same setup.
local meteor = {
  SA = whoop.SA, SC = whoop.SC, SE = whoop.SE, SF = whoop.SF,
  SB = { up = "25 mW", mid = "100 mW", down = "200 mW" },
  SD = { up = "Off",   mid = "Turtle", down = "Trainer" },
  S2 = { label = "LEDs", steps = { "Style 1", "Style 2", "Style 3" } }, off = { SF = "Quiet" },
}

return {
  animate = true,   -- false stops all movement on the screen

  -- By exact model name
  models = {
    ["Meteor 75"] = meteor,
    ["Air 65 II"] = whoop,
  },

  resting = { Off = true, Normal = true, Safe = true },  -- not listed in flight
  caution = { Turtle = true, ["No student"] = true },   -- amber when selected

  -- Volts. Same limits as the WhoopHUD widget.
  drone = { full = 4.35, low = 3.45, land = 3.35 },      -- 1S LiHV
  radio = { cells = 2, low = 7.10, land = 6.80 },        -- 2S Li-ion
  link  = { low = 60, land = 30 },                       -- link quality, %
  heat  = { warm = 70, hot = 80 },                       -- drone processor, Celsius

  -- Spoken when a control moves there. Files in /SOUNDS/en/ on the radio.
  voice = {
    Angle = "angmod.wav", Horizon = "fm-hor.wav", Air = "airmod.wav",
    Turtle = "turton.wav",
    Soft = "rates1.wav", ["S2 Normal"] = "rates2.wav", Fast = "rates3.wav",
  },
}
