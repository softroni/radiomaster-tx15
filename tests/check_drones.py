"""Does each drone match the names KnobView shows? Reads the newest Betaflight CLI
backup of each drone; changes nothing. Exit code 1 means they differ.
    python tests/check_drones.py ["folder holding one folder per drone"]"""
import pathlib, re, sys
from lupa.lua53 import LuaRuntime

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from setup_radio import POWER

DRONES = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path.home() / "Documents/FPV Drones"
FOLDERS = {"Meteor 75": "Meteor 75 Pro", "Air 65 II": "Air 65 II"}
# Betaflight msp_box.c permanent ids
MODES = {0: "Armed", 1: "Angle", 2: "Horizon", 6: "Headfree", 7: "Set front", 13: "Beeper",
         19: "Clean view", 26: "Flight log", 35: "Turtle", 47: "Trainer"}
AUX = {0: "SE", 1: "SA", 2: "SB", 3: "SC", 4: "SD", 5: "SF"}
US = {"up": 988, "mid": 1500, "down": 2012}
NOTHING = ("Off", "Normal", "Safe", "Air", "You fly", "Both fly")   # no Betaflight mode selected


def elrs_rounded(us):
    """A channel after ExpressLRS's 3-bit switch modes (crsf_protocol.h)."""
    ticks = round((us - 1500) * 1.6 + 992)
    if abs(ticks - 992) <= 273 // 4:
        return 1500
    step = max(0, min(5, (ticks - 191) * 6 // 1602))
    return {0: 1000, 5: 2000}.get(step, 1500 + (step * 240 + 391 - 992) / 1.6)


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
        labels = re.search(r"(?m)^vtxtable powerlabels (.*)", text).group(1).split()
        vtx = [v for v in re.findall(r"(?m)^vtx \d+ (\d+) \d+ \d+ (\d+) (\d+) (\d+)", text) if v[1] != "0"]
        for ch, power, a, b in vtx:
            for pos, us in US.items():
                if int(ch) in AUX and int(a) <= us < int(b):
                    actual.setdefault((AUX[int(ch)], pos), []).append(f"{labels[int(power) - 1]} mW")
        for sw in AUX.values():
            for pos in US:
                want = names[sw][pos]
                # In the student position the radio sends the drone "up"
                sent = "up" if sw == names.student and pos == "mid" else pos
                have = " + ".join(actual.get((sw, sent), [])) or None
                if want and have != (None if want in NOTHING else want):
                    diffs.append(f"{sw} {pos}: shows {want}, drone does {have or 'nothing'}")
        # SW1-SW5 arrive on AUX7, exactly or rounded, depending on the ExpressLRS mode
        if names.video:
            for button, (_, percent, _) in zip(names.video.values(), POWER):
                sent = 1500 + 5.12 * percent
                for us in (sent, elrs_rounded(sent)):
                    got = [labels[int(p) - 1] for ch, p, a, b in vtx if ch == "6" and int(a) <= us < int(b)]
                    if [g.lower() for g in got] != [button.lower()]:
                        diffs.append(f"video button {button} ({us:.0f} us): drone does {got or 'nothing'}")
            # Without a radio the drone assumes 1500 us, checked above as the Pit button. It must
            # also start that way, and keep the last power when the signal is lost in the air
            start = re.search(r"(?m)^set vtx_power = (\d+)", text)
            if not start or labels[int(start.group(1)) - 1] != "PIT":
                diffs.append("the backup does not show Pit: either the drone does not start in Pit, or the radio "
                             "was on (then it shows the power in use; make it again with the radio off)")
            if re.search(r"(?m)^rxfail 10 (?!h)", text):
                diffs.append("losing the signal would change the video power")
        wanted = {"Rates": ("12", "rate profile"), "LEDs": ("30", "LED profile")}[names.S2.label]
        if not re.search(rf"(?m)^adjrange \d+ \d+ 7 \d+ \d+ {wanted[0]} 7 ", text):
            diffs.append(f"S2 does not select the {wanted[1]}")
        if not re.search(r"(?m)^feature TELEMETRY", text):
            diffs.append("telemetry is off")
        print(f"{model} ({path.name}): " + ("matches" if not diffs else f"{len(diffs)} differences"))
        for d in diffs: print("   ", d)
        ready = ready and not diffs
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
