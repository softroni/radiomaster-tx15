"""Build preview/index.html from the real widget files: python preview/build.py [MODELS dir]"""
import glob, json, pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
import make_icons
from models import to_lua
from setup_radio import planned

folder = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(str(ROOT / "backup/TX15MAX-*/MODELS")))[-1]
settings = planned(pathlib.Path(folder).parent)
models = [to_lua(settings[f"MODELS/model{i}.yml"]) for i in (1, 2)]
names = [re.match(r'\{name="([^"]*)"', m).group(1) for m in models]
page = (ROOT / "preview/template.html").read_text()
for key, value in {
    "/*SIM*/": (ROOT / "tests/sim.lua").read_text(),
    "/*CONFIG*/": (ROOT / "WIDGETS/KnobView/config.lua").read_text(),
    "/*ICONS*/": make_icons.lua(dense=2),   # the preview draws two pixels for each of the radio's
    "/*MAIN*/": (ROOT / "WIDGETS/KnobView/main.lua").read_text(),
    "/*MODELS*/": "{" + ",\n".join(models) + "}",
    "/*NAMES*/[]": json.dumps(names),
}.items():
    assert page.count(key) == 1, key
    assert "</script" not in value
    page = page.replace(key, value)
(ROOT / "preview/index.html").write_text(page)
print("built", len(page), "bytes for", names)
