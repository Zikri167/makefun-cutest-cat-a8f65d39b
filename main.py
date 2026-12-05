#!/usr/bin/env python3
"""Cutest Cat Photo Contest entry: a procedural kitten portrait.

Pure stdlib. Renders on a 2048 canvas, box-downsamples to 1024x1024,
writes a PNG. Deterministic (fixed seed, no clock, no network).
"""
import math
import os
import random
import struct
import zlib

S = 2            # supersample factor
W = 1024 * S
H = 1024 * S

buf = bytearray(W * H * 3)


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def smooth(a, b, x):
    t = clamp((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


def put(x, y, r, g, b, a):
    if a <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
        return
    i = (y * W + x) * 3
    if a >= 1.0:
        buf[i] = r
        buf[i + 1] = g
        buf[i + 2] = b
    else:
        ia = 1.0 - a
        buf[i] = int(buf[i] * ia + r * a)
        buf[i + 1] = int(buf[i + 1] * ia + g * a)
        buf[i + 2] = int(buf[i + 2] * ia + b * a)


def fill_bg():
    top = (255, 246, 231)
    mid = (255, 233, 205)
    bot = (255, 214, 181)
    for y in range(H):
        t = y / (H - 1)
        if t < 0.55:
            k = t / 0.55
            r = int(top[0] + (mid[0] - top[0]) * k)
            g = int(top[1] + (mid[1] - top[1]) * k)
            b = int(top[2] + (mid[2] - top[2]) * k)
        else:
            k = (t - 0.55) / 0.45
            r = int(mid[0] + (bot[0] - mid[0]) * k)
            g = int(mid[1] + (bot[1] - mid[1]) * k)
            b = int(mid[2] + (bot[2] - mid[2]) * k)
        row = bytes((r, g, b)) * W
        buf[y * W * 3:(y + 1) * W * 3] = row
    # warm glow, centre-upper (row spans, quadratic falloff)
    cx, cy, rad = 512 * S, 360 * S, 560 * S
    inv = 1.0 / rad
    for y in range(max(0, cy - rad), min(H, cy + rad)):
        dyn = (y - cy) * inv
        dy2 = dyn * dyn
        if dy2 >= 1.0:
            continue
        half = int(rad * math.sqrt(1.0 - dy2))
        base = y * W * 3
        xa = max(0, cx - half); xb = min(W, cx + half)
        dxn = (xa - cx) * inv
        b = buf
        for x in range(xa, xb):
            fall = 1.0 - (dxn * dxn + dy2)
            dxn += inv
            a = 0.36 * fall * fall
            i = base + x * 3
            ia = 1.0 - a
            b[i] = int(b[i] * ia + 255 * a)
            b[i + 1] = int(b[i + 1] * ia + 252 * a)
            b[i + 2] = int(b[i + 2] * ia + 238 * a)
    # bokeh
    bokeh = [
        (120, 150, 70, 0.13), (905, 120, 54, 0.12), (960, 420, 84, 0.10),
        (70, 470, 58, 0.11), (210, 90, 34, 0.14), (830, 250, 40, 0.12),
        (95, 700, 44, 0.08), (945, 680, 50, 0.08),
    ]
    for (bx, by, br, ba) in bokeh:
        ellipse(bx, by, br, br, (255, 255, 250), ba, soft=br * 0.55)


def ellipse(cx, cy, rx, ry, color, alpha=1.0, soft=2.0, rot=0.0,
            color2=None):
    """Soft filled ellipse, row-span based. Coords in 1024-space.
    color2 = centre colour for a radial blend (color is the rim)."""
    cx *= S; cy *= S; rx *= S; ry *= S; soft *= S
    cr, cg, cb = color
    grad = color2 is not None
    if grad:
        c2r, c2g, c2b = color2
    edge = soft / min(rx, ry)
    e_in = (1.0 - edge) ** 2
    e_out = (1.0 + edge) ** 2
    e_span = 1.0 / (e_out - e_in)
    inv_rx = 1.0 / rx; inv_ry = 1.0 / ry
    solid = (alpha >= 0.999) and not grad
    row_bytes = bytes((cr, cg, cb)) if solid else None
    b = buf
    if rot:
        cs = math.cos(rot); sn = math.sin(rot)
        reach = max(rx, ry) + soft + 2
        y0 = max(0, int(cy - reach)); y1 = min(H, int(cy + reach) + 1)
        qa = cs * cs * inv_rx * inv_rx + sn * sn * inv_ry * inv_ry
        for y in range(y0, y1):
            py = y - cy
            qb = 2.0 * py * cs * sn * (inv_rx * inv_rx - inv_ry * inv_ry)
            qc = py * py * (sn * sn * inv_rx * inv_rx
                            + cs * cs * inv_ry * inv_ry) - e_out
            disc = qb * qb - 4.0 * qa * qc
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            xa = max(0, int(cx + (-qb - sq) / (2.0 * qa)))
            xb = min(W, int(cx + (-qb + sq) / (2.0 * qa)) + 1)
            base = y * W * 3
            for x in range(xa, xb):
                px = x - cx
                lx = px * cs + py * sn
                ly = -px * sn + py * cs
                d2 = (lx * inv_rx) ** 2 + (ly * inv_ry) ** 2
                if d2 > e_out:
                    continue
                if d2 <= e_in:
                    a = alpha
                else:
                    t = (d2 - e_in) * e_span
                    a = alpha * (1.0 - t * t * (3.0 - 2.0 * t))
                if a <= 0.003:
                    continue
                if grad:
                    d = math.sqrt(d2)
                    k = d if d < 1.0 else 1.0
                    r = int(c2r + (cr - c2r) * k)
                    g = int(c2g + (cg - c2g) * k)
                    bb = int(c2b + (cb - c2b) * k)
                else:
                    r, g, bb = cr, cg, cb
                i = base + x * 3
                if a >= 0.999:
                    b[i] = r; b[i + 1] = g; b[i + 2] = bb
                else:
                    ia = 1.0 - a
                    b[i] = int(b[i] * ia + r * a)
                    b[i + 1] = int(b[i + 1] * ia + g * a)
                    b[i + 2] = int(b[i + 2] * ia + bb * a)
        return
    y0 = max(0, int(cy - ry - soft - 1)); y1 = min(H, int(cy + ry + soft + 1))
    for y in range(y0, y1):
        dyn = (y - cy) * inv_ry
        dy2 = dyn * dyn
        if dy2 > e_out:
            continue
        half = rx * math.sqrt(max(0.0, e_out - dy2))
        xa = max(0, int(cx - half)); xb = min(W, int(cx + half) + 1)
        base = y * W * 3
        if solid and dy2 < e_in:
            hin = rx * math.sqrt(e_in - dy2)
            ia_ = max(0, int(cx - hin)); ib_ = min(W, int(cx + hin))
            if ib_ > ia_:
                buf[base + ia_ * 3:base + ib_ * 3] = row_bytes * (ib_ - ia_)
            spans = [(xa, ia_), (ib_, xb)]
        else:
            spans = [(xa, xb)]
        for (sa, sb) in spans:
            dxn = (sa - cx) * inv_rx
            for x in range(sa, sb):
                d2 = dxn * dxn + dy2
                dxn += inv_rx
                if d2 > e_out:
                    continue
                if d2 <= e_in:
                    a = alpha
                else:
                    t = (d2 - e_in) * e_span
                    a = alpha * (1.0 - t * t * (3.0 - 2.0 * t))
                if a <= 0.003:
                    continue
                if grad:
                    d = math.sqrt(d2)
                    k = d if d < 1.0 else 1.0
                    r = int(c2r + (cr - c2r) * k)
                    g = int(c2g + (cg - c2g) * k)
                    bb = int(c2b + (cb - c2b) * k)
                else:
                    r, g, bb = cr, cg, cb
                i = base + x * 3
                if a >= 0.999:
                    b[i] = r; b[i + 1] = g; b[i + 2] = bb
                else:
                    ia = 1.0 - a
                    b[i] = int(b[i] * ia + r * a)
                    b[i + 1] = int(b[i + 1] * ia + g * a)
                    b[i + 2] = int(b[i + 2] * ia + bb * a)


def stamp(cx, cy, rad, color, alpha):
    """Soft round brush stamp (1024-space coords)."""
    cx *= S; cy *= S; rad *= S
    soft = rad * 0.5 + 1.2
    r_out = rad + soft
    r_in2 = max(0.0, rad - soft) ** 2
    r_out2 = r_out * r_out
    cr, cg, cb = color
    y0 = max(0, int(cy - r_out)); y1 = min(H, int(cy + r_out) + 1)
    for y in range(y0, y1):
        dy = y - cy
        dy2 = dy * dy
        if dy2 > r_out2:
            continue
        half = math.sqrt(r_out2 - dy2)
        xa = max(0, int(cx - half)); xb = min(W, int(cx + half) + 1)
        base = y * W * 3
        for x in range(xa, xb):
            dx = x - cx
            d2 = dx * dx + dy2
            if d2 <= r_in2:
                a = alpha
            elif d2 >= r_out2:
                continue
            else:
                a = alpha * (r_out - math.sqrt(d2)) / (2.0 * soft)
            if a <= 0.003:
                continue
            i = base + x * 3
            if a >= 0.999:
                buf[i] = cr; buf[i + 1] = cg; buf[i + 2] = cb
            else:
                ia = 1.0 - a
                buf[i] = int(buf[i] * ia + cr * a)
                buf[i + 1] = int(buf[i + 1] * ia + cg * a)
                buf[i + 2] = int(buf[i + 2] * ia + cb * a)


def bez(p0, p1, p2, t):
    u = 1.0 - t
    return (u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
            u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1])


def stroke_bez(p0, p1, p2, width, color, alpha, taper=0.0):
    length = math.dist(p0, p1) + math.dist(p1, p2)
    steps = max(8, int(length / max(1.1, width * 0.5)))
    for i in range(steps + 1):
        t = i / steps
        x, y = bez(p0, p1, p2, t)
        w = width * (1.0 - taper * abs(t - 0.5) * 2.0) if taper else width
        stamp(x, y, max(0.7, w * 0.5), color, alpha)


def stroke_line(p0, p1, width, color, alpha):
    steps = max(6, int(math.dist(p0, p1) / max(1.1, width * 0.5)))
    for i in range(steps + 1):
        t = i / steps
        stamp(p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t,
              max(0.7, width * 0.5), color, alpha)


def stroke_arc(cx, cy, rx, ry, a0, a1, width, color, alpha):
    steps = max(16, int(abs(a1 - a0) * max(rx, ry) / max(1.1, width * 0.5)))
    for i in range(steps + 1):
        t = i / steps
        ang = a0 + (a1 - a0) * t
        stamp(cx + rx * math.cos(ang), cy + ry * math.sin(ang),
              max(0.7, width * 0.5), color, alpha)


# ---- palette ----
FUR = (255, 241, 219)
FUR_SH = (240, 210, 170)
GINGER = (240, 164, 92)
GINGER_D = (216, 126, 56)
TABBY = (196, 106, 44)
PINK = (250, 171, 187)
PINK_D = (242, 132, 158)
BROWN = (146, 92, 66)

HCX, HCY, HRX, HRY = 512.0, 478.0, 330.0, 302.0


def head_d(x, y):
    """Normalised head distance: cheeks widened, chin flattened."""
    widen = 1.0 + 0.08 * math.exp(-(((y - 565.0) / 125.0) ** 2))
    dx = (x - HCX) / (HRX * widen)
    dy = (y - HCY) / HRY
    if dy > 0:
        dy = dy * (1.0 - 0.13 * dy * dy)
    return math.sqrt(dx * dx + dy * dy), dy


def draw_ears():
    # soft shadow behind head
    ellipse(512, 512, 345, 308, (214, 160, 120), 0.15, soft=46)
    # triangular kitten ears: tall ellipse + closely nested tip
    for sgn in (-1, 1):
        bx = HCX + sgn * 206
        ellipse(bx, 222, 82, 128, GINGER_D, 1.0, soft=3, rot=sgn * 0.34,
                color2=GINGER)
        ellipse(bx + sgn * 26, 150, 40, 58, GINGER_D, 1.0, soft=3,
                rot=sgn * 0.34, color2=GINGER)
        # inner ear
        ellipse(bx + sgn * 10, 238, 40, 70, PINK_D, 0.95, soft=4,
                rot=sgn * 0.34, color2=PINK)


def cap_edge(x):
    side_lift = 44.0 * (((x - HCX) / HRX) ** 2)
    return (302.0 + 11.0 * math.sin(x * 0.017 + 0.6)
            + 7.0 * math.sin(x * 0.043 + 1.9)
            + 4.0 * math.sin(x * 0.093 + 0.2)
            + 6.0 * math.sin(x * 0.006 + 2.4) - side_lift)


def draw_head():
    cap = [cap_edge(xx / S) for xx in range(W)]
    y0 = int((HCY - HRY - 24) * S); y1 = int((HCY + HRY * 1.18) * S)
    fr, fg, fb = FUR
    sr, sg, sb = FUR_SH
    gr0, gg0, gb0 = GINGER
    dr0, dg0, db0 = GINGER_D
    sqrt = math.sqrt
    for yy in range(y0, y1):
        y = yy / S
        widen = 1.0 + 0.08 * math.exp(-(((y - 565.0) / 125.0) ** 2))
        rx_eff = HRX * widen
        dy = (y - HCY) / HRY
        if dy > 0:
            dy = dy * (1.0 - 0.13 * dy * dy)
        dy2 = dy * dy
        if dy2 > 1.04:
            continue
        half = rx_eff * sqrt(max(0.0, 1.04 - dy2)) * S
        xa = max(0, int(HCX * S - half)); xb = min(W, int(HCX * S + half) + 1)
        base = yy * W * 3
        step = 1.0 / (rx_eff * S)
        dxn = (xa / S - HCX) / rx_eff
        dy_pos = dy if dy > 0 else 0.0
        light0 = 1.02 - 0.10 * dy_pos
        for xx in range(xa, xb):
            d = sqrt(dxn * dxn + dy2)
            dxn += step
            if d > 1.02:
                continue
            if d < 0.995:
                a = 1.0
            else:
                t = (d - 0.995) * 50.0
                if t > 1.0:
                    t = 1.0
                a = 1.0 - t * t * (3.0 - 2.0 * t)
            if a <= 0.003:
                continue
            light = light0 - 0.16 * d
            if d > 0.90:
                t = (d - 0.90) * 10.0
                if t > 1.0:
                    t = 1.0
                light -= 0.09 * t * t * (3.0 - 2.0 * t)
            if light > 1.0:
                light = 1.0
            sh = (1.0 - light) * 0.55
            r = int(fr * light + sr * sh)
            g = int(fg * light + sg * sh)
            b = int(fb * light + sb * sh)
            edge_y = cap[xx]
            if y < edge_y - 5.0:
                capk = 1.0
            elif y > edge_y + 5.0:
                capk = 0.0
            else:
                t = (y - edge_y + 5.0) * 0.1
                capk = 1.0 - t * t * (3.0 - 2.0 * t)
            if capk > 0.0:
                gl = 1.0 - 0.13 * d
                if d > 0.90:
                    t = (d - 0.90) * 10.0
                    if t > 1.0:
                        t = 1.0
                    gl -= 0.07 * t * t * (3.0 - 2.0 * t)
                gsh = (1.0 - gl) * 0.6
                gr = int(gr0 * gl + dr0 * gsh)
                gg = int(gg0 * gl + dg0 * gsh)
                gb = int(gb0 * gl + db0 * gsh)
                if capk >= 1.0:
                    r, g, b = gr, gg, gb
                else:
                    r = int(r * (1 - capk) + gr * capk)
                    g = int(g * (1 - capk) + gg * capk)
                    b = int(b * (1 - capk) + gb * capk)
            i = base + xx * 3
            if a >= 0.999:
                buf[i] = r; buf[i + 1] = g; buf[i + 2] = b
            else:
                ia = 1.0 - a
                buf[i] = int(buf[i] * ia + r * a)
                buf[i + 1] = int(buf[i + 1] * ia + g * a)
                buf[i + 2] = int(buf[i + 2] * ia + b * a)
    # tabby stripes on the cap: short, slanted, uneven
    for (sx, ln, lean) in [(458, 30, -5), (512, 38, 2), (566, 27, 6)]:
        ey = cap_edge(sx)
        stroke_bez((sx + lean, ey - ln - 16), (sx + lean * 0.4, ey - ln * 0.55),
                   (sx, ey - 13), 6, TABBY, 0.36)
    # faint cheek stripes, curving down
    for sgn in (-1, 1):
        cx = HCX + sgn * 252
        for k in range(2):
            yy = 528 + k * 32
            stroke_bez((cx, yy), (cx + sgn * 24, yy + 10),
                       (cx + sgn * 44, yy + 26), 5, (222, 168, 118), 0.22)


def draw_fur_texture(rng):
    eye_zones = [(398, 482, 95), (626, 474, 95), (512, 612, 100)]
    drawn = 0
    tries = 0
    while drawn < 480 and tries < 6000:
        tries += 1
        x = rng.uniform(HCX - HRX, HCX + HRX)
        y = rng.uniform(HCY - HRY, HCY + HRY)
        d, _ = head_d(x, y)
        if d > 0.96:
            continue
        bad = False
        for (ex, ey, er) in eye_zones:
            if (x - ex) ** 2 + (y - ey) ** 2 < er * er:
                bad = True
                break
        if bad:
            continue
        ln = rng.uniform(6, 11)
        lean = (x - HCX) * 0.10
        on_cap = y < cap_edge(x)
        col = (210, 126, 58) if on_cap else (232, 198, 152)
        stroke_line((x, y), (x + lean * 0.06, y + ln), 1.8, col, 0.055)
        drawn += 1


def draw_face_base():
    # muzzle
    ellipse(512, 620, 140, 82, (255, 250, 240), 0.72, soft=26)
    # blush
    ellipse(322, 594, 60, 32, (250, 168, 168), 0.38, soft=30)
    ellipse(702, 588, 60, 32, (250, 168, 168), 0.38, soft=30)


def draw_eye(cx, cy, outer_sign):
    # warm glow under the eye
    ellipse(cx, cy + 66, 74, 30, (246, 186, 96), 0.30, soft=26)
    # sclera
    ellipse(cx, cy, 67, 82, (255, 252, 246), 1.0, soft=2.5)
    # iris, gaze shifted up-right toward the butterfly
    ix, iy = cx + 6, cy - 5
    # iris gradient painted per-pixel for a clean rim
    x0 = int((ix - 64) * S); x1 = int((ix + 64) * S)
    y0 = int((iy - 82) * S); y1 = int((iy + 82) * S)
    for yy in range(y0, y1):
        y = yy / S
        base = yy * W * 3
        for xx in range(x0, x1):
            x = xx / S
            d = math.sqrt(((x - ix) / 60.0) ** 2 + ((y - iy) / 76.0) ** 2)
            if d > 1.03:
                continue
            a = 1.0 - smooth(0.97, 1.02, d)
            if a <= 0.003:
                continue
            if d < 0.55:
                k = d / 0.55
                r = int(255 + (243 - 255) * k)
                g = int(219 + (172 - 219) * k)
                b = int(116 + (62 - 116) * k)
            else:
                k = (d - 0.55) / 0.45
                r = int(243 + (146 - 243) * k)
                g = int(172 + (82 - 172) * k)
                b = int(62 + (30 - 62) * k)
            # light pooling low in the iris
            pool = clamp(1.0 - abs(y - (iy + 34)) / 46.0) * 0.18
            r = int(r + (255 - r) * pool)
            g = int(g + (226 - g) * pool)
            b = int(b + (140 - b) * pool)
            i = base + xx * 3
            ia = 1.0 - a
            buf[i] = int(buf[i] * ia + r * a)
            buf[i + 1] = int(buf[i + 1] * ia + g * a)
            buf[i + 2] = int(buf[i + 2] * ia + b * a)
    # pupil, shifted a little further toward the butterfly
    px_, py_ = ix + 5, iy - 6
    ellipse(px_, py_, 30, 45, (26, 17, 12), 1.0, soft=2.5)
    # highlights
    ellipse(px_ - 16, py_ - 25, 15, 19, (255, 255, 255), 0.98, soft=3)
    ellipse(px_ + 13, py_ + 22, 6.5, 8, (255, 255, 255), 0.9, soft=2.5)
    ellipse(px_ - 25, py_ + 8, 4, 5, (255, 246, 220), 0.7, soft=2)
    # upper lid line + lash flick growing out of the lid's outer end
    stroke_arc(cx, cy, 67, 82, math.pi * 1.08, math.pi * 1.92, 6.5,
               (120, 72, 44), 0.9)
    ex = cx + outer_sign * 64
    ey = cy - 21
    stroke_bez((ex, ey), (ex + outer_sign * 13, ey - 11),
               (ex + outer_sign * 23, ey - 14), 5, (120, 72, 44), 0.9)
    # soft lower lid hint
    stroke_arc(cx, cy, 65, 80, math.pi * 0.18, math.pi * 0.82, 3.5,
               (206, 150, 108), 0.4)


def draw_nose_mouth():
    # nose: rounded triangle from two ellipses
    ellipse(512, 590, 27, 17, PINK_D, 1.0, soft=2.5, color2=PINK)
    ellipse(512, 602, 15, 12, PINK_D, 1.0, soft=2.5, color2=PINK)
    ellipse(503, 585, 8, 5, (255, 255, 255), 0.85, soft=2.5)
    # mouth: small w
    stroke_arc(491, 614, 21, 17, math.pi * 0.08, math.pi * 0.92, 5,
               (150, 90, 78), 0.95)
    stroke_arc(533, 614, 21, 17, math.pi * 0.08, math.pi * 0.92, 5,
               (150, 90, 78), 0.95)
    # blep: little tongue below the mouth
    ellipse(512, 650, 17, 21, PINK_D, 1.0, soft=2.5, color2=(253, 183, 197))
    stroke_line((512, 638), (512, 660), 3, (232, 120, 148), 0.7)
    ellipse(506, 644, 5, 8, (255, 255, 255), 0.55, soft=2)


def draw_whiskers():
    for sgn in (-1, 1):
        ox = HCX + sgn * 58
        # (origin y, control lift, end lift, length): fanned and curved
        rows = [(596, -34, -52, 205), (612, 5, 9, 222), (628, 26, 44, 198)]
        for (oy, cl, el, ln) in rows:
            stroke_bez((ox, oy), (ox + sgn * ln * 0.45, oy + cl),
                       (ox + sgn * ln, oy + el), 3.4,
                       (255, 255, 255), 0.62, taper=0.6)


def blanket_top(x):
    return 782.0 + 7.0 * math.sin(x * 0.010 + 0.4)


def draw_blanket():
    base_c = (252, 227, 218)
    deep_c = (241, 206, 199)
    tops = [blanket_top(xx / S) for xx in range(W)]
    t_min = min(tops); t_max = max(tops)
    for yy in range(int((t_min - 6) * S), H):
        y = yy / S
        k = clamp((y - 782.0) / 242.0)
        r = int(base_c[0] + (deep_c[0] - base_c[0]) * k)
        g = int(base_c[1] + (deep_c[1] - base_c[1]) * k)
        b = int(base_c[2] + (deep_c[2] - base_c[2]) * k)
        base = yy * W * 3
        if y > t_max + 3.0:
            buf[base:base + W * 3] = bytes((r, g, b)) * W
            continue
        for xx in range(W):
            a = smooth(tops[xx] - 3.0, tops[xx] + 3.0, y)
            if a <= 0.003:
                continue
            i = base + xx * 3
            if a >= 0.999:
                buf[i] = r; buf[i + 1] = g; buf[i + 2] = b
            else:
                ia = 1.0 - a
                buf[i] = int(buf[i] * ia + r * a)
                buf[i + 1] = int(buf[i + 1] * ia + g * a)
                buf[i + 2] = int(buf[i + 2] * ia + b * a)
    # soft shadow under the chin
    ellipse(512, 814, 270, 44, (196, 148, 132), 0.20, soft=34)
    # knit V stitches in rows, low contrast
    yy = 830.0
    row = 0
    while yy < 1006:
        x = 14.0 + (26.0 if row % 2 else 0.0)
        col = 0
        while x < 1020:
            va = 0.30 + 0.05 * ((row + col) % 3)
            stroke_line((x - 11, yy - 9), (x, yy + 8), 4.5,
                        (233, 192, 186), va)
            stroke_line((x + 11, yy - 9), (x, yy + 8), 4.5,
                        (233, 192, 186), va)
            stroke_line((x - 11, yy - 5), (x, yy + 11), 3.5,
                        (255, 247, 241), 0.38)
            stroke_line((x + 11, yy - 5), (x, yy + 11), 3.5,
                        (255, 247, 241), 0.38)
            x += 52
            col += 1
        yy += 44
        row += 1
    # bright top edge
    pts = [(x, blanket_top(x)) for x in range(0, 1025, 16)]
    for j in range(len(pts) - 1):
        stroke_line(pts[j], pts[j + 1], 6, (255, 250, 244), 0.75)


def draw_left_paw():
    ellipse(298, 826, 106, 28, (196, 148, 132), 0.24, soft=20)
    ellipse(298, 810, 104, 42, FUR_SH, 1.0, soft=3, color2=(255, 243, 222))
    for tx in [240, 298, 356]:
        ellipse(tx, 788, 30, 20, FUR_SH, 1.0, soft=3,
                color2=(255, 244, 224))
    ellipse(298, 820, 88, 26, (250, 228, 198), 0.5, soft=16)
    for tx in [269, 298, 327]:
        stroke_bez((tx, 790), (tx + 2, 799), (tx + 1, 808), 3.6,
                   (214, 164, 120), 0.55)
    ellipse(268, 796, 26, 9, (255, 255, 255), 0.3, soft=8)


def draw_right_paw():
    cx, cy = 735.0, 748.0
    ellipse(cx + 6, cy + 92, 112, 30, (196, 148, 132), 0.22, soft=22)
    # fur base of the raised paw, with toe bumps along the top
    ellipse(cx, cy, 104, 96, FUR_SH, 1.0, soft=3, color2=(255, 243, 222))
    for (tx, ty) in [(668, 700), (709, 678), (761, 678), (802, 700)]:
        ellipse(tx, ty, 31, 36, FUR_SH, 1.0, soft=3, color2=(255, 244, 224))
    ellipse(cx, cy + 20, 90, 76, (250, 226, 196), 0.5, soft=26)
    # toe beans on the upper arc, kept apart with fur gaps
    beans = [(668, 702, -0.5), (709, 680, -0.18), (761, 680, 0.18),
             (802, 702, 0.5)]
    for (bx, by, rot) in beans:
        ellipse(bx, by, 24, 30, PINK_D, 1.0, soft=2.5, rot=rot, color2=PINK)
        ellipse(bx - 7, by - 11, 6, 8, (255, 255, 255), 0.75, soft=2)
    # main pad: one rounded pad, notch pressed into its top centre
    ellipse(cx, cy + 22, 46, 36, PINK_D, 1.0, soft=2.5, color2=PINK)
    ellipse(cx, cy - 9, 13, 11, (250, 233, 205), 1.0, soft=3)
    ellipse(cx - 15, cy + 12, 9, 7, (255, 255, 255), 0.55, soft=2.5)
    # soft fur shading low on the paw
    ellipse(cx, cy + 78, 70, 22, (226, 186, 146), 0.35, soft=16)


def draw_yarn():
    cx, cy, r = 148.0, 916.0, 56.0
    ellipse(cx + 4, cy + 50, 58, 14, (196, 148, 132), 0.22, soft=12)
    ellipse(cx, cy, r, r, (226, 116, 144), 1.0, soft=2.5,
            color2=(248, 168, 188))
    # diagonal curved wraps at varied angles, clipped to the ball
    wraps = [(0.5, 0.92, -10), (1.15, 0.8, 8), (-0.35, 1.0, 2),
             (0.9, 0.7, -22), (1.7, 0.85, 18), (-0.9, 0.75, -4)]
    for (rot, squish, off) in wraps:
        cs = math.cos(rot); sn = math.sin(rot)
        steps = 80
        for i in range(steps + 1):
            ang = (i / steps) * math.pi * 2.0
            lx = (r - 7) * math.cos(ang)
            ly = (r - 10) * math.sin(ang) * squish + off * 0.3
            x = cx + lx * cs - ly * sn
            y = cy + lx * sn + ly * cs
            if (x - cx) ** 2 + (y - cy) ** 2 <= (r - 3) ** 2:
                stamp(x, y, 2.6, (212, 92, 124), 0.85)
    for (rot, squish, off) in [(0.75, 0.88, 4), (1.45, 0.78, -14)]:
        cs = math.cos(rot); sn = math.sin(rot)
        steps = 80
        for i in range(steps + 1):
            ang = (i / steps) * math.pi * 2.0
            lx = (r - 12) * math.cos(ang)
            ly = (r - 15) * math.sin(ang) * squish + off * 0.3
            x = cx + lx * cs - ly * sn
            y = cy + lx * sn + ly * cs
            if (x - cx) ** 2 + (y - cy) ** 2 <= (r - 3) ** 2:
                stamp(x, y, 2.2, (255, 205, 218), 0.75)
    ellipse(cx - 20, cy - 24, 12, 8, (255, 255, 255), 0.35, soft=7)
    # loose string curving up to tuck under the left paw
    stroke_bez((cx + 46, cy - 34), (cx + 96, cy - 84), (238, 824),
               4.5, (226, 116, 144), 0.9)
    # a small curl resting on the blanket
    stroke_bez((cx + 44, cy + 30), (cx + 88, cy + 58), (cx + 128, cy + 40),
               4, (226, 116, 144), 0.8)
    stroke_arc(cx + 128, cy + 32, 12, 9, 0.2, math.pi * 1.7, 4,
               (226, 116, 144), 0.8)


def draw_butterfly():
    cx, cy = 742.0, 150.0
    # soft shadow on the ear
    ellipse(cx + 8, cy + 22, 44, 16, (170, 105, 60), 0.20, soft=12)
    lav = (186, 168, 236)
    lav_d = (152, 130, 216)
    ellipse(cx - 26, cy - 16, 36, 21, lav_d, 0.96, soft=2.5, rot=0.6,
            color2=lav)
    ellipse(cx + 26, cy - 16, 36, 21, lav_d, 0.96, soft=2.5, rot=-0.6,
            color2=lav)
    ellipse(cx - 20, cy + 14, 27, 16, lav_d, 0.96, soft=2.5, rot=-0.45,
            color2=lav)
    ellipse(cx + 20, cy + 14, 27, 16, lav_d, 0.96, soft=2.5, rot=0.45,
            color2=lav)
    for (dx, dy) in [(-34, -22), (34, -22), (-20, -10), (20, -10),
                     (-24, 14), (24, 14)]:
        ellipse(cx + dx, cy + dy, 4.5, 4.5, (255, 255, 255), 0.9, soft=1.5)
    ellipse(cx, cy + 2, 7.5, 23, (72, 62, 94), 1.0, soft=2)
    ellipse(cx, cy - 22, 7.5, 7.5, (72, 62, 94), 1.0, soft=2)
    stroke_bez((cx - 3, cy - 26), (cx - 16, cy - 42), (cx - 28, cy - 44),
               3, (72, 62, 94), 0.95)
    stroke_bez((cx + 3, cy - 26), (cx + 16, cy - 42), (cx + 28, cy - 44),
               3, (72, 62, 94), 0.95)
    ellipse(cx - 29, cy - 44, 3.5, 3.5, (72, 62, 94), 1.0, soft=1.2)
    ellipse(cx + 29, cy - 44, 3.5, 3.5, (72, 62, 94), 1.0, soft=1.2)


def draw_sparkles():
    spots = [(176, 252, 11), (862, 330, 9), (896, 566, 8), (118, 512, 7),
             (660, 84, 7)]
    for (sx, sy, sr) in spots:
        stroke_line((sx - sr, sy), (sx + sr, sy), 3.2, (255, 255, 255), 0.5)
        stroke_line((sx, sy - sr), (sx, sy + sr), 3.2, (255, 255, 255), 0.5)
        ellipse(sx, sy, 3, 3, (255, 252, 230), 0.85, soft=1.5)


def downsample():
    out = bytearray(1024 * 1024 * 3)
    stride = W * 3
    b = buf
    o = out
    for y in range(1024):
        i0 = (2 * y) * stride
        i1 = i0 + stride
        j = y * 3072
        for _ in range(1024):
            o[j] = (b[i0] + b[i0 + 3] + b[i1] + b[i1 + 3]) >> 2
            o[j + 1] = (b[i0 + 1] + b[i0 + 4] + b[i1 + 1] + b[i1 + 4]) >> 2
            o[j + 2] = (b[i0 + 2] + b[i0 + 5] + b[i1 + 2] + b[i1 + 5]) >> 2
            i0 += 6
            i1 += 6
            j += 3
    return out


def write_png(path, px):
    raw = bytearray()
    rowlen = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += px[y * rowlen:(y + 1) * rowlen]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    ihdr = struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rng = random.Random(20261206)
    fill_bg()
    draw_ears()
    draw_head()
    draw_fur_texture(rng)
    draw_face_base()
    draw_eye(398, 480, -1)
    draw_eye(626, 472, 1)
    draw_nose_mouth()
    draw_whiskers()
    draw_blanket()
    draw_left_paw()
    draw_right_paw()
    draw_yarn()
    draw_butterfly()
    draw_sparkles()
    px = downsample()
    out = os.environ.get("ENTRY_OUT")
    if out:
        write_png(out, px)
        return
    try:
        os.makedirs("/output", exist_ok=True)
        write_png("/output/entry.png", px)
    except OSError:
        write_png("./entry.png", px)


if __name__ == "__main__":
    main()
