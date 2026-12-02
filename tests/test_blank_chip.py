"""The blank-chip setup and PIN guard on the simulated ATECC608B
(core/hw/atecc_sim.py), which starts from the real chip's factory config."""
import os

import pytest

from core.hw import atecc_layout as L
from core.hw import blank_chip as B
from core.hw.atecc import ATECC, ChipError
from core.hw.atecc_sim import Sim608

PIN = bytes([1]) * 32
OTHER = bytes([2]) * 32


class Wire:
    """The I2C wires: records every byte both ways."""
    def __init__(self, sim):
        self.sim, self.seen = sim, []

    def wake(self):
        self.sim.wake()

    def sleep(self):
        self.sim.sleep()

    def close(self):
        self.sim.close()

    def command(self, pkt, op):
        out = self.sim.command(pkt, op)
        self.seen += [bytes(pkt), bytes(out)]
        return out


def fresh():
    sim = Sim608(seed=os.urandom(32))
    wire = Wire(sim)
    return sim, wire, ATECC(wire)


def ready():
    sim, wire, chip = fresh()
    pairing, secret = B.set_up(chip, PIN)
    return sim, wire, chip, B.BlankChip(chip, pairing), secret


# ---------------------------------------------------------------- the plan
def test_plan_on_the_real_factory_config():
    sim, wire, chip = fresh()
    current, planned, problems = B.plan(chip)
    assert problems == []
    assert planned[16] == 0xC0 and planned[14] & 1             # still I2C at 0x60
    assert planned[0:16] == current[0:16] and planned[84:90] == current[84:90]
    assert planned[18] == 0x61 and planned[90:92] == b"\x02\x15"
    assert L.describe(planned)[0].startswith("I2C address 0x60")
    assert all(op in (0x02,) for op, _, _ in sim.log)          # the plan only reads


@pytest.mark.parametrize("byte,value,why", [
    (16, 0xE1, "stop answering at 0x60"), (14, 0x5C, "I2C would be switched off"),
    (6, 0x50, "revision")])
def test_check_refuses_dangerous_configs(byte, value, why):
    current = bytes(L.default_blank())
    bad = bytearray(L.config_for(current))
    bad[byte] = value
    assert any(why in p for p in L.check(bytes(bad), current))


def test_check_refuses_a_chip_already_set_up():
    locked = bytearray(L.default_blank())
    locked[87] = 0x00
    with pytest.raises(ValueError, match="already locked"):
        L.config_for(bytes(locked))


def test_writing_the_config_is_reversible_and_never_touches_fixed_bytes():
    sim, wire, chip = fresh()
    _, planned, _ = B.plan(chip)
    B.write_config(chip, planned)
    assert not sim.config_locked and bytes(sim.config) == planned
    words = {p2 for op, p1, p2 in sim.log if op == 0x12}
    assert words and min(words) >= 4 and 21 not in words
    B.write_config(chip, L.config_for(L.default_blank()[:2] + planned[2:]))  # again: fine


def test_lock_refuses_if_the_chip_holds_anything_else():
    sim, wire, chip = fresh()
    _, planned, _ = B.plan(chip)
    B.write_config(chip, planned)
    sim.config[40] ^= 0x01                                      # a bit flipped on the wires
    with pytest.raises(ChipError, match="isn't the planned one"):
        B.lock_config(chip, planned)
    assert not sim.config_locked


# --------------------------------------------------------------- set up, use
def test_set_up_then_unlock():
    sim, wire, chip, bc, secret = ready()
    assert sim.config_locked and sim.data_locked and len(secret) == 32
    assert bc.unlock(PIN) == secret
    assert bc.tries() == (0, L.TRY_LIMIT)


def test_wrong_pins_count_down_and_a_right_one_resets():
    sim, wire, chip, bc, secret = ready()
    for left in range(L.TRY_LIMIT - 1, L.TRY_LIMIT - 4, -1):
        with pytest.raises(B.WrongPin) as e:
            bc.unlock(OTHER)
        assert e.value.left == left
    assert bc.tries() == (3, L.TRY_LIMIT - 3)
    assert bc.unlock(PIN) == secret
    assert bc.tries() == (0, L.TRY_LIMIT)


def test_the_limit_ends_the_chip_for_good():
    sim, wire, chip, bc, secret = ready()
    for _ in range(L.TRY_LIMIT - 1):
        with pytest.raises(B.WrongPin):
            bc.unlock(OTHER)
    with pytest.raises(B.ChipUsedUp):
        bc.unlock(OTHER)                                        # the last one
    for pin in (OTHER, PIN):
        with pytest.raises(B.ChipUsedUp):
            bc.unlock(pin)                                      # even the right PIN


def test_copying_the_card_doesnt_reset_the_count():
    """The count lives in the chip: a fresh BlankChip (another copy of the
    card's pairing secret) sees the same tries left."""
    sim, wire, chip, bc, secret = ready()
    with pytest.raises(B.WrongPin):
        bc.unlock(OTHER)
    again = B.BlankChip(ATECC(wire), bc.pairing)
    assert again.tries() == (1, L.TRY_LIMIT - 1)


def test_change_pin_keeps_the_secret():
    sim, wire, chip, bc, secret = ready()
    assert bc.change_pin(PIN, OTHER) == secret
    assert bc.unlock(OTHER) == secret
    with pytest.raises(B.WrongPin):
        bc.unlock(PIN)
    with pytest.raises(B.WrongPin):
        bc.change_pin(PIN, PIN)                                 # old PIN wrong now


def test_another_device_gets_nothing():
    sim, wire, chip, bc, secret = ready()
    stranger = B.BlankChip(chip, os.urandom(32))
    with pytest.raises(B.NotThisChip):
        stranger.unlock(PIN)
    assert bc.unlock(PIN) == secret


def test_brick_ends_it():
    sim, wire, chip, bc, secret = ready()
    bc.brick()
    with pytest.raises(B.NotThisChip):
        bc.unlock(PIN)
    assert bytes(sim.data[L.PAIRING]) != bc.pairing


def test_no_secret_crosses_the_wires_in_clear():
    """After setup. (Setup itself writes the chip's random keys in clear,
    once, before the data lock, as COLDCARD does at its factory: so it's
    done with nothing else on the wires.)"""
    sim, wire, chip, bc, secret = ready()
    wire.seen.clear()
    bc.unlock(PIN)
    bc.change_pin(PIN, OTHER)
    traffic = b"".join(wire.seen)
    for name, value in (("secret", secret), ("attempt key", bytes(sim.data[L.ATTEMPT])),
                        ("PIN digest", bytes(sim.data[L.MAIN_PIN]))):
        assert value not in traffic, name


def test_sleep_forgets_authorization():
    sim, wire, chip, bc, secret = ready()
    bc.unlock(PIN)
    with pytest.raises(ChipError):
        chip.raw(0x47, 0x04, L.ATTEMPT)          # HMAC with the attempt key, not paired now


def test_unplugged_chip():
    sim, wire, chip, bc, secret = ready()
    sim.unplug()
    with pytest.raises(OSError):
        bc.unlock(PIN)


def test_set_up_needs_a_blank_chip():
    sim, wire, chip, bc, secret = ready()
    with pytest.raises(ChipError, match="already locked"):
        B.set_up(chip, PIN)


# --------------------------------------------------------------- dry run
def test_dry_run_reads_only_and_says_what_it_would_do(monkeypatch, capsys):
    from core.hw import atecc
    from core.signer import Signer
    monkeypatch.setenv("CZ_SE", "sim-blank")
    sim = atecc._sim_singleton(True)
    before = (bytes(sim.cfg), sim.calls) if hasattr(sim, "cfg") else None
    r = Signer.chip_dry_run(object.__new__(Signer))
    assert r["ok"], r
    text = "\n".join(r["lines"])
    assert "I2C address stays 0x60" in text and "nothing was written" in text
    assert r["changed"] and 16 not in r["changed"]           # the address byte untouched
    assert all(len(line) <= 30 for line in r["lines"])
    err = capsys.readouterr().err
    assert "chip: dry run: planned" in err
    if before:
        assert bytes(sim.cfg) == before[0]                   # nothing written


def test_dry_run_without_a_chip(monkeypatch):
    from core.signer import Signer
    monkeypatch.setenv("CZ_SE", "none")
    monkeypatch.setattr("core.hw.atecc.scan_chips", lambda: [])
    r = Signer.chip_dry_run(object.__new__(Signer))
    assert not r["ok"] and r["lines"][0] == "No blank chip found."


def test_dry_run_on_the_hardware_screen(monkeypatch):
    from test_app import app as _app  # noqa: F401
    from ui import hardware_flow
    from ui.widgets import MessageScreen
    from core import config
    calls = []

    class FakeSigner:
        def chip_dry_run(self):
            calls.append(1)
            return {"ok": True, "lines": ["Would write 1 config bytes:"], "changed": [20]}

    class App:
        def __init__(self):
            self.stack, self.signer = [], FakeSigner()
            blank = {"state": "blank", "where": "GPIO", "address": 0x60, "kind": "Blank ATECC608",
                     "m5": False, "serial": "0123d3e5401aff81ee"}
            self.hw = {"chip": dict(blank, found=[blank])}
            self.settings = config.Settings()

        def push(self, s):
            self.stack.append(s)

        def pop(self):
            self.stack.pop()

        def job(self, label, fn, on_done, on_error=None):
            on_done(self, fn())
    a = App()
    hardware_flow.chip_menu(a, m5=False)
    menu = a.stack[-1]
    rows = [r[0] for r in (menu.items() if callable(menu.items) else menu.items)]
    assert "DRY RUN" in rows
    row = next(r for r in (menu.items() if callable(menu.items) else menu.items) if r[0] == "DRY RUN")
    row[1](a)
    assert calls == [1] and isinstance(a.stack[-1], MessageScreen)
    assert a.stack[-1].title == "DRY RUN" and len(a.stack) == 2   # the chip menu stays under it
