"""Classic Remastered. Cached landscapes contain no wallet data."""

from functools import lru_cache
from random import Random
import math
import time

from PIL import Image, ImageDraw
from . import theme as t
from .widgets import Screen, fmt_sats
from .input import Kind

NAME = "REMASTERED"
ink = "#080926"
gold = "#ffca44"
white = "#fff7d5"
blue = "#63edff"


class Art:
    def __init__(self, img, draw):
        self.img = img
        self.draw = draw

    def rect(self, a, b, c, d, col, outline=None):
        self.draw.rectangle((a, b, c, d), col, outline)

    def line(self, p, c, w=1):
        self.draw.line(p, c, w)

    def poly(self, p, c):
        self.draw.polygon(p, c)

    def disk(self, x, y, r, c):
        self.draw.ellipse((x - r, y - r, x + r, y + r), c)

    def txt(self, x, y, s, c="white", f=t.BODY, a="left"):
        t.text(self.draw, (x, y), s, f, c, align=a)

    def star(self, x, y, r=2, c=white):
        self.line((x - r, y, x + r, y), c)
        self.line((x, y - r, x, y + r), c)
        self.draw.point((x, y), "white")

    def gem(self, x, y, c):
        self.poly([(x - 4, y), (x, y - 4), (x + 4, y), (x, y + 4)], ink)
        self.poly([(x - 3, y), (x, y - 3), (x + 3, y), (x, y + 3)], c)
        self.line((x - 1, y, x, y - 1), "white")

    def world(self, drift):
        random = Random(26)
        for i, c in enumerate(
            [
                "#090c31",
                "#0e1344",
                "#171957",
                "#22216d",
                "#35257c",
                "#512c88",
                "#784198",
                "#af5699",
                "#ef898e",
                "#ffb887",
            ]
        ):
            self.rect(0, 12 + i * 10, 319, 21 + i * 10, c)
        for i in range(133):
            x = random.randrange(320)
            y = random.randrange(14, 83)
            self.draw.point((x, y), random.choice(["#726ab7", "#bdbfff", "#8f93fd"]))
        for x, y in [(12, 27), (76, 20), (143, 48), (193, 26), (222, 44), (308, 24), (41, 57)]:
            self.star(x, y, 1)
        for r, c in [(23, "#25246c"), (20, "#363687"), (17, "#575ca8"), (15, "#91baff"), (14, "#e0faff")]:
            self.disk(262, 37, r, c)
        for x, y, r in [(255, 33, 3), (258, 29, 1), (268, 44, 3), (261, 47, 1)]:
            self.disk(x, y, r, "#c3e4ff")
        for x, y in [(227, 46), (295, 39), (63, 61), (2, 50), (190, 67)]:
            for j in range(12):
                a = x + random.randrange(-19, 18) + drift
                h = y + random.randrange(5)
                self.line((a, h, a + random.randrange(5, 20), h), "#6862b8" if h > y + 1 else "#49439e")
        for i in range(2):
            for x in range(-10, 350, 29):
                y = random.randrange(54, 81) + i * 18
                self.poly([(x - 46, 114), (x, y), (x + 52, 114)], ["#54429b", "#2f3279"][i])
                self.poly(
                    [(x - 46, 114), (x, y), (x - 6, y + 19), (x - 11, y + 18), (x - 19, 114)],
                    ["#8774cb", "#4955ac"][i],
                )
                self.poly(
                    [
                        (x - 11, y + 14),
                        (x, y),
                        (x + 10, y + 10),
                        (x + 1, y + 5),
                        (x - 3, y + 11),
                        (x - 3, y + 7),
                    ],
                    "#b1a8fe",
                )
        self.rect(0, 109, 319, 169, "#15194e")
        for i in range(220):
            x = random.randrange(320)
            y = random.randrange(109, 158)
            self.line(
                (x, y, x + random.randrange(2, 15), y),
                random.choice(
                    ["#2c3171", "#344599", "#463d89"] if abs(x - 255) > 15 else ["#e9b3d8", "#7d7bcf"]
                ),
            )
        self.poly(
            [(174, 112), (198, 92), (222, 87), (252, 61), (284, 54), (319, 75), (319, 115)], "#101438"
        )
        for x, y, w in [
            (245, 55, 4),
            (255, 47, 5),
            (291, 41, 5),
            (304, 53, 4),
            (279, 29, 6),
            (267, 43, 4),
            (283, 54, 5),
            (260, 58, 5),
        ]:
            self.rect(x - w, y + 9, x + w, 74, ink)
            self.rect(x - w + 1, y + 10, x, 69, "#525699")
            self.rect(x + 1, y + 10, x + w - 1, 68, "#282d69")
            self.poly([(x - w - 2, y + 10), (x, y - 4), (x + w + 2, y + 10)], ink)
            self.poly([(x - w, y + 8), (x, y - 3), (x, y + 8)], "#4b9cdb")
            self.line((x - w, y + 10, x + w, y + 10), "#9098e9")
            for j in range(y + 13, 69, 6):
                self.rect(x - 2, j, x - 1, j + 2, "#ffdf72")
                self.line((x + 2, j, x + 2, j + 1), "#ff9c40")
            if y < 40:
                self.line((x, y - 4, x, y - 12), gold)
                self.poly([(x + 1, y - 12), (x + 10, y - 10), (x + 1, y - 8)], "#ff5060")
        for x in range(0, 326, 3):
            h = random.randint(5, 20)
            y = int(113 - 47 * math.exp(-(((x - 280) / 50) ** 2)) - 24 * math.exp(-((x / 36) ** 2)))
            for j in range(3):
                self.poly(
                    [
                        (x, y - h + j * 4),
                        (x - 2 - j, y - h // 2 + j * 4),
                        (x + 2 + j, y - h // 2 + j * 4),
                    ],
                    "#0d1031",
                )
            self.line((x, y - h, x, y + 3), ink)
        for i in range(95):
            x = random.randrange(320)
            y = random.randrange(151, 170)
            if x < 46 or x > 273:
                self.line((x, y, x + 2, y - 5), ink, 2)
                self.draw.point((x, y - 5), random.choice([gold, "#9780ff", "#366ba6"]))

    def panel(self, x, y, w, h):
        for i, c in enumerate([ink, "#efffff", "#919bd8", "#333868", "#080d44"]):
            self.draw.rounded_rectangle((x + i, y + i, x + w - i, y + h - i), max(1, 6 - i), c)
        for j in range(5, h - 4):
            f = (j - 5) / (h - 9)
            self.line(
                (x + 5, y + j, x + w - 5, y + j),
                tuple(int(a + (b - a) * f) for a, b in zip(t.PAL["win_top"], t.PAL["win_bot"])),
            )
        for u in (x + 3, x + w - 3):
            for v in (y + 3, y + h - 3):
                self.gem(u, v, blue)

    def chest(self, x, y, progress):
        random = Random(44)
        for i in range(int(12 * progress)):
            x1 = x + random.randint(-34, 34)
            y1 = y - random.randint(12, 37)
            self.line((x, y, x1, y1), "#ffb434", 2)
        for i in (0, 1):
            a = y - 19 - int(5 * progress) if not i else y
            self.draw.rounded_rectangle((x - 25, a, x + 25, a + 21), 4, ink)
            self.rect(x - 23, a + 2, x + 23, a + 19, "#ab4121", gold)
            for j in range(4, 19, 5):
                self.line((x - 22, a + j, x + 22, a + j), "#69201c")
            if not i and progress > 0.2:
                self.rect(x - 20, a + 5, x + 20, a + 18, "#47172c")
            for u in (x - 20, x + 14):
                self.rect(u, a + 2, u + 5, a + 19, gold, "#b66719")
                self.line((u + 1, a + 3, u + 1, a + 17), white)
                for v in [a + 5, a + 15]:
                    self.disk(u + 3, v, 1, "#844224")
            if not i and progress > 0.2:
                for j in range(int(33 * progress)):
                    u = x + random.randint(-21, 21)
                    v = y + random.randint(-9, 0)
                    self.disk(u, v, 4, "#d97614")
                    self.disk(u, v - 1, 3, gold)
                    self.draw.point((u - 1, v - 3), white)
        self.rect(x - 24, y + 1, x + 24, y + 4, gold)
        self.rect(x - 5, y + 1, x + 5, y + 12, ink, gold)
        self.gem(x, y + 6, blue)
        if progress < 0.4:
            return
        t.coin(self.img, (x - 8, y - 15 - int(22 * progress)), 1)
        for u, v in [(-31, -10), (28, -24), (12, -31), (-16, -36), (32, 4)]:
            self.star(x + u, y + v)

    def ship(self, x, y):
        for i in range(6):
            self.line((x - 60 - i * 3, y - 10 + i * 5, x - 40, y - 10 + i * 5), "#b8bcff")
        for a in [-23, -10, 10, 23]:
            self.line((x + a, y, x + a // 2, y + 19), gold)
        self.poly(
            [(x - 29, y + 11), (x + 25, y + 12), (x + 34, y + 7), (x + 19, y + 24), (x - 14, y + 24)], ink
        )
        self.poly([(x - 25, y + 13), (x + 29, y + 12), (x + 17, y + 22), (x - 12, y + 22)], "#b44e24")
        self.line((x - 26, y + 12, x + 29, y + 12), gold, 2)
        for a in range(-12, 21, 7):
            self.disk(x + a, y + 17, 2, ink)
            self.disk(x + a, y + 17, 1, blue)
        for a in (-1, 1):
            self.poly([(x - 26, y - 10), (x - 46, y - 11 + a * 16), (x - 41, y - 10)], "#f35446")
        for r, c in [(20, ink), (18, "#9a301d"), (15, "#ff6644"), (10, "#ffae47"), (5, "#fff0a1")]:
            self.draw.ellipse((x - 36, y - 10 - r, x + 36, y - 10 + r), c)
        for a in [-24, -12, 12, 24]:
            h = int(18 * math.sqrt(1 - (a / 36) ** 2))
            self.line((x + a, y - 10 - h, x + a, y - 10 + h), ink, 3)
            self.line((x + a, y - 10 - h, x + a, y - 10 + h), gold)
        t.coin(self.img, (x - 8, y - 18), 1)
        for u, v in [(44, -7), (27, -30), (-32, 19)]:
            self.star(x + u, y + v)

    def icon(self, x, y, n):
        if n == 0:
            self.poly([(x, y + 4), (x + 14, y), (x + 10, y + 12), (x + 6, y + 7)], white)
            self.line((x + 6, y + 7, x + 13, y + 1), "#5c9ecb")
            self.poly([(x + 5, y + 6), (x + 5, y + 11), (x + 8, y + 8)], "#72bfff")
        if n == 1:
            self.rect(x, y + 2, x + 14, y + 12, "#c35424", gold)
            self.line((x, y + 6, x + 14, y + 6), gold)
            self.rect(x + 6, y + 5, x + 8, y + 8, white)
        if n == 2:
            for u, v in [(0, 5), (6, 1)]:
                for j in range(3):
                    self.draw.ellipse(
                        (x + u, y + v + 5 - 3 * j, x + u + 8, y + v + 9 - 3 * j), "#ffac21", white
                    )
        if n == 3:
            self.rect(x + 2, y, x + 12, y + 12, "#ffda95")
            self.line((x, y, x + 12, y), "#ef953c", 2)
            self.line((x + 2, y + 12, x + 14, y + 12), "#ef953c", 2)
            for j in (3, 6, 9):
                self.line((x + 4, y + j, x + 9, y + j), "#944921")
        if n == 4:
            self.poly(
                [
                    (x, y + 2),
                    (x + 7, y),
                    (x + 14, y + 2),
                    (x + 11, y + 10),
                    (x + 7, y + 14),
                    (x + 3, y + 10),
                ],
                blue,
            )
            self.gem(x + 7, y + 6, "#1653be")
        if n == 5:
            for j in range(8):
                a = j * math.pi / 4
                self.disk(x + 7 + round(5 * math.cos(a)), y + 6 + round(5 * math.sin(a)), 2, "#cadcff")
            self.disk(x + 7, y + 6, 5, "#92aed8")
            self.disk(x + 7, y + 6, 3, ink)
            self.disk(x + 7, y + 6, 1, blue)


@lru_cache(maxsize=6)
def landscape(drift):
    img, d = t.new_canvas()
    Art(img, d).world(drift)
    return img


def backdrop(img, d, now, home=False):
    img.paste(landscape(int(now * 0.65) % 6))
    a = Art(img, d)
    for i, (x, y) in enumerate(
        [(12, 27), (76, 20), (143, 48), (193, 26), (222, 44), (308, 24), (41, 57)]
    ):
        if int(now * 4 + i * 3) % 13 in (0, 1):
            a.star(x, y, 2)
    if home:
        img.paste("#090d30", (0, 0, 320, 170), shade())
    return a


@lru_cache(maxsize=1)
def shade():
    fade = Image.new("L", (320, 170))
    f = ImageDraw.Draw(fade)
    for x in range(238):
        f.line((x, 12, x, 71), min(199, (238 - x) * 10))
    return fade


@lru_cache(maxsize=1)
def footer_shade():
    mask = Image.new("L", (320, 38))
    draw = ImageDraw.Draw(mask)
    for x in range(320):
        draw.line((x, 0, x, 37), min(155, x * 2, (319 - x) * 2))
    return mask


@lru_cache(maxsize=1)
def coin_face():
    img = Image.new("RGBA", (32, 32))
    t.coin(img, (0, 0), 2)
    return img


def coin(img, d, now):
    angle = min(1, (now % 4) / 1.35) * math.tau
    width = max(4, round(abs(math.cos(angle)) * 32))
    face = coin_face().resize((width, 32), Image.Resampling.NEAREST)
    x = 29 - width // 2
    if width < 29:
        d.ellipse((x - 2, 25, x + width + 1, 56), "#d57a10")
    img.paste(face, (x, 25), face)
    Art(img, d).star(39, 27, 2 + int(now * 3) % 2)
    Art(img, d).star(12, 50)


def controls(d, items, selected, now):
    a = Art(None, d)
    a.panel(5, 71, 309, 53)          # ends at y 124, like the other themes' tiles
    for i, s in enumerate(items):
        x, y = 12 + 100 * (i % 3), 77 + 22 * (i // 3)
        if i == selected:
            d.rounded_rectangle((x, y, x + 96, y + 19), 4, "#152265", gold if int(now * 3) % 2 else white)
            k = x + int(now * 3) % 2
            a.poly([(k + 3, y + 4), (k + 10, y + 9), (k + 3, y + 14)], gold)
        a.icon(x + 14, y + 3, i)
        a.txt(x + 34, y + 6, s, gold if i == selected else "white")


class PaymentScreen(Screen):
    """Optional receipt over the existing QR or transaction details."""

    def __init__(self, delta, status):
        self.delta = delta
        self.status = status
        self.start = time.monotonic()
        self.title = "PAYMENT RECEIVED" if delta > 0 else "PAYMENT SENT"

    @property
    def animated(self):
        return (time.monotonic() - self.start) < 3

    def handle(self, ev, app):
        if ev.kind is Kind.SELECT:
            app.pop()
        else:
            super().handle(ev, app)

    def render(self, app, frame):
        img, d = t.new_canvas()
        now = time.monotonic()
        age = max(0, now - self.start)
        a = backdrop(img, d, now)
        if self.delta > 0:
            a.chest(151, 66, min(1, age * 1.6))
        else:
            a.ship(150 - int(107 * max(0, 1 - age / 1.2) ** 2), 58 + round(2 * math.sin(age * 4)))
        a.panel(39, 92, 241, 58)
        a.txt(160, 102, self.title, white, t.BODY, "center")
        amount = fmt_sats(self.delta, True)
        big = t.BIG.width(amount) <= 224
        a.txt(160, 116 if big else 119, amount, gold, t.BIG if big else t.BODY, "center")
        a.txt(160, 136, "SATS   /   " + self.status, blue, t.TINY, "center")
        a.txt(160, 157, "OK  CONTINUE", white, t.TINY, "center")
        app.status_bar(img, d, self)
        return img
