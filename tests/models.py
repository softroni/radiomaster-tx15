"""Turn the text of an EdgeTX model .yml into the Lua table that sim.lua uses."""
import re

MLTPX = {"ADD": 0, "MUL": 1, "REPL": 2}


def section(text, name):
    m = re.search(rf"(?m)^{name}:.*\n((?:[ \t].*\n?)*)", text)
    return m.group(1) if m else ""


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_lua(text):
    mixes = {}
    for item in re.split(r"(?m)^ -\s*$", section(text, "mixData"))[1:]:
        d = dict(re.findall(r"(?m)^\s+(\w+): *(.*?)\s*$", item))
        # The simulator has no conditional mixes; fail rather than show them wrongly.
        assert d["swtch"] == '"NONE"', f"conditional mix not supported: {d}"
        mixes.setdefault(int(d["destCh"]), []).append(
            f'{{src={d["srcRaw"]},weight={d["weight"]},offset={d["offset"]},mltpx={MLTPX[d["mltpx"]]}}}')
    name = re.search(r'(?m)^header:\s*\n\s+name: "([^"]*)"', text).group(1)
    chans = ",".join(f"[{c + 1}]={{{','.join(v)}}}" for c, v in sorted(mixes.items()))
    return f"{{name={quote(name)},mixes={{{chans}}}}}"
