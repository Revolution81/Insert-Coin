"""The store edition (CZ_STORE=1): no root helper, so whatever needs one
says SAVINGS and points to the Savings edition; everything else works."""
import pytest

from core import edition
from ui import flow
from ui.qrscreens import AnimatedQRScreen
from ui.widgets import MenuScreen, MessageScreen

from test_app import app, create_wallet, enter, press  # noqa: F401


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setenv("CZ_STORE", "1")
    monkeypatch.setattr(flow, "APP_MODE", True)


def open_setup(app):
    press(app, "KEY_S", "KEY_E")       # S jumps to SEND first; walk to SETUP instead
    press(app, "KEY_BACKSPACE")
    app.home()
    flow.settings_screen(app)
    return app.visible


def labels(menu):
    return [it[0] for it in menu.items]


def find(menu, label):
    return next(it for it in menu.items if it[0] == label)


def open_item(app, label):
    menu = app.visible
    menu.sel = labels(menu).index(label)
    enter(app)
    return app.visible


def test_flag():
    assert not edition.store()


def test_setup_has_savings_edition_and_store_update(app, store):  # noqa: F811
    create_wallet(app)
    setup = open_setup(app)
    names = labels(setup)
    assert names.index("SAVINGS EDITION") == names.index("ABOUT") - 1
    assert "EXIT TO MENU" in names
    assert find(setup, "SAVINGS EDITION")[3] == "gold"
    shown = open_item(app, "SAVINGS EDITION")
    assert isinstance(shown, MessageScreen) and shown.title == "SAVINGS EDITION"
    while app.visible is shown:                       # page through, OK on the last
        enter(app)
    assert isinstance(app.visible, AnimatedQRScreen)
    assert app.visible.frames == [edition.PROJECT_URL]
    press(app, "KEY_BACKSPACE")
    upd = open_item(app, "UPDATE")
    assert upd.title == "UPDATE" and any("Store" in ln for ln in upd.lines)


@pytest.mark.parametrize("group,label", [
    ("BACKUP", "CARD BACKUP"), ("FILES", "SHARE FILES"), ("FILES", "SAVE TO USB STICK"),
    ("FILES", "EXPORT HISTORY"), ("TOOLS", "PAPER WALLETS"), ("DEVICE", "HARDWARE")])
def test_root_features_say_savings(app, store, group, label):  # noqa: F811
    create_wallet(app)
    open_setup(app)
    sub = open_item(app, group)
    assert isinstance(sub, MenuScreen)
    row = find(sub, label)
    assert row[2:4] == ("SAVINGS", "gold")
    shown = open_item(app, label)
    assert shown.title == edition.SAVINGS_ONLY[label][0]
    press(app, "KEY_BACKSPACE")                       # BACK leaves, no link
    assert app.visible is sub


def test_kept_features_are_untouched(app, store):  # noqa: F811
    create_wallet(app)
    open_setup(app)
    for group, label in (("BACKUP", "SHOW SEED WORDS"), ("NETWORK", "TOR"),
                         ("NETWORK", "WI-FI"), ("DEVICE", "SCREEN SLEEP"),
                         ("SECURITY", "AUTO LOCK")):
        sub = open_item(app, group)
        assert find(sub, label)[2:3] != ("SAVINGS",), label
        press(app, "KEY_BACKSPACE")


def test_mode_and_tap_say_savings(app, store):  # noqa: F811
    create_wallet(app)
    app.visible.open(app, "MODE")
    assert app.visible.title == "VAULT MODE" and app.visible.border == "gold"
    press(app, "KEY_BACKSPACE")
    press(app, "KEY_T")
    assert app.visible.title == "NFC CARDS"


def test_savings_account_says_savings(app, store):  # noqa: F811
    from ui.multisig_flow import new_account
    create_wallet(app)
    new_account(app)
    row = find(app.visible, "SAVINGS")
    assert row[2] == "SAVINGS"
    open_item(app, "SAVINGS")
    assert app.visible.title == "SAVINGS ACCOUNT"


def test_no_hardware_scan_and_rescan_explains(app, store, monkeypatch):  # noqa: F811
    called = []
    monkeypatch.setattr(app, "_refresh_hardware", lambda: called.append(1))
    app.refresh_hardware()
    assert called == []
    create_wallet(app)
    app.rescan_anywhere()
    assert app.toast_lines[0] == "ADD-ONS: SAVINGS EDITION"


def test_root_helper_never_called(app, store, monkeypatch):  # noqa: F811
    import subprocess
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a) or None)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: ran.append(a) or None)
    assert app._root("grove-i2c") == (False, "no helper in the store edition")
    app.system_steps()
    assert ran == []


def test_spending_notice_points_to_savings(store, app):  # noqa: F811
    enter(app)                                        # CREATE NEW WALLET
    assert app.visible.title == "SPENDING WALLET"
    assert any("SAVINGS EDITION" in ln for ln in app.visible.lines)


def test_every_screen_draws(app, store):  # noqa: F811
    create_wallet(app)
    open_setup(app)
    for f in (0, 1):
        assert app.render(f).size == (320, 170)
    open_item(app, "SAVINGS EDITION")
    assert app.render(0).size == (320, 170)
