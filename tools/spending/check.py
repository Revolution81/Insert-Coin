"""Does this build start? Run on a freshly built Spending Edition, before it
is installed: python3 check.py <the build's code folder>

Runs the build's own code with this device's Python and packages, out of
sight: makes a throwaway test wallet (signet, in a temporary folder), locks
it, unlocks it, and draws the home screen. It never touches the real
wallet's data, the screen, or the network."""
import os
import sys
import tempfile
import time

code = os.path.abspath(sys.argv[1])
tmp = tempfile.TemporaryDirectory(prefix="coin-check-")
os.environ.update({
    "CZ_DATA": tmp.name, "CZ_STORE": "1", "CZ_APP_MODE": "1", "CZ_EDITION": "spending",
    "CZ_SIM": "1", "CZ_SIGNER_INPROC": "1", "CZ_FORCE_ONLINE": "0",
    "CZ_SE": "none", "CZ_FINGER": "none", "CZ_NFC": "none", "CZ_BACKUP_DIRS": "",
    "CZ_ARGON_T": "1", "CZ_ARGON_M_KIB": "1024",        # the throwaway wallet only
})
sys.dont_write_bytecode = True
sys.path[:0] = [code, os.path.join(code, "vendor")]
os.chdir(tmp.name)

import core.config  # noqa: E402

core.config.APP_DIR = os.path.join(tmp.name, "app")
from app import App  # noqa: E402
from core.signer_service import SignerClient  # noqa: E402
from ui.flow import HomeScreen, LockedScreen  # noqa: E402

assert os.path.abspath(sys.modules["app"].__file__).startswith(code + os.sep)
app = App(signer=SignerClient(inproc=True, data_dir=os.path.join(tmp.name, "signer")),
          sync_jobs=True)
app.settings.network = "signet"
app.start()


def settle():
    end = time.monotonic() + 60
    while True:
        app.pump()
        if app.idle():
            app.pump()
            if app.idle():
                return
        if time.monotonic() > end:
            raise SystemExit(f"stuck on {getattr(app.visible, 'title', app.visible)}")
        time.sleep(0.002)


def press(name):
    app.feed(name, 1)
    app.feed(name, 0)
    settle()


def type_text(s):
    for ch in s:
        press("KEY_SPACE" if ch == " " else f"KEY_{ch.upper()}")


settle()
words = []
for _ in range(40):                          # welcome, words, PIN: until the home screen
    scr = app.visible
    kind = type(scr).__name__
    if isinstance(scr, HomeScreen):
        break
    app.render(0)
    if kind == "ShowWordsScreen":
        words = list(scr.words)
        press("KEY_ENTER")
    elif kind == "WordEntryScreen":
        for p in scr.positions:
            type_text(words[p - 1] + " ")
    elif "PinScreen" in kind:
        type_text("2468")
        press("KEY_ENTER")
    else:
        press("KEY_ENTER")
assert isinstance(app.visible, HomeScreen), f"no home screen: {type(app.visible).__name__}"
assert app.render(0).size == (320, 170)
app.lock(full=True)
settle()
for _ in range(4):                           # unlock with the PIN
    if app.signer.status().get("unlocked"):
        break
    if isinstance(app.visible, LockedScreen):
        press("KEY_ENTER")
    else:
        type_text("2468")
        press("KEY_ENTER")
assert app.signer.status().get("unlocked"), "the PIN didn't unlock the test wallet"
app.render(0)
print("CHECK OK")
