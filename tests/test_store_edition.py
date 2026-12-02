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
    assert app._root("grove-i2c") == (False, "no helper in the Store build")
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


# ------------------------------------------------------------ packaging
def _build_module():
    import importlib.util
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "tools", "build_store_deb.py")
    spec = importlib.util.spec_from_file_location("build_store_deb", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _root(*parts):
    import os
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), *parts)


def test_store_units_never_run_as_root_and_end_with_the_wallet():
    b = _build_module()
    units = {}
    for old in b.UNITS:
        units[old] = b.store_unit(old, open(_root("deploy", f"{old}.service")).read())
    units["power"] = b.POWER_UNIT
    for name, text in units.items():
        user = [ln for ln in text.splitlines() if ln.startswith("User=")]
        assert user and user[0] not in ("User=root", "User=0"), name
        assert "CZ_STORE=1" in text, name
        assert "[Install]" not in text, name                # nothing at boot
        assert "/opt/czwallet" not in text and "/var/lib/czwallet" not in text, name
        assert "czwallet-vault" not in text and "fb_load" not in text, name
        if name != "czwallet":
            assert "StopWhenUnneeded=yes" in text, name     # stops when the wallet closes
    assert "NoNewPrivileges=yes" in units["czwallet"]       # no sudo from the app
    assert "/dev/i2c" not in units["czsigner"]              # no secure chip here
    assert "insert-coin-power.service" in units["czwallet"]
    sock = b.SOCKET_UNIT
    assert "Service=insert-coin-app.service" in sock and "SocketGroup=insertcoin" in sock
    assert "SocketMode=0660" in sock


def test_maintainer_scripts_delete_nothing():
    import os
    for scr in ("postinst", "prerm", "postrm"):
        text = open(_root("store", "debian", scr)).read()
        code = "\n".join(ln for ln in text.splitlines() if not ln.strip().startswith("#"))
        assert "rm " not in code and "rm\t" not in code, scr
        assert os.access(_root("store", "debian", scr), os.X_OK), scr
    for f in ("insert-coin", "insert-coin-power"):
        assert "sudo" not in open(_root("store", f)).read()


def test_listing_files():
    import json
    from PIL import Image
    meta = json.load(open(_root("store", "app-builder.json")))
    st = meta["store"]
    assert meta["package_name"] == "insert-coin" and len(st["summary"]) <= 80
    assert 1 <= len(st["screenshots"]) <= 6 and len(st["share_code"]) == 4
    for shot in st["screenshots"]:
        assert Image.open(_root("store", shot)).size == (320, 170)
    w, h = Image.open(_root("store", st["icon"])).size
    assert w == h and 128 <= w <= 512
    assert set(st["permissions"]) == {"camera", "microphone", "imu", "network",
                                      "additional_hardware", "background_service",
                                      "external_display"}


def test_listing_version_matches_the_wallet():
    import json
    from core.version import VERSION
    assert json.load(open(_root("store", "app-builder.json")))["version"] == VERSION


def test_activation_knocks_are_drained(monkeypatch):
    import os
    import socket
    import time
    import app as appmod
    a, b = socket.socketpair()                       # stands in for systemd's listener
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    path = "/tmp/claude-ic-test.sock"
    if os.path.exists(path):
        os.remove(path)
    srv.bind(path)
    srv.listen(4)
    fd = os.dup(srv.fileno())
    monkeypatch.setenv("LISTEN_PID", str(os.getpid()))
    monkeypatch.setenv("LISTEN_FDS", "1")
    real = socket.socket

    def fake_socket(*args, fileno=None, **kw):
        if fileno == 3:
            return real(fileno=fd)
        return real(*args, fileno=fileno, **kw)
    monkeypatch.setattr(socket, "socket", fake_socket)
    appmod.drain_activation()
    knock = real(socket.AF_UNIX)
    knock.connect(path)
    knock.settimeout(2)
    t0 = time.monotonic()
    data = knock.recv(1)                             # closed by the wallet: empty read
    assert data == b"" and time.monotonic() - t0 < 2
    knock.close()
    srv.close()
    os.remove(path)
    a.close()
    b.close()


def test_store_wifi_points_to_the_device_settings(app, store, monkeypatch):  # noqa: F811
    create_wallet(app)
    monkeypatch.setattr(app, "wifi_name", lambda: "HomeNet")
    flow.store_wifi(app)
    assert app.visible.title == "WI-FI" and app.visible.lines[0] == "On HomeNet."
    assert any("settings" in ln for ln in app.visible.lines)


def test_offline_says_offline_not_vault(app, store, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(app), "online", property(lambda self: False))
    assert app.net_line() == "OFFLINE - NO NETWORK"


@pytest.mark.parametrize("ed,name", [("spending", "Spending Edition"), ("savings", "Savings Edition")])
def test_about_names_the_edition(app, monkeypatch, ed, name):  # noqa: F811
    monkeypatch.setenv("CZ_EDITION", ed)
    create_wallet(app)
    open_setup(app)
    shown = open_item(app, "ABOUT")
    assert shown.lines[0].startswith("Insert Coin ") and shown.lines[1] == name
    assert not any("store edition" in ln.lower() for ln in shown.lines)
