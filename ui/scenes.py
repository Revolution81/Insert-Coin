"""Native 320 x 170 scenery and home controls. No files or wallet data in the cache."""
import math
import random
from functools import lru_cache

from PIL import Image, ImageDraw

# panel, rim, selected tile, night, horizon
LOOKS = {
    "NEON BAY": ((48, 25, 91), "#48efff", "#ff83d9", "#0e0926", "#fd467c"),
    "SAKURA": ((94, 32, 66), "#ffacba", "#ffcf95", "#200e26", "#ff795d"),
    "AURORA": ((12, 62, 75), "#5bfdd2", "#abf9ff", "#04152b", "#249eb1"),
    "ORBIT": ((40, 40, 86), "#b7a5ff", "#ffbe67", "#100e2b", "#7548b5"),
    "REMASTERED": ((38, 79, 186), "#e2efff", "#ffca44", "#090d30", "#af5699"),
}
NAMES = ("CLASSIC", *LOOKS)


def valid(name):
    return name if name in NAMES else "CLASSIC"


def mix(a, b, f):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


def rgb(color):
    return tuple(bytes.fromhex(color[1:]))


def disc(d, x, y, r, color):
    d.ellipse((x-r, y-r, x+r, y+r), color)


def city(d, rng):
    for i in range(-20, 21):
        w = int(math.sqrt(420 - i*i))
        if i < 1 or i % 4:
            d.line((263-w, 41+i, 263+w, 41+i), mix((255, 239, 132), (255, 58, 106), (i+20)/40))
    for layer, base in enumerate(("#7d306c", "#351b56", "#130f32")):
        x = 194
        while x < 320:
            w = rng.randrange(6, 14)
            y = rng.randrange(30, 55) + layer*5 + max(0, 18-abs(263-x))
            y = min(67, y)
            if rng.randrange(3) == 0:
                d.line((x+3, y-6, x+3, y), base)
                d.point((x+3, y-6), "#ff5d99")
            d.rectangle((x, y, x+w, 70), base)
            glow = rng.choice(("#e54aaf", "#4ce4ff", "#936fff"))
            d.line((x, y, x+w-1, y), glow)
            for j in range(y+3, 69, 3):
                for k in range(x+2, x+w-1, 3):
                    if rng.random() < .35:
                        d.line((k, j, k+1, j), glow)
            x += w+1
    for x, y in [(232, 33), (298, 22)]:
        d.rectangle((x-4, y+8, x+4, 68), "#11132e")
        d.line((x, y-6, x, y+8), "#f961b5")
        d.rectangle((x-2, y+3, x+2, y+9), "#38246c")
        for h in range(y+9, 60, 4):
            d.line((x-4, h, x+1, h), "#39cfed")
        d.line((x+4, y+8, x+4, 62), "#ff59ab")
    d.rectangle((201, 68, 319, 77), "#261345")
    for _ in range(50):
        x, y = rng.randrange(202, 320), rng.randrange(68, 76)
        d.line((x, y, x+rng.randrange(1, 8), y), rng.choice(("#90419e", "#3b9eb6", "#ff659c")))


def sakura(d, rng):
    disc(d, 262, 39, 19, "#ffe2b1")
    for x, y in [(236, 35), (275, 47), (210, 49)]:
        d.line((x, y, x+20, y), "#ff9a84")
        d.line((x+6, y-2, x+16, y-2), "#ffb492")
    d.polygon([(189, 69), (231, 39), (263, 60), (308, 43), (320, 65), (320, 78)], "#743550")
    d.polygon([(219, 48), (231, 39), (245, 48), (232, 44), (229, 47), (227, 45)], "#ffc4ac")
    ink = "#260f28"
    d.line((276, 22, 276, 68), ink, 2)
    for y, w in [(32, 11), (42, 14), (53, 17)]:
        d.rectangle((279-w, y+4, 273+w, y+14), ink)
        for dx in range(282-w, 273+w, 4):
            d.rectangle((dx, y+6, dx+1, y+9), "#ff9b62")
        d.polygon([(276-w, y+2), (279-w, y+3), (276, y-3), (273+w, y+3),
                   (276+w, y+2), (274+w, y+5), (278-w, y+5)], ink)
        d.line((278-w, y+5, 274+w, y+5), "#d45058")
    d.polygon([(180, 77), (248, 69), (282, 64), (320, 58), (320, 78)], ink)
    d.line([(318, 69), (307, 49), (311, 31), (294, 18)], ink, 5)
    d.line([(309, 48), (300, 38), (294, 37)], ink, 2)
    for x, y in [(316, 20), (303, 21), (291, 16), (295, 34), (315, 34), (307, 61), (232, 65)]:
        for _ in range(55):
            u, v = x+rng.randint(-9, 9), y+rng.randint(-4, 5)
            disc(d, u, v, rng.randrange(1, 3), rng.choice(("#982f55", "#df5075", "#ff8993", "#ffc0ae")))
    for _ in range(24):
        x, y = rng.randrange(209, 315), rng.randrange(16, 68)
        d.line((x, y, x+1, y-1), "#ffacb9")


def aurora(d, rng):
    for x in range(180, 320):
        y = int(30 + 8*math.sin(x/15) + 3*math.sin(x/6))
        strength = rng.uniform(.6, 1)
        for j in range(-21, 9):
            f = max(0, 1-abs(j)/(22 if j < 0 else 9))
            d.point((x, y+j), mix((10, 37, 66), (60, 255, 184), strength*f*f))
    disc(d, 286, 27, 8, "#d8fff6")
    disc(d, 289, 24, 7, "#0c334c")
    for x, y, w in [(217, 44, 34), (279, 47, 30), (251, 34, 40), (314, 39, 28)]:
        d.polygon([(x-w, 71), (x, y), (x+w, 71)], "#1e5779")
        d.polygon([(x-5, 71), (x, y), (x+w, 71)], "#122a51")
        d.polygon([(x-w//2, (71+y)//2), (x, y), (x+w//3, y+(71-y)//3),
                   (x+2, y+5), (x-4, y+12), (x-3, y+7)], "#acf6f2")
    d.rectangle((190, 65, 320, 77), "#145778")
    for _ in range(40):
        x, y = rng.randrange(207, 320), rng.randrange(66, 76)
        d.line((x, y, x+5, y), "#50cfca" if abs(x-282)<9 else "#238ba1")
    for x in list(range(193, 250, 4))+list(range(296, 324, 4)):
        h = rng.randint(10, 31)
        for j in range(3):
            y = 74-h+j*h//5
            d.polygon([(x, y), (x-j-3, y+h//2), (x+j+3, y+h//2)], "#071c30")
        d.line((x, 68, x, 76), "#071c30", 2)


def orbit(d, rng, foreground=True, offset=0):
    for x, y, r in [(216, 31, 5), (308, 55, 8)]:
        disc(d, x, y+offset, r, "#ecd4ff")
        disc(d, x+2, y+1+offset, r-1, "#634887")
    for front in (False, True):
        for radius, color in [(52, "#8f74ca"), (49, "#ffb773"), (47, "#ffe8bc"), (44, "#c17883")]:
            for i in range(360):
                a = math.pi * i / 360
                u, v = radius*math.cos(a), radius*.17*math.sin(a)*(1 if front else -1)
                d.point((round(265+u+.34*v), round(42+offset+v-.34*u)), color)
        if not front:
            for j in range(-23, 24):
                w = int(math.sqrt(545-j*j))
                c = ("#ffe4a2", "#ffbb66", "#fd904e", "#ffb365", "#eb6158",
                     "#cb445f", "#e05269", "#9c3862", "#672855", "#48204f")[(j+23)*10//47]
                d.line((265-w, 42+offset+j, 265+w, 42+offset+j), c)
                d.line((266+int(w*.63), 42+offset+j, 265+w, 42+offset+j), mix(rgb(c), (45, 13, 65), .48))
    if not foreground:
        return
    d.polygon([(189, 56), (223, 67), (244, 63), (263, 72), (286, 69), (307, 57),
               (319, 61), (319, 78), (189, 78)], "#201637")
    d.line([(266, 73), (286, 69), (307, 57), (319, 61)], "#ab72dd")


@lru_cache(maxsize=4)
def scene(name):
    if name == "REMASTERED":
        from .remastered import landscape
        return landscape(0).copy()
    panel, rim, _, night, horizon = LOOKS[name]
    img = Image.new("RGB", (320, 170), night)
    d = ImageDraw.Draw(img)
    rng = random.Random(47)
    for y in range(12, 78):
        d.line((0, y, 319, y), mix(rgb(night), rgb(horizon), ((y-12)//3)/22))
    for _ in range(96):
        x, y = rng.randrange(320), rng.randrange(14, 66)
        d.point((x, y), "#f4dfff")
    {"NEON BAY": city, "SAKURA": sakura, "AURORA": aurora, "ORBIT": orbit}[name](d, rng)
    mask = Image.new("L", img.size)
    m = ImageDraw.Draw(mask)
    for x in range(240):
        m.line((x, 0, x, 77), max(0, min(238, (240-x)*9)))
    img.paste(night, (0, 0, 320, 170), mask)
    for y in range(78, 170):
        d.line((0, y, 319, y), mix(rgb(night), panel, (170-y)/165))
    for side in (0, 319):
        sign = 1 if side == 0 else -1
        for j in range(3):
            x = side + sign*j*5
            d.line((x, 164, x+sign*4, 158), rim)
    return img


# Original 11-pixel glyphs, ordered like HomeScreen.ITEMS.
ICONS = (
    ("...#####...", "......##...", ".....#.#...", "....#..#...", "...#...#...", "..#........", ".#.........", "#.........."),
    (".......#...", "......#....", ".#...#.....", ".#..#......", ".#.#.......", ".##........", ".#####.....", "...........", "#########.."),
    ("..######...", ".#......#..", "..######...", ".#......#..", "..######...", ".#......#..", "..######...", ".#......#..", "..######..."),
    ("...#####...", "..#.....#..", ".#...#...#.", "##...#...#.", ".#...###.#.", ".........#.", ".#.......#.", "..#.....#..", "...#####..."),
    (".....#.....", "...#####...", ".##.....##.", "...........", "...#####...", "..#.....#..", "...........", "....###....", ".....#....."),
    ("....###....", ".##.###.##.", ".#########.", "..##...##..", "###.....###", "..##...##..", ".#########.", ".##.###.##.", "....###...."),
)


@lru_cache(maxsize=2)
def lock_landscape(name):
    """Frame the prompt with the landscape and keep the footer clear for text."""
    from .intro import landscape_background
    _, rim, _, night, _ = LOOKS[name]
    img = Image.new("RGB", (320, 170), night)
    d = ImageDraw.Draw(img)
    landscape_background(img, d, name)
    # Reframe the landmarks in the narrow gutters beside the PIN window.
    right = {"SAKURA": 270, "REMASTERED": 278, "NEON BAY": 260,
             "AURORA": 278, "ORBIT": 265}[name]
    img.paste(img.crop((right-20, 12, right+20, 133)), (280, 12))
    d.rectangle((40, 12, 279, 132), night)
    d.rectangle((0, 133, 319, 169), night)
    d.line((0, 133, 319, 133), rim)
    return img


def controls(d, name, items, selected, theme):
    _, rim, hot, night, _ = LOOKS[name]
    for n, label in enumerate(items):
        x, y = 6+104*(n % 3), 76+26*(n//3)
        active = n == selected
        face = hot if active else theme.PAL["win_top"]
        ink = night if active else rim
        d.rounded_rectangle((x, y, x+99, y+22), radius=4, fill=face,
                            outline="#fff5da" if active else mix(rgb(night), rgb(rim), .52))
        if active:
            d.line((x+4, y+1, x+95, y+1), "#fff5da")
        for j, row in enumerate(ICONS[n]):
            for i, pixel in enumerate(row):
                if pixel == "#":
                    d.point((x+8+i, y+7+j), ink)
        theme.text(d, (x+25, y+7), label, theme.BODY, night if active else "white", not active)
