"""Write edited copies of the radio's settings for KnobView. Never touches the source.
    python tools/setup_radio.py SOURCE DEST     (both hold MODELS/ and RADIO/)
Running it on settings that already have some or all of the changes is fine.

Air 65 II: SW1-SW5 choose video power on CH11 (S1 only fed that channel, which the
drone ignores), SW6 speaks. Both whoops: a KnobView screen, shown first. Radio: the
screen stays at one brightness instead of following S2 and going dark when armed."""
import pathlib, re, sys

# 25 mW sits at the centre because a drone that has not heard the radio yet assumes the
# centre: it then starts at the lowest power.
# The radio keeps the last button chosen. But when it restarts its button chip, it can see
# all of them pressed for a moment, and then the highest number wins: so 25 comes last.
POWER = [("PIT", -50, (0, 0, 160)), ("400", 50, (200, 0, 0)), ("200", 25, (200, 60, 0)),
         ("100", -25, (150, 110, 0)), ("25", 0, (0, 120, 0))]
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


def mix(ch, source, weight):
    zero = "".join(f"   {k}: 0\n" for k in ("delayUp", "delayDown", "speedUp", "speedDown"))
    return (f' -\n   destCh: {ch}\n   srcRaw: "{source}"\n   carryTrim: 0\n   mixWarn: 0\n   mltpx: ADD\n'
            f'   delayPrec: 0\n   speedPrec: 0\n   flightModes: 000000000\n   weight: {weight}\n'
            f'   offset: 0\n   swtch: "NONE"\n{zero}   name: ""\n')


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


def add_power(text):
    new = "".join(mix(10, f"SW{i}", w) for i, (_, w, _) in enumerate(POWER, 1) if w)
    if new in text:
        return text   # already done: keep the power that is selected now
    # Exactly one button of the group is on, so CH11 is twice its weight.
    # -100, -50, 0, 50 and 100% stay distinct in every ExpressLRS switch mode.
    old = "".join(re.findall(r"(?m)^ -\n   destCh: 10\n(?:   .*\n)+", text))
    assert old == mix(10, "P1", 100) or set(re.findall(r'srcRaw: "(.*)"', old)) <= {f"SW{i}" for i in range(1, 6)}
    text = once(text, old, new)
    text = text.replace('   9:\n      swtch: "SW12"\n      func: RGB_LED\n      def: "Bfwrd,0,On"\n', "")
    old = re.search(r"(?m)^customSwitches: \n((?: .*\n)+)", text).group(1)
    new = "".join(button(i, name, "2POS", 1, int(name == "25"), on, (8, 8, 10))
                  for i, (name, _, on) in enumerate(POWER, 1))
    new += button(6, "SAY", "TOGGLE", 0, 0, (200, 200, 200), (0, 24, 16))
    assert "cfsGroupOn: \n   1:\n      v: 1\n" in text, "group 1 must keep one button on"
    return once(text, old, new)


def fix_backlight(text):
    head, body = text.split("\n", 1)
    assert head == f"checksum: {crc16(body.replace(chr(10), chr(13) + chr(10)).encode())}", "checksum"
    functions = "".join(f'   {i}:\n      swtch: "{s}"\n      func: BACKLIGHT\n      def: "{d},1"\n'
                        for i, (s, d) in enumerate((("SE0", "P2"), ("SE2", "MIN"), ("SF2", "P2"))))
    # Switched off, not deleted: this firmware keeps the old ones in memory while it
    # reloads its settings, and would write deleted ones back.
    if functions in body:
        body = once(body, functions, re.sub(r'swtch: "\w+"', 'swtch: "NONE"', functions))
    assert not re.search(r'swtch: "S\w+"\n +func: BACKLIGHT', body), "another backlight function is active"
    body, n = re.subn(r"(?m)^backlightBright: \d+$", f"backlightBright: {100 - BRIGHTNESS}", body)
    assert n == 1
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
            text = add_power(text)
        if path.name == "radio.yml":
            text = fix_backlight(text)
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
