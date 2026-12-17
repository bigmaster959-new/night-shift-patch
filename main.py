"""Night Shift Operator: a retro-futuristic mission patch.

Pure standard library. Draws one 1024x1024 illustration card (a circular
mission patch for an autonomous night-shift AI operator) and writes it to
/output/entry.png. Rendering happens at 2x and is box-downsampled, so the
flat screen-print shapes keep smooth edges without any imaging library.
"""

import binascii
import math
import os
import struct
import sys
import zlib

SIZE = 1024
SS = 2                      # supersampling factor
W = SIZE * SS
H = SIZE * SS

# Retro screen-print palette: deep navy ground, cream ink, burnt orange,
# mustard and a mint signal colour. Few colours, all high contrast.
INK = (7, 13, 36)
NAVY = (18, 34, 79)
NAVY_DEEP = (10, 18, 46)
TEAL_DARK = (6, 42, 54)
CREAM = (244, 233, 208)
ORANGE = (232, 87, 46)
ORANGE_SOFT = (255, 122, 41)
MUSTARD = (255, 197, 61)
MINT = (127, 231, 196)
TEAL = (31, 168, 160)
CORAL = (255, 107, 107)

BUF = bytearray(W * H * 3)


def _span(y, x0, x1, color, clip=None):
    """Fill one horizontal span (already in supersampled coordinates).

    Coordinates may arrive as floats from the geometry helpers; they are
    rounded to whole pixels here, once, so every caller stays simple.
    """
    y = int(y)
    x0 = int(x0)
    x1 = int(x1)
    if y < 0 or y >= H:
        return
    if clip is not None:
        cx, cy, r = clip
        dy = y - cy
        if dy > r or dy < -r:
            return
        dx = int(math.sqrt(r * r - dy * dy))
        if x0 < cx - dx:
            x0 = cx - dx
        if x1 > cx + dx:
            x1 = cx + dx
    if x0 < 0:
        x0 = 0
    if x1 >= W:
        x1 = W - 1
    if x1 < x0:
        return
    start = (y * W + x0) * 3
    BUF[start:start + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)


def _clip_scaled(clip):
    if clip is None:
        return None
    return (int(clip[0] * SS), int(clip[1] * SS), int(clip[2] * SS))


def rect(x, y, w, h, color, clip=None):
    clip = _clip_scaled(clip)
    for yy in range(int(y * SS), int((y + h) * SS)):
        _span(yy, int(x * SS), int((x + w) * SS) - 1, color, clip)


def circle(cx, cy, r, color, clip=None):
    clip = _clip_scaled(clip)
    cx, cy, r = cx * SS, cy * SS, r * SS
    for yy in range(int(cy - r), int(cy + r) + 1):
        dy = yy - cy
        dx = int(math.sqrt(max(0.0, r * r - dy * dy)))
        _span(yy, int(cx - dx), int(cx + dx), color, clip)


def ring(cx, cy, r_out, r_in, color, clip=None):
    clip = _clip_scaled(clip)
    cx, cy = cx * SS, cy * SS
    r_out, r_in = r_out * SS, r_in * SS
    for yy in range(int(cy - r_out), int(cy + r_out) + 1):
        dy = yy - cy
        dx_out = int(math.sqrt(max(0.0, r_out * r_out - dy * dy)))
        if abs(dy) < r_in:
            dx_in = int(math.sqrt(r_in * r_in - dy * dy))
            _span(yy, int(cx - dx_out), int(cx - dx_in), color, clip)
            _span(yy, int(cx + dx_in), int(cx + dx_out), color, clip)
        else:
            _span(yy, int(cx - dx_out), int(cx + dx_out), color, clip)


def crescent(cx, cy, r, dx, dy, r_shadow, color, clip=None):
    """A moon crescent: a disc with an offset disc subtracted, span by span,
    so it sits cleanly over any background."""
    clip = _clip_scaled(clip)
    cx, cy, r = cx * SS, cy * SS, r * SS
    sx, sy, sr = (cx + dx * SS), (cy + dy * SS), r_shadow * SS
    for yy in range(int(cy - r), int(cy + r) + 1):
        ddy = yy - cy
        half = int(math.sqrt(max(0.0, r * r - ddy * ddy)))
        x0, x1 = int(cx - half), int(cx + half)
        sdy = yy - sy
        if abs(sdy) < sr:
            shalf = int(math.sqrt(sr * sr - sdy * sdy))
            _span(yy, x0, int(sx - shalf) - 1, color, clip)
            _span(yy, int(sx + shalf) + 1, x1, color, clip)
        else:
            _span(yy, x0, x1, color, clip)


def polygon(points, color, clip=None):
    clip = _clip_scaled(clip)
    pts = [(x * SS, y * SS) for x, y in points]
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
            _span(yy, int(nodes[i]), int(nodes[i + 1]), color, clip)


def quad(points, color):
    """Fill a small convex quadrilateral (used for rotated letter blocks)."""
    pts = [(x * SS, y * SS) for x, y in points]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    for yy in range(int(min(ys)), int(max(ys)) + 1):
        if yy < 0 or yy >= H:
            continue
        for xx in range(int(min(xs)), int(max(xs)) + 1):
            if xx < 0 or xx >= W:
                continue
            inside = True
            sign = 0
            for i in range(4):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % 4]
                cross = (x2 - x1) * (yy - y1) - (y2 - y1) * (xx - x1)
                if cross != 0:
                    if sign == 0:
                        sign = 1 if cross > 0 else -1
                    elif (cross > 0) != (sign > 0):
                        inside = False
                        break
            if inside:
                start = (yy * W + xx) * 3
                BUF[start:start + 3] = bytes(color)


def line(x1, y1, x2, y2, thick, color, clip=None):
    steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * 2))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, thick / 2, color, clip)


def polyline(points, thick, color, clip=None):
    for i in range(len(points) - 1):
        line(points[i][0], points[i][1], points[i + 1][0],
             points[i + 1][1], thick, color, clip)


def rounded_rect(x, y, w, h, rad, color, clip=None):
    rect(x + rad, y, w - 2 * rad, h, color, clip)
    rect(x, y + rad, w, h - 2 * rad, color, clip)
    for cx, cy in ((x + rad, y + rad), (x + w - rad, y + rad),
                   (x + rad, y + h - rad), (x + w - rad, y + h - rad)):
        circle(cx, cy, rad, color, clip)


def dashed_ring(cx, cy, r, thick, color, dash_deg=4.0, gap_deg=3.0):
    """Stitching around the patch edge."""
    angle = 0.0
    while angle < 360.0:
        steps = max(2, int(dash_deg * 3))
        for i in range(steps + 1):
            a = math.radians(angle + dash_deg * i / steps)
            circle(cx + r * math.cos(a), cy + r * math.sin(a),
                   thick / 2, color)
        angle += dash_deg + gap_deg


def ellipse_arc(cx, cy, a, b, tilt_deg, t0, t1, thick, color, clip=None):
    tilt = math.radians(tilt_deg)
    steps = max(8, int(abs(t1 - t0) * 220))
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        ex, ey = a * math.cos(t), b * math.sin(t)
        x = cx + ex * math.cos(tilt) - ey * math.sin(tilt)
        y = cy + ex * math.sin(tilt) + ey * math.cos(tilt)
        circle(x, y, thick / 2, color, clip)


def sparkle(cx, cy, r, color, clip=None):
    """A four-point star."""
    polygon([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22),
             (cx + r, cy), (cx + r * 0.22, cy + r * 0.22),
             (cx, cy + r), (cx - r * 0.22, cy + r * 0.22),
             (cx - r, cy), (cx - r * 0.22, cy - r * 0.22)], color, clip)


# A compact 5x7 bitmap face, drawn as blocks so lettering stays crisp and
# correctly spelled at patch size.
FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "01010", "00100", "00100", "00100", "01010", "10001"),
    "Y": ("10001", "01010", "00100", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00100", "00100"),
    "*": ("00100", "10101", "01110", "10101", "00100", "00000", "00000"),
    " ": ("00000",) * 7,
}


def text_straight(text, cx, cy, height, color, tracking=0.32):
    block = height / 7.0
    advance = block * (5 + tracking * 5)
    total = advance * len(text) - block * tracking * 5
    x = cx - total / 2
    for ch in text:
        glyph = FONT[ch]
        for row in range(7):
            for col in range(5):
                if glyph[row][col] == "1":
                    # Slightly over-full blocks: solid strokes, not dots,
                    # so the lettering survives at sleeve-patch size.
                    rect(x + col * block - block * 0.04,
                         cy - height / 2 + row * block - block * 0.04,
                         block * 1.08, block * 1.08, color)
        x += advance


def text_arc(text, cx, cy, radius, centre_deg, height, color, bottom=False):
    """Lettering curved around the patch ring. On the bottom arc the tops
    of the letters point toward the centre, as on a sewn patch."""
    block = height / 7.0
    advance = block * 6.4
    step = advance / radius
    start = math.radians(centre_deg) - step * (len(text) - 1) / 2
    if bottom:
        start = math.radians(centre_deg) + step * (len(text) - 1) / 2
    for index, ch in enumerate(text):
        theta = start + (-step if bottom else step) * index
        px = cx + radius * math.cos(theta)
        py = cy + radius * math.sin(theta)
        radial = (math.cos(theta), math.sin(theta))
        up = (-radial[0], -radial[1]) if bottom else radial
        if bottom:
            tangent = (math.sin(theta), -math.cos(theta))
        else:
            tangent = (-math.sin(theta), math.cos(theta))
        glyph = FONT[ch]
        for row in range(7):
            for col in range(5):
                if glyph[row][col] != "1":
                    continue
                u = (col - 2) * block
                v = (row - 3) * block          # v grows downward in glyph
                bx = px + tangent[0] * u - up[0] * v
                by = py + tangent[1] * u - up[1] * v
                # Over-full blocks merge into solid letter strokes; a
                # dotted face would dissolve at patch size.
                half = block * 0.54
                corners = []
                for du, dv in ((-half, -half), (half, -half),
                               (half, half), (-half, half)):
                    corners.append((bx + tangent[0] * du - up[0] * dv,
                                    by + tangent[1] * du - up[1] * dv))
                quad(corners, color)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw():
    cx = cy = SIZE / 2
    scene = (cx, cy, 384)

    # Ground outside the patch: near-black navy with a few faint stars.
    for y in range(SIZE):
        rect(0, y, SIZE, 1, lerp(INK, (13, 24, 54), y / SIZE))
    seed = 1234567
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        sx = seed % SIZE
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        sy = seed % SIZE
        if math.hypot(sx - cx, sy - cy) > 492:
            circle(sx, sy, 2, (90, 110, 160))

    # Patch body: cream edge, orange rim, navy lettering band.
    circle(cx, cy, 482, CREAM)
    circle(cx, cy, 470, ORANGE)
    circle(cx, cy, 458, NAVY_DEEP)
    dashed_ring(cx, cy, 450, 5, CREAM, dash_deg=3.4, gap_deg=2.6)
    ring(cx, cy, 398, 388, ORANGE)
    ring(cx, cy, 388, 384, CREAM)

    # Night sky inside the patch.
    for y in range(int(cy - 384), int(cy + 384)):
        t = (y - (cy - 384)) / 768.0
        rect(cx - 384, y, 768, 1, lerp((27, 47, 99), TEAL_DARK, t), scene)

    # Stars in the sky, kept clear of the centre emblem.
    seed = 987654
    for _ in range(130):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        sx = 140 + seed % 744
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        sy = 140 + seed % 560
        if math.hypot(sx - cx, sy - cy) < 372 and \
                math.hypot(sx - cx, sy - 440) > 258:
            circle(sx, sy, 2.6, CREAM, scene)
    for sx, sy, r in ((238, 300, 17), (792, 392, 14), (300, 560, 12),
                      (742, 610, 11), (212, 452, 10)):
        sparkle(sx, sy, r, MINT, scene)

    # Striped retro moon-disc behind the operator: mustard bands with
    # screen-print gaps widening toward the bottom.
    disc_cx, disc_cy, disc_r = cx, 442, 242
    band_y = disc_cy - disc_r
    band = 0
    while band_y < disc_cy + disc_r:
        h = 30
        colour = lerp(MUSTARD, ORANGE_SOFT, band / 9.0)
        # Intersect the band with the disc, row by row.
        for yy in range(int(band_y), int(min(band_y + h, disc_cy + disc_r))):
            dy = yy - disc_cy
            half = math.sqrt(max(0.0, disc_r ** 2 - dy ** 2))
            rect(disc_cx - half, yy, half * 2, 1, colour, scene)
        band_y += h + (4 + band * 2.2)
        band += 1

    # Orbit ring behind the head, plus a small satellite riding it.
    ellipse_arc(cx, 452, 338, 118, -16, 0, math.tau, 9, MINT, scene)
    ellipse_arc(cx, 452, 338, 118, -16, 0, math.tau, 3, CREAM, scene)
    sat_x, sat_y = 778, 322
    polygon([(sat_x - 16, sat_y - 12), (sat_x + 16, sat_y - 12),
             (sat_x + 16, sat_y + 12), (sat_x - 16, sat_y + 12)],
            CREAM, scene)
    polygon([(sat_x - 58, sat_y - 8), (sat_x - 22, sat_y - 8),
             (sat_x - 22, sat_y + 8), (sat_x - 58, sat_y + 8)], TEAL, scene)
    polygon([(sat_x + 22, sat_y - 8), (sat_x + 58, sat_y - 8),
             (sat_x + 58, sat_y + 8), (sat_x + 22, sat_y + 8)], TEAL, scene)
    circle(sat_x, sat_y, 6, ORANGE, scene)

    # Crescent moon, top right of the sky.
    crescent(724, 238, 54, 30, -14, 46, CREAM, scene)
    sparkle(782, 196, 15, MUSTARD, scene)

    # Console skyline silhouettes low on both sides: antenna masts, domes
    # and blinking signal dots above a horizon line.
    rect(128, 806, 768, 6, TEAL, scene)
    for mx, mh in ((212, 96), (262, 58), (762, 84), (812, 52)):
        rect(mx - 4, 806 - mh, 8, mh, INK, scene)
        line(mx - 16, 806 - mh + 24, mx + 16, 806 - mh + 24, 6,
             INK, scene)
        line(mx, 806 - mh + 24, mx - 18, 806, 5, INK, scene)
        line(mx, 806 - mh + 24, mx + 18, 806, 5, INK, scene)
        circle(mx, 806 - mh - 8, 8, CORAL, scene)
    circle(300, 806, 34, INK, scene)
    circle(724, 806, 28, INK, scene)
    rect(128, 812, 768, 90, (8, 30, 44), scene)
    for gx in range(170, 880, 56):
        circle(gx, 848, 4, MINT, scene)

    # Torso: a broad dark trapezoid with a cream keyline, clipped by the
    # patch so the operator fills the lower half of the emblem.
    polygon([(cx - 152, 584), (cx + 152, 584), (cx + 262, 912),
             (cx - 262, 912)], CREAM, scene)
    polygon([(cx - 142, 594), (cx + 142, 594), (cx + 248, 912),
             (cx - 248, 912)], NAVY_DEEP, scene)
    # Collar and shoulder stripes.
    polygon([(cx - 142, 594), (cx + 142, 594), (cx + 110, 646),
             (cx - 110, 646)], ORANGE, scene)
    line(cx - 222, 742, cx - 176, 884, 12, TEAL, scene)
    line(cx + 222, 742, cx + 176, 884, 12, TEAL, scene)
    # Shoulder insignia, low beside the console where the torso is wide.
    sparkle(cx - 158, 706, 16, MUSTARD, scene)
    crescent(cx + 158, 706, 17, 8, -4, 14, CREAM, scene)

    # Chest console: the night desk in miniature, with its waveform.
    rounded_rect(cx - 126, 664, 252, 168, 22, CREAM, scene)
    rounded_rect(cx - 114, 676, 228, 144, 16, (6, 26, 38), scene)
    text_straight("03:00", cx, 706, 34, MINT)
    wave = [(cx - 92, 762), (cx - 62, 762), (cx - 44, 728), (cx - 26, 792),
            (cx - 8, 748), (cx + 10, 762), (cx + 34, 762), (cx + 50, 736),
            (cx + 66, 782), (cx + 80, 762), (cx + 94, 762)]
    polyline(wave, 7, MINT, scene)
    for i, colour in enumerate((ORANGE, MUSTARD, MINT)):
        circle(cx - 44 + i * 44, 806, 11, colour, scene)

    # Neck and headset ear cups.
    rect(cx - 42, 560, 84, 52, NAVY_DEEP, scene)
    for ex in (cx - 184, cx + 184):
        circle(ex, 468, 46, ORANGE, scene)
        circle(ex, 468, 30, NAVY_DEEP, scene)
        circle(ex, 468, 13, MINT, scene)

    # Helmet head: cream keyline, dark dome, orange crown stripe.
    circle(cx, 448, 168, CREAM, scene)
    circle(cx, 448, 156, NAVY_DEEP, scene)
    rect(cx - 156, 306, 312, 34, ORANGE, (cx, 448, 156))
    rect(cx - 156, 348, 312, 10, MUSTARD, (cx, 448, 156))

    # Antenna with a signal star, cream on the mustard disc so it reads.
    line(cx, 292, cx, 244, 10, CREAM, scene)
    circle(cx, 296, 14, ORANGE, scene)
    sparkle(cx, 218, 30, CREAM, scene)
    circle(cx, 218, 7, ORANGE, scene)

    # Visor and the single great eye: the operator never sleeps.
    rounded_rect(cx - 112, 390, 224, 120, 54, TEAL, scene)
    rounded_rect(cx - 104, 398, 208, 104, 48, (5, 14, 30), scene)
    ring(cx, 450, 62, 52, ORANGE, scene)
    circle(cx, 450, 52, CREAM, scene)
    circle(cx, 450, 34, TEAL, scene)
    circle(cx, 450, 19, NAVY_DEEP, scene)
    circle(cx - 13, 436, 9, CREAM, scene)
    circle(cx + 12, 464, 5, MINT, scene)

    # Mouth grille and cheek lights.
    for i in range(5):
        rounded_rect(cx - 44 + i * 22, 536, 11, 34, 5, MINT, scene)
    circle(cx - 118, 528, 10, CORAL, scene)
    circle(cx + 118, 528, 10, CORAL, scene)

    # Microphone boom from the right ear cup to the grille.
    polyline([(cx + 178, 498), (cx + 146, 560), (cx + 78, 568)],
             9, CREAM, scene)
    circle(cx + 66, 566, 13, ORANGE, scene)

    # Front sweep of the orbit ring, passing before the torso.
    ellipse_arc(cx, 452, 338, 118, -16, math.radians(18),
                math.radians(128), 9, MINT, scene)
    ellipse_arc(cx, 452, 338, 118, -16, math.radians(18),
                math.radians(128), 3, CREAM, scene)

    # Lettering around the band, with star separators at the sides.
    text_arc("NIGHT SHIFT", cx, cy, 426, -90, 50, CREAM)
    text_arc("OPERATOR", cx, cy, 426, 90, 50, MUSTARD, bottom=True)
    sparkle(cx - 426, cy, 20, ORANGE_SOFT)
    sparkle(cx + 426, cy, 20, ORANGE_SOFT)


def downsample():
    """Box-average the 2x render down to 1024x1024 RGB bytes."""
    out = bytearray(SIZE * SIZE * 3)
    src = BUF
    stride = W * 3
    for y in range(SIZE):
        row0 = (2 * y) * stride
        row1 = row0 + stride
        dst = y * SIZE * 3
        for x in range(SIZE):
            i0 = row0 + x * 6
            i1 = row1 + x * 6
            o = dst + x * 3
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] +
                          src[i1 + 1] + src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] +
                          src[i1 + 2] + src[i1 + 5]) >> 2
    return bytes(out)


def write_png(path, rgb):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", binascii.crc32(kind + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(png)
    os.chmod(path, 0o644)
    return len(png)


def main():
    draw()
    rgb = downsample()
    path = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    size = write_png(path, rgb)
    print(f"wrote {path}: {SIZE}x{SIZE}, {size} bytes")


if __name__ == "__main__":
    main()
