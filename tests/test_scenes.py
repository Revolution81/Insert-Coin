from core.config import Settings
from ui import appearance, scenes, theme as t
from test_app import app, create_wallet, enter, press  # noqa: F401
from test_appearance import open_appearance


def test_theme_picker(app):
    create_wallet(app)
    menu = open_appearance(app)
    menu.sel = [row[0] for row in menu.items].index("THEME")
    try:
        enter(app)
        press(app, "KEY_LEFT")
        app.render(0)
        assert app.settings.scene == t.SCENE == "CLASSIC"
        press(app, "KEY_BACKSPACE")
        assert app.visible is menu and t.SCENE == "CLASSIC"
        enter(app)
        press(app, "KEY_RIGHT")
        enter(app)
        assert Settings.load().scene == t.SCENE == "NEON BAY"
        press(app, "KEY_LEFT")
        assert t.SCENE == "CLASSIC"
    finally:
        appearance.apply(Settings())


def test_scene_isolation(app):
    create_wallet(app)
    app.home()
    original = app.render(0).tobytes()
    frames = set()
    try:
        for name in scenes.LOOKS:
            app.settings.scene = name
            appearance.apply(app.settings)
            img = app.render(0)
            assert img.size == (320, 170)
            frames.add(img.tobytes())
            with t.signer_theme("CLASSIC"):
                assert t.SCENE == "CLASSIC" and t.PAL["win_top"] == t.DEFAULT_BOX
            assert t.SCENE == name
        assert len(frames) == len(scenes.LOOKS) and original not in frames
        app.settings.scene = "unknown"
        appearance.apply(app.settings)
        assert app.render(0).tobytes() == original
    finally:
        appearance.apply(Settings())


def test_themes_keep_signer_and_balance_legible(app):
    create_wallet(app)
    app.home()
    try:
        app.settings.scene = "AURORA"
        appearance.apply(app.settings)
        app.balance = {"total": 2_100_000_000_000_000, "pending": 1200}
        app.settings.amount_style = "big"
        large = app.render(0)
        app.settings.amount_style = "split"
        assert large.tobytes() != app.render(0).tobytes()
        press(app, "KEY_L")
        assert app.console.stack
        themed = app.render(0)
        appearance.apply(Settings())
        assert app.render(0).tobytes() == themed.tobytes()
    finally:
        appearance.apply(Settings())


def test_top_bar_is_the_same_in_every_theme(app):
    """The owner's rule (22 Dec): nothing on top changes with the theme."""
    create_wallet(app)
    app.home()
    bars = {}
    try:
        for name in scenes.NAMES:
            app.settings.scene = name
            appearance.apply(app.settings)
            bars[name] = app.render(0).crop((0, 0, 320, 12)).tobytes()
        assert all(bar == bars["CLASSIC"] for bar in bars.values()), [
            n for n in bars if bars[n] != bars["CLASSIC"]]
    finally:
        appearance.apply(Settings())
