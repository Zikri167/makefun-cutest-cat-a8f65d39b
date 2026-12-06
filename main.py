#!/usr/bin/env python3
"""Cutest Cat Photo Contest entry: procedural kitten illustration.

Pure stdlib. Renders at 2x supersampling, box-downsamples to 1024x1024,
writes a deterministic PNG via a hand-written encoder (zlib + struct).
"""
import math
import os
import random
import struct
import zlib

W = 1024
SS = 2
SW = W * SS
canvas = bytearray(SW * SW * 3)
rng = random.Random(20261207)


def C(h):
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))


def lerp3(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def span(y, x0, x1, col):
    if x1 <= x0 or y < 0 or y >= SW:
        return
    x0 = clamp(x0, 0, SW)
    x1 = clamp(x1, 0, SW)
    if x1 <= x0:
        return
    i = (y * SW + x0) * 3
    canvas[i:i + (x1 - x0) * 3] = bytes(col) * (x1 - x0)


def ellipse(cx, cy, rx, ry, col):
    cx *= SS; cy *= SS; rx *= SS; ry *= SS
    y0 = int(cy - ry); y1 = int(cy + ry) + 1
    for y in range(y0, y1):
        dy = (y - cy) / ry
        if dy < -1.0 or dy > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - dy * dy)
        span(y, int(cx - dx), int(cx + dx) + 1, col)


def ellipse_vgrad(cx, cy, rx, ry, ctop, cbot):
    cx *= SS; cy *= SS; rx *= SS; ry *= SS
    y0 = int(cy - ry); y1 = int(cy + ry) + 1
    for y in range(y0, y1):
        dy = (y - cy) / ry
        if dy < -1.0 or dy > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - dy * dy)
        t = (dy + 1.0) * 0.5
        span(y, int(cx - dx), int(cx + dx) + 1, lerp3(ctop, cbot, t))


def ellipse_clip(cx, cy, rx, ry, col, clip):
    ccx, ccy, crx, cry = clip
    cx *= SS; cy *= SS; rx *= SS; ry *= SS
    ccx *= SS; ccy *= SS; crx *= SS; cry *= SS
    y0 = int(max(cy - ry, ccy - cry)); y1 = int(min(cy + ry, ccy + cry)) + 1
    for y in range(y0, y1):
        dy = (y - cy) / ry
        cdy = (y - ccy) / cry
        if dy < -1.0 or dy > 1.0 or cdy < -1.0 or cdy > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - dy * dy)
        cdx = crx * math.sqrt(1.0 - cdy * cdy)
        span(y, int(max(cx - dx, ccx - cdx)), int(min(cx + dx, ccx + cdx)) + 1, col)


def ellipse_soft(cx, cy, rx, ry, col, alpha):
    cx *= SS; cy *= SS; rx *= SS; ry *= SS
    r, g, b = col
    x0 = int(cx - rx); x1 = int(cx + rx) + 1
    y0 = int(cy - ry); y1 = int(cy + ry) + 1
    for y in range(y0, y1):
        if y < 0 or y >= SW:
            continue
        dy = (y - cy) / ry
        row = y * SW * 3
        for x in range(x0, x1):
            if x < 0 or x >= SW:
                continue
            dx = (x - cx) / rx
            d = dx * dx + dy * dy
            if d >= 1.0:
                continue
            s = 1.0 - d
            a = alpha * s * math.sqrt(s)
            i = row + x * 3
            canvas[i] = int(canvas[i] * (1.0 - a) + r * a)
            canvas[i + 1] = int(canvas[i + 1] * (1.0 - a) + g * a)
            canvas[i + 2] = int(canvas[i + 2] * (1.0 - a) + b * a)


def ellipse_radial(cx, cy, rx, ry, c_center, c_edge):
    cx *= SS; cy *= SS; rx *= SS; ry *= SS
    x0 = int(cx - rx); x1 = int(cx + rx) + 1
    y0 = int(cy - ry); y1 = int(cy + ry) + 1
    for y in range(y0, y1):
        if y < 0 or y >= SW:
            continue
        dy = (y - cy) / ry
        row = y * SW * 3
        for x in range(x0, x1):
            if x < 0 or x >= SW:
                continue
            dx = (x - cx) / rx
            d = dx * dx + dy * dy
            if d > 1.0:
                continue
            t = math.sqrt(d)
            col = lerp3(c_center, c_edge, t ** 0.85)
            i = row + x * 3
            canvas[i] = col[0]; canvas[i + 1] = col[1]; canvas[i + 2] = col[2]


def ellipse_rot(cx, cy, rx, ry, ang, col):
    ca = math.cos(ang); sa = math.sin(ang)
    ext = rx + ry
    x0 = int((cx - ext) * SS); x1 = int((cx + ext) * SS) + 1
    y0 = int((cy - ext) * SS); y1 = int((cy + ext) * SS) + 1
    ccx = cx * SS; ccy = cy * SS; rrx = rx * SS; rry = ry * SS
    cb = bytes(col)
    for y in range(y0, y1):
        if y < 0 or y >= SW:
            continue
        row = y * SW * 3
        for x in range(x0, x1):
            if x < 0 or x >= SW:
                continue
            px = x - ccx; py = y - ccy
            lx = px * ca + py * sa
            ly = -px * sa + py * ca
            if (lx / rrx) ** 2 + (ly / rry) ** 2 <= 1.0:
                i = row + x * 3
                canvas[i:i + 3] = cb


def polygon(pts, col):
    sp = [(x * SS, y * SS) for (x, y) in pts]
    ys = [p[1] for p in sp]
    y0 = int(min(ys)); y1 = int(max(ys)) + 1
    n = len(sp)
    for y in range(y0, y1):
        yy = y + 0.5
        xs = []
        for k in range(n):
            x1, yy1 = sp[k]
            x2, yy2 = sp[(k + 1) % n]
            if (yy1 <= yy < yy2) or (yy2 <= yy < yy1):
                xs.append(x1 + (yy - yy1) * (x2 - x1) / (yy2 - yy1))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            span(y, int(xs[k]), int(xs[k + 1]) + 1, col)


def stamp(cx, cy, rx, ry, col):
    ellipse(cx, cy, rx, ry, col)


def quad_stamps(p0, p1, p2, rx, ry, col, step=2.2):
    approx = (math.hypot(p1[0] - p0[0], p1[1] - p0[1]) +
              math.hypot(p2[0] - p1[0], p2[1] - p1[1]))
    n = max(2, int(approx / step))
    for k in range(n + 1):
        t = k / n
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        stamp(x, y, rx, ry, col)


def line_stamps(p0, p1, rx, ry, col, step=2.2):
    quad_stamps(p0, ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5), p1,
                rx, ry, col, step)


def arc_stamps(cx, cy, rx, ry, a0, a1, wr, col, step=0.045):
    n = max(2, int(abs(a1 - a0) / step))
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        stamp(cx + rx * math.cos(a), cy + ry * math.sin(a), wr, wr, col)


def rot_pt(p, center, ang):
    ca = math.cos(ang); sa = math.sin(ang)
    x = p[0] - center[0]; y = p[1] - center[1]
    return (center[0] + x * ca - y * sa, center[1] + x * sa + y * ca)


def quad_pts(p0, p1, p2, n=14):
    pts = []
    for k in range(n + 1):
        t = k / n
        u = 1.0 - t
        pts.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return pts


def fur_stroke(p0, p1, p2, col):
    quad_stamps(p0, p1, p2, 1.45, 1.0, col, step=1.9)


# ---------------------------------------------------------------- palette
CREAM_HI = C("#FFFBF1")
CREAM = C("#FFF3DE")
CREAM_MID = C("#FBEED3")
CREAM_SH = C("#F0D3AC")
CREAM_DK = C("#E3BE8F")
GINGER = C("#F5A54A")
GINGER_LT = C("#F9BE74")
GINGER_DK = C("#DE8434")
GINGER_XDK = C("#C96F24")
PINK = C("#F78FA7")
PINK_LT = C("#FBB3C6")
PINK_DK = C("#E56B8C")
BROWN_LINE = C("#8A4B3A")

HC = (502.0, 398.0)          # head centre
HRX, HRY = 272.0, 256.0
TILT = -0.12
HEAD_CLIP = (HC[0], HC[1], HRX, HRY)


def L(lx, ly):
    """head-local -> global (tilted)"""
    return rot_pt((HC[0] + lx, HC[1] + ly), HC, TILT)


def draw_background():
    top = C("#FFF8EC"); mid = C("#FFE9C9"); low = C("#FFDFB4")
    floor_hi = C("#D99A63"); floor_lo = C("#B3773F")
    for y in range(SW):
        fy = y / SS
        if fy < 830:
            t = fy / 830.0
            col = lerp3(top, mid, t * 1.6) if t < 0.625 else lerp3(mid, low, (t - 0.625) / 0.375)
        elif fy < 905:
            col = lerp3(low, floor_hi, (fy - 830) / 75.0)
        else:
            col = lerp3(floor_hi, floor_lo, (fy - 905) / 119.0)
        span(y, 0, SW, col)
    # bokeh
    bokeh = [(120, 120, 55), (252, 68, 34), (882, 430, 48), (92, 425, 40),
             (958, 118, 30), (178, 302, 27), (925, 565, 36), (58, 650, 30),
             (700, 60, 26), (330, 150, 22)]
    for (x, y, r) in bokeh:
        ellipse_soft(x, y, r, r, C("#FFFFFF"), 0.22)
        ellipse_soft(x, y, r * 0.62, r * 0.62, C("#FFDCA6"), 0.14)
    # carpet
    ellipse(512, 908, 372, 72, C("#F2A9BC"))
    ellipse(512, 902, 330, 58, C("#F7BCCB"))
    ellipse(512, 898, 250, 40, C("#FBD0DA"))
    # contact shadow under basket
    ellipse_soft(505, 952, 335, 52, C("#7A4A26"), 0.34)


def draw_tail():
    # shadow
    ellipse_soft(215, 905, 95, 26, C("#7A4A26"), 0.22)
    path = [(300, 912), (222, 872), (188, 782), (198, 700), (228, 642)]
    # thick tapered stamps along path
    pts = []
    for k in range(len(path) - 1):
        p0 = path[k]; p1 = path[k + 1]
        n = 16
        for j in range(n):
            t = j / n
            pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    pts.append(path[-1])
    total = len(pts)
    for idx, (x, y) in enumerate(pts):
        f = idx / total
        r = 41 - 14 * f
        col = GINGER if f < 0.93 else CREAM
        stamp(x, y, r, r * 0.94, col)
    # stripes
    for f in (0.28, 0.46, 0.64):
        c = int(f * (total - 1))
        for j in range(c - 4, c + 5):
            if 0 <= j < total:
                x, y = pts[j]
                r = 41 - 14 * (j / total)
                stamp(x, y, r * 0.97, r * 0.9, GINGER_XDK)
    # tail fur
    for _ in range(110):
        idx = rng.randrange(total)
        x, y = pts[idx]
        x += rng.uniform(-14, 14); y += rng.uniform(-12, 12)
        col = C("#FBC98A") if rng.random() < 0.55 else C("#F2A04A")
        fur_stroke((x, y), (x + rng.uniform(-3, 3), y + 5), (x + rng.uniform(-5, 5), y + 10), col)


def draw_body():
    ellipse_vgrad(505, 728, 232, 208, CREAM_HI, CREAM_SH)
    # side shading
    ellipse_clip(505 - 150, 760, 120, 160, CREAM_MID, (505, 728, 232, 208))
    ellipse_clip(505 + 150, 760, 120, 160, CREAM_MID, (505, 728, 232, 208))
    # chest fluff
    ellipse(505, 712, 132, 152, C("#FFFDF6"))
    # neck shadow under chin
    ellipse_soft(505, 648, 155, 46, C("#C99A63"), 0.30)
    # soft side shading for roundness
    ellipse_soft(322, 745, 62, 112, C("#E8C99A"), 0.26)
    ellipse_soft(688, 745, 62, 112, C("#E8C99A"), 0.26)
    # chest fur strokes (visible above basket rim)
    for _ in range(950):
        a = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = 505 + 215 * rr * math.cos(a)
        y = 728 + 195 * rr * math.sin(a)
        if y > 792:
            continue
        ln = rng.uniform(10, 18)
        dx = (x - 505) * 0.02 + rng.uniform(-2.0, 2.0)
        col = C("#FFFEFB") if rng.random() < 0.55 else C("#FDF3E0")
        if y > 730:
            col = C("#FDF3E0") if rng.random() < 0.6 else C("#F6E7CC")
        fur_stroke((x, y), (x + dx * 0.5, y + ln * 0.55),
                   (x + dx, y + ln), col)


def ear_polygon(side):
    """side: -1 viewer-left, +1 viewer-right. Returns global polygon pts."""
    s = side
    base_out = (s * 238, -88)
    tip = (s * 262, -332)
    base_in = (s * 88, -214)
    pts = []
    pts += quad_pts(base_out, (s * 282, -232), tip, 12)[:-1]
    pts += quad_pts(tip, (s * 172, -304), base_in, 12)[:-1]
    pts += quad_pts(base_in, (s * 176, -134), base_out, 10)[:-1]
    return [L(x, y) for (x, y) in pts]


def draw_ears():
    for side, outer, edge in ((-1, GINGER, GINGER_DK), (1, C("#F9E7C8"), CREAM_DK)):
        pts = ear_polygon(side)
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        outline = [(cx + (x - cx) * 1.045, cy + (y - cy) * 1.045) for (x, y) in pts]
        polygon(outline, edge)
        polygon(pts, outer)
        # inner ear: shrink outline toward centroid
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        inner = [(cx + (x - cx) * 0.52, cy + (y - cy) * 0.52 + 16) for (x, y) in pts]
        polygon(inner, PINK_LT)
        inner2 = [(cx + (x - cx) * 0.30, cy + (y - cy) * 0.30 + 22) for (x, y) in pts]
        polygon(inner2, PINK)
        # inner-ear fluff
        for _ in range(26):
            x = cx + rng.uniform(-26, 26)
            y = cy + rng.uniform(6, 46)
            fur_stroke((x, y), (x + rng.uniform(-3, 3), y - 6),
                       (x + rng.uniform(-5, 5), y - 12), C("#FFE9EF"))


def draw_head_base():
    ellipse_vgrad(HC[0], HC[1], HRX, HRY, CREAM_HI, C("#F6DFC0"))
    # soft bottom shading + top light
    ellipse_clip(HC[0], HC[1] + 150, 240, 140, CREAM_MID, HEAD_CLIP)
    ellipse_clip(HC[0], HC[1] - 150, 230, 130, C("#FFFEF9"), HEAD_CLIP)
    # cheek volume
    lc = L(-185, 95); rc = L(185, 95)
    ellipse_clip(lc[0], lc[1], 105, 95, C("#FFF6E6"), HEAD_CLIP)
    ellipse_clip(rc[0], rc[1], 105, 95, C("#FFF6E6"), HEAD_CLIP)
    # ginger cap + fringe (clipped to head)
    cap = L(-15, -185)
    ellipse_clip(cap[0], cap[1], 205, 105, GINGER, HEAD_CLIP)
    cap2 = L(-15, -205)
    ellipse_clip(cap2[0], cap2[1], 170, 80, GINGER_LT, HEAD_CLIP)
    for (fx, fy, fr) in FRINGE:
        p = L(fx, fy)
        ellipse_clip(p[0], p[1], fr, fr, GINGER, HEAD_CLIP)
    # ginger patch on viewer-right cheek edge
    gp = L(238, 55)
    ellipse_clip(gp[0], gp[1], 62, 85, GINGER_LT, HEAD_CLIP)
    gp2 = L(250, 40)
    ellipse_clip(gp2[0], gp2[1], 42, 60, GINGER, HEAD_CLIP)
    # tiny top tuft
    for (tx, ty, ta) in ((-16, -262, -0.5), (2, -270, 0.0), (20, -262, 0.5)):
        p = L(tx, ty)
        ellipse_rot(p[0], p[1], 9, 22, ta + TILT, GINGER_LT)
    # fluffy cheek silhouette + chin tuft
    for side in (-1, 1):
        for (ly, r) in ((66, 20), (112, 24), (158, 19)):
            p = L(side * 250, ly)
            ellipse(p[0], p[1], r, r * 0.82, C("#FFF6E6"))
    chin = L(0, 250)
    ellipse(chin[0], chin[1], 27, 15, C("#FFF6E6"))


FRINGE = [(-158, -100, 33), (-104, -92, 36), (-48, -100, 34),
          (8, -90, 37), (64, -100, 34), (118, -93, 35), (166, -102, 30)]


def draw_head_fur():
    # soft mottling first, so the coat has gentle tonal variation under the strands
    for _ in range(150):
        a = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random()) * 0.95
        lx = HRX * rr * math.cos(a)
        ly = HRY * rr * math.sin(a)
        p = L(lx, ly)
        r = rng.uniform(12, 26)
        in_cap = ((lx + 15) / 205.0) ** 2 + ((ly + 185) / 105.0) ** 2 < 1.15 and ly < -60
        in_fringe = any((lx - fx) ** 2 + (ly - fy) ** 2 < (fr + 6) ** 2
                        for (fx, fy, fr) in FRINGE)
        if in_cap or in_fringe:
            col = C("#FBC98A") if rng.random() < 0.5 else C("#EE9A3F")
        else:
            col = C("#FFFEFB") if rng.random() < 0.5 else C("#F6E7CC")
        ellipse_soft(p[0], p[1], r, r * 0.8, col, 0.12)
    for _ in range(4200):
        a = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random()) * 0.985
        lx = HRX * rr * math.cos(a)
        ly = HRY * rr * math.sin(a)
        p = L(lx, ly)
        # stroke direction: downward, fanning outward from the crown
        dx = lx * 0.022 + rng.uniform(-2.0, 2.0)
        ln = rng.uniform(14, 26)
        # ginger zone?
        in_cap = ((lx + 15) / 205.0) ** 2 + ((ly + 185) / 105.0) ** 2 < 1.15 and ly < -60
        in_fringe = any((lx - fx) ** 2 + (ly - fy) ** 2 < (fr + 6) ** 2
                        for (fx, fy, fr) in FRINGE)
        in_patch = ((lx - 238) / 70.0) ** 2 + ((ly - 55) / 95.0) ** 2 < 1.0
        if in_cap or in_fringe or in_patch:
            col = C("#FCD29A") if rng.random() < 0.5 else (C("#F9B968") if rng.random() < 0.8 else C("#F2A04A"))
        else:
            if ly < -40:
                col = C("#FFFEFB") if rng.random() < 0.6 else C("#FFF6E6")
            elif ly < 90:
                col = C("#FFF6E6") if rng.random() < 0.55 else C("#FDF3E0")
            else:
                col = C("#FDF3E0") if rng.random() < 0.55 else C("#F6E7CC")
        fur_stroke(p, (p[0] + dx * 0.5, p[1] + ln * 0.55),
                   (p[0] + dx, p[1] + ln), col)


def draw_eye(side):
    c = L(side * 108, -2)
    cx, cy = c
    # eyeliner rim
    ellipse(cx, cy, 66, 76, C("#2A3B36"))
    # iris radial
    ellipse_radial(cx, cy, 58, 68, C("#7FE3C8"), C("#177A6B"))
    # radial iris detail lines
    for k in range(56):
        a = (k / 56.0) * math.tau + rng.uniform(-0.03, 0.03)
        r0 = rng.uniform(0.40, 0.52)
        r1 = rng.uniform(0.86, 0.99)
        p0 = (cx + 58 * r0 * math.cos(a), cy + 68 * r0 * math.sin(a))
        p1 = (cx + 58 * r1 * math.cos(a), cy + 68 * r1 * math.sin(a))
        col = C("#0E5A4E") if k % 2 == 0 else C("#4FD8BC")
        line_stamps(p0, p1, 1.5, 1.5, col, step=3.0)
    # pupil
    ellipse(cx, cy + 2, 30, 40, C("#10151A"))
    ellipse(cx - 6, cy - 8, 12, 16, C("#1D2A33"))
    # catchlights
    ellipse(cx - 15, cy - 22, 13, 13, C("#FFFFFF"))
    ellipse(cx + 17, cy + 20, 6.5, 6.5, C("#FFFFFF"))
    ellipse(cx + 24, cy - 30, 3.5, 3.5, C("#FFFFFF"))
    # upper eyelid line + lashes
    arc_stamps(cx, cy, 66, 76, math.radians(195), math.radians(345), 3.4,
               C("#22322D"), step=0.03)
    outer = side
    for k, da in enumerate((-0.12, 0.05, 0.22)):
        a = math.radians(270) + outer * (1.15 + da)
        p0 = (cx + 64 * math.cos(a), cy + 74 * math.sin(a))
        p1 = (p0[0] + outer * (14 - k * 2), p0[1] - 9 + k * 3)
        line_stamps(p0, p1, 2.2, 2.2, C("#22322D"), step=2.0)


def draw_face():
    # muzzle
    mz = L(0, 108)
    ellipse_soft(mz[0], mz[1], 105, 66, C("#FFFDF8"), 0.85)
    # blush
    for side in (-1, 1):
        b = L(side * 172, 112)
        ellipse_soft(b[0], b[1], 62, 34, C("#F9A8B8"), 0.62)
        ellipse_soft(b[0], b[1], 36, 20, C("#F78FA7"), 0.45)
    draw_eye(-1)
    draw_eye(1)
    # nose: rounded triangle
    nc = L(0, 92)
    nose_pts = [L(-26, 82), L(26, 82), L(11, 108), L(-11, 108)]
    polygon(nose_pts, PINK_DK)
    nose_pts2 = [L(-24, 81), L(24, 81), L(9, 105), L(-9, 105)]
    polygon(nose_pts2, PINK)
    ellipse(nc[0], nc[1] - 7, 23, 10, PINK)
    ellipse(nc[0] - 8, nc[1] - 9, 7, 4, C("#FFD3DE"))
    n1 = L(-9, 90); n2 = L(9, 90)
    ellipse(n1[0], n1[1], 2.4, 1.8, PINK_DK)
    ellipse(n2[0], n2[1], 2.4, 1.8, PINK_DK)
    # philtrum
    p_top = L(0, 106); p_bot = L(0, 118)
    line_stamps(p_top, p_bot, 1.8, 1.8, BROWN_LINE, step=1.8)
    # mouth: two small arcs (omega)
    for side in (-1, 1):
        mc = L(side * 19, 118)
        arc_stamps(mc[0], mc[1], 19, 15, math.radians(8), math.radians(172),
                   2.6, BROWN_LINE, step=0.05)
    # blep tongue
    tc = L(0, 146)
    ellipse(tc[0], tc[1] + 3, 19, 24, PINK_DK)
    ellipse(tc[0], tc[1], 17, 22, C("#F79EBB"))
    ellipse(tc[0] - 5, tc[1] - 8, 5, 8, C("#FFC9D9"))
    line_stamps((tc[0], tc[1] - 12), (tc[0], tc[1] + 14), 1.3, 1.3,
                PINK_DK, step=2.0)
    # whiskers (shadow pass then white)
    for side in (-1, 1):
        o = L(side * 74, 100)
        ends = [(side * 238, 66), (side * 252, 106), (side * 238, 148)]
        ctrls = [(side * 170, 88), (side * 180, 112), (side * 170, 136)]
        for (e, ct) in zip(ends, ctrls):
            ep = L(e[0], e[1]); cp = L(ct[0], ct[1])
            quad_stamps((o[0], o[1] + 3), (cp[0], cp[1] + 3), (ep[0], ep[1] + 3),
                        1.6, 1.6, C("#C9AE8C"), step=3.0)
            quad_stamps(o, cp, ep, 1.0, 1.0, C("#FFFFFF"), step=3.0)


def basket_hw(y):
    """half width of basket body at 1024-space y (800..968)."""
    t = clamp((y - 800) / 168.0, 0.0, 1.0)
    hw = 298 - 62 * t
    if y > 928:
        f = (y - 928) / 40.0
        hw *= math.sqrt(max(0.05, 1.0 - f * f * 0.55))
    return hw


def draw_basket():
    cx = 505
    # basket opening: rim ring, dark depth crescent, body filling the opening
    ellipse(cx, 798, 310, 46, C("#96622F"))
    ellipse(cx, 794, 294, 40, C("#A8743C"))
    ellipse(cx, 788, 260, 32, C("#6E4525"))
    ellipse(cx, 795, 240, 34, CREAM_HI)
    for _ in range(170):
        a = rng.uniform(0, math.tau)
        rr = math.sqrt(rng.random())
        x = cx + 230 * rr * math.cos(a)
        y = 795 + 30 * rr * math.sin(a)
        ln = rng.uniform(7, 13)
        col = C("#FFFEFB") if rng.random() < 0.5 else C("#F3E2C4")
        fur_stroke((x, y), (x + rng.uniform(-2, 2), y + ln * 0.55),
                   (x + rng.uniform(-4, 4), y + ln), col)
    # body rows with weave bands
    band_h = 24
    y = 800
    band = 0
    while y < 968:
        y1 = min(968, y + band_h)
        base = C("#C08A52") if band % 2 == 0 else C("#A8743C")
        for yy in range(int(y * SS), int(y1 * SS)):
            fy = yy / SS
            hw = basket_hw(fy)
            span(yy, int((cx - hw) * SS), int((cx + hw) * SS), base)
        # vertical weave dashes
        off = 18 if band % 2 else 0
        x = cx - 300 + off
        while x < cx + 300:
            dash = C("#8A5A30") if band % 2 == 0 else C("#C9965E")
            for yy in range(int(y * SS), int(y1 * SS)):
                fy = yy / SS
                hw = basket_hw(fy)
                x0 = max(x, cx - hw); x1 = min(x + 17, cx + hw)
                if x1 > x0:
                    span(yy, int(x0 * SS), int(x1 * SS), dash)
            x += 36
        # band separator shadow line
        for yy in range(int(y1 * SS) - 3, int(y1 * SS)):
            fy = yy / SS
            hw = basket_hw(fy)
            span(yy, int((cx - hw) * SS), int((cx + hw) * SS), C("#7C5228"))
        y = y1
        band += 1
    # rim front band: rolled edge with light top and shadowed underside
    ellipse_clip(cx, 808, 308, 42, C("#96622F"), (cx, 834, 400, 58))
    ellipse_clip(cx, 814, 300, 36, C("#A8743C"), (cx, 838, 400, 54))
    arc_stamps(cx, 800, 303, 39, math.radians(12), math.radians(168), 4.2,
               C("#EFC287"), step=0.02)
    arc_stamps(cx, 812, 300, 40, math.radians(20), math.radians(160), 2.6,
               C("#7C5228"), step=0.02)
    # side shading
    ellipse_soft(cx - 270, 885, 55, 95, C("#6E4525"), 0.30)
    ellipse_soft(cx + 270, 885, 55, 95, C("#6E4525"), 0.30)
    ellipse_soft(cx, 812, 260, 20, C("#E8C08A"), 0.35)
    # left paw draped over the front rim, with a soft shadow on the weave
    ellipse_soft(332, 864, 46, 20, C("#6E4525"), 0.30)
    ellipse(332, 824, 42, 48, CREAM)
    ellipse(332, 812, 38, 41, CREAM_HI)
    ellipse_clip(332, 856, 39, 25, CREAM_MID, (332, 824, 42, 48))
    # toe bumps along the lower edge
    for dx in (-22, 0, 22):
        ellipse(332 + dx, 864, 13, 12, CREAM)
        ellipse(332 + dx, 861, 11, 10, CREAM_HI)
    for dx in (-11, 11):
        line_stamps((332 + dx, 846), (332 + dx, 864), 1.6, 1.6, CREAM_DK, step=2.0)
    # paw fur so it does not read as a plain egg
    for _ in range(60):
        x = 332 + rng.uniform(-34, 34)
        y = 824 + rng.uniform(-40, 34)
        if ((x - 332) / 42.0) ** 2 + ((y - 824) / 48.0) ** 2 > 0.9:
            continue
        fur_stroke((x, y), (x + rng.uniform(-2, 2), y + 4),
                   (x + rng.uniform(-4, 4), y + 9), C("#F3E2C4"))
    # pink ribbon bow
    ellipse_rot(468, 876, 36, 21, -0.35, PINK)
    ellipse_rot(542, 876, 36, 21, 0.35, PINK)
    ellipse_rot(468, 876, 24, 13, -0.35, PINK_LT)
    ellipse_rot(542, 876, 24, 13, 0.35, PINK_LT)
    polygon([(492, 890), (472, 928), (492, 920), (500, 932)], PINK)
    polygon([(518, 890), (538, 928), (518, 920), (510, 932)], PINK)
    ellipse(505, 878, 14, 14, C("#F2709C"))
    ellipse(500, 873, 5, 5, C("#FFD3DE"))


def draw_bubble(cx, cy, r, big=True):
    ccx = cx * SS; ccy = cy * SS; rr = r * SS
    x0 = int(ccx - rr); x1 = int(ccx + rr) + 1
    y0 = int(ccy - rr); y1 = int(ccy + rr) + 1
    pink = C("#FFC7E3"); cyan = C("#B8F1FF"); yel = C("#FFF3B8")
    for y in range(y0, y1):
        if y < 0 or y >= SW:
            continue
        dy = (y - ccy) / rr
        row = y * SW * 3
        for x in range(x0, x1):
            if x < 0 or x >= SW:
                continue
            dx = (x - ccx) / rr
            d = dx * dx + dy * dy
            if d > 1.0:
                continue
            t = math.sqrt(d)
            ang = math.atan2(dy, dx)
            m = 0.5 + 0.5 * math.sin(ang * 2.0 + t * 3.2)
            col = lerp3(cyan, pink, m) if m < 0.75 else lerp3(pink, yel, (m - 0.75) / 0.25)
            a = 0.14 + 0.22 * t
            if t > 0.93:
                a = 0.55
                col = lerp3(col, C("#FFFFFF"), 0.55)
            i = row + x * 3
            canvas[i] = int(canvas[i] * (1 - a) + col[0] * a)
            canvas[i + 1] = int(canvas[i + 1] * (1 - a) + col[1] * a)
            canvas[i + 2] = int(canvas[i + 2] * (1 - a) + col[2] * a)
    # highlight arc + dot
    arc_stamps(cx, cy, r * 0.74, r * 0.74, math.radians(-168), math.radians(-104),
               3.6 if big else 2.2, C("#FFFFFF"), step=0.03)
    ellipse(cx - r * 0.42, cy - r * 0.48, r * 0.10, r * 0.10, C("#FFFFFF"))


def sparkle(cx, cy, size):
    pts = []
    for k in range(8):
        a = k * math.pi / 4.0 - math.pi / 2.0
        r = size if k % 2 == 0 else size * 0.22
        if k % 4 == 2:
            r = size * 0.72
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    polygon(pts, C("#FFF6C9"))
    pts2 = [(cx + (x - cx) * 0.5, cy + (y - cy) * 0.5) for (x, y) in pts]
    polygon(pts2, C("#FFFFFF"))


def draw_raised_paw():
    # soft shadow the arm casts on the body and backdrop
    for (sx, sy) in ((712, 612), (740, 545), (762, 478), (780, 415)):
        ellipse_soft(sx + 18, sy + 10, 40, 40, C("#C99A63"), 0.16)
    # short, plump arm in two segments with a gentle elbow bend
    quad_stamps((676, 656), (724, 592), (752, 532), 43, 43, CREAM_MID, step=6.0)
    quad_stamps((752, 532), (772, 462), (782, 392), 38, 38, CREAM_MID, step=6.0)
    quad_stamps((668, 644), (718, 582), (748, 526), 41, 41, CREAM, step=6.0)
    quad_stamps((748, 526), (768, 458), (780, 386), 36, 36, CREAM, step=6.0)
    quad_stamps((676, 634), (722, 578), (750, 526), 26, 26, CREAM_HI, step=6.0)
    quad_stamps((750, 526), (768, 462), (778, 392), 23, 23, CREAM_HI, step=6.0)
    # paw pressing the bubble
    ellipse(782, 338, 57, 65, CREAM)
    ellipse(782, 329, 50, 57, CREAM_HI)
    ellipse_clip(782, 380, 50, 30, CREAM_MID, (782, 338, 57, 65))
    # beans on raised paw
    ellipse_radial(782, 352, 22, 18, PINK_LT, PINK)
    for dx in (-27, 0, 27):
        ellipse_radial(782 + dx, 313, 11, 14, PINK_LT, PINK)
    ellipse(776, 346, 6, 4, C("#FFD3DE"))
    # paw fur
    for _ in range(70):
        x = 782 + rng.uniform(-44, 44)
        y = 338 + rng.uniform(-52, 52)
        if ((x - 782) / 57.0) ** 2 + ((y - 338) / 65.0) ** 2 > 0.92:
            continue
        if abs(x - 782) < 32 and 294 < y < 376:
            continue
        fur_stroke((x, y), (x + rng.uniform(-2, 2), y + 4),
                   (x + rng.uniform(-4, 4), y + 9), C("#F3E2C4"))


def draw_foreground_paw():
    # soft shadow on carpet
    ellipse_soft(820, 958, 145, 30, C("#7A4A26"), 0.30)
    # arm reaching toward viewer, shaded so it reads as one limb with the paw
    quad_stamps((640, 824), (730, 848), (806, 864), 52, 46, CREAM_MID, step=7.0)
    quad_stamps((642, 808), (732, 832), (806, 850), 50, 44, CREAM, step=7.0)
    quad_stamps((676, 802), (744, 822), (798, 838), 16, 13, CREAM_HI, step=7.0)
    # arm fur + a soft shadow gap where the paw overlaps the arm
    for _ in range(80):
        t = rng.random()
        x = 660 + 130 * t + rng.uniform(-14, 14)
        y = 818 + 26 * t + rng.uniform(-20, 20)
        fur_stroke((x, y), (x + 4, y + 3), (x + 9, y + 6), C("#F3E2C4"))
    ellipse_soft(706, 864, 26, 56, C("#D9B57E"), 0.32)
    # big paw
    ellipse_vgrad(820, 862, 130, 104, CREAM_HI, C("#F3D9B8"))
    ellipse_clip(820, 942, 116, 40, C("#F3DDB6"), (820, 862, 130, 104))
    ellipse_clip(820, 800, 110, 50, C("#FFFEF9"), (820, 862, 130, 104))
    # toe beans
    ellipse_radial(820, 884, 51, 41, PINK_LT, PINK)
    ellipse(804, 868, 14, 9, C("#FFD3DE"))
    toes = [(-68, -54), (-25, -68), (23, -68), (66, -54)]
    for (dx, dy) in toes:
        ellipse_radial(820 + dx, 862 + dy, 20, 26, PINK_LT, PINK)
        ellipse(820 + dx - 6, 862 + dy - 9, 6, 8, C("#FFD3DE"))
    # toe separation arcs
    for dx in (-46, 0, 45):
        arc_stamps(820 + dx, 838, 12, 16, math.radians(200), math.radians(340),
                   1.8, CREAM_DK, step=0.06)
    # paw fur (top area, kept clear of every toe bean)
    bean_zones = [(820, 884, 62, 52)] + [(820 + dx, 862 + dy, 30, 36)
                                          for (dx, dy) in toes]
    for _ in range(170):
        x = 820 + rng.uniform(-118, 118)
        y = 862 + rng.uniform(-95, 30)
        if ((x - 820) / 130.0) ** 2 + ((y - 862) / 104.0) ** 2 > 0.94:
            continue
        if any(((x - bx) / brx) ** 2 + ((y - by) / bry) ** 2 < 1.0
               for (bx, by, brx, bry) in bean_zones):
            continue
        fur_stroke((x, y), (x + rng.uniform(-3, 3), y + 6),
                   (x + rng.uniform(-5, 5), y + 12), C("#F3E2C4"))


def render():
    draw_background()
    draw_tail()
    draw_body()
    # soft drop shadow so the cream head separates from the cream backdrop
    ellipse_soft(HC[0] + 8, HC[1] + 16, HRX + 18, HRY + 18, C("#EBC794"), 0.20)
    draw_ears()
    draw_head_base()
    draw_head_fur()
    draw_face()
    draw_basket()
    draw_bubble(852, 208, 102, big=True)
    draw_bubble(698, 118, 27, big=False)
    draw_bubble(938, 302, 21, big=False)
    draw_bubble(652, 212, 15, big=False)
    draw_bubble(908, 82, 17, big=False)
    draw_raised_paw()
    draw_foreground_paw()
    sparkle(758, 92, 17)
    sparkle(928, 208, 12)
    sparkle(688, 302, 10)
    sparkle(150, 178, 12)
    sparkle(952, 470, 9)


def downsample():
    out = bytearray(W * W * 3)
    src = canvas
    for oy in range(W):
        r0 = (oy * 2) * SW * 3
        r1 = (oy * 2 + 1) * SW * 3
        orow = oy * W * 3
        dyv = (oy - 511.5) / 760.0
        for ox in range(W):
            i0 = r0 + ox * 6
            i1 = r1 + ox * 6
            dxv = (ox - 511.5) / 760.0
            d2 = dxv * dxv + dyv * dyv
            f = 1.0
            if d2 > 0.45:
                f = 1.0 - 0.12 * min(1.0, (d2 - 0.45) / 0.75)
            o = orow + ox * 3
            out[o] = int((src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) * 0.25 * f)
            out[o + 1] = int((src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) * 0.25 * f)
            out[o + 2] = int((src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) * 0.25 * f)
    return out


def write_png(path, pixels):
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        row = pixels[y * stride:(y + 1) * stride]
        filt = bytearray(row)
        for i in range(3, stride):
            filt[i] = (row[i] - row[i - 3]) & 0xFF
        raw.append(1)
        raw += filt
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    render()
    pixels = downsample()
    path = None
    try:
        os.makedirs("/output", exist_ok=True)
        path = "/output/entry.png"
        size = write_png(path, pixels)
    except OSError:
        path = "entry.png"
        size = write_png(path, pixels)
    print("%s %d" % (path, size))


if __name__ == "__main__":
    main()
