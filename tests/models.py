"""Turn an EdgeTX model .yml into the Lua table that sim.lua uses."""
import re

TYPES = {"NONE": 0, "TOGGLE": 1, "2POS": 2, "3POS": 3, "GLOBAL": 2}
SWITCHES = ["SA", "SB", "SC", "SD", "SE", "SF"] + [f"SW{i}" for i in range(1, 7)]
MLTPX = {"ADD": 0, "MUL": 1, "REPL": 2}


def section(text, name):
    m = re.search(rf"(?m)^{name}:.*\n((?:[ \t].*\n?)*)", text)
    return m.group(1) if m else ""


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_lua(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    mixes = {}
    for item in re.split(r"(?m)^ -\s*$", section(text, "mixData"))[1:]:
        d = dict(re.findall(r"(?m)^\s+(\w+): *(.*?)\s*$", item))
        # The simulator has no conditional mixes; fail rather than show them wrongly.
        assert d["swtch"] == '"NONE"', f"conditional mix not supported: {d}"
        mixes.setdefault(int(d["destCh"]), []).append(
            f'{{src={d["srcRaw"]},weight={d["weight"]},offset={d["offset"]},mltpx={MLTPX[d["mltpx"]]}}}')
    types = ["3POS", "3POS", "3POS", "3POS", "2POS", "TOGGLE"]
    switches = [f'{{type={TYPES[t]},name="{SWITCHES[i]}"}}' for i, t in enumerate(types)]
    custom = section(text, "customSwitches")
    for i in range(1, 7):
        m = re.search(rf'SW{i}:\s+name: "([^"]*)"\s+type: (\w+)', custom)
        switches.append(f"{{type={TYPES[m.group(2)] if m else 0},name={quote(m.group(1) if m else '')}}}")
    name = re.search(r'(?m)^header:\s*\n\s+name: "([^"]*)"', text).group(1)
    chans = ",".join(f"[{c + 1}]={{{','.join(v)}}}" for c, v in sorted(mixes.items()))
    return (f"{{name={quote(name)},mixes={{{chans}}},switches={{{','.join(switches)}}}}}")
