<h1 align="center">RadioMaster TX15 Widget: KnobView</h1>

<p align="center">
  <b>See what every knob and switch on your radio does, while you fly.</b><br>
  A full-screen EdgeTX widget for the RadioMaster TX15 and TX15 Max.
</p>

<p align="center">
  <img src="docs/images/knobview.gif" width="640" alt="KnobView: a switch is flipped, the drone arms, flies and lands">
</p>

Is SB on Turtle? How much throttle does S1 allow? How long have I been up? KnobView answers with
one look: in plain words, with icons and colors, and big enough to read in the air.

## Two screens that swap by themselves

| On the ground | In the air |
|:---:|:---:|
| ![Ground screen: batteries, knobs, every switch position and video power](docs/images/ground.png) | ![Flight screen: large battery voltage and the time flown on this battery](docs/images/flight.png) |
| Every switch, both batteries, both knobs | Only what matters: battery, time, link |

| Flip a switch | Battery getting low |
|:---:|:---:|
| ![A large yellow card says Turtle](docs/images/card.png) | ![The battery panel glows amber](docs/images/low.png) |
| It shows large for a moment | The panel glows and the radio tells you |

- **Colors with a meaning.** Green is a switch's first position, blue the middle, violet the last. Amber is a warning.
- **It talks.** Low battery, time to land, too hot, and every minute flown, so you can keep your goggles on.
- **It times your battery.** How long you have flown on this one, and how long the last one flew.
- **It reads your model.** If S1 limits your throttle, you see the real percentage.
- **It moves.** The drone takes off when you arm and lands when you disarm. You can turn that off.

## Install

You need a TX15 or TX15 Max with EdgeTX 3.0, and a Betaflight drone on ExpressLRS that arms with **SE down**.

1. [Download this project](https://github.com/softroni/radiomaster-tx15-knobview/archive/refs/heads/main.zip) and unzip it.
2. Connect the radio by USB and choose **USB Storage (SD)**.
3. Copy the folder `WIDGETS/KnobView` into `WIDGETS` on the radio's card. Eject the card and restart the radio.
4. In the radio's screen settings, add a screen with the full-screen (1 × 1) layout. Turn off its top bar,
   sliders and trims, and choose **KnobView** as the widget.

No battery or flight mode on the screen? Turn on telemetry in the Betaflight command line, then discover
the sensors on the radio's telemetry page while the drone is connected:

```
feature TELEMETRY
save
```

## Make it yours

Switches show **?** until you name them, because the radio can't know what they do on your drone.
Open `WIDGETS/KnobView/config.lua` and add your drone to `models`, with exactly the model name on your radio:

```lua
["My drone"] = {
  SA = { up = "Angle", mid = "Horizon", down = "Air" },
  SB = { up = "Off",   mid = "Beeper",  down = "Turtle" },
  SE = { up = "Safe",  down = "Armed" },
  S2 = { label = "Rates", steps = { "Soft", "Normal", "Fast" } },
},
```

These names have an icon. Any other name works too, as plain text.

<p align="center"><img src="docs/images/icons.png" width="640" alt="The icons and their names"></p>

> [!IMPORTANT]
> The battery warnings are set for a **1S LiHV** drone. For any other battery, change the `drone` voltages
> in the same file. The names only label your switches, so check them with the propellers off.

## Try it without a radio

Open `preview/index.html` from the download in your browser (it needs the internet). It runs the real widget, with
switches and knobs to play with. The pictures on this page come from it.

## More

[Details](docs/details.md): video power on five buttons, flying with a student, what the labels mean, and the tests.

Free to use, change and share under the [MIT license](LICENSE).

<sub>Not affiliated with RadioMaster, EdgeTX, Betaflight or ExpressLRS.</sub>
