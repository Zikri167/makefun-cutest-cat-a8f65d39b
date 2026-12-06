#!/usr/bin/env python3
"""Cutest Cat Photo Contest entry: a tiny cream-and-ginger kitten lying on a
round rug, one paw raised to tap a big soap bubble, eyes locked on it,
mouth in a small surprised 'o'. Pure stdlib, deterministic, 1024x1024 PNG.
Rendered at 2048 and box-downsampled for smooth edges.
"""
import math
import os
import random
import struct
import zlib

S = 2            # supersample factor
W = 1024 * S
H = 1024 * S
rng = random.Random(20261206)

buf = bytearray(W * H * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def mix(c1, c2, t):
    return (clamp(c1[0] + (c2[0] - c1[0]) * t),
            clamp(c1[1] + (c2[1] - c1[1]) * t),
            clamp(c1[2] + (c2[2] - c1[2]) * t))


def put(x, y, c):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        buf[i] = c[0]; buf[i + 1] = c[1]; buf[i + 2] = c[2]


def blend(x, y, c, a):
    if 0 <= x < W and 0 <= y < H and a > 0:
        i = (y * W + x) * 3
        ia = 255 - a
        buf[i] = (c[0] * a + buf[i] * ia) // 255
        buf[i + 1] = (c[1] * a + buf[i + 1] * ia) // 255
        buf[i + 2] = (c[2] * a + buf[i + 2] * ia) // 255


def hspan(y, x0, x1, c):
    if y < 0 or y >= H:
        return
    x0 = max(0, x0); x1 = min(W - 1, x1)
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    n = x1 - x0 + 1
    buf[i:i + n * 3] = bytes(c) * n


def hspan_blend(y, x0, x1, c, a):
    if y < 0 or y >= H or a <= 0:
        return
    x0 = max(0, x0); x1 = min(W - 1, x1)
    ia = 255 - a
    cr, cg, cb = c
    i = (y * W + x0) * 3
    for _ in range(x1 - x0 + 1):
        buf[i] = (cr * a + buf[i] * ia) // 255
        buf[i + 1] = (cg * a + buf[i + 1] * ia) // 255
        buf[i + 2] = (cb * a + buf[i + 2] * ia) // 255
        i += 3


def ellipse(cx, cy, rx, ry, c, a=255):
    cx = int(cx * S); cy = int(cy * S); rx = int(rx * S); ry = int(ry * S)
    if rx <= 0 or ry <= 0:
        return
    for dy in range(-ry, ry + 1):
        t = dy / ry
        half = int(rx * math.sqrt(max(0.0, 1.0 - t * t)))
        if a >= 255:
            hspan(cy + dy, cx - half, cx + half, c)
        else:
            hspan_blend(cy + dy, cx - half, cx + half, c, a)


def soft_ellipse(cx, cy, rx, ry, c, peak_a, steps=18):
    """Layered ellipses faking a soft falloff (peak_a at centre)."""
    for k in range(steps, 0, -1):
        f = k / steps
        a = int(peak_a * 0.16 * (1.0 - f) ** 1.3) + 2
        a = min(255, max(2, a))
        ellipse(cx, cy, rx * f, ry * f, c, a)


def circle(cx, cy, r, c, a=255):
    ellipse(cx, cy, r, r, c, a)


def line(x0, y0, x1, y1, c, a=255, wdt=1.0):
    x0 *= S; y0 *= S; x1 *= S; y1 *= S
    dist = max(abs(x1 - x0), abs(y1 - y0), 1.0)
    steps = int(dist) + 1
    r = max(1, int(wdt * S / 2))
    for k in range(steps + 1):
        t = k / steps
        x = int(x0 + (x1 - x0) * t); y = int(y0 + (y1 - y0) * t)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r + r:
                    if a >= 255:
                        put(x + dx, y + dy, c)
                    else:
                        blend(x + dx, y + dy, c, a)


def curve(p0, p1, p2, c, a=255, wdt=1.0):
    """Quadratic bezier stroke."""
    prev = None
    for k in range(41):
        t = k / 40.0
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        if prev is not None:
            line(prev[0], prev[1], x, y, c, a, wdt)
        prev = (x, y)


def thick_path(pts, r0, r1, c, a=255):
    """Circles along a polyline with tapering radius."""
    total = 0.0
    segs = []
    for i in range(len(pts) - 1):
        d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        segs.append(d); total += d
    done = 0.0
    for i, d in enumerate(segs):
        n = max(2, int(d / 4))
        for k in range(n + 1):
            t = k / n
            x = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t
            y = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t
            gt = (done + d * t) / total if total else 0
            ellipse(x, y, r0 + (r1 - r0) * gt, r0 + (r1 - r0) * gt, c, a)
        done += d


def fur_strokes(cx, cy, rx, ry, count, c_dark, c_light, ang_base, ang_spread,
                length=9.0, a_lo=14, a_hi=34, clip=None):
    for _ in range(count):
        ang = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = cx + math.cos(ang) * rx * rr
        y = cy + math.sin(ang) * ry * rr
        if clip is not None and not clip(x, y):
            continue
        a_ang = ang_base + rng.uniform(-ang_spread, ang_spread)
        ln = length * rng.uniform(0.6, 1.3)
        c = c_dark if rng.random() < 0.5 else c_light
        line(x, y, x + math.cos(a_ang) * ln, y + math.sin(a_ang) * ln,
             c, rng.randint(a_lo, a_hi), 1.1)


# ---------------------------------------------------------------- palette
CREAM = (248, 236, 214)
CREAM_SH = (232, 211, 176)
CREAM_DK = (214, 188, 148)
WHITE_F = (255, 250, 240)
GINGER = (233, 152, 74)
GINGER_DK = (201, 118, 48)
GINGER_LT = (246, 185, 110)
PINK = (244, 141, 162)
PINK_DK = (222, 104, 132)
BROWN = (94, 58, 36)

# ---------------------------------------------------------------- background
def background():
    top = (246, 226, 196)
    mid = (238, 210, 172)
    bot = (214, 172, 128)
    for y in range(H):
        t = y / H
        c = mix(top, mid, t * 1.6) if t < 0.62 else mix(mid, bot, (t - 0.62) / 0.38)
        hspan(y, 0, W - 1, c)
    # window glow top-left
    soft_ellipse(150, 120, 340, 260, (255, 244, 214), 90, 8)
    # plant blob top-left, very soft green
    soft_ellipse(90, 210, 150, 190, (150, 168, 118), 60, 7)
    soft_ellipse(170, 130, 110, 130, (168, 184, 130), 55, 7)
    # fairy-light bokeh
    for (bx, by, br, bc) in [(120, 330, 26, (255, 226, 160)), (905, 150, 20, (255, 230, 170)),
                             (850, 90, 13, (255, 218, 150)), (60, 520, 16, (255, 228, 165)),
                             (955, 420, 24, (255, 224, 158)), (700, 70, 12, (255, 232, 175)),
                             (300, 80, 14, (255, 230, 172)), (960, 620, 15, (255, 226, 162))]:
        soft_ellipse(bx, by, br, br, bc, 70, 5)
        circle(bx, by, br * 0.35, (255, 244, 205), 90)
    # vignette: darken edges with layered translucent bands
    for k in range(10):
        a = 5
        d = k * 14
        ellipse(512, 500, 560 - d, 560 - d, (120, 84, 48), 0)  # no-op guard
    # floor band
    for y in range(int(838 * S), H):
        t = (y / S - 838) / 186.0
        hspan(y, 0, W - 1, mix((196, 148, 102), (160, 112, 70), t))
    for px in (90, 300, 520, 740, 950):
        line(px, 845, px - 30, 1024, (150, 104, 64), 60, 2.0)
    line(0, 838, 1024, 838, (170, 122, 78), 120, 2.0)


def rug():
    soft_ellipse(512, 812, 480, 165, (120, 78, 52), 80, 6)   # contact shade
    ellipse(512, 795, 465, 152, (232, 186, 170))
    ellipse(512, 788, 430, 138, (238, 198, 182))
    ellipse(512, 782, 380, 120, (244, 208, 194))
    # soft fold shading arcs
    for (fx, fy, frx, fry) in [(300, 830, 180, 40), (720, 845, 200, 44), (520, 875, 260, 40)]:
        soft_ellipse(fx, fy, frx, fry, (206, 150, 138), 55, 5)
    # fringe ticks around rim
    for k in range(90):
        ang = math.pi * (0.06 + 0.88 * k / 89)
        x = 512 + math.cos(ang) * 462
        y = 795 + math.sin(ang) * 150
        line(x, y, x + math.cos(ang) * 12, y + math.sin(ang) * 7, (226, 176, 160), 130, 1.6)


def shadow_under():
    soft_ellipse(500, 770, 330, 90, (150, 102, 78), 95, 7)
    soft_ellipse(715, 700, 90, 40, (150, 102, 78), 60, 5)


# ---------------------------------------------------------------- cat parts
def tail():
    # smooth arc tail curling around the right side, striped tip in front
    soft_ellipse(795, 858, 95, 24, (150, 102, 78), 60, 10)
    pts = []
    for k in range(13):
        t = k / 12.0
        ang = -0.9 + t * 2.5
        pts.append((700 + math.cos(ang) * 135, 770 + math.sin(ang) * 95))
    thick_path(pts, 32, 23, CREAM_SH)
    thick_path(pts, 26, 19, CREAM)
    # two broad ginger bands + ginger tip, following the arc
    for (sx, sy, ang) in [(832, 812, 0.7), (812, 848, 1.15)]:
        for k in range(15):
            t = (k - 7) / 7.0
            x = sx + math.cos(ang + math.pi / 2) * t * 19
            y = sy + math.sin(ang + math.pi / 2) * t * 19
            ellipse(x, y, 8.5, 8.5, GINGER, 230)
    ellipse(770, 862, 19, 14, GINGER, 215)
    fur_strokes(810, 805, 62, 58, 220, CREAM_DK, WHITE_F, 0.6, 0.7, 7)


def body():
    ellipse(485, 745, 330, 160, CREAM_SH)
    ellipse(485, 733, 320, 154, CREAM)
    # ginger saddle patch high on the back, mostly tucked behind head/arm
    ellipse(680, 615, 90, 44, GINGER)
    for k in range(28):
        ang = rng.uniform(0, math.tau)
        x = 680 + math.cos(ang) * 90; y = 615 + math.sin(ang) * 44
        ellipse(x, y, rng.uniform(8, 18), rng.uniform(5, 11), GINGER)
    # soft chest fluff under the chin (toned, not a white bib)
    ellipse(445, 705, 112, 78, (252, 244, 228))
    fur_strokes(485, 740, 300, 135, 1300, CREAM_DK, WHITE_F, math.pi / 2, 0.5, 9)
    fur_strokes(680, 615, 80, 38, 240, GINGER_DK, GINGER_LT, math.pi / 2, 0.5, 8)


def hind_paw():
    ellipse(185, 795, 78, 52, CREAM_SH)
    ellipse(182, 788, 74, 48, CREAM)
    for (bx, by, br) in [(150, 772, 13), (178, 764, 14), (206, 770, 13), (182, 792, 17)]:
        ellipse(bx, by, br, br * 0.82, PINK)
        ellipse(bx - 3, by - 4, br * 0.4, br * 0.3, (255, 196, 208), 160)


def folded_paw():
    # left front paw tucked under the chin, toes forward, angled
    soft_ellipse(340, 738, 64, 18, CREAM_DK, 60, 10)
    ellipse(341, 716, 56, 31, CREAM_SH)
    ellipse(340, 712, 55, 30, CREAM)
    ellipse(322, 706, 30, 20, CREAM)
    for tx in (318, 340, 362):
        curve((tx, 726), (tx - 1, 734), (tx - 3, 740), (172, 142, 104), 170, 1.9)
    fur_strokes(338, 710, 46, 23, 240, CREAM_DK, WHITE_F, 0.2, 0.5, 6)


def raised_paw():
    # arm rises with a soft elbow bend from the right shoulder
    thick_path([(650, 685), (692, 600), (718, 505), (733, 415)], 43, 35, CREAM_SH)
    thick_path([(652, 681), (694, 598), (720, 505), (735, 418)], 36, 29, CREAM)
    # soft inner-edge shading so the arm reads round, not flat
    soft_ellipse(700, 580, 20, 95, CREAM_DK, 55, 10)
    # faint warm shading patch along the forearm (kept subtle)
    soft_ellipse(722, 548, 16, 36, GINGER_LT, 70, 10)
    # paw at the bubble's lower-left rim, pad partly toward viewer
    ellipse(742, 372, 46, 42, CREAM)
    ellipse(742, 368, 42, 38, WHITE_F)
    for (bx, by, br) in [(718, 352, 10), (740, 344, 11), (762, 352, 10), (742, 374, 14)]:
        ellipse(bx, by, br, br * 0.85, PINK)
        ellipse(bx - 3, by - 4, br * 0.4, br * 0.3, (255, 198, 210), 170)
    fur_strokes(725, 500, 30, 85, 280, CREAM_DK, WHITE_F, -1.2, 0.4, 7)
    # warm rim light on the outer edge of arm and paw
    curve((692, 660), (738, 555), (766, 440), (255, 214, 150), 85, 2.4)
    curve((766, 440), (782, 398), (772, 362), (255, 214, 150), 85, 2.4)


def _tri(cx, cy_base, half_base, height, lean, c):
    rows = int(height * S)
    for r in range(rows + 1):
        t = r / rows
        y = cy_base - t * height
        half = half_base * (1 - t) + 3
        xc = cx + lean * 10 * t
        hspan(int(y * S), int((xc - half) * S), int((xc + half) * S), c)


def ears():
    for (cx, cy, lean) in [(274, 258, -1), (654, 232, 1)]:
        _tri(cx, cy + 70, 80, 126, lean, GINGER_DK)
        _tri(cx, cy + 64, 74, 118, lean, GINGER)
        # inner ear: smaller, rounded, set lower
        _tri(cx, cy + 38, 36, 72, lean, (248, 172, 188))
        ellipse(cx, cy + 14, 24, 21, (250, 190, 202))
        fur_strokes(cx, cy + 12, 46, 42, 110, GINGER_DK, GINGER_LT, -math.pi / 2, 0.4, 7)


def head():
    cx, cy, rx, ry = 462, 428, 268, 238
    ellipse(cx, cy + 8, rx, ry, CREAM_SH)
    ellipse(cx, cy, rx, ry, CREAM)
    # fluffy cheek tufts (zigzag widening at lower sides)
    for side in (-1, 1):
        for k in range(9):
            t = k / 8.0
            x = cx + side * (rx - 16 - t * 55)
            y = cy + 55 + t * 140
            ellipse(x, y, 32 - t * 8, 20, CREAM)
    # ginger forehead cap: asymmetric, high, edge broken by cream tufts
    ellipse(cx - 18, cy - 186, 178, 76, GINGER)
    ellipse(cx + 92, cy - 172, 110, 62, GINGER)
    for k in range(44):
        t = k / 43.0
        x = cx - 185 + t * 380
        depth = 18 + 18 * math.sin(t * math.pi * 4.3 + 0.7) + rng.uniform(-6, 12)
        ellipse(x, cy - 132 + depth * 0.35, rng.uniform(12, 23), depth, GINGER)
    # irregular ginger fur drips of very uneven length break the cap edge
    for k in range(30):
        t = k / 29.0
        x = cx - 178 + t * 365 + rng.uniform(-5, 5)
        ln = rng.uniform(4, 26) * (0.5 + 0.5 * abs(math.sin(t * math.pi * 2.7)))
        line(x, cy - 126, x + rng.uniform(-3, 3), cy - 126 + ln, GINGER, 205, 2.6)
    fur_strokes(cx, cy - 128, 185, 16, 260, GINGER_DK, GINGER_LT, math.pi / 2, 0.35, 7)
    # short broken tabby lines on forehead
    for (tx, ty, ln) in [(398, 300, 24), (448, 290, 28), (500, 294, 24), (544, 304, 20), (426, 320, 16), (524, 318, 16)]:
        line(tx, ty, tx + 3, ty + ln, GINGER_DK, 100, 2.4)
    # chin fluff tufts soften the head/body boundary
    for k in range(16):
        t = k / 15.0
        x = cx - 150 + t * 300
        y = cy + 218 + 14 * math.sin(t * math.pi)
        ellipse(x, y, rng.uniform(14, 22), rng.uniform(9, 14), CREAM)
    # chin/jaw soft shadow (very faint, no visible edge)
    soft_ellipse(cx, cy + 232, 140, 30, CREAM_DK, 32, 14)
    # fur texture: cheeks flow down, forehead spreads, chin down
    fur_strokes(cx - 150, cy + 90, 130, 120, 900, CREAM_DK, WHITE_F, math.pi / 2 + 0.25, 0.35, 9)
    fur_strokes(cx + 155, cy + 90, 130, 120, 900, CREAM_DK, WHITE_F, math.pi / 2 - 0.25, 0.35, 9)
    fur_strokes(cx, cy - 150, 220, 80, 700, GINGER_DK, GINGER_LT, -math.pi / 2, 0.6, 8)
    fur_strokes(cx, cy + 170, 150, 70, 500, CREAM_DK, WHITE_F, math.pi / 2, 0.4, 8)
    # warm rim light right edge
    curve((cx + 250, cy - 120), (cx + 292, cy + 10), (cx + 235, cy + 150), (255, 214, 150), 80, 2.6)


def blush():
    soft_ellipse(298, 532, 58, 32, (246, 168, 178), 95)
    soft_ellipse(628, 520, 58, 32, (246, 168, 178), 95)


def eye(cx, cy, gaze_dx, gaze_dy):
    rx, ry = 60, 76
    # sclera hint at lower inner side
    ellipse(cx, cy, rx + 5, ry + 5, (255, 252, 246))
    # iris radial gradient: concentric ellipses
    for k in range(24, 0, -1):
        f = k / 24.0
        c = mix((246, 207, 107), (150, 88, 26), f ** 0.8)
        ellipse(cx + gaze_dx * 0.35, cy + gaze_dy * 0.35, rx * f, ry * f, c)
    # radial fibres (kept faint so the iris reads glossy, not spiky)
    for k in range(55):
        ang = rng.uniform(0, math.tau)
        r0 = rng.uniform(0.45, 0.6); r1 = rng.uniform(0.78, 0.95)
        x0 = cx + gaze_dx * 0.35 + math.cos(ang) * rx * r0
        y0 = cy + gaze_dy * 0.35 + math.sin(ang) * ry * r0
        x1 = cx + gaze_dx * 0.35 + math.cos(ang) * rx * r1
        y1 = cy + gaze_dy * 0.35 + math.sin(ang) * ry * r1
        line(x0, y0, x1, y1, (255, 226, 140) if rng.random() < 0.5 else (140, 82, 24),
             rng.randint(22, 48), 1.0)
    # limbal ring
    for k in range(140):
        ang = k / 140 * math.tau
        x = cx + gaze_dx * 0.35 + math.cos(ang) * rx * 0.97
        y = cy + gaze_dy * 0.35 + math.sin(ang) * ry * 0.97
        ellipse(x, y, 3.2, 3.2, (92, 52, 20), 200)
    # pupil (big, shifted toward bubble: up-right)
    px, py = cx + gaze_dx, cy + gaze_dy
    ellipse(px, py, 27, 34, (26, 18, 14))
    # upper eyelid soft brown band
    for k in range(60):
        ang = math.pi * (1.05 + 0.9 * k / 59)
        x = cx + math.cos(ang) * (rx + 4)
        y = cy + math.sin(ang) * (ry + 4)
        ellipse(x, y, 4.2, 3.0, (150, 104, 66), 130)
    # tiny lashes at outer corner
    side = -1 if cx < 470 else 1
    for k in range(3):
        lx = cx + side * (rx - 4 - k * 7); ly = cy - ry + 22 + k * 9
        line(lx, ly, lx + side * 9, ly - 7, (120, 80, 50), 170, 1.8)
    # highlights: big + small
    ellipse(px - 13, py - 16, 13, 15, (255, 255, 255))
    circle(px + 10, py + 12, 5, (255, 255, 255), 230)
    circle(px - 20, py + 6, 3, (255, 246, 220), 180)


def nose_mouth():
    # nose: rounded pink
    ellipse(464, 526, 30, 21, PINK_DK)
    ellipse(464, 522, 28, 19, PINK)
    ellipse(454, 516, 8, 5, (255, 205, 216), 200)
    line(464, 542, 464, 554, PINK_DK, 160, 2.0)
    # small open 'o' mouth with tongue
    ellipse(464, 572, 17, 20, (122, 62, 58))
    ellipse(464, 578, 12, 12, (246, 150, 168))
    ellipse(464, 572, 15, 17, (140, 72, 66))
    ellipse(464, 580, 10, 9, (248, 158, 174))
    line(464, 572, 464, 586, PINK_DK, 120, 1.4)
    # whiskers
    for (sx, sy, mx, my, ex, ey) in [
            (422, 528, 332, 516, 230, 500), (424, 544, 330, 544, 224, 548),
            (426, 558, 338, 572, 244, 594), (506, 520, 592, 500, 682, 476),
            (506, 536, 596, 530, 688, 528), (504, 550, 586, 562, 672, 580)]:
        curve((sx, sy), (mx, my), (ex, ey), (255, 255, 255), 200, 1.7)


def bubble(cx, cy, r, main=True):
    # faint translucent fill
    ellipse(cx, cy, r, r, (255, 255, 255), 26)
    ellipse(cx, cy, r * 0.82, r * 0.82, (235, 246, 255), 16)
    # iridescent rim: continuous hue ring
    hues = [(255, 170, 200), (255, 214, 150), (190, 240, 190), (160, 220, 255),
            (200, 180, 255), (255, 180, 220)]
    n = max(160, int(r * 3.2))
    for k in range(n):
        ang = k / n * math.tau
        c = hues[int((k / n) * len(hues) * 2) % len(hues)]
        x = cx + math.cos(ang) * r; y = cy + math.sin(ang) * r
        ellipse(x, y, 3.6, 3.6, c, 200)
        x2 = cx + math.cos(ang) * r * 0.93; y2 = cy + math.sin(ang) * r * 0.93
        ellipse(x2, y2, 2.4, 2.4, c, 100)
    # soft inner sheen sweeping the lower half
    soft_ellipse(cx + r * 0.25, cy + r * 0.45, r * 0.55, r * 0.3, (200, 225, 255), 60, 10)
    # curved white highlight top-left
    for k in range(26):
        ang = math.pi * (0.95 + 0.55 * k / 25)
        x = cx + math.cos(ang) * r * 0.68; y = cy + math.sin(ang) * r * 0.68
        ellipse(x, y, 5.5, 3.2, (255, 255, 255), 235)
    circle(cx - r * 0.38, cy - r * 0.42, r * 0.09, (255, 255, 255), 240)
    # small secondary glint bottom-right
    for k in range(12):
        ang = math.pi * (0.15 + 0.3 * k / 11)
        x = cx + math.cos(ang) * r * 0.8; y = cy + math.sin(ang) * r * 0.8
        ellipse(x, y, 3.4, 2.2, (255, 240, 250), 130)


def bubbles():
    bubble(802, 272, 94)
    bubble(668, 158, 29)
    bubble(912, 412, 23)
    bubble(888, 172, 16)
    bubble(598, 196, 12)


# ---------------------------------------------------------------- output
def downsample_and_write(path):
    out = bytearray(1024 * 1024 * 3)
    src = buf
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + x * 6; i1 = r1 + x * 6
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
            o += 3
    raw = bytearray()
    stride = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += out[y * stride:(y + 1) * stride]
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    background()
    rug()
    shadow_under()
    body()
    tail()
    hind_paw()
    ears()
    head()
    folded_paw()
    blush()
    eye(380, 452, 18, -20)
    eye(568, 442, 18, -20)
    nose_mouth()
    raised_paw()
    bubbles()
    out = os.environ.get("ENTRY_OUT", "")
    if out:
        downsample_and_write(out)
        return
    try:
        os.makedirs("/output", exist_ok=True)
        downsample_and_write("/output/entry.png")
    except OSError:
        downsample_and_write("./entry.png")


if __name__ == "__main__":
    main()
