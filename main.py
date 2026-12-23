#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

A tiny pure-stdlib raster painter: it draws one square, warm, deadpan
scene -- a haloed orange tabby sitting primly beside a toppled mug,
with a trail of coffee paw prints leading straight to its stained paw
-- and writes it as a 1024x1024 PNG.  No third-party libraries: the
PNG encoder is hand-written with zlib + struct.
"""

import math
import os
import struct
import zlib

W = H = 1024


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def blend(self, x, y, color, alpha=1.0):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            if alpha >= 1.0:
                self.px[i:i + 3] = bytes(color)
            elif alpha > 0.0:
                a = alpha
                self.px[i] = int(self.px[i] * (1 - a) + color[0] * a)
                self.px[i + 1] = int(self.px[i + 1] * (1 - a) + color[1] * a)
                self.px[i + 2] = int(self.px[i + 2] * (1 - a) + color[2] * a)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(max(0, int(y0)), min(self.h, int(y1))):
            for x in range(max(0, int(x0)), min(self.w, int(x1))):
                self.blend(x, y, color, alpha)

    def vgrad(self, y0, y1, top, bottom):
        for y in range(max(0, y0), min(self.h, y1)):
            t = (y - y0) / max(1, (y1 - y0))
            c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            row = bytes(c) * self.w
            self.px[y * self.w * 3:(y + 1) * self.w * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
        cosr, sinr = math.cos(rot), math.sin(rot)
        ext = int(math.hypot(rx, ry)) + 2
        for y in range(max(0, int(cy - ext)), min(self.h, int(cy + ext))):
            for x in range(max(0, int(cx - ext)), min(self.w, int(cx + ext))):
                dx, dy = x - cx, y - cy
                u = (dx * cosr + dy * sinr) / rx
                v = (-dx * sinr + dy * cosr) / ry
                d = u * u + v * v
                if d <= 1.0:
                    edge = min(1.0, (1.0 - math.sqrt(d)) * min(rx, ry) / 1.5)
                    self.blend(x, y, color, alpha * edge)

    def ring(self, cx, cy, rx, ry, thick, color, alpha=1.0,
             a0=0.0, a1=math.tau):
        ext = int(max(rx, ry) + thick) + 2
        for y in range(max(0, int(cy - ext)), min(self.h, int(cy + ext))):
            for x in range(max(0, int(cx - ext)), min(self.w, int(cx + ext))):
                dx, dy = (x - cx) / rx, (y - cy) / ry
                d = math.hypot(dx, dy)
                if d == 0:
                    continue
                ang = math.atan2(dy, dx) % math.tau
                lo, hi = a0 % math.tau, a1 % math.tau
                if a1 - a0 >= math.tau:
                    inside = True
                elif lo <= hi:
                    inside = lo <= ang <= hi
                else:
                    inside = ang >= lo or ang <= hi
                dist = abs(d - 1.0) * min(rx, ry)
                if inside and dist < thick / 2:
                    edge = min(1.0, (thick / 2 - dist) / 1.5)
                    self.blend(x, y, color, alpha * edge)

    def polygon(self, pts, color, alpha=1.0):
        ys = [p[1] for p in pts]
        for y in range(max(0, int(min(ys))), min(self.h, int(max(ys)) + 1)):
            nodes = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                for x in range(max(0, int(nodes[i])),
                               min(self.w, int(nodes[i + 1]) + 1)):
                    self.blend(x, y, color, alpha)

    def line(self, x0, y0, x1, y1, thick, color, alpha=1.0):
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0)))
        for s in range(steps + 1):
            t = s / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                         thick / 2, thick / 2, color, alpha)

    def curve(self, pts, thick, color, alpha=1.0):
        """Quadratic-bezier-ish smooth path through control points."""
        if len(pts) == 3:
            (x0, y0), (cx, cy), (x1, y1) = pts
            prev = None
            for s in range(61):
                t = s / 60
                x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1
                y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
                if prev:
                    self.line(prev[0], prev[1], x, y, thick, color, alpha)
                prev = (x, y)
        else:
            for a, b in zip(pts, pts[1:]):
                self.line(a[0], a[1], b[0], b[1], thick, color, alpha)

    def rrect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        self.rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.rect(x0, y0 + r, x1, y1 - r, color, alpha)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.ellipse(cx, cy, r, r, color, alpha)


# ------------------------------------------------------------------- font
FONT = {
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "'": ["00100", "00100", "01000", "00000", "00000", "00000", "00000"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000"] * 7,
}


def draw_text(cv, text, cx, cy, scale, color):
    width = len(text) * 6 * scale - scale
    x = cx - width / 2
    y = cy - 3.5 * scale
    for ch in text:
        glyph = FONT.get(ch, FONT[" "])
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    cv.rrect(x + gx * scale, y + gy * scale,
                             x + (gx + 1) * scale, y + (gy + 1) * scale,
                             scale * 0.32, color)
        x += 6 * scale


# ---------------------------------------------------------------- palette
CREAM = (252, 240, 216)
WALL_TOP = (250, 226, 190)
WALL_BOT = (243, 205, 158)
TABLE_TOP = (196, 138, 92)
TABLE_BOT = (158, 102, 62)
WOOD_DARK = (128, 78, 44)
INK = (62, 42, 34)
CAT = (244, 164, 84)
CAT_DARK = (214, 120, 52)
CAT_LIGHT = (253, 214, 160)
CAT_CREAM = (255, 240, 218)
PINK = (246, 150, 150)
COFFEE = (92, 52, 30)
COFFEE_LT = (140, 88, 50)
MUG = (84, 150, 168)
MUG_DARK = (56, 112, 130)
MUG_LT = (140, 196, 208)
GOLD = (252, 204, 72)
WHITE = (255, 253, 248)


def paw_print(cv, cx, cy, s, rot, alpha):
    """One incriminating coffee paw print."""
    cosr, sinr = math.cos(rot), math.sin(rot)

    def place(dx, dy, rx, ry):
        x = cx + dx * cosr - dy * sinr
        y = cy + dx * sinr + dy * cosr
        cv.ellipse(x, y, rx, ry, COFFEE, alpha, rot)

    place(0, 6 * s, 15 * s, 12 * s)                       # main pad
    for dx, dy in ((-17, -8), (-6, -15), (6, -15), (17, -8)):
        place(dx * s, dy * s, 6.5 * s, 8.5 * s)           # toes


def draw_scene(cv):
    # ---------------------------------------------------------- room
    cv.vgrad(0, 700, WALL_TOP, WALL_BOT)
    cv.vgrad(700, H, TABLE_TOP, TABLE_BOT)
    cv.rect(0, 694, W, 706, WOOD_DARK, 0.55)
    for i, y in enumerate(range(742, 1024, 64)):          # table planks
        cv.rect(0, y, W, y + 3, WOOD_DARK, 0.28)
    for x in (180, 520, 860):                             # plank seams
        cv.rect(x, 706, x + 3, H, WOOD_DARK, 0.18)

    # window with morning light, top-left
    cv.rrect(56, 56, 356, 392, 18, (255, 248, 226))
    cv.rrect(74, 74, 338, 374, 12, (196, 226, 232))
    cv.ellipse(150, 150, 46, 46, (255, 214, 110))         # sun
    cv.ellipse(150, 150, 62, 62, (255, 214, 110), 0.25)
    for cx, cy, rx in ((250, 140, 58), (292, 158, 44), (140, 300, 66)):
        cv.ellipse(cx, cy, rx, 24, WHITE, 0.85)           # clouds / hills
    cv.rect(74, 322, 338, 374, (150, 196, 140), 0.9)      # hill, clipped
    cv.ellipse(150, 326, 90, 26, (150, 196, 140), 0.9)
    cv.ellipse(286, 330, 70, 20, (132, 182, 124), 0.9)
    cv.rect(198, 74, 214, 374, (255, 248, 226))
    cv.rect(74, 216, 338, 232, (255, 248, 226))
    # light shaft across the table
    cv.polygon([(90, 392), (340, 392), (620, 1024), (240, 1024)],
               (255, 236, 190), 0.16)

    # framed picture, top-right: a very serious fish
    cv.rrect(806, 56, 976, 196, 10, WOOD_DARK)
    cv.rrect(820, 70, 962, 182, 6, (232, 242, 240))
    cv.ellipse(884, 126, 46, 26, MUG)
    cv.polygon([(924, 126), (952, 102), (952, 150)], MUG_DARK)
    cv.ellipse(862, 118, 6, 6, WHITE)
    cv.ellipse(862, 118, 3, 3, INK)

    # ------------------------------------------------- coffee spill
    cv.ellipse(330, 884, 300, 74, (70, 38, 20), 0.35)     # soft shadow
    spill = [(268, 874, 208, 56), (164, 896, 108, 38), (392, 902, 104, 36),
             (268, 922, 150, 32), (96, 856, 54, 22), (452, 862, 58, 22)]
    for cx, cy, rx, ry in spill:
        cv.ellipse(cx, cy, rx, ry, COFFEE)
    for cx, cy, rx, ry in spill[:3]:                      # glossy sheen
        cv.ellipse(cx - rx * 0.25, cy - ry * 0.3, rx * 0.55, ry * 0.42,
                   COFFEE_LT, 0.55)
    for cx, cy, r in ((96, 812, 13), (150, 782, 9), (566, 806, 11),
                      (610, 852, 8), (250, 800, 8), (430, 792, 10)):
        cv.ellipse(cx, cy, r, r * 0.62, COFFEE, 0.9)      # splashes
    cv.ellipse(300, 862, 90, 16, (255, 230, 200), 0.20)   # reflection

    # ------------------------------------------- the toppled mug
    # lying on its side, mouth facing the viewer-left, handle up
    cv.ellipse(262, 846, 158, 38, (70, 38, 20), 0.30)
    # body: a short, wide cylinder lying on its side
    cv.polygon([(164, 702), (362, 726), (362, 842), (164, 852)], MUG)
    cv.polygon([(164, 702), (362, 726), (362, 764), (164, 748)], MUG_LT, 0.8)
    cv.polygon([(164, 814), (362, 808), (362, 842), (164, 852)], MUG_DARK, 0.75)
    # handle sticking up in the air, unmistakably a mug
    cv.ring(302, 692, 50, 44, 27, MUG_DARK)
    cv.ring(302, 692, 50, 44, 16, MUG)
    cv.ring(302, 688, 50, 44, 6, MUG_LT, 0.8)
    # stripes on the mug
    for t in (0.30, 0.52, 0.74):
        x = 164 + 198 * t
        cv.polygon([(x, 702 + 24 * t), (x + 19, 704 + 24 * t),
                    (x + 19, 846 - 8 * t), (x, 850 - 8 * t)], WHITE, 0.75)
    # a little heart on the mug, now sadly sideways
    hx, hy = 262, 788
    cv.ellipse(hx - 13, hy - 8, 14, 14, (232, 96, 110))
    cv.ellipse(hx + 13, hy - 8, 14, 14, (232, 96, 110))
    cv.polygon([(hx - 25, hy - 2), (hx + 25, hy - 2), (hx, hy + 30)],
               (232, 96, 110))
    # open mouth of the mug with coffee still inside the rim
    cv.ellipse(164, 777, 42, 76, MUG_DARK)
    cv.ellipse(164, 777, 33, 64, COFFEE)
    cv.ellipse(155, 748, 13, 24, COFFEE_LT, 0.8)
    cv.ring(164, 777, 42, 76, 7, MUG_LT)
    # base of the mug
    cv.ellipse(362, 784, 20, 58, MUG_DARK)
    cv.ellipse(362, 784, 12, 44, MUG_LT, 0.7)
    # last drip escaping the rim
    cv.curve([(128, 838), (112, 866), (104, 884)], 9, COFFEE)
    cv.ellipse(104, 890, 10, 8, COFFEE)
    # rocking motion arcs -- it *just* happened
    for r in (86, 116):
        cv.ring(300, 800, r, r * 0.72, 7, INK, 0.35,
                math.radians(205), math.radians(300))

    # --------------------------------------------------------- cat
    # tail first: curled primly at the side, tip dipped in coffee
    cv.curve([(848, 816), (946, 896), (884, 962)], 58, CAT_DARK)
    cv.curve([(848, 816), (946, 896), (884, 962)], 46, CAT)
    for sx, sy in ((916, 878), (920, 922)):               # tail stripes
        cv.line(sx - 20, sy, sx + 22, sy + 12, 13, CAT_DARK, 0.8)
    cv.ellipse(878, 960, 32, 23, COFFEE, 0.85)            # coffee-dipped tip

    # body: a neat seated pear
    cv.ellipse(690, 952, 240, 46, (70, 38, 20), 0.30)     # shadow
    cv.ellipse(690, 742, 196, 228, CAT)
    cv.ellipse(690, 760, 150, 196, CAT_LIGHT, 0.55)
    cv.ellipse(690, 806, 104, 140, CAT_CREAM)             # belly
    # haunches
    cv.ellipse(528, 866, 86, 104, CAT)
    cv.ellipse(852, 866, 86, 104, CAT)
    cv.ellipse(528, 884, 58, 76, CAT_LIGHT, 0.6)
    cv.ellipse(852, 884, 58, 76, CAT_LIGHT, 0.6)
    # body stripes
    for sx, sy, rot in ((540, 640, 0.5), (528, 716, 0.35), (846, 640, -0.5),
                         (858, 716, -0.35)):
        cv.ellipse(sx, sy, 44, 13, CAT_DARK, 0.75, rot)

    # front legs, perfectly parallel, very innocent
    for lx in (608, 712):
        cv.rrect(lx, 752, lx + 80, 946, 38, CAT)
        cv.rrect(lx + 12, 764, lx + 52, 936, 20, CAT_LIGHT, 0.38)
        cv.ellipse(lx + 40, 946, 48, 26, CAT_CREAM)       # paw
        for toe in (-19, 0, 19):
            cv.line(lx + 40 + toe, 932, lx + 40 + toe, 952, 4, CAT_DARK, 0.6)
    # ...except the left paw is dipped in coffee to the ankle
    cv.ellipse(648, 948, 50, 27, COFFEE, 0.92)
    cv.ellipse(638, 937, 24, 12, COFFEE_LT, 0.8)
    cv.curve([(632, 924), (626, 900), (630, 882)], 11, COFFEE, 0.85)

    # head
    cv.ellipse(690, 452, 196, 168, CAT)
    cv.ellipse(690, 486, 160, 128, CAT_LIGHT, 0.5)
    # ears
    for ex, flip in ((548, 1), (832, -1)):
        cv.polygon([(ex, 392), (ex + 26 * flip, 238), (ex + 128 * flip, 330)],
                   CAT)
        cv.polygon([(ex + 30 * flip, 368), (ex + 42 * flip, 282),
                    (ex + 96 * flip, 332)], PINK)
        cv.polygon([(ex, 392), (ex + 26 * flip, 238), (ex + 52 * flip, 320)],
                   CAT_DARK, 0.55)
    # forehead stripes
    for sx, tilt in ((640, -14), (690, 0), (740, 14)):
        cv.line(sx, 306, sx + tilt, 356, 15, CAT_DARK, 0.8)
    for sx, sy, rot in ((522, 452, 0.25), (858, 452, -0.25)):
        cv.ellipse(sx, sy, 40, 12, CAT_DARK, 0.7, rot)    # cheek stripes

    # muzzle
    cv.ellipse(690, 540, 104, 72, CAT_CREAM)
    cv.ellipse(632, 566, 30, 17, PINK, 0.45)              # blush
    cv.ellipse(748, 566, 30, 17, PINK, 0.45)
    # nose + a tiny, flat, unbothered mouth
    cv.polygon([(672, 516), (708, 516), (690, 538)], (226, 110, 120))
    cv.line(690, 538, 690, 552, 5, INK)
    cv.curve([(690, 552), (668, 566), (648, 556)], 6, INK)
    cv.curve([(690, 552), (712, 566), (732, 556)], 6, INK)

    # wide innocent eyes, pupils slid hard away from the crime scene
    for ex in (606, 774):
        cv.ellipse(ex, 452, 47, 54, WHITE)
        cv.ring(ex, 452, 47, 54, 5, INK, 0.75)
        cv.ellipse(ex + 20, 436, 21, 25, (96, 158, 110))  # iris, looking up-right
        cv.ellipse(ex + 22, 436, 10, 15, INK)             # pupil
        cv.ellipse(ex + 15, 426, 6, 6, WHITE)             # sparkle
        cv.ellipse(ex + 28, 446, 3.5, 3.5, WHITE, 0.9)
    # raised brows: who, me?
    cv.curve([(562, 382), (606, 362), (650, 380)], 9, CAT_DARK)
    cv.curve([(730, 380), (774, 362), (818, 382)], 9, CAT_DARK)
    # whiskers
    for wy, tilt in ((520, -16), (544, 0), (568, 16)):
        cv.line(600, wy, 478, wy + tilt, 4, WHITE, 0.9)
        cv.line(780, wy, 902, wy + tilt, 4, WHITE, 0.9)
    # one coffee freckle on the cheek. Evidence.
    cv.ellipse(792, 524, 9, 7, COFFEE, 0.9)
    cv.ellipse(812, 544, 5, 4, COFFEE, 0.8)

    # halo, hovering a little too proudly
    cv.ring(690, 252, 96, 27, 17, GOLD, 0.35)
    cv.ring(690, 248, 96, 27, 13, GOLD)
    cv.ring(690, 244, 96, 27, 5, (255, 236, 160))

    # ------------------------- paw-print trail: spill -> guilty paw
    trail = [(470, 930, 0.95, -0.6, 0.95), (528, 958, 0.9, -1.0, 0.9),
             (582, 936, 0.85, -0.5, 0.88), (620, 964, 0.78, -0.9, 0.85)]
    for cx, cy, s, rot, a in trail:
        paw_print(cv, cx, cy, s, rot, a)

    # ------------------------------------------------ speech bubble
    cv.polygon([(640, 226), (606, 322), (712, 240)], WHITE)
    cv.rrect(388, 52, 752, 238, 48, WHITE)
    for (x0, y0, x1, y1) in ((388, 52, 752, 63), (388, 227, 752, 238)):
        cv.rect(x0 + 38, y0, x1 - 38, y1, INK)
    cv.rect(388, 92, 399, 198, INK)
    cv.rect(741, 92, 752, 198, INK)
    draw_text(cv, "WASN'T", 570, 112, 9, INK)
    draw_text(cv, "ME.", 570, 186, 9, (206, 70, 70))

    # soft vignette to warm the corners
    for i in range(46):
        a = 0.012 * (46 - i) / 46
        cv.rect(i, i, W - i, i + 1, (90, 50, 30), a * 4)
        cv.rect(i, H - i - 1, W - i, H - i, (90, 50, 30), a * 4)
        cv.rect(i, i, i + 1, H - i, (90, 50, 30), a * 4)
        cv.rect(W - i - 1, i, W - i, H - i, (90, 50, 30), a * 4)


# ------------------------------------------------------------------- PNG
def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)
        raw += cv.px[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        out_dir = "."
    cv = Canvas(W, H)
    draw_scene(cv)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(cv, path)
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass
    print(f"wrote {path} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
