"""tools/card_audit.py against small fake card images built with the real
vault code: the no-chip control, a chip-locked wallet, a wallet bound to
the chip later (old copy left in free space) and planted plain-text leaks."""
import importlib.util
import os
import secrets

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from core.vault import Vault

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORDS = " ".join(["abandon"] * 11 + ["about"])
PIN = "482913"


def audit_module():
    spec = importlib.util.spec_from_file_location("card_audit", os.path.join(ROOT, "tools", "card_audit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeChip:
    def __init__(self):
        self.k = ec.generate_private_key(ec.SECP256R1())

    def serial(self):
        return b"\x01\x23" + b"\x55" * 7

    def ecdh(self, slot, point):
        pub = ec.EllipticCurvePublicNumbers(int.from_bytes(point[:32], "big"),
                                            int.from_bytes(point[32:], "big"), ec.SECP256R1()).public_key()
        return self.k.exchange(ec.ECDH(), pub)


def card(tmp_path, chip_from_start=False, bind_later=False, plant=b""):
    chip = FakeChip()
    v = Vault(str(tmp_path / "signer"), chip_factory=lambda: (chip, {"slot": 0}))
    v.create(PIN, WORDS, "main", chip_slot=0 if chip_from_start else None)
    copies = [open(v.path, "rb").read()]
    if bind_later:
        v.bind_chip(PIN, 0)
        copies.insert(0, open(v.path, "rb").read())     # current first, the old one stays behind
    img = bytearray(secrets.token_bytes(3 << 20))
    for n, blob in enumerate(copies):
        img[(n + 1) << 20:((n + 1) << 20) + len(blob)] = blob
    img[(5 << 19):(5 << 19) + len(plant)] = plant
    p = tmp_path / "card.img"
    p.write_bytes(bytes(img))
    return str(p)


def run(mod, path, capsys, words=""):
    import sys
    argv = sys.argv
    sys.argv = ["card_audit", path, "--pin", PIN, "--words", words]
    try:
        code = mod.main()
    finally:
        sys.argv = argv
    return code, capsys.readouterr().out


@pytest.fixture(scope="module")
def mod():
    pytest.importorskip("embit")
    return audit_module()


def test_no_chip_is_the_control(mod, tmp_path, capsys):
    code, out = run(mod, card(tmp_path), capsys)
    assert code == 0 and "OPENS IT" in out and "control" in out


def test_chip_locked_passes(mod, tmp_path, capsys):
    code, out = run(mod, card(tmp_path, chip_from_start=True), capsys, WORDS)
    assert code == 0 and "does not open it" in out and "RESULT: PASS" in out


def test_old_copy_from_before_binding_is_caught(mod, tmp_path, capsys):
    code, out = run(mod, card(tmp_path, bind_later=True), capsys)
    assert code == 1 and "before the chip" in out


def test_wrong_pin_on_a_no_chip_wallet_is_not_a_pass(mod, tmp_path, capsys):
    import sys
    path = card(tmp_path)
    argv, sys.argv = sys.argv, ["card_audit", path, "--pin", "000000", "--words", ""]
    try:
        code = mod.main()
    finally:
        sys.argv = argv
    assert code == 1 and "check the PIN" in capsys.readouterr().out


@pytest.mark.parametrize("plant,what", [
    (b"\nSEED:\nABANDON\nABANDON\nABANDON\n", "in a row"),
    (b'"bc1qcr8te4kr609gcawutmrza0j4xv80jy8z306fyu"', "address 84' receive #0"),
])
def test_plain_text_leaks_are_found(mod, tmp_path, capsys, plant, what):
    code, out = run(mod, card(tmp_path, chip_from_start=True, plant=plant), capsys, WORDS)
    assert code == 1 and what in out


def blank_chip_card(tmp_path):
    from core.hw.atecc import ATECC
    from core.hw.atecc_sim import Sim608
    chip = ATECC(Sim608(seed=os.urandom(32)))
    v = Vault(str(tmp_path / "signer"), chip_factory=lambda: (chip, {}))
    v.create(PIN, WORDS, "main")
    old = open(v.path, "rb").read()
    v.bind_blank_chip(PIN, chip)
    assert v.unlock(PIN).mnemonic == WORDS                 # it does open, with the chip
    img = bytearray(secrets.token_bytes(3 << 20))
    for n, blob in enumerate([open(v.path, "rb").read(), old]):
        img[(n + 1) << 20:((n + 1) << 20) + len(blob)] = blob
    p = tmp_path / "card.img"
    p.write_bytes(bytes(img))
    return str(p)


def test_blank_chip_copy_needs_the_chip(mod, tmp_path, capsys):
    code, out = run(mod, blank_chip_card(tmp_path), capsys)
    assert "blank chip, PIN guard" in out and "does not open it" in out
    assert "13 PIN" in out
    assert code == 1 and "before the chip" in out          # the old PIN-only copy is still caught
