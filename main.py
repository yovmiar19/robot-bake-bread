#!/usr/bin/env python3
"""A friendly little robot proudly lifting a loaf far too big for it.

Pure-stdlib renderer: the scene is drawn at 2048x2048 with scanline
shapes, box-downsampled to 1024x1024, and encoded as PNG by hand
(zlib + struct). No third-party packages, no network.
"""

import math
import os
import struct
import zlib

SS = 2                      # supersample factor
W = H = 1024                # final size
SW, SH = W * SS, H * SS     # working size

# Warm kitchen palette -------------------------------------------------
INK      = (91, 52, 39)     # warm brown outline
WALL_TOP = (255, 238, 205)
WALL_BOT = (255, 214, 160)
WINDOW   = (255, 250, 225)
SKY      = (170, 220, 235)
SUN      = (255, 205, 84)
WOOD     = (196, 128, 74)
WOOD_DK  = (160, 98, 52)
CRUST    = (222, 145, 62)
CRUST_DK = (184, 103, 40)
CRUST_LT = (244, 183, 102)
SCORE    = (255, 238, 200)
ENAMEL   = (255, 248, 235)
TEAL     = (43, 150, 152)
TEAL_DK  = (28, 112, 116)
CORAL    = (244, 108, 88)
CORAL_DK = (214, 80, 64)
METAL    = (168, 182, 190)
METAL_DK = (118, 136, 146)
CHEEK    = (255, 158, 148)
WHITE    = (255, 255, 255)
CREAM    = (255, 243, 218)


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SH * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, color):
        """Fill a horizontal run on working-resolution row y."""
        if y < 0 or y >= SH:
            return
        x0 = max(0, int(x0)); x1 = min(SW - 1, int(x1))
        if x1 < x0:
            return
        i = (y * SW + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = bytes(color) * n

    def span_blend(self, y, x0, x1, color, alpha):
        if y < 0 or y >= SH:
            return
        x0 = max(0, int(x0)); x1 = min(SW - 1, int(x1))
        r, g, b = color
        ia = 1.0 - alpha
        base = y * SW * 3
        for x in range(x0, x1 + 1):
            i = base + x * 3
            self.px[i]     = int(self.px[i]     * ia + r * alpha)
            self.px[i + 1] = int(self.px[i + 1] * ia + g * alpha)
            self.px[i + 2] = int(self.px[i + 2] * ia + b * alpha)

    # -- shapes (coordinates in final 1024 space) ----------------------
    def polygon(self, pts, color, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            nodes = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    nodes.append(x1 + (yc - yy1) / (yy2 - yy1) * (x2 - x1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                if alpha >= 1.0:
                    self.span(y, nodes[i], nodes[i + 1], color)
                else:
                    self.span_blend(y, nodes[i], nodes[i + 1], color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, alpha=1.0, steps=72):
        ca, sa = math.cos(rot), math.sin(rot)
        pts = []
        for i in range(steps):
            t = 2 * math.pi * i / steps
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
        self.polygon(pts, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha=alpha)

    def rrect(self, x, y, w, h, r, color, alpha=1.0):
        pts = []
        for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                           (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for i in range(13):
                a = math.radians(a0 + 90 * i / 12)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.polygon(pts, color, alpha)

    def capsule(self, p1, p2, r, color, alpha=1.0):
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * r, dx / length * r
        self.polygon([(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny),
                      (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)],
                     color, alpha)
        self.circle(p1[0], p1[1], r, color, alpha)
        self.circle(p2[0], p2[1], r, color, alpha)

    def stroke(self, pts, r, color, alpha=1.0):
        """Thick polyline with round joints."""
        for a, b in zip(pts, pts[1:]):
            self.capsule(a, b, r, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) / 6))
        pts = [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
                cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / steps)))
               for i in range(steps + 1)]
        self.stroke(pts, r, color, alpha)

    def blob(self, cx, cy, radii, color, rot=0.0, alpha=1.0):
        """Closed smooth-ish blob from polar radii (one per 15 degrees)."""
        ca, sa = math.cos(rot), math.sin(rot)
        pts = []
        n = len(radii)
        for i, (rx, ry) in enumerate(radii):
            t = 2 * math.pi * i / n
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
        # Chaikin smoothing, two passes
        for _ in range(2):
            out = []
            for i in range(len(pts)):
                p, q = pts[i], pts[(i + 1) % len(pts)]
                out.append((0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]))
                out.append((0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]))
            pts = out
        self.polygon(pts, color, alpha)
        return pts


def scaled(pts, cx, cy, f):
    return [(cx + (x - cx) * f, cy + (y - cy) * f) for x, y in pts]


# ----------------------------------------------------------------------
def draw_background(c):
    # wall gradient
    for y in range(H):
        t = y / H
        col = tuple(int(WALL_TOP[i] + (WALL_BOT[i] - WALL_TOP[i]) * t)
                    for i in range(3))
        c.polygon([(0, y), (W, y), (W, y + 1), (0, y + 1)], col)

    # arched morning window, upper left
    c.rrect(56, 84, 252, 360, 110, WOOD_DK)
    c.rrect(72, 100, 220, 328, 96, SKY)
    c.circle(140, 185, 44, SUN)
    c.ellipse(215, 300, 78, 30, WHITE, alpha=0.85)
    c.ellipse(130, 345, 62, 24, WHITE, alpha=0.8)
    c.polygon([(176, 100), (188, 100), (188, 428), (176, 428)], WOOD_DK)
    c.polygon([(72, 258), (292, 258), (292, 270), (72, 270)], WOOD_DK)
    c.rrect(44, 432, 276, 22, 10, WOOD)
    # little plant on the sill
    c.polygon([(238, 432), (288, 432), (280, 392), (246, 392)], CORAL_DK)
    for dx, dy, r in ((-16, -34, 20), (2, -48, 24), (20, -32, 19)):
        c.circle(263 + dx, 392 + dy, r, (86, 168, 96))

    # shelf with jars, upper right (kept small, no clutter)
    c.rrect(742, 300, 238, 18, 8, WOOD)
    for x, h, col in ((762, 74, TEAL), (830, 96, CORAL), (902, 64, SUN)):
        c.rrect(x, 300 - h, 54, h, 12, col)
        c.rrect(x + 6, 300 - h - 14, 42, 16, 7, WOOD_DK)
        c.rrect(x + 10, 300 - h + 22, 34, 30, 6, CREAM)

    # hanging utensils, right edge
    c.capsule((952, 356), (952, 470), 6, WOOD_DK)
    c.ellipse(952, 492, 26, 34, METAL)
    c.capsule((892, 356), (892, 452), 6, WOOD_DK)
    c.rrect(868, 452, 48, 58, 14, METAL)

    # sun rays washing in
    c.polygon([(120, 430), (330, 120), (470, 120), (330, 430)], SUN, alpha=0.10)
    c.polygon([(60, 430), (180, 140), (250, 140), (190, 430)], SUN, alpha=0.08)

    # counter / table the robot stands on
    c.polygon([(0, 884), (W, 884), (W, H), (0, H)], WOOD)
    c.polygon([(0, 884), (W, 884), (W, 902), (0, 902)], WOOD_DK)
    for x in range(40, W, 170):
        c.polygon([(x, 916), (x + 120, 916), (x + 120, 924), (x, 924)],
                  WOOD_DK, alpha=0.45)

    # mixing bowl with dough, lower left
    c.ellipse(150, 884, 104, 20, INK, alpha=0.16)
    c.ellipse(150, 828, 92, 34, CREAM)                    # dough
    c.ellipse(118, 818, 40, 20, WHITE)
    c.polygon([(52, 836), (248, 836), (222, 892), (78, 892)], TEAL)
    c.polygon([(52, 836), (248, 836), (242, 852), (58, 852)], TEAL_DK)
    c.ellipse(150, 836, 98, 14, TEAL_DK)

    # rolling pin resting on the counter, lower right
    c.ellipse(884, 922, 118, 14, INK, alpha=0.15)
    c.capsule((812, 906), (950, 894), 19, (232, 190, 138))
    c.capsule((778, 910), (816, 905), 9, WOOD_DK)
    c.capsule((946, 895), (982, 891), 9, WOOD_DK)

    # scattered flour on the counter
    for x, y, rx in ((330, 928, 52), (700, 940, 64), (520, 962, 44),
                     (250, 966, 36), (820, 966, 40)):
        c.ellipse(x, y, rx, rx * 0.22, WHITE, alpha=0.55)


def draw_loaf(c):
    """The star: one enormous lopsided sourdough, tilted, wobbling."""
    cx, cy = 512, 246
    # Round boule with a raised top-left bulge and a drooping lower
    # right side: radius modulation keeps it organic, never a disc.
    pts = []
    for i in range(64):
        t = 2 * math.pi * i / 64
        ct, st = math.cos(t), math.sin(t)
        rx = 322 * (1 + 0.035 * math.sin(3 * t + 0.6))
        ry = 238 * (1 + 0.045 * math.cos(2 * t))
        x = cx + rx * ct
        y = cy + ry * st
        y -= 34 * max(0.0, -ct) * max(0.0, -st)   # tall proud left shoulder
        y += 26 * max(0.0, ct) * max(0.0, st)     # heavy drooping right
        x += 14 * max(0.0, ct) * max(0.0, -st)
        pts.append((x, y))

    # rotate the whole loaf a few degrees: it is tipping over
    ang = math.radians(-8)
    ca, sa = math.cos(ang), math.sin(ang)
    pts = [(cx + (x - cx) * ca - (y - cy) * sa,
            cy + (x - cx) * sa + (y - cy) * ca) for x, y in pts]

    c.polygon(scaled(pts, cx, cy, 1.024), INK)          # outline
    c.polygon(pts, CRUST)
    # darker baked underside (kept well inside the silhouette)
    c.ellipse(cx + 16, cy + 142, 240, 60, CRUST_DK, rot=ang, alpha=0.38)
    # golden top light
    c.ellipse(cx - 66, cy - 96, 190, 70, CRUST_LT, rot=ang, alpha=0.42)
    c.ellipse(cx - 128, cy - 122, 100, 36, (250, 205, 140), rot=ang, alpha=0.5)

    # flour dusting patches
    for x, y, rx, ry in ((352, 196, 62, 24), (628, 158, 72, 28),
                         (512, 112, 52, 20), (716, 292, 44, 32)):
        c.ellipse(x, y, rx, ry, WHITE, rot=ang, alpha=0.26)

    # three proud scoring slashes: wide leaf shapes that open in the
    # middle and taper at both ends, cream over a baked shadow lip
    for x, y, ln in ((368, 256, 62), (518, 210, 72), (664, 252, 60)):
        c.ellipse(x, y + 9, ln, 17, CRUST_DK, rot=-0.62)
        c.ellipse(x, y, ln, 16, SCORE, rot=-0.62)
        c.ellipse(x - 4, y - 3, ln * 0.62, 7, WHITE, rot=-0.62)

    # little cracks near the crust edge
    for x, y in ((268, 356), (764, 344), (684, 420)):
        c.arc(x, y, 28, 15, 200, 330, 5, CRUST_DK, alpha=0.8)

    # a little flour shaken loose from the wobbling crust
    for x, y, r in ((232, 96, 9), (268, 72, 6), (792, 84, 8), (758, 62, 5)):
        c.circle(x, y, r, WHITE, alpha=0.85)

    # sparkles: the robot's masterpiece gleams
    for x, y, s in ((150, 150, 26), (884, 132, 30), (806, 486, 20),
                    (196, 500, 18)):
        c.polygon([(x, y - s), (x + s * 0.28, y - s * 0.28), (x + s, y),
                   (x + s * 0.28, y + s * 0.28), (x, y + s),
                   (x - s * 0.28, y + s * 0.28), (x - s, y),
                   (x - s * 0.28, y - s * 0.28)], SUN)
    return pts


def draw_robot(c):
    cx = 512
    # soft shadow under the hero
    c.ellipse(cx, 902, 210, 30, INK, alpha=0.20)

    # braced little legs, feet planted wide under the weight
    for side in (-1, 1):
        hip = (cx + side * 52, 820)
        knee = (cx + side * 96, 852)
        foot = (cx + side * 118, 888)
        c.stroke([hip, knee, foot], 21, INK)
        c.stroke([hip, knee, foot], 15, METAL_DK)
        c.ellipse(foot[0] + side * 12, 894, 46, 17, INK)
        c.ellipse(foot[0] + side * 12, 890, 44, 16, CORAL)
        c.ellipse(foot[0] + side * 26, 884, 22, 8, CORAL_DK)

    # round teal body
    c.ellipse(cx, 762, 128, 122, INK)
    c.ellipse(cx, 758, 122, 116, TEAL)
    c.ellipse(cx - 44, 706, 52, 34, (94, 190, 188), alpha=0.8)

    # cream apron with a pocket and a flour handprint
    apron = [(cx - 82, 700), (cx + 82, 700), (cx + 96, 836),
             (cx + 60, 862), (cx - 60, 862), (cx - 96, 836)]
    c.polygon(scaled(apron, cx, 780, 1.05), INK)
    c.polygon(apron, CREAM)
    c.polygon([(cx - 82, 700), (cx + 82, 700), (cx + 86, 728), (cx - 86, 728)],
               CORAL)
    c.rrect(cx - 38, 792, 76, 52, 12, INK)
    c.rrect(cx - 33, 797, 66, 42, 9, (255, 231, 196))
    # flour handprint on the apron
    c.ellipse(cx + 52, 762, 17, 20, WHITE, alpha=0.9)
    for i, dx in enumerate((-16, -6, 5, 15)):
        c.capsule((cx + 52 + dx, 748), (cx + 52 + dx * 1.25, 726 - (i % 2) * 5),
                  5, WHITE, alpha=0.9)

    # straining arms stretched up to the loaf (drawn before hands/head)
    for side in (-1, 1):
        shoulder = (cx + side * 104, 716)
        elbow = (cx + side * 202, 606)
        wrist = (cx + side * 264, 462)
        c.stroke([shoulder, elbow, wrist], 24, INK)
        c.stroke([shoulder, elbow, wrist], 17, METAL)
        c.circle(elbow[0], elbow[1], 21, METAL_DK)
        c.circle(elbow[0], elbow[1], 12, METAL)
        # strain ticks
        for t in (0.35, 0.6):
            x = shoulder[0] + (elbow[0] - shoulder[0]) * t
            y = shoulder[1] + (elbow[1] - shoulder[1]) * t
            c.capsule((x + side * 26, y - 16), (x + side * 40, y - 30), 5, INK)

    # coral neckerchief
    c.polygon([(cx - 58, 664), (cx + 58, 664), (cx, 726)], INK)
    c.polygon([(cx - 52, 664), (cx + 52, 664), (cx, 718)], CORAL)
    c.circle(cx, 668, 15, CORAL_DK)

    # ---- head ----
    hx, hy = cx, 580
    # ear dials
    for side in (-1, 1):
        c.circle(hx + side * 126, hy + 6, 30, INK)
        c.circle(hx + side * 126, hy + 6, 25, CORAL)
        c.circle(hx + side * 126, hy + 6, 11, CORAL_DK)
    c.rrect(hx - 128, hy - 104, 256, 208, 78, INK)
    c.rrect(hx - 121, hy - 97, 242, 194, 72, ENAMEL)
    c.ellipse(hx - 62, hy - 62, 54, 26, WHITE, alpha=0.9)

    # flour smudge on one cheek of the enamel
    c.ellipse(hx + 84, hy - 44, 30, 18, WHITE, alpha=0.85)
    c.ellipse(hx - 96, hy + 52, 22, 14, WHITE, alpha=0.7)

    # raised proud eyebrows
    c.arc(hx - 54, hy - 34, 34, 20, 195, 330, 7, INK)
    c.arc(hx + 54, hy - 34, 34, 20, 210, 345, 7, INK)

    # huge glossy eyes gazing UP at the loaf
    for side in (-1, 1):
        ex = hx + side * 54
        c.ellipse(ex, hy + 2, 33, 40, INK)
        c.ellipse(ex, hy + 2, 29, 36, WHITE)
        c.circle(ex + side * 3, hy - 14, 19, (52, 44, 48))   # pupil high
        c.circle(ex + side * 3 - 6, hy - 22, 7, WHITE)
        c.circle(ex + side * 3 + 7, hy - 6, 4, WHITE)

    # rosy cheeks
    c.ellipse(hx - 88, hy + 44, 24, 15, CHEEK, alpha=0.9)
    c.ellipse(hx + 88, hy + 44, 24, 15, CHEEK, alpha=0.9)

    # wide open delighted grin
    c.polygon([(hx - 42, hy + 42), (hx + 42, hy + 42), (hx + 30, hy + 82),
               (hx, hy + 90), (hx - 30, hy + 82)], INK)
    c.polygon([(hx - 36, hy + 46), (hx + 36, hy + 46), (hx + 25, hy + 78),
               (hx, hy + 84), (hx - 25, hy + 78)], (122, 52, 52))
    c.ellipse(hx, hy + 76, 20, 10, (244, 130, 130))          # tongue
    c.rrect(hx - 36, hy + 44, 72, 13, 6, WHITE)              # top teeth

    # puffs of flour dust around feet and hands
    for x, y, r in ((338, 896, 19), (690, 896, 21), (238, 560, 18),
                    (792, 548, 20)):
        c.circle(x, y, r, WHITE, alpha=0.45)
        c.circle(x + r * 0.8, y + 6, r * 0.65, WHITE, alpha=0.35)


def draw_hat(c):
    """Tilted chef hat, drawn over the loaf's underside: squashed flat
    by the weight it is helping to hold up."""
    hat_cx, hat_cy = 478, 452
    for dx, dy, r in ((-62, 10, 42), (-6, -14, 54), (54, 8, 44), (16, 20, 46)):
        c.circle(hat_cx + dx, hat_cy + dy, r + 6, INK)
    for dx, dy, r in ((-62, 10, 42), (-6, -14, 54), (54, 8, 44), (16, 20, 46)):
        c.circle(hat_cx + dx, hat_cy + dy, r, WHITE)
    c.ellipse(hat_cx - 20, hat_cy - 30, 38, 18, (255, 252, 244))
    # a flour smear on the hat, of course
    c.ellipse(hat_cx + 44, hat_cy - 6, 22, 13, (255, 238, 205), alpha=0.9)
    band = [(hat_cx - 88, hat_cy + 38), (hat_cx + 96, hat_cy + 22),
            (hat_cx + 100, hat_cy + 60), (hat_cx - 84, hat_cy + 76)]
    c.polygon(scaled(band, hat_cx, hat_cy + 48, 1.06), INK)
    c.polygon(band, (255, 250, 238))
    c.polygon([(hat_cx - 88, hat_cy + 38), (hat_cx + 96, hat_cy + 22),
               (hat_cx + 97, hat_cy + 35), (hat_cx - 87, hat_cy + 51)], TEAL)


def render():
    c = Canvas()
    draw_background(c)
    draw_robot(c)      # robot first: the loaf rests on arms and hat
    draw_loaf(c)
    draw_hat(c)
    # oven-mitt hands gripping the loaf's lower edge, over the crust
    for side in (-1, 1):
        mx, my = 512 + side * 272, 448
        c.ellipse(mx, my, 44, 37, INK, rot=side * 0.5)
        c.ellipse(mx, my, 38, 31, CORAL, rot=side * 0.5)
        c.ellipse(mx - side * 30, my + 24, 19, 14, INK, rot=side * 0.5)
        c.ellipse(mx - side * 30, my + 24, 14, 10, CORAL, rot=side * 0.5)
        c.arc(mx, my, 25, 19, 200, 340, 5, CORAL_DK)
    # a dusting of flour drifting down
    for x, y, r in ((300, 620, 7), (724, 640, 8), (420, 470, 6),
                    (618, 452, 6), (250, 760, 6), (778, 770, 7)):
        c.circle(x, y, r, WHITE, alpha=0.8)
    return c


def downsample(c):
    """2x2 box filter from working size to 1024x1024 RGB rows."""
    rows = []
    src = c.px
    stride = SW * 3
    for y in range(H):
        row = bytearray(W * 3)
        top = (2 * y) * stride
        bot = top + stride
        for x in range(W):
            i = top + 6 * x
            j = bot + 6 * x
            o = 3 * x
            row[o]     = (src[i]     + src[i + 3] + src[j]     + src[j + 3]) >> 2
            row[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4]) >> 2
            row[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5]) >> 2
        rows.append(bytes(row))
    return rows


def write_png(path, rows):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, downsample(render()))
    print(f"wrote {path} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
