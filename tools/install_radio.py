"""Put KnobView and its settings on the radio (USB storage mode), then read it all back.
    python tools/install_radio.py BACKUP PLANNED [RADIO volume]
BACKUP is a copy of the radio; PLANNED is what setup_radio.py made from it. Stops before
writing anything if the radio no longer matches BACKUP."""
import os, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
backup, planned = map(pathlib.Path, sys.argv[1:3])
radio = pathlib.Path(sys.argv[3] if len(sys.argv) > 3 else "/Volumes/TX15MAX")

settings = [p.relative_to(planned) for p in sorted(planned.rglob("*.yml"))]
for rel in settings:
    assert (radio / rel).read_bytes() == (backup / rel).read_bytes(), f"{rel} changed since the backup"
work = {pathlib.Path("WIDGETS/KnobView") / n: (ROOT / "WIDGETS/KnobView" / n).read_bytes()
        for n in ("main.lua", "config.lua", "icons.lua")}
silent = pathlib.Path("SOUNDS/en/SYSTEM/sensorko.wav")   # "sensor lost", replaced by silence
if (radio / silent).read_bytes() != (ROOT / silent).read_bytes():
    assert (backup / silent).read_bytes() == (radio / silent).read_bytes(), f"back up {silent} first"
    work[silent] = (ROOT / silent).read_bytes()
work |= {rel: (planned / rel).read_bytes() for rel in settings
         if (planned / rel).read_bytes() != (backup / rel).read_bytes()}
hidden = [(radio / rel).with_name("._" + rel.name) for rel in work]
hidden = [p for p in hidden if not p.exists()]
for rel, data in work.items():
    (radio / rel).parent.mkdir(parents=True, exist_ok=True)
    with open(radio / rel, "wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
for rel in work:                   # the radio's compiled copy of the previous version
    if rel.suffix == ".lua":
        (radio / rel).with_suffix(".luac").unlink(missing_ok=True)
for p in hidden:                   # macOS adds these on its own
    p.unlink(missing_ok=True)
for rel, data in work.items():
    assert (radio / rel).read_bytes() == data, f"{rel} did not read back correctly"
    print("written and read back:", rel, len(data), "bytes")
