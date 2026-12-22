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


def _rel(v):
    """The one unbound chip's record (these tests have one chip)."""
    return next(iter(v.released_chips().values()), None)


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
    rec = _rel(v)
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
    assert _rel(v) is not None              # an unbound chip outlives the wallet
    v.create(NEW, OTHER_WORDS, "testnet", blank_chip=plug.chip)
    assert v.info()["blank_chip"]
    assert v.unlock(NEW).mnemonic == OTHER_WORDS.strip()
    assert _rel(v) is None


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
    assert _rel(v) is None
    assert v.unlock(PIN).mnemonic == WORDS.strip()
    with pytest.raises(B.NotThisChip):                # nothing can set it up again
        v.bind_blank_chip(PIN, plug.chip)


def test_destroy_an_unbound_chip(tmp_path):
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    rec = _rel(v)
    v.destroy_released_chip()
    assert _rel(v) is None
    assert not _pairs(plug, rec["pairing"])
    with pytest.raises(B.NotThisChip):
        v.bind_blank_chip(PIN, plug.chip)


def test_wipe_while_bound_still_destroys_the_chip(tmp_path):
    v, plug = bound(tmp_path)
    pairing = v._read()["bc"]["pairing"]
    v.wipe()
    assert _rel(v) is None
    assert not _pairs(plug, pairing)


def test_unbind_with_the_chip_unplugged_changes_nothing(tmp_path):
    v, plug = bound(tmp_path)
    plug.on = False
    with pytest.raises(ChipMissing):
        v.unbind_chip(PIN)
    plug.on = True
    assert v.info()["blank_chip"] and _rel(v) is None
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
    rec = _rel(v)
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
    rec = _rel(v)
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
    assert seen["n"] == 1 and _pairs(plug, _rel(v)["pairing"])


def test_released_chip_has_no_pin_to_guess(tmp_path):
    """An unbound chip guards nothing: its SECRET is random bytes nobody
    has, and the seed file doesn't use it."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    assert "bc" not in v._read()
    rec = _rel(v)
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


# --------------------------------------------------------------- 0.9.21
def test_wipe_never_touches_the_unbound_record(tmp_path, monkeypatch):
    """The record is never deleted and written back (a power cut in
    between would have lost the chip): WIPE leaves the file alone."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    path = v._released_path(_rel(v)["serial"])
    real = os.remove

    def remove(p, *a, **k):
        assert os.path.abspath(p) != os.path.abspath(path), "WIPE removed the unbound record"
        return real(p, *a, **k)
    monkeypatch.setattr(os, "remove", remove)
    v.wipe()
    monkeypatch.undo()
    assert os.path.exists(path) and _rel(v) is not None


def test_signer_wipe_keeps_the_unbound_record(tmp_path):
    from core.signer import Signer
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    path = v._released_path(_rel(v)["serial"])
    before = open(path, "rb").read()
    s = Signer.__new__(Signer)
    s.dir, s.vault, s._login = str(tmp_path), v, None
    s.lock = lambda *a, **k: None
    s.wipe_all()
    assert open(path, "rb").read() == before


def test_a_second_chip_does_not_overwrite_the_first(tmp_path):
    """Unbind chip A, set up chip B: A's record must survive, and A can be
    set up again later."""
    v, plug_a = bound(tmp_path)
    v.unbind_chip(PIN)
    tag_a = _rel(v)["serial"]
    plug_b = Plug()                              # its own random serial
    v.chip_finder = lambda tag: (plug_a.chip if tag == tag_a else plug_b.chip)
    v.bind_blank_chip(PIN, plug_b.chip)
    assert v.info()["blank_chip"] and v.released_chip(tag_a) is not None
    v.unbind_chip(PIN)                          # now both are unbound
    assert len(v.released_chips()) == 2
    v.bind_blank_chip(PIN, plug_a.chip)         # and A binds again
    assert v.unlock(PIN).mnemonic == WORDS.strip()


def test_destroy_of_a_bound_chip_that_isnt_reached_says_so(tmp_path, monkeypatch):
    v, plug = bound(tmp_path)

    def gone(self):
        raise ChipError("unplugged")
    monkeypatch.setattr(B.BlankChip, "brick", gone)
    assert v.unbind_chip(PIN, destroy=True) == {"destroyed": False}
    monkeypatch.undo()
    rec = _rel(v)
    assert rec and rec.get("destroy_failed")    # kept, so it can be destroyed later
    assert v.unlock(PIN).mnemonic == WORDS.strip()
    v.destroy_released_chip()                   # plugged back in: now it goes
    assert _rel(v) is None
    with pytest.raises(B.NotThisChip):
        v.bind_blank_chip(PIN, plug.chip)


def test_old_single_record_is_migrated(tmp_path):
    """0.9.20 kept an unbound chip in chip-pairing.pending."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    rec = _rel(v)
    os.remove(v._released_path(rec["serial"]))
    with open(v.pending_path, "w") as f:
        json.dump(rec, f)
    assert _rel(v)["pairing"] == rec["pairing"] and not os.path.exists(v.pending_path)
    v.bind_blank_chip(PIN, plug.chip)
    assert v.info()["blank_chip"]


# --------------------------------------------------------------- 0.9.26
def test_a_stale_copy_cant_spend_the_chips_tries(tmp_path):
    """The owner's case (21 Dec): a copy made while the chip was unbound,
    then the chip bound from the other card. The stale copy must be told
    the chip belongs to another card, without one try spent."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    stale_dir = tmp_path / "stale"
    shutil.copytree(tmp_path, stale_dir, ignore=shutil.ignore_patterns("stale"))
    v.bind_blank_chip(PIN, plug.chip)                   # card 1 binds it again
    before = v.chip_tries()
    stale = Vault(str(stale_dir), chip_factory=plug.factory)
    tag = _rel(stale)["serial"]
    assert not stale.released_usable(tag)               # the menu won't offer SET UP as "free"
    for pin in (PIN, PIN, PIN):                         # again and again: refused before any try
        with pytest.raises(B.NotThisChip):
            stale.bind_blank_chip(pin, plug.chip)
    assert v.chip_tries() == before                     # not a single try spent
    assert stale.released_chip(tag) is None             # the stale record is dropped
    assert v.unlock(PIN).mnemonic == WORDS.strip()      # card 1 is fine


def test_binding_rolls_the_pairing_secret(tmp_path):
    """Whatever pairing secret the card had before SET UP CHIP, the bound
    wallet uses a new one."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)
    before = _rel(v)["pairing"]
    v.bind_blank_chip(PIN, plug.chip)
    after = v._read()["bc"]["pairing"]
    assert after != before
    assert not _pairs(plug, before) and _pairs(plug, after)


def test_a_fresh_chip_is_rolled_too(tmp_path):
    v, plug = bound(tmp_path)
    assert _pairs(plug, v._read()["bc"]["pairing"])
    # the setup record's secret (what a copy made mid-setup would hold) is dead
    plug2 = Plug()
    v2 = Vault(str(tmp_path / "w2"), chip_factory=plug2.factory)
    v2.create(PIN, WORDS, "testnet")
    seen = {}
    real = B.BlankChip.roll_pairing

    def spy(self, save):
        seen["old"] = self.pairing
        return real(self, save)
    import unittest.mock as m
    with m.patch.object(B.BlankChip, "roll_pairing", spy):
        v2.bind_blank_chip(PIN, plug2.chip)
    assert not _pairs(plug2, base64.b64encode(seen["old"]).decode())


def test_bind_roll_cut_off_resumes(tmp_path, monkeypatch):
    """Power cut after the new secret was saved, before the seed file: SET
    UP CHIP again picks the secret the chip knows and finishes."""
    v, plug = bound(tmp_path)
    v.unbind_chip(PIN)

    def cut(self, save):
        save(os.urandom(32))
        raise KeyboardInterrupt("power cut")
    monkeypatch.setattr(B.BlankChip, "roll_pairing", cut)
    with pytest.raises(KeyboardInterrupt):
        v.bind_blank_chip(PIN, plug.chip)
    monkeypatch.undo()
    assert _rel(v).get("old")
    v.bind_blank_chip(PIN, plug.chip)
    assert v.info()["blank_chip"] and v.unlock(PIN).mnemonic == WORDS.strip()
    assert v.chip_tries() == (0, L.TRY_LIMIT)
