#!/usr/bin/env python3
"""Cutest Cat Photo Contest entry: a kitten in a woven basket reaching for a feather toy.

Pure stdlib procedural illustration. Renders at 2048x2048, box-downsamples to
1024x1024, writes a PNG to /output/entry.png (fallback ./entry.png, ENTRY_OUT
env override for local tests). Deterministic: fixed seed, no clock, no network.
"""
import math
import os
import random
import struct
import sys
import time
import zlib

S = 2                      # supersample factor; authoring space is 1024
W = H = 1024 * S
rng = random.Random(20261206)

rows = [bytearray(W * 3) for _ in range(H)]


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(v)


def mix(c1, c2, t):
    return (c1[0] + (c2[0] - c1[0]) * t,
            c1[1] + (c2[1] - c1[1]) * t,
            c1[2] + (c2[2] - c1[2]) * t)


def shade(c, f):
    return (c[0] * f, c[1] * f, c[2] * f)


def put(x, y, r, g, b, a=1.0):
    """Blend one canvas pixel (canvas coords)."""
    if 0 <= x < W and 0 <= y < H:
        row = rows[y]
        i = x * 3
        if a >= 1.0:
            row[i] = clamp(r); row[i + 1] = clamp(g); row[i + 2] = clamp(b)
        elif a > 0.0:
            ia = 1.0 - a
            row[i] = clamp(row[i] * ia + r * a)
            row[i + 1] = clamp(row[i + 1] * ia + g * a)
            row[i + 2] = clamp(row[i + 2] * ia + b * a)


_disc_cache = {}


def _disc_rows(rad, soft):
    """Disc mask as [(dy, dx0, [alpha factors...]), ...] for fast stamping."""
    key = (round(rad * 2), round(soft * 20))
    m = _disc_cache.get(key)
    if m is not None:
        return m
    r = int(math.ceil(rad))
    rows_m = []
    r2 = rad * rad
    for dy in range(-r, r + 1):
        hw = math.sqrt(max(0.0, r2 - dy * dy))
        dx0 = int(math.ceil(-hw))
        fs = []
        for dx in range(dx0, int(math.floor(hw)) + 1):
            f = 1.0
            if soft > 0.0:
                d = math.sqrt(dx * dx + dy * dy) / rad
                if d > 1.0 - soft:
                    f = (1.0 - d) / soft
            fs.append(f)
        if fs:
            rows_m.append((dy, dx0, fs))
    _disc_cache[key] = rows_m
    return rows_m


def stamp(cx, cy, rad, color, a=1.0, soft=0.0):
    """Filled disc in canvas coords; soft>0 feathers the rim."""
    cr, cg, cb = color
    cxi = int(round(cx)); cyi = int(round(cy))
    for (dy, dx0, fs) in _disc_rows(rad, soft):
        y = cyi + dy
        if y < 0 or y >= H:
            continue
        row = rows[y]
        x_start = cxi + dx0
        if 0 <= x_start and x_start + len(fs) <= W:
            i = x_start * 3
            for f in fs:
                aa = a * f
                if aa > 0.003:
                    ia = 1.0 - aa
                    row[i] = int(row[i] * ia + cr * aa)
                    row[i + 1] = int(row[i + 1] * ia + cg * aa)
                    row[i + 2] = int(row[i + 2] * ia + cb * aa)
                i += 3
            continue
        k0 = 0
        k1 = len(fs)
        if x_start < 0:
            k0 = -x_start
            x_start = 0
        if x_start + (k1 - k0) > W:
            k1 = k0 + (W - x_start)
        base = x_start * 3
        for k in range(k0, k1):
            aa = a * fs[k]
            if aa <= 0.003:
                continue
            i = base + (k - k0) * 3
            ia = 1.0 - aa
            row[i] = int(row[i] * ia + cr * aa)
            row[i + 1] = int(row[i + 1] * ia + cg * aa)
            row[i + 2] = int(row[i + 2] * ia + cb * aa)


def disc_fill(cx, cy, rad, color, a=1.0, soft=0.08):
    """Large disc via row spans (canvas coords); interior written in bulk."""
    cr, cg, cb = color
    cxi = int(round(cx)); cyi = int(round(cy))
    r = int(math.ceil(rad))
    feather = max(1.0, soft * rad)
    solid = bytes((clamp(cr), clamp(cg), clamp(cb)))
    for dy in range(-r, r + 1):
        y = cyi + dy
        if y < 0 or y >= H:
            continue
        hw = math.sqrt(max(0.0, rad * rad - dy * dy))
        x0 = int(math.ceil(cxi - hw)); x1 = int(math.floor(cxi + hw))
        if x1 < 0 or x0 >= W:
            continue
        x0 = max(0, x0); x1 = min(W - 1, x1)
        row = rows[y]
        if a >= 1.0:
            xi0 = x0; xi1 = x1
            # feather the span ends horizontally (good approx for small soft)
            while xi0 <= xi1 and (cxi - xi0) > hw - feather:
                dx = xi0 - cxi
                aa = min(1.0, (hw - abs(dx)) / feather + 0.3)
                i = xi0 * 3
                ia = 1.0 - aa
                row[i] = int(row[i] * ia + cr * aa)
                row[i + 1] = int(row[i + 1] * ia + cg * aa)
                row[i + 2] = int(row[i + 2] * ia + cb * aa)
                xi0 += 1
            while xi1 >= xi0 and (xi1 - cxi) > hw - feather:
                dx = xi1 - cxi
                aa = min(1.0, (hw - abs(dx)) / feather + 0.3)
                i = xi1 * 3
                ia = 1.0 - aa
                row[i] = int(row[i] * ia + cr * aa)
                row[i + 1] = int(row[i + 1] * ia + cg * aa)
                row[i + 2] = int(row[i + 2] * ia + cb * aa)
                xi1 -= 1
            if xi1 >= xi0:
                row[xi0 * 3:(xi1 + 1) * 3] = solid * (xi1 - xi0 + 1)
        else:
            for x in range(x0, x1 + 1):
                dx = x - cxi
                aa = a * min(1.0, (hw - abs(dx)) / feather + 0.25)
                if aa <= 0.003:
                    continue
                i = x * 3
                ia = 1.0 - aa
                row[i] = int(row[i] * ia + cr * aa)
                row[i + 1] = int(row[i + 1] * ia + cg * aa)
                row[i + 2] = int(row[i + 2] * ia + cb * aa)


def polyline(pts, width, color, a=1.0, soft=0.35):
    """Stroke a polyline (authoring coords) by stamping discs along it."""
    rad = width * S * 0.5
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        x0 *= S; y0 *= S; x1 *= S; y1 *= S
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / max(1.0, rad * 1.05)))
        for k in range(steps + 1):
            t = k / steps
            stamp(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, rad, color, a, soft)


def curve_pts(p0, p1, p2, n=24):
    pts = []
    for k in range(n + 1):
        t = k / n
        u = 1 - t
        pts.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return pts


def soft_ellipse(cx, cy, rx, ry, color, amax, power=1.6):
    """Radial-falloff ellipse in authoring coords (shadows, blush, glow)."""
    cx *= S; cy *= S; rx *= S; ry *= S
    cr, cg, cb = color
    irx = 1.0 / rx; iry = 1.0 / ry
    y0 = max(0, int(cy - ry)); y1 = min(H - 1, int(cy + ry))
    for y in range(y0, y1 + 1):
        ny = (y - cy) * iry
        ny2 = ny * ny
        if ny2 >= 1.0:
            continue
        hw = rx * math.sqrt(1.0 - ny2)
        x0 = max(0, int(cx - hw)); x1 = min(W - 1, int(cx + hw))
        row = rows[y]
        nx = (x0 - cx) * irx
        nx2 = nx * nx
        dnx2 = 2 * nx * irx + irx * irx
        irx2 = irx * irx
        for x in range(x0, x1 + 1):
            q = nx2 + ny2
            nx2 += dnx2
            dnx2 += 2 * irx2
            if q >= 1.0:
                continue
            t = 1.0 - q
            a = amax * t * t * (3.0 - 2.0 * t)
            if a <= 0.003:
                continue
            i = x * 3
            ia = 1.0 - a
            row[i] = int(row[i] * ia + cr * a)
            row[i + 1] = int(row[i + 1] * ia + cg * a)
            row[i + 2] = int(row[i + 2] * ia + cb * a)


def ellipse_fill(cx, cy, rx, ry, color, a=1.0, rot=0.0):
    """Solid (optionally rotated) ellipse in authoring coords, AA rim."""
    cx *= S; cy *= S; rx *= S; ry *= S
    cr, cg, cb = color
    cs = math.cos(rot); sn = math.sin(rot)
    irx = 1.0 / rx; iry = 1.0 / ry
    ext = (rx if rx > ry else ry) * 1.45
    y0 = max(0, int(cy - ext)); y1 = min(H - 1, int(cy + ext))
    # per-row x-interval from the ellipse quadratic in dx:
    # lx = (dx*cs + dy*sn)*irx = p*dx + q ; ly = (-dx*sn + dy*cs)*iry = r*dx + s
    p = cs * irx; r_ = -sn * iry
    qa = p * p + r_ * r_
    for y in range(y0, y1 + 1):
        dy = y - cy
        q_ = dy * sn * irx
        s_ = dy * cs * iry
        qb = 2 * (p * q_ + r_ * s_)
        qc = q_ * q_ + s_ * s_ - 1.06
        disc = qb * qb - 4 * qa * qc
        if disc < 0:
            continue
        sq = math.sqrt(disc)
        dx_lo = (-qb - sq) / (2 * qa)
        dx_hi = (-qb + sq) / (2 * qa)
        x0 = max(0, int(math.ceil(cx + dx_lo)))
        x1 = min(W - 1, int(math.floor(cx + dx_hi)))
        row = rows[y]
        for x in range(x0, x1 + 1):
            dx = x - cx
            lx = (dx * cs + dy * sn) * irx
            ly = (-dx * sn + dy * cs) * iry
            q = lx * lx + ly * ly
            if q > 1.06:
                continue
            aa = 0.5 + (1.0 - q) * 14.0
            aa = a * (1.0 if aa > 1 else 0.0 if aa < 0 else aa)
            if aa <= 0.003:
                continue
            i = x * 3
            ia = 1.0 - aa
            row[i] = int(row[i] * ia + cr * aa)
            row[i + 1] = int(row[i + 1] * ia + cg * aa)
            row[i + 2] = int(row[i + 2] * ia + cb * aa)


# ---------------------------------------------------------------- background
def draw_background():
    bg = [bytearray(1024 * 3) for _ in range(1024)]
    wall_top = (246, 226, 192)
    wall_bot = (238, 206, 156)
    floor_top = (205, 150, 100)
    floor_bot = (172, 118, 70)
    glow_c = (255, 246, 222)
    plant_c = (134, 176, 111)
    plant_d = (102, 146, 86)
    plants = [(880, 118, 170, 138, 0.17), (962, 214, 132, 112, 0.15),
              (798, 204, 106, 90, 0.12), (928, 52, 122, 92, 0.14),
              (1010, 330, 100, 104, 0.10)]
    bokehs = [(150, 300, 34, 0.07), (88, 522, 22, 0.06), (942, 424, 28, 0.06),
              (858, 562, 18, 0.05), (212, 642, 16, 0.05), (60, 150, 26, 0.06)]
    glow_dx2 = [(x - 170) * (x - 170) for x in range(1024)]
    vig_dx2 = [(x - 512) * (x - 512) for x in range(1024)]
    for y in range(1024):
        row = bg[y]
        if y < 778:
            base = mix(wall_top, wall_bot, y / 800.0)
        elif y < 824:
            base = mix(wall_bot, floor_top, (y - 778) / 46.0)
        else:
            base = mix(floor_top, floor_bot, (y - 824) / 200.0)
        br, bgc, bb = base
        g_dy = y - 130
        g_dy2 = g_dy * g_dy
        v_dy = y - 470
        v_dy2 = v_dy * v_dy
        for x in range(1024):
            r, g, b = br, bgc, bb
            # window glow, top-left (squared-distance falloff, no sqrt)
            u = (glow_dx2[x] + g_dy2) / 250000.0
            if u < 1.0:
                t = 0.36 * (1.0 - u) * (1.0 - u)
                r += (glow_c[0] - r) * t; g += (glow_c[1] - g) * t; b += (glow_c[2] - b) * t
            # vignette
            vd2 = (vig_dx2[x] + v_dy2) / 532900.0
            if vd2 > 0.30:
                t = (vd2 - 0.30) / 0.75
                t = 1.0 if t > 1 else t
                f = 1.0 - 0.22 * t * t * (3.0 - 2.0 * t)
                r *= f; g *= f; b *= f
            i = x * 3
            row[i] = int(r); row[i + 1] = int(g); row[i + 2] = int(b)
    # blurred plant blobs, top-right (separate pass over each blob bbox)
    for (px, py, prx, pry, pa) in plants:
        irx = 1.0 / prx; iry = 1.0 / pry
        for y in range(max(0, py - pry), min(1024, py + pry + 1)):
            ny = (y - py) * iry
            ny2 = ny * ny
            if ny2 >= 1.0:
                continue
            hw = prx * math.sqrt(1.0 - ny2)
            row = bg[y]
            for x in range(max(0, int(px - hw)), min(1024, int(px + hw) + 1)):
                nx = (x - px) * irx
                q = nx * nx + ny2
                if q >= 1.0:
                    continue
                t = 1.0 - q
                a = pa * t * t * (3.0 - 2.0 * t)
                i = x * 3
                row[i] = int(row[i] * (1 - a) + plant_c[0] * a)
                row[i + 1] = int(row[i + 1] * (1 - a) + plant_c[1] * a)
                row[i + 2] = int(row[i + 2] * (1 - a) + plant_c[2] * a)
                if q < 0.35:
                    a2 = 0.09 * (1.0 - q / 0.35)
                    row[i] = int(row[i] * (1 - a2) + plant_d[0] * a2)
                    row[i + 1] = int(row[i + 1] * (1 - a2) + plant_d[1] * a2)
                    row[i + 2] = int(row[i + 2] * (1 - a2) + plant_d[2] * a2)
    # bokeh
    for (px, py, pr, pa) in bokehs:
        pr2 = pr * pr
        for y in range(max(0, py - pr), min(1024, py + pr + 1)):
            dy = y - py
            row = bg[y]
            for x in range(max(0, px - pr), min(1024, px + pr + 1)):
                dx = x - px
                d2 = dx * dx + dy * dy
                if d2 >= pr2:
                    continue
                t = pa * min(1.0, (1.0 - d2 / pr2) * 2.2)
                i = x * 3
                row[i] = int(row[i] * (1 - t) + 255 * t)
                row[i + 1] = int(row[i + 1] * (1 - t) + 250 * t)
                row[i + 2] = int(row[i + 2] * (1 - t) + 236 * t)
    # expand 1024 -> 2048 by pixel doubling (background is soft)
    for y in range(1024):
        src = memoryview(bg[y])
        er = bytearray(W * 3)
        mv = memoryview(er)
        for c in range(3):
            mv[c::6] = src[c::3]
            mv[c + 3::6] = src[c::3]
        rows[2 * y] = er
        rows[2 * y + 1] = bytearray(er)


# ---------------------------------------------------------------- rug/basket
def draw_rug():
    cx, cy, rx, ry = 512 * S, 888 * S, 438 * S, 100 * S
    inner = (222, 158, 140)
    outer = (192, 118, 100)
    irx = 1.0 / rx; iry = 1.0 / ry
    y0 = int(cy - ry); y1 = int(cy + ry)
    for y in range(max(0, y0), min(H, y1 + 1)):
        ny = (y - cy) * iry
        ny2 = ny * ny
        if ny2 >= 1.0:
            continue
        hw = rx * math.sqrt(1.0 - ny2)
        row = rows[y]
        x0 = int(cx - hw); x1 = int(cx + hw)
        nx = (x0 - cx) * irx
        for x in range(max(0, x0), min(W, x1 + 1)):
            q2 = nx * nx + ny2
            nx += irx
            t = q2 * (0.72 + 0.28 * q2)
            cr = inner[0] + (outer[0] - inner[0]) * t
            cg = inner[1] + (outer[1] - inner[1]) * t
            cb = inner[2] + (outer[2] - inner[2]) * t
            if 0.72 < q2 < 0.84:
                cr *= 0.95; cg *= 0.95; cb *= 0.95
            aa = 0.5 + (1.0 - q2) * 16.0
            aa = 1.0 if aa > 1 else 0.0 if aa < 0 else aa
            i = x * 3
            ia = 1.0 - aa
            row[i] = int(row[i] * ia + cr * aa)
            row[i + 1] = int(row[i + 1] * ia + cg * aa)
            row[i + 2] = int(row[i + 2] * ia + cb * aa)
    soft_ellipse(512, 902, 362, 72, (122, 74, 52), 0.34, 1.4)


def basket_half_width(y):
    """Authoring-space half width of basket body at height y."""
    t = min(1.0, max(0.0, (y - 705) / 200.0))
    hw = 332 - 84 * t ** 1.25
    if t > 0.84:
        u = (t - 0.84) / 0.16
        hw -= 34 * u * u
    return hw


def draw_basket_body():
    band_a = (198, 145, 84)
    band_b = (170, 116, 62)
    stake_hi = (218, 168, 104)
    stake_lo = (138, 94, 50)
    # per-column stake tables (two parities), stake colour pre-mixed,
    # plus a weave-undulation table so bands ripple over/under the stakes
    stake_tables = []
    und_tables = []
    for off in (0.0, 23.0):
        tab = []
        und = []
        for x in range(W):
            xa = x / S
            phase = (xa + off) % 46.0
            sidx = int((xa + off) // 46.0)
            sw = 19.0 + 5.0 * ((sidx * 29) % 7) / 6.0
            if phase < sw:
                sf = 1.0 - abs(phase - sw * 0.5) / (sw * 0.5)
                tab.append(mix(stake_lo, stake_hi, sf ** 1.4))
            else:
                tab.append(None)
            und.append(math.sin((xa + off) / 46.0 * math.tau))
        stake_tables.append(tab)
        und_tables.append(und)
    band_jitter = [0.97, 1.03, 0.99, 1.02, 0.96, 1.01, 1.04, 0.98]
    stake_jitter = [0.93 + 0.14 * ((k * 37) % 10) / 9.0 for k in range(64)]
    y_top, y_bot = 700, 908
    for yy in range(y_top * S, y_bot * S):
        y = yy / S
        hw = basket_half_width(y)
        ihw = 1.0 / hw
        band = int((y - 705) // 27)
        bt = ((y - 705) % 27) / 27.0
        base = band_a if band % 2 == 0 else band_b
        bf = (1.05 - 0.18 * bt ** 1.6) * band_jitter[band % 8]
        bf *= 1.0 - 0.10 * min(1.0, max(0.0, (y - 705) / 200.0))
        if bt > 0.90:
            bf *= 0.84
        tab = stake_tables[band % 2]
        und = und_tables[band % 2]
        usgn = 0.05 if band % 2 == 0 else -0.05
        over = 0.60 if band % 2 == 0 else 0.36
        row = rows[yy]
        x0 = int((512 - hw) * S); x1 = int((512 + hw) * S)
        br, bgc, bb = base[0] * bf, base[1] * bf, base[2] * bf
        off = 23.0 if band % 2 else 0.0
        for x in range(max(0, x0), min(W, x1 + 1)):
            xa = x / S
            u = (xa - 512) * ihw
            if u < 0:
                u = -u
            edge = (1.0 - 0.18 * u * u * u + 0.05 * (1.0 - u)) * (1.0 + usgn * und[x])
            cr, cg, cb = br * edge, bgc * edge, bb * edge
            sc = tab[x]
            if sc is not None:
                sidx = int((xa + off) // 46.0)
                sj = stake_jitter[(sidx * 31 + band * 17) % 64]
                sf2 = bf * edge * sj
                cr += (sc[0] * sf2 - cr) * over
                cg += (sc[1] * sf2 - cg) * over
                cb += (sc[2] * sf2 - cb) * over
            i = x * 3
            row[i] = 255 if (v := int(cr)) > 255 else v
            row[i + 1] = 255 if (v := int(cg)) > 255 else v
            row[i + 2] = 255 if (v := int(cb)) > 255 else v
    # bottom rounding shadow
    soft_ellipse(512, 900, 250, 26, (110, 72, 38), 0.35, 1.2)


def draw_rim(front_only=False):
    cx, cy = 512 * S, 705 * S
    orx, ory = 340 * S, 68 * S
    irx, iry = 300 * S, 46 * S
    iorx = 1.0 / orx; iory = 1.0 / ory
    iirx = 1.0 / irx; iiry = 1.0 / iry
    top_c = (224, 174, 106)
    mid_c = (200, 146, 84)
    bot_c = (154, 104, 54)
    y0 = int(cy - ory); y1 = int(cy + ory)
    if front_only:
        y0 = int(cy)
    for y in range(max(0, y0), min(H, y1 + 1)):
        row = rows[y]
        ny = (y - cy) * iory
        ny2 = ny * ny
        if ny2 > 1.04:
            continue
        hw = orx * math.sqrt(max(0.0, 1.04 - ny2))
        x0 = max(0, int(cx - hw)); x1 = min(W - 1, int(cx + hw))
        v = 0.5 + ny * 0.5
        if v < 0.7:
            t = v * 1.4
            br = top_c[0] + (mid_c[0] - top_c[0]) * t
            bgc = top_c[1] + (mid_c[1] - top_c[1]) * t
            bb = top_c[2] + (mid_c[2] - top_c[2]) * t
        else:
            t = (v - 0.7) / 0.3
            br = mid_c[0] + (bot_c[0] - mid_c[0]) * t
            bgc = mid_c[1] + (bot_c[1] - mid_c[1]) * t
            bb = mid_c[2] + (bot_c[2] - mid_c[2]) * t
        hi = 0.45 if ny < -0.55 else 0.0
        for x in range(x0, x1 + 1):
            nx = (x - cx) * iorx
            qo = nx * nx + ny2
            if qo > 1.04:
                continue
            qix = (x - cx) * iirx; qiy = (y - cy) * iiry
            qi = qix * qix + qiy * qiy
            if qi < 0.94:
                continue
            cr, cg, cb = br, bgc, bb
            if hi and qo > 0.80:
                cr += (242 - cr) * hi; cg += (200 - cg) * hi; cb += (134 - cb) * hi
            xa = x / S
            if ((xa + 6) % 34) < 3.0:
                cr *= 0.93; cg *= 0.93; cb *= 0.93
            a1 = 0.5 + (1.0 - qo) * 22.0
            a1 = 1.0 if a1 > 1 else 0.0 if a1 < 0 else a1
            a2 = 0.5 + (qi - 0.94) * 22.0
            a2 = 1.0 if a2 > 1 else 0.0 if a2 < 0 else a2
            aa = a1 * a2
            if aa <= 0.003:
                continue
            i = x * 3
            ia = 1.0 - aa
            row[i] = int(row[i] * ia + cr * aa)
            row[i + 1] = int(row[i + 1] * ia + cg * aa)
            row[i + 2] = int(row[i + 2] * ia + cb * aa)


def draw_bow():
    pink = (242, 139, 168)
    pink_d = (219, 104, 140)
    pink_l = (252, 176, 196)
    # tails
    for sgn in (-1, 1):
        pts = [(512 + 6 * sgn, 800), (512 + 30 * sgn, 836), (512 + 12 * sgn, 842), (512 + 2 * sgn, 816)]
        for yy in range(798 * S, 846 * S):
            y = yy / S
            xs = []
            for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
                if (ay <= y < by) or (by <= y < ay):
                    xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
            if len(xs) >= 2:
                row = rows[yy]
                xa, xb = int(min(xs) * S), int(max(xs) * S)
                col = shade(pink, 0.94)
                seg = bytes((clamp(col[0]), clamp(col[1]), clamp(col[2]))) * (xb - xa + 1)
                row[xa * 3:(xb + 1) * 3] = seg
    ellipse_fill(476, 786, 36, 21, pink, 1.0, rot=0.42)
    ellipse_fill(548, 786, 36, 21, pink, 1.0, rot=-0.42)
    ellipse_fill(472, 780, 20, 10, pink_l, 0.55, rot=0.42)
    ellipse_fill(552, 780, 20, 10, pink_l, 0.55, rot=-0.42)
    ellipse_fill(512, 790, 14, 13, pink_d, 1.0)
    ellipse_fill(508, 786, 6, 5, pink_l, 0.7)


# ---------------------------------------------------------------- tail
def draw_tail():
    pts = [(812, 694), (878, 752), (902, 824), (868, 884), (812, 876), (792, 836)]
    # sample a smooth path through the points (Catmull-Rom)
    path = []
    ext = [pts[0]] + pts + [pts[-1]]
    for k in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[k:k + 4]
        for j in range(16):
            t = j / 16.0
            t2 = t * t; t3 = t2 * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            path.append((x, y))
    cream = (250, 238, 214)
    ginger = (232, 147, 63)
    n = len(path)
    soft_ellipse(862, 884, 78, 26, (122, 74, 52), 0.22, 1.3)
    for idx, (x, y) in enumerate(path):
        t = idx / max(1, n - 1)
        rad = (40 - 15 * t) * S
        col = cream
        if t > 0.52:
            band = int((t - 0.52) * 14)
            if band % 2 == 0:
                col = ginger
        if t > 0.93:
            col = ginger
        disc_fill(x * S, y * S, rad, shade(col, 0.97), 1.0, soft=0.10)
    # tail fur strokes
    for _ in range(220):
        idx = rng.randrange(n)
        x, y = path[idx]
        ang = rng.uniform(0, math.tau)
        rr = rng.uniform(0, 26)
        sx = x + math.cos(ang) * rr * 0.7
        sy = y + math.sin(ang) * rr * 0.7
        ln = rng.uniform(5, 11)
        dx = rng.uniform(-0.4, 0.4); dy = 1.0
        dl = math.hypot(dx, dy)
        polyline([(sx, sy), (sx + dx / dl * ln, sy + dy / dl * ln)], 1.6,
                 (255, 250, 236) if rng.random() < 0.5 else (238, 220, 186), 0.16, 0.5)


# ---------------------------------------------------------------- torso
def draw_torso():
    cream_sh = (232, 208, 172)
    # shoulders (small, low, in soft shadow so they read as body, not lumps)
    ellipse_fill(312, 668, 82, 58, cream_sh, 1.0)
    ellipse_fill(702, 662, 82, 58, cream_sh, 1.0)
    soft_ellipse(312, 680, 70, 34, (196, 164, 120), 0.20, 1.3)
    soft_ellipse(702, 674, 70, 34, (196, 164, 120), 0.20, 1.3)
    # basket interior shadow crescents
    soft_ellipse(512, 702, 296, 44, (110, 74, 40), 0.5, 1.1)
    # chest fluff with a soft zigzag lower edge
    white = (253, 244, 226)
    ybot_tab = []
    for x in range(W):
        xa = x / S
        tri = abs(((xa - 330) / 40.0) % 2.0 - 1.0)
        ybot_tab.append(718 + 5 * tri)
    for yy in range(598 * S, 742 * S):
        y = yy / S
        wdt = 118 + 62 * min(1.0, max(0.0, (y - 600) / 120.0))
        iwdt = 1.0 / wdt
        row = rows[yy]
        x0 = int((505 - wdt) * S); x1 = int((505 + wdt) * S)
        top_sh = 0.90 + 0.10 * min(1.0, max(0.0, (y - 640) / 60.0))
        u = ((x0 / S) - 505) * iwdt
        du = 0.5 * iwdt
        for x in range(max(0, x0), min(W, x1 + 1)):
            ybot = ybot_tab[x]
            uu = u
            u += du
            if y > ybot + 1.5:
                continue
            f = top_sh * (1.0 - 0.10 * uu * uu)
            # gentle shadow gathering just above the rim line
            edge_d = ybot - y
            if edge_d < 18:
                f *= 0.92 + 0.08 * (edge_d / 18.0)
            aa = (ybot - y) / 3.0 + 0.5
            aa = 1.0 if aa > 1 else 0.0 if aa < 0 else aa
            i = x * 3
            ia = 1.0 - aa
            row[i] = int(row[i] * ia + white[0] * f * aa)
            row[i + 1] = int(row[i + 1] * ia + white[1] * f * aa)
            row[i + 2] = int(row[i + 2] * ia + white[2] * f * aa)
    # chest fur strokes (vertical, crossing the lower edge a little)
    for _ in range(1500):
        x = rng.uniform(345, 665)
        y = rng.uniform(618, 728)
        wdt = 118 + 62 * min(1.0, max(0.0, (y - 600) / 120.0))
        if abs(x - 505) > wdt - 6:
            continue
        ln = rng.uniform(7, 16)
        dx = rng.uniform(-0.18, 0.18)
        col = (255, 252, 242) if rng.random() < 0.5 else (236, 224, 196)
        polyline([(x, y), (x + dx * ln, y + ln)], 1.7, col, 0.16, 0.5)


# ---------------------------------------------------------------- head
HEAD_PIVOT = (500.0, 600.0)
HEAD_ANG = math.radians(-9.5)
HC, HS = math.cos(HEAD_ANG), math.sin(HEAD_ANG)


def h2s(hx, hy):
    dx = hx - HEAD_PIVOT[0]; dy = hy - HEAD_PIVOT[1]
    return (HEAD_PIVOT[0] + dx * HC - dy * HS, HEAD_PIVOT[1] + dx * HS + dy * HC)


def patch_edge(hx):
    """Lower boundary of the ginger forehead patch (tufted, not a helmet)."""
    base = 296 + 42 * math.sin((hx - 200) / 600.0 * math.pi)
    bumps = [(268, 13, 15), (318, 19, 17), (372, -10, 13), (420, 22, 18),
             (470, -12, 14), (516, 20, 17), (566, -11, 13), (612, 18, 16),
             (662, -9, 12), (706, 14, 15), (748, 10, 13)]
    y = base + 2.6 * math.sin(hx / 13.0) + 1.6 * math.sin(hx / 5.7)
    for (bx, depth, wid) in bumps:
        y += depth * math.exp(-((hx - bx) / wid) ** 2)
    return y


def head_q(hx, hy):
    """Min normalized ellipse distance over the head silhouette union."""
    u = (hx - 500) * 0.003333; v = (hy - 430) * 0.003731
    q = u * u + v * v
    u = (hx - 330) * 0.008475; v = (hy - 518) * 0.010417
    ql = u * u + v * v
    u = (hx - 676) * 0.008929; v = (hy - 510) * 0.010870
    qr = u * u + v * v
    return min(q, ql, qr)


PATCH = [patch_edge(float(x)) for x in range(1025)]


def ear_q(hx, hy, cx, cy, rx, ry, rot):
    dx = hx - cx; dy = hy - cy
    cs = math.cos(rot); sn = math.sin(rot)
    lx = dx * cs + dy * sn
    ly = -dx * sn + dy * cs
    return (lx / rx) ** 2 + (ly / ry) ** 2, lx, ly


FIB = []
for _ab in range(128):
    _ang = _ab / 128.0 * math.tau
    FIB.append([1.0 + 0.07 * math.sin(_ang * 42 + (_rb / 24.0) * 9.0)
                + 0.05 * math.sin(_ang * 17 - (_rb / 24.0) * 5.0) for _rb in range(24)])


def eye_color(hx, hy, ex, ey, side):
    """Return (r,g,b,a) for the eye at head-space point, or None."""
    nx = (hx - ex) * 0.016129
    ny = (hy - ey) * 0.013333
    q = nx * nx + ny * ny
    if q > 1.10:
        return None
    # sclera with a warm lower shadow
    cr, cg, cb = 255.0, 253.0, 248.0
    if ny < -0.45:
        cr *= 0.94; cg *= 0.94; cb *= 0.94
    if ny > 0.35:
        t = (ny - 0.35) * 0.5
        cr += (238 - cr) * t; cg += (222 - cg) * t; cb += (200 - cb) * t
    # iris (gaze up-left toward the feather)
    px, py = ex - 11, ey - 15
    ix = (hx - px) * 0.017544
    iy = (hy - py) * 0.015385
    iq = ix * ix + iy * iy
    if iq < 1.0:
        ir = math.sqrt(iq)
        if ir < 0.42:
            t = ir / 0.42
            cr = 87 + (31 - 87) * t; cg = 201 + (143 - 201) * t; cb = 143 + (107 - 143) * t
        elif ir < 0.86:
            t = (ir - 0.42) / 0.44
            cr = 31 + (15 - 31) * t; cg = 143 + (92 - 143) * t; cb = 107 + (74 - 107) * t
        else:
            t = (ir - 0.86) / 0.14
            cr = 15 + (7 - 15) * t; cg = 92 + (51 - 92) * t; cb = 74 + (42 - 74) * t
        ab = int((math.atan2(iy, ix) + math.pi) * 20.3718) & 127
        rb = int(ir * 24.0)
        if rb > 23:
            rb = 23
        fib = FIB[ab][rb]
        cr *= fib; cg *= fib; cb *= fib
        # pupil
        ux = (hx - px) * 0.03125
        uy = (hy - py) * 0.025641
        if ux * ux + uy * uy < 1.0:
            sheen = 0.5 + 0.5 * max(0.0, -uy)
            cr = 10 + (26 - 10) * 0.35 * sheen
            cg = 18 + (38 - 18) * 0.35 * sheen
            cb = 16 + (34 - 16) * 0.35 * sheen
        # highlights
        ddx = hx - (px - 15); ddy = hy - (py - 21)
        d2 = ddx * ddx + ddy * ddy
        if d2 < 225:
            t = (15 - math.sqrt(d2)) / 4.0 + 0.35
            t = 1.0 if t > 1 else t
            cr += (255 - cr) * t; cg += (255 - cg) * t; cb += (255 - cb) * t
        ddx = hx - (px + 17); ddy = hy - (py + 19)
        d2 = ddx * ddx + ddy * ddy
        if d2 < 36:
            t = (6 - math.sqrt(d2)) / 2.0
            t = (1.0 if t > 1 else t) * 0.85
            cr += (255 - cr) * t; cg += (255 - cg) * t; cb += (255 - cb) * t
    # upper lid: fur overlap makes the eye almond-shaped
    if ny < -0.60:
        t = (-ny - 0.60) / 0.40
        t = (1.0 if t > 1 else t) * 0.92
        cr += (250 - cr) * t; cg += (239 - cg) * t; cb += (214 - cb) * t
    # lid line + soft lash flick
    if 0.86 < q < 1.10 and ny < -0.10:
        t = 1.0 - abs(q - 0.98) / 0.12
        if t > 0:
            t *= 0.85
            cr += (107 - cr) * t; cg += (66 - cg) * t; cb += (38 - cb) * t
    lx = (hx - (ex + side * 56)) * 0.083333
    ly = (hy - (ey - 26)) * 0.2
    if lx * lx + ly * ly < 1.0 and ny < -0.2:
        cr += (107 - cr) * 0.55; cg += (66 - cg) * 0.55; cb += (38 - cb) * 0.55
    # lower lid shadow
    if 0.88 < q < 1.02 and ny > 0.55:
        cr += (214 - cr) * 0.35; cg += (178 - cg) * 0.35; cb += (150 - cb) * 0.35
    a = 0.5 + (1.0 - q) * 16.0
    a = 1.0 if a > 1 else 0.0 if a < 0 else a
    return (cr, cg, cb, a)


def _quad_interval(a, b, c, lo, hi):
    """Interval of x with a x^2 + b x + c <= 0, clipped to [lo, hi]."""
    if a < 1e-12:
        return None
    disc = b * b - 4 * a * c
    if disc < 0:
        return None
    sq = math.sqrt(disc)
    x_lo = (-b - sq) / (2 * a)
    x_hi = (-b + sq) / (2 * a)
    if x_hi < lo or x_lo > hi:
        return None
    return (max(lo, x_lo), min(hi, x_hi))


def draw_head():
    # ears: (cx, cy, rx, ry, cos, sin, 1/rx, 1/ry); left upright, right flopped
    ears = []
    for (ecx, ecy, erx, ery, erot) in ((348, 200, 74, 116, -0.32), (682, 238, 76, 108, 0.80)):
        ears.append((ecx, ecy, erx, ery, math.cos(erot), math.sin(erot), 1.0 / erx, 1.0 / ery))
    # screen bbox of tilted head (authoring coords)
    corners = [h2s(150, 60), h2s(860, 60), h2s(150, 740), h2s(860, 740)]
    xs = [c[0] for c in corners]; ys = [c[1] for c in corners]
    sx_lo, sx_hi = min(xs), max(xs)
    x0 = max(0, int(sx_lo * S)); x1 = min(W - 1, int(sx_hi * S))
    y0 = max(0, int(min(ys) * S)); y1 = min(H - 1, int(max(ys) * S))
    pivx, pivy = HEAD_PIVOT
    B = HC; D = -HS
    hx_step = B * 0.5; hy_step = D * 0.5
    # silhouette ellipses as quadratics in sx (hx = B*sx + A, hy = D*sx + C):
    # q = alpha*sx^2 + beta*sx + gamma, stepped incrementally per pixel
    ells = []
    for (ecx, ecy, irx, iry) in ((500, 430, 0.003333, 0.003731),
                                 (330, 518, 0.008475, 0.010417),
                                 (676, 510, 0.008929, 0.010870)):
        pu = B * irx; pv = D * iry
        ells.append((ecx, ecy, irx, iry, pu, pv, pu * pu + pv * pv))
    vg_step = hy_step * 0.001887
    for cy in range(y0, y1 + 1):
        sy = cy / S
        row = rows[cy]
        dy = sy - pivy
        A = pivx * (1.0 - HC) + dy * HS
        C = pivy + pivx * HS + dy * HC
        # row intervals where head/ears can appear (hx = B*sx + A, hy = D*sx + C)
        ivs = []
        ear_ivs = []
        for (ecx, ecy, erx, ery, lim) in ((500, 430, 300, 268, 1.05),
                                          (330, 518, 118, 96, 1.05),
                                          (676, 510, 112, 92, 1.05)):
            p = B / erx; qq = (A - ecx) / erx
            r_ = D / ery; s_ = (C - ecy) / ery
            iv = _quad_interval(p * p + r_ * r_, 2 * (p * qq + r_ * s_), qq * qq + s_ * s_ - lim, sx_lo, sx_hi)
            if iv:
                ivs.append(iv)
        for (ecx, ecy, erx, ery, ecs, esn, ierx, iery) in ears:
            p = (B * ecs + D * esn) * ierx
            qq = ((A - ecx) * ecs + (C - ecy) * esn) * ierx
            r_ = (-B * esn + D * ecs) * iery
            s_ = (-(A - ecx) * esn + (C - ecy) * ecs) * iery
            iv = _quad_interval(p * p + r_ * r_, 2 * (p * qq + r_ * s_), qq * qq + s_ * s_ - 1.08, sx_lo, sx_hi)
            if iv:
                ivs.append(iv)
                ear_ivs.append((iv[0], iv[1], ecx, ecy, erx, ery, ecs, esn, ierx, iery))
        if not ivs:
            continue
        ivs.sort()
        merged = [list(ivs[0])]
        for lo, hi in ivs[1:]:
            if lo <= merged[-1][1] + 1.0:
                if hi > merged[-1][1]:
                    merged[-1][1] = hi
            else:
                merged.append([lo, hi])
        for (lo, hi) in merged:
            cx0 = max(x0, int(math.ceil(lo * S)))
            cx1 = min(x1, int(math.floor(hi * S)))
            sx = cx0 / S
            hx = B * sx + A
            hy = D * sx + C
            # initialise incremental quadratics at sx
            qs = []
            for (ecx, ecy, irx, iry, pu, pv, alpha) in ells:
                qu = (A - ecx) * irx; qv = (C - ecy) * iry
                beta = 2 * (pu * qu + pv * qv)
                gamma = qu * qu + qv * qv
                qs.append([alpha * sx * sx + beta * sx + gamma,
                           alpha * (sx + 0.25) + 0.5 * beta, 0.5 * alpha])
            qu = A - 330; qv = C - 260
            beta = 2 * (B * qu + D * qv)
            gamma = qu * qu + qv * qv
            d2 = sx * sx + beta * sx + gamma
            id2 = (sx + 0.25) + 0.5 * beta
            vg = (hy - 170) * 0.001887
            for cx in range(cx0, cx1 + 1):
                if hx < 140 or hx > 870 or hy < 50 or hy > 750:
                    hx += hx_step; hy += hy_step; sx += 0.5
                    for e in qs:
                        e[0] += e[1]; e[1] += e[2]
                    d2 += id2; id2 += 0.5; vg += vg_step
                    continue
                r = g = b = 0.0
                a = 0.0
                # ---- ears (behind head), tips tapered; only inside ear row-intervals
                for (elo, ehi, ecx, ecy, erx, ery, ecs, esn, ierx, iery) in ear_ivs:
                    if sx < elo or sx > ehi:
                        continue
                    edx = hx - ecx; edy = hy - ecy
                    lx = edx * ecs + edy * esn
                    ly = -edx * esn + edy * ecs
                    rx_eff = erx * (1.0 + 0.42 * ly * iery) if ly < 0 else erx
                    u = lx / rx_eff; v = ly * iery
                    q = u * u + v * v
                    if q < 1.08:
                        v01 = 0.5 + v * 0.5
                        v01 = 0.0 if v01 < 0 else 1.0 if v01 > 1 else v01
                        cr = 246 - 37 * v01; cg = 172 - 54 * v01; cb = 92 - 50 * v01
                        iu = lx * ierx * 1.923; iv2 = (ly - 10) * iery * 1.667
                        qi = iu * iu + iv2 * iv2
                        if qi < 1.0:
                            cr = 246 - 8 * qi; cg = 168 - 22 * qi; cb = 187 - 19 * qi
                            w = 0.4 - qi * 0.4
                            if w > 0:
                                cr += (250 - cr) * w; cg += (190 - cg) * w; cb += (200 - cb) * w
                        ea = 0.5 + (1.0 - q) * 18.0
                        ea = 1.0 if ea > 1 else 0.0 if ea < 0 else ea
                        if ea > a:
                            r, g, b, a = cr, cg, cb, ea
                # ---- head base (silhouette q from incremental quadratics)
                q = qs[0][0]
                if qs[1][0] < q:
                    q = qs[1][0]
                if qs[2][0] < q:
                    q = qs[2][0]
                if q < 1.05:
                    vgc = vg
                    vgc = 0.0 if vgc < 0 else 1.0 if vgc > 1 else vgc
                    vgc *= 0.75
                    cr = 253 - 11 * vgc; cg = 243 - 19 * vgc; cb = 222 - 30 * vgc
                    lw = 1.0 - d2 * 0.000003698
                    lw = 0.32 * lw if lw > 0 else 0.0
                    cr += (255 - cr) * lw; cg += (250 - cg) * lw; cb += (236 - cb) * lw
                    if q > 0.86:
                        f = 1.0 - 0.10 * (q - 0.86) * 7.142857
                        cr *= f; cg *= f; cb *= f
                    if hy < 362:
                        pe = PATCH[int(hx)] if 0 <= hx < 1025 else 300.0
                    else:
                        pe = -1.0
                    if hy < pe + 6:
                        pv = (hy - 150) * 0.004545
                        pv = 0.0 if pv < 0 else 1.0 if pv > 1 else pv
                        gr = 246 - 14 * pv; gg = 172 - 25 * pv; gb = 92 - 29 * pv
                        lw2 = lw * 0.7
                        gr += (255 - gr) * lw2; gg += (236 - gg) * lw2; gb += (205 - gb) * lw2
                        t = (pe - hy) * 0.142857 + 0.5
                        t = 0.0 if t < 0 else 1.0 if t > 1 else t
                        cr += (gr - cr) * t; cg += (gg - cg) * t; cb += (gb - cb) * t
                        # broken, tapered, slightly fanned tabby forehead lines
                        if 240 < hy < 328 and 440 < hx < 562:
                            wdt = 4.2 * (0.55 + 0.45 * math.sin((hy - 240) / 88.0 * math.pi))
                            for (tx, per, slant) in ((450, 13, -0.07), (500, 16, 0.0), (550, 14, 0.07)):
                                if int((hy - 240) // per) % 2 == 0 and abs(hx - (tx + (hy - 240) * slant)) < wdt:
                                    cr += (209 - cr) * 0.26
                                    cg += (118 - cg) * 0.26
                                    cb += (42 - cb) * 0.26
                    ha = 0.5 + (1.0 - q) * 26.0
                    ha = 1.0 if ha > 1 else 0.0 if ha < 0 else ha
                    if ha >= a:
                        r, g, b, a = cr, cg, cb, ha
                    # blush (soft)
                    if 510 < hy < 585:
                        for (bx, by) in ((330, 548), (672, 540)):
                            if abs(hx - bx) < 58 and abs(hy - by) < 31:
                                nx = (hx - bx) * 0.017241; ny = (hy - by) * 0.032258
                                bq = nx * nx + ny * ny
                                if bq < 1.0:
                                    t = 0.27 * (1.0 - bq) * (1.0 - 0.4 * bq)
                                    r += (246 - r) * t; g += (158 - g) * t; b += (168 - b) * t
                # ---- eyes
                if hy > 355:
                    for (ex, ey, side) in ((398, 455, -1), (606, 448, 1)):
                        if -85 < hx - ex < 85 and -100 < hy - ey < 100:
                            ec = eye_color(hx, hy, ex, ey, side)
                            if ec is not None and ec[3] > 0:
                                t = ec[3]
                                r += (ec[0] - r) * t; g += (ec[1] - g) * t; b += (ec[2] - b) * t
                                if t > a:
                                    a = t
                # ---- nose (rounded triangle)
                if 466 < hx < 538 and 512 < hy < 588:
                    ny = (hy - 518) * 0.027778
                    if 0 <= ny <= 1.12:
                        hw = 24 * (1.0 - 0.5 * min(1.0, ny) ** 1.3) + 2.5
                        ddx = abs(hx - 501)
                        if ddx < hw:
                            t = min(1.0, (hw - ddx) / 5.0 + 0.3) * min(1.0, (1.12 - ny) / 0.24 + 0.25) * min(1.0, ny / 0.10 + 0.35)
                            t = min(1.0, t)
                            nr = 247 - 14.4 * ny; ng = 156 - 39.2 * ny; nb = 178 - 28 * ny
                            hd2 = (hx - 492) * (hx - 492) + (hy - 528) * (hy - 528)
                            if hd2 < 81:
                                w = (9 - math.sqrt(hd2)) / 9.0 * 0.8
                                nr += (255 - nr) * w; ng += (226 - ng) * w; nb += (233 - nb) * w
                            r += (nr - r) * t; g += (ng - g) * t; b += (nb - b) * t
                # ---- mouth + blep
                if 458 < hx < 546 and 572 < hy < 624:
                    u = (hx - 501) * 0.055556; v = (hy - 593) * 0.117647
                    mq = u * u + v * v
                    if mq < 1.0:
                        t = 0.85 * min(1.0, (1.0 - mq) * 3 + 0.4)
                        r += (138 - r) * t; g += (74 - g) * t; b += (82 - b) * t
                    for (mx, my) in ((485, 581), (518, 581)):
                        dd = math.sqrt((hx - mx) * (hx - mx) + (hy - my) * (hy - my))
                        if abs(dd - 15.5) < 2.8 and hy >= my:
                            r += (122 - r) * 0.85; g += (74 - g) * 0.85; b += (58 - b) * 0.85
                    u = (hx - 501) * 0.0625; v = (hy - 604) * 0.076923
                    tq = u * u + v * v
                    if tq < 1.0:
                        t = min(1.0, (1.0 - tq) * 3 + 0.5)
                        tv = min(1.0, (hy - 595) / 18.0)
                        tr = 250 - 10 * tv; tg = 170 - 42 * tv; tb = 186 - 30 * tv
                        if abs(hx - 501) < 1.6 and hy > 597:
                            tr *= 0.88; tg *= 0.88; tb *= 0.88
                        r += (tr - r) * t; g += (tg - g) * t; b += (tb - b) * t
                if a > 0.003:
                    i = cx * 3
                    ia = 1.0 - a
                    row[i] = int(row[i] * ia + r * a)
                    row[i + 1] = int(row[i + 1] * ia + g * a)
                    row[i + 2] = int(row[i + 2] * ia + b * a)
                hx += hx_step; hy += hy_step; sx += 0.5
                for e in qs:
                    e[0] += e[1]; e[1] += e[2]
                d2 += id2; id2 += 0.5; vg += vg_step


def head_fur_strokes():
    light = (255, 252, 240)
    dark = (240, 221, 188)
    glight = (250, 186, 110)
    gdark = (216, 128, 50)
    placed = 0
    tries = 0
    while placed < 4100 and tries < 30000:
        tries += 1
        hx = rng.uniform(200, 800)
        hy = rng.uniform(160, 700)
        if head_q(hx, hy) > 0.94:
            continue
        # keep eyes/nose/mouth clear
        if abs(hx - 398) < 78 and abs(hy - 455) < 92:
            continue
        if abs(hx - 606) < 78 and abs(hy - 448) < 92:
            continue
        if abs(hx - 501) < 40 and 505 < hy < 625:
            continue
        # flow field: spread on forehead, down on cheeks, down at chin
        if hy < 330:
            dx = (hx - 500) / 300.0 * 0.9
            dy = 1.0
        elif hy > 560:
            dx = (hx - 500) / 300.0 * 0.35
            dy = 1.0
        else:
            dx = (hx - 500) / 300.0 * 0.55
            dy = 1.0
        dl = math.hypot(dx, dy)
        jit = rng.uniform(-0.24, 0.24)
        cj = math.cos(jit); sj = math.sin(jit)
        dx, dy = (dx * cj - dy * sj) / dl, (dx * sj + dy * cj) / dl
        ln = rng.uniform(6, 13)
        ex = hx + dx * ln + rng.uniform(-1.5, 1.5)
        ey = hy + dy * ln
        in_patch = hy < patch_edge(hx)
        if in_patch:
            col = glight if rng.random() < 0.5 else gdark
        else:
            col = light if rng.random() < 0.55 else dark
        p0 = h2s(hx, hy); p1 = h2s(ex, ey)
        polyline([p0, p1], rng.uniform(1.4, 2.2), col, rng.uniform(0.08, 0.17), 0.55)
        placed += 1
    # strokes crossing the patch edge, so it reads as fur, not a cap
    for _ in range(500):
        hx = rng.uniform(230, 772)
        pe = patch_edge(hx)
        off = rng.uniform(-9, 9)
        hy = pe + off
        if head_q(hx, hy) > 0.96:
            continue
        ln = rng.uniform(6, 12)
        dx = rng.uniform(-0.25, 0.25)
        if off > 0:
            col = gdark if rng.random() < 0.6 else glight
        else:
            col = light if rng.random() < 0.6 else dark
        p0 = h2s(hx, hy); p1 = h2s(hx + dx * ln, hy + ln)
        polyline([p0, p1], rng.uniform(1.4, 2.1), col, rng.uniform(0.14, 0.24), 0.55)
    # cheek tuft flicks along silhouette
    for _ in range(240):
        side = rng.choice((-1, 1))
        a = math.radians(rng.uniform(20, 58))
        hx = 500 + side * 300 * math.sin(a)
        hy = 430 + 268 * math.cos(a) * rng.uniform(0.55, 0.95)
        if head_q(hx, hy) > 1.02:
            continue
        dx = side * rng.uniform(0.5, 0.9); dy = rng.uniform(0.5, 1.0)
        dl = math.hypot(dx, dy)
        ln = rng.uniform(7, 14)
        p0 = h2s(hx, hy); p1 = h2s(hx + dx / dl * ln, hy + dy / dl * ln)
        polyline([p0, p1], 1.8, (252, 242, 218), 0.35, 0.5)


def draw_whiskers():
    defs = [
        ((438, 548), (362, 528), (284, 542)),
        ((440, 562), (358, 562), (278, 586)),
        ((442, 576), (368, 596), (298, 630)),
        ((564, 548), (642, 526), (724, 538)),
        ((562, 562), (646, 560), (730, 582)),
        ((560, 576), (638, 594), (712, 626)),
    ]
    for (p0, p1, p2) in defs:
        pts = [h2s(x, y) for (x, y) in curve_pts(p0, p1, p2, 26)]
        polyline([(x + 1.2, y + 1.6) for (x, y) in pts], 2.0, (190, 170, 150), 0.18, 0.5)
        polyline(pts, 2.1, (255, 255, 252), 0.82, 0.45)


def draw_rim_light():
    col = (255, 217, 160)
    for k in range(90):
        a = math.radians(-52 + k * 1.25)
        hx = 500 + 296 * math.sin(a)
        hy = 430 - 264 * math.cos(a)
        sx, sy = h2s(hx, hy)
        stamp(sx * S, sy * S, 5.2 * S / 2, col, 0.26, 0.7)
    for k in range(60):
        a = math.radians(-46 + k * 1.5)
        hx = 500 + 297 * math.sin(a)
        hy = 430 - 265 * math.cos(a)
        sx, sy = h2s(hx, hy)
        stamp(sx * S, sy * S, 2.4 * S / 2, col, 0.42, 0.6)
    # right ear outer edge
    for k in range(40):
        t = k / 40.0
        a = math.radians(-30 + t * 130)
        hx = 682 + 74 * math.sin(a)
        hy = 238 - 106 * math.cos(a)
        sx, sy = h2s(hx, hy)
        stamp(sx * S, sy * S, 2.2 * S / 2, col, 0.32, 0.6)


# ---------------------------------------------------------------- paws
def draw_rim_paw():
    cream = (252, 242, 220)
    soft_ellipse(348, 748, 62, 20, (120, 80, 46), 0.28, 1.3)
    ellipse_fill(348, 702, 68, 36, cream, 1.0)
    ellipse_fill(348, 738, 58, 33, shade(cream, 0.985), 1.0)
    ellipse_fill(344, 690, 42, 15, (255, 252, 242), 0.35)
    for tx in (326, 348, 370):
        pts = curve_pts((tx, 726), (tx + 2, 736), (tx, 746), 10)
        polyline(pts, 2.0, (206, 178, 146), 0.45, 0.5)
    for _ in range(170):
        x = rng.uniform(292, 404); y = rng.uniform(678, 762)
        if ((x - 348) / 64) ** 2 + ((y - 704) / 34) ** 2 > 1 and ((x - 348) / 55) ** 2 + ((y - 736) / 32) ** 2 > 1:
            continue
        ln = rng.uniform(5, 10)
        polyline([(x, y), (x + rng.uniform(-1, 1), y + ln)], 1.5,
                 (255, 252, 240) if rng.random() < 0.5 else (240, 222, 190), 0.15, 0.5)


def draw_reaching_paw():
    cream = (253, 244, 224)
    # shadow on basket + rug
    soft_ellipse(748, 892, 118, 34, (110, 70, 44), 0.30, 1.3)
    soft_ellipse(730, 852, 96, 60, (120, 80, 46), 0.16, 1.3)
    # arm: tapered discs along a bezier from chest to pad
    path = curve_pts((648, 656), (716, 706), (742, 786), 40)
    n = len(path)
    for idx, (x, y) in enumerate(path):
        t = idx / max(1, n - 1)
        rad = (54 - 9 * t) * S
        disc_fill(x * S, y * S, rad, shade(cream, 0.99), 1.0, soft=0.08)
    # two faint ginger bands on the upper arm (tabby hint, kept subtle)
    for (bt, ba) in ((0.10, 0.17), (0.30, 0.13)):
        idx = min(n - 1, int(bt * n))
        x, y = path[idx]
        disc_fill(x * S, (y - 18) * S, 36 * S, (238, 160, 80), ba, soft=0.85)
    # pad
    pcx, pcy, prx, pry = 752, 806, 106, 97
    iprx = 1.0 / prx; ipry = 1.0 / pry
    for yy in range(int((pcy - pry) * S), int((pcy + pry) * S) + 1):
        y = yy / S
        ny = (y - pcy) * ipry
        hw = prx * math.sqrt(max(0.0, 1 - ny * ny))
        row = rows[yy]
        for xx in range(int((pcx - hw) * S), int((pcx + hw) * S) + 1):
            x = xx / S
            nx = (x - pcx) * iprx
            q = nx * nx + ny * ny
            f = 1.02 - 0.07 * max(0.0, ny) - 0.05 * max(0.0, nx)
            cr = cream[0] * f; cg = cream[1] * f; cb = cream[2] * f
            ldx = x - 706; ldy = y - 756
            lw = 0.3 * max(0.0, 1.0 - (ldx * ldx + ldy * ldy) / 36100.0)
            cr += (255 - cr) * lw; cg += (251 - cg) * lw; cb += (240 - cb) * lw
            aa = 0.5 + (1.0 - q) * 20.0
            aa = 1.0 if aa > 1 else 0.0 if aa < 0 else aa
            i = xx * 3
            ia = 1.0 - aa
            row[i] = 255 if (v := int(row[i] * ia + cr * aa)) > 255 else v
            row[i + 1] = 255 if (v := int(row[i + 1] * ia + cg * aa)) > 255 else v
            row[i + 2] = 255 if (v := int(row[i + 2] * ia + cb * aa)) > 255 else v
    # toe beans
    beans = [(672, 758, 24, 29), (726, 741, 27, 32), (781, 741, 27, 32), (834, 760, 23, 28)]
    for (bx, by, brx, bry) in beans:
        ibrx = 1.0 / brx; ibry = 1.0 / bry
        for yy in range(int((by - bry) * S), int((by + bry) * S) + 1):
            y = yy / S
            ny = (y - by) * ibry
            row = rows[yy]
            for xx in range(int((bx - brx) * S), int((bx + brx) * S) + 1):
                x = xx / S
                nx = (x - bx) * ibrx
                q = nx * nx + ny * ny
                if q > 1.05:
                    continue
                t = 0.35 + ny * 0.4 + q * 0.3
                t = 1.0 if t > 1 else t
                cr = 249 - 18 * t; cg = 170 - 58 * t; cb = 188 - 42 * t
                hd2 = (x - (bx - 7)) * (x - (bx - 7)) + (y - (by - 9)) * (y - (by - 9))
                if hd2 < 64:
                    w = (8 - math.sqrt(hd2)) / 8.0 * 0.75
                    cr += (255 - cr) * w; cg += (230 - cg) * w; cb += (236 - cb) * w
                aa = 0.5 + (1.0 - q) * 18.0
                aa = 1.0 if aa > 1 else 0.0 if aa < 0 else aa
                i = xx * 3
                ia = 1.0 - aa
                row[i] = int(row[i] * ia + cr * aa)
                row[i + 1] = int(row[i + 1] * ia + cg * aa)
                row[i + 2] = int(row[i + 2] * ia + cb * aa)
    # main pad: two close lobes give a natural heart top, no hard notch
    mbx, mby = 748, 826
    for yy in range(int((mby - 36) * S), int((mby + 36) * S) + 1):
        y = yy / S
        row = rows[yy]
        for xx in range(int((mbx - 64) * S), int((mbx + 64) * S) + 1):
            x = xx / S
            u1 = (x - 733) * 0.033333; v1 = (y - 826) * 0.030303
            u2 = (x - 763) * 0.033333; v2 = (y - 826) * 0.030303
            q = min(u1 * u1 + v1 * v1, u2 * u2 + v2 * v2)
            if q > 1.05:
                continue
            ny = (y - mby) * 0.030303
            t = 0.35 + ny * 0.4 + q * 0.3
            t = 1.0 if t > 1 else t
            cr = 249 - 18 * t; cg = 170 - 58 * t; cb = 188 - 42 * t
            hd2 = (x - 738) * (x - 738) + (y - 816) * (y - 816)
            if hd2 < 121:
                w = (11 - math.sqrt(hd2)) / 11.0 * 0.7
                cr += (255 - cr) * w; cg += (230 - cg) * w; cb += (236 - cb) * w
            aa = 0.5 + (1.0 - q) * 18.0
            aa = 1.0 if aa > 1 else 0.0 if aa < 0 else aa
            i = xx * 3
            ia = 1.0 - aa
            row[i] = int(row[i] * ia + cr * aa)
            row[i + 1] = int(row[i + 1] * ia + cg * aa)
            row[i + 2] = int(row[i + 2] * ia + cb * aa)
    # fur strokes on arm + pad rim
    for _ in range(600):
        t = rng.random()
        idx = min(n - 1, int(t * n))
        x, y = path[idx]
        ang = rng.uniform(0, math.tau)
        rr = rng.uniform(0, 40)
        sx = x + math.cos(ang) * rr; sy = y + math.sin(ang) * rr * 0.8
        ln = rng.uniform(5, 11)
        polyline([(sx, sy), (sx + rng.uniform(-2, 2), sy + ln)], 1.5,
                 (255, 252, 240) if rng.random() < 0.5 else (240, 222, 190), 0.14, 0.5)


# ---------------------------------------------------------------- feather toy
def draw_feather():
    base = (210, 244)
    string = curve_pts((70, -6), (108, 98), base, 40)
    polyline(string, 2.4, (122, 92, 66), 0.9, 0.4)
    feathers = [
        (-0.52, (143, 208, 184), (95, 184, 148)),
        (0.0, (246, 177, 122), (238, 143, 90)),
        (0.52, (244, 154, 138), (232, 116, 104)),
    ]
    for (rot, c_top, c_bot) in feathers:
        cx = base[0] + math.sin(rot) * 74
        cy = base[1] - math.cos(rot) * 74
        cs = math.cos(rot); sn = math.sin(rot)
        for yy in range(int((cy - 110) * S), int((cy + 110) * S) + 1):
            y = yy / S
            row = rows[yy]
            dy = y - cy
            for xx in range(int((cx - 66) * S), int((cx + 66) * S) + 1):
                x = xx / S
                dx = x - cx
                lx = dx * cs + dy * sn
                ly = -dx * sn + dy * cs
                taper = 1.0 - 0.35 * max(0.0, ly * 0.010638)
                u = lx / (14.5 * taper)
                v = ly * 0.010638
                q = u * u + v * v
                if q > 1.05:
                    continue
                t = 0.5 + ly * 0.005319
                t = 0.0 if t < 0 else 1.0 if t > 1 else t
                cr = c_top[0] + (c_bot[0] - c_top[0]) * t
                cg = c_top[1] + (c_bot[1] - c_top[1]) * t
                cb = c_top[2] + (c_bot[2] - c_top[2]) * t
                alx = lx if lx >= 0 else -lx
                barb = 1.0 + 0.09 * math.sin((ly + alx * 1.7) / 4.2)
                cr *= barb; cg *= barb; cb *= barb
                if alx < 1.6:
                    cr *= 0.82; cg *= 0.82; cb *= 0.82
                aa = 0.5 + (1.0 - q) * 16.0
                aa = (1.0 if aa > 1 else 0.0 if aa < 0 else aa) * 0.96
                i = xx * 3
                ia = 1.0 - aa
                row[i] = 255 if (v := int(row[i] * ia + cr * aa)) > 255 else v
                row[i + 1] = 255 if (v := int(row[i + 1] * ia + cg * aa)) > 255 else v
                row[i + 2] = 255 if (v := int(row[i + 2] * ia + cb * aa)) > 255 else v
    # fluffy down at the feather base
    soft_ellipse(210, 236, 30, 18, (255, 248, 232), 0.40, 1.3)
    soft_ellipse(198, 226, 20, 13, (255, 248, 232), 0.30, 1.3)
    soft_ellipse(224, 226, 20, 13, (255, 248, 232), 0.30, 1.3)
    # gold bell
    ellipse_fill(210, 248, 12, 11, (232, 184, 92), 1.0)
    ellipse_fill(206, 244, 5, 4, (255, 236, 180), 0.85)
    polyline([(201, 252), (210, 255), (219, 252)], 1.8, (160, 118, 52), 0.8, 0.4)


# ---------------------------------------------------------------- output
def _fields_int(row, npix):
    """Pack an RGB row into a big int: one 64-bit field per pixel, each
    channel in its own 16-bit lane (R bits 0-15, G 16-31, B 32-47)."""
    buf = bytearray(npix * 8)
    mv = memoryview(buf)
    src = memoryview(bytes(row))
    mv[0::8] = src[0::3]
    mv[2::8] = src[1::3]
    mv[4::8] = src[2::3]
    return int.from_bytes(buf, "little")


def _fields_bytes(v, npix, stride):
    """Inverse of _fields_int: low byte of each channel lane -> RGB bytes.
    stride=8 takes every field; stride=16 takes every second field."""
    b = v.to_bytes(npix * 8, "little")
    out = bytearray((npix * 8 // stride) * 3)
    mv = memoryview(out)
    src = memoryview(b)
    mv[0::3] = src[0::stride]
    mv[1::3] = src[2::stride]
    mv[2::3] = src[4::stride]
    return bytes(out)


_ROUND = int.from_bytes(bytes((2, 0, 2, 0, 2, 0, 0, 0)) * 2048, "little")
_GUARD = int.from_bytes(bytes((0, 1, 0, 1, 0, 1, 0, 0)) * 1024, "little")
_MASK1024 = (1 << (64 * 1024)) - 1


def downsample():
    """2x2 box average via SWAR big-int arithmetic (channel sums stay
    inside their 16-bit lanes, so no cross-channel carries)."""
    out = [bytearray(1024 * 3) for _ in range(1024)]
    for y in range(1024):
        v = _fields_int(rows[2 * y], 2048) + _fields_int(rows[2 * y + 1], 2048)
        hsum = v + (v >> 64)
        avg = (hsum + _ROUND) >> 2
        out[y][:] = _fields_bytes(avg, 2048, 16)
    return out


_ABS = bytes(min(i, 256 - i) for i in range(256))


def _filt_score(fb):
    return sum(fb.translate(_ABS))


def write_png(img, path):
    raw = bytearray()
    prev_v = 0
    for y in range(1024):
        line = bytes(img[y])
        v = _fields_int(line, 1024)
        sub = _fields_bytes((v + _GUARD) - ((v << 64) & _MASK1024), 1024, 8)
        up = _fields_bytes((v + _GUARD) - prev_v, 1024, 8)
        prev_v = v
        best_ft, best_fb = 0, line
        best_sc = _filt_score(line)
        sc = _filt_score(sub)
        if sc < best_sc:
            best_ft, best_fb, best_sc = 1, sub, sc
        sc = _filt_score(up)
        if sc < best_sc:
            best_ft, best_fb = 2, up
        raw.append(best_ft)
        raw.extend(best_fb)
    comp = zlib.compress(bytes(raw), 6)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    t0 = time.time()
    draw_background()
    draw_rug()
    draw_basket_body()
    draw_rim(front_only=False)
    draw_tail()
    draw_torso()
    draw_head()
    head_fur_strokes()
    draw_whiskers()
    draw_rim_light()
    # chin shadow on chest
    soft_ellipse(502, 706, 152, 30, (150, 112, 78), 0.24, 1.4)
    draw_rim(front_only=True)
    # soft shadow where the chest fluff meets the rim
    soft_ellipse(512, 734, 190, 18, (120, 80, 46), 0.16, 1.3)
    draw_rim_paw()
    draw_bow()
    draw_reaching_paw()
    draw_feather()
    img = downsample()
    out = os.environ.get("ENTRY_OUT")
    if out:
        n = write_png(img, out)
        print(f"wrote {out} {n} bytes in {time.time() - t0:.1f}s", file=sys.stderr)
        return
    try:
        n = write_png(img, "/output/entry.png")
        print(f"wrote /output/entry.png {n} bytes in {time.time() - t0:.1f}s", file=sys.stderr)
    except OSError:
        n = write_png(img, "./entry.png")
        print(f"wrote ./entry.png {n} bytes in {time.time() - t0:.1f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
