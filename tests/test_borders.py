"""Every window colour the screens ask for exists (ui/theme.window): an
unknown one only shows up as a crash when that screen is drawn, which on
the device can be a screen the tests never draw (found 7 Dec: "green")."""
import glob
import re

import pytest

from ui import theme

KNOWN = {"light", "gold", "red", "cyan", "orange"}


def test_the_known_set_is_what_window_draws():
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (320, 170)))
    for name in KNOWN:
        theme.window(d, (4, 20, 300, 160), "T", border=name)
    with pytest.raises(KeyError):
        theme.window(d, (4, 20, 300, 160), "T", border="green")


def test_every_border_used_is_known():
    used = set()
    for path in glob.glob("ui/*.py") + ["app.py"]:
        src = open(path).read()
        for expr in re.findall(r'border=([^,)\n]+)', src):
            expr = re.sub(r'\[[^\]]*\]|[!=]= *"[^"]*"', "", expr)   # keys and comparisons
            used |= set(re.findall(r'"([a-z_]+)"', expr))
    assert used and used <= KNOWN, used - KNOWN
