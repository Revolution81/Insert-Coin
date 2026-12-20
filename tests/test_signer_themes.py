"""Saved themes across a restart, signer prompts and the JSON client boundary."""
import json
from types import SimpleNamespace

import pytest

from core.config import Settings
from core.signer_service import SignerClient, _dispatch
from core.trusted import prompt_scene
from ui import appearance, scenes, theme
from ui.flow import HomeScreen, LockedScreen
from ui.secure_flows import SecurePinScreen, AddressScreen, ConfirmSendScreen
from test_app import create_wallet, press, enter, type_text
from test_core import DEST, fund
from test_title import make


@pytest.fixture(autouse=True)
def restore_theme():
    try:
        yield
    finally:
        appearance.apply(Settings())


@pytest.mark.parametrize("name", scenes.NAMES)
def test_restart_to_pin_and_signing(tmp_path, monkeypatch, name):
    first = make(tmp_path, monkeypatch)
    first.settings.scene = name
    first.settings.sound = False
    first.settings.save()
    appearance.apply(first.settings)
    first.start()
    create_wallet(first)
    first.signer.lock()
    app = make(tmp_path, monkeypatch)
    app.start(title=True)
    assert theme.SCENE == name
    app.render(0)
    enter(app)
    assert isinstance(app.visible, SecurePinScreen)
    assert app.console.scene == name
    expected = scenes.LOOKS[name][0] if name in scenes.LOOKS else theme.DEFAULT_BOX
    pin = app.render(0)
    assert pin.getpixel((0, 0)) == theme.PAL["gold"]
    assert expected in pin.crop((45, 26, 275, 127)).get_flattened_data()
    assert theme.PAL["gold"] in pin.crop((0, 155, 320, 169)).get_flattened_data()
    press(app, "KEY_ESC")
    assert isinstance(app.visible, LockedScreen)
    assert app.render(0).getpixel((0, 0)) == theme.PAL["ink"]
    enter(app)
    type_text(app, "1234")
    enter(app)
    assert isinstance(app.visible, HomeScreen) and theme.SCENE == name
    press(app, "KEY_R", "KEY_V")
    assert isinstance(app.visible, AddressScreen)
    assert expected in app.render(0).get_flattened_data()
    enter(app)
    press(app, "KEY_ESC")
    fund(app.wallet, 100000)
    app.refresh_balance()
    press(app, "KEY_S")
    type_text(app, DEST)
    enter(app)
    type_text(app, "12000")
    enter(app)
    enter(app)
    assert isinstance(app.visible, ConfirmSendScreen)
    assert app.console.scene == name
    assert expected in app.render(0).get_flattened_data()
    enter(app)  # default NO
    assert app.outbox_count() == 0


@pytest.mark.parametrize("value", [None, "", 42, {}, ["NEON BAY"], "other", "AURORA"])
def test_scene_metadata_is_only_a_builtin_name(value):
    stub = SimpleNamespace(unlock_prompt=prompt_scene.get)
    reply = _dispatch(stub, {"method": "unlock_prompt", "scene": value})
    assert reply == {"ok": True, "result": "AURORA" if value == "AURORA" else "CLASSIC"}
    assert prompt_scene.get() == "CLASSIC"


def test_remote_prompt_sends_name_separately_from_parameters():
    client = SignerClient(inproc=False)
    saved = Settings(scene="SAKURA", box_color=[125, 10, 27])
    appearance.apply(saved)
    wire = SimpleNamespace()
    wire.write = lambda b: setattr(wire, "request", json.loads(b))
    wire.flush = lambda: None
    wire.readline = lambda: b'{"ok":true,"result":null}\n'
    client._tls.f = wire
    client.unlock_prompt()
    assert wire.request == {"method": "unlock_prompt", "params": {}, "scene": "SAKURA"}
    client.status()
    assert wire.request == {"method": "status", "params": {}}
