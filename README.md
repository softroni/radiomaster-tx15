# radiomaster-tx15

EdgeTX Lua for the RadioMaster TX15 / TX15 Max (480x320, EdgeTX 3.0).

## KnobView

Full-screen widget with two views that swap when the drone arms.

- **Setup (disarmed):** drone and radio battery, drone temperature, what S1 and S2 do, every position of
  every switch with the current one lit, video power.
- **Flight (armed):** drone battery, flight time, link, radio battery,
  knob values, video power. A flipped switch shows large for 1.5 seconds.
- **Spoken:** low battery, land now, too hot, mode changes, each minute flown. SW6 reads
  out the drone battery and flight time.

- **Movement:** a drone takes off when you arm and lands when you disarm, highlights slide,
  and a panel that needs attention breathes. Numbers never animate. Turn it off with
  `animate = false` in the config.

Channels and the throttle cap are read live from the model's mixes. What each control does
on the drone is named in `WIDGETS/KnobView/config.lua`, along with the warning limits.

Drone battery, flight mode and temperature need `feature TELEMETRY` in Betaflight.
Temperature is the flight controller's processor. The radio asks for it every 10 seconds, and
only while the drone is safe, because a request takes stick updates away.

SE changes the view and the timer at once. The label then follows the drone: *Arming* until it
reports armed, *Not confirmed* if it has not after 15 seconds, *Disarming* until it reports safe.

`SOUNDS/en/SYSTEM/sensorko.wav` is silence. It replaces the radio's "sensor lost" voice, which
says that one reading is late. "Telemetry lost" and the signal warnings still speak.

Install: copy `WIDGETS/KnobView` to `/WIDGETS/` on the radio, then add it to a
full-screen layout from the screen settings.

Video power is on SW1 to SW5: Pit, 400, 200, 100, 25 mW. The radio comes back with the last
one chosen. If its buttons glitch while it starts, the highest number wins, which is 25.

The radio's own settings (video power buttons, KnobView screen, steady brightness) are made
from a copy of its card, then written and read back:

    python tools/setup_radio.py BACKUP PLANNED
    python tools/install_radio.py BACKUP PLANNED

## Checks

Both need `lupa`; the first also needs `pillow` and a copy of the radio's `MODELS` folder.

- `python tests/test_knobview.py [MODELS folder]` runs the widget on a simulated radio.
- `python tests/check_drones.py [folder]` lists where each drone's newest Betaflight
  backup differs from the names on screen.

Preview: `python3 preview/build.py`, then open `preview/index.html`.
