"""The seed file on a blank chip (core/vault.py "bc"), end to end on the
simulated ATECC608B (core/hw/atecc_sim.Sim608)."""
import json
import os
import shutil

import pytest

from core.hw import atecc_layout as L
from core.hw import blank_chip as B
from core.hw.atecc import ATECC
from core.hw.atecc_sim import Sim608
from core.vault import ChipMissing, ChipUsedUp, Vault, VaultError, WrongPin, Wiped

WORDS = "abandon " * 11 + "about"
PIN, NEW = "1234", "9876"


class Plug:
    """A chip that can be pulled out and put back."""
    def __init__(self):
        self.sim = Sim608(seed=os.urandom(32))
        self.chip = ATECC(self.sim)
        self.on = True

    def factory(self):
        return (self.chip if self.on else None), {}


def wallet(tmp_path, plug=None):
    plug = plug or Plug()
    v = Vault(str(tmp_path), chip_factory=plug.factory)
    v.create(PIN, WORDS, "testnet")
    return v, plug


def bound(tmp_path):
    v, plug = wallet(tmp_path)
    v.bind_blank_chip(PIN, plug.chip)
    return v, plug


def test_bind_locks_the_chip_and_the_seed_needs_it(tmp_path):
    v, plug = bound(tmp_path)
    assert plug.sim.config_locked and plug.sim.data_locked
    assert L.is_ours(bytes(plug.sim.config))
    info = v.info()
    assert info["secure_chip"] and info["blank_chip"]
    assert v.unlock(PIN).mnemonic == WORDS.strip()
    assert v.chip_tries() == (0, L.TRY_LIMIT)
    assert not os.path.exists(v.pending_path)
    plug.on = False
    with pytest.raises(ChipMissing):
        v.unlock(PIN)
    assert v._tries() == 0                               # a missing chip isn't a wrong PIN


def test_the_card_alone_has_no_key(tmp_path):
    """What a copied card holds: Argon2 of the right PIN doesn't open it."""
    v, plug = bound(tmp_path)
    from core.vault import _argon
    body = v._read()
    assert v._try_key(_argon(PIN, body["kdf"]), body) is None
    assert "bc" in json.loads(v._aad(body, 0))          # the binding is authenticated


def test_wrong_pins_count_on_the_chip_and_the_card(tmp_path):
    v, plug = bound(tmp_path)
    with pytest.raises(WrongPin) as e:
        v.unlock("0000")
    assert e.value.tries_left == 9                       # the card's 10 is the lower
    assert v.chip_tries() == (1, L.TRY_LIMIT - 1)
    v.unlock(PIN)
    assert v.chip_tries() == (0, L.TRY_LIMIT) and v._tries() == 0


def test_a_copied_card_cant_reset_the_chip(tmp_path):
    v, plug = bound(tmp_path)
    copy = tmp_path / "copy"
    shutil.copytree(tmp_path, copy, ignore=shutil.ignore_patterns("copy"))
    for _ in range(5):
        with pytest.raises(WrongPin):
            v.unlock("0000")
    other = Vault(str(copy), chip_factory=plug.factory)
    assert other._tries() == 0                           # the copy's own count is fresh...
    assert other.chip_tries() == (5, L.TRY_LIMIT - 5)    # ...the chip's isn't
    with pytest.raises(WrongPin) as e:
        other.unlock("0000")
    assert e.value.tries_left == L.TRY_LIMIT - 6         # now the chip's is the lower


def test_the_card_limit_wipes_and_ends_the_chip(tmp_path):
    v, plug = bound(tmp_path)
    pairing = v._read()["bc"]["pairing"]
    for _ in range(9):
        with pytest.raises(WrongPin):
            v.unlock("0000")
    with pytest.raises(Wiped):
        v.unlock("0000")
    assert not v.exists()
    import base64
    with pytest.raises(B.NotThisChip):                   # a copy of the card gets nothing
        B.BlankChip(plug.chip, base64.b64decode(pairing)).tries()


def test_change_pin_moves_the_chip_and_the_file(tmp_path):
    v, plug = bound(tmp_path)
    v.change_pin(PIN, NEW)
    assert v.unlock(NEW).mnemonic == WORDS.strip()
    with pytest.raises(WrongPin):
        v.unlock(PIN)
    assert not os.path.exists(v.new_path)


def test_change_pin_cut_off_after_the_chip(tmp_path, monkeypatch):
    """Power lost between the chip taking the new PIN and the file swap:
    the new PIN opens (from seed.vault.new), the old one doesn't."""
    v, plug = bound(tmp_path)
    real = os.replace

    def cut(src, dst):
        if src == v.new_path:
            raise KeyboardInterrupt("power cut")
        return real(src, dst)
    monkeypatch.setattr(os, "replace", cut)
    with pytest.raises(KeyboardInterrupt):
        v.change_pin(PIN, NEW)
    monkeypatch.setattr(os, "replace", real)
    assert os.path.exists(v.new_path)
    assert v.unlock(NEW).mnemonic == WORDS.strip()
    assert not os.path.exists(v.new_path)
    with pytest.raises(WrongPin):
        v.unlock(PIN)


def test_change_pin_cut_off_before_the_chip(tmp_path, monkeypatch):
    v, plug = bound(tmp_path)
    monkeypatch.setattr(B.BlankChip, "change_pin",
                        lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt("power cut")))
    with pytest.raises(KeyboardInterrupt):
        v.change_pin(PIN, NEW)
    monkeypatch.undo()
    assert v.unlock(PIN).mnemonic == WORDS.strip()       # the old PIN, and the stale file goes
    assert not os.path.exists(v.new_path)


@pytest.mark.parametrize("stop_after", ["lock_config", "lock_data", "change_pin"])
def test_bind_picks_up_after_a_power_cut(tmp_path, monkeypatch, stop_after):
    v, plug = wallet(tmp_path)
    target = getattr(B, stop_after) if stop_after != "change_pin" else B.BlankChip.change_pin
    owner = B if stop_after != "change_pin" else B.BlankChip

    def then_cut(*a, **k):
        target(*a, **k)
        raise KeyboardInterrupt("power cut")
    monkeypatch.setattr(owner, stop_after, then_cut)
    with pytest.raises(KeyboardInterrupt):
        v.bind_blank_chip(PIN, plug.chip)
    monkeypatch.undo()
    assert os.path.exists(v.pending_path)
    assert v.unlock(PIN).mnemonic == WORDS.strip()       # still the PIN-only file
    v.bind_blank_chip(PIN, plug.chip)                    # run again: carries on
    assert v.info()["blank_chip"] and v.unlock(PIN).mnemonic == WORDS.strip()
    assert v.chip_tries() == (0, L.TRY_LIMIT)


def test_no_extra_pins_on_a_blank_chip(tmp_path):
    v, plug = bound(tmp_path)
    for call in (lambda: v.set_duress(PIN, "5555", WORDS),
                 lambda: v.set_wipe_pin(PIN, "5555"),
                 lambda: v.set_game_pin(PIN, "5555", "game"),
                 lambda: v.bind_chip(PIN, 0)):
        with pytest.raises(VaultError, match="blank secure chip"):
            call()
    assert not v.pin_in_use("5555")
    assert v.chip_tries() == (0, L.TRY_LIMIT)            # none of it asked the chip


def test_unbind_goes_back_to_the_pin_and_locks_out_old_copies(tmp_path):
    v, plug = bound(tmp_path)
    old = v._read()["bc"]
    v.unbind_chip(PIN)
    assert not v.info()["secure_chip"]
    plug.on = False
    assert v.unlock(PIN).mnemonic == WORDS.strip()       # no chip needed now
    import base64
    with pytest.raises(B.NotThisChip):
        B.BlankChip(plug.chip, base64.b64decode(old["pairing"])).tries()


def test_try_limit_test_uses_up_the_chip(tmp_path):
    v, plug = bound(tmp_path)
    n = v.use_up_chip(PIN)
    assert n == L.TRY_LIMIT
    with pytest.raises(ChipUsedUp):
        v.unlock(PIN)
    assert v.exists()                                    # the file stays until you wipe
    v.wipe()
    assert not v.exists()


def test_a_used_up_chip_still_answers_its_tries(tmp_path):
    v, plug = bound(tmp_path)
    v.use_up_chip(PIN)
    assert v.chip_tries()[1] == 0


def test_a_new_wallet_cut_off_during_chip_setup_picks_up(tmp_path, monkeypatch):
    """Creating a wallet on a blank chip, power lost right after the chip
    took the PIN: the same words and PIN again finish it."""
    plug = Plug()
    v = Vault(str(tmp_path), chip_factory=plug.factory)
    real = B.BlankChip.change_pin

    def then_cut(*a, **k):
        real(*a, **k)
        raise KeyboardInterrupt("power cut")
    monkeypatch.setattr(B.BlankChip, "change_pin", then_cut)
    with pytest.raises(KeyboardInterrupt):
        v.create(PIN, WORDS, "testnet", blank_chip=plug.chip)
    monkeypatch.undo()
    assert not v.exists() and os.path.exists(v.pending_path)
    with pytest.raises(VaultError, match="PIN you chose then"):
        v.create("5555", WORDS, "testnet", blank_chip=plug.chip)
    v.create(PIN, WORDS, "testnet", blank_chip=plug.chip)
    assert v.unlock(PIN).mnemonic == WORDS.strip()
    assert v.chip_tries() == (0, L.TRY_LIMIT)


def test_no_wake_comes_near_the_watchdog(tmp_path):
    """On the device, SET UP CHIP died with 'secure chip: watchdog' (7 Dec):
    one wake ran setup's whole PIN step, ~30 Counter bumps included. Every
    wake now stays far inside the chip's 1.3 s."""
    v, plug = bound(tmp_path)
    v.unlock(PIN)
    with pytest.raises(WrongPin):
        v.unlock("0000")
    v.change_pin(PIN, NEW)
    v.chip_tries()
    assert plug.sim.longest_awake_ms < 300, plug.sim.longest_awake_ms


def test_setup_cut_off_before_the_secret_gets_one(tmp_path, monkeypatch):
    """Cut after the chip took the PIN but before the SECRET was written:
    the next run must not use the all-zero SECRET."""
    v, plug = wallet(tmp_path)
    real = B.BlankChip._encrypted_write

    def cut(self, slot, *a, **k):
        if slot == L.SECRET:
            raise KeyboardInterrupt("power cut")
        return real(self, slot, *a, **k)
    monkeypatch.setattr(B.BlankChip, "_encrypted_write", cut)
    with pytest.raises(KeyboardInterrupt):
        v.bind_blank_chip(PIN, plug.chip)
    monkeypatch.undo()
    v.bind_blank_chip(PIN, plug.chip)
    import base64
    bc = B.BlankChip(plug.chip, base64.b64decode(v._read()["bc"]["pairing"]))
    from core.vault import _argon, _hmac, BC_PIN_LABEL
    secret = bc.unlock(_hmac(_argon(PIN, v._read()["kdf"]), BC_PIN_LABEL))
    assert secret != bytes(32)
    assert v.unlock(PIN).mnemonic == WORDS.strip()


@pytest.mark.parametrize("op,status", [(0x28, 0xEE), (0x28, 0xFF), (0x47, 0xEE), (0x47, 0x0F)])
def test_a_glitch_is_never_read_as_used_up(tmp_path, op, status):
    """A chip error that isn't the chip's own verdict (watchdog, bad CRC, a
    refusal with tries left) must not say CHIP USED UP or 'not this chip',
    and must not let WIPE go ahead without a PIN."""
    from core.hw.atecc import ChipError
    v, plug = bound(tmp_path)
    real = plug.sim.command
    hit = {"n": 0}

    def flaky(pkt, opcode):
        if pkt[2] == op and hit["n"] == 0:
            hit["n"] += 1
            return plug.sim._reply(bytes([status]))
        return real(pkt, opcode)
    plug.sim.command = flaky
    with pytest.raises(ChipError):
        v.unlock(PIN)
    plug.sim.command = real
    assert v.unlock(PIN).mnemonic == WORDS.strip()       # next try is fine
    assert v.chip_tries()[1] == L.TRY_LIMIT
