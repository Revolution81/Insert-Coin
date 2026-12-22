"""
Secure chip and fingerprint add-ons, against the protocol-level simulators.
"""
import os
import pytest

import core.hw.atecc as atecc
import core.hw.finger as finger
from core.hw.atecc import ChipError, SimulatedChip, crc16, packet, parse_reply
from core.signer import Signer
from core.signer_service import RemoteError
from core.vault import ChipMissing, WrongPin
from ui.flow import HomeScreen
from ui.hardware_flow import EnrollScreen, chip_state, finger_state, status_icons
from ui.widgets import MenuScreen, PinScreen

from test_app import app, create_wallet, enter, press, settle, type_text  # noqa: F401
from ui.flow import LockedScreen
from core.signer import SignerError
from test_core import ABANDON


@pytest.fixture(autouse=True)
def fresh_sims(monkeypatch):
    atecc._SIMS.clear()
    atecc._OPEN.clear()
    finger._SIM = None
    yield


# ------------------------------------------------------------ chip protocol
def test_packet_and_crc():
    assert packet(0x30, 0, 0).hex() == "030730000000035d"     # Info, from the datasheet
    good = bytes([4, 0x00]) + crc16(bytes([4, 0x00]))
    assert parse_reply(good) == b"\x00"
    with pytest.raises(ChipError, match="CRC"):
        parse_reply(good[:-1] + b"\x00")
    bad = bytes([4, 0x0F]) + crc16(bytes([4, 0x0F]))
    with pytest.raises(ChipError, match="execution"):
        parse_reply(bad)


def test_detects_trustgo_and_blank(monkeypatch):
    monkeypatch.setenv("CZ_SE", "sim")
    _, st = atecc.open_chip()
    assert st["state"] == "ready" and st["slot"] == 0 and st["address"] == 0x35
    monkeypatch.setenv("CZ_SE", "sim-blank")
    _, st = atecc.open_chip()
    assert st["state"] == "blank"


# --------------------------------------------------------------- vault + chip
def test_vault_bound_to_chip(tmp_path, monkeypatch):
    monkeypatch.setenv("CZ_SE", "sim")
    s = Signer(str(tmp_path))
    s.setup("1111", ABANDON, "signet")
    s.set_duress("1111", "2222")
    st = s.bind_chip("1111")
    assert st["in_use"] and s.vault.info()["secure_chip"]
    sim = atecc._SIMS["tng"]
    before = sim.calls
    s.lock()
    s.unlock("1111")
    assert sim.calls - before <= 3                 # one ECDH per unlock (+ cheap Info checks)
    with pytest.raises(WrongPin):
        s.unlock("2222")                           # duress was cleared by binding

    monkeypatch.setenv("CZ_SE", "none")            # chip unplugged
    tries = s.vault.info()["tries_left"]
    with pytest.raises(ChipMissing):
        s.unlock("1111")
    assert s.vault.info()["tries_left"] == tries   # a missing chip doesn't cost a try

    monkeypatch.setenv("CZ_SE", "sim")
    atecc._SIMS["tng"] = SimulatedChip(seed=b"another chip".ljust(32, b"\0"))
    with pytest.raises(ChipMissing, match="different"):
        s.unlock("1111")


def test_copied_vault_useless_without_the_chip(tmp_path, monkeypatch):
    """The vault file plus the PIN aren't enough: Argon2 alone gives the wrong key."""
    monkeypatch.setenv("CZ_SE", "sim")
    s = Signer(str(tmp_path))
    s.setup("1111", ABANDON, "signet")
    s.bind_chip("1111")
    import json
    body = json.load(open(s.vault.path))
    from core.vault import Vault
    plain = Vault(str(tmp_path))                    # attacker's copy: no chip factory
    body_no_se = dict(body)
    body_no_se.pop("se")
    key = Vault._key(plain, "1111", body_no_se)     # Argon2-only key
    assert plain._try_key(key, body) is None


def test_unbind(tmp_path, monkeypatch):
    monkeypatch.setenv("CZ_SE", "sim")
    s = Signer(str(tmp_path))
    s.setup("1111", ABANDON, "signet")
    s.bind_chip("1111")
    s.unbind_chip("1111")
    monkeypatch.setenv("CZ_SE", "none")
    s.lock()
    assert s.unlock("1111")["fingerprint"] == "73c5da0a"


# ---------------------------------------------------------------- fingerprint
def test_finger_frame_checksum():
    assert finger.frame(b"\x35").hex() == "ef01ffffffff010003350039"


def enroll(app, who="me"):
    sim = finger.simulator()
    scr = EnrollScreen()
    app.push(scr)
    for _ in range(EnrollScreen.PRESSES):
        sim.finger = who
        app.pump()
        sim.finger = None
        app.pump()


def test_enroll_quick_unlock_and_soft_lock(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_FINGER", "sim")
    monkeypatch.setenv("CZ_SE", "sim")
    app.refresh_hardware()
    create_wallet(app, pin="1234")
    assert finger_state(app) == "ready" and chip_state(app) == "ready"

    enroll(app)
    assert app.visible.title == "FINGER SAVED" and app.hw["finger"]["saved"] == 1
    enter(app)

    # SETUP > HARDWARE > FINGERPRINT > QUICK UNLOCK > 4 HOURS
    from ui.hardware_flow import finger_menu
    finger_menu(app)
    app.visible.sel = 1
    enter(app)
    app.visible.sel = 1
    enter(app)
    type_text(app, "1234")
    enter(app)
    assert app.settings.finger_unlock and finger_state(app) == "on"
    assert app.signer.status()["quick_hours"] == 4
    app.home()
    assert [c for _, c in status_icons(app)] == ["grey", "cyan"]    # chip ready (unused), finger on

    press(app, "KEY_L")                                   # soft lock: no PIN prompt yet
    assert isinstance(app.visible, LockedScreen) and app.visible.prompt == "FINGER, OR OK FOR PIN"
    app.render(0)
    sim = finger.simulator()
    sim.finger = "stranger"
    app.pump()
    assert isinstance(app.visible, LockedScreen)              # wrong finger: stays locked
    sim.finger = "me"
    app.pump()
    sim.finger = None
    assert isinstance(app.visible, HomeScreen)

    app.lock(full=True)  # full lock: the seed is gone

    settle(app)
    assert app.visible.prompt == "ENTER PIN"
    sim.finger = "me"
    app.pump()
    assert isinstance(app.visible, PinScreen)
    sim.finger = None
    type_text(app, "1234")
    enter(app)
    assert isinstance(app.visible, HomeScreen)


def test_hardware_menu_and_chip_binding_ui(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_SE", "sim")
    app.refresh_hardware()
    create_wallet(app, pin="1234")
    from ui.hardware_flow import hardware_menu
    hardware_menu(app)
    rows = {it[0]: it[2] for it in app.visible.items if len(it) > 2}
    assert rows["M5 SECURE CHIP"] == "GROVE" and rows["SECURE CHIP"] == "NONE"
    assert rows["FINGERPRINT"] == "NONE" and rows["NFC"] == "NONE"
    assert app.hw["grove"] == "chip"                      # side port left in I2C for it
    app.render(0)
    enter(app)                                            # M5 SECURE CHIP
    enter(app)                                            # USE IT
    press(app, "KEY_Z")
    enter(app)                                            # YES
    type_text(app, "1234")
    enter(app)
    assert app.visible.title == "CHIP IN USE"
    assert chip_state(app) == "in_use"
    assert [c for _, c in status_icons(app)] == ["gold"]
    enter(app)
    assert [it for it in app.visible.items if it[0] == "M5 SECURE CHIP"][0][3] == "gold"
    monkeypatch.setenv("CZ_SE", "none")
    app.refresh_hardware()
    assert chip_state(app) == "missing" and [c for _, c in status_icons(app)] == ["red"]
    from ui.hardware_flow import hardware_menu as hm
    hm(app)
    assert [it for it in app.visible.items if it[0] == "M5 SECURE CHIP"][0][2] == "MISSING"
    app.pop()
    app.lock(full=True)
    settle(app)
    type_text(app, "1234")
    enter(app)
    assert isinstance(app.visible, PinScreen) and "chip" in app.visible.error


def test_blank_chip_shows_info(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app)
    from ui.hardware_flow import chip_menu, hardware_menu
    hardware_menu(app)
    rows = {it[0]: it[2] for it in app.visible.items if len(it) > 2}
    assert rows["SECURE CHIP"] == "GPIO" and rows["M5 SECURE CHIP"] == "NONE"
    chip_menu(app, m5=False)
    assert isinstance(app.visible, MenuScreen)
    assert [it[0] for it in app.visible.items] == ["DRY RUN", "SET UP CHIP", "ABOUT BLANK CHIPS"]
    app.visible.sel = 0
    press(app, "KEY_ENTER")                          # the dry run, through the real signer
    assert app.visible.title == "DRY RUN" and "nothing was written." in app.visible.lines
    press(app, "KEY_BACKSPACE")
    with pytest.raises(SignerError):
        app.signer.local.bind_chip(pin="1234")       # USE IT is for ready chips only


def _names(app):
    items = app.visible.items() if callable(app.visible.items) else app.visible.items
    return [(it() if callable(it) else it)[0] for it in items]


def _row(app, name):
    app.visible.sel = _names(app).index(name)
    enter(app)


def test_blank_chip_from_setup_to_used_up(app, monkeypatch):  # noqa: F811
    """The TEST CHIP sequence on the simulated ATECC608B, through the screens."""
    from core.hw import atecc_layout as L
    from ui.hardware_flow import chip_menu
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app)
    chip_menu(app, m5=False)
    _row(app, "SET UP CHIP")
    assert app.visible.title == "SET UP CHIP?"
    app.render(0)                                    # every new screen must draw
    press(app, "KEY_Z")
    enter(app)                                       # YES
    type_text(app, "1234")
    enter(app)
    assert app.visible.title == "CHIP SET UP", getattr(app.visible, "error", "")
    app.render(0)                                    # every new screen must draw
    enter(app)
    assert chip_state(app) == "in_use" and app.hw["chip"]["blank_chip"]
    from ui.hardware_flow import _chip_row
    assert _chip_row(app, True) == ("NONE", "grey")     # not "MISSING": the seed needs the other one
    assert _chip_row(app, False)[1] == "gold"
    assert app.signer.chip_tries() == {"wrong": 0, "left": L.TRY_LIMIT, "ended": False}

    app.lock(full=True)                              # a wrong PIN, then the right one
    settle(app)
    type_text(app, "9999")
    enter(app)
    assert "9 tries left" in app.visible.error
    assert app.signer.chip_tries()["wrong"] == 1
    type_text(app, "1234")
    enter(app)
    assert app.signer.status()["unlocked"]
    assert app.signer.chip_tries()["left"] == L.TRY_LIMIT

    chip_menu(app, m5=False)
    assert _names(app) == ["TRIES LEFT", "TEST CHIP", "LOCK IF PULLED", "UNBIND CHIP", "DESTROY CHIP"]
    _row(app, "TRIES LEFT")
    app.render(0)
    assert app.visible.lines[0] == f"Tries left: {L.TRY_LIMIT}"
    press(app, "KEY_BACKSPACE")
    _row(app, "TEST CHIP")
    _row(app, "TRY LIMIT TEST")
    press(app, "KEY_Z")
    enter(app)                                       # YES
    type_text(app, "1234")
    enter(app)
    assert app.visible.title == "TEST PASSED", getattr(app.visible, "error", "")
    app.render(0)                                    # every new screen must draw
    assert f"after {L.TRY_LIMIT} wrong PINs, and" in app.visible.lines
    enter(app)
    settle(app)
    type_text(app, "1234")                           # the right PIN: refused now
    enter(app)
    assert app.visible.title == "CHIP USED UP"
    app.render(0)                                    # every new screen must draw
    press(app, "KEY_Z")
    enter(app)                                       # WIPE
    press(app, "KEY_Z")
    enter(app)                                       # YES, on the signer's screen
    assert not app.signer.status()["has_seed"]


def test_new_wallet_on_a_blank_chip_from_the_start(app, monkeypatch):  # noqa: F811
    """No copy that opens with the PIN alone is ever written."""
    from core.hw import atecc
    from core.vault import _argon
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    v = app.signer.local.vault
    assert v.info()["blank_chip"] and atecc._sim_singleton(True).data_locked
    body = v._read()
    assert v._try_key(_argon("1234", body["kdf"]), body) is None
    assert not os.path.exists(v.pending_path)
    app.lock(full=True)
    settle(app)
    type_text(app, "1234")
    enter(app)
    assert app.signer.status()["unlocked"]


def test_blank_chip_pulled_out_locks(app, monkeypatch):  # noqa: F811
    """LOCK IF PULLED for the blank chip: pulled while open, the wallet
    locks; plugged back, the PIN opens it again."""
    from core.hw import atecc
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    assert app.signer.chip_present() is True
    app._gpio_chip_check()
    settle(app)
    assert app.signer.status()["unlocked"]               # there: nothing happens
    monkeypatch.setattr(atecc.time, "sleep", lambda s: None)
    sim = atecc._sim_singleton(True)
    sim.unplug()
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    app._gpio_chip_check()
    settle(app)
    assert not app.signer.status()["unlocked"]
    assert app.signer.chip_present() is None             # locked: nothing to watch
    sim.unplugged = False
    type_text(app, "1234")
    enter(app)
    assert app.signer.status()["unlocked"]


def test_blank_chip_lock_if_pulled_off(app, monkeypatch):  # noqa: F811
    from core.hw import atecc
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    app.settings.chip_lock = False
    atecc._sim_singleton(True).unplug()
    app._gpio_chip_check()
    settle(app)
    assert app.signer.status()["unlocked"]


def test_setup_chip_needs_a_wallet(app, monkeypatch):  # noqa: F811
    from ui.hardware_flow import chip_menu
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    chip_menu(app, m5=False)
    _row(app, "SET UP CHIP")
    assert app.visible.title == "SET UP CHIP" and "first: the chip is set up" in app.visible.lines


# ------------------------------------------------- chip offered at wallet setup
def test_new_wallet_locked_to_chip_from_the_start(tmp_path, monkeypatch):
    monkeypatch.setenv("CZ_SE", "sim")
    s = Signer(str(tmp_path))
    s.setup("1111", ABANDON, "signet", use_chip=True)
    assert s.vault.info()["secure_chip"]
    s.lock()
    monkeypatch.setenv("CZ_SE", "none")
    with pytest.raises(ChipMissing):
        s.unlock("1111")
    monkeypatch.setenv("CZ_SE", "sim")
    assert s.unlock("1111")["fingerprint"] == "73c5da0a"


def test_setup_with_chip_needs_one(tmp_path, monkeypatch):
    monkeypatch.setenv("CZ_SE", "none")
    s = Signer(str(tmp_path))
    with pytest.raises(SignerError):
        s.setup("1111", ABANDON, "signet", use_chip=True)
    assert not s.vault.exists()                    # nothing written


def test_setup_screen_offers_the_chip(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_SE", "sim")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    assert app.signer.chip_status()["in_use"]
    app.refresh_hardware()
    assert chip_state(app) == "in_use"


def test_setup_screen_no_chip_option(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_SE", "sim")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=False)
    assert not app.signer.chip_status()["in_use"]


def test_setup_without_a_chip_asks_nothing(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CZ_SE", "none")
    create_wallet(app, pin="1234")                 # straight to the PIN, as before
    assert not app.signer.chip_status()["in_use"]


def test_blank_chip_config_is_logged_read_only(capsys, monkeypatch):
    from core.hw import atecc
    sim = atecc.SimulatedChip(blank=True)
    sent = []
    real = sim.command
    monkeypatch.setattr(sim, "command", lambda pkt, op: sent.append(op) or real(pkt, op))
    atecc._LOGGED.clear()
    chip = atecc.ATECC(sim)
    assert atecc.describe(chip, 0x60)["state"] == "blank"
    line = capsys.readouterr().err
    assert "chip: blank ATECC608 at 0x60" in line and chip.config().hex() in line
    assert set(sent) <= {atecc.OP_READ, atecc.OP_INFO}          # nothing but reads
    atecc.describe(chip, 0x60)
    assert capsys.readouterr().err == ""                         # not again within a minute


def test_simulated_blank_chip_matches_the_real_one():
    """The blank chip on the breadboard (2026-12-01): ATECC608B, both zones
    unlocked, every slot unlocked, I2C on at 0x60, counters at zero."""
    from core.hw import atecc
    c = atecc.BLANK_608B_CONFIG
    assert c[4:8] == bytes.fromhex("00006003")         # 608B
    assert c[12] == 0xEE and c[14] & 1                 # I2C enabled
    assert c[16] == 0xC0                               # address 0x60: must stay
    assert c[86] == c[87] == 0x55                      # data and config unlocked
    assert c[88:90] == b"\xff\xff"                     # every slot unlocked
    assert c[90:92] == b"\x00\x00"                     # ChipOptions: nothing set yet
    sim = atecc.ATECC(atecc.SimulatedChip(blank=True))
    assert not sim.config_locked and sim.config()[16] == 0xC0


def test_unbind_keeps_the_chip_and_destroy_ends_it(app, monkeypatch):  # noqa: F811
    """0.9.20: UNBIND CHIP frees the chip (SET UP CHIP works again);
    DESTROY CHIP, asked twice, ends it."""
    from ui.hardware_flow import chip_menu
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    app.refresh_hardware()
    assert app.hw["chip"]["blank_chip"]

    chip_menu(app, m5=False)
    _row(app, "UNBIND CHIP")
    assert app.visible.title == "UNBIND CHIP?"
    app.render(0)                                    # every new screen must draw
    assert "destroyed: SET UP CHIP can" in app.visible.lines
    press(app, "KEY_Z")
    enter(app)                                       # YES
    type_text(app, "1234")
    enter(app)
    assert app.visible.title == "CHIP UNBOUND", getattr(app.visible, "error", "")
    app.render(0)
    enter(app)
    assert not app.signer.status().get("blank_chip") and app.hw["chip"]["chip_released"]

    chip_menu(app, m5=False)
    assert _names(app) == ["SET UP CHIP", "DESTROY CHIP"]
    app.render(0)
    assert "Unbound by this card: free." in app.visible.info
    _row(app, "SET UP CHIP")                         # binds again
    press(app, "KEY_Z")
    enter(app)
    type_text(app, "1234")
    enter(app)
    assert app.visible.title == "CHIP SET UP", getattr(app.visible, "error", "")
    enter(app)
    assert app.signer.status().get("blank_chip")

    chip_menu(app, m5=False)
    _row(app, "DESTROY CHIP")
    assert app.visible.title == "DESTROY CHIP?"
    app.render(0)
    press(app, "KEY_Z")
    enter(app)                                       # YES, first time
    assert app.visible.title == "REALLY DESTROY?"    # asked again, on the signer's screen
    app.render(0)
    press(app, "KEY_Z")
    enter(app)                                       # YES, second time
    type_text(app, "1234")
    enter(app)
    assert app.visible.title == "CHIP DESTROYED", getattr(app.visible, "error", "")
    app.render(0)
    enter(app)
    assert not app.signer.status().get("blank_chip") and not app.hw["chip"]["chip_released"]
    chip_menu(app, m5=False)
    app.render(0)
    assert "destroyed: can't be used here." in app.visible.info
    app.lock(full=True)
    settle(app)
    type_text(app, "1234")                           # the seed opens with the PIN alone
    enter(app)
    assert app.signer.status()["unlocked"]


def test_wipe_warns_that_a_bound_chip_is_destroyed(app, monkeypatch):  # noqa: F811
    from ui import secure_flows
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    shown = {}

    class C:
        signer = app.signer

        def push(self, scr):
            shown["lines"] = scr.lines
    secure_flows.wipe(C())
    assert "The chip bound to it is DESTROYED" in shown["lines"]
    assert secure_flows._wrong_pin(C(), 1) == "LAST TRY: next wipes seed + chip"


def test_lock_screen_shows_the_chips_count_after_a_copied_card(app, monkeypatch, tmp_path):  # noqa: F811
    """0.9.21: the card copied back resets the card's count but not the
    chip's; the lock screen shows the chip's before the first try."""
    import shutil
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    d = str(tmp_path / "signer")
    backup = str(tmp_path / "card")
    app.lock(full=True)
    settle(app)
    shutil.copytree(d, backup)                       # image the card
    for _ in range(4):                               # 4 wrong: card 6 left, chip 9 left
        type_text(app, "9999")
        enter(app)
        settle(app)
    assert "6 tries left" in app.visible.error
    for name in os.listdir(backup):                  # write the image back
        shutil.copy2(os.path.join(backup, name), os.path.join(d, name))
    app.lock(full=True)
    settle(app)
    from ui import secure_flows
    tries, note = secure_flows._tries_and_note(type("C", (), {"signer": app.signer})())
    assert tries == (9, 10) and note == "Chip saw 4 wrong PINs since unlock"
    type_text(app, "9999")                           # one more wrong: the chip's count, 8
    enter(app)
    settle(app)
    assert "8 tries left" in app.visible.error
    type_text(app, "1234")
    enter(app)
    settle(app)
    assert app.signer.status()["unlocked"]
    assert app.signer.chip_tries()["left"] == 13


def test_stale_card_is_not_offered_set_up(app, monkeypatch, tmp_path):  # noqa: F811
    """0.9.26: a card copied while the chip was unbound, after another copy
    bound the chip: the menu doesn't offer SET UP CHIP, and says why."""
    import shutil
    from ui.hardware_flow import chip_menu
    monkeypatch.setenv("CZ_SE", "sim-blank")
    app.refresh_hardware()
    create_wallet(app, pin="1234", use_chip=True)
    d = str(tmp_path / "signer")
    signer = app.signer._local.signer                 # the signer's own calls (no screens)
    signer.unbind_chip(pin="1234")
    stale = str(tmp_path / "stale")
    shutil.copytree(d, stale)                         # the copy made while unbound
    signer.setup_blank_chip(pin="1234")               # bound again from this card
    shutil.rmtree(d)
    shutil.copytree(stale, d)                         # now the stale card goes in
    app.refresh_hardware()
    assert not app.hw["chip"]["chip_released"] and not app.hw["chip"]["setup_pending"]
    chip_menu(app, m5=False)
    app.render(0)
    assert "SET UP CHIP" not in _names(app)
    assert "destroyed: can't be used here." in app.visible.info
