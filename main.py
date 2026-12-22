#!/usr/bin/env python3
"""A tiny cat working the 3 a.m. shift at a convenience store.

The whole picture is drawn procedurally with the Python standard library
only: a small span-fill rasterizer renders the scene at 2x and box-
downsamples it to a deterministic 1024x1024 PNG.

The joke, in one glance: the cashier is far too small for the job, so he
stands on a stack of tuna cans on top of the counter to reach the till,
scanning his own tuna with one paw and holding his coffee with the other,
wearing an oversized store vest, deadpan at 3 a.m.
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024
SS = 2  # supersampling factor for anti-aliasing


def hexcol(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


# Palette: deep night blue store, warm lamp light, orange tabby hero.
NIGHT_TOP = hexcol("14264c")
NIGHT_BOT = hexcol("0b152e")
SHELF = hexcol("1d3460")
SHELF_EDGE = hexcol("2a4a7d")
FRIDGE = hexcol("9fd4e8")
LAMP = hexcol("ffd98a")
NEON = hexcol("ff7a59")
CREAM = hexcol("fff3dd")
FUR = hexcol("f29a3c")
FUR_DARK = hexcol("c96f1e")
FUR_LIGHT = hexcol("ffc06a")
PINK = hexcol("ef8fa3")
VEST = hexcol("0e7c86")
VEST_DARK = hexcol("0a5c66")
TRIM = hexcol("ffb703")
COUNTER = hexcol("1f4d5a")
COUNTER_DARK = hexcol("173b47")
SLAB = hexcol("e8c39a")
SLAB_EDGE = hexcol("c79a68")
TILL = hexcol("2b3448")
TILL_DARK = hexcol("1d2436")
SCREEN = hexcol("b8f1cc")
SCREEN_INK = hexcol("14532d")
SCANNER = hexcol("ff3b30")
CAN = hexcol("cfd8e3")
CAN_LABEL = hexcol("2a7fbe")
INK = hexcol("23202b")
WHITE = hexcol("ffffff")


class Canvas:
    """RGB canvas with span fills; coordinates are in final-image units."""

    def __init__(self, size):
        self.size = size * SS
        self.px = bytearray(self.size * self.size * 3)

    def _span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= self.size:
            return
        x0 = max(0, int(round(x0 * SS)))
        x1 = min(self.size - 1, int(round(x1 * SS)))
        if x1 < x0:
            return
        row = y * SS * self.size * 3
        # the span covers SS device rows; fill each of them
        for dy in range(SS):
            base = row + dy * self.size * 3
            if alpha >= 255:
                chunk = bytes(color) * (x1 - x0 + 1)
                self.px[base + x0 * 3: base + (x1 + 1) * 3] = chunk
            else:
                a = alpha / 255.0
                ia = 1.0 - a
                r, g, b = color
                for x in range(x0, x1 + 1):
                    i = base + x * 3
                    self.px[i] = int(self.px[i] * ia + r * a)
                    self.px[i + 1] = int(self.px[i + 1] * ia + g * a)
                    self.px[i + 2] = int(self.px[i + 2] * ia + b * a)

    def rect(self, x, y, w, h, color, alpha=255):
        for yy in range(int(y), int(y + h)):
            self._span(yy, x, x + w - 1, color, alpha)

    def vgradient(self, top, bottom):
        n = SIZE
        for y in range(n):
            t = y / (n - 1)
            color = tuple(int(top[i] + (bottom[i] - top[i]) * t)
                          for i in range(3))
            self._span(y, 0, SIZE - 1, color)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            half = rx * math.sqrt(1 - t * t)
            self._span(yy, cx - half, cx + half, color, alpha)

    def ring(self, cx, cy, rx, ry, width, color, alpha=255):
        steps = 90
        pts = [(cx + rx * math.cos(2 * math.pi * i / steps),
                cy + ry * math.sin(2 * math.pi * i / steps))
               for i in range(steps + 1)]
        self.polyline(pts, width, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=255):
        r = min(r, w / 2, h / 2)
        for yy in range(int(y), int(y + h)):
            inset = 0.0
            if yy < y + r:
                d = (y + r) - yy
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            elif yy > y + h - r:
                d = yy - (y + h - r)
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            self._span(yy, x + inset, x + w - 1 - inset, color, alpha)

    def poly(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, nodes[i], nodes[i + 1], color, alpha)

    def capsule(self, x1, y1, x2, y2, width, color, alpha=255):
        r = width / 2.0
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) / max(1.0, r * 0.6)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                          r, r, color, alpha)

    def polyline(self, pts, width, color, alpha=255):
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                         width, color, alpha)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color,
            alpha=255):
        steps = 48
        pts = []
        for i in range(steps + 1):
            a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, color, alpha)

    def downsample(self):
        n = SIZE
        out = bytearray(n * n * 3)
        src = self.px
        stride = self.size * 3
        for y in range(n):
            r0 = (2 * y) * stride
            r1 = r0 + stride
            base = y * n * 3
            for x in range(n):
                i0 = r0 + 6 * x
                i1 = r1 + 6 * x
                o = base + 3 * x
                out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
                out[o + 1] = (src[i0 + 1] + src[i0 + 4] +
                              src[i1 + 1] + src[i1 + 4]) >> 2
                out[o + 2] = (src[i0 + 2] + src[i0 + 5] +
                              src[i1 + 2] + src[i1 + 5]) >> 2
        return out


# Tiny 5x7 bitmap font for the few words the picture needs.
FONT = {
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
}


def draw_text(cv, text, x, y, scale, color, alpha=255):
    cx = x
    for ch in text:
        glyph = FONT.get(ch)
        if glyph:
            for row, line in enumerate(glyph):
                for col, bit in enumerate(line):
                    if bit == "1":
                        cv.rect(cx + col * scale, y + row * scale,
                                scale, scale, color, alpha)
        cx += 6 * scale
    return cx - x - scale


def snack_shelf(cv, x, y, w, rows, seed):
    """Muted shelves of snack packets, kept dark so the cat stays hero."""
    palette = [hexcol(c) for c in
               ("8a5a44", "5a7d5a", "7d5a8a", "a08a4a", "4a6d8a", "96504f")]
    cv.rrect(x, y, w, rows * 92 + 18, 10, SHELF)
    for r in range(rows):
        top = y + 14 + r * 92
        n = max(2, int(w // 46))
        for i in range(n):
            c = palette[(seed + r * 3 + i * 2) % len(palette)]
            px = x + 12 + i * (w - 24) / n
            pw = (w - 24) / n - 8
            cv.rrect(px, top + 8, pw, 58, 5, c)
            cv.rect(px + 4, top + 20, pw - 8, 9, CREAM, 90)
        cv.rect(x + 6, top + 70, w - 12, 8, SHELF_EDGE)


def tuna_can(cv, cx, top, w=150, h=46, label=CAN_LABEL):
    """One tuna can: silver rim, blue label, little fish."""
    cv.ellipse(cx, top + h - 6, w / 2, 13, hexcol("9fb2c4"))
    cv.rect(cx - w / 2, top + 6, w, h - 12, label)
    cv.ellipse(cx, top + 7, w / 2, 13, CAN)
    cv.ellipse(cx, top + 7, w / 2 - 14, 9, hexcol("aebccb"))
    # fish silhouette on the label
    fy = top + h / 2 + 4
    cv.ellipse(cx - 6, fy, 26, 11, CREAM)
    cv.poly([(cx + 16, fy), (cx + 38, fy - 12), (cx + 38, fy + 12)], CREAM)
    cv.ellipse(cx - 20, fy - 2, 3.4, 3.4, label)


def draw_store(cv):
    cv.vgradient(NIGHT_TOP, NIGHT_BOT)
    # window with the neon OPEN sign, top left
    cv.rrect(36, 36, 252, 196, 14, hexcol("0a1a38"))
    cv.rrect(36, 36, 252, 196, 14, hexcol("35507e"), 70)
    cv.rect(36, 128, 252, 7, hexcol("35507e"))
    cv.rect(158, 36, 7, 196, hexcol("35507e"))
    # crescent moon outside
    cv.ellipse(92, 86, 30, 30, hexcol("f7e7b4"))
    cv.ellipse(108, 78, 26, 26, hexcol("0a1a38"))
    for sx, sy in ((215, 70), (248, 104), (196, 100)):
        cv.ellipse(sx, sy, 3, 3, CREAM)
    # neon OPEN, glowing
    draw_text(cv, "OPEN", 56, 164, 6, NEON, 70)
    draw_text(cv, "OPEN", 54, 162, 6, NEON)
    # wall clock at 3:00, top right
    cv.ellipse(884, 132, 70, 70, hexcol("0a1a38"), 120)
    cv.ellipse(878, 126, 68, 68, CREAM)
    cv.ring(878, 126, 62, 62, 7, TILL)
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        cv.ellipse(878 + 50 * math.cos(a), 126 + 50 * math.sin(a),
                   3.4, 3.4, TILL)
    cv.capsule(878, 126, 916, 126, 11, INK)        # 3 o'clock
    cv.capsule(878, 126, 878, 82, 7, INK)          # minute hand on 12
    cv.ellipse(878, 126, 8, 8, SCANNER)
    # shelves of snacks, left and right, dim
    snack_shelf(cv, 24, 300, 196, 4, seed=1)
    snack_shelf(cv, 806, 300, 196, 4, seed=4)
    # fridge glow strip far right edge
    cv.rect(986, 300, 38, 430, FRIDGE, 55)
    # hanging lamp + warm cone over the counter
    cv.rect(506, 0, 7, 54, TILL_DARK)
    cv.poly([(452, 96), (568, 96), (540, 50), (480, 50)], TILL)
    cv.ellipse(510, 98, 58, 13, LAMP)
    cv.poly([(462, 104), (558, 104), (820, 760), (210, 760)], LAMP, 34)
    

def draw_counter_and_till(cv):
    # counter body and slab
    cv.rect(0, 798, SIZE, SIZE - 798, COUNTER)
    cv.rect(0, 798, SIZE, 16, COUNTER_DARK)
    for px in (120, 392, 664):
        cv.rrect(px, 838, 228, 150, 12, COUNTER_DARK)
        cv.rrect(px + 10, 848, 208, 130, 10, COUNTER)
    cv.rrect(-10, 758, SIZE + 20, 44, 12, SLAB)
    cv.rect(0, 794, SIZE, 8, SLAB_EDGE)
    # candy rack on the counter front, right side
    rack_cols = [hexcol(c) for c in
                 ("e4572e", "f2a03d", "7fb069", "4a90d9", "9b5de5")]
    for i, c in enumerate(rack_cols):
        cv.rrect(716 + i * 52, 856, 40, 62, 6, c)
        cv.rect(716 + i * 52 + 6, 872, 28, 10, CREAM, 160)
    draw_text(cv, "24H", 62, 866, 6, CREAM, 150)
    # glass display case in the middle panel: bottled drinks + onigiri
    cv.rrect(402, 848, 208, 130, 10, hexcol("bfe3ee"), 46)
    for i, c in enumerate(rack_cols):
        bx = 424 + i * 38
        cv.rrect(bx, 866, 24, 46, 7, c)
        cv.rect(bx + 7, 856, 10, 12, c)
        cv.rect(bx + 4, 882, 16, 12, CREAM, 170)
    cv.rect(414, 916, 184, 6, hexcol("bfe3ee"), 90)
    for i in range(4):
        ox = 436 + i * 46
        cv.poly([(ox, 964), (ox + 34, 964), (ox + 17, 934)], CREAM)
        cv.rrect(ox + 10, 948, 14, 16, 3, hexcol("1d3b2a"))
    # soft shadows on the slab
    cv.ellipse(430, 770, 170, 20, hexcol("7a5a38"), 110)
    cv.ellipse(800, 770, 190, 20, hexcol("7a5a38"), 110)
    # till: base, keys, tilted screen
    cv.rrect(676, 640, 282, 124, 16, TILL)
    cv.rrect(676, 640, 282, 26, 12, TILL_DARK)
    for r in range(3):
        for i in range(6):
            cv.rrect(700 + i * 40, 682 + r * 24, 30, 16, 4,
                     hexcol("46536e"))
    cv.rrect(706, 386, 226, 196, 18, TILL)
    cv.rrect(722, 402, 194, 164, 10, SCREEN)
    # screen: one tuna, rung up, total due
    cv.ellipse(782, 462, 34, 16, SCREEN_INK)
    cv.poly([(810, 462), (842, 444), (842, 480)], SCREEN_INK)
    cv.ellipse(764, 458, 4.5, 4.5, SCREEN)
    cv.rect(738, 502, 120, 10, SCREEN_INK, 170)
    cv.rect(738, 524, 84, 10, SCREEN_INK, 120)
    cv.rect(738, 548, 150, 3, SCREEN_INK, 90)
    cv.capsule(770, 582, 770, 644, 20, TILL_DARK)
    cv.capsule(868, 582, 868, 644, 20, TILL_DARK)
    cv.rrect(884, 560, 52, 92, 6, CREAM)           # receipt curling out
    for ry in (580, 596, 612):
        cv.rect(894, ry, 32, 6, hexcol("9aa5b1"))
    cv.rect(700, 744, 234, 10, TILL_DARK)          # cash drawer slot
    cv.ellipse(817, 749, 16, 6, hexcol("46536e"))
    # scanner plate left of the till, red glass glowing
    cv.rrect(574, 706, 150, 58, 12, TILL_DARK)
    cv.rrect(590, 716, 118, 36, 8, hexcol("5a1620"))
    cv.rrect(590, 716, 118, 36, 8, SCANNER, 120)
    cv.ellipse(649, 734, 92, 30, SCANNER, 46)


def draw_cat(cv):
    cx = 428  # hero centre
    # tail curling around the tuna stack, tip flicking up at the front
    tail = [(336, 606), (262, 640), (240, 706), (300, 752), (420, 760)]
    cv.polyline(tail, 32, FUR)
    for tx, ty in ((256, 678), (306, 736), (388, 756)):
        cv.capsule(tx - 8, ty - 18, tx + 8, ty + 18, 13, FUR_DARK)
    cv.capsule(420, 760, 536, 736, 30, FUR)
    cv.ellipse(544, 732, 20, 18, FUR_LIGHT)
    # tuna-can stack he stands on (drawn over the tail base)
    tuna_can(cv, cx, 726, w=200, h=44)
    tuna_can(cv, cx - 5, 686, w=192, h=44, label=hexcol("1f6da8"))
    tuna_can(cv, cx + 4, 646, w=184, h=44)
    # little legs and feet planted on the top can
    cv.capsule(cx - 54, 596, cx - 60, 640, 40, FUR)
    cv.capsule(cx + 54, 596, cx + 60, 640, 40, FUR)
    cv.ellipse(cx - 64, 650, 34, 15, CREAM)
    cv.ellipse(cx + 64, 650, 34, 15, CREAM)
    # oversized vest body, hanging past his hips
    cv.poly([(cx - 118, 452), (cx + 118, 452), (cx + 138, 606),
             (cx - 138, 606)], VEST)
    cv.rrect(cx - 140, 466, 280, 134, 44, VEST)
    cv.ellipse(cx, 560, 72, 64, CREAM)             # belly showing
    cv.poly([(cx - 118, 452), (cx, 540), (cx + 118, 452),
             (cx + 84, 440), (cx, 506), (cx - 84, 440)], VEST_DARK)
    # name tag: MOCHI
    cv.rrect(cx + 8, 504, 94, 38, 7, TRIM)
    cv.rrect(cx + 11, 507, 88, 32, 6, WHITE)
    draw_text(cv, "MOCHI", cx + 28, 516, 2, INK)
    cv.ellipse(cx + 20, 518, 4, 4, SCANNER)
    # left arm holding a tiny coffee, sleeve swallowing the paw
    cv.capsule(cx - 104, 486, cx - 196, 548, 56, VEST)
    cv.capsule(cx - 182, 538, cx - 214, 562, 44, FUR)
    cv.ellipse(cx - 206, 572, 30, 26, FUR)
    # coffee cup
    cv.poly([(cx - 254, 514), (cx - 188, 514), (cx - 198, 588),
             (cx - 244, 588)], CREAM)
    cv.rect(cx - 258, 500, 74, 18, hexcol("8a5a44"))
    cv.rect(cx - 248, 538, 54, 26, hexcol("c96f1e"))
    cv.ellipse(cx - 221, 551, 11, 9, CREAM)
    cv.ellipse(cx - 196, 560, 20, 22, FUR)
    # droopy steam
    for sx in (cx - 244, cx - 216):
        pts = [(sx + 10 * math.sin(i / 2.4), 492 - i * 13)
               for i in range(6)]
        cv.polyline(pts, 7, CREAM, 130)
    # right arm stretched long to the scanner, paw on his own tuna
    cv.capsule(cx + 116, 538, 556, 600, 52, VEST)
    cv.capsule(544, 590, 630, 654, 42, FUR)
    for sx, sy in ((572, 610), (602, 634)):
        cv.capsule(sx - 6, sy - 16, sx + 8, sy + 14, 11, FUR_DARK)
    tuna_can(cv, 656, 660, w=132, h=44)
    # scanner beam + beep starburst under the can
    cv.poly([(612, 700), (700, 700), (670, 736), (642, 736)], SCANNER, 150)
    cv.ellipse(656, 668, 34, 30, FUR)              # paw pressing the can
    for tx in (636, 656, 676):
        cv.capsule(tx, 684, tx, 696, 6, FUR_DARK)
    for ang in (200, 240, 285, 330, 15):
        a = math.radians(ang)
        cv.capsule(656 + 62 * math.cos(a), 676 + 54 * math.sin(a),
                   656 + 84 * math.cos(a), 676 + 74 * math.sin(a),
                   8, TRIM)
    # ---- head: big, round, cheek fluff ----
    hy = 304
    cv.poly([(cx - 226, hy + 40), (cx - 268, hy + 108), (cx - 214, hy + 96),
             (cx - 240, hy + 160), (cx - 168, hy + 150)], FUR)
    cv.poly([(cx + 226, hy + 40), (cx + 268, hy + 108), (cx + 214, hy + 96),
             (cx + 240, hy + 160), (cx + 168, hy + 150)], FUR)
    cv.ellipse(cx, hy, 226, 198, FUR)
    cv.ellipse(cx, hy + 66, 196, 142, FUR_LIGHT, 120)
    # ears: right up with a tuft, left flopped over from tiredness
    cv.poly([(cx + 96, hy - 168), (cx + 216, hy - 238), (cx + 222, hy - 84)],
            FUR)
    cv.poly([(cx + 130, hy - 152), (cx + 196, hy - 206), (cx + 198, hy - 108)],
            PINK)
    cv.capsule(cx + 216, hy - 238, cx + 238, hy - 272, 10, FUR_DARK)
    cv.poly([(cx - 92, hy - 176), (cx - 232, hy - 206), (cx - 196, hy - 96),
             (cx - 118, hy - 128)], FUR)
    cv.poly([(cx - 122, hy - 158), (cx - 204, hy - 184), (cx - 182, hy - 118)],
            PINK)
    # forehead tabby stripes
    for dx, ln in ((-64, 52), (0, 66), (64, 52)):
        cv.capsule(cx + dx, hy - 196, cx + dx, hy - 196 + ln, 17, FUR_DARK)
    # cheek stripes
    for sgn in (-1, 1):
        cv.capsule(cx + sgn * 196, hy + 44, cx + sgn * 152, hy + 56,
                   13, FUR_DARK)
        cv.capsule(cx + sgn * 192, hy + 86, cx + sgn * 150, hy + 94,
                   13, FUR_DARK)
    # tilted store cap, brim low over one eye
    cv.poly([(cx - 150, hy - 150), (cx + 150, hy - 172), (cx + 138, hy - 96),
             (cx - 138, hy - 82)], VEST)
    cv.ellipse(cx, hy - 148, 150, 62, VEST)
    cv.ellipse(cx + 102, hy - 90, 88, 20, VEST_DARK)
    cv.ellipse(cx, hy - 196, 17, 13, TRIM)
    cv.ellipse(cx - 2, hy - 132, 17, 13, TRIM)    # cap badge: paw print
    for bx, by in ((-26, -152), (-9, -160), (9, -160), (24, -152)):
        cv.ellipse(cx + bx, hy + by, 7, 9, TRIM)
    # cream muzzle
    cv.ellipse(cx, hy + 112, 128, 84, CREAM)
    # eyes: huge, amber, half-lidded, staring straight at the viewer
    for sgn in (-1, 1):
        ex = cx + sgn * 96
        ey = hy + 22
        cv.ellipse(ex, ey, 52, 58, WHITE)
        cv.ellipse(ex, ey + 8, 40, 46, hexcol("e8a020"))
        cv.ellipse(ex, ey + 10, 21, 30, INK)
        cv.ellipse(ex - 13, ey - 8, 10, 13, WHITE)
        cv.ellipse(ex + 14, ey + 26, 5, 6, WHITE, 200)
        # heavy upper lid, dead flat: he has done this for years
        cv.poly([(ex - 56, ey - 62), (ex + 56, ey - 62), (ex + 54, ey - 6),
                 (ex - 54, ey - 14)], FUR)
        cv.capsule(ex - 54, ey - 12, ex + 54, ey - 4, 11, FUR_DARK)
        # eye bag
        cv.arc(ex, ey + 52, 40, 20, 15, 165, 7, FUR_DARK, 150)
    # brows, flat and unimpressed
    cv.capsule(cx - 148, hy - 52, cx - 52, hy - 44, 13, FUR_DARK)
    cv.capsule(cx + 52, hy - 44, cx + 148, hy - 52, 13, FUR_DARK)
    # nose and flat little mouth, one fang escaping
    cv.poly([(cx - 22, hy + 84), (cx + 22, hy + 84), (cx, hy + 108)], PINK)
    cv.capsule(cx, hy + 108, cx, hy + 122, 7, INK)
    cv.capsule(cx - 34, hy + 130, cx + 34, hy + 130, 8, INK)
    cv.poly([(cx + 18, hy + 132), (cx + 32, hy + 132), (cx + 25, hy + 154)],
            WHITE)
    # drooping whiskers
    for sgn in (-1, 1):
        for i, dy in enumerate((-6, 16, 38)):
            cv.capsule(cx + sgn * 92, hy + 96 + dy,
                       cx + sgn * 238, hy + 116 + dy + i * 14,
                       6, CREAM, 210)
    # blush of exhaustion
    cv.ellipse(cx - 168, hy + 96, 34, 18, PINK, 90)
    cv.ellipse(cx + 168, hy + 96, 34, 18, PINK, 90)


def render():
    cv = Canvas(SIZE)
    draw_store(cv)
    draw_counter_and_till(cv)
    draw_cat(cv)
    # gentle vignette so the hero pops at thumbnail size
    for i in range(26):
        a = int(70 * (1 - i / 26))
        cv.rect(0, i * 4, SIZE, 4, hexcol("050b1c"), a // 2)
        cv.rect(0, SIZE - 4 - i * 4, SIZE, 4, hexcol("050b1c"), a)
        cv.rect(i * 4, 0, 4, SIZE, hexcol("050b1c"), a // 2)
        cv.rect(SIZE - 4 - i * 4, 0, 4, SIZE, hexcol("050b1c"), a // 2)
    return cv.downsample()


def write_png(path, pixels):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def output_path():
    if len(sys.argv) > 1:
        out_dir = sys.argv[1]
    elif os.environ.get("OUTPUT_DIR"):
        out_dir = os.environ["OUTPUT_DIR"]
    else:
        out_dir = "/output"
        try:
            os.makedirs(out_dir, exist_ok=True)
            probe = os.path.join(out_dir, ".probe")
            with open(probe, "wb") as fh:
                fh.write(b"")
            os.remove(probe)
        except OSError:
            out_dir = os.path.join(os.getcwd(), "output")
    os.makedirs(out_dir, exist_ok=True)
    return os.path.join(out_dir, "entry.png")


def main():
    path = output_path()
    size = write_png(path, render())
    print(f"wrote {path} ({size} bytes, {SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
