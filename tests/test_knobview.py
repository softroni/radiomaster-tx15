"""Run KnobView in Lua 5.3 against real model files: python tests/test_knobview.py [MODELS dir]"""
import glob, pathlib, re, sys
from concurrent.futures import ProcessPoolExecutor
from lupa.lua53 import LuaRuntime
from PIL import ImageFont
from buttons import NAMES, Buttons
from models import section, to_lua

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_icons
from setup_radio import POWER, planned
MODELS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else \
    pathlib.Path(sorted(glob.glob(str(ROOT / "backup/TX15MAX-*/MODELS")))[-1])
SETTINGS = planned(MODELS.parent)
DRAWN = {(size, "".join(make_icons.rows(n, size)).replace(".", "0")): n for n in make_icons.ICONS for size in (18, 28)}
LIMIT = 20000  # MAX_INSTRUCTIONS in EdgeTX 3.0 lua_widget.cpp
FONT = "/System/Library/Fonts/Helvetica.ttc"
fonts = {}


def width(s, px):
    if px not in fonts:
        fonts[px] = ImageFont.truetype(FONT, px)
    return fonts[px].getlength(str(s))


class Radio:
    def __init__(self, model, w=480, h=320, event=None, animate=True, icons=True):
        self.lua, self.texts, self.rects, self.said = LuaRuntime(), [], [], []
        self.shapes = []
        self.w, self.h = (w, h) if event is None else (480, 320)
        self.event, self.peak = event, 0
        g = self.lua.globals()
        g.host_text = lambda *a: self.texts.append(a)
        g.host_rect = lambda *a: self.rects.append(a)
        g.host_circle = lambda x, y, r, c: self.shapes.append((x - r, y - r, 2 * r, 2 * r, c))
        g.host_line = lambda a, b, c, d, k: self.shapes.append(
            (min(a, c), min(b, d), abs(a - c), abs(b - d), k))
        g.host_width = width
        g.host_say = self.said.append
        self.icons, self.names = [], {}
        g.host_mask = lambda i, w, h, art: self.names.__setitem__(i, (w, h, DRAWN[w, art]))
        g.host_icon = lambda i, x, y, c: self.icons.append((x, y, *self.names[i][:2], c, self.names[i][2]))
        src = lambda p: (ROOT / p).read_text()
        self.lua.execute(src("tests/sim.lua"))
        self.lua.execute("CONFIG_CHUNK = function() " + src("WIDGETS/KnobView/config.lua") + "\nend")
        if icons:
            self.lua.execute("ICONS_CHUNK = function() " + src("WIDGETS/KnobView/icons.lua") + "\nend")
        self.lua.execute("SIM.model = " + to_lua(SETTINGS["MODELS/" + model]))
        self.lua.execute("W = (function() " + src("WIDGETS/KnobView/main.lua") + "\nend)()")
        self.lua.execute(f"""
          ctx = W.create({{x=0,y=0,w={w},h={h}}}, {{}})
          ctx.cfg.animate = {str(animate).lower()}
          function frame(ev, hidden)
            local n = 0
            debug.sethook(function() n = n + 10 end, "", 10)
            local ok, err = pcall(hidden and W.background or W.refresh, ctx, ev)
            debug.sethook()
            SIM.t = SIM.t + 5
            assert(ok, err)
            return n
          end""")
        self.set("SW1", 1024)
        self.sensors(RxBt=4.28, RQly=98)
        self.lua.globals().SIM.sensor["tx-voltage"] = 7.9
        self.run(1)
        self.said.clear()

    def run(self, seconds=0.05, hidden=False):
        for _ in range(max(1, round(seconds * 20))):
            self.texts.clear(); self.rects.clear(); self.shapes.clear(); self.icons.clear()
            self.peak = max(self.peak, self.lua.globals().frame(self.event, hidden))
            self.fits()
        return self.words()

    def set(self, name, v):
        self.lua.globals().SIM.set(name, v)

    def put(self, name, v, seconds=0.05):
        self.set(name, v)
        return self.run(seconds)

    def sensors(self, **kw):
        for k, v in kw.items():
            self.lua.globals().SIM.sensor[k] = v

    def state(self, fm="AIR*", link=True):
        g = self.lua.globals().SIM
        g.fm, g.link = fm, link
        return self.run()

    def words(self):
        return [t[2] for t in self.texts]

    def fits(self):
        """Nothing may be drawn off screen, and EdgeTX rejects fractions of a pixel."""
        for numbers in [r[:4] for r in self.rects + self.shapes + self.icons] + [t[:2] for t in self.texts]:
            assert all(v == int(v) for v in numbers), numbers
        for x, y, w, h, *_ in self.rects + self.shapes + self.icons:
            assert w >= 0 and h >= 0 and x >= 0 and y >= 0 and x + w <= self.w and y + h <= self.h, (x, y, w, h)
        boxes = []
        for x, y, s, px, align, _ in self.texts:
            n = width(s, px)
            left = x - n / 2 if align == 1 else x - n if align == 2 else x
            assert left >= 0 and left + n <= self.w and y >= 0 and y + px <= self.h, (s, x, y, px)
            if not (align == 1 and x == self.w // 2 and y > 40):   # the card that pops up over the screen
                boxes.append((left, y + px * 0.25, left + n, y + px * 0.75, s))
        # An icon may not touch a text or another icon either
        boxes += [(x, y + 2, x + w, y + h - 2, f"icon {name}") for x, y, w, h, _, name in self.icons if w < 28 or y < 90]
        # The video row's words stay outside the highlight that slides between the buttons
        for t in (t for t in self.texts if t[2] == "Video mW"):
            for x, y, w, h, *_ in self.rects:
                assert not (t[0] < x < t[0] + width(t[2], t[3]) + 2 and y < t[1] < y + h), "the video highlight covers its label"
        for i, (a, b, c, d, s) in enumerate(boxes):
            for e, f, g, h, t in boxes[:i]:
                assert not (a < g + 3 and e < c + 3 and b < h and f < d), f"{t!r} and {s!r} touch"

    def around(self, label, x=None):
        """Colour of the last shape drawn under a label."""
        t = next(t for t in self.texts if t[2] == label and (x is None or t[0] == x))
        cy = t[1] + t[3] / 2
        return [c for a, b, w, h, c in self.rects if a <= t[0] <= a + w and b <= cy <= b + h][-1]


def has(words, *wanted):
    for w in wanted:
        assert w in words, (w, words)


def test_setup():
    r = Radio("model2.yml")
    has(r.words(), "Safe", "Drone battery", "4.28 V", "93%", "7.9 V", "80%", "Max throttle", "Rates",
        "Angle", "Horizon", "Air", "Off", "Student fly", "Turtle", "Headfree", "Set front", "Clean view",
        "Trainer", "Armed", "Beeper", "Hold: Pit", "25", "100", "200", "400")
    # S1 multiplies throttle: the cap must match the mix, 50% to 100%
    for raw, want in ((-1024, "50%"), (0, "75%"), (1024, "100%")):
        has(r.put("s1", raw), want)
    for raw, want in ((-1024, "Soft"), (0, "Normal"), (1024, "Fast")):
        r.put("s2", raw, 2)
        assert want in [t[2] for t in r.texts if t[3] == 24], (raw, want)
    r.fits()
    r.state(link=False); has(r.words(), "No link")
    has(r.put("SE", 1024, 2), "No link", "Drone battery")   # no drone: nothing to arm
    return r


def test_flight():
    r = Radio("model2.yml")
    r.set("SE", 1024)
    r.state("ANGL"); r.run(134)
    has(r.words(), "Armed", "Angle", "Flown", "2:14", "4.28", "93%", "98%", "S2 Rates")
    assert "Horizon" not in r.words(), "the switch list belongs to the setup view"
    assert r.said.count("1 minute ") == 1 and r.said.count("2 minutes ") == 1, r.said
    r.fits()
    # A flick is shown large, then becomes a small note
    r.said.clear()
    words = r.put("SD", 0, 0.3)
    assert ("Clean view", 32) in [(t[2], t[3]) for t in r.texts], words
    r.fits(); r.run(2)
    has(r.words(), "Clean view", "Radio")
    r.put("SB", 1024, 2); has(r.words(), "Turtle", "Clean view")
    assert "turton.wav" in r.said, r.said
    r.fits(); r.put("SB", -1024); r.put("SD", -1024, 2)
    # Losing the link in the air keeps the flight view, with a warning
    r.state("ANGL", link=False); has(r.words(), "Link lost", "Flown", "Lost")
    # Landing brings back the setup view with the flight's length
    r.state("ANGL*"); r.put("SE", -1024, 1)
    assert any(w.startswith("Flown 2:") for w in r.words()), r.words()
    return r


def test_arming():
    """The drone's reports arrive late, so SE decides at once and the drone confirms."""
    r = Radio("model2.yml", animate=False)
    r.state("ANGL*")
    has(r.put("SE", 1024), "Arming", "Flown")
    r.run(6); has(r.words(), "Arming", "0:06")
    has(r.state("ANGL"), "Armed"); r.run(14); has(r.words(), "Armed", "0:20")
    # Disarming stops the timer and leaves the flight view although the drone lags behind
    has(r.put("SE", -1024), "Disarming", "Drone battery", "Flown 0:20", "Link 98%")
    asked = r.lua.globals().SIM.asked
    r.run(30); has(r.words(), "Disarming", "Flown 0:20", "Link 98%")
    assert r.lua.globals().SIM.asked == asked, "no requests before the drone confirms"
    has(r.state("ANGL*"), "Safe")
    # The drone refuses to arm: back to the setup view, and that was no flight
    r.put("SE", 1024, 14); has(r.words(), "Arming")
    r.run(2); has(r.words(), "Not confirmed", "Flown 0:20", "Link 98%")
    # It confirms very late after all: the time counts from the switch
    r.state("ANGL"); has(r.words(), "Armed", "0:36")   # 20 s before, and 16 now
    # Armed again at once, while the last report is still from before
    r.put("SE", -1024); has(r.put("SE", 1024, 1), "Flown")
    has(r.state("ANGL*"), "Arming"); has(r.state("ANGL"), "Armed")
    # Once confirmed, the drone stopping itself shows at once
    has(r.state("ANGL*"), "Not armed", "Drone battery")
    r.put("SE", -1024); has(r.words(), "Safe")
    return r


def test_alerts():
    r = Radio("model2.yml")
    r.set("SE", 1024); r.state("ANGL"); r.run(1); r.said.clear()
    r.sensors(RxBt=3.30); r.run(0.5)
    assert "lowbat.wav" not in r.said, "a short sag is not a low battery"
    r.sensors(RxBt=3.42); r.run(20)
    assert r.said.count("lowbat.wav") == 1 and "3.4 volts" in r.said, r.said
    r.said.clear(); r.sensors(RxBt=3.30); r.run(25, hidden=True)
    assert 2 <= r.said.count("danger.wav") <= 3, r.said   # repeats, also off screen
    r.said.clear(); r.put("SW6", 1024); r.put("SW6", -1024)
    assert "3.3 volts" in r.said and any("seconds" in s for s in r.said), r.said
    r.sensors(RxBt=4.2); r.set("SE", -1024); r.state("ANGL*"); r.said.clear(); r.run(30)
    assert not r.said, "quiet on the ground"
    return r


def test_heat():
    r = Radio("model2.yml")
    has(r.words(), "43°C")
    sim = r.lua.globals().SIM
    before = sim.asked; r.run(60)
    assert 5 <= sim.asked - before <= 7, "one small request every 10 s"
    for extra in (0, 1, 3):      # the reply grows with the number of modes
        sim.flagBytes, sim.heat = extra, 50 + extra
        has(r.run(11), f"{50 + extra}°C")
    r.said.clear(); sim.heat = 84; r.run(11)
    assert "danger.wav" in r.said and "84 degrees" in r.said, r.said
    none = lambda: not any("°C" in str(w) for w in r.words())
    # A request takes stick updates away, so not one may go out with SE down
    before = sim.asked
    r.put("SE", 1024, 5); r.state("ANGL"); r.run(40); r.run(40, hidden=True); r.run()
    assert sim.asked == before and none(), "the drone is left alone in the air"
    r.put("SE", -1024); r.state("ANGL*"); r.run(2)
    assert sim.asked == before + 1; has(r.words(), "84°C")
    r.state("ANGL*", link=False)
    assert {t[5] for t in r.texts if t[2] == "84°C"} == {0xA3AFBB}, "old readings are grey"
    r.said.clear(); r.run(20); assert not r.said, "and are not called out"
    r.state("ANGL*"); sim.heat = None; r.run(40)
    assert none(), "an old temperature must not linger"

    # On the computer: no battery, but the drone answers and is warm
    for volts, says in ((0.7, "No battery"), (0, "No data")):
        r = Radio("model2.yml"); r.sensors(RxBt=volts); r.lua.execute("ctx.volts = nil; SIM.heat = 56"); r.run(12)
        has(r.words(), says, "56°C", "--"); r.fits()
    # The flight battery comes off and USB goes on: its last voltage must not stay
    r = Radio("model2.yml"); has(r.words(), "4.28 V"); r.sensors(RxBt=0.7); r.run(3); has(r.words(), "No battery", "--")
    r.sensors(RxBt=4.1); r.run(3); has(r.words(), "4.10 V"); assert "No battery" not in r.words()
    r.set("SE", 1024); r.state("ANGL"); r.run(3); r.sensors(RxBt=0.7); r.run(3)
    assert any(str(w).startswith("4.1") for w in r.words()), "one odd reading in the air does not blank the battery"
    return r


def test_power():
    """The model's own button settings, run through a stand-in for the radio's buttons."""
    text = SETTINGS["MODELS/model2.yml"]
    P25, P100, P200, P400, PIT = (percent for _, percent, _ in POWER)
    assert PIT == 0, "a drone that hears no radio assumes the centre, and must be in Pit"
    b = Buttons(text)
    every = (("SW1", P25), ("SW2", P100), ("SW3", P200), ("SW4", P400))
    for name, power in every:
        b.press(name); assert b.sent() == power, (name, b.sent())
        b.start(); assert b.sent() == power, f"{name}: a restart keeps the last choice"
    # A glitch presses every button, for a moment or for longer, from any state
    for name, _ in every:
        for seconds in (0.1, 0.5, 1, 5):
            b.press(name); b.glitch(seconds); after = {b.sent()}
            for _ in range(30): b.wait(0.1); after.add(b.sent())
            assert after == {P25}, (name, seconds, after)
            b.start(); assert b.sent() == P25
    b.press("SW4"); b.down = set(NAMES); b.evaluate(); b.start()   # glitch while starting
    assert b.sent() == P25
    # Pit: a second's hold, then any power ends it. A tap or Speak never starts it
    b.press("SW4"); b.press("SW5"); assert b.sent() == P25, "a tap leaves 25, never no picture"
    for name, power in every:
        b.press("SW5", seconds=1.3); assert b.sent() == PIT
        b.wait(5); assert b.sent() == PIT
        b.press("SW6", seconds=2); assert b.sent() == PIT, "Speak leaves it alone"
        b.press(name); assert b.sent() == power, (name, b.sent())
        b.wait(5); assert b.sent() == power
    b.press("SW6", seconds=3); assert b.sent() == P400
    # A restart keeps Pit, again and again, until a power is chosen; that one is kept then
    for name, power in every:
        b.press("SW5", seconds=1.3)
        for _ in range(3): b.start(); assert b.sent() == PIT; b.wait(5); assert b.sent() == PIT, "a restart keeps Pit"
        b.press(name); assert b.sent() == power; b.start(); assert b.sent() == power
    for seconds in (0.1, 0.5, 1, 5):   # every button seen pressed while starting in Pit: Pit or 25, never more
        b.press("SW5", seconds=1.3); b.down = set(NAMES); b.start(); b.wait(seconds); b.down = set()
        for _ in range(30): b.wait(0.1); assert b.sent() in (PIT, P25)
    b.press("SW1"); b.start(); assert b.sent() == P25
    # While one button takes over from another, both can be on: never a third power
    for one, p1 in every:
        for two, p2 in every:
            b.on = {n: n in (one, two) for n in NAMES}
            assert b.sent() in (p1, p2), (one, two, b.sent())
    b.start(); b.press("SW4")
    # Two buttons at once: a power held or pressed together with Pit is never Pit
    b.press("SW4"); b.down = {"SW5"}; b.wait(0.2); b.press("SW3"); b.down = set(); b.wait(3)
    assert b.sent() == P200, b.sent()

    # The screen shows the same
    r = Radio("model2.yml")
    teal, amber, yellow, orange, red, blue = 0x5DCAA5, 0xFABE50, 0xEEDE68, 0xFA9E54, 0xF5736E, 0x6EB2F5
    lit = lambda: next(t[2] for t in r.texts if t[2] in ("25", "100", "200", "400", "Pit")
                       and t[3] == 16 and t[5] == 0x042822)
    assert [t[2] for t in sorted(r.texts) if t[2] in ("25", "100", "200", "400", "Hold: Pit")] == \
        ["25", "100", "200", "400", "Hold: Pit"], r.words()
    # The colours of the lights on the buttons, and green for the default
    for i, (label, color) in enumerate((("25", teal), ("100", yellow), ("200", orange), ("400", red)), 1):
        for n in range(1, 6): r.set(f"SW{n}", 1024 if n == i else -1024)
        r.run(3); assert lit() == label and r.around(label) == color
    r.put("SW4", -1024, 3); assert lit() == "25", "no button on is 25 mW"
    bar = lambda: [w for x, y, w, h, c in r.rects if h == 3 and c == blue]
    r.put("SW5", 1024, 0.3); first = bar(); r.run(0.5); assert first and first < bar(), "the hold fills up"
    r.lua.execute("SIM.logic[4] = true"); r.run(3); assert lit() == "Pit" and not bar() and r.around("Pit") == blue
    r.set("SW5", -1024); r.set("SE", 1024); r.state("ANGL"); r.run(3)
    assert lit() == "Pit" and r.around("Pit") == amber, "Pit in the air is a warning"
    return r


def test_student():
    """The teacher's and the student's own settings together, as EdgeTX's mixer runs them."""
    text = SETTINGS["MODELS/model2.yml"]
    functions = section(text, "customFn")
    assert re.findall(r'swtch: "(\w+)"\n +func: TRAINER\n +def: "(.*)"', functions) == [("SB1", "sticks,1")]
    assert "trainerData: \n   mode: MASTER_TRAINER_JACK\n" in text
    trainer = re.findall(r"srcChn: (\d)\n +mode: (\w+)\n +studWeight: (\d+)", section(SETTINGS["RADIO/radio.yml"], "trainer"))
    assert trainer == [("3", "ADD", "100"), ("1", "ADD", "100"), ("2", "OFF", "100"), ("0", "ADD", "100")], "only steering is shared"
    # the higher throttle wins: the student's replaces the teacher's while it is higher, then S1 limits it
    lines = [dict(re.findall(r'(?m)^ +(\w+): *"?(.*?)"? *$', m)) for m in re.split(r"(?m)^ - *$", section(text, "mixData"))[1:]]
    assert [(m["srcRaw"], m["mltpx"], m["weight"], m["swtch"]) for m in lines if m["destCh"] == "2"] == [
        ("I2", "ADD", "100", "NONE"), ("tr(2)", "REPL", "100", "L5"), ("P1", "MUL", "25", "NONE"), ("P1", "ADD", "25", "NONE")]
    assert re.search(r'(?m)^   4:\n +func: FUNC_GREATER\n +def: "tr\(2\),I2"\n +andsw: "SB1"\n', section(text, "logicalSw"))
    number = re.findall(r"(?m)^   (\d+): *$", functions)
    assert len(number) == len(set(number)), "two functions in one place"
    mixes = [dict(re.findall(r'(?m)^ +(\w+): *"?(.*?)"? *$', m)) for m in re.split(r"(?m)^ - *$", section(text, "mixData"))[1:]]
    def aux3(pos):
        v = 0
        for m in (m for m in mixes if m["destCh"] == "6"):
            if m["swtch"] != "NONE" and m["swtch"] != f"SB{pos}": continue
            v = (100 if m["srcRaw"] == "MAX" else (pos - 1) * 100) * int(m["weight"]) // 100
        return v
    assert [aux3(p) for p in (0, 1, 2)] == [-100, -100, 100], "the drone sees only Turtle"

    r = Radio("model2.yml")
    amber, blue = 0xFABE50, 0x6EB2F5
    r.lua.execute("SIM.trainer = 1"); r.put("SB", 0, 0.5); has(r.words(), "SB", "Student fly")
    r.run(3); assert r.around("Student fly") == blue
    r.set("SE", 1024); r.state("ANGL"); r.run(3); has(r.words(), "Student flying", "S1 Max throttle"); r.fits()
    r.lua.execute("SIM.trainer = 2"); r.run(0.5); has(r.words(), "No student")   # cable out
    assert "Student flying" not in r.words()
    r.run(3); has(r.words(), "No student"); r.lua.execute("SIM.trainer = 3"); r.run(3); has(r.words(), "Student flying")
    r.put("SB", -1024, 3)
    assert "Student flying" not in r.words() and "Air 65 II" in r.words()
    r = Radio("model2.yml"); r.put("SB", 0, 3); assert r.around("Student fly") == amber, "no student's radio"
    return r


def test_meteor():
    """The Meteor still has its old setup, so its screen must say so."""
    r = Radio("model1.yml")
    has(r.words(), "Meteor 75", "Max throttle", "25 mW", "100 mW", "200 mW", "Turtle", "Trainer",
        "Headfree", "Style 1")
    for word in ("Student fly", "Clean view", "Video mW", "Rates"):
        assert word not in r.words(), word
    r.set("SE", 1024); r.state("ANGL"); r.put("SB", 1024, 3)
    has(r.words(), "200 mW", "Armed")
    return r


def test_motion():
    r = Radio("model2.yml")
    teal, amber, blue, violet, red, panel = 0x5DCAA5, 0xFABE50, 0x6EB2F5, 0xB8A0F8, 0xF5736E, 0x1A2029
    # Numbers are exact at once; only the shapes behind them take time
    r.put("s1", 1024, 1); r.put("s1", -1024); has(r.words(), "50%")
    bar = lambda: [w for x, y, w, h, c in r.rects if (x, y, h) == (18, 135, 5)][-1]
    first = bar(); r.run(1); assert first > bar() + 5, "the bar slides down after the number"
    # The highlight slides from Angle to Air and the word under it stays readable
    r.put("SA", 1024); rows = [y for x, y, w, h, c in r.rects if c == violet and w == 66 and h < 30]
    r.run(0.5); end = [y for x, y, w, h, c in r.rects if c == violet and w == 66 and h < 30]
    assert rows and end and rows[-1] < end[-1], (rows, end)
    r.run(2); assert r.around("Air") == violet
    # Green is only where a switch rests; Turtle is a warning
    k = Radio("model2.yml"); k.lua.execute("SIM.trainer = 1")
    for switch, names in (("SA", ("Angle", "Horizon", "Air")), ("SB", ("Off", "Student fly", "Turtle")),
                          ("SC", ("Normal", "Headfree", "Set front")), ("SD", ("Off", "Clean view", "Trainer"))):
        x = 8 + 78 * ("SA", "SB", "SC", "SD").index(switch) + 37
        for value, name, color in zip((-1024, 0, 1024), names, (teal, blue, amber if switch == "SB" else violet)):
            k.put(switch, value, 3); assert k.around(name, x) == color, (switch, name)
        k.put(switch, -1024, 3)
    k.put("SF", 1024, 3); assert k.around("Beeper") == violet
    # Arming: the old view is covered, the new one uncovered, all in 0.8 s
    r.set("SE", 1024); seen = []
    r.state("ANGL")
    for _ in range(16):
        seen.append("setup" if "Drone battery" in r.words() else "flight"); r.run()
    assert seen[0] == "setup" and seen[-1] == "flight" and seen == sorted(seen, reverse=True), seen
    assert not [t for t in r.texts if t[3] == 32 and t[2] == "Armed"], "over after 0.8 s"
    r.run(20)
    # Low battery makes the panel breathe; a healthy one stays still
    hero = lambda: {r.run() and next(c for x, y, w, h, c in r.rects if (x, y) == (10, 40)) for _ in range(40)}
    assert hero() == {panel}
    r.sensors(RxBt=3.3); r.run(20); assert 5 <= len(hero()) <= 9
    r.sensors(RxBt=4.2); r.run(20)
    r.set("SE", -1024); r.state("ANGL*")
    seen = set()
    for _ in range(18): seen |= set(r.run())
    assert any(str(w).startswith("Flown 1:") for w in seen), seen
    # Switched off: nothing moves, the view changes at once
    q = Radio("model2.yml", animate=False)
    q.set("SE", 1024); has(q.state("ANGL"), "Flown", "Armed")
    q.sensors(RxBt=3.3); q.run(20)
    assert {q.run() and next(c for x, y, w, h, c in q.rects if (x, y) == (10, 40)) for _ in range(40)} == {panel}
    return r


def test_api():
    """The widget and the simulator may only use what the radio's firmware has."""
    known = {n for n in (ROOT / "tests/firmware_api.txt").read_text().split("\n") if n[:1] != "#"}
    lua = LuaRuntime()
    own = set(lua.globals())
    sim = (ROOT / "tests/sim.lua").read_text()
    lua.execute(sim)
    offered = {n for n in set(lua.globals()) - own if n not in ("SIM", "lcd", "model")}
    offered |= set(lua.globals().lcd) | set(lua.globals().model)
    assert offered <= known, f"simulator offers more than the radio: {offered - known}"
    code = re.sub(r"--[^\n]*", "", (ROOT / "WIDGETS/KnobView/main.lua").read_text())
    used = set(re.findall(r"\b(?:lcd|model)\.(\w+)", code))
    assert used <= known, f"not on the radio: {used - known}"
    files = set(re.findall(r"\bio\.(\w+)", code))
    assert files <= {"open", "close", "read", "write", "seek"}, f"not on the radio: {files}"
    # Every other function it calls must come from Lua itself, the widget or the firmware
    names = set(re.findall(r"(?<![\w.:\"])([A-Za-z_]\w*)\s*\(", re.sub(r'"[^"\n]*"', '""', code)))
    local = set(re.findall(r"local function (\w+)", code)) | own | {
        "if", "and", "or", "not", "return", "in", "elseif", "while", "function", "then", "else"}
    assert names - local <= known, f"not on the radio: {names - local - known}"
    return Radio("model2.yml")


def peak_of(test):
    return test().peak


LOG = "/LOGS/KnobView Air 65 II.csv"


class Pilot(Radio):
    """Flies the Air 65 II, whose battery also reports how many mAh are used."""
    def __init__(self, meter=True):
        super().__init__("model2.yml")
        self.meter, self.mah, self.sim = meter, 0, self.lua.globals().SIM
        self.run(3)

    def file(self): return self.sim.files[LOG] or ""

    def times(self): return [w for w in self.words() if re.match("Flown|Last", w)]

    def use(self, mah):
        self.mah += mah if self.meter else 0
        self.sensors(Capa=self.mah)

    def restart(self):
        self.lua.execute("ctx = W.create({x=0,y=0,w=480,h=320}, {})"); self.run(3)
        return self.times()

    def fly(self, seconds, hidden=False):
        self.set("SE", 1024); self.state("ANGL"); self.run(seconds / 2, hidden); self.use(seconds)
        up = self.run(seconds / 2, hidden); before = self.sim.writes
        self.set("SE", -1024); self.sim.fm = "ANGL*"; self.run(0.5, hidden)
        assert self.sim.writes == before, "not while it lands"
        self.run(3, hidden)
        return up

    def swap(self):
        self.state(link=False); self.run(6); gone = self.times(); self.mah = 0
        # The radio still has the old battery's reports when the link comes back
        self.state("ANGL*"); self.run(0.5); self.sensors(RxBt=4.28); self.use(1); self.run(3)
        return gone


def test_battery():
    r = Pilot(); assert r.times() == [], "nothing flown yet"
    # The time stands still while disarmed, goes on with the next flight, and is never saved in the air
    r.set("SE", 1024); r.state("ANGL"); r.run(70); r.use(90); assert r.sim.writes == 0, "never write in the air"
    has(r.words(), "Flown", "1:10"); assert "Last" not in r.words()
    r.set("SE", -1024); r.sim.fm = "ANGL*"; r.run(30); assert r.times() == ["Flown 1:10"]
    r.said.clear(); has(r.fly(64), "2:14"); assert r.times() == ["Flown 2:14"]
    assert r.said.count("2 minutes ") == 1 and "1 minute " not in r.said, r.said
    assert r.file() == ("date,time,seconds flown,this battery,battery before,mAh used\n"
                      "2026-12-31,14:05,70,70,0,90\n2026-12-31,14:05,64,134,0,154\n"), r.file()

    # A new battery starts from zero, and the one before becomes the last
    assert r.swap() == ["Last battery 2:14"]; assert r.times() == ["Last battery 2:14"]
    words = r.fly(50); has(words, "Flown", "0:50", "Last", "2:14"); assert r.times() == ["Flown 0:50    Last 2:14"]
    r.said.clear(); r.put("SW6", 1024); assert "50 seconds" in r.said, r.said; r.put("SW6", -1024)
    return r


def test_signal():
    r = Pilot(); r.fly(134); r.swap(); r.fly(50)
    # A lost signal is not a new battery: on the ground, in the air, and when it lands without a signal
    r.state(link=False); r.run(8); assert r.times() == ["Last battery 0:50"]
    r.state("ANGL*"); r.run(3); assert r.times() == ["Flown 0:50    Last 2:14"]
    r.set("SE", 1024); r.state("ANGL"); r.run(10); r.use(10); r.state(link=False); r.run(10)
    has(r.words(), "Link lost", "1:10"); r.state("ANGL"); r.run(10); has(r.words(), "Armed", "1:20", "2:14")
    r.state(link=False); r.run(5); r.set("SE", -1024); r.run(8); r.state("ANGL*"); r.run(3)
    assert r.times() == ["Flown 1:25    Last 2:14"], r.times()

    # The radio restarts: with the same battery it goes on, with another it starts again
    assert r.restart() == ["Flown 1:25    Last 2:14"]; r.run(20); assert r.times() == ["Flown 1:25    Last 2:14"]
    r.state(link=False); assert r.restart() == ["Last battery 1:25"]
    r.mah = 0; r.sensors(Capa=0, RxBt=0); r.state("ANGL*"); r.run(1); r.sensors(RxBt=4.3); r.run(3)
    assert r.times() == ["Last battery 1:25"]; r.fly(20); assert r.times() == ["Flown 0:20    Last 1:25"]
    return r


def test_swaps():
    r = Pilot(); r.fly(20)
    # Off screen it counts too. A test of a few seconds does not replace the last battery
    r.swap(); r.fly(61, hidden=True); r.run(); assert r.times() == ["Flown 1:01    Last 0:20"], r.times()
    r.swap(); r.fly(3); r.swap(); assert r.times() == ["Last battery 1:01"]
    # On the computer there is no battery; the next one counts
    r.fly(30); r.state(link=False); r.run(6); r.sensors(RxBt=0.7, Capa=0); r.state("ANGL*"); r.run(5); assert r.times() == ["Flown 0:30    Last 1:01"]
    r.swap(); assert r.times() == ["Last battery 0:30"]
    # The meter may run backwards a little while it stands still
    r.fly(40); r.sensors(Capa=r.mah - 12); r.run(5); assert r.times() == ["Flown 0:40    Last 0:30"]

    # Without a current meter a new link on the ground is a new battery, but not one in the air
    r = Pilot(meter=False)
    r.fly(40); r.state(link=False); r.run(1); r.state("ANGL*"); r.run(3); assert r.times() == ["Flown 0:40"], "a blink"
    r.swap(); assert r.times() == ["Last battery 0:40"]
    r.set("SE", 1024); r.state("ANGL"); r.run(10); r.state(link=False); r.run(10); r.state("ANGL"); r.run(10); has(r.words(), "0:30", "0:40")
    r.set("SE", -1024); r.state("ANGL*"); r.run(3); assert r.times() == ["Flown 0:30    Last 0:40"]
    return r


def test_card():
    r = Pilot(); r.fly(30); r.swap(); r.fly(40); assert r.times() == ["Flown 0:40    Last 0:30"]
    # The power goes in the middle of saving: at most that flight is lost, and the next one is right again
    good = r.file(); r.sim.card = 23; r.fly(20); assert r.file().startswith(good) and not r.file().endswith("\n")
    r.sim.card = None; assert r.restart() == ["Flown 0:40    Last 0:30"]; r.fly(10)
    assert r.restart() == ["Flown 0:50    Last 0:30"]
    # The card does not answer: it goes on in memory, and is saved when the card does
    r.sim.card = "gone"; good = r.file(); r.fly(10); assert r.file() == good and r.times() == ["Flown 1:00    Last 0:30"]
    r.sim.card = None; r.run(12); assert r.file().startswith(good) and re.search(r",10,60,30,\d+\n$", r.file()), r.file()[-60:]
    # A file that says nothing useful, and one from the version that kept a total for each drone
    for text in ("x" * 900, "", "date,time,seconds,total seconds\n2026-12-31,14:05,134,134\n"):
        r.sim.files[LOG] = text; assert r.restart() == []; r.fly(30); assert r.restart() == ["Flown 0:30"]
        assert r.file().startswith(text)
    # The drone refused to arm: not a flight
    good = r.file(); r.set("SE", 1024); r.run(20); r.set("SE", -1024); r.run(3); assert r.file() == good and r.times() == ["Flown 0:30"]
    return r


def test_names():
    r = Pilot(meter=False)
    # Names a card cannot have, and long ones that leave less room
    for name, stored in (('A/B:"C"', "A_B__C_"), ("Long name 15 ch", "Long name 15 ch"), ("Mobula8 HDZero1", "Mobula8 HDZero1")):
        r.lua.execute(f"NAME = {name!r}; INFO = INFO or model.getInfo; CFG = CFG or CONFIG_CHUNK\n"
                      "model.getInfo = function() local i = INFO(); i.name = NAME; return i end\n"
                      "CONFIG_CHUNK = function() local c = CFG(); c.models[NAME] = c.models['Air 65 II']; return c end")
        r.restart(); r.fly(80); has(r.words(), name); assert r.times()[0].startswith("Flown 1:20"), r.times()
        assert r.sim.files[f"/LOGS/KnobView {stored}.csv"], name
        r.swap(); assert r.times()[0].endswith("1:20"); r.lua.execute("ctx.batt = 660"); r.fly(40); assert r.times()[0].startswith("Flown 11:40")
    return r


def test_icons():
    teal, amber, blue, violet = 0x5DCAA5, 0xFABE50, 0x6EB2F5, 0xB8A0F8
    r = Radio("model2.yml"); r.lua.execute("SIM.trainer = 1"); r.run(3)
    drawn = lambda size=18: {(name, c) for x, y, w, h, c, name in r.icons if w == size}
    has({n for n, c in drawn()}, "Safe", "Link", "Heat", "Max throttle", "Rates", "Video")
    assert {n for n, c in drawn(28)} == {"Drone", "Radio"}
    # Every position of every switch has its own icon, in the colour of that position
    seen = []
    for switch, names in (("SA", ("Angle", "Horizon", "Air")), ("SB", ("Pilot", "Student fly", "Turtle")),
                          ("SC", ("Normal", "Headfree", "Set front")), ("SD", ("Flight info", "Clean view", "Trainer")),
                          ("SF", ("Quiet", None, "Beeper"))):
        for value, name, color in ((1024, names[2], amber if switch == "SB" else violet), (0, names[1], blue),
                                   (-1024, names[0], teal)):
            if not name: continue
            r.put(switch, value, 0.5); assert name in {n for n, c in drawn(28)}, f"{name} on the card that pops up"
            r.run(3); assert (name, color) in drawn(), (name, drawn()); seen.append(name)
    assert len(set(seen)) == len(seen) == 14
    # In flight: one icon per switch that is not at rest, and only icons when names do not fit
    r.put("SB", 0, 3); r.set("SE", 1024); r.state("HOR"); r.run(3)
    has(r.words(), "Student fly"); has({n for n, c in drawn()}, "Student fly", "Horizon", "Clock", "Armed")
    r.set("SD", 0); r.put("SF", 1024, 3)
    assert {("Student fly", blue), ("Clean view", blue), ("Beeper", violet)} <= drawn() and "Beeper" not in r.words()
    # Without the icon file the words are still there
    r = Radio("model2.yml", icons=False); r.run(3); assert not r.icons
    has(r.words(), "Safe", "SA", "Angle", "Drone battery", "Video mW", "Link 98%")
    r.put("SA", 1024, 0.5); r.set("SE", 1024); r.state("ANGL"); r.run(3); has(r.words(), "Flown", "Radio")
    # Loading everything also has to stay within what EdgeTX allows
    r = Radio("model2.yml"); n = r.lua.execute("""local n = 0; debug.sethook(function() n = n + 10 end, "", 10)
        W = (function() """ + (ROOT / "WIDGETS/KnobView/main.lua").read_text() + """ end)()
        W.create({x=0,y=0,w=480,h=320}, {}); debug.sethook(); return n""")
    assert 0 < n < LIMIT * 0.6, n
    r.run(6); r.put("SA", 0, 0.5)   # and still draws after loading again
    return r


def test_other():
    # Betaflight telemetry off: no battery or mode, and the arm switch decides the view
    r = Radio("model2.yml"); r.sensors(RxBt=0); r.lua.execute("ctx.volts = nil; SIM.heat = nil")
    r.lua.globals().SIM.fm = None
    has(r.run(), "No data", "--"); has(r.put("SE", 1024, 1), "SE down", "Flown")

    r = Radio("model3.yml")
    has(r.words(), "Not used", "-"); assert "Turtle" not in r.words(); r.fits()
    for w, h in ((480, 272), (240, 160), (120, 45)):
        r = Radio("model2.yml", w, h); r.fits()
        r.set("SE", 1024); r.state("ANGL"); r.run(2); r.fits()
        full = Radio("model2.yml", w, h, event=0)
        has(full.words(), "Max throttle", "Turtle")   # opened full screen
    return r


TESTS = (test_api, test_setup, test_flight, test_arming, test_power, test_student, test_meteor, test_motion, test_alerts,
         test_heat, test_icons, test_battery, test_signal, test_swaps, test_card, test_names, test_other)


def main():
    with ProcessPoolExecutor(4) as pool:
        for test, peak in zip(TESTS, pool.map(peak_of, TESTS)):
            # This also counts the work of the stand-in radio (sim.lua), so the real use is lower
            assert peak < LIMIT * 0.7, (test.__name__, peak)
            print(f"{test.__name__[5:]}: ok, at most {peak} of {LIMIT} instructions per refresh")


if __name__ == "__main__":
    main()
