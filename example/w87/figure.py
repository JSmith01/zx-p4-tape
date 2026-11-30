"""The demo's pictures: a backdrop screen and the frames of a dancing figure.

The figure is drawn from a pose (sway, bob, arm swing) as shapes in full
colour, then every 8x8 cell is given the two Spectrum colours that fit it
best. The background is black, so most cells need only one colour besides
it and nothing bleeds.

    frames(n)    n frames of one two-beat dance cycle, each FIG_W x FIG_H
                 cells as (bitmap rows, attributes)
    backdrop()   the 6,912-byte screen around the figure
    png(path, screen, scale)   a picture of a screen, for looking at
"""

import math
import struct
import zlib

FIG_W, FIG_H = 8, 12                    # cells
FIG_COL, FIG_ROW = 12, 10               # its top left cell on the screen
W, H = FIG_W * 8, FIG_H * 8

# Spectrum colours, as (bright << 3) | colour
BLACK, BLUE, RED, MAGENTA, GREEN, CYAN, YELLOW, WHITE = range(8)
BR = 8


def rgb(c):
    v = 255 if c & BR else 215
    c &= 7
    return (v if c & 2 else 0, v if c & 4 else 0, v if c & 1 else 0)


PALETTE = [rgb(c) for c in range(16)]


class Canvas:
    def __init__(self, w, h, fill=BLACK):
        self.w, self.h = w, h
        self.px = [[fill] * w for _ in range(h)]

    def plot(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = c

    def fill(self, inside, box, c):
        x0, y0, x1, y1 = box
        for y in range(max(0, int(y0) - 1), min(self.h, int(y1) + 2)):
            for x in range(max(0, int(x0) - 1), min(self.w, int(x1) + 2)):
                if inside(x + 0.5, y + 0.5):
                    self.px[y][x] = c

    def ellipse(self, cx, cy, rx, ry, c):
        self.fill(lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1,
                  (cx - rx, cy - ry, cx + rx, cy + ry), c)

    def poly(self, pts, c):
        def inside(x, y):
            n, odd = len(pts), False
            for i in range(n):
                (ax, ay), (bx, by) = pts[i], pts[(i + 1) % n]
                if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                    odd = not odd
            return odd
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.fill(inside, (min(xs), min(ys), max(xs), max(ys)), c)

    def limb(self, a, b, r, c):
        """A capsule of radius r from a to b."""
        (ax, ay), (bx, by) = a, b
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy or 1

        def inside(x, y):
            t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / ll))
            return (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2 <= r * r
        self.fill(inside, (min(ax, bx) - r, min(ay, by) - r, max(ax, bx) + r, max(ay, by) + r), c)

    def line(self, a, b, c):
        (ax, ay), (bx, by) = a, b
        n = int(max(abs(bx - ax), abs(by - ay))) + 1
        for i in range(n + 1):
            t = i / n
            self.plot(int(ax + (bx - ax) * t), int(ay + (by - ay) * t), c)


# ---------------------------------------------------------------- the figure

HAIR, SKIN, COAT, SHIRT, JEANS, INK = RED, WHITE, YELLOW, BLACK, BLUE, BLACK


def pose(phase):
    """Pose for phase 0..1 of a two-beat cycle: the body sways left on the
    first beat and right on the second, dipping on each, and the forearms
    swing across the chest the other way."""
    a = 2 * math.pi * phase
    return dict(sway=3.5 * math.sin(a),
                dip=1.6 * (1 - math.cos(2 * a)) / 2,
                swing=-10 * math.sin(a),
                lift=2.0 * math.cos(a),
                tilt=0.8 * math.sin(a),
                mouth=(1 - math.cos(2 * a)) / 2 > 0.5)


def draw_figure(p):
    cv = Canvas(W, H)
    sx, dip = p['sway'], p['dip']
    cx = 32 + sx
    top = 3 + dip
    hip_y = 62 + dip * 0.5

    # legs under the coat
    for side in (-1, 1):
        knee = (cx + side * 6 - sx * 0.6, 96)
        cv.limb((cx + side * 5, hip_y + 6), knee, 5, JEANS)
    cv.poly([(cx - 10, hip_y), (cx + 10, hip_y), (cx + 9, hip_y + 12), (cx - 9, hip_y + 12)], JEANS)
    cv.poly([(cx - 1, hip_y + 13), (cx + 1, hip_y + 13), (cx + 1.5, 96), (cx - 1.5, 96)], BLACK)

    # the coat: back, then the two front panels that leave the middle open
    sh_y = top + 29
    hem = 89 + dip * 0.3
    flare = -2.5 * math.sin(2 * math.pi * 0.0) + sx * -0.8
    left = [(cx - 4, sh_y - 3), (cx - 13, sh_y), (cx - 15, sh_y + 6), (cx - 14, hip_y),
            (cx - 17 + flare, hem), (cx - 6 + flare, hem + 1), (cx - 4, hip_y + 2), (cx - 5, sh_y + 10)]
    right = [(cx + 4, sh_y - 3), (cx + 13, sh_y), (cx + 15, sh_y + 6), (cx + 14, hip_y),
             (cx + 17 + flare, hem), (cx + 6 + flare, hem + 1), (cx + 4, hip_y + 2), (cx + 5, sh_y + 10)]
    cv.poly([(cx - 5, sh_y - 3), (cx + 5, sh_y - 3), (cx + 7, hip_y + 2), (cx - 7, hip_y + 2)], SHIRT)
    for panel in (left, right):
        cv.poly([(x, y) for x, y in panel], COAT)
        n = len(panel)
        for i in range(n):
            cv.line(panel[i], panel[(i + 1) % n], INK)
    # lapels and the belt
    cv.line((cx - 4, sh_y - 2), (cx - 9, sh_y + 9), INK)
    cv.line((cx + 4, sh_y - 2), (cx + 9, sh_y + 9), INK)
    cv.line((cx - 14, hip_y - 4), (cx - 5, hip_y - 4), INK)
    cv.line((cx + 5, hip_y - 4), (cx + 14, hip_y - 4), INK)
    cv.line((cx - 14, hip_y - 2), (cx - 5, hip_y - 2), INK)
    cv.line((cx + 5, hip_y - 2), (cx + 14, hip_y - 2), INK)
    cv.line((cx - 11, hip_y + 6), (cx - 13 + flare * 0.5, hem - 2), INK)
    cv.line((cx + 11, hip_y + 6), (cx + 13 + flare * 0.5, hem - 2), INK)

    # arms: upper arm down to the elbow, forearm up and across
    sw, lift = p['swing'], p['lift']
    for side in (-1, 1):
        sh = (cx + side * 12, sh_y + 3)
        el = (cx + side * 14 + sw * 0.25, sh_y + 20)
        hand = (cx + side * 5 + sw, sh_y + 13 - side * lift)
        for r, c in ((4.6, INK), (3.4, COAT)):
            cv.limb(sh, el, r, c)
        for r, c in ((4.2, INK), (3.0, COAT)):
            cv.limb(el, hand, r, c)
        cv.ellipse(hand[0], hand[1], 3.2, 3.0, INK)
        cv.ellipse(hand[0], hand[1], 2.3, 2.2, SKIN)

    # head
    hx = cx + p['tilt']
    cv.poly([(hx - 3, top + 22), (hx + 3, top + 22), (hx + 3, sh_y - 2), (hx - 3, sh_y - 2)], SKIN)
    cv.ellipse(hx, sh_y - 3, 6.5, 2.6, SHIRT)                       # the roll neck
    cv.ellipse(hx - 7, top + 15, 1.8, 2.6, SKIN)                     # ears
    cv.ellipse(hx + 7, top + 15, 1.8, 2.6, SKIN)
    cv.ellipse(hx, top + 14, 6.0, 7.0, SKIN)
    cv.ellipse(hx, top + 17, 5.0, 6.0, SKIN)
    # the hair: high at the front, swept up and over from the forehead
    cv.poly([(hx - 7.0, top + 12.5), (hx - 7.8, top + 6.5), (hx - 6.6, top + 3.0), (hx - 3.5, top + 1.0),
             (hx + 0.5, top + 0.0), (hx + 4.5, top - 0.2), (hx + 7.4, top + 1.6), (hx + 8.2, top + 5.0),
             (hx + 7.2, top + 12.5), (hx + 5.6, top + 12.5), (hx + 5.4, top + 8.6), (hx + 2.5, top + 8.0),
             (hx - 1.0, top + 8.6), (hx - 4.0, top + 8.2), (hx - 5.6, top + 9.0), (hx - 5.6, top + 12.5)], HAIR)
    for i, (x0, x1) in enumerate(((-5.5, 1.5), (-2.5, 5.5))):     # strands swept to the right
        y0 = top + 5.0 - i * 1.6
        cv.line((hx + x0, y0 + 1.5), (hx + (x0 + x1) / 2, y0 - 0.6), INK)
        cv.line((hx + (x0 + x1) / 2 + 1, y0 - 0.6), (hx + x1, y0 + 0.6), INK)
    # face
    ey = top + 13
    for ex in (hx - 3, hx + 2):
        cv.plot(int(ex), int(ey), INK)
        cv.plot(int(ex) + 1, int(ey), INK)
        cv.line((ex - 0.5, ey - 2), (ex + 1.5, ey - 2), HAIR)
    cv.plot(int(hx), int(ey + 3), INK)
    my = int(top + 19)
    if p['mouth']:
        cv.ellipse(hx + 0.5, my + 0.5, 1.6, 1.2, INK)
    else:
        cv.line((hx - 1.5, my), (hx + 2, my), INK)
    return cv


# ---------------------------------------------------------------- to cells

def _dist(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def cell_attr(counts):
    """The (ink, paper, bright) that fit a cell's colour counts best."""
    best = None
    for bright in (0, 1):
        for ink in range(8):
            for paper in range(ink + 1):
                ci, cp = PALETTE[ink | bright * BR], PALETTE[paper | bright * BR]
                err = sum(n * min(_dist(PALETTE[c], ci), _dist(PALETTE[c], cp))
                          for c, n in counts.items())
                # prefer black paper, and no bright on black
                key = (err, paper != 0, bright)
                if best is None or key < best[0]:
                    best = (key, ink, paper, bright)
    return best[1:]


def to_cells(cv, cols, rows):
    """A canvas as Spectrum cells: (bitmap rows top to bottom, each `cols`
    bytes; attributes row by row)."""
    bitmap = [bytearray(cols) for _ in range(rows * 8)]
    attrs = bytearray(cols * rows)
    for r in range(rows):
        for c in range(cols):
            cell = [cv.px[r * 8 + y][c * 8 + x] for y in range(8) for x in range(8)]
            counts = {}
            for v in cell:
                counts[v] = counts.get(v, 0) + 1
            ink, paper, bright = cell_attr(counts)
            ci, cp = PALETTE[ink | bright * BR], PALETTE[paper | bright * BR]
            for y in range(8):
                byte = 0
                for x in range(8):
                    pc = PALETTE[cv.px[r * 8 + y][c * 8 + x]]
                    if ink != paper and _dist(pc, ci) < _dist(pc, cp):
                        byte |= 0x80 >> x
                bitmap[r * 8 + y][c] = byte
            attrs[r * cols + c] = bright << 6 | paper << 3 | ink
    return bitmap, attrs


def frames(n):
    return [to_cells(draw_figure(pose(i / n)), FIG_W, FIG_H) for i in range(n)]


# ---------------------------------------------------------------- the screen

def screen_addr(row, line, col):
    """Bitmap offset of pixel line `line` (0-7) of cell row `row`, column `col`."""
    return (row & 0x18) << 8 | line << 8 | (row & 7) << 5 | col


def backdrop():
    """A night stage: stars, two spotlight beams onto the figure's place, a
    chequered floor, the figure's place left black."""
    cv = Canvas(256, 192)
    stars = [(17, 9), (43, 30), (70, 14), (98, 41), (140, 6), (171, 27), (205, 12), (236, 36),
             (25, 58), (229, 66), (60, 76), (196, 84), (120, 22), (152, 50), (88, 3), (248, 5)]
    for x, y in stars:
        cv.plot(x, y, WHITE | BR)
    # beams from the top corners, in dots
    for (x0, c) in ((0, CYAN | BR), (255, MAGENTA | BR)):
        x1a, x1b = (FIG_COL * 8 + 4, FIG_COL * 8 + 30) if x0 == 0 else \
            (FIG_COL * 8 + 34, FIG_COL * 8 + 60)
        y1 = FIG_ROW * 8
        for y in range(0, y1):
            t = y / y1
            xa = x0 + (x1a - x0) * t - 6 * (1 - t) * (1 if x0 == 0 else -1)
            xb = x0 + (x1b - x0) * t + 6 * (1 - t) * (1 if x0 == 0 else -1)
            for x in range(int(min(xa, xb)), int(max(xa, xb)) + 1):
                if (x + y) % 2 == 0 and (y % 4 != 3):
                    cv.plot(x, y, c)
    # the floor
    for y in range(176, 192):
        for x in range(256):
            band = (x // 16 + y // 8) % 2
            cv.plot(x, y, (BLUE | BR) if band else (MAGENTA))
    for y in range(172, 176):
        for x in range(0, 256, 2):
            cv.plot(x + (y & 1), y, BLUE | BR)
    bitmap, attrs = to_cells(cv, 32, 24)
    for r in range(FIG_ROW, FIG_ROW + FIG_H):
        for c in range(FIG_COL, FIG_COL + FIG_W):
            attrs[r * 32 + c] = 0
            for y in range(8):
                bitmap[r * 8 + y][c] = 0
    scr = bytearray(6912)
    for r in range(24):
        for y in range(8):
            for c in range(32):
                scr[screen_addr(r, y, c)] = bitmap[r * 8 + y][c]
    scr[6144:] = attrs
    return bytes(scr)


def place(scr, frame):
    """The screen with a frame of the figure in its place."""
    scr = bytearray(scr)
    bitmap, attrs = frame
    for r in range(FIG_H):
        for y in range(8):
            for c in range(FIG_W):
                scr[screen_addr(FIG_ROW + r, y, FIG_COL + c)] = bitmap[r * 8 + y][c]
        for c in range(FIG_W):
            scr[6144 + (FIG_ROW + r) * 32 + FIG_COL + c] = attrs[r * FIG_W + c]
    return bytes(scr)


# ---------------------------------------------------------------- pictures

def png(path, screens, scale=2, across=4):
    """Screens (6,912 bytes each) side by side as a PNG."""
    n = len(screens)
    cols = min(across, n)
    rows = (n + cols - 1) // cols
    w, h = 256 * cols, 192 * rows
    img = [bytearray(w * 3) for _ in range(h)]
    for i, scr in enumerate(screens):
        ox, oy = (i % cols) * 256, (i // cols) * 192
        for y in range(192):
            row, line = y // 8, y % 8
            for x in range(256):
                b = scr[screen_addr(row, line, x // 8)]
                a = scr[6144 + row * 32 + x // 8]
                c = (a & 7) if b & (0x80 >> (x & 7)) else (a >> 3 & 7)
                r, g, bl = PALETTE[c | (BR if a & 0x40 else 0)]
                o = (ox + x) * 3
                img[oy + y][o:o + 3] = bytes((r, g, bl))
    raw = bytearray()
    for y in range(h * scale):
        raw.append(0)
        src = img[y // scale]
        for x in range(w):
            raw += src[x * 3:x * 3 + 3] * scale
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w * scale, h * scale, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b''))
