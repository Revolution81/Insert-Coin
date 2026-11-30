"""LAN: a plugged-in cable is found from sysfs, shown as a plug icon, and
switched off with the radios in Vault mode (any wired name, not only eth0)."""
import os
import subprocess

from core import radios
from test_app import app  # noqa: F401


def _iface(root, name, carrier="1", oper="up", kind="1", wireless=False, device=True):
    d = root / name
    d.mkdir()
    (d / "type").write_text(kind)
    (d / "carrier").write_text(carrier)
    (d / "operstate").write_text(oper)
    if wireless:
        (d / "wireless").mkdir()
    if device:
        (d / "device").mkdir()


def test_wired_link_from_sysfs(tmp_path, monkeypatch):
    monkeypatch.delenv("CZ_SIM_LAN", raising=False)
    _iface(tmp_path, "lo", device=False)
    _iface(tmp_path, "wlan0", wireless=True)
    _iface(tmp_path, "docker0", device=False)
    _iface(tmp_path, "enx00e04c", carrier="0", oper="down")
    assert radios.wired_link(str(tmp_path)) is None
    (tmp_path / "enx00e04c" / "carrier").write_text("1")
    (tmp_path / "enx00e04c" / "operstate").write_text("up")
    assert radios.wired_link(str(tmp_path)) == "enx00e04c"


def test_icon_and_network_row(app, monkeypatch):  # noqa: F811
    from ui import theme as t
    from ui.flow import _lan_value
    drawn = []
    real = t.sprite
    monkeypatch.setattr(t, "sprite", lambda img, rows, *a, **k: (drawn.append(rows), real(img, rows, *a, **k))[1])
    monkeypatch.setenv("CZ_FORCE_ONLINE", "1")
    monkeypatch.setenv("CZ_SIM_LAN", "eth0")
    app._lan_at = -99
    assert _lan_value(app) == ("CONNECTED", "cyan")
    app.render(0)
    assert t.LAN in drawn and t.WIFI not in drawn
    drawn.clear()
    monkeypatch.setenv("CZ_SIM_LAN", "")
    app._lan_at = -99
    app.render(0)
    assert t.WIFI in drawn and t.LAN not in drawn
    monkeypatch.setenv("CZ_FORCE_ONLINE", "0")
    assert _lan_value(app) == ("OFF", "grey")


def test_radio_helper_takes_every_wired_interface_down():
    here = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(here, "..", "deploy", "cz-radio")).read()
    assert "eth0" not in src.split("case")[1]                # no fixed name
    assert 'for n in $(wired); do ip link set "$n" down' in src
    assert subprocess.run(["sh", "-n", os.path.join(here, "..", "deploy", "cz-radio")]).returncode == 0


class _Wallet:
    """Just the connection part of a wallet."""
    def __init__(self, client=None):
        self._client = client

    @property
    def connected(self):
        return self._client is not None

    def disconnect(self):
        if self._client:
            self._client.close()
        self._client = None


def test_pulling_the_cable_drops_the_server_connection_at_once(app, monkeypatch):  # noqa: F811
    """Seen on the device: with the cable pulled out, the status bar showed
    a connected Wi-Fi icon until the next sync failed, up to a minute later.
    Now the connection is dropped at once (grey) and retried straight away."""
    closed = []

    class Client:
        def close(self):
            closed.append(1)
    monkeypatch.setenv("CZ_SIM_LAN", "eth0")
    app._lan_at = -99
    assert app.lan_name() == "eth0"
    monkeypatch.setattr(app, "wallet", _Wallet(Client()))
    app._sync_now = False
    assert app.wallet.connected
    app.lan_name()                                  # within 2 s: not re-read
    assert app.wallet.connected
    monkeypatch.setenv("CZ_SIM_LAN", "")
    app._lan_at = -99
    assert app.lan_name() is None
    assert not app.wallet.connected and closed == [1]
    assert app._sync_now                            # the sync loop retries now


def test_no_cable_before_or_after_changes_nothing(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_SIM_LAN", "")
    app._lan_at = -99
    app.lan_name()
    sentinel = object()
    monkeypatch.setattr(app, "wallet", _Wallet(sentinel))
    app._lan_at = -99
    app.lan_name()
    assert app.wallet._client is sentinel           # Wi-Fi's connection is left alone


def test_sync_loop_wakes_early_when_asked(app, monkeypatch):  # noqa: F811
    import app as appmod
    calls, sleeps = [], []
    monkeypatch.setattr(app, "wallet", _Wallet())
    state = {"online": True}
    monkeypatch.setattr(type(app), "online", property(lambda self: state["online"]))

    def once():
        calls.append(1)
        if len(calls) == 1:
            app._sync_now = True                    # cable pulled during the first sync
        else:
            state["online"] = False
    monkeypatch.setattr(app, "_sync_once", once)
    monkeypatch.setattr(appmod.time, "sleep", lambda s: sleeps.append(s))
    app._sync_loop()
    assert len(calls) == 2 and sleeps == []         # no 60 s wait in between
