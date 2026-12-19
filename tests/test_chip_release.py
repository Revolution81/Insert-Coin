"""UNBIND CHIP keeps a blank chip usable; DESTROY CHIP ends it (0.9.20).

On the simulated ATECC608B (core/hw/atecc_sim.Sim608), through the vault."""
import base64
import json
import os
import shutil

import pytest

from core.hw import atecc_layout as L
from core.hw import blank_chip as B
from core.hw.atecc import ATECC, ChipError
from core.vault import ChipMissing, ChipUsedUp, Vault, VaultError

from tests.test_blank_chip_vault import NEW, PIN, WORDS, Plug, bound

OTHER_WORDS = "zoo " * 11 + "wrong"


def _pairs(plug, pairing_b64) -> bool:
    try:
        B.BlankChip(plug.chip, base64.b64decode(pairing_b64)).tries()
        return True
    except B.NotThisChip:
        return False


def test_unbind_releases_the_chip_and_keeps_it_usable(tmp_path):
    v, plug = bound(tmp_path)
    old = v._read()["bc"]["pairing"]
    secret_before = bytes(plug.sim.data[L.SECRET])
    assert v.unbind_chip(PIN) == {"chip_reset": True}
    assert not v.info()["secure_chip"]
    rec = v.released_chip()
    assert rec and rec["released"] and "old" not in rec
    assert not _pairs(plug, old)                      # every older copy of the card: locked out
    assert _pairs(plug, rec["pairing"])               # this card: still drives it
    chip = B.BlankChip(plug.chip, base64.b64decode(rec["pairing"]))
    assert not chip.has_pin()                         # PIN cleared, as after a first setup
    assert bytes(plug.sim.data[L.SECRET]) != secret_before   # the old SECRET is gone
    plug.on = False
    assert v.unlock(PIN).mnemonic == WORDS.strip()    # the seed needs no chip now


def test_set_up_again_after_unbind(tmp_path):
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    v.bind_blank_chip(PIN, plug.chip)                 # the wallet's PIN, the same chip
    assert v.info()["blank_chip"]
    assert not os.path.exists(v.pending_path)
    assert v.unlock(PIN).mnemonic == WORDS.strip()
    assert v.chip_tries() == (0, L.TRY_LIMIT)
    v.change_pin(PIN, NEW)                            # and a PIN change works on it
    assert v.unlock(NEW).mnemonic == WORDS.strip()
    plug.on = False
    with pytest.raises(ChipMissing):                  # the seed needs the chip again
        v.unlock(NEW)


def test_the_chip_moves_to_a_new_wallet_after_wipe(tmp_path):
    """Test wallet first, then the real one: UNBIND, WIPE, new wallet,
    SET UP CHIP with the same chip."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    v.wipe()
    assert not v.exists()
    assert v.released_chip() is not None              # an unbound chip outlives the wallet
    v.create(NEW, OTHER_WORDS, "testnet", blank_chip=plug.chip)
    assert v.info()["blank_chip"]
    assert v.unlock(NEW).mnemonic == OTHER_WORDS.strip()
    assert v.released_chip() is None


def test_a_copy_from_before_unbind_gets_nothing(tmp_path):
    v, plug = bound(tmp_path)
    copy = tmp_path / "copy"
    shutil.copytree(tmp_path, copy, ignore=shutil.ignore_patterns("copy"))
    v.unbind_chip(PIN)
    v.bind_blank_chip(PIN, plug.chip)                 # even with the same PIN again
    other = Vault(str(copy), chip_factory=plug.factory)
    with pytest.raises(ChipUsedUp):                   # its pairing secret was rolled away
        other.unlock(PIN)


def test_destroy_a_bound_chip(tmp_path):
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN, destroy=True)
    assert v.released_chip() is None
    assert v.unlock(PIN).mnemonic == WORDS.strip()
    with pytest.raises(B.NotThisChip):                # nothing can set it up again
        v.bind_blank_chip(PIN, plug.chip)


def test_destroy_an_unbound_chip(tmp_path):
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    rec = v.released_chip()
    v.destroy_released_chip()
    assert v.released_chip() is None
    assert not _pairs(plug, rec["pairing"])
    with pytest.raises(B.NotThisChip):
        v.bind_blank_chip(PIN, plug.chip)


def test_wipe_while_bound_still_destroys_the_chip(tmp_path):
    v, plug = bound(tmp_path)
    pairing = v._read()["bc"]["pairing"]
    v.wipe()
    assert v.released_chip() is None
    assert not _pairs(plug, pairing)


def test_unbind_with_the_chip_unplugged_changes_nothing(tmp_path):
    v, plug = bound(tmp_path)
    plug.on = False
    with pytest.raises(ChipMissing):
        v.unbind_chip(PIN)
    plug.on = True
    assert v.info()["blank_chip"] and v.released_chip() is None
    assert v.unlock(PIN).mnemonic == WORDS.strip()


def test_roll_cut_off_before_the_chip_took_it(tmp_path, monkeypatch):
    """Power cut after the new secret was saved but before DeriveKey: the
    record keeps both, and SET UP CHIP picks the one the chip knows."""
    v, plug = bound(tmp_path)

    def cut(self, save):
        save(os.urandom(32))
        raise ChipError("power cut")
    monkeypatch.setattr(B.BlankChip, "roll_pairing", cut)
    assert v.unbind_chip(PIN) == {"chip_reset": False, "step": "new pairing secret"}
    monkeypatch.undo()
    rec = json.load(open(v.pending_path))
    assert rec["released"] and rec.get("old")
    assert v.unlock(PIN).mnemonic == WORDS.strip()    # the seed is safe: PIN alone
    v.bind_blank_chip(PIN, plug.chip)                 # and the chip binds again
    assert v.info()["blank_chip"] and v.unlock(PIN).mnemonic == WORDS.strip()


def test_roll_reply_lost_after_the_chip_took_it(tmp_path, monkeypatch):
    """The chip rolled but its reply never arrived: roll_pairing sees the
    new secret works and carries on."""
    v, plug = bound(tmp_path)
    real = ATECC.raw
    lost = {"n": 0}

    def raw(self, op, p1, p2, data=b"", *a, **k):
        out = real(self, op, p1, p2, data, *a, **k)
        if op == B.OP_DERIVEKEY and not lost["n"]:
            lost["n"] += 1
            raise ChipError("no reply")
        return out
    monkeypatch.setattr(ATECC, "raw", raw)
    v.unbind_chip(PIN)
    monkeypatch.undo()
    rec = v.released_chip()
    assert lost["n"] == 1 and "old" not in rec and _pairs(plug, rec["pairing"])


def test_roll_nonce_timed_out_tries_again(tmp_path, monkeypatch):
    """DeriveKey refused (TempKey lost to the watchdog): still on the old
    secret, so it simply rolls again."""
    v, plug = bound(tmp_path)
    real = ATECC.raw
    seen = {"n": 0}

    def raw(self, op, p1, p2, data=b"", *a, **k):
        if op == B.OP_DERIVEKEY and not seen["n"]:
            seen["n"] += 1
            raise ChipError("execution error")
        return real(self, op, p1, p2, data, *a, **k)
    monkeypatch.setattr(ATECC, "raw", raw)
    v.unbind_chip(PIN)
    monkeypatch.undo()
    assert seen["n"] == 1 and _pairs(plug, v.released_chip()["pairing"])


def test_released_chip_has_no_pin_to_guess(tmp_path):
    """An unbound chip guards nothing: its SECRET is random bytes nobody
    has, and the seed file doesn't use it."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    assert "bc" not in v._read()
    rec = v.released_chip()
    with pytest.raises(B.WrongPin):                   # no PIN set: any key is wrong
        B.BlankChip(plug.chip, base64.b64decode(rec["pairing"])).change_pin(
            os.urandom(32), os.urandom(32))


def test_unbind_cut_off_before_the_chip_was_reset(tmp_path, monkeypatch):
    """Unplugged right after the seed file went PIN-only: the chip still has
    the old PIN and SECRET. SET UP CHIP with the same PIN must bind it again
    without costing chip tries."""
    v, plug = bound(tmp_path)

    def cut(self, pin_key):
        raise ChipError("unplugged")
    monkeypatch.setattr(B.BlankChip, "release", cut)
    assert v.unbind_chip(PIN) == {"chip_reset": False, "step": "reset (PIN and SECRET)"}
    monkeypatch.undo()
    assert v.unlock(PIN).mnemonic == WORDS.strip()    # PIN alone
    v.bind_blank_chip(PIN, plug.chip)
    assert v.info()["blank_chip"] and v.chip_tries() == (0, L.TRY_LIMIT)
    assert v.unlock(PIN).mnemonic == WORDS.strip()
