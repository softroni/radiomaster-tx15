-- KnobView names. Edit this file to say what YOUR switches do.
--
-- The radio knows its own mixes and special functions, so KnobView reads those
-- by itself. It cannot know what Betaflight does with a channel: name that here.
--
-- Switch: { up = "...", mid = "...", down = "..." }  (about 9 letters each)
-- Knob:   { label = "...", unit = "percent" }        (0-100% instead of -100..100)
-- Anything left out is filled in from the model, or shows as "-".

return {
  -- Used for every model
  default = {
    SE = { up = "SAFE", down = "ARMED" },
    SF = { down = "Set tilt" },
    -- S2 drives the backlight through the radio's GLOBAL functions, which Lua
    -- cannot read. SE down sets the backlight to minimum; holding SF restores S2.
    S2 = { label = "SCREEN BRIGHT", unit = "percent",
           off = { switch = "SE", pos = "down", unless = "SF",
                   text = "Off while armed" } },
  },

  -- Per model, by exact model name. Example:
  --   ["Air 65 II"] = { SA = { up = "Acro", mid = "Angle", down = "Horizon" } },
  models = {
  },
}
