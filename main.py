#!/usr/bin/env python3
"""Deny Everything: a golden retriever, an exploded sofa cushion, zero remorse.

Pure stdlib. Renders at 2x supersample with a tiny hand-rolled rasterizer
(filled polygons / ellipses, thick ink strokes, sampled bezier curves),
downsamples to 1024x1024 and hand-encodes the PNG (zlib + struct).
Deterministic: all randomness comes from a fixed seed.
"""
import math
import os
import random
import struct
import zlib

S = 2                      # supersample factor
W = H = 1024 * S           # render size
OUT = 1024                 # final size
rng = random.Random(20261215)

buf = bytearray(W * H * 3)

# ---------------------------------------------------------------- palette
INK       = (56, 34, 26)
WALL      = (248, 226, 188)
WALL_SH   = (240, 208, 162)
FLOOR     = (178, 118, 74)
FLOOR_DK  = (150, 94, 56)
RUG       = (228, 98, 82)
RUG_IN    = (242, 134, 106)
TEAL      = (22, 114, 118)
TEAL_DK   = (13, 82, 90)
TEAL_LT   = (46, 146, 148)
TEAL_PALE = (110, 190, 188)
GOLD      = (233, 165, 72)
GOLD_DK   = (196, 116, 40)
GOLD_LT   = (250, 199, 108)
CREAM     = (255, 239, 201)
FLUFF     = (255, 252, 243)
FLUFF_SH  = (198, 214, 226)
NOSE      = (48, 30, 28)
WHITE     = (255, 255, 255)
BLUSH     = (244, 150, 120)
WOOD      = (110, 68, 40)

# ---------------------------------------------------------------- rasterizer
def _span(y, x1, x2, color, alpha=255):
    if y < 0 or y >= H:
        return
    x1 = max(0, x1); x2 = min(W - 1, x2)
    if x2 < x1:
        return
    i = (y * W + x1) * 3
    n = x2 - x1 + 1
    if alpha >= 255:
        buf[i:i + n * 3] = bytes(color) * n
    else:
        r, g, b = color
        ia = 255 - alpha
        for k in range(i, i + n * 3, 3):
            buf[k]     = (r * alpha + buf[k] * ia) // 255
            buf[k + 1] = (g * alpha + buf[k + 1] * ia) // 255
            buf[k + 2] = (b * alpha + buf[k + 2] * ia) // 255

def rect(x, y, w, h, color, alpha=255):
    x, y, w, h = int(x * S), int(y * S), int(w * S), int(h * S)
    for yy in range(y, y + h):
        _span(yy, x, x + w - 1, color, alpha)

def ellipse(cx, cy, rx, ry, color, alpha=255):
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    y1, y2 = int(cy - ry), int(cy + ry)
    for yy in range(y1, y2 + 1):
        t = (yy - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        _span(yy, int(cx - dx), int(cx + dx), color, alpha)

def circle(cx, cy, r, color, alpha=255):
    ellipse(cx, cy, r, r, color, alpha)

def polygon(points, color, alpha=255):
    pts = [(x * S, y * S) for x, y in points]
    ys = [p[1] for p in pts]
    y1, y2 = int(min(ys)), int(max(ys))
    n = len(pts)
    for yy in range(y1, y2 + 1):
        xs = []
        for i in range(n):
            x1, y1e = pts[i]
            x2, y2e = pts[(i + 1) % n]
            if (y1e <= yy < y2e) or (y2e <= yy < y1e):
                xs.append(x1 + (yy - y1e) * (x2 - x1) / (y2e - y1e))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(yy, int(xs[i]), int(xs[i + 1]), color, alpha)

def stroke(points, width, color=INK, closed=False, alpha=255):
    pts = list(points) + ([points[0]] if closed else [])
    r = width / 2.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]; x2, y2 = pts[i + 1]
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist / max(1.0, r * 0.55)))
        for k in range(steps + 1):
            t = k / steps
            circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

def shape(points, color, width=6, outline=INK, alpha=255):
    polygon(points, color, alpha)
    if width:
        stroke(points, width, outline, closed=True)

def ell_shape(cx, cy, rx, ry, color, width=6, rot=0.0, outline=INK, alpha=255):
    pts = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * math.cos(rot) - y * math.sin(rot),
                    cy + x * math.sin(rot) + y * math.cos(rot)))
    polygon(pts, color, alpha)
    if width:
        stroke(pts, width, outline, closed=True)
    return pts

def bez(p0, p1, p2, p3=None, n=40):
    pts = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        if p3 is None:
            pts.append((u*u*p0[0] + 2*u*t*p1[0] + t*t*p2[0],
                        u*u*p0[1] + 2*u*t*p1[1] + t*t*p2[1]))
        else:
            pts.append((u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0],
                        u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]))
    return pts

def curve(pts, width, color=INK, alpha=255):
    stroke(pts, width, color, alpha=alpha)

def rounded_rect(x, y, w, h, r, color, width=6, outline=INK):
    pts = []
    for cx, cy, a0 in ((x+w-r, y+r, -90), (x+w-r, y+h-r, 0),
                       (x+r, y+h-r, 90), (x+r, y+r, 180)):
        for i in range(9):
            a = math.radians(a0 + i * 11.25)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    shape(pts, color, width, outline)
    return pts

def blob(circles, color=FLUFF, shadow=True, outline_w=6):
    """Union of circles with a clean ink outline (dark underlay peeks out)."""
    if outline_w:
        for cx, cy, r in circles:
            circle(cx, cy, r + outline_w * 0.62, INK)
    if shadow:
        for cx, cy, r in circles:
            circle(cx, cy + r * 0.16, r * 0.96, FLUFF_SH)
    for cx, cy, r in circles:
        circle(cx, cy, r, color)

def tuft(cx, cy, scale=1.0, outline_w=5):
    blob([(cx, cy, 22 * scale), (cx - 20 * scale, cy + 6 * scale, 16 * scale),
          (cx + 20 * scale, cy + 6 * scale, 16 * scale),
          (cx - 6 * scale, cy - 14 * scale, 15 * scale),
          (cx + 12 * scale, cy - 12 * scale, 14 * scale)],
         outline_w=outline_w)

# ---------------------------------------------------------------- room
rect(0, 0, 1024, 1024, WALL)
# subtle wallpaper stripes + halftone dots
for x in range(0, 1024, 86):
    rect(x, 0, 30, 730, WALL_SH, alpha=70)
for _ in range(260):
    x, y = rng.uniform(10, 1014), rng.uniform(10, 700)
    circle(x, y, rng.uniform(2.2, 3.6), WALL_SH, alpha=110)
# floor
rect(0, 728, 1024, 296, FLOOR)
for i, y in enumerate(range(728, 1024, 52)):
    stroke([(0, y), (1024, y)], 4, FLOOR_DK)
    for x in range((i % 2) * 190, 1024, 380):
        stroke([(x, y), (x, y + 52)], 4, FLOOR_DK)
rect(0, 716, 1024, 14, WOOD)                      # skirting board
stroke([(0, 716), (1024, 716)], 5)
# rug
ell_shape(512, 905, 445, 105, RUG, 6)
ell_shape(512, 905, 385, 82, RUG_IN, 0)
ell_shape(512, 905, 300, 58, RUG, 0, alpha=160)

# tilted picture frame (knocked crooked by the blast) — upper left
def rot_pts(cx, cy, pts, deg):
    a = math.radians(deg)
    return [(cx + x * math.cos(a) - y * math.sin(a),
             cy + x * math.sin(a) + y * math.cos(a)) for x, y in pts]
frame = rot_pts(168, 158, [(-108, -82), (108, -82), (108, 82), (-108, 82)], -11)
shape(frame, WOOD, 7)
inner = rot_pts(168, 158, [(-88, -62), (88, -62), (88, 62), (-88, 62)], -11)
shape(inner, (168, 214, 226), 5)
sun = rot_pts(168, 158, [(-48, -34)], -11)[0]
circle(sun[0], sun[1], 24, (250, 199, 88))
stroke([(sun[0], sun[1])], 1, INK)
hills = rot_pts(168, 158, [(-88, 62), (-88, 18), (-30, -6), (18, 22),
                           (52, 2), (88, 26), (88, 62)], -11)
polygon(hills, (104, 172, 104))
stroke(hills[1:-1], 5)
# second small frame, upper right, also crooked the other way
frame2 = rot_pts(866, 138, [(-72, -56), (72, -56), (72, 56), (-72, 56)], 8)
shape(frame2, WOOD, 7)
inner2 = rot_pts(866, 138, [(-54, -40), (54, -40), (54, 40), (-54, 40)], 8)
shape(inner2, CREAM, 5)
bar = rot_pts(866, 138, [(-30, -10), (30, -10), (30, 10), (-30, 10)], 8)
shape(bar, (238, 196, 138), 5)
for dx, dy in ((-30, -13), (-30, 13), (30, -13), (30, 13)):
    p = rot_pts(866, 138, [(dx, dy)], 8)[0]
    ell_shape(p[0], p[1], 14, 14, (238, 196, 138), 5)

# ---------------------------------------------------------------- sofa
ellipse(512, 838, 450, 52, (90, 50, 30), alpha=90)          # floor shadow
rounded_rect(96, 318, 832, 330, 56, TEAL, 8)                # backrest
rounded_rect(126, 344, 772, 250, 44, TEAL_LT, 0)            # back cushion field
# back cushion seams + buttons
for x in (383, 641):
    curve(bez((x, 352), (x - 6, 470), (x, 590)), 6, TEAL_DK)
for bx in (255, 512, 769):
    for by in (420, 510):
        circle(bx, by, 9, TEAL_DK)
        circle(bx - 2, by - 3, 3.5, TEAL_PALE)
# arms
rounded_rect(66, 452, 128, 330, 52, TEAL, 8)
rounded_rect(830, 452, 128, 330, 52, TEAL, 8)
ell_shape(130, 470, 58, 34, TEAL_LT, 6)
ell_shape(894, 470, 58, 34, TEAL_LT, 6)
curve(bez((96, 540), (86, 660), (104, 762)), 6, TEAL_DK)
curve(bez((928, 540), (938, 660), (920, 762)), 6, TEAL_DK)
# seat base + side cushions
rounded_rect(150, 612, 724, 168, 30, TEAL_DK, 8)
rounded_rect(168, 596, 222, 128, 34, TEAL_LT, 7)           # left cushion
rounded_rect(634, 596, 222, 128, 34, TEAL_LT, 7)           # right cushion
curve(bez((190, 622), (280, 606), (368, 622)), 6, TEAL_PALE)
curve(bez((656, 622), (744, 606), (834, 622)), 6, TEAL_PALE)
# chewed corner on the right cushion: bite notches + stuffing peeking
for bx, by, br in ((846, 612, 20), (862, 636, 16), (838, 640, 13)):
    circle(bx, by, br, TEAL_DK)
tuft(852, 626, 0.75)
# wooden legs
for lx in (150, 846):
    shape([(lx, 776), (lx + 30, 776), (lx + 24, 824), (lx + 6, 824)], WOOD, 6)

# burst centre cushion: dark crater
crater = [(392, 640), (420, 596), (470, 622), (512, 588), (556, 620),
          (604, 594), (634, 642), (618, 706), (560, 736), (512, 714),
          (462, 738), (404, 708)]
shape(crater, (38, 62, 66), 7)

# ---------------------------------------------------------------- fluff eruption (behind dog)
eruption = [
    (512, 210, 86), (408, 248, 72), (618, 248, 72), (322, 330, 66),
    (704, 330, 66), (272, 438, 60), (754, 438, 60), (352, 168, 56),
    (674, 168, 56), (512, 132, 62), (258, 552, 54), (768, 552, 54),
    (330, 612, 56), (696, 612, 56), (420, 150, 52), (606, 150, 52),
]
blob(eruption, outline_w=7)
# soft inner shading arcs on the eruption
for cx, cy, r in ((392, 300, 40), (640, 300, 40), (512, 196, 46),
                  (308, 470, 34), (720, 470, 34)):
    curve(bez((cx - r, cy), (cx, cy + r * 0.7), (cx + r, cy)), 7, FLUFF_SH)

# ---------------------------------------------------------------- the dog
# tail thumping out to the right, behind the body
tail = bez((618, 700), (716, 726), (792, 688), (820, 616), n=36)
stroke(tail, 56, INK)
stroke(tail, 44, GOLD)
stroke(tail[-14:], 40, CREAM)
# tail motion arcs
for r, a1 in ((58, -42), (84, -34)):
    pts = [(814 + r * math.cos(math.radians(a)), 632 + r * math.sin(math.radians(a)))
           for a in range(a1, a1 + 52, 4)]
    curve(pts, 7, INK)

# haunches (sitting, splayed either side)
ell_shape(392, 706, 104, 92, GOLD, 8, rot=0.35)
ell_shape(632, 706, 104, 92, GOLD, 8, rot=-0.35)
ell_shape(366, 742, 62, 44, GOLD_LT, 0, rot=0.4, alpha=150)
ell_shape(658, 742, 62, 44, GOLD_LT, 0, rot=-0.4, alpha=150)
# body: proud upright torso
body = (bez((512, 470), (408, 478), (382, 596), (398, 724), n=30) +
        bez((398, 724), (440, 772), (584, 772), (626, 724), n=24) +
        bez((626, 724), (642, 596), (616, 478), (512, 470), n=30))
shape(body, GOLD, 8)
# cream chest with zigzag fluff edge
chest = [(486, 516), (538, 516), (566, 548), (548, 584), (580, 618), (550, 652),
         (576, 690), (540, 736), (512, 752), (484, 736), (448, 690),
         (474, 652), (444, 618), (476, 584), (458, 548)]
shape(chest, CREAM, 6)
curve(bez((486, 600), (512, 622), (538, 600)), 6, GOLD_DK)
curve(bez((492, 668), (512, 686), (532, 668)), 6, GOLD_DK)

# torn fabric peels curling out of the crater (asymmetric, curved edges)
flap_l = (bez((424, 618), (336, 552), (256, 582), n=22) +
          bez((256, 582), (228, 632), (282, 668), n=18) +
          bez((282, 668), (338, 722), (422, 716), n=22) +
          [(396, 676), (428, 650), (400, 630)])
shape(flap_l, TEAL, 7)
# pale underside band along the curled top edge
band_l = (bez((424, 618), (336, 552), (256, 582), n=22) +
          bez((256, 582), (244, 606), (268, 626), n=12) +
          bez((268, 626), (340, 592), (408, 640), n=22))
polygon(band_l, (84, 168, 166))
curve(bez((408, 640), (340, 592), (268, 626), n=22), 5, TEAL_DK)
for i in range(7):
    t = i / 6
    x = 282 + 118 * t
    y = 606 - 34 * math.sin(math.pi * t) + 26 * t
    circle(x, y, 3.4, CREAM)
# right side: a smaller flap flipped UP, jagged torn edge, stuffing spilling
flap_r = (bez((602, 640), (668, 566), (748, 556), n=22) +
          bez((748, 556), (782, 606), (752, 656), n=18) +
          bez((752, 656), (690, 706), (614, 700), n=22) +
          [(640, 668), (612, 656)])
shape(flap_r, TEAL, 7)
band_r = (bez((602, 640), (668, 566), (748, 556), n=22) +
          bez((748, 556), (758, 584), (740, 604), n=12) +
          bez((740, 604), (672, 606), (620, 660), n=22))
polygon(band_r, (84, 168, 166))
curve(bez((620, 660), (672, 606), (740, 604), n=22), 5, TEAL_DK)
for i in range(7):
    t = i / 6
    x = 640 + 92 * t
    y = 622 - 30 * math.sin(math.pi * t) - 6 * t
    circle(x, y, 3.4, CREAM)
# front legs: left reaches out to rest possessively on the torn flap,
# right planted straight and proud. Thick rounded strokes, not planks.
leg_l = bez((458, 618), (420, 656), (372, 682), (340, 692), n=24)
stroke(leg_l, 60, INK); stroke(leg_l, 47, GOLD)
leg_r = bez((568, 618), (572, 676), (570, 716), (568, 742), n=24)
stroke(leg_r, 60, INK); stroke(leg_r, 47, GOLD)
ell_shape(322, 700, 54, 33, GOLD_LT, 7, rot=-0.15)
for tx in (296, 322, 348):
    curve(bez((tx, 684), (tx - 3, 700), (tx, 714)), 6)
ell_shape(568, 756, 52, 32, GOLD_LT, 7, rot=0.08)
for tx in (542, 568, 594):
    curve(bez((tx, 740), (tx - 2, 754), (tx, 768)), 6)
# hind paws peeking out front
ell_shape(392, 790, 58, 30, GOLD_LT, 7, rot=0.15)
ell_shape(636, 790, 58, 30, GOLD_LT, 7, rot=-0.15)
for tx in (368, 394, 420):
    curve(bez((tx, 776), (tx - 2, 788), (tx, 800)), 6)
for tx in (612, 638, 664):
    curve(bez((tx, 776), (tx - 2, 788), (tx, 800)), 6)

# ears: big floppy, darker gold, framing the head
ear_l = (bez((404, 268), (300, 302), (282, 428), (330, 528), n=28) +
         bez((330, 528), (388, 552), (424, 492), (428, 400), n=24) +
         bez((428, 400), (430, 320), (424, 282), (404, 268), n=16))
shape(ear_l, GOLD_DK, 8)
ear_r = (bez((620, 268), (724, 302), (742, 428), (694, 528), n=28) +
         bez((694, 528), (636, 552), (600, 492), (596, 400), n=24) +
         bez((596, 400), (594, 320), (600, 282), (620, 268), n=16))
shape(ear_r, GOLD_DK, 8)
curve(bez((344, 332), (322, 428), (352, 502)), 7, (164, 92, 30))
curve(bez((680, 332), (702, 428), (672, 502)), 7, (164, 92, 30))

# head: big, round, chin up
ell_shape(512, 372, 158, 142, GOLD, 8)
ell_shape(512, 300, 118, 62, GOLD_LT, 0, alpha=170)       # forehead light
# muzzle
ell_shape(512, 452, 96, 66, CREAM, 7)
ell_shape(512, 428, 62, 34, WHITE, 0, alpha=140)
# nose: big, glossy, dead centre
nose = [(512, 474), (462, 438), (470, 404), (512, 392), (554, 404), (562, 438)]
shape(nose, NOSE, 7)
ell_shape(490, 416, 17, 10, WHITE, 0, rot=-0.5, alpha=210)
# smug closed-mouth smile, lopsided: one corner curled higher
curve(bez((512, 474), (512, 486), (508, 494), n=12), 7)
curve(bez((508, 494), (468, 516), (436, 492), n=24), 9)
curve(bez((508, 494), (550, 518), (584, 486), n=24), 9)
curve(bez((584, 486), (598, 478), (600, 462), n=10), 9)   # extra smug curl
# chin
curve(bez((478, 528), (512, 542), (546, 528)), 6, GOLD_DK)
# blush
ellipse(404, 452, 30, 18, BLUSH, alpha=110)
ellipse(620, 452, 30, 18, BLUSH, alpha=110)

# eyes: half-lidded, pupils slid sideways AWAY from the damage (to the left)
for ex in (440, 584):
    ell_shape(ex, 352, 34, 30, WHITE, 7)
    circle(ex - 15, 358, 15, NOSE)                        # pupil, far left
    circle(ex - 20, 352, 5, WHITE)
    # heavy lid drooping over the top half
    lid = [(ex - 36, 344)] + [(ex + 36 * math.cos(math.radians(a)),
                               352 + 30 * math.sin(math.radians(a)))
                              for a in range(180, 361, 15)] + [(ex + 36, 344)]
    polygon(lid, GOLD)
    curve(bez((ex - 37, 346), (ex, 330), (ex + 37, 346)), 9)   # lid line
    curve(bez((ex - 30, 378), (ex, 388), (ex + 30, 378)), 5, GOLD_DK)
# brows: left one raised high (who, me?), right one flat and bored
curve(bez((398, 292), (438, 268), (482, 288)), 11)
curve(bez((546, 306), (586, 296), (626, 308)), 11)
# forehead wrinkle of pure innocence
curve(bez((478, 262), (512, 252), (546, 262)), 6, GOLD_DK)

# fluff stuck on the dog: crown tuft, ear tuft, and THE nose fluff
tuft(512, 224, 1.05)
tuft(352, 330, 0.8)
tuft(664, 470, 0.7)
tuft(548, 398, 0.62)                                       # on the nose
tuft(452, 640, 0.66)                                       # on the chest/shoulder

# ---------------------------------------------------------------- foreground evidence
# fluff drifts: separate uneven piles, rug showing between them
for pile in ([(150, 852, 46), (214, 866, 52), (182, 830, 38)],
             [(352, 862, 50), (422, 850, 42), (386, 838, 34)],
             [(512, 876, 54), (448, 884, 40), (578, 884, 40)],
             [(690, 850, 44), (756, 864, 52), (722, 836, 34)],
             [(862, 852, 46), (806, 872, 38)]):
    blob(pile, outline_w=7)
for cx, cy, r in ((196, 852, 30), (512, 864, 34), (736, 852, 30)):
    curve(bez((cx - r, cy), (cx, cy + r * 0.65), (cx + r, cy)), 7, FLUFF_SH)
# stuffing trail spilling from sofa to floor
for tx, ty, ts in ((300, 772, 0.8), (356, 806, 0.7), (724, 772, 0.8),
                   (668, 806, 0.7), (512, 818, 0.75)):
    tuft(tx, ty, ts)
# floating tufts still in the air, with drift dots
for tx, ty, ts in ((196, 300, 0.85), (828, 300, 0.85), (150, 500, 0.7),
                   (874, 500, 0.7), (250, 150, 0.65), (774, 150, 0.65),
                   (512, 66, 0.7)):
    tuft(tx, ty, ts)
    for k in range(3):
        circle(tx - 34 - k * 20, ty + 26 + k * 8, 3.6 - k * 0.7, INK, alpha=150)
# the untouched chew toy, pointedly ignored, bottom left
toy = rot_pts(150, 938, [(-52, -13), (52, -13), (52, 13), (-52, 13)], -16)
shape(toy, (214, 84, 96), 7)
for dx, dy in ((-56, -18), (-56, 18), (56, -18), (56, 18)):
    p = rot_pts(150, 938, [(dx, dy)], -16)[0]
    ell_shape(p[0], p[1], 21, 21, (214, 84, 96), 7)
stripe = rot_pts(150, 938, [(-10, -13), (10, -13), (10, 13), (-10, 13)], -16)
polygon(stripe, CREAM)
# a few stray feathers of fluff scattered on the rug
for _ in range(26):
    x = rng.uniform(90, 934); y = rng.uniform(820, 985)
    if math.hypot(x - 512, (y - 905) * 2.6) < 430:
        ellipse(x, y, rng.uniform(7, 13), rng.uniform(3.5, 6), FLUFF, alpha=220)

# halftone-ish shading on sofa sides
for _ in range(150):
    side = rng.choice((0, 1))
    x = rng.uniform(84, 180) if side == 0 else rng.uniform(844, 940)
    y = rng.uniform(480, 760)
    circle(x, y, 3.2, TEAL_DK, alpha=120)

# ---------------------------------------------------------------- downsample + vignette
out = bytearray(OUT * OUT * 3)
for y in range(OUT):
    dy = (y - OUT / 2) / (OUT / 2)
    row = y * 2 * W * 3
    orow = y * OUT
    for x in range(OUT):
        dx = (x - OUT / 2) / (OUT / 2)
        r = math.sqrt(dx * dx + dy * dy)
        f = 1.0 - 0.20 * max(0.0, r - 0.62) ** 1.5
        i = row + x * 6
        j = (orow + x) * 3
        out[j]     = int((buf[i] + buf[i + 3] + buf[i + W * 3] + buf[i + W * 3 + 3]) * 0.25 * f)
        out[j + 1] = int((buf[i + 1] + buf[i + 4] + buf[i + W * 3 + 1] + buf[i + W * 3 + 4]) * 0.25 * f)
        out[j + 2] = int((buf[i + 2] + buf[i + 5] + buf[i + W * 3 + 2] + buf[i + W * 3 + 5]) * 0.25 * f)

# ---------------------------------------------------------------- PNG encode
def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

raw = b"".join(b"\x00" + bytes(out[y * OUT * 3:(y + 1) * OUT * 3])
               for y in range(OUT))
png = (b"\x89PNG\r\n\x1a\n" +
       chunk(b"IHDR", struct.pack(">IIBBBBB", OUT, OUT, 8, 2, 0, 0, 0)) +
       chunk(b"IDAT", zlib.compress(raw, 9)) +
       chunk(b"IEND", b""))

path = "/output/entry.png" if os.path.isdir("/output") else "./entry.png"
with open(path, "wb") as fh:
    fh.write(png)
print(f"wrote {path} ({len(png)} bytes)")
