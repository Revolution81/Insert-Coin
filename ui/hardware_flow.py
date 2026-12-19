"""
SETUP > HARDWARE: secure chip and fingerprint sensor: what's detected, and
turning each on or off. Also the fingerprint enroll screen and the
fingerprint-aware unlock screen.
"""
from __future__ import annotations

import threading
import time

from . import theme as t
from .input import Kind
from .theme import BIG, BODY, H, TINY, W
from .widgets import ConfirmScreen, MenuScreen, MessageScreen, Screen

CHIP_LABELS = {  # state -> (label, color)
    "in_use": ("IN USE", "gold"), "missing": ("MISSING", "red"), "ready": ("READY", "green"),
    "blank": ("BLANK", "cyan"), "absent": ("NONE", "grey"), "unusable": ("ERROR", "red"),
    "error": ("ERROR", "red"), "guard": ("LOCKED", "grey"),
}


def chip_state(app) -> str:
    c = app.hw["chip"]
    if c.get("in_use"):
        return "in_use" if c.get("state") in ("ready", "guard") else "missing"
    return c.get("state", "absent")


def finger_state(app) -> str:
    f = app.hw["finger"]
    if f.get("state") != "ready":
        return "absent"
    if app.settings.finger_unlock and f.get("saved"):
        return "on"
    return "ready"


def status_icons(app) -> list:
    icons = []
    cs = chip_state(app)
    if cs != "absent":
        icons.append((t.SHIELD, {"in_use": "gold", "missing": "red"}.get(cs, "grey")))
    fs = finger_state(app)
    if fs != "absent":
        icons.append((t.FINGER, "cyan" if fs == "on" else "grey"))
    if app.hw.get("nfc", {}).get("state") == "ready":
        on = bool(getattr(app.nfc, "field", False) or getattr(getattr(app.nfc, "chip", None),
                                                              "field", False))
        icons.append((t.NFC, "cyan" if on else "grey"))
    return icons


# ------------------------------------------------------------------ menu


def needs_chip(app, m5: bool) -> bool:
    """Whether the seed is locked to this kind of chip: the M5 one (a
    Trust&GO), or a blank chip set up by Insert Coin (on the GPIO header)."""
    main = app.hw["chip"]
    return bool(main.get("in_use")) and bool(main.get("blank_chip")) != m5


def found_chip(app, m5: bool) -> dict | None:
    """M5Stack's chip (Unit ID, a Trust&GO at 0x35) or any other (a blank
    ATECC608 on the GPIO header), from the last scan."""
    for c in app.hw["chip"].get("found") or []:
        if isinstance(c, dict) and bool(c.get("m5")) == m5:
            return c
    return None


# The word says where (GROVE side, GPIO top); its colour says the state:
# white found, gold the seed needs it, blue a blank chip or quick unlock on.
def place(where: str, color: str = "light") -> tuple[str, str]:
    return where, color


def _chip_row(app, m5: bool):
    c = found_chip(app, m5)
    main = app.hw["chip"]
    if c is None:
        if needs_chip(app, m5):                         # the seed needs it
            return "MISSING", "red"
        return "NONE", "grey"
    if main.get("in_use") and c.get("serial") == main.get("serial"):
        return place(c.get("where", "?"), "gold")
    return place(c.get("where", "?"), "cyan" if c.get("state") == "blank" else "light")


def hardware_menu(app):
    def rescan(app):
        app.job("SCANNING...", app.refresh_hardware, lambda app, _: (app.pop(), hardware_menu(app)))

    def rows():
        # rebuilt whenever a unit comes or goes (app.hardware_changed), so
        # the list always shows what's plugged in now
        fs = finger_state(app)
        fl, fc = ("NONE", "grey") if fs == "absent" else place("GROVE", "cyan" if fs == "on" else "light")
        return [
            ("M5 SECURE CHIP", lambda app: chip_menu(app, m5=True), *_chip_row(app, True)),
            ("SECURE CHIP", lambda app: chip_menu(app, m5=False), *_chip_row(app, False)),
            ("FINGERPRINT", finger_menu, fl, fc),
            ("NFC", _nfc_info, *nfc_label(app)),
            ("RESCAN", rescan),
        ]

    app.push(MenuScreen("HARDWARE", rows, info=["GROVE = side, GPIO = top.", "Swap units, then hold Tab."]))


# screens about one unit: closed when that unit comes or goes, since what
# they say (and offer) no longer holds
UNIT_SCREENS = ("M5 SECURE CHIP", "SECURE CHIP", "FINGERPRINT", "NFC")


def nfc_label(app) -> tuple[str, str]:
    """Where the NFC reader is (Cap or Unit, it's all NFC): GPIO or GROVE."""
    st = app.hw.get("nfc", {})
    if st.get("state") != "ready":
        return "NONE", "grey"
    return place(st.get("where") or ("GROVE" if st.get("reader") == "unit" else "GPIO"))


def _nfc_info(app):
    from .nfc_flow import nfc_info
    nfc_info(app)


def _reopen(app):
    app.home()
    from .flow import settings_screen
    settings_screen(app, at="HARDWARE")
    hardware_menu(app)


def chip_menu(app, m5: bool = True):
    main = app.hw["chip"]
    c = found_chip(app, m5)
    if c is None:
        lines = (["No M5 chip found. Plug the", "Unit ID into the side",
                  "(Grove) port, then RESCAN."] if m5 else
                 ["No chip found on the GPIO", "header (pins 3 SDA, 1 SCL,", "power pin 6, GND pin 4).",
                  "Not with the Cap fitted:", "they share those pins."])
        if needs_chip(app, m5) and not found_chip(app, m5):
            lines = ["Your seed needs this chip,", "but it isn't connected.", ""] + lines
        app.push(MessageScreen("M5 SECURE CHIP" if m5 else "SECURE CHIP", lines,
                               border="red" if needs_chip(app, m5) else "light"))
        return
    c = dict(c)
    if main.get("in_use") and c.get("serial") == main.get("serial"):
        c["in_use"] = True
    state = ("in_use" if c.get("in_use") else c.get("state", "absent"))
    info = [f"{c.get('kind', 'Secure chip')} at 0x{c.get('address', 0):02x}",
            f"On the {'side (GROVE)' if c.get('where') == 'GROVE' else 'top (GPIO)'} port."]
    items = []
    if state == "ready":
        info.append("Detected, not in use yet.")

        def use(app):
            app.prompt("bind_chip_prompt",
                       lambda app, st: (app.refresh_hardware(), _reopen(app), app.push(MessageScreen(
                           "CHIP IN USE", ["Your seed now needs this chip",
                                           "to unlock. A copied SD card",
                                           "is useless on its own.",
                                           "Set the duress PIN again if",
                                           "you had one."]))))
        items.append(("USE IT", lambda app: app.push(ConfirmScreen("USE CHIP?", [
            "Unlocking will need this chip.",
            "If it breaks or is lost, you",
            "restore from your seed words.",
            "Any duress PIN is cleared."], use))))
    elif state == "in_use" and main.get("blank_chip"):
        info.append("Your seed is locked to it.")
        items += _guard_rows(app)
    elif state == "in_use":
        info.append("Your seed is bound to it.")

        def stop(app):
            app.prompt("unbind_chip_prompt",
                       lambda app, st: (app.refresh_hardware(), _reopen(app)))

        if c.get("where") == "GROVE":                   # the watch only sees the side port
            items.append(_lock_row(app))
        items.append(("UNBIND CHIP", stop))
    elif state == "missing":
        info += ["Your seed needs the chip,", "but it isn't connected."]
    elif state == "blank":
        info += ["A blank chip can enforce a", "hard PIN-try limit itself."]

        def dry_run(app):
            app.job("READING CHIP...", app.signer.chip_dry_run,
                    lambda app, r: app.push(MessageScreen(
                        "DRY RUN", r["lines"], border="cyan" if r["ok"] else "red")))
        items.append(("DRY RUN", dry_run, "READ ONLY", "grey"))
        items.append(_setup_row(app))
        items.append(("ABOUT BLANK CHIPS", lambda app: app.push(MessageScreen("BLANK CHIP", [
            "SET UP CHIP makes it your",
            "seed's PIN guard: a copied SD",
            "card is useless without it,",
            "and it allows 13 wrong PINs",
            "in a row, ever. UNBIND CHIP",
            "frees it to set up again;",
            "DESTROY CHIP, WIPE, a 10th",
            "wrong PIN and the TRY LIMIT",
            "TEST end it for good."]))))
    elif state == "guard":
        if main.get("chip_released"):
            info += ["Unbound by this card: free.", "SET UP CHIP binds it again."]
            items.append(_setup_row(app))
            items.append(_destroy_row(app))
        elif c.get("half") or main.get("setup_pending"):
            info += ["Setup was cut short.", "Run it again, same PIN."]
            items.append(_setup_row(app))
        else:
            info += ["Set up by another card, or", "destroyed: can't be used here."]
    elif state in ("unusable", "error"):
        info.append(str(c.get("error", ""))[:30])
    def rows():                                          # a row may be built fresh (its value)
        return [it() if callable(it) else it for it in items] or [("BACK", lambda app: app.pop())]
    app.push(MenuScreen("M5 SECURE CHIP" if m5 else "SECURE CHIP", rows, info=info))


def _setup_row(app):
    def go(app):
        if not app.signer.status().get("has_seed"):
            app.push(MessageScreen("SET UP CHIP", ["Create or restore a wallet",
                                                   "first: the chip is set up",
                                                   "for that seed."]))
            return
        app.prompt("setup_chip_prompt", lambda app, st: (app.refresh_hardware(), _reopen(app)))
    if app.hw.get("chip", {}).get("chip_released"):          # already ours: binding is undoable
        return ("SET UP CHIP", go, "BINDS IT", "grey")
    return ("SET UP CHIP", go, "PERMANENT", "red")


def _guard_rows(app) -> list:
    """The seed is on a blank chip: its tries, the TEST CHIP steps, and
    going back to the PIN alone."""
    def tries(app):
        def shown(app, r):
            if r.get("ended"):
                lines = ["The chip no longer answers", "this card."]
            else:
                lines = [f"Tries left: {r['left']}",
                         f"Wrong since last right: {r['wrong']}", "",
                         "Counted in the chip itself:", "copying the SD card back",
                         "doesn't reset it. A right", "PIN sets it back to 13."]
            app.push(MessageScreen("CHIP TRIES", lines, border="red" if not r["left"] else "light"))
        app.job("READING CHIP...", app.signer.chip_tries, shown)

    def unbind(app):
        app.push(ConfirmScreen("UNBIND CHIP?", [
            "Your seed goes back to the",
            "PIN alone. The chip is NOT",
            "destroyed: SET UP CHIP can",
            "bind it again from this card,",
            "for this wallet or a new one."], lambda app: app.prompt(
                "unbind_chip_prompt", lambda app, st: (app.refresh_hardware(), _reopen(app)))))
    return [("TRIES LEFT", tries), ("TEST CHIP", test_chip_menu), _lock_row(app),
            ("UNBIND CHIP", unbind, "KEEPS CHIP", "grey"), _destroy_row(app)]


def _destroy_row(app):
    """DESTROY CHIP, asked twice: here, then again on the signer's screen."""
    def destroy(app):
        app.push(ConfirmScreen("DESTROY CHIP?", [
            "PERMANENT. The chip is wiped",
            "for good and can NEVER be",
            "used again, by any wallet.",
            "Your seed goes back to the",
            "PIN alone. To keep the chip,",
            "choose UNBIND CHIP instead."], lambda app: app.prompt(
                "destroy_chip_prompt", lambda app, st: (app.refresh_hardware(), _reopen(app))),
            danger=True))
    return ("DESTROY CHIP", destroy, "PERMANENT", "red")


def _lock_row(app):
    """LOCK IF PULLED: the open wallet locks as soon as the seed's chip is
    pulled out (the side port's M5 chip, or a blank chip on the header)."""
    def toggle(app, step):
        app.settings.chip_lock = not app.settings.chip_lock
        app.settings.save()
    return lambda: ("LOCK IF PULLED", None, "ON" if app.settings.chip_lock else "OFF",
                    "green" if app.settings.chip_lock else "grey", toggle)


TEST_STEPS = [
    "On a TEST chip, spare SD card",
    "and test wallet only:",
    "1 Lock, unlock, sign: works.",
    "2 Wrong PIN x3: TRIES LEFT 10.",
    "  Right PIN: back to 13.",
    "3 Pull the chip: unlock says",
    "  not connected, no try lost.",
    "  Unlocked, pull it: locks.",
    "4 Copy the card (PC), 2 wrong",
    "  PINs, put the copy back:",
    "  TRIES LEFT still 11.",
    "5 Change PIN, unlock with it.",
    "6 UNBIND, then SET UP again.",
    "7 TRY LIMIT TEST: destroys it.",
    "8 WIPE from the unlock screen.",
]


def test_chip_menu(app):
    app.push(MenuScreen("TEST CHIP", [
        ("HOW TO TEST", lambda app: app.push(MessageScreen("TEST CHIP", TEST_STEPS))),
        ("TRY LIMIT TEST", lambda app: app.prompt(
            "use_up_chip_prompt", lambda app, r: (app.refresh_hardware(), app.lock(full=True))),
         "DESTROYS IT", "red"),
    ], info=["Checks on a sacrificial chip", "before trusting one."]))


def finger_allowed(app) -> bool:
    """ADD A FINGER / QUICK UNLOCK are ADVANCED tools (a convenience that
    keeps the seed unlocked for hours, and the sensor takes the side port
    the M5 chip could use), unless already in use: saved fingers or quick
    unlock on stay reachable, so they can be turned off and deleted."""
    f = app.hw.get("finger", {})
    return bool(app.settings.advanced or app.settings.finger_unlock or f.get("saved"))


def finger_menu(app):
    f = app.hw["finger"]
    if f.get("state") != "ready":
        app.push(MessageScreen("FINGERPRINT", ["No sensor found. Plug the",
                                               "Unit Fingerprint2 into the",
                                               "side (Grove) port, then", "RESCAN.", ""]
                               + list(f.get("errors") or [])))
        return
    on = app.settings.finger_unlock
    if not finger_allowed(app):
        app.push(MessageScreen("FINGERPRINT", [
            "Sensor found. Fingers and", "QUICK UNLOCK are power-user",
            "tools: turn on SETUP ›", "DEVICE › ADVANCED to use", "them.", "",
            "Quick unlock keeps your seed", "unlocked for hours; a finger",
            "only reopens the screen."]))
        return

    def toggle(app):
        if on:
            app.prompt("quick_unlock_prompt",
                       lambda app, _: (setattr(app.settings, "finger_unlock", False),
                                       app.settings.save(), _reopen(app)), hours=0)
            return
        if not f.get("saved"):
            app.push(MessageScreen("ADD A FINGER", ["Add a finger first."]))
            return

        def hours(h):
            def go(app):
                app.prompt("quick_unlock_prompt",
                           lambda app, _: (setattr(app.settings, "finger_unlock", True),
                                           app.settings.save(), _reopen(app)), hours=h)
            return go
        app.push(MenuScreen("QUICK UNLOCK", [("1 HOUR", hours(1)), ("4 HOURS", hours(4)),
                                             ("8 HOURS", hours(8))], info=[
            "After a PIN unlock, a finger", "reopens the screen for this",
            "long. Then the PIN again."]))

    def delete_all(app):
        def yes(app):
            ok = app.finger.delete_all()
            left = app.finger.settled_count()
            app.hw["finger"]["saved"] = left if left is not None else (0 if ok else
                                                                         app.hw["finger"].get("saved", 0))
            app.settings.finger_unlock = False
            app.settings.save()
            if not ok or left:
                app.push(MessageScreen("NOT DELETED", ["The sensor didn't clear.",
                                                       f"{left if left is not None else '?'} finger(s) still saved.",
                                                       "Try DELETE ALL again."], border="red",
                                       then=lambda app: _reopen(app)))
                return
            _reopen(app)
        app.push(ConfirmScreen("DELETE FINGERS?", ["Remove every saved finger?"], yes, danger=True))

    app.push(MenuScreen("FINGERPRINT", [
        ("ADD A FINGER", lambda app: app.push(EnrollScreen())),
        ("QUICK UNLOCK", toggle, "ON" if on else "OFF", "cyan" if on else "grey"),
        ("DELETE ALL", delete_all, "", "red"),
    ], info=[f"{f.get('saved', 0)} finger(s) saved."]))


# ---------------------------------------------------------------- enroll
class EnrollScreen(Screen):
    """Place, lift, three times; then the sensor builds and stores a template."""
    animated = True
    PRESSES = 3

    def __init__(self):
        self.title = "ADD FINGER"
        self.step = 0
        self.lifting = False
        self.done = False
        self.error = ""

    def poll(self, app) -> bool:
        f = app.finger
        if self.done or f is None:
            return False
        if self.lifting:
            if not f.capture(enroll=True):
                self.lifting = False
                return True
            return False
        if not f.capture(enroll=True):
            return False
        if not f.features():
            self.error = "Blurry: try again"
            self.lifting = True
            return True
        self.error = ""
        self.step += 1
        self.lifting = True
        if self.step >= self.PRESSES:
            self.done = True
            before = f.settled_count()
            slot = before if before is not None else app.hw["finger"].get("saved", 0)
            if f.template() and f.store(slot):
                f.led(2)
                after = f.settled_count()
                app.hw["finger"]["saved"] = after if after is not None else slot + 1
                app.pop()
                app.push(MessageScreen("FINGER SAVED", [
                    f"Saved as finger #{slot + 1}.", "Turn on QUICK UNLOCK to",
                    "reopen the screen with it."]))
            else:
                f.led(4)
                app.pop()
                app.push(MessageScreen("DIDN'T TAKE", ["The presses didn't match.",
                                                       "Try again, same finger."], border="red"))
        return True

    def handle(self, ev, app):
        if ev.kind in (Kind.BACK, Kind.HOME):
            app.pop()

    def render(self, app, frame):
        img, d = t.new_canvas()
        t.sky(img, d, hills=False)
        app.status_bar(img, d, self)
        t.window(d, (40, 22, W - 41, H - 10), self.title)
        t.sprite(img, t.FINGER, (W // 2 - 16, 36),
                 {"w": t.PAL["cyan"] if not self.lifting else t.PAL["grey"], "k": t.PAL["ink"]},
                 scale=4)
        msg = "LIFT FINGER" if self.lifting else f"PRESS {self.step + 1}/{self.PRESSES}"
        t.text(d, (W // 2, 74), msg, BIG if len(msg) <= 12 else BODY, "white", align="center")
        t.bar(d, (70, 100, W - 71, 108), self.step / self.PRESSES, "cyan")
        if self.error:
            t.text(d, (W // 2, 116), self.error, TINY, "red", align="center")
        t.text(d, (W // 2, 132), "HOME CANCEL", TINY, "grey", align="center")
        return img


# ---------------------------------------------------------- finger unlock
class FingerWatcher:
    """Polls the sensor in the background while the soft-lock screen shows."""

    def __init__(self, sensor):
        self.sensor = sensor
        self.matched = False
        self._stop = threading.Event()

    def check(self) -> bool:
        try:
            if self.sensor.verify_once() is not None:
                self.matched = True
        except Exception:  # noqa: BLE001 - sensor glitches just mean "no match"
            pass
        return self.matched

    def start(self):
        def loop():
            while not self._stop.is_set() and not self.matched:
                self.check()
                time.sleep(0.25)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._stop.set()


def attach_finger(scr, app):
    """Give the LOCKED screen a fingerprint path (soft lock only: the
    signer is still unlocked, only the screen was closed)."""
    watcher = FingerWatcher(app.finger)
    scr.prompt = "FINGER, OR OK FOR PIN"
    original_render = scr.render

    def on_show(app):
        if not app.sync_jobs:
            watcher.start()

    def on_hide(app):
        watcher.stop()

    def poll(app):
        if app.sync_jobs:
            watcher.check()
        if not watcher.matched:
            return False
        watcher.matched = False
        if app.signer.touch():
            app.home()
        else:
            scr.error = "Session ended: PIN needed"
        return True

    def render(app, frame):
        img = original_render(app, frame)
        t.sprite(img, t.FINGER, (52, 32), {"w": t.PAL["cyan"]}, scale=2)
        return img

    scr.on_show, scr.on_hide, scr.poll, scr.render = on_show, on_hide, poll, render
    return scr
