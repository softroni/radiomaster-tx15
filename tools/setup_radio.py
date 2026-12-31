"""Write edited copies of the radio's settings for KnobView. Never touches the source.
    python tools/setup_radio.py SOURCE DEST     (both hold MODELS/ and RADIO/)
Running it on settings that already have some or all of the changes is fine.

Air 65 II: SW1-SW4 choose video power on CH11, SW5 is Pit (S1 only fed that channel, which the
drone ignores), SW6 speaks. Both whoops: a KnobView screen, shown first. Radio: the
screen stays at one brightness instead of following S2 and going dark when armed."""
import pathlib, re, sys

# Name, CH11 in percent, button colour. The centre is Pit, because that is what a drone
# assumes until it hears the radio: on the computer with the radio off it stays in Pit.
# The radio itself sends 25 mW when no button is on. These five values stay distinct in
# every ExpressLRS switch mode.
POWER = [("25", -100, (0, 120, 0)), ("100", -50, (150, 110, 0)), ("200", 50, (200, 60, 0)),
         ("400", 100, (200, 0, 0)), ("PIT", 0, (0, 0, 160))]
# The radio brings back the last power chosen. But when it restarts its button chip, it can
# see every button pressed for a moment. Pit is pressed last and clears the others, and being
# momentary it then lets go by itself: no button is left on, so 25 mW.
# Pit itself needs one second. It is refused while SW6 is pressed too, as in a glitch, and
# while a power is chosen. Choosing a power ends it. A restart keeps it (see remember_pit).
LOGIC = [("AND", "SW10,SW20", "SW30", 0),      # L1
         ("AND", "SW40,L1", "NONE", 0),        # L2: no power chosen
         ("AND", "SW52,L2", "SW60", 10),       # L3: Pit held for 1.0 s
         ("STICKY", "L3,!L2", "NONE", 0)]      # L4: in Pit; the widget shows this one
BRIGHTNESS = 80   # percent


def crc16(data, crc=0xFFFF):
    """EdgeTX's settings checksum (CRC-16, polynomial 0x1021)."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def once(text, old, new):
    assert text.count(old) == 1, f"expected exactly one:\n{old}"
    return text.replace(old, new)


def mix(ch, source, weight, how="ADD", switch="NONE"):
    zero = "".join(f"   {k}: 0\n" for k in ("delayUp", "delayDown", "speedUp", "speedDown"))
    return (f' -\n   destCh: {ch}\n   srcRaw: "{source}"\n   carryTrim: 0\n   mixWarn: 0\n   mltpx: {how}\n'
            f'   delayPrec: 0\n   speedPrec: 0\n   flightModes: 000000000\n   weight: {weight}\n'
            f'   offset: 0\n   swtch: "{switch}"\n{zero}   name: ""\n')


def button(n, name, kind, group, state, on, off):
    rgb = lambda c: "".join(f"         {k}: {v}\n" for k, v in zip("rgb", c))
    return (f'   SW{n}:\n      name: "{name}"\n      type: {kind}\n      group: {group}\n'
            f"      start: START_PREVIOUS\n      state: {state}\n      onColorLuaOverride: OFF\n"
            f"      offColorLuaOverride: OFF\n      onColor: \n{rgb(on)}      offColor: \n{rgb(off)}")


def add_screen(text):
    """Full screen without top bar, sliders or trims. Not "App mode" (Layout1x1AM): that
    puts the EdgeTX logo over the top left corner of the widget."""
    screens = re.search(r"(?m)^screenData: \n((?: .*\n)+)", text).group(1)
    others = re.sub(r"(?m)^   \d+:\n(?:    .*\n)*?               widgetName: \"KnobView\"\n(?:    .*\n)*", "", screens)
    n = len(re.findall(r"(?m)^   \d+:$", others))
    assert re.findall(r"(?m)^   (\d+):$", others) == [str(i) for i in range(n)], "KnobView is not the last screen"
    off = "".join(f"            {i}:\n               type: Bool\n               value: \n"
                  f"                  boolValue: 0\n" for i in range(5))
    text = once(text, screens, others +
                f'   {n}:\n      LayoutId: "Layout1x1"\n      layoutData: \n         zones: \n'
                f'            0:\n               widgetName: "KnobView"\n         options: \n{off}')
    return re.sub(r"(?m)^view: \d+$", f"view: {n}", text, count=1)


def remember_pit(text):
    """Pit comes back after a restart, like the powers do: EdgeTX saves the state of a sticky
    switch, and lsPersist makes it use that again when the radio starts."""
    n = len(LOGIC) - 1
    text, found = re.subn(rf'(?m)^(   {n}:\n      func: FUNC_STICKY\n      def: "{LOGIC[n][1]}"\n      andsw: "NONE"\n      lsPersist: )[01]$',
                          r"\g<1>1", text)
    assert found == 1, "the Pit switch is not set up as expected"
    return text


def add_power(text):
    # 25 mW, unless a button or Pit replaces it. They never add up to another power
    new = mix(10, "MAX", POWER[0][1])
    for i, (_, percent, _) in enumerate(POWER[1:-1], 2):
        new += mix(10, f"SW{i}", percent, how="REPL", switch=f"SW{i}2")
    new += mix(10, "MAX", POWER[-1][1], how="REPL", switch=f"L{len(LOGIC)}")
    if new in text:
        return text   # already done: keep the power that is selected now
    old = "".join(re.findall(r"(?m)^ -\n   destCh: 10\n(?:   .*\n)+", text))
    assert old == mix(10, "P1", 100) or set(re.findall(r'srcRaw: "(.*)"', old)) <= {f"SW{i}" for i in range(1, 6)}
    text = once(text, old, new)
    text = text.replace('   9:\n      swtch: "SW12"\n      func: RGB_LED\n      def: "Bfwrd,0,On"\n', "")

    assert "logicalSw:" not in text, "the model already uses logical switches"
    logic = "".join(f'   {i}:\n      func: FUNC_{f}\n      def: "{d}"\n      andsw: "{a}"\n      lsPersist: 0\n'
                    f"      lsState: 0\n      delay: {t}\n      duration: 0\n" for i, (f, d, a, t) in enumerate(LOGIC))
    text = once(text, "\ncustomFn: \n", f"\nlogicalSw: \n{logic}customFn: \n")

    old = re.search(r"(?m)^customSwitches: \n((?: .*\n)+)", text).group(1)
    was = re.search(r'name: "(25|100|200|400)"\n(?:.*\n){3} +state: 1\n', old)
    was = was.group(1) if was else "25"
    new = "".join(button(i, name, "TOGGLE" if name == "PIT" else "2POS", 1, int(name == was), on, (8, 8, 10))
                  for i, (name, _, on) in enumerate(POWER, 1))
    new += button(6, "SAY", "TOGGLE", 0, 0, (200, 200, 200), (0, 24, 16))
    text = once(text, old, new)
    # Group 1 may be empty, which is also the only kind that may hold a momentary button
    return re.sub(r"(?m)^(cfsGroupOn: \n   1:\n      v: )1$", r"\g<1>0", text)


def add_student(text):
    """SB middle lets a student's radio on the trainer cable fly too (see share_sticks). When nothing comes
    in on the cable, EdgeTX uses the teacher's own sticks. The drone only hears Turtle from
    SB, never the middle: it still has "flight log" there."""
    new = mix(6, "MAX", -100) + mix(6, "SB", 100, how="REPL", switch="SB2")
    if new in text:
        return text
    assert "func: TRAINER" not in text and "\ntrainerData: \n   mode: MASTER_TRAINER_JACK\n" in text
    text = once(text, mix(6, "SB", 100), new)
    functions = re.search(r"(?m)^customFn: \n((?: .*\n)+)", text).group(1)
    n = 1 + max(int(i) for i in re.findall(r"(?m)^   (\d+):$", functions))
    return once(text, functions, functions + f'   {n}:\n      swtch: "SB1"\n      func: TRAINER\n      def: "sticks,1"\n')


def share_throttle(text):
    """With SB in the middle, the higher throttle wins. The student's replaces the teacher's only
    while it is higher, before S1's limit. EdgeTX skips it when nothing comes in on the cable."""
    n = len(LOGIC) + 1
    teacher, student = mix(2, "I2", 100), mix(2, "tr(2)", 100, how="REPL", switch=f"L{n}")
    if teacher + student in text:
        return text
    assert f'"L{n}"' not in text and f"\n   {n - 1}:\n      func: FUNC_" not in text, f"L{n} is in use"
    text = once(text, teacher, teacher + student)
    return once(text, "\ncustomFn: \n", f'\n   {n - 1}:\n      func: FUNC_GREATER\n      def: "tr(2),I2"\n      andsw: "SB1"\n'
                "      lsPersist: 0\n      lsState: 0\n      delay: 0\n      duration: 0\ncustomFn: \n")


def share_sticks(body):
    """With SB in the middle, teacher and student steer together: roll, pitch and yaw add up.
    Throttle can't add up, because it does not rest in the centre: see share_throttle."""
    for stick, student, how in ((0, 3, "ADD"), (1, 1, "ADD"), (2, 2, "OFF"), (3, 0, "ADD")):   # rudder, elevator, throttle, aileron
        body, n = re.subn(rf"(?m)^(      {stick}:\n         srcChn: {student}\n         mode: )(?:OFF|REPL|ADD)$", rf"\g<1>{how}", body)
        assert n == 1, "the trainer sticks are not set up as expected"
    return body


def fix_radio(text):
    head, body = text.split("\n", 1)
    assert head == f"checksum: {crc16(body.replace(chr(10), chr(13) + chr(10)).encode())}", "checksum"
    functions = "".join(f'   {i}:\n      swtch: "{s}"\n      func: BACKLIGHT\n      def: "{d},1"\n'
                        for i, (s, d) in enumerate((("SE0", "P2"), ("SE2", "MIN"), ("SF2", "P2"))))
    # Switched off, not deleted: this firmware keeps the old ones in memory while it
    # reloads its settings, and would write deleted ones back.
    if functions in body:
        body = once(body, functions, re.sub(r'swtch: "\w+"', 'swtch: "NONE"', functions))
        # Only this first time: later on, the brightness is whatever the pilot has chosen
        body, n = re.subn(r"(?m)^backlightBright: \d+$", f"backlightBright: {100 - BRIGHTNESS}", body)
        assert n == 1
    assert not re.search(r'swtch: "S\w+"\n +func: BACKLIGHT', body), "another backlight function is active"
    body = share_sticks(body)
    return f"checksum: {crc16(body.replace(chr(10), chr(13) + chr(10)).encode())}\n{body}"


def planned(source):
    """The settings KnobView needs, as {path: text}, made from a copy of the radio."""
    source, result = pathlib.Path(source), {}
    for path in sorted(source.glob("MODELS/model*.yml")) + [source / "RADIO/radio.yml"]:
        raw = path.read_bytes()
        text = raw.decode("utf-8").replace("\r\n", "\n")
        assert text.replace("\n", "\r\n").encode() == raw, f"{path}: mixed line endings"
        name = re.search(r'(?m)^header: *\n +name: "([^"]*)"', text)
        name = name and name.group(1)
        if name in ("Meteor 75", "Air 65 II"):
            text = add_screen(text)
        if name == "Air 65 II":
            text = share_throttle(add_student(remember_pit(add_power(text))))
        if path.name == "radio.yml":
            text = fix_radio(text)
        result[str(path.relative_to(source))] = text
    return result


def main(source, dest):
    assert pathlib.Path(source).resolve() != pathlib.Path(dest).resolve()
    for name, text in planned(source).items():
        out = pathlib.Path(dest) / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(text.replace("\n", "\r\n").encode())


if __name__ == "__main__":
    main(*sys.argv[1:])
