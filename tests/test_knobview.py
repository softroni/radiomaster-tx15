"""Run KnobView in Lua 5.3 against real model files: python tests/test_knobview.py [MODELS dir]"""
import glob, pathlib, sys
from lupa.lua53 import LuaRuntime
from PIL import ImageFont
from models import to_lua

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODELS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else \
    pathlib.Path(sorted(glob.glob(str(ROOT / "backup/TX15MAX-*/MODELS")))[-1])
LIMIT = 20000  # MAX_INSTRUCTIONS in EdgeTX 3.0 lua_widget.cpp
FONT = "/System/Library/Fonts/Helvetica.ttc"
fonts = {}


def width(s, px):
    if px not in fonts:
        fonts[px] = ImageFont.truetype(FONT, px)
    return fonts[px].getlength(str(s))


class Radio:
    def __init__(self, model, w=480, h=320, planned=True, event=None):
        self.lua, self.texts, self.rects, self.said = LuaRuntime(), [], [], []
        self.w, self.h, self.event, self.peak = w, h, event, 0
        g = self.lua.globals()
        g.host_text = lambda *a: self.texts.append(a)
        g.host_rect = lambda *a: self.rects.append(a)
        g.host_width = width
        g.host_say = self.said.append
        src = lambda p: (ROOT / p).read_text()
        self.lua.execute(src("tests/sim.lua"))
        self.lua.execute("CONFIG_CHUNK = function() " + src("WIDGETS/KnobView/config.lua") + "\nend")
        table = to_lua(MODELS / model)
        self.lua.execute("SIM.model = " + (f"SIM.plan({table})" if planned else table))
        self.lua.execute("W = (function() " + src("WIDGETS/KnobView/main.lua") + "\nend)()")
        self.lua.execute(f"""
          ctx = W.create({{x=0,y=0,w={w},h={h}}}, {{}})
          function frame(ev, hidden)
            local n = 0
            debug.sethook(function() n = n + 10 end, "", 10)
            local ok, err = pcall(hidden and W.background or W.refresh, ctx, ev)
            debug.sethook()
            SIM.t = SIM.t + 5
            assert(ok, err)
            return n
          end""")
        self.set("SW1", 1024) if planned else None
        self.sensors(RxBt=4.28, RQly=98)
        self.lua.globals().SIM.sensor["tx-voltage"] = 7.9
        self.run(1)
        self.said.clear()

    def run(self, seconds=0.05, hidden=False):
        for _ in range(max(1, round(seconds * 20))):
            self.texts.clear(); self.rects.clear()
            self.peak = max(self.peak, self.lua.globals().frame(self.event, hidden))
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
        """Nothing may be drawn off screen."""
        for x, y, w, h, *_ in self.rects:
            assert w >= 0 and h >= 0 and x >= 0 and y >= 0 and x + w <= self.w and y + h <= self.h, (x, y, w, h)
        for x, y, s, px, align, _ in self.texts:
            n = width(s, px)
            left = x - n / 2 if align == 1 else x - n if align == 2 else x
            assert left >= 0 and left + n <= self.w and y >= 0 and y + px <= self.h, (s, x, y, px)


def has(words, *wanted):
    for w in wanted:
        assert w in words, (w, words)


def test_setup(f):
    r = Radio(f)
    has(r.words(), "Safe", "Drone battery", "4.28 V", "93%", "7.9 V", "80%", "Max throttle", "Rates",
        "Angle", "Horizon", "Air", "Flight log", "Turtle", "Headfree", "Set front", "Clean view",
        "Trainer", "Armed", "Beeper", "Pit", "25", "100", "200", "400")
    # S1 multiplies throttle: the cap must match the mix, 50% to 100%
    for raw, want in ((-1024, "50%"), (0, "75%"), (1024, "100%")):
        has(r.put("s1", raw), want)
    for raw, want in ((-1024, "Soft"), (0, "Normal"), (1024, "Fast")):
        r.put("s2", raw, 2)
        assert want in [t[2] for t in r.texts if t[3] == 24], (raw, want)
    r.fits()
    r.state("STAB*"); r.put("SE", 1024)
    has(r.words(), "Not armed")
    r.state(link=False); has(r.words(), "No link")
    return r


def test_flight(f):
    r = Radio(f)
    r.set("SE", 1024)
    r.state("ANGL"); r.run(134)
    has(r.words(), "Armed", "Angle", "Flight time", "2:14", "4.28", "93%", "98%", "S2 Rates")
    assert "Horizon" not in r.words(), "the switch list belongs to the setup view"
    assert r.said.count("1 minute ") == 1 and r.said.count("2 minutes ") == 1, r.said
    r.fits()
    # A flick is shown large, then becomes a small note
    r.said.clear()
    words = r.put("SD", 0)
    assert ("Clean view", 32) in [(t[2], t[3]) for t in r.texts], words
    r.fits(); r.run(2)
    has(r.words(), "Clean view", "Radio")
    r.put("SB", 1024, 2); has(r.words(), "Turtle, Clean view")
    assert "turton.wav" in r.said, r.said
    r.fits(); r.put("SB", -1024); r.put("SD", -1024, 2)
    # Losing the link in the air keeps the flight view, with a warning
    r.state("ANGL", link=False); has(r.words(), "Link lost", "Flight time", "Lost")
    # Landing brings back the setup view with the flight's length
    r.state("ANGL*"); r.put("SE", -1024)
    assert any(w.startswith("Last 2:") for w in r.words()), r.words()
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


def test_heat():
    r = Radio("model2.yml")
    has(r.words(), "43°C")
    sim = r.lua.globals().SIM
    before = sim.asked; r.run(30)
    assert 9 <= sim.asked - before <= 11, "one small request every 3 s"
    for extra in (0, 1, 3):      # the reply grows with the number of modes
        sim.flagBytes, sim.heat = extra, 50 + extra
        has(r.run(4), f"{50 + extra}°C")
    r.said.clear(); sim.heat = 84; r.run(4)
    assert "danger.wav" in r.said and "84 degrees" in r.said, r.said
    r.set("SE", 1024); r.state("ANGL"); r.run(2)
    has(r.words(), "84°C"); r.fits()
    r.state("ANGL", link=False)
    assert {t[5] for t in r.texts if t[2] == "84°C"} == {0xA3AFBB}, "old readings are grey"
    r.said.clear(); r.run(20); assert not r.said, "and are not called out"
    r.state("ANGL"); sim.heat = None; r.run(20)
    assert not any("°C" in str(w) for w in r.words()), "an old temperature must not linger"


def main():
    for f in ("model1.yml", "model2.yml"):
        peak = max(test_setup(f).peak, test_flight(f).peak)
        assert peak < LIMIT * 0.6, peak
        print(f"{f}: ok, peak {peak} of {LIMIT} instructions per refresh")
    test_alerts()
    test_heat()
    print("spoken alerts, temperature: ok")

    # Betaflight telemetry off: no battery or mode, and the arm switch decides the view
    r = Radio("model2.yml"); r.sensors(RxBt=0); r.lua.execute("ctx.volts = nil; SIM.heat = nil")
    r.lua.globals().SIM.fm = None
    has(r.run(), "No data", "--"); has(r.put("SE", 1024), "SE down", "Flight time"); r.fits()

    # The radio as it is today has no video buttons yet, so none are drawn
    r = Radio("model2.yml", planned=False)
    assert "Video mW" not in r.words(); r.fits()
    r.set("SE", 1024); r.state("ANGL"); r.fits()

    r = Radio("model3.yml")
    has(r.words(), "Not used", "-"); assert "Turtle" not in r.words(); r.fits()
    for w, h in ((480, 272), (240, 160), (120, 45)):
        r = Radio("model2.yml", w, h); r.fits()
        r.set("SE", 1024); r.state("ANGL"); r.run(2); r.fits()
        full = Radio("model2.yml", w, h, event=0)
        has(full.words(), "Max throttle", "Turtle")   # opened full screen
    print("telemetry off, today's radio, unnamed model, other sizes: ok")


if __name__ == "__main__":
    main()
