"""Does each drone match the names KnobView shows? Reads the newest Betaflight CLI
backup of each drone; changes nothing. Exit code 1 means they differ.
    python tests/check_drones.py ["folder holding one folder per drone"]"""
import pathlib, re, sys
from lupa.lua53 import LuaRuntime

ROOT = pathlib.Path(__file__).resolve().parent.parent
DRONES = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path.home() / "Documents/FPV Drones"
FOLDERS = {"Meteor 75": "Meteor 75 Pro", "Air 65 II": "Air 65 II"}
# Betaflight msp_box.c permanent ids
MODES = {0: "Armed", 1: "Angle", 2: "Horizon", 6: "Headfree", 7: "Set front", 13: "Beeper",
         19: "Clean view", 26: "Flight log", 35: "Turtle", 47: "Trainer"}
AUX = {0: "SE", 1: "SA", 2: "SB", 3: "SC", 4: "SD", 5: "SF"}
US = {"up": 988, "mid": 1500, "down": 2012}
NOTHING = ("Off", "Normal", "Safe", "Air")   # no Betaflight mode selected


def backup(folder):
    files = [f for f in (DRONES / folder).glob("BTFL_cli_backup_*.txt")
             if re.search(r"\d{8}_\d{6}", f.name) and not f.name.endswith("_dump.txt")]
    return max(files, key=lambda f: re.search(r"\d{8}_\d{6}", f.name).group()) if files else None


def main():
    lua = LuaRuntime()
    cfg = lua.execute((ROOT / "WIDGETS/KnobView/config.lua").read_text())
    ready = True
    for model, folder in FOLDERS.items():
        path = backup(folder)
        if not path:
            print(f"{model}: no backup found"); ready = False; continue
        text, names, diffs = path.read_text(), cfg.models[model], []
        actual = {}
        for mode, ch, a, b in re.findall(r"(?m)^aux \d+ (\d+) (\d+) (\d+) (\d+)", text):
            for pos, us in US.items():
                if int(a) <= us < int(b) and int(ch) in AUX:
                    actual.setdefault((AUX[int(ch)], pos), []).append(MODES.get(int(mode), f"mode {mode}"))
        for sw in AUX.values():
            for pos in US:
                want = names[sw][pos]
                have = " + ".join(actual.get((sw, pos), [])) or None
                if want and have != (None if want in NOTHING else want):
                    diffs.append(f"{sw} {pos}: shows {want}, drone does {have or 'nothing'}")
        for ch, power, a, b in re.findall(r"(?m)^vtx \d+ (\d+) \d+ \d+ (\d+) (\d+) (\d+)", text):
            if int(ch) in AUX and int(power):
                diffs.append(f"{AUX[int(ch)]} also sets video power level {power}")
        levels = {int(p) for p in re.findall(r"(?m)^vtx \d+ \d+ \d+ \d+ (\d+)", text)}
        if len(levels) < len(names.video):
            diffs.append(f"video power: {len(levels)} of {len(names.video)} levels set up")
        if not re.search(r"(?m)^adjrange \d+ \d+ 7 \d+ \d+ 12 7 ", text):
            diffs.append("S2 does not select the rate profile")
        if not re.search(r"(?m)^feature TELEMETRY", text):
            diffs.append("telemetry is off")
        print(f"{model} ({path.name}): " + ("matches" if not diffs else f"{len(diffs)} differences"))
        for d in diffs: print("   ", d)
        ready = ready and not diffs
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
