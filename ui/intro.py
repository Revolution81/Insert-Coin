"""Full-screen pixel landscapes for the startup logo. No wallet data is drawn."""
import math
from random import Random

from . import scenes
from .scenes import disc, mix, rgb

# Bright top highlight through the lower edge of the lettering, then extrusion.
PAINT = {
    "NEON BAY": ("#ffffff", "#9cfcff", "#53e6ff", "#a882ff", "#ff76ce", "#942667"),
    "SAKURA": ("#fff8dc", "#ffe3ae", "#ffc4a7", "#ff9b96", "#fb7397", "#93234b"),
    "AURORA": ("#ffffff", "#cdfff8", "#86ffdc", "#36e4cc", "#47bdfd", "#155489"),
    "ORBIT": ("#fffceb", "#fceaff", "#ddcbff", "#bf99ff", "#927aff", "#592786"),
    "REMASTERED": ("#fffbd8", "#ffe079", "#ffca44", "#ff9724", "#e36619", "#912439"),
}


def skyline(d, rng):
    # The setting sun sits in the gap between the two banks of towers.
    for y in range(-30, 31):
        w = int(math.sqrt(920 - y*y))
        if y < 1 or y % 5 not in (0, 1):
            d.line((258-w, 75+y, 258+w, 75+y), mix((255, 244, 122), (255, 53, 118), (y+30)/60))
    for layer, color in enumerate(("#68236a", "#301851", "#100e30")):
        x = -2
        while x < 320:
            w = rng.randint(6, 15)
            high = 63 if x < 67 or x > 286 else 29
            y = 109 - rng.randint(9, high) + layer*4
            if 225 < x < 282:
                y = max(y, 93)
            edge = rng.choice(("#fb51ce", "#8952ff", "#3fe3fa"))
            if rng.randrange(3) == 0:
                d.line((x+3, y-9, x+3, y), color)
                d.point((x+3, y-9), "#ff7dab")
            d.rectangle((x, y, x+w, 111), color)
            d.line((x, y, x+w-1, y), edge)
            for row in range(y+3, 110, 4):
                for col in range(x+2, x+w-1, 3):
                    if rng.random() < .42:
                        d.line((col, row, col+1, row), edge)
            x += w+1
    d.rectangle((0, 111, 319, 169), "#170c32")
    for x in range(-720, 1080, 80):
        d.line((160, 104, x, 170), "#70258a")
    for y in (112, 115, 120, 127, 137, 151, 169):
        d.line((0, y, 319, y), "#b738ae")


def winter(d, rng):
    for x in range(320):
        y = round(43 + 15*math.sin(x/30) + 6*math.sin(x/13))
        intensity = rng.uniform(.5, 1)
        for j in range(-37, 18):
            v = max(0, 1-abs(j)/(37 if j < 0 else 18))
            d.point((x, y+j), mix((8, 31, 58), (69, 255, 180), intensity*v*v))
    disc(d, 280, 35, 13, "#d2fff8")
    disc(d, 285, 31, 12, "#0c3047")
    for x, y in [(12, 76), (112, 77), (192, 80), (300, 72), (248, 58), (62, 52)]:
        w = 120-y
        d.polygon([(x-w, 120), (x, y), (x+w, 120)], "#316c91")
        d.polygon([(x-12, 120), (x, y), (x+w, 120)], "#123056")
        d.polygon([(x-w//2, y+w//2), (x, y), (x+19, y+19), (x+4, y+10),
                   (x-7, y+24), (x-6, y+14)], "#b7fff6")
    d.rectangle((0, 118, 319, 169), "#0b3553")
    for _ in range(240):
        x, y = rng.randrange(320), rng.randrange(118, 169)
        d.line((x, y, x+rng.randrange(2, 15), y), rng.choice(("#156183", "#35a6aa", "#0e4568")))
    for side in (0, 1):
        for i in range(0, 95, 5):
            x = 319-i if side else i
            h = rng.randint(13, 40) + (95-i)//3
            for j in range(4):
                y = 147-h+j*h//6
                d.polygon([(x, y), (x-3-j*2, y+h//2), (x+3+j*2, y+h//2)], "#07152d")
            d.line((x, 147-h, x, 157), "#07152d", 2)


def blossom(d, rng):
    # Mountaintop, shrine and flowering boughs on either shore.
    disc(d, 265, 75, 29, "#ffe4b2")
    for x, y in [(215, 72), (268, 62), (247, 85)]:
        d.line((x, y, x+42, y), "#ff9486")
    d.polygon([(-20, 128), (69, 63), (161, 123), (209, 89), (320, 128)], "#753050")
    d.polygon([(46, 80), (69, 63), (96, 81), (74, 74), (66, 80), (65, 73)], "#ffc6ab")
    ink = "#260f28"
    d.line((270, 49, 270, 139), ink, 2)
    for y, w in [(64, 15), (81, 20), (99, 26)]:
        d.rectangle((275-w, y+4, 265+w, y+22), ink)
        for x in range(278-w, 265+w, 6):
            d.rectangle((x, y+9, x+2, y+14), "#ffad66")
        d.polygon([(270-w, y), (274-w, y+3), (270, y-6), (266+w, y+3),
                   (270+w, y), (268+w, y+6), (272-w, y+6)], ink)
        d.line((272-w, y+6, 268+w, y+6), "#ed5756")
    d.polygon([(0, 103), (145, 138), (320, 104), (320, 170), (0, 170)], ink)
    d.line([(3, 125), (20, 78), (10, 41), (47, 13)], ink, 9)
    d.line([(18, 84), (41, 63), (72, 61)], ink, 4)
    for x, y in [(3, 36), (25, 24), (53, 12), (7, 12), (47, 62), (65, 57),
                 (315, 25), (298, 14), (287, 9), (308, 108), (34, 112), (312, 40)]:
        for _ in range(88):
            disc(d, x+rng.randint(-18, 18), y+rng.randint(-9, 9), rng.randint(1, 3),
                 rng.choice(("#972a54", "#e74c76", "#ff8897", "#ffc2b9")))


def space(d, rng):
    scenes.orbit(d, rng, foreground=False, offset=29)
    disc(d, 43, 86, 20, "#b7edff")
    disc(d, 39, 88, 19, "#685ed1")
    disc(d, 34, 91, 17, "#32255f")
    for x, y in [(26, 33), (79, 59), (275, 114), (188, 6), (92, 104)]:
        for j in range(21):
            d.point((x+j, y-j//2), mix((255, 240, 198), (44, 27, 85), j/20))
    for layer, col in enumerate(("#463171", "#241941", "#110e29")):
        points = [(x, int(106+layer*16+26*math.sin(x/99)+rng.randrange(-8, 8)))
                  for x in range(0, 337, 16)]
        d.polygon(points+[(336, 170), (0, 170)], col)
        d.line(points, "#815394")


def landscape_background(img, d, name):
    if name == "REMASTERED":
        from .remastered import landscape
        img.paste(landscape(0))
        d.rectangle((0, 0, 319, 12), "#090c31")
    else:
        rng = Random(901)
        _, _, _, night, sunset = scenes.LOOKS[name]
        for y in range(170):
            d.line((0, y, 319, y), mix(rgb(night), rgb(sunset), min(1, (y//4/30)**2)))
        for _ in range(185):
            d.point((rng.randrange(320), rng.randrange(126)), rng.choice(("#8b89e4", "#ffe2cd")))
        {"NEON BAY": skyline, "SAKURA": blossom, "AURORA": winter, "ORBIT": space}[name](d, rng)


def paint(img, d, name):
    landscape_background(img, d, name)
    rim = scenes.LOOKS[name][1]
    d.rounded_rectangle((100, 101, 220, 138), 6, "#0b0c29", rim)
    d.line((0, 151, 319, 151), rim)
    d.rectangle((0, 152, 319, 169), "#090a21")


def animate(d, name, tick):
    if name == "SAKURA":
        for i in range(18):
            x = (i*53+tick*2) % 320
            y = (i*29+tick) % 150
            if x < 60 or x > 259:
                d.line((x, y, x+2, y-1), "#ffb6bc")
    elif name == "NEON BAY":
        for i in range(6):
            x = (tick*5+i*53) % 320
            if x < 91 or x > 228:
                d.line((x, 114, x+6, 114), "#8fffff")
    else:
        for i, (x, y) in enumerate(((23, 15), (82, 59), (230, 9), (304, 24), (48, 54))):
            if (tick+i*5) % 20 < 4:
                d.line((x-2, y, x+2, y), "#fffcd9")
                d.line((x, y-2, x, y+2), "#fffcd9")
