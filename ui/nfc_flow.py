"""
Tap cards over NFC (the Cap CC1101 & NFC): T on the home screen.

SATSCARD   see the current slot's address and balance, check the card is
           genuine, SWEEP its coins into the open wallet (unseals the slot:
           permanent; the card moves to the next slot), then SET UP THIS SLOT. OPENED SLOTS lists the slots
           opened before (here or in another app) and sweeps what's left.
TAPSIGNER  SET UP CARD (a new card picks its key), BACK UP CARD (its
           encrypted backup to the microSD card) and CHECK BACKUP, CHANGE
           CODE; use it as a wallet of its own (USE AS ITS OWN WALLET:
           this device watches, the card signs, like Nunchuk), or as a
           multisig cosigner (its key for NEW MULTISIG, SIGN PENDING TX).

The NFC field is on only while a TAP screen or a card's menu is up.

Where the trust sits: the card talks to this app process, not the signer
(the reader is on the app's SPI bus). A SATSCARD's key is the card's, not
your seed's, so the sweep is signed here; a TAPSIGNER's signature is
checked against the key the PSBT names before it's added.
"""
from __future__ import annotations

import base64
import time

from core import cktap
from core.hw.nfc import NFCError, SimReader

from . import theme as t
from .input import Kind
from .qrscreens import AnimatedQRScreen
from .theme import BODY, H, PAL, TINY, W
from .widgets import ConfirmScreen, MenuScreen, MessageScreen, Screen, TextInputScreen, fmt_sats


class Session:
    """A card in the field, re-found if the reader lost it."""

    def __init__(self, reader, tag):
        self.reader, self.tag = reader, tag
        self.card = cktap.Card(tag.transmit)

    def ensure(self):
        try:
            self.card.refresh()
        except (NFCError, cktap.CardError, OSError):
            tag = self.reader.poll()
            if tag is None:
                raise cktap.CardError("hold the card to the reader")
            self.tag = tag
            self.card = cktap.Card(tag.transmit)
            self.card.select()

    def root(self) -> bytes:
        """The factory key to check certificates against (the simulator's own)."""
        if isinstance(self.reader, SimReader):
            return self.reader.card.root_pub
        return cktap.FACTORY_ROOT

    def close(self):
        try:
            self.reader.stop()
        except Exception:  # noqa: BLE001
            pass


class TapScreen(Screen):
    """Field on; waits for a card, then hands over a Session."""
    animated = True
    title = "TAP CARD"

    def __init__(self, on_card, want: str | None = None):
        self.on_card = on_card
        self.want = want                  # "satscard" / "tapsigner" / None
        self.error = ""
        self._last = 0.0
        self._done = False

    def on_show(self, app):
        if app.nfc is None:
            self.error = "No NFC reader. Fit the Cap, then SETUP > HARDWARE > RESCAN."

    def on_hide(self, app):
        if not self._done and app.nfc is not None:
            app.nfc.stop()

    def poll(self, app) -> bool:
        if app.nfc is None or self._done:
            return False
        now = time.monotonic()
        if now - self._last < 0.3 and not app.sync_jobs:
            return False
        self._last = now
        try:
            tag = app.nfc.poll()
        except NFCError as e:
            self.error = str(e)[:60]
            return True
        if tag is None:
            return False
        self._done = True
        session = Session(app.nfc, tag)

        def read():
            try:
                session.card.select()
            except NFCError:
                # one more go from the start (field off and on), still held
                session.reader.stop()
                time.sleep(0.05)
                tag2 = session.reader.poll()
                if tag2 is None:
                    raise
                session.tag = tag2
                session.card = cktap.Card(tag2.transmit)
                session.card.select()
            return session

        def got(app, s):
            kind = s.card.kind
            if self.want and kind != self.want:
                s.close()
                app.push(MessageScreen("WRONG CARD", [f"That's a {kind.upper()},",
                                                      f"not a {self.want.upper()}."], border="red"))
                return
            self.on_card(app, s)

        def failed(app, e):
            session.close()
            app.push(MessageScreen("CAN'T READ IT", [str(e)[:60], "", "Hold it flat " + _where(app),
                                                     "and keep it still."], border="red"))
        app.pop()
        app.job("READING CARD...", read, got, failed)
        return True

    def handle(self, ev, app):
        if ev.kind in (Kind.BACK, Kind.HOME, Kind.SELECT):
            app.pop()

    def render(self, app, frame):
        img, d = t.new_canvas()
        t.sky(img, d)
        app.status_bar(img, d, self)
        t.window(d, (30, 24, W - 31, H - 14), "TAP CARD")
        t.sprite(img, t.NFC, (W // 2 - 16, 42), {"w": PAL["cyan"] if frame else PAL["light"]},
                 scale=4)
        if self.error:
            for i, line in enumerate(_wrap(self.error, 34)[:3]):
                t.text(d, (W // 2, 86 + i * 12), line, TINY, "red", align="center")
        else:
            what = {"satscard": "a SATSCARD", "tapsigner": "a TAPSIGNER"}.get(self.want,
                                                                           "a SATSCARD or TAPSIGNER")
            t.text(d, (W // 2, 88), f"Hold {what}", BODY, "white", align="center")
            t.text(d, (W // 2, 102), f"flat {_where(app)}.", BODY, "white", align="center")
        t.text(d, (W // 2, 138), "HOME CANCEL", TINY, "grey", align="center")
        return img


def _where(app) -> str:
    """Where to hold the card: on the NFC Unit (side port), or on the back
    (the Cap's antenna)."""
    return "on the NFC Unit" if app.hw.get("nfc", {}).get("reader") == "unit" else "on the back"


def _wrap(text, n):
    from .widgets import wrap
    return wrap(text, n)


def tap_card(app, want: str | None = None, then=None):
    """T on the home screen (want=None), or a flow that needs one kind."""
    app.push(TapScreen(then or _dispatch, want))


def _dispatch(app, s: Session):
    if s.card.kind == "tapsigner":
        tapsigner_menu(app, s)
    else:
        satscard_menu(app, s)


def _ask_cvc(app, title, then, prompt="6-digit code on the back:"):
    def ok(app, code):
        if not 6 <= len(code) <= 32:
            return "The code is 6 digits (or the one you set)"
        app.pop()
        then(app, code)
        return None
    app.push(TextInputScreen(title, prompt, ok, masked=True, allowed="0123456789", max_len=32))


def _card_error(app, e, retry=None):
    code = getattr(e, "code", 0)
    lines = [str(e)[:60]]
    if code == 401:
        lines += ["", "Check the code on the back.", "After 3 wrong tries the card",
                  "makes you wait 15 seconds."]
    elif code == 429:
        lines += ["", "Keep the card on the reader", "about 15 seconds, then retry."]
    elif code == 425:
        lines = ["The card wants a backup", "before its code can change.", "",
                 "BACK UP CARD first."]
    app.push(MessageScreen("CARD SAYS NO", lines, border="red", then=retry))


# ================================================================ SATSCARD
def satscard_menu(app, s: Session):
    from embit.networks import NETWORKS as EMBIT_NETS

    def read():
        c = s.card
        cur, total = c.slot()
        info = {"slot": cur, "total": total, "addr": "", "state": c.slot_used(),
                "genuine": None, "utxos": None, "testnet": c.testnet}
        if info["state"] == "sealed":
            net = EMBIT_NETS["test" if c.testnet else "main"]
            info["addr"] = c.address(net)
        elif info["state"] == "unsealed":                 # opened: coins may still be on it
            info["addr"] = c.dump(cur)["addr"]
        try:
            info["genuine"] = c.genuine(s.root())
        except (cktap.CardError, NFCError):
            info["genuine"] = False
        if info["addr"] and app.online and app.wallet:
            from embit.script import address_to_scriptpubkey
            try:
                info["utxos"] = app.wallet.foreign_utxos(address_to_scriptpubkey(info["addr"]))
            except Exception:  # noqa: BLE001
                info["utxos"] = None
        return info

    def show(app, info):
        mainnet_wallet = app.settings.network == "bitcoin"
        wrong_net = info["testnet"] == mainnet_wallet
        lines = [f"Slot {info['slot'] + 1} of {info['total']}: "
                 + {"unsealed": "OPENED"}.get(info["state"], info["state"].upper())]
        if info["addr"]:
            lines.append(f"{info['addr'][:14]}...{info['addr'][-8:]}")
        lines.append({True: "Genuine Coinkite card", False: "NOT VERIFIED AS GENUINE",
                      None: "?"}[info["genuine"]])
        if info["utxos"] is not None:
            lines.append(f"Balance: {fmt_sats(sum(u['value'] for u in info['utxos']))} sats")
        elif info["addr"]:
            lines.append("Go Online to see the balance")
        if wrong_net:
            lines.append("CARD IS FOR " + ("TESTNET" if info["testnet"] else "MAINNET"))
        if info["state"] == "unused":
            lines.append("No address yet: SET UP THIS SLOT.")
        elif info["state"] == "unsealed" and info["slot"] + 1 >= info["total"]:
            lines.append("All slots used.")
        items = []
        if info["addr"]:
            items.append(("SHOW ADDRESS", lambda app: app.push(AnimatedQRScreen(
                "SATSCARD", [info["addr"]], ["Slot address.", "Deposit here, or",
                                             "check it in a block", "explorer."]))))
            if not wrong_net:
                items.append(("SWEEP TO WALLET", lambda app: sweep(app, s, info), "", "gold"))
        # A real card moves to the next (unused) slot by itself when one is
        # opened (protocol: "The active slot number increases by one");
        # 0.9.17 offered setup only on an opened slot, so it never showed.
        if info["state"] == "unused":
            items.append(("SET UP THIS SLOT", lambda app: next_slot(app, s), "", "gold"))
        if info["slot"] > 0 or info["state"] == "unsealed":
            items.append(("OPENED SLOTS", lambda app: opened_slots(app, s)))
        items.append(("DONE", lambda app: app.pop()))
        menu = MenuScreen("SATSCARD", items, info=lines)
        menu.on_hide = lambda app: s.close()
        app.push(menu)
    app.job("READING SLOT...", read, show, lambda app, e: (s.close(), _card_error(app, e)))


def sweep(app, s: Session, info):
    """Unseal the slot and move everything in it to the open wallet."""
    if not app.online:
        app.push(MessageScreen("GO ONLINE FIRST", ["Sweeping needs the network", "to find the coins",
                                                   "and broadcast."]))
        return
    if not info["utxos"]:
        app.push(MessageScreen("NOTHING TO SWEEP", ["This slot holds no coins", "(or they're not",
                                                    "visible to your server yet)."]))
        return
    total = sum(u["value"] for u in info["utxos"])
    rate = app.fees()["normal"]

    opened = info["state"] == "unsealed"

    def go(app):
        def with_code(app, cvc):
            def work():
                from embit.networks import NETWORKS as EMBIT_NETS
                s.ensure()
                if opened:
                    key = s.card.opened_key(cvc, info["slot"], EMBIT_NETS[
                        "test" if s.card.testnet else "main"])
                else:
                    key = s.card.unseal(cvc)
                tx, fee, addr = app.wallet.sweep(key, info["utxos"], rate)
                try:
                    txid = app.wallet.broadcast(tx)
                    return "sent", txid, fee, addr
                except Exception:  # noqa: BLE001 - the key is out: keep the signed tx
                    app.save_outbox(tx)
                    return "saved", tx.txid, fee, addr

            def done(app, r):
                kind, txid, fee, addr = r
                app.home()
                app.refresh_balance()
                app.push(MessageScreen("SWEPT!" if kind == "sent" else "SWEEP SAVED", [
                    f"{fmt_sats(total - fee)} sats to {app.wallet_name}",
                    f"(fee {fmt_sats(fee)}).",
                    *(["Broadcast failed: it's in the", "outbox and retries Online."]
                      if kind == "saved" else []),
                    "", "TXID", txid[:32], txid[32:]], big="LOOT"))
            app.job("UNSEALING...", work, done,
                    lambda app, e: _card_error(app, e, retry=lambda app: go(app)))
        _ask_cvc(app, "UNSEAL SLOT", with_code)

    warn = (["The slot is already opened:", "anyone with the card and its",
             "code could take these too."] if opened else
            ["Unsealing is permanent: anyone", "holding the card afterwards can",
             "see this slot was opened."])
    app.push(ConfirmScreen("SWEEP?", [
        f"{fmt_sats(total)} sats in slot {info['slot'] + 1},",
        f"to {app.wallet_name} (fee ~{rate} sat/vB).", *warn], go, danger=not opened,
        yes="SWEEP"))


def opened_slots(app, s: Session):
    """Every slot opened before (here or in another app), with what's left
    on it: an opened slot's coins are as good as anyone's who holds the card
    and its code, so sweep them."""
    def read():
        c = s.card
        cur, total = c.slot()
        rows = []
        for n in range(cur + 1):
            d = c.dump(n)
            if d["state"] != "unsealed":
                continue
            utxos = None
            if app.online and app.wallet:
                from embit.script import address_to_scriptpubkey
                try:
                    utxos = app.wallet.foreign_utxos(address_to_scriptpubkey(d["addr"]))
                except Exception:  # noqa: BLE001
                    utxos = None
            rows.append({"slot": n, "total": total, "state": "unsealed", "addr": d["addr"],
                         "utxos": utxos, "testnet": c.testnet})
        return rows

    def show(app, rows):
        if not rows:
            app.push(MessageScreen("OPENED SLOTS", ["No slot has been opened yet."]))
            return
        items = []
        for r in rows:
            if r["utxos"] is None:
                tag, col = "GO ONLINE", "grey"
            else:
                v = sum(u["value"] for u in r["utxos"])
                tag, col = (f"{fmt_sats(v)} SATS", "gold") if v else ("EMPTY", "grey")
            items.append((f"SLOT {r['slot'] + 1}", _slot_menu(r, s), tag, col))
        items.append(("DONE", lambda app: app.pop()))
        app.push(MenuScreen("OPENED SLOTS", items,
                            info=["Opened slots and what's left.", "Pick one to see or sweep it."]))
    app.job("READING SLOTS...", read, show, lambda app, e: _card_error(app, e))


def _slot_menu(r, s):
    def go(app):
        items = [("SHOW ADDRESS", lambda app: app.push(AnimatedQRScreen(
            f"SLOT {r['slot'] + 1}", [r["addr"]], ["An opened slot's address.",
                                                  "Check it in a block explorer."])))]
        if r["utxos"]:
            items.append(("SWEEP TO WALLET", lambda app: sweep(app, s, r), "", "gold"))
        items.append(("BACK", lambda app: app.pop()))
        app.push(MenuScreen(f"SLOT {r['slot'] + 1}", items,
                            info=[f"{r['addr'][:14]}...{r['addr'][-8:]}", "OPENED"]))
    return go


def next_slot(app, s: Session):
    def with_code(app, cvc):
        def work():
            s.ensure()
            n = s.card.new_slot(cvc)
            return n, s.card.slot()[1]

        def done(app, r):
            n, total = r
            app.home()
            app.push(MessageScreen("NEXT SLOT READY", [f"Slot {n + 1} of {total} is sealed",
                                                       "and ready for deposits.", "",
                                                       "Tap again to see its address."]))
        app.job("SETTING UP...", work, done, lambda app, e: _card_error(app, e))
    _ask_cvc(app, "NEXT SLOT", with_code)


# =============================================================== TAPSIGNER
def tapsigner_menu(app, s: Session):
    c = s.card

    def read():
        try:
            return c.genuine(s.root())
        except (cktap.CardError, NFCError):
            return False

    def show(app, genuine):
        path = c.status.get("path")
        lines = ["Path " + ("m/" + "/".join(f"{p & 0x7FFFFFFF}{'h' if p & 0x80000000 else ''}"
                                            for p in path) if path else "NOT SET UP YET"),
                 f"Backups made: {c.status.get('num_backups', 0)}",
                 "Genuine Coinkite card" if genuine else "NOT VERIFIED AS GENUINE"]
        if not c.set_up:
            items = [("SET UP CARD", lambda app: setup_card(app, s), "", "gold")]
        else:
            items = [("USE AS ITS OWN WALLET", lambda app: use_as_wallet(app, s)),
                     ("USE AS MULTISIG KEY", lambda app: show_key(app, s)),
                     ("BACK UP CARD", lambda app: backup_card(app, s)),
                     ("CHECK BACKUP", lambda app: check_backup(app, s)),
                     ("CHANGE CODE", lambda app: change_code(app, s))]
            if app.wallet and app.wallet.state.get("pending_psbt"):
                items.insert(0, ("SIGN PENDING TX", lambda app: sign_pending(app, s), "", "gold"))
        items.append(("DONE", lambda app: app.pop()))
        menu = MenuScreen("TAPSIGNER", items, info=lines)
        menu.on_hide = lambda app: s.close()
        app.push(menu)
    app.job("READING CARD...", read, show, lambda app, e: (s.close(), _card_error(app, e)))


def setup_card(app, s: Session):
    """A new TAPSIGNER picks its key: once, ever. Then a backup."""
    def with_code(app, cvc):
        def work():
            s.ensure()
            return s.card.setup_tapsigner(cvc)

        def done(app, path):
            app.pop()                                   # the old menu (NOT SET UP)
            app.push(ConfirmScreen("CARD READY", [
                "The card picked its key", "(path m/84h/0h/0h).", "",
                "Back it up now? The backup", "is the only way back if the",
                "card is lost."], lambda app: backup_card(app, s), yes="BACK UP", no="LATER"))
        app.job("SETTING UP...", work, done, lambda app, e: _card_error(app, e))
    app.push(ConfirmScreen("SET UP CARD?", [
        "The card picks its key now,", "one time only (it can't be", "reset). Keep the card on",
        "the reader until it's done."], lambda app: _ask_cvc(app, "SET UP CARD", with_code),
        yes="SET UP"))


def backup_card(app, s: Session):
    """The card's encrypted backup to the microSD card (InsertCoin-exports/)
    and as a QR. It opens only with the backup key printed on the card."""
    def with_code(app, cvc):
        def work():
            from core.cardwallet import save_backup
            s.ensure()
            data = s.card.backup(cvc)
            xfp = cktap.hash160(s.card.xpub(cvc, master=True).key.sec())[:4].hex()
            try:
                name = save_backup(data, xfp)
            except Exception as e:  # noqa: BLE001 - still show the QR
                name = f"NOT SAVED: {str(e)[:30]}"
            return data, xfp, name

        def done(app, r):
            data, xfp, name = r
            where = (["Saved on the microSD, in", "InsertCoin-exports."] if not
                     name.startswith("NOT SAVED") else ["Not saved on the microSD:", "keep this QR."])
            app.push(AnimatedQRScreen("CARD BACKUP", [data.hex()], where + [
                "", "It opens only with the", "backup key on the card's", "back: keep a copy of",
                "that key apart from it.", "CHECK BACKUP tests it."]))
        app.job("BACKING UP...", work, done, lambda app, e: _card_error(app, e))
    _ask_cvc(app, "BACK UP CARD", with_code)


def check_backup(app, s: Session):
    """Open the newest saved backup of this card on the signer's screen,
    with the key from the card's back: is it really this card's key?"""
    def with_code(app, cvc):
        def work():
            from core.cardwallet import latest_backup
            s.ensure()
            xfp = cktap.hash160(s.card.xpub(cvc, master=True).key.sec())[:4].hex()
            return xfp, latest_backup(xfp)

        def got(app, r):
            xfp, data = r
            if data is None:
                app.push(MessageScreen("NO BACKUP HERE", [
                    "No backup of this card on", "this microSD. BACK UP CARD",
                    "makes one (a backup made in", "another app stays there)."]))
                return
            app.prompt("check_card_backup_prompt", lambda app, res: None,
                       data=data.hex(), xfp=xfp)
        app.job("ASKING THE CARD...", work, got, lambda app, e: _card_error(app, e))
    _ask_cvc(app, "CHECK BACKUP", with_code)


def change_code(app, s: Session):
    def with_old(app, old):
        def with_new(app, new):
            def again(app, repeat):
                if repeat != new:
                    app.push(MessageScreen("DIDN'T MATCH", ["The two new codes differ.",
                                                            "Nothing changed."], border="red"))
                    return

                def go(app):
                    def work():
                        s.ensure()
                        s.card.change_code(old, new)

                    def done(app, _):
                        app.push(MessageScreen("CODE CHANGED", [
                            f"The card's code is now {len(new)}", "digits long. Use it for",
                            "every tap from now on.", "", "Forgotten = the card is",
                            "useless: only its backup", "brings the key back."]))
                    app.job("CHANGING...", work, done, lambda app, e: _card_error(app, e))
                app.push(ConfirmScreen("CHANGE CODE?", [
                    "The printed code stops", "working. There is NO way", "back if you forget the",
                    "new one: only the card's", "backup then."], go, danger=True, yes="CHANGE"))
            _ask_cvc(app, "NEW CODE", again, prompt="The new code, again:")
        _ask_cvc(app, "NEW CODE", with_new, prompt="New code (6-32 digits):")
    _ask_cvc(app, "CHANGE CODE", with_old, prompt="Current code:")


def use_as_wallet(app, s: Session):
    """The card as a wallet of its own: this device watches, the card signs.
    The same addresses Nunchuk shows for this card."""
    def with_code(app, cvc):
        def work():
            from core.cardwallet import make_entry
            s.ensure()
            return make_entry(s.card.single_key(cvc, app.settings.network), app.settings.network)

        def done(app, e):
            have = {x["id"]: x for x in app.settings.card_wallets}
            if e["id"] not in have:
                app.settings.card_wallets.append(e)
                app.settings.save()
            app.switch_wallet(have.get(e["id"], e))
            app.push(MessageScreen("CARD WALLET", [
                f"Open: TAPSIGNER  FP {e['xfp']}.", "Receive as usual; to send,",
                "tap the card when asked.", "", "WALLETS switches back to", "your seed's wallets."]))
        app.job("ASKING THE CARD...", work, done, lambda app, e: _card_error(app, e))
    _ask_cvc(app, "TAPSIGNER", with_code)


def card_sign(app, built, then):
    """Send from a card wallet: show what the transaction does (this app's
    own reading of it), then the card signs on a tap. then(app, psbt, summary)."""
    from core.cardwallet import CardWalletError, describe
    from .secure_flows import ConfirmSendScreen
    if built.get("silent"):
        app.push(MessageScreen("NOT WITH A CARD", ["Silent payments need the", "keys on this device:",
                                                    "a card can't send to them."]))
        return
    try:
        summary = describe(app.wallet, built["psbt"])
    except CardWalletError as e:
        app.push(MessageScreen("CAN'T SIGN", [str(e)], border="red"))
        return
    entry = app.card_wallet

    def yes(app):
        app.pop()

        def on_card(app, s):
            def with_code(app, cvc):
                def work():
                    s.ensure()
                    signed, _n = cktap.sign_psbt(s.card, cvc, built["psbt"], app.settings.network,
                                                 single=True)
                    return signed

                def done(app, signed):
                    s.close()
                    then(app, signed, summary)

                def failed(app, e):
                    s.close()
                    _card_error(app, e)
                app.job("CARD SIGNING...", work, done, failed)
            _ask_cvc(app, "SIGN WITH CARD", with_code)
        tap_card(app, want="tapsigner", then=on_card)
    title = "MOVE TO SELF" if not any(o["kind"] == "send" for o in summary["outputs"]) \
        else "CARD WALLET"
    app.push(ConfirmSendScreen(None, summary, on_yes=yes, title=title,
                               question=f"Tap card {entry['xfp']}?"))


def get_key(app, s: Session, then):
    """CVC, then the card's BIP48 multisig key: then(app, "[xfp/48h/...]xpub")."""
    def with_code(app, cvc):
        def work():
            s.ensure()
            return s.card.cosigner_key(cvc, app.settings.network)
        app.job("ASKING THE CARD...", work, then,
                lambda app, e: _card_error(app, e))
    _ask_cvc(app, "TAPSIGNER", with_code)


def show_key(app, s: Session):
    def got(app, key):
        app.push(AnimatedQRScreen("TAPSIGNER KEY", [key], [
            "Its multisig key (BIP48).", f"Fingerprint {key[1:9]}", "",
            "Scan into the wallet", "you're setting up."]))
    get_key(app, s, got)


def sign_pending(app, s: Session):
    from .multisig_flow import finish_pending
    pending = app.wallet.state.get("pending_psbt")

    def with_code(app, cvc):
        def work():
            s.ensure()
            return cktap.sign_psbt(s.card, cvc, pending, app.settings.network)

        def done(app, r):
            psbt, n = r
            app.pop() if isinstance(app.top, MenuScreen) else None
            finish_pending(app, base64.b64decode(psbt))
        app.job("CARD SIGNING...", work, done, lambda app, e: _card_error(app, e))
    _ask_cvc(app, "SIGN WITH CARD", with_code)


# ============================================================== hardware
def nfc_info(app):
    st = app.hw.get("nfc", {})
    sub = st.get("subghz", {})
    if st.get("state") == "ready" and st.get("reader") == "unit":
        title = "UNIT NFC"
        lines = ["Unit NFC (U216) on I2C.", f"{st.get('kind', 'reader')}, {st.get('bus', '')}",
                 "", "Ready. Its field is on only", "while a TAP screen is up.",
                 "", "No sub-GHz radio on it."]
    elif st.get("state") == "ready":
        title = "NFC CAP"
        lines = ["Cap CC1101 & NFC on SPI.", f"{st.get('kind', 'reader')}",
                 "", "Ready. Its field is on only", "while a TAP screen is up.", "",
                 "Its sub-GHz radio (CC1101): " + {"asleep": "asleep, never used",
                                                   "absent": "not found"}.get(sub.get("state"),
                                                                              "state unknown")]
    else:
        title = "NFC"
        lines = ["No NFC reader found.", "", "Fit either one:",
                 "Cap CC1101 & NFC (EXT header)", "Unit NFC (U216): its own",
                 "I2C bus, see the README.", ""] + list(st.get("errors") or [st.get("error") or ""])
    app.push(MessageScreen(title, lines))
