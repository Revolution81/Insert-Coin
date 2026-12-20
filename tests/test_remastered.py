"""Exercise the real wallet UI with test coins and a simulated broadcast."""
import pytest

from core.config import Settings
from core.wallet import Coin
from ui import appearance, theme
from ui.flow import ReceiveScreen
from ui.remastered import PaymentScreen
from test_app import app, create_wallet, enter, press, type_text  # noqa: F401
from test_core import DEST, fund


@pytest.fixture
def game(app):
    create_wallet(app)
    app.settings.scene = "REMASTERED"
    appearance.apply(app.settings)
    try:
        yield app
    finally:
        appearance.apply(Settings())


def test_qr_only_reports_new_outputs_for_displayed_address(game, monkeypatch):
    coins = []
    monkeypatch.setattr(game.wallet, "coins", lambda: coins)
    press(game, "KEY_R")
    qr = game.top
    assert isinstance(qr, ReceiveScreen)
    coins.append(Coin("other:0", 9000, False, "other", False))
    game.wallet.last_sync = 1
    game.pump()
    assert game.top is qr
    coins.extend([Coin("abc:0", 12000, True, qr.addr, False),
                  Coin("def:0", 13000, False, qr.addr, False)])
    game.pump()
    assert game.top is qr
    game.wallet.last_sync = 2
    game.pump()
    assert isinstance(game.top, PaymentScreen)
    assert (game.top.delta, game.top.status) == (25000, "PENDING")
    game.render(0)
    game.top.start -= 1
    game.render(0)
    enter(game)
    game.wallet.last_sync = 3
    game.pump()
    assert game.top is qr
    coins.append(Coin("ghi:0", 4200, True, qr.addr, False))
    game.wallet.last_sync = 4
    game.pump()
    assert (game.top.delta, game.top.status) == (4200, "CONFIRMED")


@pytest.mark.parametrize("online", [True, False])
def test_airship_only_after_broadcast(game, monkeypatch, online):
    fund(game.wallet, 100000)
    game.refresh_balance()
    press(game, "KEY_S")
    type_text(game, DEST)
    enter(game)
    type_text(game, "12500")
    enter(game)
    enter(game)
    if online:
        monkeypatch.setattr(type(game), "online", property(lambda self: True))
        monkeypatch.setattr(type(game.wallet), "connected", property(lambda self: True))
        monkeypatch.setattr(game.wallet, "broadcast", lambda tx, **kw: tx.txid)
    press(game, "KEY_Z")
    enter(game)
    if online:
        assert isinstance(game.top, PaymentScreen)
        assert (game.top.delta, game.top.status) == (-12500, "BROADCAST")
        game.render(0)
        game.top.start -= 2
        game.render(0)
        enter(game)
        assert game.top.title == "SENT!"
    else:
        assert game.top.title == "SAVED TO OUTBOX"


def test_remastered_preview_and_signer(game):
    appearance.appearance_menu(game)
    game.top.sel = 2
    enter(game)
    assert game.animated
    game.render(0)
    enter(game)
    assert Settings.load().scene == "REMASTERED"
    press(game, "KEY_ESC")
    game.render(0)
    press(game, "KEY_L")
    assert game.console.stack
    pin = game.render(0).tobytes()
    appearance.apply(Settings())
    assert pin == game.render(0).tobytes()
