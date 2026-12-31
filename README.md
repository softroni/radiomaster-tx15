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

Colours: green is the first position of a switch, blue the middle and violet the last; amber is
a warning. Video power has the colours of the lights on its buttons: 25 green, 100 yellow,
200 orange, 400 red, Pit blue.

Drone battery, flight mode and temperature need `feature TELEMETRY` in Betaflight.
Temperature is the flight controller's processor. The radio asks for it every 10 seconds, and
only while the drone is safe, because a request takes stick updates away.

SE changes the view and the timer at once. The label then follows the drone: *Arming* until it
reports armed, *Not confirmed* if it has not after 15 seconds, *Disarming* until it reports safe.

`SOUNDS/en/SYSTEM/sensorko.wav` is silence. It replaces the radio's "sensor lost" voice, which
says that one reading is late. "Telemetry lost" and the signal warnings still speak.

Install: copy `WIDGETS/KnobView` to `/WIDGETS/` on the radio, then add it to a
full-screen layout from the screen settings.

Video power is on SW1 to SW5: 25, 100, 200, 400 mW and Pit. The radio comes back with the last
power chosen. With no button on it sends 25: that is also where a glitch in the radio's button
chip ends (it can see every button pressed for a moment), and where a tap on Pit or a second
press on the chosen power goes. Pit needs a one-second hold and ends when you choose a power. It
also comes back after a restart, so look at the power before you fly.

If the drone goes to another power by itself after connecting, look at VTX Administrator in the
radio's ExpressLRS menu: with a band set there, the radio's module sends its own power.

The drone starts in Pit and stays there until it hears the radio, so there is no video while it
is on the computer. To see the picture there, for example to change the OSD, turn the radio on.
If the signal is lost in the air, the drone keeps the last power. `tests/check_drones.py` checks
that the drone's settings fit the radio's.

`tests/buttons.py` is a copy of the radio firmware's button logic, used to test this with the
model's own settings.

### Student on the trainer cable

A RadioMaster Pocket can fly as the student. Connect the trainer (DSC) ports of both radios with
a 3.5 mm cable with mono plugs, and choose the profile "Air 65 II" on the Pocket.

- **SB up (Off):** only you fly. **SB middle (Student fly):** you both fly. **SB down:** Turtle, you have the sticks.
- In the middle, roll, pitch and yaw of both radios add up. For throttle, the higher stick wins:
  keep yours at zero to leave it to the student, or raise it past theirs to hold the drone up.
- The student only gets the four sticks. Arming, flight mode and video power stay with you, and
  S1 limits the student's throttle too.
- Without a signal on the cable the screen says "No student" and your own sticks are used. If the
  cable comes out in the air, that takes about a second.
- In that profile the Pocket's transmitter is off, so it cannot reach the drone past you.

The Pocket's profile is made from a copy of its `MODELS` folder; put the file it makes on its card:

    python tools/setup_pocket.py POCKET_MODELS OUTPUT

## Settings

The radio's own settings (video power buttons, student switch, KnobView screen, steady brightness) are made
from a copy of its card, then written and read back:

    python tools/setup_radio.py BACKUP PLANNED
    python tools/install_radio.py BACKUP PLANNED

## Checks

Both need `lupa`; the first also needs `pillow` and a copy of the radio's `MODELS` folder.

- `python tests/test_knobview.py [MODELS folder]` runs the widget on a simulated radio.
- `python tests/check_drones.py [folder]` lists where each drone's newest Betaflight
  backup differs from the names on screen.

Preview: `python3 preview/build.py`, then open `preview/index.html`.
Icons: draw them in `tools/make_icons.py`, which writes `WIDGETS/KnobView/icons.lua`.
