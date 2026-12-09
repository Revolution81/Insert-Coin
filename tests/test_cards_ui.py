"""The new TAPSIGNER and SATSCARD screens, end to end on simulated cards:
set up a new card, back it up and check the backup (on the signer's
screen), use it as a wallet of its own and send from it, change its code;
sweep a SATSCARD slot that was opened before."""
import glob
import os

from embit.script import address_to_scriptpubkey
from embit.transaction import Transaction

from core import cktap
from ui.widgets import MenuScreen

from test_app import app, create_wallet, enter, press, settle, type_text  # noqa: F401
from test_core import DEST, fake_tx
from test_nfc import with_card
from script_vm import verify_tx

CODE = "123456"


def names(app):
    items = app.visible.items() if callable(app.visible.items) else app.visible.items
    return [(it() if callable(it) else it)[0] for it in items]


def pick(app, name):
    app.visible.sel = names(app).index(name)
    enter(app)


def yes(app):
    press(app, "KEY_Z")
    enter(app)


def code(app, c=CODE):
    type_text(app, c)
    enter(app)


def tap_menu(app, reader):
    press(app, "KEY_T")
    reader.present = True
    settle(app)
    assert isinstance(app.visible, MenuScreen), app.visible
    app.render(0)
    return app.visible


def test_new_tapsigner_setup_backup_check(app, tmp_path, monkeypatch):  # noqa: F811
    create_wallet(app)
    card = cktap.SimTapsigner(fresh=True)
    reader = with_card(app, card)
    menu = tap_menu(app, reader)
    assert menu.title == "TAPSIGNER" and "NOT SET UP YET" in " ".join(menu.info)
    assert names(app) == ["SET UP CARD", "DONE"]
    pick(app, "SET UP CARD")
    assert app.visible.title == "SET UP CARD?"
    app.render(0)
    yes(app)
    code(app)
    assert app.visible.title == "CARD READY", getattr(app.visible, "lines", "")
    app.render(0)
    yes(app)                                          # BACK UP
    code(app)
    assert app.visible.title == "CARD BACKUP"
    app.render(0)
    from core import config
    saved = glob.glob(os.path.join(config.APP_DIR, "exports", "InsertCoin-tapsigner-*.aes"))
    assert len(saved) == 1 and card.num_backups == 1
    press(app, "KEY_BACKSPACE")
    while not (isinstance(app.visible, MenuScreen) and app.visible.title == "TAPSIGNER"):
        press(app, "KEY_BACKSPACE")
        settle(app)
        if app.visible.__class__.__name__ == "HomeScreen":
            tap_menu(app, reader)
    pick(app, "CHECK BACKUP")
    code(app)
    assert app.visible.title == "BACKUP KEY"          # on the signer's screen
    type_text(app, "00" * 16)
    enter(app)
    assert "open" in app.visible.error
    from ui.widgets import TextBuffer
    app.visible.buf = TextBuffer("", 40)
    type_text(app, card.backup_key.hex())
    enter(app)
    assert app.visible.title == "BACKUP GOOD", getattr(app.visible, "error", "")
    app.render(0)


def test_tapsigner_own_wallet_send(app, monkeypatch):  # noqa: F811
    create_wallet(app)
    card = cktap.SimTapsigner()
    reader = with_card(app, card)
    tap_menu(app, reader)
    pick(app, "USE AS ITS OWN WALLET")
    code(app)
    assert app.visible.title == "CARD WALLET", getattr(app.visible, "lines", "")
    app.render(0)
    entry = app.card_wallet
    assert entry and app.settings.card_wallets == [entry] and app.wallet_id == entry["id"]
    enter(app)
    settle(app)
    app.render(0)                                     # home shows CARD WALLET
    _, addr = app.wallet.receive_address()
    from embit.script import p2wpkh
    from core.config import NETWORKS as NETS
    from embit.networks import NETWORKS
    coin = NETS[app.settings.network][2]
    want = card.root.derive(f"m/84h/{coin}h/0h/0/0").key.get_public_key()
    assert addr == p2wpkh(want).address(NETWORKS[NETS[app.settings.network][1]])
    app.wallet.record_unconfirmed(fake_tx(address_to_scriptpubkey(addr), 70_000).serialize())
    app.refresh_balance()
    press(app, "KEY_S")
    type_text(app, DEST)
    enter(app)
    type_text(app, "20000")
    enter(app)
    enter(app)                                        # fee
    assert app.visible.title == "CARD WALLET"         # this app's review
    app.render(0)
    reader.present = False                            # card taken away meanwhile
    yes(app)
    settle(app)
    assert app.visible.__class__.__name__ == "TapScreen"
    app.render(0)
    reader.present = True
    settle(app)
    assert app.visible.title == "SIGN WITH CARD"
    code(app)
    settle(app)
    assert app.visible.title in ("SAVED TO OUTBOX", "SENT!"), app.visible.title
    app.render(0)
    assert card.signed == 1
    raw = bytes.fromhex(open(glob.glob(os.path.join(app.outbox_dir, "*.hex"))[0]).read())
    verify_tx(Transaction.parse(raw), [(address_to_scriptpubkey(addr).data, 70_000)])
    # verify address / sign message say why not
    from ui.flow import ReceiveScreen
    app.home()
    app.push(ReceiveScreen())
    settle(app)
    press(app, "KEY_V")
    assert app.visible.title == "CARD WALLET"
    press(app, "KEY_BACKSPACE")
    press(app, "KEY_M")
    assert app.visible.title == "NOT WITH A CARD"


def test_card_wallet_listed_and_removed(app):  # noqa: F811
    create_wallet(app)
    card = cktap.SimTapsigner()
    reader = with_card(app, card)
    tap_menu(app, reader)
    pick(app, "USE AS ITS OWN WALLET")
    code(app)
    enter(app)
    settle(app)
    assert not reader.field                            # the NFC field is off again
    press(app, "KEY_W")
    assert "TAPSIGNER" in names(app)
    pick(app, "TAPSIGNER")
    app.render(0)
    pick(app, "SHOW DESCRIPTOR")
    app.render(0)
    press(app, "KEY_BACKSPACE")
    pick(app, "REMOVE")
    yes(app)
    assert app.settings.card_wallets == [] and app.card_wallet is None and app.wallet_id is None


def test_change_code_needs_backup_then_works(app):  # noqa: F811
    create_wallet(app)
    card = cktap.SimTapsigner(fresh=True)
    reader = with_card(app, card)
    tap_menu(app, reader)
    pick(app, "SET UP CARD")
    yes(app)
    code(app)
    press(app, "KEY_DOWN")
    enter(app)                                        # LATER
    tap_menu(app, reader)
    pick(app, "CHANGE CODE")
    code(app)
    code(app, "24681357")
    code(app, "24681357")
    yes(app)
    assert app.visible.title == "CARD SAYS NO" and "backup" in " ".join(app.visible.lines)
    app.render(0)
    card.num_backups = 1
    enter(app)
    tap_menu(app, reader)
    pick(app, "CHANGE CODE")
    code(app)
    code(app, "24681357")
    code(app, "99999999")
    assert app.visible.title == "DIDN'T MATCH"
    enter(app)
    tap_menu(app, reader)
    pick(app, "CHANGE CODE")
    code(app)
    code(app, "24681357")
    code(app, "24681357")
    yes(app)
    assert app.visible.title == "CODE CHANGED" and card.cvc == b"24681357"
    app.render(0)


def test_satscard_opened_slot_swept(app, monkeypatch):  # noqa: F811
    create_wallet(app)
    card = cktap.SimSatscard()
    c = cktap.Card(card.transmit)
    c.select()
    c.unseal(CODE)                                    # opened in "another app"
    c.new_slot(CODE)
    card.selected = False
    reader = with_card(app, card)
    slot0 = card._addr(card.slots[0]["pub"])
    coin = fake_tx(address_to_scriptpubkey(slot0), 40_000)
    utxos = {slot0: [{"txid": coin.txid().hex(), "vout": 0, "value": 40_000, "height": 900}]}
    monkeypatch.setattr(app.wallet, "foreign_utxos",
                        lambda script: next((u for a, u in utxos.items()
                                             if address_to_scriptpubkey(a).data == script.data), []))
    sent = []
    monkeypatch.setattr(app.wallet, "broadcast", lambda tx, replaces=None: (sent.append(tx),
                                                                           tx.txid)[1])
    monkeypatch.setenv("CZ_FORCE_ONLINE", "1")
    tap_menu(app, reader)
    pick(app, "OPENED SLOTS")
    assert app.visible.title == "OPENED SLOTS"
    app.render(0)
    assert names(app)[0] == "SLOT 1"
    pick(app, "SLOT 1")
    app.render(0)
    pick(app, "SWEEP TO WALLET")
    assert app.visible.title == "SWEEP?"
    app.render(0)
    yes(app)
    code(app)
    assert app.visible.title == "SWEPT!", getattr(app.visible, "lines", "")
    tx = Transaction.parse(sent[0].raw)
    verify_tx(tx, [(address_to_scriptpubkey(slot0).data, 40_000)])
    assert card.slots[1]["state"] == "sealed"         # the new slot stays sealed


def test_tap_screen_says_where_to_hold_the_card(app):  # noqa: F811
    from ui.nfc_flow import _where
    create_wallet(app)
    with_card(app, cktap.SimSatscard())
    assert _where(app) == "on the back"
    app.hw["nfc"]["reader"] = "unit"
    assert _where(app) == "on the NFC Unit"
    press(app, "KEY_T")
    app.render(0)


def test_satscard_after_a_sweep_offers_the_next_slot(app):  # noqa: F811
    """Found 9 Dec on a real card: after a sweep the card itself moves to
    slot 2, still unused; the menu showed only OPENED SLOTS and DONE. It
    must offer SET UP THIS SLOT, and that must give slot 2 an address."""
    create_wallet(app)
    card = cktap.SimSatscard()
    c = cktap.Card(card.transmit)
    c.select()
    c.unseal(CODE)
    card.selected = False
    reader = with_card(app, card)
    tap_menu(app, reader)
    text = " ".join(app.visible.info)
    assert "Slot 2 of 10: UNUSED" in text and "SET UP THIS SLOT" in text
    assert names(app) == ["SET UP THIS SLOT", "OPENED SLOTS", "DONE"]
    app.render(0)
    pick(app, "SET UP THIS SLOT")
    code(app)
    assert app.visible.title == "NEXT SLOT READY", getattr(app.visible, "lines", "")
    assert card.cur == 1 and card.slots[1]["state"] == "sealed"
    enter(app)
    tap_menu(app, reader)
    text = " ".join(app.visible.info)
    assert "Slot 2 of 10: SEALED" in text and "SWEEP TO WALLET" in names(app)
