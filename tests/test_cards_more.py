"""TAPSIGNER setup, backup, code change and its own wallet; SATSCARD slots
opened before. Against the simulated cards (core/cktap.py), which follow
Coinkite's protocol document: a real card is the final check."""
import pytest
from embit import bip32
from embit.networks import NETWORKS
from embit.psbt import PSBT
from embit.script import address_to_scriptpubkey
from embit.transaction import Transaction

from core import cktap
from core.config import Settings
from core.wallet import WalletService

from test_core import DEST, fake_tx
from script_vm import verify_tx

CODE = "123456"


def tap(card):
    c = cktap.Card(card.transmit)
    c.select()
    return c


# ------------------------------------------------------------ TAPSIGNER
def test_fresh_tapsigner_setup_once():
    card = cktap.SimTapsigner(fresh=True)
    c = tap(card)
    assert not c.set_up
    with pytest.raises(cktap.CardError):
        c.xpub(CODE)                                   # nothing to show yet
    assert c.setup_tapsigner(CODE) == [84 | cktap.H, cktap.H, cktap.H]
    assert c.set_up and card.root is not None
    with pytest.raises(cktap.CardError, match="already set up"):
        c.setup_tapsigner(CODE)


def test_setup_with_a_wrong_code_changes_nothing():
    card = cktap.SimTapsigner(fresh=True)
    c = tap(card)
    with pytest.raises(cktap.CardError) as e:
        c.setup_tapsigner("000000")
    assert e.value.code == 401 and card.root is None


def test_backup_opens_with_the_key_on_the_back():
    card = cktap.SimTapsigner(fresh=True)
    c = tap(card)
    c.setup_tapsigner(CODE)
    data = c.backup(CODE)
    assert c.status["num_backups"] == 1
    xprv, path = cktap.decrypt_backup(data, card.backup_key.hex())
    assert path == "m/84h/0h/0h"
    assert cktap.backup_fingerprint(xprv) == card.root.my_fingerprint.hex()
    with pytest.raises(cktap.CardError, match="doesn't open"):
        cktap.decrypt_backup(data, "00" * 16)
    with pytest.raises(cktap.CardError, match="32 hex"):
        cktap.decrypt_backup(data, "123")


def test_code_change_needs_a_backup_first():
    card = cktap.SimTapsigner(fresh=True)
    c = tap(card)
    c.setup_tapsigner(CODE)
    with pytest.raises(cktap.CardError) as e:
        c.change_code(CODE, "24681357")
    assert e.value.code == 425
    c.backup(CODE)
    with pytest.raises(cktap.CardError, match="6 to 32 digits"):
        c.change_code(CODE, "12ab56")
    c.change_code(CODE, "24681357")
    with pytest.raises(cktap.CardError) as e:
        c.xpub(CODE)
    assert e.value.code == 401
    c.xpub("24681357")                                 # the new code works


def test_derive_key_must_match_the_xpub():
    """The derive signature isn't relied on (see below); a card that names a
    different key than its xpub is refused."""
    card = cktap.SimTapsigner()
    c = tap(card)
    real = card.c_derive

    def lie(req):
        r = real(req)
        r["pubkey"] = r["master_pubkey"]
        return r
    card.c_derive = lie
    with pytest.raises(cktap.CardError, match="account key"):
        c.single_key(CODE, "signet")


def test_tapsigner_own_wallet_spends(tmp_path):
    """The card as a wallet of its own (Nunchuk-style wpkh m/84h/1h/0h on
    signet): watch-only here, the card signs, the tx is valid."""
    card = cktap.SimTapsigner(fresh=True)
    c = tap(card)
    c.setup_tapsigner(CODE)
    k = c.single_key(CODE, "signet")
    assert k["path"] == "m/84h/1h/0h" and k["descriptor"].startswith(f"wpkh([{k['xfp']}/84h/1h/0h]tpub")
    # the same addresses any wallet derives from the card's key (Nunchuk, Sparrow)
    acct = card.root.derive("m/84h/1h/0h/0/0")
    from embit.script import p2wpkh
    w = WalletService(Settings(network="signet"), k["descriptor"], k["change"], k["xfp"],
                      in_memory=True)
    _, addr = w.receive_address()
    assert addr == p2wpkh(acct.key.get_public_key()).address(NETWORKS["signet"])
    w.record_unconfirmed(fake_tx(address_to_scriptpubkey(addr), 80_000).serialize())
    built = w.build(DEST, 25_000, fee_rate=2)
    signed, n = cktap.sign_psbt(c, CODE, built["psbt"], "signet", single=True)
    assert n == 1 and card.signed == 1
    tx = w.finalize(signed)
    p = PSBT.from_string(signed)
    verify_tx(Transaction.parse(tx.raw),
              [(p.utxo(i).script_pubkey.data, p.utxo(i).value) for i in range(len(p.inputs))])


def test_own_wallet_refuses_another_card():
    a, b = cktap.SimTapsigner(), cktap.SimTapsigner()
    ca, cb = tap(a), tap(b)
    k = ca.single_key(CODE, "signet")
    w = WalletService(Settings(network="signet"), k["descriptor"], k["change"], k["xfp"],
                      in_memory=True)
    _, addr = w.receive_address()
    w.record_unconfirmed(fake_tx(address_to_scriptpubkey(addr), 50_000).serialize())
    built = w.build(DEST, 10_000, fee_rate=2)
    with pytest.raises(cktap.CardError, match="isn't a signer"):
        cktap.sign_psbt(cb, CODE, built["psbt"], "signet", single=True)


def test_moving_between_single_and_multisig_paths():
    card = cktap.SimTapsigner()
    c = tap(card)
    c.cosigner_key(CODE, "signet")
    assert card.path == cktap.multisig_path("signet")
    c.single_key(CODE, "signet")
    assert card.path == cktap.single_path("signet")


# ------------------------------------------------------------- SATSCARD
def test_opened_slot_key_and_address():
    card = cktap.SimSatscard()
    c = tap(card)
    c.unseal(CODE)
    c.new_slot(CODE)
    assert c.dump(1)["state"] == "sealed" and c.dump(5)["state"] == "unused"
    info = c.dump(0)
    assert info["state"] == "unsealed" and info["addr"] == card._addr(card.slots[0]["pub"])
    key = c.opened_key(CODE, 0, NETWORKS["test"])
    assert key.secret == card.slots[0]["priv"]
    with pytest.raises(cktap.CardError, match="isn't opened"):
        c.opened_key(CODE, 1, NETWORKS["test"])
    assert card.slots[1]["state"] == "sealed"          # dump never opens a slot


def test_opened_slot_key_must_match_its_address():
    card = cktap.SimSatscard()
    c = tap(card)
    c.unseal(CODE)
    real = card.c_dump

    def lie(req):
        r = real(req)
        if "privkey" in r:
            r["privkey"] = bytes(31) + b"\x05"
        return r
    card.c_dump = lie
    with pytest.raises(cktap.CardError, match="doesn't match"):
        c.opened_key(CODE, 0, NETWORKS["test"])


def test_certificate_headers_all_recover():
    """Found 9 Dec: real cards sign certificates with headers 31-34
    (compressed key). Every header family must recover the same key, as
    Coinkite's library ((header - 27) & 3)."""
    import os
    from embit import ec
    from embit.util import secp256k1
    from core import cktap
    priv = os.urandom(32)
    pub = ec.PrivateKey(priv).get_public_key().sec()
    digest = cktap.sha256(b"subject")
    rs = secp256k1.ecdsa_sign_recoverable(digest, priv)
    raw, rec = secp256k1.ecdsa_recoverable_signature_serialize_compact(rs)
    for base in (27, 31, 35, 39):
        assert cktap.recover65(digest, bytes([base + rec]) + raw) == pub
    for bad in (bytes([26]) + raw, bytes([43]) + raw, bytes([31]) + raw[:-1]):
        with pytest.raises(cktap.CardError):
            cktap.recover65(digest, bad)


def test_derive_signature_is_logged_and_the_xpub_decides():
    """Found 9 Dec: a real TAPSIGNER's derive signature matched neither the
    derived nor the master key. Coinkite's library doesn't check it when it
    sets the path; the wallet now notes it and relies on the xpub check."""
    from core import cktap

    class MasterSigns(cktap.SimTapsigner):
        def c_derive(self, req):
            r = super().c_derive(req)
            k = self.root.derive(self.path)
            msg = b"OPENDIME" + self.nonce + req["nonce"] + k.chain_code
            r["sig"] = self._sign(self.root.key.secret, cktap.sha256(msg))
            return r

    class OddSig(cktap.SimTapsigner):
        def c_derive(self, req):
            r = super().c_derive(req)
            r["sig"] = bytes(64)
            return r

    class WrongXpub(cktap.SimTapsigner):
        def c_xpub(self, req):
            r = super().c_xpub(req)
            if not req.get("master"):
                from embit import bip32
                import os
                r["xpub"] = bip32.HDKey.from_seed(os.urandom(32)).derive(
                    self.path).to_public().serialize()
            return r

    for cls, ok in ((cktap.SimTapsigner, True), (MasterSigns, True), (OddSig, True),
                    (WrongXpub, False)):
        card = cls()
        c = cktap.Card(card.transmit)
        c.select()
        if ok:
            assert c.single_key(card.cvc.decode(), "bitcoin")["xpub"]
        else:
            with pytest.raises(cktap.CardError, match="don't agree"):
                c.single_key(card.cvc.decode(), "bitcoin")
            with pytest.raises(cktap.CardError, match="don't agree"):
                c.cosigner_key(card.cvc.decode(), "bitcoin")


def test_account_checks_every_reported_field():
    """Outside review, 17 Dec: only the account key and depth were compared,
    so a different chain code (different addresses from the same key), a
    wrong child number, master key or path, or a private xpub got through."""
    from embit import bip32

    def card_with(change):
        card = cktap.SimTapsigner()
        c = tap(card)
        real_xpub, real_derive, real_status = card.c_xpub, card.c_derive, card.c_status
        change(card, real_xpub, real_derive, real_status)
        return card, c

    def other_cc(card, rx, rd, rs):
        def x(req):
            r = rx(req)
            if not req.get("master"):
                k = bip32.HDKey.parse(r["xpub"])
                k.chain_code = bytes(32)
                r["xpub"] = k.serialize()
            return r
        card.c_xpub = x

    def wrong_master(card, rx, rd, rs):
        def d(req):
            r = rd(req)
            r["master_pubkey"] = r["pubkey"]
            return r
        card.c_derive = d

    def private(card, rx, rd, rs):
        def x(req):
            r = rx(req)
            if not req.get("master"):
                r["xpub"] = card.root.derive(card.path).serialize()
            return r
        card.c_xpub = x

    def wrong_path(card, rx, rd, rs):
        def st(req):
            r = rs(req)
            if r.get("path"):
                r["path"] = list(r["path"][:-1]) + [r["path"][-1] + 1]
            return r
        card.c_status = st

    for change, what in ((other_cc, "chain code"), (wrong_master, "master key"),
                         (private, "private key"), (wrong_path, "path")):
        for fn in ("single_key", "cosigner_key"):
            card, c = card_with(change)
            with pytest.raises(cktap.CardError, match=what):
                getattr(c, fn)(CODE, "signet")
    card = cktap.SimTapsigner()               # and an honest card still works
    c = tap(card)
    assert c.single_key(CODE, "signet")["xpub"]
    assert c.cosigner_key(CODE, "signet").startswith("[")


def test_new_code_is_ascii_digits_only():
    """str.isdigit() takes other scripts' digits; refuse them here, before
    anything is sent to the card."""
    card = cktap.SimTapsigner()
    c = tap(card)
    sent = []
    real = c.send
    c.send = lambda cmd, **kw: (sent.append(cmd), real(cmd, **kw))[1]
    for bad in ("١٢٣٤٥٦", "12345²", "12345", "1" * 33, "12 3456"):
        with pytest.raises(cktap.CardError, match="0-9"):
            c.change_code(CODE, bad)
    assert "change" not in sent
