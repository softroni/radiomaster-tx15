"""SW1 to SW6 as the TX15's firmware handles them, driven by a model's own settings.
Follows evalFunctionSwitches, setFSStartupPosition, getLogicalSwitch and
logicalSwitchesTimerTick in EdgeTX's switches.cpp (August to December 2025)."""
import re
from models import section

NAMES = [f"SW{i}" for i in range(1, 7)]


def items(text):
    return [dict(re.findall(r'(?m)^ +(\w+): *"?(.*?)"? *$', body))
            for body in re.split(r"(?m)^   (?:\w+: *|-)$", text)[1:]]


class Buttons:
    def __init__(self, text):
        self.cfg = dict(zip(NAMES, items(section(text, "customSwitches"))))
        self.always = {g for g, v in re.findall(r"(\d):\n +v: (\d)", section(text, "cfsGroupOn")) if v == "1"}
        self.logic = items(section(text, "logicalSw"))
        mixes = re.split(r"(?m)^ -\s*$", section(text, "mixData"))[1:]
        mixes = [dict(re.findall(r'(?m)^ +(\w+): *"?(.*?)"? *$', m)) for m in mixes]
        self.mixes = [m for m in mixes if m["destCh"] == "10"]
        self.on = {n: c["state"] == "1" for n, c in self.cfg.items()}
        self.saved = [l["lsState"] == "1" for l in self.logic]
        self.start()

    def start(self):
        """Power on: the saved buttons and lasting sticky switches come back, the rest starts afresh."""
        for n, c in self.cfg.items():
            if c["type"] == "TOGGLE" or c["start"] == "START_OFF": self.on[n] = False
            elif c["start"] == "START_ON": self.on[n] = True
        self.down, self.before = set(), set()
        self.timer = [None] * len(self.logic)
        self.sticky = [[l["lsPersist"] == "1" and s, False] for l, s in zip(self.logic, self.saved)]
        self.result = [False] * len(self.logic)
        self.wait(0.2)

    def evaluate(self):
        for n, c in self.cfg.items():
            pressed = n in self.down
            if pressed == (n in self.before): continue
            if pressed or c["type"] == "TOGGLE":
                self.on[n] = True if c["group"] in self.always else not self.on[n]
            if c["group"] != "0" and pressed:
                for o in self.cfg:
                    if o != n and self.cfg[o]["group"] == c["group"]: self.on[o] = False
            self.before ^= {n}

    def switch(self, s):
        if s == "NONE": return True
        if s[0] == "!": return not self.switch(s[1:])
        if s[0] == "L": return self.result[int(s[1:]) - 1]
        return self.on[s[:3]] == {"0": False, "2": True}[s[3]]

    def wait(self, seconds):
        """The logic runs all the time; its timers and sticky switches every 0.1 s."""
        for _ in range(max(1, round(seconds * 10))):
            self.evaluate()
            for tick in (True, False):
                for i, l in enumerate(self.logic):
                    if l["func"] == "FUNC_GREATER": continue   # compares the two throttles, no buttons
                    v1, v2 = l["def"].split(",")
                    if l["func"] == "FUNC_STICKY":
                        state, last = self.sticky[i]
                        if tick:
                            now = self.switch(v2 if state else v1)
                            if now and not last: state = not state
                            self.sticky[i] = [state, now]
                        self.result[i] = self.saved[i] = state and self.switch(l["andsw"])
                        continue
                    assert l["func"] == "FUNC_AND" and l["duration"] == "0", l
                    ok = self.switch(l["andsw"]) and self.switch(v1) and self.switch(v2)
                    if not ok: self.timer[i] = None
                    elif self.timer[i] is None: self.timer[i] = int(l["delay"])
                    elif tick and self.timer[i]: self.timer[i] -= 1
                    self.result[i] = ok and self.timer[i] == 0

    def press(self, *names, seconds=0.2):
        self.down |= set(names); self.wait(seconds)
        self.down -= set(names); self.wait(0.2)

    def glitch(self, seconds=0.1):
        self.press(*NAMES, seconds=seconds)

    def sent(self):
        """Channel 11 in percent."""
        total = 0
        for m in self.mixes:
            if not self.switch(m["swtch"]): continue
            value = 1 if m["srcRaw"] == "MAX" or self.on[m["srcRaw"]] else -1
            value = value * int(m["weight"]) + int(m["offset"])
            total = value if m["mltpx"] == "REPL" else total + value
        return total
