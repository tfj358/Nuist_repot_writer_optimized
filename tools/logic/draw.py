from PIL import Image, ImageDraw, ImageFont
import csv
from pathlib import Path

sim = Path("trace.csv").is_file()
if sim:
    with open("trace.csv") as data:
        R = list(csv.DictReader(data))
else:
    R = []
if sim and len(R) != 341:
    raise ValueError("采样不完整")


def v(key, i):
    r = R[i]
    if key.startswith("bit"):
        return int(r["r"]) >> int(key[-1]) & 1
    if key.startswith("lamp"):
        return int(r["yr"], 16) >> int(key[-1]) & 1
    if key == "off":
        return 1 + int(r["s"])
    return int(r[key], 16 if key in ("yr", "ys") else 10)


for row in R[2:]:
    for k, z in [("yr", "r"), ("ys", "s")]:
        val = int(row[k], 16)
        if bin(val).count("1") != 7 or val != 255 - 2 ** int(row[z]):
            raise ValueError("译码与地址不一致")
navy = "#182D40"
teal = "#006A70"
blue = "#225E9D"
gray = "#627182"
grid = "#CBD8DF"


def start(h):
    global im, d
    im = Image.new("RGB", (1920, h), "white")
    d = ImageDraw.Draw(im)


def txt(x, y, t, size=36, c=navy, b=False, anchor="mm"):
    f = ImageFont.truetype("C:/Windows/Fonts/msyh" + ("bd" if b else "") + ".ttc", size)
    d.text((x, y), str(t), font=f, anchor=anchor, fill=c)


def line(*pts, c=navy, w=4):
    d.line(pts, fill=c, width=w, joint="curve")


def arrow(x, y, x1, y1, c=navy):
    line((x, y), (x1, y1), c=c)
    if x1 > x:
        d.polygon([(x1, y1), (x1 - 17, y1 - 9), (x1 - 17, y1 + 9)], fill=c)
    if x1 == x:
        d.polygon([(x1, y1), (x1 - 9, y1 - 16), (x1 + 9, y1 - 16)], fill=c)


def box(x, y, x1, y1, t="", size=38):
    d.rectangle([x, y, x1, y1], fill="#F4F8FA", outline=navy, width=4)
    if t:
        txt((x + x1) // 2, (y + y1) // 2, t, size, navy, True)


def wave(name, signals, a, b, step, h=84):
    if not sim:
        return
    start(len(signals) * h + 99)

    def X(t):
        return 240 + round((t - a) * 1610 / (b - a))

    for t in range(a, b + 1, step):
        x = X(t)
        line((x, 5), (x, len(signals) * h + 27), c=grid, w=2)
        txt(x, len(signals) * h + 59, t, 33, gray)
    txt(105, len(signals) * h + 59, "t / ns", 34, gray)
    for j, (lab, key) in enumerate(signals):
        mid = 13 + j * h + h // 2
        delta = int(h * 0.27)
        bus = key in ("ys", "off", "yr", "r", "s")
        c = teal if key.startswith("lamp") or key in ("s", "jd", "jt", "off") else blue
        txt(200, mid, lab, 35, navy, True, "rm")
        start_t = max(1, a) if key not in ("cp", "rn", "pn", "j", "k", "dir") else a
        if start_t > a:
            line((X(a), mid), (X(start_t), mid), c=gray, w=4)
        last = start_t
        for t in range(start_t + 1, b + 1):
            next_val = v(key, t)
            val = v(key, last)
            if t < b and val == next_val:
                continue
            left, r = X(last), X(t)
            if bus:
                top, bot = mid - delta, mid + delta
                pts = [
                    (left, mid),
                    (left + 9, top),
                    (r - 9, top),
                    (r, mid),
                    (r - 9, bot),
                    (left + 9, bot),
                    (left, mid),
                ]
                d.polygon(pts, fill="#EDF6F6" if c == teal else "#F0F5FA")
                line(*pts, c=c, w=3)
                text = (
                    f"{val:03b}"
                    if key in ("r", "s")
                    else f"{val:02X}"
                    if key != "off"
                    else str(val)
                )
                if r - left > 50:
                    txt(
                        (left + r) // 2,
                        mid,
                        text,
                        min(35, int((r - left) / len(text) * 1.22)),
                        c,
                        True,
                    )
            else:
                y = mid + delta * (1 - 2 * val)
                if key.startswith("lamp") and not val:
                    d.rectangle((left, mid - delta, r, mid + delta), fill="#FCE4BD")
                line((left, y), (r, y), (r, mid + delta * (1 - 2 * next_val)), c=c, w=5)
            last = t
    im.save(name + ".png")


wave("div", [("CP", "cp"), ("Q (7474)", "bit0"), ("Q (7476)", "jd")], 0, 120, 10, 100)
wave(
    "right",
    [("CP", "cp"), ("Q2", "bit2"), ("Q1", "bit1"), ("Q0", "bit0")]
    + [("灯 " + str(i + 1), "lamp" + str(i)) for i in range(8)],
    0,
    180,
    10,
    77,
)
wave(
    "dir",
    [
        ("CP", "cp"),
        ("DIR", "dir"),
        ("Q2 Q1 Q0", "s"),
        ("Y7…Y0", "ys"),
        ("暗灯编号", "off"),
    ],
    120,
    340,
    20,
    100,
)
wave(
    "jk",
    [("CP", "cp"), ("PRN", "pn"), ("CLRN", "rn"), ("J", "j"), ("K", "k"), ("Q", "jt")],
    0,
    120,
    10,
    90,
)

start(382)
for x, n in [(250, "7476"), (1180, "7474")]:
    box(x, 68, x + 395, 311)
    txt(x + 198, 110, n, 39, navy, True)
    txt(x + 344, 170, "Q", 34)
    txt(x + 67, 268, "CLK", 32)
    arrow(x - 108, 267, x - 16, 267)
    txt(x - 161, 267, "CP", 37, teal, True)
    line((x, 248), (x + 25, 267), (x, 286))
    arrow(x + 395, 170, x + 540, 170)
    txt(x + 610, 169, "Q", 38, blue, True)
    if x == 250:
        d.ellipse([x - 20, 257, x, 277], outline=navy, width=4)
        for y, lab in [(155, "J"), (211, "K")]:
            txt(x + 42, y, lab, 35)
            arrow(x - 110, y, x, y)
            txt(x - 142, y, "1", 36, teal, True)
    else:
        line((x - 16, 267), (x, 267))
        txt(x + 41, 165, "D", 35)
        txt(x + 337, 252, "QN", 34)
        line((x + 395, 252), (x + 697, 252), (x + 697, 20), (x - 61, 20), (x - 61, 165))
        arrow(x - 61, 165, x, 165)
    txt(x + 180, 349, "PRN = CLRN = 1", 32, gray)
im.save("divide.png")
start(710)
for j in range(3):
    y = 119 + j * 221
    box(990, y - 83, 1280, y + 83)
    txt(1135, y - 42, ["U1 · 1", "U1 · 2", "U2 · 1"][j], 33, navy, True)
    txt(1030, y, "D")
    txt(1235, y, "Q")
    txt(1126, y + 51, "CLK = CP", 29, gray)
    arrow(1280, y, 1550, y)
    txt(1416, y - 33, "Q" + str(j), 33, blue, True)
    arrow(803, y, 990, y)
    txt(892, y - 32, "D" + str(j), 32)
    if j == 0:
        box(626, y - 48, 803, y + 48, "NOT")
        arrow(522, y, 626, y)
        txt(470, y, "Q0", 38, teal, True)
    else:
        box(626, y - 61, 803, y + 61, "XOR")
        arrow(475, y - 32, 626, y - 32)
        txt(421, y - 32, "Q" + str(j), 34, teal, True)
        arrow(362, y + 32, 626, y + 32)
        txt(489, y + 69, "T" + str(j), 31, blue, True)
        if j == 1:
            box(146, y - 29, 362, y + 93, "XOR")
        else:
            box(146, y - 29, 362, y + 93, "AND")
        for k, t in enumerate(["Q0", "DIR"] if j == 1 else ["T1", "X1"]):
            txt(51, y + 2 + k * 60, t, 32, teal, True)
            arrow(92, y + 2 + k * 60, 146, y + 2 + k * 60)
box(1550, 34, 1760, 643)
for j, ch in enumerate("ABC"):
    txt(1595, 119 + j * 221, ch, 37)
txt(1655, 237, "74138", 39, navy, True)
txt(1655, 446, "使能", 34, gray)
arrow(1760, 340, 1906, 340)
txt(1835, 294, "Y0N", 33)
txt(1835, 388, "Y7N", 33)
box(146, 58, 288, 180, "XOR", 33)
for yy, t in [(89, "Q1"), (149, "DIR")]:
    txt(51, yy, t, 32, teal, True)
    arrow(92, yy, 146, yy)
arrow(288, 119, 352, 119)
txt(387, 119, "X1", 32, blue, True)
im.save("control.png")
