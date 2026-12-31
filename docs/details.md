# KnobView in detail

[Back to the start](../README.md)

- [What the labels mean](#what-the-labels-mean)
- [Video power on five buttons](#video-power-on-five-buttons)
- [Flying with a student](#flying-with-a-student)
- [Tools that change radio settings](#tools-that-change-radio-settings)
- [Preview, icons and tests](#preview-icons-and-tests)

## What the labels mean

Channels and the throttle limit are read live from the model's mixes. Everything else has its name in
`WIDGETS/KnobView/config.lua`, along with the warning limits. `animate = false` there stops all movement.

**Arming.** SE changes the screen and starts the timer at once. The label then follows the drone:
*Arming* until it reports armed, *Not confirmed* if it has not after 15 seconds, and *Disarming* until it
reports safe.

**Flown and Last.** Flown is the time on this battery: it counts while the drone is armed, stands still while it is not,
and starts again with a new battery. Last is what the battery before it reached. KnobView spots a new battery by the mAh
the drone reports, which start again at zero when it is plugged in, so a lost signal changes nothing. A drone without a
current meter does not report them; then a link that comes back on the ground counts as a new battery. Plugging the same
battery in again counts as a new one too.

Each landing adds a line to `/LOGS/KnobView <model name>.csv` on the radio's card: date, time, seconds flown, seconds on
this battery, seconds on the one before and mAh used. That is how both times survive switching the radio off.

**Temperature.** This is the flight controller's processor. The radio asks for it every 10 seconds, and only
while the drone is safe, because a request takes stick updates away.

**"Sensor lost".** The radio says this when a single reading is late. `SOUNDS/en/SYSTEM/sensorko.wav` is
silence: copy it to the same place on the radio's card if you don't want to hear it. "Telemetry lost" and
the signal warnings still speak.

## Video power on five buttons

![Different switch positions, with 100 mW video power](images/positions.png)

SW1 to SW5 choose 25, 100, 200, 400 mW and Pit (video off), in the colors of the lights on the buttons.
SW6 reads out the drone battery and the time flown on it. The row only shows when the buttons are set up on the radio
and the model has `video` in the config.

- The radio comes back with the last power chosen, Pit included. **Look at the power before you fly.**
- With no button on, it sends 25. That is also where a glitch in the radio's button chip ends, because the
  radio can see every button pressed for a moment, and where a tap on Pit or a second press on the chosen
  power goes.
- Pit needs a one-second hold, and ends when you choose a power.
- The drone starts in Pit and stays there until it hears the radio, so there is no video while it is only on the
  computer. To see the picture there, turn the radio on.
- If the signal is lost in the air, the drone keeps the last power.

If the drone goes to another power by itself after connecting, look at VTX Administrator in the radio's
ExpressLRS menu. With a band set there, the radio's module sends its own power.

## Flying with a student

![The flight screen says Student flying](images/student.png)

A RadioMaster Pocket can fly along as the student. Connect the trainer (DSC) ports of both radios with a
3.5 mm cable with mono plugs.

- **SB up (Off):** only you fly.
- **SB middle (Student fly):** you both fly.
- **SB down (Turtle):** you have the sticks.

In the middle position, roll, pitch and yaw of both radios add up. For throttle, the higher stick wins: keep
yours at zero to leave it to the student, or raise it past theirs to hold the drone up.

- The student only gets the four sticks. Arming, flight mode and video power stay with you, and S1 limits the
  student's throttle too.
- Without a signal on the cable the screen says *No student*, and only your own sticks are used. If the cable comes
  out in the air, that takes about a second.
- The Pocket needs a profile with its transmitter off, so that it cannot reach the drone past you.
  `tools/setup_pocket.py` makes one from a copy of the Pocket's `MODELS` folder. Put the file it makes on the
  Pocket's card:

      python tools/setup_pocket.py POCKET_MODELS OUTPUT

## Tools that change radio settings

> [!WARNING]
> These were made for one TX15, with a model called "Air 65 II". Read them before you use them on your own radio, and
> keep a copy of its card.

`setup_radio.py` makes the video buttons, the student switch, the KnobView screen and a steady brightness from a
copy of the card. `install_radio.py` writes them, with the widget, and reads everything back:

    python tools/setup_radio.py BACKUP PLANNED
    python tools/install_radio.py BACKUP PLANNED

## Preview, icons and tests

- `python3 preview/build.py [MODELS folder]` rebuilds `preview/index.html`. It needs `pillow`.
- `python tools/make_icons.py` draws the icons and writes `WIDGETS/KnobView/icons.lua`. It needs `pillow`.
- `python tests/test_knobview.py [MODELS folder]` runs the widget on a simulated radio. It needs `lupa`, `pillow`
  and a copy of the radio's `MODELS` folder.
- `python tests/check_drones.py [folder]` lists where each drone's newest Betaflight backup differs from the names
  on screen. It needs `lupa`.

`tests/buttons.py` acts like the radio's buttons, to test the video power with the model's own settings.
