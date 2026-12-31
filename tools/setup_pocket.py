"""Add the student's profile, "Air 65 II", to a RadioMaster Pocket (EdgeTX 2.10). Made from
the Pocket's own basic profile:
    python tools/setup_pocket.py POCKET_MODELS_FOLDER OUTPUT_FOLDER
It sends the four sticks down the trainer cable and nothing else. The Pocket's own transmitter
is off in this profile, so it can never reach the drone past the teacher."""
import pathlib, re, sys

NAME, BASE = "Air 65 II", "POCKET"


def student(text):
    text = re.sub(r'(?m)^(header: *\n +name: )".*"', rf'\1"{NAME}"', text, count=1)
    # No transmitter, telemetry, spare switches, trims or leftovers from the basic profile
    for part in ("timers", "moduleData", "telemetrySensors", "limitData", "curves", "points",
                 "flightModeData", "switchWarningState", "modelRegistrationID"):
        text = re.sub(rf"(?m)^{part}:.*\n(?: .*\n)*", "", text)
    mixes = re.search(r"(?m)^mixData: *\n((?: .*\n)+)", text).group(1)
    keep = [m for m in re.findall(r"(?m)^ -\n(?:   .*\n)+", mixes) if int(re.search(r"destCh: (\d+)", m)[1]) < 4]
    text = text.replace(mixes, "".join(keep))
    assert re.search(r"(?m)^trainerData: *\n   mode: SLAVE$", text), "the basic profile is not set to student"
    return re.sub(r"(?m)^extendedLimits: 1$", "extendedLimits: 0", text)


def planned(folder):
    """{file name: text} of the one new profile, in the first free place."""
    models = {p.name: p.read_bytes().decode().replace("\r\n", "\n") for p in sorted(pathlib.Path(folder).glob("model[0-9][0-9].yml"))}
    names = {re.search(r'(?m)^header: *\n +name: "(.*)"', t)[1]: t for t in models.values()}
    assert NAME not in names, f"the Pocket already has a profile called {NAME}"
    free = next(f"model{i:02}.yml" for i in range(60) if f"model{i:02}.yml" not in models)
    return {free: student(names[BASE])}


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    assert out.resolve() != pathlib.Path(sys.argv[1]).resolve()
    for name, text in planned(sys.argv[1]).items():
        (out / name).write_bytes(text.replace("\n", "\r\n").encode())
        print("made", out / name)
