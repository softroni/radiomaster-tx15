"""Draw KnobView's icons and write WIDGETS/KnobView/icons.lua: python tools/make_icons.py
Each icon is drawn on a 24 x 24 grid, many times too large, then shrunk to the sizes the
screen uses. The radio gets only how solid each pixel is, and gives the icon its colour."""
import math, pathlib
from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
SMALL, BIG = 18, 28
K = 32                     # drawing scale; 24 * 32 is large enough for smooth edges


class Pen:
    def __init__(self):
        self.im = Image.new("L", (24 * K, 24 * K))
        self.d = ImageDraw.Draw(self.im)

    def dot(self, x, y, r, on=255):
        self.d.ellipse([(x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K], fill=on)

    def line(self, *pts, w=2.2, on=255):
        self.d.line([(x * K, y * K) for x, y in pts], fill=on, width=round(w * K))
        for x, y in pts:
            self.dot(x, y, w / 2, on)

    def arc(self, x, y, r, start, end, w=2.2, on=255):
        """Degrees, clockwise from 3 o'clock"""
        n = max(8, int(abs(end - start) / 4))
        self.line(*[(x + r * math.cos(math.radians(start + (end - start) * i / n)),
                     y + r * math.sin(math.radians(start + (end - start) * i / n))) for i in range(n + 1)], w=w, on=on)

    def shape(self, *pts, on=255, soft=1.0):
        """A filled shape with rounded corners"""
        self.d.polygon([(x * K, y * K) for x, y in pts], fill=on)
        if soft:
            self.line(*pts, pts[0], w=soft, on=on)

    def box(self, x1, y1, x2, y2, r=2, on=255):
        self.d.rounded_rectangle([x1 * K, y1 * K, x2 * K, y2 * K], r * K, fill=on)

    def slash(self):
        """Crossed out, with a gap so that the line stays readable"""
        self.line((4, 2.5), (21.5, 20), w=2.4, on=0)
        self.line((3, 4), (20.5, 21.5), w=2.2)


def curve(a, b, c, n=16):
    return [tuple((1 - t) ** 2 * p + 2 * t * (1 - t) * q + t * t * r for p, q, r in zip(a, b, c))
            for t in (i / n for i in range(n + 1))]


def angle(p):
    p.line((3.5, 20), (21, 20)); p.line((3.5, 20), (16, 4)); p.arc(3.5, 20, 10, -50, 0, w=1.8)
def horizon(p):
    p.dot(12, 12, 10); p.dot(12, 12, 7.8, 0)
    p.d.pieslice([2 * K, 2 * K, 22 * K, 22 * K], 0, 180, fill=255)
def air(p):
    p.line((2.5, 8.5), (11, 8.5)); p.arc(11, 5.9, 2.6, 90, -150)
    p.line((2.5, 13), (18.5, 13)); p.arc(18.5, 9.9, 3.1, 90, -150)
    p.line((2.5, 17.5), (13.5, 17.5)); p.arc(13.5, 19.7, 2.2, -90, 130)
def pilot(p):
    p.dot(12, 7.5, 4.5); p.d.pieslice([3.5 * K, 13.5 * K, 20.5 * K, 29.5 * K], 180, 360, fill=255)
def cap(p):
    p.shape((6, 11), (18, 11), (18, 16.5), *curve((18, 16.5), (12, 22), (6, 16.5)))
    p.shape((1.5, 9), (12, 3.5), (22.5, 9), (12, 14.5), on=0, soft=3)
    p.shape((2, 9), (12, 4), (22, 9), (12, 14)); p.line((21.3, 9.5), (21.3, 16), w=1.8)
def nocap(p):
    cap(p); p.slash()
def turtle(p):
    p.line((5.5, 16), (4.5, 19.5), w=3.4); p.line((14.5, 16), (15.5, 19.5), w=3.4)
    p.line((17, 15), (20.5, 11.5), w=2.6); p.dot(20.6, 10.8, 2.5)
    p.d.pieslice([1.5 * K, 5 * K, 18.5 * K, 27 * K], 180, 360, fill=255)
    p.line((2.6, 13.2), (17.4, 13.2), w=1.2, on=0); p.line((10, 13), (10, 5), w=1.2, on=0)
    p.dot(21.2, 10.2, 0.7, 0)
def front(p):
    p.shape((12, 3), (19.5, 20.5), (12, 16.5), (4.5, 20.5), soft=1.6)
def compass(p):
    p.dot(12, 12, 10); p.dot(12, 12, 7.8, 0)
    p.shape((16.4, 7.6), (13.8, 13.8), (7.6, 16.4), (10.2, 10.2), soft=0.8); p.dot(12, 12, 1.3, 0)
def flag(p):
    p.line((5.5, 3), (5.5, 21.5)); p.shape((6, 4), (20, 4), (16.5, 8.8), (20, 13.6), (6, 13.6), soft=1.2)
def info(p):
    p.box(1.5, 4, 22.5, 20, 3); p.box(3.6, 6.1, 20.4, 17.9, 1.4, 0)
    p.line((7, 9.6), (11, 9.6), w=1.9); p.line((15, 9.6), (17, 9.6), w=1.9)
    p.line((7, 14.4), (9, 14.4), w=1.9); p.line((13, 14.4), (17, 14.4), w=1.9)
def eye(p):
    p.line(*curve((2, 12), (12, -0.5), (22, 12)), *curve((22, 12), (12, 24.5), (2, 12))); p.dot(12, 12, 3.4)
def shield(p):
    p.shape((12, 2.5), (19.8, 5.5), (19.8, 11.5), *curve((19.8, 11.5), (19, 18.5), (12, 21.8)),
            *curve((12, 21.8), (5, 18.5), (4.2, 11.5)), (4.2, 5.5))
    p.line((8.2, 11.8), (11, 14.8), (16, 9), w=2.2, on=0)
def lock(p):
    p.arc(12, 8, 4.6, 180, 360, w=2.4); p.line((7.4, 8), (7.4, 12), w=2.4); p.line((16.6, 8), (16.6, 12), w=2.4)
    p.box(4.2, 10.5, 19.8, 21.8, 2.4); p.dot(12, 15.4, 1.7, 0); p.line((12, 15.4), (12, 18.2), w=1.5, on=0)
def power(p):
    p.arc(12, 13, 8.2, -52, 232, w=2.5); p.line((12, 3), (12, 12), w=2.5)
def bell(p):
    p.shape((6.6, 9), *curve((6.6, 9), (7, 3.6), (12, 3.6)), *curve((12, 3.6), (17, 3.6), (17.4, 9)),
            (17.6, 13), (19.8, 17), (4.2, 17), (6.4, 13), soft=1.2)
    p.d.pieslice([9.2 * K, 16.2 * K, 14.8 * K, 22 * K], 0, 180, fill=255)
def beeper(p):
    bell(p); p.arc(12, 9, 10.2, -38, 14, w=1.8); p.arc(12, 9, 10.2, 166, 218, w=1.8)
def quiet(p):
    bell(p); p.slash()
def gauge(p):
    p.arc(12, 14, 9.4, 155, 385, w=2.4); p.line((12, 14), (16.6, 8.4), w=2.2); p.dot(12, 14, 2.4)
def rates(p):
    p.arc(12, 12.5, 8.2, -20, 262, w=2.4); p.shape((10.5, 0.8), (17, 4.6), (10.5, 8.4), soft=0.6)
def drone(p):
    p.line((6.2, 6.2), (17.8, 17.8), w=2); p.line((17.8, 6.2), (6.2, 17.8), w=2)
    for x in (6.2, 17.8):
        for y in (6.2, 17.8):
            p.arc(x, y, 4.2, 0, 360, w=1.7)
    p.box(8.8, 8.2, 15.2, 15.8, 2)
def radio(p):
    p.line((17, 8), (20.4, 2), w=2.2)
    p.shape((4.4, 7.4), (19.6, 7.4), (22.4, 18.6), (19.4, 20.6), (15.6, 16.8), (8.4, 16.8), (4.6, 20.6), (1.6, 18.6), soft=1.8)
    p.line((5.2, 12), (10, 12), w=1.9, on=0); p.line((7.6, 9.6), (7.6, 14.4), w=1.9, on=0)
    p.dot(14.7, 13.6, 1.4, 0); p.dot(17.6, 10.4, 1.4, 0)
def heat(p):
    p.line((12, 5.5), (12, 15), w=7.6); p.dot(12, 17, 5.2)
    p.line((12, 5.5), (12, 15), w=3.8, on=0); p.dot(12, 17, 3.3, 0)
    p.line((12, 9.5), (12, 17), w=1.8); p.dot(12, 17, 2.2)
def link(p):
    for i, top in enumerate((16, 12, 8, 3.5)):
        p.box(2 + i * 5.3, top, 6 + i * 5.3, 20.5, 1.2)
def clock(p):
    p.arc(12, 13.6, 8.2, 0, 360, w=2.2); p.line((12, 13.6), (12, 9.2), w=2); p.line((12, 13.6), (15, 13.6), w=2)
    p.line((9.8, 2.2), (14.2, 2.2), w=2.2)
def video(p):
    p.box(1.5, 5.8, 15.6, 18.2, 2.6); p.shape((17.6, 10.8), (22, 7.6), (22, 16.4), (17.6, 13.2), soft=1)
def pit(p):
    video(p); p.slash()


# By the name on the screen, so that a switch shows the icon of its position
ICONS = {
    "Angle": angle, "Horizon": horizon, "Air": air,
    "Pilot": pilot, "Student fly": cap, "No student": nocap, "Turtle": turtle,
    "Normal": front, "Headfree": compass, "Set front": flag,
    "Flight info": info, "Clean view": eye, "Trainer": shield,
    "Safe": lock, "Armed": power, "Quiet": quiet, "Beeper": beeper,
    "Max throttle": gauge, "Rates": rates,
    "Drone": drone, "Radio": radio, "Heat": heat, "Link": link, "Clock": clock, "Video": video, "Pit": pit,
}


def pixels(name, size):
    p = Pen()
    ICONS[name](p)
    return p.im.resize((size, size), Image.BOX)


def rows(name, size):
    im = pixels(name, size)
    return ["".join(".123456789abcdef"[round(im.getpixel((x, y)) / 17)] for x in range(size)) for y in range(size)]


def lua(dense=1):
    out = [HEAD]
    for key, size in (("small", SMALL * dense), ("big", BIG * dense)):
        out.append(f"icons.{key} = {{\n")
        for name in ICONS:
            out.append(f'["{name}"] = icon({size}, [[\n' + "\n".join(rows(name, size)) + "]]),\n")
        out.append("}\n")
    return "".join(out) + "return icons\n"


HEAD = """-- KnobView's icons. Made by tools/make_icons.py: change them there, not here.
-- One character for each pixel, from . (clear) to f (solid).
local LEVEL = { ["\\n"] = "", ["."] = "\\0" }
for i = 1, 15 do LEVEL[string.format("%x", i)] = string.char(i * 17) end

-- What lcd.drawBitmapPattern expects: width and height in two bytes each, then the pixels
local function icon(size, art)
  return string.char(size, 0, size, 0) .. (string.gsub(art, ".", LEVEL))
end

local icons = {}
"""

if __name__ == "__main__":
    text = lua()
    (ROOT / "WIDGETS/KnobView/icons.lua").write_text(text)
    print("wrote", len(ICONS), "icons,", len(text), "bytes")
