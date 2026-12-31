# radiomaster-tx15

EdgeTX Lua for the RadioMaster TX15 / TX15 Max (480x320, EdgeTX 3.0).

## KnobView

Full-screen widget showing what each knob and switch does and its current value.

- Knob and switch roles are read live from the model's mixes and special functions.
- A knob that caps a channel (such as a throttle limiter) shows the real cap.
- A control that moves is highlighted for 1.5 seconds.
- Names the radio cannot know, such as Betaflight modes, go in `WIDGETS/KnobView/config.lua`.

Install: copy `WIDGETS/KnobView` to `/WIDGETS/` on the radio, then add it to a
full-screen layout from the screen settings.

Test: `python tests/test_knobview.py` (needs `lupa` and `pillow`).
