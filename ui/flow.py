"""
The wallet's screens and how they connect: setup, unlock, home, receive,
send, history, coins, modes, Wi-Fi and settings.

Anything that needs your PIN, your seed words or your YES to a payment is
asked for by the signer on its own screen (app.prompt -> core/trusted.py,
ui/secure_flows.py). These screens only start those prompts and use what
comes back.
"""
from __future__ import annotations

import base64
import math
import os
import time

from core import seed as seedlib
from core.config import NETWORKS
from core.qr import bbqr_encode

from . import theme as t
from .input import Kind
from .theme import BIG, BODY, H, PAL, TINY, W
from .hardware_flow import hardware_menu
from .multisig_flow import finish_pending, wallets_menu
from .secure_flows import ConfirmSendScreen  # noqa: F401 - drawn by the signer; tests import it here
from .split_flow import split_backup
from .update_flow import update_screen
from .qrscreens import AnimatedQRScreen, ScanScreen
from .widgets import (ConfirmScreen, MenuScreen, MessageScreen, Screen, TextInputScreen,
                      fmt_btc, fmt_sats, groups)

from core.version import COMMIT, VERSION  # noqa: E402
from core.edition import SAVINGS_ONLY, store  # noqa: E402


# ============================================================== setup
def welcome(app):
    def cycle_net(app, step=1):
        names = list(NETWORKS)
        if os.environ.get("CZ_SIM") and not os.environ.get("CZ_SIM_ALLOW_MAINNET"):
            names.remove("bitcoin")          # the simulator is a PC: test coins only
        cur = names.index(app.settings.network) if app.settings.network in names else -step
        app.settings.network = names[(cur + step) % len(names)]
        app.settings.save()

    def items():
        net = app.settings.network.upper()
        return [
            ("CREATE NEW WALLET", spending_notice(create_flow)),
            ("RESTORE FROM WORDS", spending_notice(restore_flow)),
            ("NETWORK", None, net, "gold" if net == "BITCOIN" else "cyan", cycle_net),
        ] + ([("EXIT TO MENU", exit_to_menu, "", "grey")] if APP_MODE else [])
    info = (["SPENDING WALLET: small amounts.", "Savings go on the wallet image."]
            if APP_MODE else ["Your keys. Your coins.", "Pick an option to begin."])
    return MenuScreen("WELCOME", items, info=info, back=False)


SPENDING_LINES = [
    "This is the Spending Edition, run from M5Stack's launcher.",
    "Other apps on this device could reach it while it's open.",
    "Keep only spending money here. For savings, use the Savings Edition (the wallet image).",
]
STORE_LINES = ["(SETUP › SAVINGS EDITION has the link.)"]


def spending_notice(then):
    """App mode: say plainly what this edition is for before a seed goes in."""
    if not APP_MODE:
        return then
    lines = SPENDING_LINES + (STORE_LINES if store() else [])
    return lambda app: app.push(MessageScreen("SPENDING WALLET", lines,
                                              then=then, border="orange"))


APP_MODE = os.environ.get("CZ_APP_MODE") == "1"    # started from M5Stack's launcher


def exit_to_menu(app):
    """App mode: lock, then hand the screen back to M5Stack's launcher."""
    app.push(ConfirmScreen("EXIT?", ["Lock the wallet and go back", "to the CardputerZero menu?",
                                     "The seed leaves memory and", "Wi-Fi is put back as it was."],
                           lambda app: app.request_exit()))


def use_temporary(app, info):
    """TEMPORARY SEED (or BACK TO MAIN SEED): the signer switched; open what it
    now holds. Only public keys arrive here."""
    app.open_wallet(info)
    temp = info.get("temporary")
    if temp:
        app.push(MessageScreen("TEMPORARY SEED", [f"Using {temp['label'][:16]}",
                                                  f"Fingerprint {info['fingerprint']}", "",
                                                  "LOCK goes back to your main", "seed (or SETUP › TOOLS)."]))
    else:
        app.push(MessageScreen("MAIN SEED", ["Back on your main seed.",
                                             f"Fingerprint {info['fingerprint']}"]))


def _ready(app, info):
    app.open_wallet(info)
    app.push(MessageScreen("READY!", ["Your wallet is set up.", "",
                                      f"Fingerprint {info['fingerprint']}",
                                      "Starting in VAULT mode."], big="LEVEL UP",
                           then=_offer_backup))


def _offer_backup(app):
    """After a restore: if the card has a backup for this seed, offer it."""
    from core import backup
    try:
        files = backup.find(app.signer.backup_tag())
    except Exception:  # noqa: BLE001
        return
    if files:
        app.push(ConfirmScreen("BACKUP FOUND", [
            "This card has a backup for", "this seed (accounts, multisig,",
            "labels, settings).", "Restore it now?"],
            lambda app: restore_card_backup(app, files[0]), yes="RESTORE"))


def card_backup_menu(app):
    from core import backup

    def save(app):
        def work():
            data = backup.collect(app)
            r = app.signer.make_backup(app_data=data)
            return backup.write(backup.unb64(r["blob"]), r["tag"])

        def saved(app, name):
            app.push(MessageScreen("BACKUP SAVED", [
                "Saved " + _stamp(name), "",
                "On this card, and copied to", "czwallet-backup/ on its PC-",
                "readable side. Only your seed", "can open it."]))
        app.job("SAVING BACKUP...", work, saved)

    def restore(app):
        files = backup.find(app.signer.backup_tag())
        if not files:
            others = len(backup.find())
            app.push(MessageScreen("NO BACKUP", [
                "No backup for this seed", "on the card or USB stick." +
                (f" ({others} other)" if others else "")]))
            return
        app.push(MenuScreen("RESTORE FROM", [
            (_stamp(os.path.basename(p)),
             (lambda p: lambda app: restore_card_backup(app, p))(p))
            for p in files[:6]], info=["Newest first."]))

    def verify(app):
        found = backup.copies(app.signer.backup_tag())[:12]
        if not found:
            app.push(MessageScreen("NO BACKUP", ["No backup for this seed", "on the device, card or",
                                                 "USB stick yet. SAVE BACKUP", "makes one."]))
            return
        files = []
        for where, p in found:
            try:
                files.append([f"{where} {_stamp(os.path.basename(p))[5:]}",
                              backup.b64(backup.read(p))])
            except (OSError, backup.BackupError):
                files.append([f"{where} {_stamp(os.path.basename(p))[5:]}", ""])
        app.prompt("verify_backup_prompt", lambda app, r: None, files=files)

    app.push(MenuScreen("CARD BACKUP", [
        ("SAVE BACKUP", save), ("VERIFY BACKUP", verify), ("RESTORE BACKUP", restore)],
        info=["Accounts, multisig wallets,", "rules, labels and settings.",
              "Not the seed: keep your words."]))


def _stamp(name: str) -> str:
    """'czw-<tag>-20261113-131731.bak' -> '2026-11-13 13:17'."""
    d, t = name[-19:-11], name[-10:-4]
    return f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}"


def restore_card_backup(app, path):
    from core import backup
    try:
        blob = backup.b64(backup.read(path))
    except (OSError, backup.BackupError) as e:
        app.push(MessageScreen("CAN'T READ", [str(e)[:60]], border="red"))
        return

    def done(app, r):
        backup.apply(app, r["app"])
        app.home()
        res = r["result"]
        n_a, n_r = len(app.settings.accounts), len(res["rules"])
        app.push(MessageScreen("RESTORED", [
            f"{n_a} extra account{'s' if n_a != 1 else ''}",
            f"{res['multisig']} multisig/inheritance wallet{'s' if res['multisig'] != 1 else ''}",
            f"{n_r} vault-only rule{'s' if n_r != 1 else ''}",
            "Labels and settings",
            *([f"({res['skipped']} wallet(s) skipped)"] if res["skipped"] else []),
            "", "Set your spend cap again", "if you used one."], big="LOADED"))
    app.prompt("restore_backup_prompt", done, blob=blob)


def create_flow(app):
    """New words are made, shown and checked on the signer's screen. First
    a few camera frames are hashed for extra randomness (czscan does the
    camera; the signer mixes it in with its own sources)."""
    app.job("GATHERING RANDOMNESS...", app.camera_noise,
            lambda app, noise: app.prompt("create_prompt", _ready,
                                          network=app.settings.network, camera=noise.hex()))


def restore_flow(app):
    def words(n):
        return lambda app: app.prompt("restore_prompt", _ready, network=app.settings.network,
                                      words=n)

    def scan(app):
        def got(app, res):
            try:
                m = seedlib.seedqr_decode(res.text)
            except ValueError as e:
                app.push(MessageScreen("NOT A SEEDQR", [str(e)], border="red"))
                return
            app.pop()                         # the RESTORE menu
            app.prompt("import_prompt", _ready, network=app.settings.network, mnemonic=m)
        app.push(ScanScreen("SCAN SEEDQR", got, accept=("seedqr",), hint="POINT AT A SEEDQR"))

    def import_xprv(app):
        def scan_key(app):
            def got(app, res):
                text = res.text.strip()
                if not seedlib.is_xprv(text):
                    app.push(MessageScreen("NOT AN XPRV", ["That QR isn't an extended", "private key."],
                                           border="red"))
                    return
                app.pop()                         # the IMPORT XPRV menu
                app.pop()                         # the RESTORE menu
                app.prompt("import_prompt", _ready, network=app.settings.network, mnemonic=text)
            app.push(ScanScreen("SCAN XPRV", got, accept=("text",), hint="POINT AT THE KEY'S QR"))

        def type_key(app):
            app.pop()
            app.pop()
            app.prompt("xprv_prompt", _ready, network=app.settings.network)

        app.push(MenuScreen("IMPORT XPRV", [("TYPE IT", type_key), ("SCAN IT", scan_key)],
                            info=["A master private key (xprv,", "tprv on test networks)",
                                  "instead of seed words."]))

    app.push(MenuScreen("RESTORE", [
        ("12 WORDS", words(12)), ("18 WORDS", words(18)), ("24 WORDS", words(24)),
        ("SCAN SEEDQR", scan),
        ("IMPORT XPRV", import_xprv, "ADVANCED", "grey"),
        ("SPLIT SHARES", lambda app: app.prompt("shares_prompt", _ready,
                                                network=app.settings.network)),
        ("SEED XOR", lambda app: app.prompt("seed_xor_prompt", _ready,
                                            network=app.settings.network), "COLDCARD", "grey")],
        info=["Type 4 letters of each", "word, then SPACE."]))


# ============================================================== unlock
class LockedScreen(Screen):
    """Shown while the signer is locked (or the screen is): OK asks the
    signer for your PIN on its own screen."""
    title = "LOCKED"

    def __init__(self):
        self.prompt = "OK TO UNLOCK"
        self.error = ""

    def handle(self, ev, app):
        if ev.kind is Kind.SELECT and not app.prompting:
            unlock(app)
        elif ev.kind is Kind.HOME and APP_MODE and not app.prompting:
            exit_to_menu(app)

    def render(self, app, frame):
        img, d = t.new_canvas()
        t.lock_sky(img, d)
        app.status_bar(img, d, self)
        t.window(d, (40, 22, W - 41, 128), "LOCKED")
        t.sprite(img, t.LOCK, (W // 2 - 8, 40), {"k": PAL["purple_dk"], "w": PAL["white"],
                                                  "y": PAL["purple"]}, scale=2)
        t.text(d, (W // 2, 66), self.prompt, BODY, "white", align="center")
        t.text(d, (W // 2, 84), "The PIN is typed on the", TINY, "grey", align="center")
        t.text(d, (W // 2, 96), "signer's screen: gold shield", TINY, "grey", align="center")
        t.text(d, (W // 2, 108), "top left, your security words.", TINY, "grey", align="center")
        if APP_MODE:
            t.text(d, (W // 2, 152), "HOME: BACK TO THE MENU", TINY, "grey", align="center")
        if self.error:
            t.text(d, (W // 2, 140), self.error[:40], TINY, "red", align="center")
        return img


def locked_screen(app, soft: bool = False):
    scr = LockedScreen()
    if soft and app.signer.status().get("unlocked"):
        from .hardware_flow import attach_finger
        attach_finger(scr, app)
    return scr


def unlock(app):
    app.prompt("unlock_prompt", lambda app, info: app.open_wallet(info))


# ================================================================ home
class HomeScreen(Screen):
    @property
    def animated(self):
        # Cap extra redraws on the small panel.
        if t.SCENE != "REMASTERED":
            return False
        return time.monotonic() - getattr(self, "_last_frame", 0) >= 0.1

    ITEMS = ["SEND", "RECEIVE", "COINS", "HISTORY", "MODE", "SETUP"]

    def __init__(self):
        self.sel = 0

    def handle(self, ev, app):
        if ev.kind is Kind.NAV:
            step = {"LEFT": -1, "RIGHT": 1, "UP": -3, "DOWN": 3}.get(ev.value, 0)
            self.sel = (self.sel + step) % 6
        elif ev.kind is Kind.SELECT:
            self.open(app, self.ITEMS[self.sel])
        elif ev.kind is Kind.HOTKEY:
            if ev.value == "L":
                app.lock()
                return
            if ev.value == "Q":
                scan_anything(app)
                return
            if ev.value == "W":
                wallets_menu(app)
                return
            if ev.value == "T":
                if store():
                    from .savings_flow import savings_only
                    savings_only(app, "TAP")
                    return
                from .nfc_flow import tap_card
                tap_card(app)
                return
            for i, item in enumerate(self.ITEMS):
                if item.startswith(ev.value):
                    self.sel = i
                    self.open(app, item)
                    break

    def open(self, app, item):
        {"SEND": send_flow, "RECEIVE": lambda a: a.push(ReceiveScreen()),
         "COINS": coins_screen, "HISTORY": history_screen,
         "MODE": mode_screen, "SETUP": settings_screen}[item](app)

    def render(self, app, frame):
        img, d = t.new_canvas()
        from . import scenes
        themed = t.SCENE in scenes.LOOKS
        classic_plus = t.SCENE == "REMASTERED"
        if classic_plus:
            from . import remastered
            self._last_frame = time.monotonic()
            remastered.backdrop(img, d, self._last_frame, home=True)
        elif themed:
            img.paste(scenes.scene(t.SCENE))
        else:
            t.sky(img, d)
        app.status_bar(img, d, self)
        b = app.balance or {"total": 0, "pending": 0}
        total = b["total"]
        if classic_plus:
            remastered.coin(img, d, self._last_frame)
        else:
            t.coin(img, (14, 22), scale=2)
        btc = fmt_btc(total)
        split = app.settings.amount_style == "split"
        if themed:
            # Leave room for the full balance, including the largest BTC values.
            amount_w = BIG.width(btc[:7]) + 2 + BODY.width(btc[7:]) if split else BIG.width(btc)
            if amount_w > 164:
                d.rectangle((54, 21, min(319, 58+amount_w), 42), scenes.LOOKS[t.SCENE][3])
            if BODY.width(fmt_sats(total) + " sats") > 160:
                d.rectangle((54, 43, 319, 54), scenes.LOOKS[t.SCENE][3])
        if themed and not split and BIG.width(btc) > W - 60:
            t.text(d, (56, 30), btc, BODY, "gold")
        elif split:      # SETUP > APPEARANCE
            t.text(d, (56, 24), btc[:7], BIG, "gold")
            t.text(d, (56 + BIG.width(btc[:7]) + 2, 32), btc[7:], BODY, "gold_dk")
        else:
            t.text(d, (56, 24), btc, BIG, "gold")
        t.text(d, (56, 44), f"{fmt_sats(total)} sats", BODY, "light")
        status = None
        if app.wallet and app.wallet.kind == "inherit":
            from .inherit_flow import home_lines
            (sub, col), status = home_lines(app)
        elif app.card_wallet:
            sub, col = f"{app.wallet_name.upper()[:14]}  CARD WALLET  FP {app.card_wallet['xfp']}", "gold"
        elif app.wallet_id and app.wallet.kind == "single":
            kind = "TAPROOT" if app.wallet.taproot else "SEGWIT"
            name = app.wallet_name.upper()[:14]
            if app.vault_only:
                sub = f"{name}  VAULT ONLY" + ("  (SENDS NEED VAULT MODE)" if app.online else "")
            else:
                sub = f"{name}  {kind}" if kind not in name else name
                sub = f"{sub}  FP {app.fingerprint}"
            col = "gold"
        elif app.wallet_id:
            sub, col = f"{app.wallet_name.upper()}  {app.wallet.k} OF {app.wallet.n} MULTISIG", "gold"
        elif (app.public or {}).get("temporary"):
            sub, col = f"TEMP SEED {app.public['temporary']['label'][:12]}  FP {app.fingerprint}", "orange"
        elif b.get("pending"):
            sub, col = f"{fmt_sats(b['pending'], True)} PENDING", "cyan"
        else:
            sub, col = f"{app.settings.network.upper()}  FP {app.fingerprint}", "grey"
        if themed and TINY.width(sub) > 150:
            d.rectangle((54, 56, min(319, 59+TINY.width(sub)), 68), scenes.LOOKS[t.SCENE][3])
        t.text(d, (56, 58), sub, TINY, col)
        if classic_plus:
            remastered.controls(d, self.ITEMS, self.sel, self._last_frame)
        elif themed:
            scenes.controls(d, t.SCENE, self.ITEMS, self.sel, t)
        else:
            t.menu(img, d, (6, 76, W - 7, 122), self.ITEMS, self.sel, cols=3, frame=frame)
        if classic_plus:
            # Dim the reflections behind the small status and shortcut text.
            img.paste("#090d30", (0, 132, 320, 170), remastered.footer_shade())
        t.text(d, (W // 2, 133 if classic_plus else 132), app.net_line(), TINY,
               "cyan" if classic_plus else "grey", align="center")
        if app.wallet and app.wallet.state.get("pending_psbt"):
            t.text(d, (W // 2, 144), "TX NEEDS COSIGNER: Q TO SCAN IT BACK",
                   TINY, "gold", align="center")
        elif app.outbox_count():
            t.text(d, (W // 2, 144), f"{app.outbox_count()} SIGNED TX WAITING TO BROADCAST",
                   TINY, "gold", align="center")
        elif status:
            t.text(d, (W // 2, 144), status[0], TINY, status[1], align="center")
        t.text(d, (W // 2, 157), "Q SCAN  W WALLETS  L LOCK" if store()
               else "Q SCAN  T TAP  W WALLETS  L LOCK", TINY, "light" if themed else "dim", align="center")
        return img


# ============================================================= receive
class ReceiveScreen(Screen):
    def __init__(self):
        self.index, self.addr = None, ""

    def on_show(self, app):
        if not self.addr:
            self.index, self.addr = app.wallet.receive_address()
            self._watch(app)

    def _watch(self, app):
        if t.SCENE == "REMASTERED":
            self._sync = app.wallet.last_sync
            self._seen = {coin.outpoint for coin in app.wallet.coins()}

    def poll(self, app):
        # Never announce a balance change from another address or an old QR.
        if t.SCENE != "REMASTERED" or not app.wallet or not self.addr:
            return False
        if not hasattr(self, "_seen"):
            self._watch(app)
        if self._sync == app.wallet.last_sync or app.syncing or app.net_error:
            return False
        self._sync = app.wallet.last_sync
        incoming = [coin for coin in app.wallet.coins()
                    if coin.address == self.addr and coin.outpoint not in self._seen and coin.sats > 0]
        if not incoming:
            return False
        from .remastered import PaymentScreen
        self._seen.update(coin.outpoint for coin in incoming)
        status = "CONFIRMED" if all(coin.confirmed for coin in incoming) else "PENDING"
        app.push(PaymentScreen(sum(coin.sats for coin in incoming), status))
        return True

    def handle(self, ev, app):
        if ev.kind is Kind.HOTKEY and ev.value == "N":
            try:
                self.index, self.addr = app.wallet.new_receive_address()
                self._watch(app)
            except Exception as e:
                app.push(MessageScreen("HOLD ON", [str(e)]))
        elif ev.kind is Kind.HOTKEY and ev.value == "L":
            def ok(app, text):
                app.wallet.set_label("addr", self.addr, text)
                app.pop()
                return None
            app.push(TextInputScreen("LABEL", "Who is paying you?", ok, max_len=60,
                                     initial=app.wallet.label("addr", self.addr), empty_ok=True))
        elif ev.kind is Kind.HOTKEY and ev.value == "V":
            verify_address(app, self.index, self.addr)
        elif ev.kind is Kind.HOTKEY and ev.value == "M":
            sign_message_flow(app, self.index)
        else:
            super().handle(ev, app)

    def render(self, app, frame):
        img, d = t.new_canvas()
        t.sky(img, d, hills=False)
        app.status_bar(img, d, self)
        size = t.qr(img, self.addr.upper(), (8, 18), module=3, border=3)
        t.window(d, (size + 16, 22, W - 5, H - 8), f"ADDR #{self.index}")
        x = size + 28
        gs = groups(self.addr)
        per = 3 if len(gs) <= 15 else 4             # Taproot/multisig: 62+ chars
        step = 40 if per == 3 else 36
        for n, g in enumerate(gs):
            line, col = divmod(n, per)
            t.text(d, (x + col * step, 38 + line * 14), g, BODY,
                   "gold" if n % 2 == 0 else "light")
        label = app.wallet.label("addr", self.addr)
        if label:
            t.text(d, (x, 98), label[:22], BODY, "cyan")
        t.text(d, (x, 112), "Match first + last groups", TINY, "grey")
        t.text(d, (x, 126), "N NEW   L LABEL", TINY, "light")
        t.text(d, (x, 138), "V VERIFY  M SIGN MSG", TINY, "light")
        return img


def verify_address(app, index, shown, change=False):
    """The signer derives the address itself and shows it on its screen;
    this app only learns whether they matched."""
    if app.card_wallet:
        app.push(MessageScreen("CARD WALLET", [
            "Its addresses come from the", "card's key, not your seed,", "so the signer can't check",
            "them. Nunchuk or Sparrow with", "the same card show the same."]))
        return
    def done(app, addr):
        if addr != shown:
            app.push(MessageScreen("MISMATCH!", [
                "The signer derived a different", "address than this screen shows.",
                "Don't use it. Something on this", "device may be tampered with."],
                border="red"))
    app.prompt("address_prompt", done, wallet_id=app.wallet_id, index=index, change=change)


def _formats(app):
    """Message formats this account's addresses can sign with."""
    if app.wallet.taproot:
        return [("BIP322", "bip322", "TAPROOT", "grey")]
    return [("STANDARD", "electrum", "ELECTRUM, SPARROW", "grey"),
            ("BIP137", "bip137", "TREZOR", "grey"),
            ("BIP322", "bip322", "NEWEST", "grey")]


def sign_message_flow(app, index):
    """Sign a text message with this address's key (single-sig wallets)."""
    from core import message as msg
    if app.card_wallet:
        app.push(MessageScreen("NOT WITH A CARD", ["Message signing isn't", "available for a card",
                                                    "wallet yet."]))
        return
    if app.wallet.kind != "single":
        app.push(MessageScreen("SINGLE-SIG ONLY", ["Message signing works with",
                                                   "your single-sig wallet's",
                                                   "addresses."]))
        return

    def typed(app, text):
        try:
            msg.check_text(text)
        except msg.MessageError as e:
            return str(e)[:40]
        app.pop()

        def fmt(f):
            def go(app):
                app.pop()
                app.prompt("message_prompt", signed, index=index, message=text, fmt=f,
                           account=app.wallet_id)
            return go
        opts = _formats(app)
        if len(opts) == 1:                            # Taproot: BIP322 only
            app.prompt("message_prompt", signed, index=index, message=text, fmt=opts[0][1],
                       account=app.wallet_id)
            return None
        app.push(MenuScreen("FORMAT", [(lbl, fmt(f), r, c) for lbl, f, r, c in opts],
                            info=["If unsure, use STANDARD."]))
        return None

    def signed(app, r):
        block = msg.armored(r["address"], r["message"], r["signature"])
        note = ["Scan with the app", "that asked for it.", "TAB: other view"]
        app.push(AnimatedQRScreen("SIGNATURE", [r["signature"]], note, views=[
            ("SIGNATURE", "SIGNATURE", [r["signature"]], note),
            ("FULL", "SIGNED MSG", [block], ["Message, address and", "signature together."]),
        ]))

    app.push(TextInputScreen("SIGN MESSAGE", "Message to sign:", typed, max_len=msg.MAX_LEN,
                             tab=("SCAN", lambda app, scr: _scan_into(app, scr))))


def _scan_into(app, scr):
    """TAB on the message field: fill it from a QR instead of typing."""
    def got(app, res):
        text = "".join(ch for ch in res.text if ch >= " " or ch == "\n")[:scr.buf.max_len]
        scr.buf.text, scr.buf.pos = text, len(text)
    app.push(ScanScreen("SCAN MESSAGE", got, accept=("text", "address"),
                        hint="POINT AT THE MESSAGE QR"))


# ================================================================ send
def parse_amount(text: str, unit: str) -> int | None:
    """Exact: '0.0001' BTC -> 10000 sats. None if it isn't a valid amount."""
    from decimal import Decimal, InvalidOperation
    text = text.strip()
    if unit == "SATS":
        return int(text) if text.isdigit() else None
    if not text or text.count(".") > 1 or not text.replace(".", "").isdigit():
        return None
    if "." in text and len(text.split(".", 1)[1]) > 8:
        return None
    try:
        return int(Decimal(text) * 100_000_000)
    except InvalidOperation:
        return None


def send_flow(app, coins=None, prefill=None):
    """prefill: a Scanned address (from the camera) to skip typing."""
    avail = sum(c.sats for c in app.wallet.coins() if not coins or c.outpoint in coins) \
        if app.wallet else 0
    pj = {"url": getattr(prefill, "payjoin", "") if prefill else ""}   # BIP-78, from a QR

    def got_addr(app, text):
        try:
            addr = app.wallet.validate_address(text)
        except Exception as e:
            return str(e)[:40]
        app.pop()
        ask_amount(app, addr)
        return None

    def scan(app, scr):
        def got(app, res):
            try:
                addr = app.wallet.validate_address(res.address)
            except Exception as e:
                scr.error = str(e)[:40]
                return
            app.pop()                    # the typing screen
            pj["url"] = res.payjoin
            ask_amount(app, addr, res.sats, res.label)
        app.push(ScanScreen("SCAN ADDRESS", got, accept=("address",),
                            hint="POINT AT AN ADDRESS QR"))

    def ask_amount(app, addr, initial=None, label=""):
        units = ["SATS", "BTC", "MAX"]
        state = {"u": 0}

        def info(text):
            u = units[state["u"]]
            if u == "MAX":
                return f"Send everything ({fmt_sats(avail)} sats) minus fee"
            return f"In {u}. Available {fmt_sats(avail)} sats"

        def cycle(app, scr):
            state["u"] = (state["u"] + 1) % 3
            scr.prompt = f"Amount ({units[state['u']]}):"
            scr.empty_ok = units[state["u"]] == "MAX"

        def submit(app, text):
            u = units[state["u"]]
            if u == "MAX":
                sats = None
            else:
                sats = parse_amount(text, u)
                if sats is None:
                    return "Not a number" if u == "SATS" or "." not in text or \
                        len(text.split(".", 1)[1]) <= 8 else "BTC has only 8 decimals"
                if sats <= 0:
                    return "Must be more than zero"
                if sats > avail:
                    return "More than you have"
            app.pop()
            pick_fee(app, addr, sats, label)
            return None

        app.push(TextInputScreen("AMOUNT", "Amount (SATS):", submit, allowed="0123456789.",
                                 max_len=16, info=info, tab=("UNITS", cycle),
                                 initial=str(initial) if initial else ""))

    def pick_fee(app, addr, sats, label=""):
        est = app.fees()

        def choose(rate):
            return lambda app: (app.pop(), build(app, addr, sats, rate, label))

        def custom(app):
            def ok(app, text):
                if not text.isdigit() or not 1 <= int(text) <= 500:
                    return "1 to 500 sat/vB"
                app.pop()
                app.pop()
                build(app, addr, sats, int(text), label)
                return None
            app.push(TextInputScreen("FEE RATE", "sat/vB:", ok, allowed="0123456789", max_len=3))

        items = [(f"{name.upper()}", choose(rate), f"{rate} sat/vB", "gold")
                 for name, rate in est.items()]
        items.append(("CUSTOM", custom, "", None))
        info = ["~10 min / ~30 min / ~1 hr"] if app.wallet.connected else \
            ["Offline: rates are guesses."]
        app.push(MenuScreen("FEE", items, info=info, selected=1))

    def build(app, addr, sats, rate, label="", fee_from_amount=False):
        def work():
            built = app.wallet.build(addr, sats, rate, coins, fee_from_amount=fee_from_amount)
            built["label"] = label
            if pj["url"] and app.wallet.kind == "single" and not built.get("silent") \
                    and not app.card_wallet:
                built["payjoin"] = pj["url"]
            return built

        def failed(app, err):
            # Enough for the amount but not amount + fee: offer to take the
            # fee out of the amount instead of giving up.
            if sats and not fee_from_amount and "not enough funds" in str(err) \
                    and sats <= _available(app, coins):
                app.push(ConfirmScreen("FEE FROM AMOUNT?", [
                    "Not enough left over for the fee.",
                    "Take the fee out of the amount?",
                    f"{fmt_sats(sats)} sats leave your wallet;",
                    "they get that minus the fee."],
                    lambda app: build(app, addr, sats, rate, label, True)))
            else:
                app.push(MessageScreen("OOPS", [str(err)[:120]], border="red"))

        app.job("BUILDING TX...", work, sign_and_send, failed)

    if prefill is not None:
        try:
            addr = app.wallet.validate_address(prefill.address)
        except Exception as e:
            app.push(MessageScreen("CAN'T SEND", [str(e)], border="red"))
            return
        ask_amount(app, addr, prefill.sats, prefill.label)
        return
    app.push(TextInputScreen("SEND TO", "Bitcoin address:", got_addr, max_len=130,
                             info=lambda s: f"{len(s)} chars" if s else "Type it, or TAB to scan a QR",
                             tab=("SCAN", scan)))


def _available(app, coins=None) -> int:
    try:
        utxos = app.wallet._utxos()
    except Exception:  # noqa: BLE001
        return 0
    if coins:
        utxos = [u for u in utxos if f"{u['txid']}:{u['vout']}" in coins]
    return sum(u["value"] for u in utxos)


def sign_and_send(app, built):
    """The signer shows what the transaction does and signs on YES; then
    this app finishes it and broadcasts (Online) or queues it (Vault)."""
    replaces = built.get("replaces")
    sent_sats = 0

    def signed_by_signer(app, r):
        app.job("SENDING..." if app.online else "SAVING...",
                lambda: work(r["psbt"], r["summary"]), done)

    def work(signed, summary):
        nonlocal sent_sats
        note = ""
        if built.get("payjoin") and app.online and app.wallet.connected:
            from core import payjoin
            signed, note = payjoin.run(app.wallet, app.settings, app.signer, built["payjoin"],
                                       signed, summary["fee_rate"])
            app.last_payjoin = note
        if app.wallet.multisig:
            have, need = app.wallet.signatures(signed)
            if have < need:                         # cosigners still to sign
                app.wallet.state["pending_psbt"] = signed
                app.wallet._save()
                return "partial", signed
        tx = app.wallet.finalize(signed)
        if built.get("label"):
            app.wallet.set_label("tx", tx.txid, built["label"])
            for o in summary["outputs"]:
                if o["kind"] == "send":
                    app.wallet.set_label("addr", o["address"], built["label"])
        if app.online and app.wallet.connected:
            result = app.wallet.broadcast(tx, replaces=replaces)
            if result == tx.txid and not replaces and not built.get("payjoin"):
                sent_sats = summary.get("spend", 0)
            return "sent", result
        app.save_outbox(tx, replaces=replaces)
        return "saved", str(tx.compute_txid())

    def done(app, r):
        note = getattr(app, "last_payjoin", "")
        app.last_payjoin = ""
        kind, txid = r
        app.home()
        app.refresh_balance()
        if kind == "partial":
            have, need = app.wallet.signatures(txid)
            if app.wallet.kind == "miniscript":
                app.push(AnimatedQRScreen("SIGNED HERE", psbt_frames(app, base64.b64decode(txid)),
                                          ["This device signed.", "Scan it into the wallet",
                                           "that made this miniscript", "(Liana, Sparrow...) to",
                                           "finish and send it."]))
                return
            app.push(AnimatedQRScreen("NEEDS SIGNATURES", psbt_frames(app, base64.b64decode(txid)),
                                      [f"Signed {have} of {need}.", "Scan this with a",
                                       "cosigner, then press", "Q here to scan its", "signature back."]))
        elif kind == "sent":
            pjline = []
            if note == "PAYJOIN":
                pjline = ["PayJoin: the receiver added", "a coin. More private.", ""]
            elif note:
                pjline = ["Sent without PayJoin:", note[:30], ""]
            app.push(MessageScreen("SENT!", pjline + ["Broadcast to the network.", "",
                                                      "TXID", txid[:32], txid[32:]], big="QUEST DONE"))
            if t.SCENE == "REMASTERED" and sent_sats > 0:
                from .remastered import PaymentScreen
                app.push(PaymentScreen(-sent_sats, "BROADCAST"))
        else:
            raw = open(os.path.join(app.outbox_dir, f"{txid}.hex")).read().strip()
            app.push(outbox_qr_screen(raw))

    if app.card_wallet:                             # the TAPSIGNER signs, not the signer
        from .nfc_flow import card_sign
        card_sign(app, built, lambda app, signed, summary: app.job(
            "SENDING..." if app.online else "SAVING...", lambda: work(signed, summary), done))
        return
    if built.get("payjoin") and app.online:
        app.prompt("sign_prompt", signed_by_signer, on_cancel=lambda app: app.home(),
                   psbt=built["psbt"], payjoin=True)
    else:
        app.prompt("sign_prompt", signed_by_signer, on_cancel=lambda app: app.home(),
                   psbt=built["psbt"])


# A small signed transaction fits one BBQr frame, which is easier to scan
# than an animation; bigger ones go out as animated BBQr parts.
SINGLE_QR_CHARS = 560


def outbox_qr_screen(raw_hex: str):
    """After signing in Vault mode: the tx waits in the outbox, and its QR
    lets another wallet broadcast it now. OK closes; nothing is lost."""
    raw = bytes.fromhex(raw_hex)
    frames = bbqr_encode(raw, "T", max_chars=SINGLE_QR_CHARS)
    if len(frames) > 1:
        frames = bbqr_encode(raw, "T")
    return AnimatedQRScreen("SAVED TO OUTBOX", frames,
                            ["Sends itself when you go Online.", "",
                             "Or scan this QR with another wallet to send it now."])


# ======================================================= history, coins
def history_screen(app, selected=0):
    txs = app.wallet.history()
    items = []
    for tx in txs:
        label = app.wallet.tx_label(tx.txid)
        status = "PENDING" if not tx.confirmed else (
            t.ago_short(time.time() - tx.timestamp) if tx.timestamp else "OK")
        items.append((fmt_sats(tx.delta, True), lambda app, tx=tx: tx_detail(app, tx),
                      label or status,          # the list fits it to the row
                      "cyan" if not tx.confirmed else ("light" if label else "grey")))
    if items:
        if store():
            from .savings_flow import savings_action
            items.append(("SAVE ALL TO CARD", savings_action("EXPORT HISTORY"), "SAVINGS", "gold"))
        else:
            items.append(("SAVE ALL TO CARD", export_history, "CSV", "grey"))
    scr = MenuScreen("HISTORY", items, selected=min(selected, max(0, len(items) - 1)))
    if not items:
        scr.info = ["No transactions yet."]
    app.push(scr)


def tx_detail(app, tx):
    w = app.wallet
    tip = w.tip_height
    conf = (f"{tip - tx.height + 1} CONF" if tip else "CONFIRMED") if tx.confirmed else "PENDING"
    # How long ago is right anywhere; the exact time is in UTC, said so,
    # since no time zone is set (see ui/theme.status_bar)
    ago = t.ago(time.time() - tx.timestamp) if tx.timestamp else "PENDING"
    exact = (time.strftime("%Y-%m-%d %H:%M", time.gmtime(tx.timestamp)) + " (shown in UTC)"
             if tx.timestamp else "")
    label = w.tx_label(tx.txid)
    info = [f"{fmt_sats(tx.delta, True)} sats  {conf}",
            ago + (f"  FEE {fmt_sats(tx.fee)}" if tx.fee else ""),
            f'"{label}"' if label else "No label"]
    if exact:
        info.insert(2, exact)

    def reopen(app):
        app.pop()                 # this detail
        app.pop()                 # history (rebuilt with the new label)
        history_screen(app)

    def edit_label(app):
        def ok(app, text):
            w.set_label("tx", tx.txid, text)
            app.pop()
            reopen(app)
            return None
        app.push(TextInputScreen("LABEL", "Label for this transaction:", ok, max_len=60,
                                 initial=w.label("tx", tx.txid), empty_ok=True))

    items = [("LABEL", edit_label), ("SHOW TXID", lambda app: show_txid(app, tx.txid))]
    rbf = w.replaceable(tx.txid) if tx.delta < 0 else None
    if rbf:
        items.insert(0, ("CANCEL TX", lambda app: replace_flow(app, tx, rbf, cancel=True),
                         "", "red"))
        items.insert(0, ("BUMP FEE", lambda app: replace_flow(app, tx, rbf, cancel=False),
                         f"{rbf['fee_rate']:.1f}/vB", "gold"))
    app.push(MenuScreen("TRANSACTION", items, info=info))


def show_txid(app, txid: str):
    """The transaction as a QR: first a link that opens it on mempool.space
    (or your explorer) when a phone scans it, TAB for the bare TXID."""
    from core.history_export import tx_url
    url = tx_url(app.settings.network, txid, app.settings.explorer)
    words = [" ".join(groups(txid[i:i + 12])) for i in range(0, 64, 12)]
    host = app.settings.explorer.split("//")[-1].strip("/")[:20]
    views = []
    if url:
        views.append(("LINK", "TRACK IT", [url],
                      ["Scan with a phone", "to open it on", host, "", "TAB: just the TXID"]))
    views.append(("TXID", "TXID", [txid], words + ["", "TAB: the link" if url else ""]))
    app.push(AnimatedQRScreen(views[0][1], views[0][2], views[0][3], views=views))


def share_files(app):
    from .share_flow import share_menu
    share_menu(app)


def move_paper() -> bool:
    """Have the root helper move paper wallets the signer wrote into the
    device's paper folder, where PRINT and SHARE FILES read them. True when
    it worked (or there's nothing to do here: the simulator, no helper).
    A failed move loses nothing: the files stay in the signer's folder and
    the next call tries again."""
    if os.environ.get("CZ_SIM"):
        return True
    import subprocess
    helper = "/usr/local/sbin/cz-backup"
    if not os.path.exists(helper):
        return True
    try:
        r = subprocess.run(["sudo", "-n", helper, "paper"], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def paper_wallets(app):
    """TOOLS > PAPER WALLETS: MAKE NEW (Sir Signer makes them and writes the
    files; the root helper moves them to the device's paper folder, which
    only the SHARE FILES and PRINT services can read, not the card, not the
    app) and PRINT (to a printer on your Wi-Fi, ui/print_flow.py)."""
    def moved(app):
        ok = move_paper()
        return ("simdata/signer/paper" if os.environ.get("CZ_SIM") else "this device"), ok

    def done(app, result):
        made = (result or {}).get("made", [])
        where, ok = moved(app)
        if not made:
            return
        if not ok:
            app.push(MessageScreen("PAPER WALLETS", [
                f"{len(made)} made, but not yet moved", "to the paper folder, so PRINT",
                "and SHARE FILES can't see it.", "",
                "It's safe inside Sir Signer's", "folder; PRINT tries the move",
                "again. If this keeps happening,", "please report it."], border="red"))
            return
        lines = [f"{len(made)} paper wallet{'s' if len(made) > 1 else ''} saved to",
                 where + ":", ""]
        lines += [m["address"][:14] + "..." + m["address"][-6:] for m in made[:3]]
        if len(made) > 3:
            lines.append(f"and {len(made) - 3} more")
        lines += ["", "Download: SETUP > SHARE FILES,", "PAPER WALLETS: INCLUDE."]
        app.push(MessageScreen("PAPER WALLETS", lines))

    def make(app):
        app.prompt("paper_prompt", done, on_cancel=lambda app: moved(app))

    def print_one(app):
        from .print_flow import print_menu
        print_menu(app)

    app.push(MenuScreen("PAPER WALLETS", [
        ("MAKE NEW", make),
        ("VIEW ALL", view_paper_wallets),
        ("PRINT", print_one, "WI-FI", "grey"),
    ], info=["A fresh key, not your seed.", "Small amounts only."]))


def view_paper_wallets(app):
    """PAPER WALLETS > VIEW ALL: every paper wallet kept on this device, by
    deposit address; OK shows that address as a QR (to fund it or look it
    up). Only addresses: the app never reads the keys, which stay in the
    paper folder for PRINT and SHARE FILES."""
    from core import printing

    def files():
        move_paper()                    # any the last MAKE NEW couldn't move
        return printing.controller().call("files")

    def show(app, address):
        groups = [address[i:i + 4] for i in range(0, len(address), 4)]
        rows = [" ".join(groups[i:i + 3]) for i in range(0, len(groups), 3)]
        app.push(AnimatedQRScreen("PAPER WALLET", [address.upper() if address.startswith(
            ("bc1", "tb1", "bcrt1")) else address],
            rows + ["", "Deposit address. The", "key is in its file:", "PRINT or SHARE FILES."]))

    def got(app, names):
        if not names:
            app.push(MessageScreen("PAPER WALLETS", ["None on this device yet:",
                                                     "MAKE NEW first."]))
            return
        items = [(n[:12] + "..." + n[-6:], (lambda a: lambda app: show(app, a))(n))
                 for n in names]
        app.push(MenuScreen(f"{len(names)} PAPER WALLET" + ("S" if len(names) != 1 else ""),
                            items, info=["OK shows the deposit address", "as a QR."]))

    def failed(app, e):
        app.push(MessageScreen("PAPER WALLETS", [str(e)[:160]], border="red"))
    app.job("LOOKING...", files, got, failed)


def export_history(app):
    """Every transaction of this wallet to a CSV on the microSD card."""
    from core import history_export as hx
    txs = app.wallet.history(limit=1_000_000)
    if not txs:
        app.push(MessageScreen("NO HISTORY", ["No transactions to export yet."]))
        return
    tag = f"{app.fingerprint}-{app.wallet_name}"

    def work():
        text = hx.to_csv(txs, app.wallet.tx_label, app.settings.network, app.settings.explorer)
        return hx.save(text, tag)

    def saved(app, name):
        where = ("simdata/app/exports" if os.environ.get("CZ_SIM")
                 else "InsertCoin-exports on the card")
        stamp = name.rsplit("-", 2)
        when = f"{stamp[-2][:4]}-{stamp[-2][4:6]}-{stamp[-2][6:]} {stamp[-1][:2]}:{stamp[-1][2:4]}"
        app.push(MessageScreen("SAVED", [f"{len(txs)} transactions saved to", where,
                                         f"(file dated {when}).", "",
                                         "Each row has the TXID and a",
                                         "link to track it online."]))

    app.push(ConfirmScreen("EXPORT HISTORY?", [
        f"Save all {len(txs)} transactions",
        "(dates, amounts, TXIDs, labels)",
        "as a spreadsheet file (CSV).",
        "No keys, but anyone with the",
        "card can read your history."],
        lambda app: app.job("SAVING...", work, saved)))


def replace_flow(app, tx, rbf, cancel):
    """RBF: pay a higher fee, or redirect the payment back to this wallet."""
    current = rbf["fee_rate"]
    floor = math.floor(current) + 1
    est = app.fees()

    def go(rate):
        app.job("BUILDING...", lambda: app.wallet.bump(tx.txid, rate, cancel=cancel),
                sign_and_send)

    if cancel:
        rate = max(est["fast"], floor + 1)
        app.push(ConfirmScreen("CANCEL TX?", [
            "Replace it with one that pays",
            "everything back to this wallet,",
            f"at {rate} sat/vB. Only works if",
            "it hasn't confirmed yet."], lambda app: go(rate)))
        return

    def pick(rate):
        return lambda app: (app.pop(), go(rate))

    def custom(app):
        def ok(app, text):
            if not text.isdigit() or int(text) < floor:
                return f"At least {floor} sat/vB"
            app.pop()
            app.pop()
            go(int(text))
            return None
        app.push(TextInputScreen("NEW FEE", "sat/vB:", ok, allowed="0123456789", max_len=3))

    options = [("MINIMUM", floor), ("NORMAL", max(est["normal"], floor)),
               ("FAST", max(est["fast"], floor + 1))]
    items, seen = [], set()
    for name, rate in options:
        if rate not in seen:
            seen.add(rate)
            items.append((name, pick(rate), f"{rate} sat/vB", "gold"))
    items.append(("CUSTOM", custom))
    app.push(MenuScreen("BUMP FEE", items, info=[f"Now paying {current:.1f} sat/vB."]))


class CoinsScreen(MenuScreen):
    def __init__(self, app):
        self.coins = app.wallet.coins()
        self.chosen: set[str] = set()
        super().__init__("COINS", [], info=["OK picks · S sends · M merges"])
        self._rebuild()

    def _rebuild(self):
        self.items = []
        for c in self.coins:
            mark = "*" if c.outpoint in self.chosen else " "
            short = f"{c.address[:6]}..{c.address[-4:]}"
            tag = ("PENDING " if not c.confirmed else "CHANGE " if c.change else "") + short
            self.items.append((f"{mark}{fmt_sats(c.sats)}", self._toggle(c.outpoint), tag,
                               "cyan" if not c.confirmed else "grey"))
        total = sum(c.sats for c in self.coins if c.outpoint in self.chosen)
        self.title = f"COINS {fmt_sats(total)}" if self.chosen else "COINS"

    def _toggle(self, op):
        def go(app):
            self.chosen ^= {op}
            self._rebuild()
        return go

    def handle(self, ev, app):
        if ev.kind is Kind.HOTKEY and ev.value == "S" and self.chosen:
            send_flow(app, coins=sorted(self.chosen))
        elif ev.kind is Kind.HOTKEY and ev.value == "M":
            consolidate_flow(app, sorted(self.chosen))
        else:
            super().handle(ev, app)


def coins_screen(app):
    app.push(CoinsScreen(app))


def consolidate_flow(app, chosen: list[str]):
    """COINS > M: merge the picked coins (or all of them) into one coin at a
    fresh address of this wallet. Fewer, bigger coins make later payments
    cheaper; do it while fees are low."""
    coins = app.wallet.coins()
    if len(chosen) == 1:
        app.push(MessageScreen("MERGE", ["Pick two or more coins with OK,",
                                         "or none to merge them all."]))
        return
    if not chosen and len(coins) < 2:
        app.push(MessageScreen("MERGE", ["There's only one coin here:", "nothing to merge."]))
        return
    picked = [c for c in coins if not chosen or c.outpoint in chosen]
    total = sum(c.sats for c in picked)
    est = app.fees()

    def build(rate):
        def go(app):
            app.pop()
            app.job("BUILDING TX...",
                    lambda: app.wallet.consolidate(chosen or None, rate), confirm)
        return go

    def confirm(app, built):
        lines = [f"{len(picked)} coins, {fmt_sats(total)} sats,", "become one coin.",
                 f"Fee: {fmt_sats(built['fee'])} sats" +
                 (f" ({built['fee'] * 100 // max(1, total)}%)" if built["fee"] * 10 > total else "") + ".",
                 "Afterwards anyone can tell", "these coins were together."]
        built["label"] = "Consolidation"
        app.push(ConfirmScreen("MERGE COINS?", lines, lambda app: sign_and_send(app, built)))

    def custom(app):
        def ok(app, text):
            if not text.isdigit() or not 1 <= int(text) <= 500:
                return "1 to 500 sat/vB"
            app.pop()
            build(int(text))(app)
            return None
        app.push(TextInputScreen("FEE RATE", "sat/vB:", ok, allowed="0123456789", max_len=3))

    items = [(name.upper(), build(rate), f"{rate} sat/vB", "gold")
             for name, rate in sorted(est.items(), key=lambda kv: kv[1])]   # cheapest first
    items.append(("CUSTOM", custom, "", None))
    app.push(MenuScreen("MERGE FEE", items, selected=0, info=[
        f"Merge {len(picked)} coins ({fmt_sats(total)} sats).",
        "Not urgent: a low fee is fine."]))


# =============================================================== modes
def mode_screen(app):
    """MODE on the home screen. The Spending Edition from the Store has no Vault mode: it can't
    switch the radios off without a root helper."""
    if store():
        from .savings_flow import savings_only
        savings_only(app, "MODE")
        return
    app.push(ModeScreen())


class ModeScreen(Screen):
    def __init__(self):
        self.sel = None

    def handle(self, ev, app):
        if self.sel is None:
            self.sel = 1 if app.online else 0
        if ev.kind is Kind.NAV:
            self.sel ^= 1
        elif ev.kind is Kind.SELECT:
            if self.sel == 1 and not app.online:
                go_online(app)
            elif self.sel == 0 and app.online:
                app.job("RADIOS OFF...", app.go_vault,
                        lambda app, _: (app.pop(), app.push(MessageScreen(
                            "VAULT MODE", ["Wi-Fi, Bluetooth and Ethernet", "are off."]))))
            else:
                app.pop()
        else:
            super().handle(ev, app)

    def render(self, app, frame):
        if self.sel is None:
            self.sel = 1 if app.online else 0
        from .screens import choose_mode
        img = choose_mode(selected=self.sel, frame=frame)
        return img


def go_online(app):
    cap = app.signer.status()["cap"]["cap"]
    lines = ["Wi-Fi and Ethernet turn on.",
             f"Spend cap: {fmt_sats(cap)} sats/day." if cap else
             "Cap is 0: receive only. Set it in SETUP."]

    def yes(app):
        def after(app, _):
            app.pop()   # mode screen
            if not app.network_link():
                wifi_flow(app)
            else:
                app.start_sync()
        app.job("RADIOS ON...", app.go_online, after)

    app.push(ConfirmScreen("GO ONLINE?", lines, yes))


def _wifi_value(app) -> tuple[str, str]:
    """What SETUP › NETWORK shows next to WI-FI."""
    if not app.online:
        return ("OFF", "grey")
    name = app.wifi_name() if hasattr(app, "wifi_name") else None
    return ((name[:14], "cyan") if name else ("NOT JOINED", "grey"))


def _lan_value(app) -> tuple[str, str]:
    """What SETUP › NETWORK shows next to LAN."""
    if not app.online:
        return ("OFF", "grey")
    name = app.lan_name() if hasattr(app, "lan_name") else None
    return ("CONNECTED", "cyan") if name else ("NO CABLE", "grey")


def store_wifi(app):
    """Spending Edition (Store build): the wallet may not change the device's networks (that
    takes a system permission the Store doesn't allow), so it uses whichever
    one the CardputerZero has joined."""
    name = app.wifi_name() if hasattr(app, "wifi_name") else None
    app.push(MessageScreen("WI-FI", ([f"On {name}.", ""] if name else ["No Wi-Fi joined.", ""]) + [
        "Join networks from the",
        "CardputerZero's own settings:",
        "the wallet uses whichever one",
        "it's on (through Tor if on)."]))


def lan_info(app):
    name = app.lan_name() if hasattr(app, "lan_name") else None
    if not app.online and store():
        lines = ["No network yet. Plug the", "cable into your router, or",
                 "join Wi-Fi (SETUP › NETWORK)."]
    elif not app.online:
        lines = ["Off in Vault mode: the", "cable port is switched off", "with the radios.",
                 "", "Go Online (MODE) to use it."]
    elif name:
        lines = [f"Cable connected ({name}).", "", "The wallet uses it before",
                 "Wi-Fi, through Tor and your", "server as usual. Nothing to",
                 "set: the address comes from", "your router (DHCP)."]
    else:
        lines = ["No cable plugged in.", "", "Plug a network cable into", "the LAN port in Online",
                 "mode: it's used straight away", "(address from your router)."]
    app.push(MessageScreen("LAN", lines))


def wifi_flow(app):
    from core import radios

    def show(app, nets):
        def pick(n):
            def go(app):
                def connect(app, pw):
                    app.pop()
                    join(app, n["ssid"], pw)
                    return None
                if n["secure"]:
                    app.push(TextInputScreen("WI-FI", f"Password for {n['ssid'][:16]}:",
                                             connect, masked=True))
                else:
                    join(app, n["ssid"], None)
            return go
        items = [(n["ssid"][:22], pick(n), f"{n['signal']}%", "cyan") for n in nets]
        scr = MenuScreen("WI-FI", items, info=["Pick a network:"] if items else
                         ["No networks found. Ethernet", "works too: just plug it in."])
        app.push(scr)

    def join(app, ssid, pw):
        app.job("CONNECTING...", lambda: radios.wifi_connect(ssid, pw),
                lambda app, _: (getattr(app, "wifi_joined", lambda s: None)(ssid),
                                app.pop(), app.start_sync(),
                                app.push(MessageScreen("CONNECTED", [f"Joined {ssid}."]))))

    app.job("SCANNING...", radios.wifi_scan, show)


# ============================================================ settings
LOCK_CHOICES = [("2 MIN", 120), ("5 MIN", 300), ("10 MIN", 600), ("15 MIN", 900)]


def lock_label(seconds: int) -> str:
    if not seconds:
        return "OFF"
    m = seconds // 60
    return f"{m} MIN" if m < 120 else f"{m // 60} H" if m % 60 == 0 else f"{m} MIN"


SLEEP_CHOICES = [("2 MIN", 120), ("5 MIN", 300), ("10 MIN", 600), ("15 MIN", 900)]


def sleep_label(seconds: int) -> str:
    return "NEVER" if not seconds else lock_label(seconds)


def screen_sleep_menu(app):
    """SETUP > DISPLAY & SOUND > SCREEN SLEEP: backlight off after this long
    with no key pressed. The next key only wakes it. No PIN: it's a light."""
    def apply(seconds):
        def go(app):
            try:
                app.signer.set_screen_sleep(seconds=seconds)
            except Exception as e:  # noqa: BLE001
                app.push(MessageScreen("SCREEN SLEEP", [str(e)[:120]], border="red"))
                return
            del app.stack[app.stack.index(menu):]
            app._shown()
            app.push(MessageScreen("SCREEN SLEEP", [f"Screen sleep: {sleep_label(seconds)}."] + (
                ["The screen stays on."] if not seconds else
                ["The screen goes dark after", "that long with no key pressed.",
                 "Press any key to wake it."])))
        return go

    def custom(app):
        def ok(app, text):
            if not text.isdigit() or not 1 <= int(text) <= 1440:
                return "Type minutes: 1 to 1440"
            app.pop()
            apply(int(text) * 60)(app)
            return None
        app.push(TextInputScreen("CUSTOM", "Sleep after how many minutes?", ok,
                                 allowed="0123456789", max_len=4))

    cur = app.signer.status().get("screen_sleep", 120)

    def mark(sec):
        return "NOW" if sec == cur else ""
    items = [(label, apply(sec), mark(sec), "cyan") for label, sec in SLEEP_CHOICES]
    is_custom = cur and cur not in [v for _, v in SLEEP_CHOICES]
    items.append(("CUSTOM", custom, sleep_label(cur) if is_custom else "", "cyan"))
    items.append(("NEVER", apply(0), mark(0), "grey"))
    menu = MenuScreen("SCREEN SLEEP", items, info=[
        "Turn the screen off after this", "long with no key pressed.",
        "Any key wakes it."])
    app.push(menu)


def auto_lock_menu(app):
    """SETUP > AUTO LOCK: how long without a key press before the wallet
    locks and the signer forgets the seed. Shorter applies straight away;
    longer, or OFF, asks for the PIN on the signer's screen."""
    def done(app, value):
        app.settings.auto_lock_s = int(value)
        app.settings.save()
        app.last_input = time.monotonic()
        del app.stack[app.stack.index(menu):]
        app._shown()
        app.push(MessageScreen("AUTO LOCK", [f"Auto lock: {lock_label(int(value))}."] + (
            ["The wallet stays unlocked until", "you lock it or it restarts."]
            if not value else ["Locks after that long with", "no key pressed."])))

    def apply(seconds):
        def go(app):
            cur = app.settings.auto_lock_s
            if seconds and (not cur or seconds <= cur):          # shorter: no PIN needed
                try:
                    done(app, app.signer.shorten_auto_lock(seconds=seconds))
                except Exception as e:  # noqa: BLE001
                    app.push(MessageScreen("AUTO LOCK", [str(e)[:120]], border="red"))
                return
            app.prompt("auto_lock_prompt", done, seconds=seconds)
        return go

    def custom(app):
        def ok(app, text):
            if not text.isdigit() or not 1 <= int(text) <= 1440:
                return "Type minutes: 1 to 1440"
            app.pop()
            apply(int(text) * 60)(app)
            return None
        app.push(TextInputScreen("CUSTOM", "Lock after how many minutes?", ok,
                                 allowed="0123456789", max_len=4))

    cur = app.settings.auto_lock_s

    def mark(sec):
        return "NOW" if sec == cur else ""
    items = [(label, apply(sec), mark(sec), "green") for label, sec in LOCK_CHOICES]
    is_custom = cur and cur not in [v for _, v in LOCK_CHOICES]
    items.append(("CUSTOM", custom, lock_label(cur) if is_custom else "", "green"))
    items.append(("OFF", apply(0), mark(0), "red"))
    menu = MenuScreen("AUTO LOCK", items, info=[
        "Lock after this long with no key", "pressed. Longer or OFF asks", "for your PIN."])
    app.push(menu)


def sound_label(settings) -> str:
    return "ON" if settings.sound else "OFF"


SETUP_GROUPS = [
    ("SECURITY", ["PINS", "LIMITS", "AUTO LOCK", "LOCK NOW"]),
    ("BACKUP", ["SHOW SEED WORDS", "SEEDQR BACKUP", "SPLIT BACKUP", "CARD BACKUP"]),
    ("NETWORK", ["WI-FI", "LAN", "SERVER", "TOR", "EXPLORER"]),
    ("FILES", ["SHARE FILES", "SAVE TO USB STICK", "EXPORT HISTORY", "EXPORT LABELS",
               "EXPORT WATCH-ONLY"]),
    ("TOOLS", ["NOTES & PASSWORDS", "ADDRESS EXPLORER", "PAPER WALLETS", "CHILD SEEDS",
               "TEMPORARY SEED", "KEY TELEPORT"]),
    ("DEVICE", ["APPEARANCE", "SCREEN SLEEP", "SOUND", "QR FORMAT", "HARDWARE", "ADVANCED"]),
]
SETUP_DIRECT = ["WALLETS", "UPDATE", "ABOUT", "WIPE DEVICE"]   # WIPE last, away from everything else
# The order on the SETUP screen: groups and single items together
SETUP_TOP = ["SECURITY", "WALLETS", "BACKUP", "NETWORK", "FILES", "TOOLS", "DEVICE",
             "UPDATE", "ABOUT", "WIPE DEVICE"]

# Power-user tools, shown only with SETUP › ADVANCED on (off by default) so
# the everyday menus stay short. One that's in use (a temporary seed loaded,
# Co-Sign set up) shows anyway, so it can always be reached and turned off.
ADVANCED_ITEMS = {"CO-SIGN", "EXPORT LABELS", "EXPORT WATCH-ONLY", "ADDRESS EXPLORER",
                  "PAPER WALLETS", "CHILD SEEDS", "TEMPORARY SEED", "KEY TELEPORT",
                  "QR FORMAT"}


def advanced(app) -> bool:
    return bool(getattr(app.settings, "advanced", False))


def _sec():
    from . import security_flow
    return security_flow


# Menus inside a group: SECURITY › PINS keeps every PIN together (the brick
# PIN for the blank secure chip goes here too).
SETUP_SUBGROUPS = {
    "PINS": ["CHANGE PIN", "DURESS PIN", "WIPE PIN", "GAME PIN", "LOGIN COUNTDOWN"],
    # everything that limits what can leave, and when
    "LIMITS": ["ONLINE CAP", "SPENDING POLICY", "CO-SIGN"],
}


def setup_subgroup_of(label: str) -> str | None:
    return next((g for g, labels in SETUP_SUBGROUPS.items() if label in labels), None)


def setup_group_of(label: str) -> str | None:
    label = setup_subgroup_of(label) or label
    return next((g for g, labels in SETUP_GROUPS if label in labels), None)


def settings_screen(app, at: str | None = None):
    """SETUP: six groups (SECURITY, BACKUP, NETWORK, FILES, TOOLS, DISPLAY &
    SOUND) plus UPDATE, ABOUT and WIPE DEVICE. at: an item to come back to,
    in a group or at the top; its group opens with the cursor on it."""
    cap = app.signer.status()["cap"]["cap"]

    def back_to(label):
        def back(app, _=None):
            app.home()
            settings_screen(app, at=label)
        return back

    def set_cap(app):
        def ok(app, text):
            app.pop()
            app.prompt("cap_prompt", back_to("ONLINE CAP"), cap_sats=int(text))
            return None
        app.push(TextInputScreen("ONLINE CAP", "Max sats per day while online:", ok,
                                 allowed="0123456789", max_len=10, initial=str(cap),
                                 info=lambda s: f"= {fmt_btc(int(s or 0))} BTC"))

    def server(app):
        from core.config import parse_server

        def ok(app, text):
            if text.strip():
                try:
                    text = parse_server(text)
                except ValueError:
                    return "Like tcp://umbrel.local:50001"
            app.settings.electrum_url = text.strip()
            app.settings.save()
            app.pop()                                   # back to NETWORK, refreshed
            return None

        def scan(app, scr):
            def got(app, res):
                try:
                    url = parse_server(res.text or res.address)
                except ValueError:
                    app.push(MessageScreen("NOT A SERVER", [
                        "That QR isn't a server address.",
                        "Look for one like", "umbrel.local:50001:t"], border="red"))
                    return
                app.pop()                               # the typing screen
                app.settings.electrum_url = url
                app.settings.save()
                app.push(MessageScreen("SERVER SET", [url, "",
                                                      "Used from the next sync." if store()
                                                      else "Go Online (MODE) to connect."]))
            app.push(ScanScreen("SCAN SERVER", got, accept=("text",),
                                hint="POINT AT YOUR NODE'S QR"))
        app.push(TextInputScreen("ELECTRUM", "Server (empty = default):", ok, max_len=90,
                                 initial=app.settings.electrum_url, empty_ok=True,
                                 info=lambda s: "TAB scans your node's QR",
                                 tab=("SCAN", scan)))

    def explorer(app):
        from core.history_export import DEFAULT_EXPLORER

        def ok(app, text):
            app.settings.explorer = text.strip() or DEFAULT_EXPLORER
            app.settings.save()
            app.pop()
            return None
        app.push(TextInputScreen("EXPLORER", "Links to transactions use:", ok, max_len=90,
                                 initial=app.settings.explorer, empty_ok=True,
                                 info=lambda s: "empty = mempool.space"))

    # settings changed in place: LEFT/RIGHT (or OK) flip them, the cursor stays
    def tor(app, step):
        app.settings.use_tor = not app.settings.use_tor
        app.settings.save()

    def qr_format(app, step):
        app.settings.qr_format = "bbqr" if app.settings.qr_format == "ur" else "ur"
        app.settings.save()

    def advanced_toggle(app, step):
        """Show or hide the power-user tools (see ADVANCED_ITEMS). Hiding
        never turns anything off: a tool in use stays in its menu."""
        app.settings.advanced = not advanced(app)
        app.settings.save()

    def sound_toggle(app, step):
        """One switch for all sound: the title fanfare and the menu boop.
        Saved, so it stays that way after a restart."""
        from . import sound
        app.settings.sound = not app.settings.sound
        app.settings.save()
        if app.settings.sound:
            sound.play("ui_move")                  # a boop to say it's back on
    sound_toggle.plays_sound = True            # no menu click on top of it

    def auto_lock(app):
        auto_lock_menu(app)

    def ask(method, then=None):
        return lambda app: app.prompt(method, then or (lambda app, _: None))

    def appearance(app):
        from .appearance import appearance_menu
        appearance_menu(app)

    def about(app):
        from .title import edition
        name = {"spending": "Spending Edition", "savings": "Savings Edition"}.get(edition())
        build = f"Insert Coin {VERSION}" + (f" ({COMMIT})" if COMMIT else "")
        app.push(MessageScreen("ABOUT", [build] + ([name] if name else []) + [
                                         f"Network {app.settings.network}",
                                         f"Fingerprint {app.fingerprint}",
                                         f"Server {app.settings.server[:28]}"]))

    def all_items() -> dict:
        s = app.settings
        st = app.signer.status()
        host = s.server.split("//")[-1].split(":")[0][:14]
        rows = [
            ("ONLINE CAP", set_cap, fmt_sats(st["cap"]["cap"]), "gold"),
            ("LOGIN COUNTDOWN", lambda app: _sec().countdown_menu(app),
             _sec()._mins(st.get("countdown_s", 0)), "gold" if st.get("countdown_s") else "grey"),
            ("WIPE PIN", lambda app: _sec().wipe_pin_menu(app),
             "ON" if st.get("wipe_pin") else "OFF", "red" if st.get("wipe_pin") else "grey"),
            ("CO-SIGN", lambda app: cosign(app), "2 OF 3", "grey"),
            ("SPENDING POLICY", lambda app: _sec().policy_menu(app),
             "LOCKED" if st["policy"]["locked"] else "ON" if st["policy"]["active"] else "OFF",
             "red" if st["policy"]["locked"] else "green" if st["policy"]["active"] else "grey"),
            ("SERVER", server, host, "green" if s.own_server else "cyan"),
            ("TOR", None, "ON" if s.use_tor else "OFF", "green" if s.use_tor else "red", tor),
            ("WI-FI", lambda app: store_wifi(app) if store() else wifi_flow(app) if app.online
             else app.push(MessageScreen(
                "VAULT MODE", ["Go Online first (MODE)."])),
             *_wifi_value(app)),
            ("LAN", lambda app: lan_info(app), *_lan_value(app)),
            ("SHOW SEED WORDS", ask("words_prompt")),
            ("SEEDQR BACKUP", ask("seedqr_prompt")),
            ("SPLIT BACKUP", split_backup),
            ("CARD BACKUP", card_backup_menu),
            ("CHILD SEEDS", ask("child_seed_prompt", lambda app, r: r and r.get("temporary")
                                and use_temporary(app, r["temporary"]))),
            ("KEY TELEPORT", lambda app: teleport_menu(app), "COLDCARD", "grey"),
            ("TEMPORARY SEED", ask("temp_seed_prompt", lambda app, info: info and
                                   use_temporary(app, info)),
             "IN USE" if st.get("temporary") else "", "orange"),
            ("DURESS PIN", ask("duress_prompt", back_to("DURESS PIN")),
             "ON" if st.get("duress") else "OFF", "gold" if st.get("duress") else "grey"),
            ("CHANGE PIN", ask("change_pin_prompt")),
            ("GAME PIN", lambda app: _sec().game_pin_menu(app),
             {"game": "GAME", "game+wipe": "GAME+WIPE"}.get(st.get("game_pin"), "OFF"),
             "red" if st.get("game_pin") == "game+wipe" else "gold" if st.get("game_pin") else "grey"),
            ("LIMITS", lambda app: open_group("LIMITS", SETUP_SUBGROUPS["LIMITS"])),
            ("PINS", lambda app: open_group("PINS", SETUP_SUBGROUPS["PINS"])),
            ("HARDWARE", hardware_menu),
            ("UPDATE", update_screen, VERSION, "grey"),
            ("AUTO LOCK", auto_lock, lock_label(s.auto_lock_s), "grey" if s.auto_lock_s else "red"),
            ("LOCK NOW", lambda app: app.lock(full=True)),
            ("WALLETS", wallets_menu, app.wallet_name[:12], "gold"),
            ("EXPORT WATCH-ONLY", export_watch_only),
            ("SAVE TO USB STICK", lambda app: __import__(
                "ui.usbstick_flow", fromlist=["save_to_usb_stick"]).save_to_usb_stick(app),
             "USB-A", "grey"),
            ("QR FORMAT", None, s.qr_format.upper(), "cyan", qr_format),
            ("APPEARANCE", appearance, "", "grey"),
            ("SCREEN SLEEP", screen_sleep_menu, sleep_label(st.get("screen_sleep", 120)),
             "cyan" if st.get("screen_sleep", 120) else "grey"),
            ("SOUND", None, sound_label(s), "green" if s.sound else "grey", sound_toggle),
            ("PAPER WALLETS", paper_wallets),
            ("NOTES & PASSWORDS", ask("notes_prompt")),
            ("ADDRESS EXPLORER", lambda app: __import__("ui.explorer_flow", fromlist=["x"])
             .explorer_menu(app)),
            ("SHARE FILES", share_files, "WI-FI", "grey"),
            ("EXPLORER", explorer, s.explorer.split("//")[-1].strip("/")[:14], "grey"),
            ("EXPORT HISTORY", export_history, "CSV", "grey"),
            ("EXPORT LABELS", export_labels),
            ("WIPE DEVICE", ask("wipe_prompt", lambda app, _: app.factory_reset()), "", "red"),
            ("ABOUT", about),
            ("ADVANCED", None, "ON" if advanced(app) else "OFF",
             "gold" if advanced(app) else "grey", advanced_toggle),
            ("EXIT TO MENU", exit_to_menu, "", "grey"),
        ]
        every = {r[0]: r for r in rows}
        if store():
            from .savings_flow import savings_action, savings_edition, store_update
            for label in SAVINGS_ONLY:
                if label in every:
                    every[label] = (label, savings_action(label), "SAVINGS", "gold")
            every["UPDATE"] = ("UPDATE", store_update, VERSION, "grey")
            every["SAVINGS EDITION"] = ("SAVINGS EDITION", savings_edition, "", "gold")
        return every

    def in_use() -> set:
        """Advanced items that show even with ADVANCED off: they're on."""
        on = set()
        try:
            if app.signer.status().get("temporary"):
                on.add("TEMPORARY SEED")
            if app.signer.cosign_status().get("on"):
                on.add("CO-SIGN")
        except Exception:  # noqa: BLE001 - a locked signer: show nothing extra
            pass
        if app.settings.qr_format != "ur":
            on.add("QR FORMAT")
        return on

    def visible(labels):
        # LOCK NOW differs from the L key only with fingerprint quick unlock
        # on (L then locks just the screen; LOCK NOW makes the signer forget)
        labels = [lb for lb in labels if lb != "LOCK NOW" or app.settings.finger_unlock]
        if advanced(app):
            return list(labels)
        on = in_use()
        return [lb for lb in labels if lb not in ADVANCED_ITEMS or lb in on]

    def open_group(name, labels, at_item=None):
        def items():
            every = all_items()
            return [every[label] for label in visible(labels)]
        sub = MenuScreen(name, items)
        shown = visible(labels)
        if at_item in shown:
            sub.sel = shown.index(at_item)
        app.push(sub)

    def items():
        every = all_items()
        groups = dict(SETUP_GROUPS)
        order = list(SETUP_TOP)
        if APP_MODE:
            order.insert(order.index("WIPE DEVICE"), "EXIT TO MENU")
        if store():
            order.insert(order.index("ABOUT"), "SAVINGS EDITION")
        return [(name, (lambda n, ls: lambda app: open_group(n, ls))(name, groups[name]), "", "light")
                if name in groups else every[name] for name in order]

    menu = MenuScreen("SETUP", items)
    group = setup_group_of(at) if at else None
    target = group or at
    if target:
        menu.sel = next((i for i, it in enumerate(menu.items) if it[0] == target), 0)
    app.push(menu)
    if group:
        sub = setup_subgroup_of(at)
        open_group(group, dict(SETUP_GROUPS)[group], sub or at)
        if sub:
            open_group(sub, SETUP_SUBGROUPS[sub], at)


# ================================================================ QR
def scan_anything(app):
    """Q on the home screen: whatever the QR is, do the sensible thing."""
    def got(app, res):
        if res.kind == "address":
            send_flow(app, prefill=res)
        elif res.kind == "psbt":
            if not finish_pending(app, res.data):
                sign_external(app, res.data)
        elif res.kind == "tx":
            broadcast_scanned(app, res.data)
        elif res.kind == "teleport":
            teleport_scanned(app, res)
        else:
            app.push(MessageScreen("SCANNED TEXT", [res.text[:200]]))
    app.push(ScanScreen("SCAN", got, hint="ADDRESS, PSBT OR SIGNED TX"))


# ================================================================ CO-SIGN
def cosign(app):
    """SETUP › SECURITY › CO-SIGN: key C and its rules are set on the
    signer's screens; here the 2-of-3 wallet A + C + B is registered."""
    from core.multisig import PolicyError, build_descriptor, parse_key
    from .multisig_flow import _confirm_and_register

    def register(app, keys):
        _confirm_and_register(app, build_descriptor(2, keys), "Co-Sign")

    def done(app, r):
        if not r:
            return
        if r.get("b"):
            register(app, [r["a"], r["c"], r["b"]])
            return

        def got(app, res):
            try:
                b = parse_key(res.text or res.address, app.settings.network)
            except PolicyError as e:
                app.push(MessageScreen("NOT A KEY", [str(e)], border="red"))
                return
            if b[1:9] in (r["a"][1:9], r["c"][1:9]):
                app.push(MessageScreen("NOT KEY B", ["That's key A or C. Key B", "is a third, separate key."],
                                       border="red"))
                return
            register(app, [r["a"], r["c"], b])
        app.push(ScanScreen("KEY B", got, accept=("text", "address"), hint="SCAN KEY B'S XPUB QR"))
    app.prompt("cosign_prompt", done)


# ========================================================== KEY TELEPORT
def teleport_menu(app):
    """SETUP › TOOLS › KEY TELEPORT. Everything secret happens on the
    signer's screens; the app only scans QRs and passes them along."""
    def send(app):
        def got(app, res):
            if res.kind == "teleport" and res.text == "R":
                teleport_scanned(app, res)
            else:
                app.push(MessageScreen("NOT A RECEIVE QR", ["Scan the QR the receiving",
                                                            "device shows under KEY", "TELEPORT › RECEIVE."]))
        app.push(ScanScreen("SCAN RECEIVER", got, hint="THE RECEIVER'S QR"))

    def psbt(app):
        def got(app, res):
            if res.kind != "psbt":
                app.push(MessageScreen("NOT A PSBT", ["Scan a multisig PSBT."]))
                return
            app.prompt("kt_psbt_prompt", lambda app, r: None,
                       psbt=base64.b64encode(res.data).decode())
        last = getattr(app, "last_signed_psbt", None)
        rows = [("SCAN A PSBT", lambda app: app.push(ScanScreen("SCAN PSBT", got, hint="MULTISIG PSBT")))]
        if last:
            rows.insert(0, ("THE ONE JUST SIGNED", lambda app: app.prompt(
                "kt_psbt_prompt", lambda app, r: None, psbt=last), "", "gold"))
        app.push(MenuScreen("PSBT TO CO-SIGNER", rows,
                            info=["For a multisig wallet: goes", "to one co-signer, no setup."]))

    app.push(MenuScreen("KEY TELEPORT", [
        ("RECEIVE", lambda app: app.prompt("kt_receive_prompt", lambda app, r: None)),
        ("SEND", send),
        ("PSBT TO CO-SIGNER", psbt)],
        info=["Seeds, notes and PSBTs to", "another device by QR. Works", "with COLDCARD Q too."]))


def teleport_scanned(app, res):
    """A KEY TELEPORT QR: R starts sending to it; S and E are packages."""
    data = base64.b64encode(res.data).decode()
    if res.text == "R":
        app.prompt("kt_send_prompt", lambda app, r: None, rx=data)
        return

    def done(app, r):
        if not r:
            return
        if r.get("psbt"):
            sign_external(app, base64.b64decode(r["psbt"]))
        elif r.get("temporary"):
            use_temporary(app, r["temporary"])
    app.prompt("kt_incoming_prompt", done, kind=res.text, payload=data)


def sign_external(app, psbt_bytes: bytes):
    """Air-gapped signing: a PSBT made by Sparrow (or any coordinator that
    imported this wallet's watch-only export) comes in by QR, goes back out
    signed as an animated BBQr."""
    b64 = base64.b64encode(psbt_bytes).decode()

    def signed(app, out_b64):
        app.last_signed_psbt = out_b64                # KEY TELEPORT › PSBT TO CO-SIGNER
        frames = psbt_frames(app, base64.b64decode(out_b64))
        app.home()
        app.push(AnimatedQRScreen("SIGNED PSBT", frames,
                                  ["Scan this with the", "app that made the", "PSBT, then broadcast",
                                   "from there."]))

    app.prompt("sign_prompt", lambda app, r: signed(app, r["psbt"]), psbt=b64)


def psbt_frames(app, psbt: bytes) -> list[str]:
    if app.settings.qr_format == "ur":
        from core.ur import ur_encode
        return ur_encode(psbt, "crypto-psbt")
    return bbqr_encode(psbt, "P")


def broadcast_scanned(app, raw: bytes):
    from embit.transaction import Transaction
    from core.wallet import SignedTx
    try:
        txid = Transaction.parse(raw).txid().hex()
    except Exception:
        app.push(MessageScreen("NOT A TX", ["That transaction couldn't be read."], border="red"))
        return
    if not (app.online and app.wallet):
        app.push(MessageScreen("OFFLINE", ["Join a network (SETUP ›", "NETWORK) to broadcast it."])
                 if store() else
                 MessageScreen("VAULT MODE", ["Go Online (MODE) to broadcast", "this transaction."]))
        return
    app.push(ConfirmScreen("BROADCAST?", ["Send this signed transaction", "to the network?",
                                          "", "TXID " + txid[:20] + "..."],
                           lambda app: app.job("BROADCASTING...",
                                               lambda: app.wallet.broadcast(SignedTx(txid, raw)),
                                               lambda app, t: app.push(MessageScreen(
                                                   "SENT!", ["TXID", t[:32], t[32:]])))))


def watch_only_texts(info: dict) -> tuple[str, str]:
    """(descriptor with receive+change, key with origin) for Sparrow & co."""
    recv = info["descriptor"]                          # wpkh([fp/84'/c'/0']xpub/0/*) or tr(...)
    desc = recv.replace("/0/*)", "/<0;1>/*)")
    key = recv[recv.index("(") + 1:recv.index("/0/*)")]   # [fp/84'/c'/0']xpub
    return desc, key


def export_watch_only(app):
    if app.wallet.kind != "single":
        app.push(MessageScreen("SINGLE-SIG ONLY", ["For a multisig, use", "WALLETS > the wallet >",
                                                   "SHOW DESCRIPTOR."]))
        return
    desc, key = watch_only_texts(app.card_wallet or app.account or app.public)
    note = ["Public keys only:", "can watch, can't spend.", "Import in Sparrow as an",
            "airgapped wallet."]
    app.push(AnimatedQRScreen("DESCRIPTOR", [desc], note, views=[
        ("DESCRIPTOR", "DESCRIPTOR", [desc], note),
        ("XPUB", "XPUB", [key], ["Account key with its", "origin, for apps that", "want an xpub."]),
    ]))


def export_labels(app):
    jsonl = app.wallet.export_labels()
    if not jsonl:
        app.push(MessageScreen("NO LABELS", ["Nothing labeled yet."]))
        return
    app.push(AnimatedQRScreen("LABELS", bbqr_encode(jsonl.encode(), "U"),
                              ["BIP329 labels.", "Scan into a wallet", "that imports BIP329",
                               f"({len(jsonl.splitlines())} labels)."]))


def duress_flow(app):
    app.prompt("duress_prompt", lambda app, _: (app.home(), settings_screen(app, at="DURESS PIN")))
