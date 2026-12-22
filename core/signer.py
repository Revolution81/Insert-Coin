"""
The signer: the only code that ever holds private keys.

It runs as its own Linux user with no network access (see signer_service.py
and the systemd unit). It does not trust the wallet service or the UI:

- It reads every PSBT itself and builds the summary the confirm screen shows.
- It checks that each input is really its own key, and that "change" outputs
  really go back to its own change addresses (by re-deriving the key), so a
  compromised wallet service can't hide a payment as change.
- While any network interface is up, it enforces a daily spend cap that can
  only be changed with the PIN. That's what makes Online mode safer: even
  fully compromised network code can't drain more than the cap per day.
- It forgets the seed after an idle timeout.
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import hmac
import json
import os
import time

from embit import bip32
from embit.networks import NETWORKS as EMBIT_NETS
from embit.psbt import PSBT
from embit.script import p2tr, p2wpkh

from . import accounts as accts
from . import seed as seedlib
from . import multisig as ms
from .config import NETWORKS
from . import policy as spolicy
from .vault import GamePinUsed, Vault, VaultError, Wiped, WipePinUsed, _atomic_write

H = 0x80000000
WARN_FEE_RATE = 200
HARD_FEE_RATE = 5000         # never, whatever the policy says (it defaults to 1000)
ARGON_T_BYPASS = int(os.environ.get("CZ_ARGON_T", 3))
ARGON_M_BYPASS = int(os.environ.get("CZ_ARGON_M_KIB", 64 * 1024))
FAR_INDEX = 10_000
MAX_INPUTS = MAX_OUTPUTS = 500   # plenty for real payments, even big batches           # change/self beyond this: warn, a wallet won't look that far


CAP_DAY_S = 20 * 3600


def _boot_id() -> str:
    """Changes on every boot (Linux); one per process elsewhere."""
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return _PROCESS_BOOT


def _boot_clock() -> float:
    """Seconds since boot, counting suspend; not set by any clock or time server."""
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError):
        return time.monotonic()


_PROCESS_BOOT = os.urandom(8).hex()


class SignerError(Exception):
    pass


class Locked(SignerError):
    pass


def network_is_up() -> bool:
    """True if the device could be online: Wi-Fi radio unblocked, or any
    non-loopback interface up. Errs on the side of "online" so the spend
    cap applies whenever in doubt. Read straight from sysfs."""
    force = os.environ.get("CZ_FORCE_ONLINE")
    if force is not None:
        return force == "1"
    for d in glob.glob("/sys/class/rfkill/rfkill*"):
        try:
            with open(f"{d}/type") as f:
                kind = f.read().strip()
            with open(f"{d}/soft") as f:
                soft = f.read().strip()
            with open(f"{d}/hard") as f:
                hard = f.read().strip()
        except OSError:
            continue
        if kind == "wlan" and soft == "0" and hard == "0":
            return True
    for p in glob.glob("/sys/class/net/*/operstate"):
        name = p.split("/")[-2]
        if name == "lo":
            continue
        try:
            with open(p) as f:
                if f.read().strip() in ("up", "unknown", "dormant"):
                    return True
        except OSError:
            continue
    return False


def estimate_vsize(n_in: int, n_out: int) -> float:
    """P2WPKH inputs and outputs (all this wallet makes)."""
    return 10.5 + 68.0 * n_in + 31.0 * n_out


SEEDVAULT_MAX = 20


class Signer:
    def __init__(self, directory: str, auto_lock_s: int = 120):
        self.dir = directory
        from .hw.atecc import find_chip, open_chip
        self.vault = Vault(directory, chip_factory=open_chip, chip_finder=find_chip)
        self.auto_lock_s = auto_lock_s
        self._root: bip32.HDKey | None = None
        self._network: str | None = None
        self._last_use = 0.0
        self._pending: dict[str, dict] = {}     # digest -> summary
        self._duress = False
        self._registry: list[ms.Policy] = []
        self._wipe_set = False
        self._game: str | None = None           # the game PIN's mode, if one is set
        self._login: dict | None = None         # a login waiting out its countdown
        self._main: bip32.HDKey | None = None   # the main seed's key while a temporary one is in use
        self._temp: dict | None = None          # {"secret", "passphrase", "label"} of that one
        self.cap_path = os.path.join(directory, "cap.json")
        self.policy_path = os.path.join(directory, "policy.json")

    # ---------------------------------------------------------- lifecycle
    def status(self) -> dict:
        self._expire()
        st = {"has_seed": self.vault.exists(), "unlocked": self._root is not None,
              "online": network_is_up(), "cap": self._cap_state()}
        if st["has_seed"]:
            st.update(self.vault.info())
        if st["unlocked"]:
            st["duress"] = self._duress
            st["wipe_pin"] = self._wipe_set
            st["game_pin"] = self._game
            if self._temp is not None:
                st["temporary"] = {"label": self._temp["label"],
                                   "fingerprint": seedlib.fingerprint(self._root)}
        st["quick_hours"] = self._quick_hours()
        st["lock_after"] = self.lock_after()
        st["screen_sleep"] = self.screen_sleep()
        st["countdown_s"] = self.countdown_s()
        st["policy"] = spolicy.public(spolicy.load(self.policy_path))
        return st

    def setup(self, pin: str, mnemonic: str, network: str, passphrase: str = "",
              store_passphrase: bool = False, max_tries: int = 10,
              use_chip: bool | str = False) -> dict:
        if self.vault.exists():
            raise SignerError("a seed already exists; wipe first")
        if network not in NETWORKS:
            raise SignerError("unknown network")
        if seedlib.is_xprv(mnemonic):              # an imported master key, no words
            try:
                mnemonic = seedlib.check_xprv(mnemonic, network)
            except ValueError as e:
                raise SignerError(str(e))
            passphrase, store_passphrase = "", True
        else:
            mnemonic = seedlib.normalize(mnemonic)
            if not seedlib.is_valid(mnemonic):
                raise SignerError("invalid mnemonic")
        chip_slot, blank = None, None
        if use_chip not in (True, False, "blank"):
            raise SignerError("bad use_chip")
        if use_chip == "blank":                    # PERMANENT for the chip (the screen said so)
            blank = self._blank_chip(allow_guard=self.vault.setup_resumable())
            if blank is None:
                raise SignerError("no blank chip found")
        elif use_chip:
            from .hw.atecc import open_chip
            _, st = open_chip()
            if st.get("state") != "ready":
                raise SignerError("no usable secure chip found")
            chip_slot = st["slot"]
        self.vault.create(pin, mnemonic, network,
                          passphrase if store_passphrase else None, max_tries, chip_slot,
                          blank_chip=blank)
        return self._open(self.vault.unlock(pin), passphrase)

    def unlock(self, pin: str, passphrase: str | None = None) -> dict:
        """Check the PIN. With a login countdown set, the wallet doesn't open
        yet: {"countdown": seconds} comes back, and only finish_login (called
        on the signer's own screen once the time is up) opens it."""
        try:
            u = self.vault.unlock(pin, login=True)
        except WipePinUsed:
            self.wipe_all()
            raise
        except GamePinUsed as g:
            if g.wiped:
                self.wipe_all()              # game+wipe: everything goes, then the game
            raise
        except Wiped:
            self.wipe_all()                  # too many wrong PINs: everything goes
            raise
        wait = self.countdown_s()
        if wait:
            self.lock()
            self._login = {"u": u, "pp": passphrase, "ready": _boot_clock() + wait,
                           "boot": _boot_id()}
            return {"countdown": wait}
        return self._open(u, passphrase)

    def login_wait(self) -> int:
        """Seconds left on the login countdown (0 = ready), or -1 if none."""
        if not self._login:
            return -1
        if self._login["boot"] != _boot_id():
            self._login = None
            return -1
        return max(0, int(self._login["ready"] - _boot_clock() + 0.999))

    def finish_login(self) -> dict:
        left = self.login_wait()
        if left < 0:
            raise SignerError("no login is waiting")
        if left > 0:
            raise SignerError(f"countdown: {left} s left")
        login, self._login = self._login, None
        return self._open(login["u"], login["pp"])

    def cancel_login(self) -> None:
        self._login = None

    def _open(self, u, passphrase) -> dict:
        pp = u.passphrase if u.passphrase is not None else (passphrase or "")
        network = self.vault.info()["network"]
        self._root = seedlib.root_key(u.mnemonic, pp, network)
        self._main, self._temp = None, None
        self._seed_tag = hashlib.sha256(u.mnemonic.encode()).digest()
        self._network = network
        self._duress = u.duress_set
        self._wipe_set = u.wipe_set
        self._game = u.game
        self._load_registry()
        self._load_rules()
        self._touch()
        return self.public_info()

    def lock(self) -> None:
        self._payjoin = None
        self._root = None
        self._main = None
        self._temp = None
        self._duress = False
        self._wipe_set = False
        self._game = None
        self._registry = []
        self._rules = {}
        self._pending.clear()

    # -------------------------------------------------------- secure chip
    def chip_status(self) -> dict:
        """What's plugged in, and whether the vault uses it. No PIN needed:
        the UI shows this in the status bar. With the seed on a chip, the
        main status is that chip's (wherever it sits), or "absent"."""
        from .hw.atecc import open_chip, serial_tag
        chip, st = open_chip()
        st = dict(st)
        tag = self.vault.chip_tag() if self.vault.exists() else None
        st["in_use"] = tag is not None
        rel = self.vault.released_chips()                               # unbound: set up again
        st["setup_pending"] = os.path.exists(self.vault.pending_path)   # a setup cut short
        tags = [hashlib.sha256(bytes.fromhex(f["serial"])).hexdigest()[:16]
                for f in st.get("found", []) or [st] if f.get("serial")]
        try:                    # only if this card's record still drives the chip (no try spent)
            st["chip_released"] = any(t in rel and self.vault.released_usable(t) for t in tags)
        except Exception:  # noqa: BLE001 - not answering: don't offer it
            st["chip_released"] = False
        if tag is not None:
            st["blank_chip"] = bool(self.vault.info().get("blank_chip"))
            mine = [f for f in st.get("found", []) if f.get("serial")
                    and hashlib.sha256(bytes.fromhex(f["serial"])).hexdigest()[:16] == tag]
            if mine:
                st.update({k: v for k, v in mine[0].items() if k != "found"})
            elif not (chip is not None and serial_tag(chip) == tag):
                st.update(state="absent", serial=None)
        return st

    def _blank_chip(self, allow_guard: bool = False):
        """The blank ATECC608 to set up (the simulator with CZ_SE=sim-blank).
        allow_guard: also one already locked by Insert Coin (a setup cut short)."""
        from .hw import atecc
        states = ("blank", "guard") if allow_guard else ("blank",)
        if os.environ.get("CZ_SE") == "sim-blank":
            chip, st = atecc.open_chip()
            return chip if st.get("state") in states else None
        for c, st in atecc.scan_chips():
            if st.get("state") in states:
                return c
        return None

    def setup_blank_chip(self, pin: str) -> dict:
        """PERMANENT for the chip: lock a blank ATECC608 as this seed's PIN
        guard (core/vault.py bind_blank_chip). Run again after a power cut
        with the same PIN, it carries on."""
        from .hw import blank_chip
        chip = self._blank_chip(allow_guard=self.vault.setup_resumable())
        if chip is None:
            raise SignerError("no blank chip found")
        try:
            self.vault.bind_blank_chip(pin, chip)
        except blank_chip.NotThisChip:
            raise SignerError("That chip is bound to another card (or another copy of "
                              "this one) now. No try was used.")
        self._duress = self._wipe_set = False
        self._game = None
        return self.chip_status()

    def chip_present(self) -> bool | None:
        """For LOCK IF PULLED on a blank chip: is the seed's chip still
        connected? None when the seed isn't on a blank chip or the wallet is
        locked (nothing to watch). No PIN, no try: one wake of the chip."""
        from .hw.atecc import chip_answers
        if self._root is None or not self.vault.exists() or not self.vault.info().get("blank_chip"):
            return None
        return chip_answers(self.vault.chip_tag())

    def chip_tries(self) -> dict:
        """The blank chip's own count: wrong PINs since the last right one,
        and tries left before it refuses for good. No PIN needed."""
        from .vault import ChipUsedUp
        try:
            wrong, left = self.vault.chip_tries()
        except ChipUsedUp:
            return {"wrong": None, "left": 0, "ended": True}
        return {"wrong": wrong, "left": left, "ended": False}

    def use_up_chip(self, pin: str) -> dict:
        """TEST CHIP: wrong PINs into the chip until it refuses for good,
        then the right PIN, which must be refused too. Ends this wallet:
        WIPE and restore (or set up a new chip) afterwards."""
        n = self.vault.use_up_chip(pin)
        self.lock()
        return {"wrong_pins": n}

    def wipe_used_up(self) -> None:
        """Start again when the seed's chip can't open it any more (used up
        or ended). No PIN: none can be proven. Refused while it still can."""
        from .vault import ChipMissing, ChipUsedUp
        if not (self.vault.exists() and self.vault.info().get("blank_chip")):
            raise SignerError("the seed isn't on a blank chip")
        try:
            left = self.vault.chip_tries()[1]
        except ChipUsedUp:
            left = 0
        except ChipMissing:
            raise SignerError("plug the chip in first")
        if left:
            raise SignerError("the chip still works: use WIPE with your PIN")
        self.wipe_all()

    def chip_dry_run(self) -> dict:
        """Read a blank chip and say what the setup would write: reads
        only, nothing is written or locked (docs/BLANK_CHIP.md, step 5).
        No PIN needed. The full plan also goes to the journal (a test
        card's boot log) so it can be checked byte for byte."""
        import sys
        from .hw import atecc, atecc_layout as L, blank_chip
        chip = None
        if os.environ.get("CZ_SE") == "sim-blank":
            chip = atecc.open_chip()[0]
        else:
            for c, st in atecc.scan_chips():
                if st.get("state") == "blank":
                    chip = c
                    break
        if chip is None:
            return {"ok": False, "lines": ["No blank chip found.", "",
                                           "Plug it in, then RESCAN."]}
        current, planned, problems = blank_chip.plan(chip)
        changed = [i for i in range(128) if current[i] != planned[i]]
        print(f"chip: dry run: current {current.hex()}", file=sys.stderr, flush=True)
        print(f"chip: dry run: planned {planned.hex()}", file=sys.stderr, flush=True)
        print(f"chip: dry run: would change bytes {changed}; problems {problems}",
              file=sys.stderr, flush=True)
        rev = current[4:8].hex()
        lines = [f"Chip: ATECC608 rev {rev[-4:]}.",
                 f"SN {current[0:4].hex()}{current[8:13].hex()}",
                 "Config and data: unlocked." if current[86:88] == b"\x55\x55"
                 else "ALREADY LOCKED.", ""]
        if problems:
            lines += ["SETUP WOULD STOP:"] + [p[:30] for p in problems]
        else:
            lines += [f"Would write {len(changed)} config bytes:",
                      "I2C address stays 0x60,",
                      f"try limit {L.TRY_LIMIT} wrong PINs,",
                      "a secret only the right PIN",
                      "reads, paired to this device.",
                      "", "Then it would lock the chip:",
                      "PERMANENT.", "", "This was a dry run:",
                      "nothing was written."]
        return {"ok": not problems, "lines": lines, "changed": changed}

    def chip_entropy(self) -> bytes:
        """Random bytes from the secure chip, if one is connected (else b"")."""
        from .hw.atecc import chip_entropy
        return chip_entropy()

    def bind_chip(self, pin: str) -> dict:
        from .hw.atecc import open_chip
        _, st = open_chip()
        if st.get("state") != "ready":
            raise SignerError("no usable secure chip found")
        self.vault.bind_chip(pin, st["slot"])
        self._duress = False
        return self.chip_status()

    def unbind_chip(self, pin: str) -> dict:
        """UNBIND CHIP: the seed goes back to the PIN alone. A blank chip is
        released (this card can SET UP CHIP with it again); the M5 chip is
        simply no longer used."""
        done = self.vault.unbind_chip(pin)
        self._duress = False
        return dict(self.chip_status(), **(done or {}))

    def destroy_chip(self, pin: str) -> dict:
        """DESTROY CHIP (the screens asked twice): the blank chip can never be
        used again, by any wallet. Bound to the seed: the seed goes back to
        the PIN alone first. Unbound by this card: just ended."""
        if self.vault.exists() and self.vault.info().get("blank_chip"):
            done = self.vault.unbind_chip(pin, destroy=True) or {"destroyed": True}
        elif self.vault.released_chips():
            if self.vault.exists():
                self.vault.unlock(pin)              # proves the PIN (and counts a try)
            self.vault.destroy_released_chip()      # not reached: raises, nothing claimed
            done = {"destroyed": True}
        else:
            raise SignerError("no blank chip to destroy")
        self._duress = False
        return dict(self.chip_status(), **done)

    # ------------------------------------------------------------- duress
    def set_duress(self, pin: str, duress_pin: str, erase_real: bool = False) -> None:
        """The duress PIN opens a fresh decoy wallet (put a little in it so
        it looks real). With erase_real, using it also destroys this seed."""
        self.vault.set_duress(pin, duress_pin, seedlib.new_mnemonic(12), erase_real)
        self._duress = True

    def clear_duress(self, pin: str) -> None:
        self.vault.clear_duress(pin)
        self._duress = False

    def wipe(self, pin: str) -> None:
        self.vault.unlock(pin)          # proves the PIN (and counts a try)
        self.wipe_all()

    def wipe_all(self) -> None:
        """Back to a first boot: the seed and every file the signer keeps
        (spending policy, cap, multisig wallets, account rules, timers)."""
        self.lock()
        self._login = None
        self.vault.wipe()
        for path in glob.glob(os.path.join(self.dir, "*")):
            if os.path.basename(path).startswith("chip-released-"):
                continue                    # an unbound chip outlives the wallet: never touched
            if os.path.isfile(path) and not os.path.islink(path):
                try:
                    size = os.path.getsize(path)
                    with open(path, "r+b") as f:
                        f.write(os.urandom(max(size, 1)))
                        f.flush()
                        os.fsync(f.fileno())
                except OSError:
                    pass
                try:
                    os.remove(path)
                except OSError:
                    pass
        paper = os.path.join(self.dir, "paper")
        if os.path.isdir(paper):
            for path in glob.glob(os.path.join(paper, "*")):
                try:
                    os.remove(path)
                except OSError:
                    pass

    # ------------------------------------------------------------ wipe PIN
    def _is_bypass(self, candidate: str) -> bool:
        b = spolicy.load(self.policy_path)["bypass"]
        return bool(b) and spolicy.check_bypass(b, candidate)

    def set_wipe_pin(self, pin: str, wipe_pin: str) -> None:
        if self._is_bypass(wipe_pin):
            raise SignerError("that PIN is in use")
        self.vault.set_wipe_pin(pin, wipe_pin)
        if self._root is not None:
            self._wipe_set = True

    def clear_wipe_pin(self, pin: str) -> None:
        self.vault.clear_wipe_pin(pin)
        self._wipe_set = False

    # ------------------------------------------------------------ game PIN
    def set_game_pin(self, pin: str, game_pin: str, mode: str) -> None:
        """At unlock, game_pin opens the arcade game instead of the wallet
        (mode "game"), or erases everything first ("game+wipe")."""
        if self._is_bypass(game_pin):
            raise SignerError("that PIN is in use")
        self.vault.set_game_pin(pin, game_pin, mode)
        if self._root is not None:
            self._game = mode

    def clear_game_pin(self, pin: str) -> None:
        self.vault.clear_game_pin(pin)
        self._game = None

    # ----------------------------------------------------- login countdown
    def countdown_s(self) -> int:
        try:
            with open(os.path.join(self.dir, "countdown.json")) as f:
                v = int(json.load(f)["seconds"])
            return v if 0 <= v <= 24 * 3600 else 0
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            return 0

    def set_countdown(self, pin: str, seconds: int) -> int:
        """Any change needs the PIN: shorter would help a thief who knows it,
        longer could lock you out by surprise."""
        if isinstance(seconds, bool) or not isinstance(seconds, int) or \
                not (seconds == 0 or 60 <= seconds <= 24 * 3600):
            raise SignerError("countdown must be 1 minute to 24 hours, or off")
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        _atomic_write(os.path.join(self.dir, "countdown.json"),
                      json.dumps({"seconds": seconds}).encode())
        return seconds

    def change_pin(self, old_pin: str, new_pin: str) -> None:
        if self._is_bypass(new_pin):
            raise SignerError("that PIN is in use")
        self.vault.change_pin(old_pin, new_pin)

    def public_info(self) -> dict:
        root = self._need_root()
        recv, change = seedlib.public_descriptors(root, self._network)
        info = {"fingerprint": seedlib.fingerprint(root), "network": self._network,
                "descriptor": recv, "change_descriptor": change,
                "multisig_key": ms.cosigner_key(root, self._network),
                "multisig_key_tr": ms.cosigner_key(root, self._network, taproot=True)}
        if self._temp is not None:
            info["temporary"] = {"label": self._temp["label"]}
        return info

    # ------------------------------------------------- multisig registry
    # Registered wallets are encrypted with a key derived from the seed, so
    # each seed (real or decoy) sees only its own, and the file reveals nothing.
    def _registry_file(self) -> tuple[str, bytes]:
        key = hmac.new(self._root.secret, b"czwallet-registry-v1", hashlib.sha256).digest()
        name = hashlib.sha256(key).hexdigest()[:16]
        return os.path.join(self.dir, f"ms-{name}.reg"), key

    def _load_registry(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._registry_file()
        self._registry = []
        if os.path.exists(path):
            with open(path, "rb") as f:
                blob = f.read()
            for e in json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], None)):
                self._registry.append(ms.parse_any(e["descriptor"], self._network,
                                                   name=e.get("name", "")))

    def _save_registry(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._registry_file()
        nonce = os.urandom(12)
        data = json.dumps([p.to_dict() for p in self._registry]).encode()
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, data, None))

    # ------------------------------------------------------ account rules
    # Per-account rules, e.g. {"tr:1": "vault"}: a vault-only account can't
    # be spent from while any radio is on. Stored like the registry:
    # encrypted with a key from the seed, so each seed sees only its own.
    RULES = ("vault", "normal")

    def _rules_file(self) -> tuple[str, bytes]:
        key = hmac.new(self._root.secret, b"czwallet-rules-v1", hashlib.sha256).digest()
        name = hashlib.sha256(key).hexdigest()[:16]
        return os.path.join(self.dir, f"rules-{name}.bin"), key

    # ------------------------------------------------ notes & passwords
    def _notes_file(self) -> tuple[str, bytes]:
        key = hmac.new(self._root.secret, b"czwallet-notes-v1", hashlib.sha256).digest()
        name = hashlib.sha256(key).hexdigest()[:16]
        return os.path.join(self.dir, f"notes-{name}.bin"), key

    def _load_notes(self) -> list[dict]:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._notes_file()
        if not os.path.exists(path):
            return []
        with open(path, "rb") as f:
            blob = f.read()
        return json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], None))

    def _save_notes(self, entries: list[dict]) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._notes_file()
        nonce = os.urandom(12)
        data = json.dumps(entries).encode()
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, data, None))

    def notes(self) -> list[dict]:
        """Every note and password (signer screens only: not for the app)."""
        self._need_root()
        return self._load_notes()

    def note_save(self, entry: dict, index: int | None = None) -> list[dict]:
        from . import notes as nl
        self._need_root()
        try:
            e = nl.clean(entry)
        except nl.NoteError as ex:
            raise SignerError(str(ex))
        entries = self._load_notes()
        if index is None:
            if len(entries) >= nl.MAX_ENTRIES:
                raise SignerError(f"no room: {nl.MAX_ENTRIES} entries at most")
            entries.append(e)
        else:
            if not isinstance(index, int) or not 0 <= index < len(entries):
                raise SignerError("no such entry")
            e["made"] = entries[index].get("made", e["made"])
            entries[index] = e
        self._save_notes(entries)
        return entries

    def note_delete(self, index: int) -> list[dict]:
        self._need_root()
        entries = self._load_notes()
        if not isinstance(index, int) or not 0 <= index < len(entries):
            raise SignerError("no such entry")
        del entries[index]
        self._save_notes(entries)
        return entries

    def bip85_password(self, length: int, index: int, kind: str = "base64") -> str:
        from . import notes as nl
        root = self._need_root()
        try:
            return nl.bip85_password(root, length, index, kind)
        except nl.NoteError as e:
            raise SignerError(str(e))

    def _load_rules(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._rules_file()
        self._rules = {}
        if os.path.exists(path):
            with open(path, "rb") as f:
                blob = f.read()
            self._rules = json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], None))

    def account_rules(self) -> dict:
        """{account id: rule} for accounts with a rule (public: no secrets)."""
        self._need_root()
        return dict(self._rules)

    def set_account_rule(self, pin: str, account: str, rule: str) -> dict:
        """PIN needed: a rule protects coins, so only you can loosen it."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self._need_root()
        try:
            account = accts.make_id(*accts.parse(account))
        except accts.AccountError as e:
            raise SignerError(str(e))
        if rule == "normal" and self._rules.get(account) == "vault":
            self._hobbled("turning vault-only off")
        if rule not in self.RULES:
            raise SignerError("unknown rule")
        self._check_same_wallet(pin)
        if rule == "normal":
            self._rules.pop(account, None)
        else:
            self._rules[account] = rule
        path, key = self._rules_file()
        nonce = os.urandom(12)
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, json.dumps(self._rules).encode(),
                                                        None))
        return dict(self._rules)

    # ------------------------------------------------------- card backup
    def backup_tag(self) -> str:
        """Names this seed's backup files (core/backup.py); reveals nothing."""
        from . import backup
        return backup.keys(self._need_root().secret)[1]

    def make_backup(self, app_data: dict) -> dict:
        """Encrypt the app's part plus the signer's (multisig wallets, account
        rules) with a key from the seed. Holds no secrets: safe to ask for."""
        from . import backup
        root = self._need_root()
        if not isinstance(app_data, dict):
            raise SignerError("bad backup data")
        payload = {"v": 1, "made": dt.date.today().isoformat(), "network": self._network,
                   "app": app_data,
                   "signer": {"multisig": [p.to_dict() for p in self._registry],
                              "rules": dict(self._rules),
                              "notes": self._load_notes()}}
        if self._temp is None:                         # the main seed's backup carries its vault
            payload["signer"]["seedvault"] = self._load_seedvault()
        key, tag = backup.keys(root.secret)
        try:
            blob = backup.seal(key, payload)
        except backup.BackupError as e:
            raise SignerError(str(e))
        return {"blob": backup.b64(blob), "tag": tag}

    def open_backup(self, blob_b64: str) -> dict:
        from . import backup
        root = self._need_root()
        try:
            payload = backup.open_sealed(backup.keys(root.secret)[0], backup.unb64(blob_b64))
        except (backup.BackupError, ValueError) as e:
            raise SignerError(str(e))
        if payload.get("network") != self._network:
            raise SignerError(f"that backup is for {payload.get('network')}, "
                              f"this wallet is on {self._network}")
        return payload

    def apply_backup(self, payload: dict) -> dict:
        """Merge the signer's part: multisig wallets (each re-checked, must
        include this device's key), vault-only rules and notes & passwords.
        Only ever adds; a restore can't loosen a rule or change a note."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        sig = payload.get("signer", {})
        added, skipped = 0, 0
        for e in sig.get("multisig", []):
            try:
                self.register_multisig(e["descriptor"], e.get("name", ""))
                added += 1
            except Exception:  # noqa: BLE001 - one bad entry doesn't stop the rest
                skipped += 1
        for acct, rule in sig.get("rules", {}).items():
            try:
                acct = accts.make_id(*accts.parse(acct))
            except accts.AccountError:
                continue
            if rule == "vault":
                self._rules[acct] = "vault"
        path, key = self._rules_file()
        nonce = os.urandom(12)
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, json.dumps(self._rules).encode(),
                                                        None))
        from . import notes as nl
        theirs = sig.get("notes", [])
        notes_added = 0
        if isinstance(theirs, list) and theirs:
            merged, notes_added = nl.merge(self._load_notes(), theirs)
            if notes_added:
                self._save_notes(merged)
        vault_added = 0
        theirs = sig.get("seedvault", [])
        if self._temp is None and isinstance(theirs, list) and theirs:
            mine = self._load_seedvault()
            have = {e["fp"] for e in mine}
            for e in theirs:
                try:
                    e = self._vault_entry(e.get("secret", ""), e.get("passphrase", ""),
                                          e.get("label", ""), e.get("made"))
                except (SignerError, AttributeError):
                    continue
                if e["fp"] not in have and len(mine) < SEEDVAULT_MAX:
                    mine.append(e)
                    have.add(e["fp"])
                    vault_added += 1
            if vault_added:
                self._save_seedvault(mine)
        return {"multisig": added, "skipped": skipped, "rules": dict(self._rules),
                "notes": notes_added, "seedvault": vault_added}

    def _check_same_wallet(self, pin: str):
        """The PIN of the wallet that's open, not just any working PIN: the
        duress PIN mustn't approve changes to (or exports from) the real
        wallet, and the real PIN not in the decoy."""
        u = self.vault.check_pin(pin)
        if hashlib.sha256(u.mnemonic.encode()).digest() != getattr(self, "_seed_tag", b""):
            raise SignerError("wrong PIN for this wallet")
        return u

    def _policy_info(self, p: ms.Policy) -> dict:
        info = {"id": p.id, "name": p.label, "k": p.k, "n": p.n, "kind": p.kind,
                "descriptor": p.descriptor, "cosigners": p.cosigners, "taproot": p.taproot}
        if p.kind == "inherit":
            mine = self._root.my_fingerprint.hex()
            info["delay"] = p.delay
            info["role"] = "owner" if p.cosigners[0] == mine else "heir"
        return info

    def list_multisig(self) -> list[dict]:
        self._need_root()
        return [self._policy_info(p) for p in self._registry]

    def check_multisig(self, descriptor: str) -> dict:
        """Validate without saving (for the confirm screen)."""
        root = self._need_root()
        p = ms.parse_any(descriptor, self._network, ms.my_keys(root, self._network), root=root)
        return self._policy_info(p)

    def register_multisig(self, descriptor: str, name: str = "") -> dict:
        root = self._need_root()
        p = ms.parse_any(descriptor, self._network, ms.my_keys(root, self._network),
                         name=name.strip()[:24], root=root)
        self._registry = [q for q in self._registry if q.id != p.id] + [p]
        self._save_registry()
        self._touch()
        return self._policy_info(p)

    def remove_multisig(self, wallet_id: str) -> None:
        self._need_root()
        self._registry = [q for q in self._registry if q.id != wallet_id]
        self._save_registry()

    def check_pin(self, pin: str) -> bool:
        """Proves the PIN (and counts a try) without revealing anything."""
        self.vault.unlock(pin)
        return True

    def reveal_words(self, pin: str) -> str:
        """For the backup screen. Needs the PIN again even when unlocked.
        For a wallet imported from an xprv, that key (there are no words)."""
        self._hobbled("showing the seed")
        mnemonic, _ = self.vault.unlock(pin)
        if self._temp is not None:                    # the PIN is still the device's
            return self._temp["secret"]
        return mnemonic

    # ----------------------------------------- temporary seeds, seed vault
    # TEMPORARY SEED: another seed (or xprv) used until LOCK, without touching
    # the stored one. The PIN stays the device's; the main key waits in
    # memory and comes back with main_seed(). SEED VAULT: extra seeds kept
    # encrypted with a key from the main seed, to switch to in two clicks.
    # Signer screens only (the app never sees a secret), and not while a
    # spending policy is locked: loading the main seed as a "temporary" one
    # would walk around the policy.
    def _check_secret(self, secret: str, passphrase: str) -> tuple[str, str]:
        if not isinstance(secret, str) or not isinstance(passphrase, str) or len(passphrase) > 100:
            raise SignerError("bad seed")
        if seedlib.is_xprv(secret):
            try:
                return seedlib.check_xprv(secret, self._network), ""
            except ValueError as e:
                raise SignerError(str(e))
        m = seedlib.normalize(secret)
        if not seedlib.is_valid(m):
            raise SignerError("not a valid seed")
        return m, passphrase

    def _main_key(self) -> bip32.HDKey:
        self._need_root()
        return self._main if self._main is not None else self._root

    def use_temporary(self, secret: str, passphrase: str = "", label: str = "") -> dict:
        self._need_root()
        self._hobbled("temporary seeds")
        secret, passphrase = self._check_secret(secret, passphrase)
        root = seedlib.root_key(secret, passphrase, self._network)
        main = self._main_key()
        if root.my_fingerprint == main.my_fingerprint:
            return self.main_seed()                    # that's the main seed: just go back
        self._main = main
        self._root = root
        self._temp = {"secret": secret, "passphrase": passphrase,
                      "label": str(label)[:16] or seedlib.fingerprint(root).upper()}
        self._pending.clear()
        self._load_registry()
        self._load_rules()
        self._touch()
        return self.public_info()

    def main_seed(self) -> dict:
        """Back to the stored seed (also what LOCK and the next unlock do)."""
        self._need_root()
        if self._main is not None:
            self._root, self._main, self._temp = self._main, None, None
            self._pending.clear()
            self._load_registry()
            self._load_rules()
        self._touch()
        return self.public_info()

    def _seedvault_file(self) -> tuple[str, bytes]:
        key = hmac.new(self._main_key().secret, b"czwallet-seedvault-v1", hashlib.sha256).digest()
        name = hashlib.sha256(key).hexdigest()[:16]
        return os.path.join(self.dir, f"sv-{name}.bin"), key

    def _load_seedvault(self) -> list[dict]:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._seedvault_file()
        if not os.path.exists(path):
            return []
        with open(path, "rb") as f:
            blob = f.read()
        return json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], None))

    def _save_seedvault(self, entries: list[dict]) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._seedvault_file()
        nonce = os.urandom(12)
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, json.dumps(entries).encode(), None))

    def _vault_entry(self, secret, passphrase, label, made=None) -> dict:
        secret, passphrase = self._check_secret(secret, passphrase)
        fp = seedlib.fingerprint(seedlib.root_key(secret, passphrase, self._network))
        return {"secret": secret, "passphrase": passphrase,
                "label": (str(label).strip()[:16] or fp.upper()), "fp": fp,
                "made": made if isinstance(made, int) else int(time.time())}

    def seedvault(self) -> list[dict]:
        """What's in the vault, without the secrets (signer screens only)."""
        self._need_root()
        self._hobbled("the seed vault")
        out = []
        for e in self._load_seedvault():
            kind = "XPRV" if seedlib.is_xprv(e["secret"]) else f"{len(e['secret'].split())}W"
            out.append({"label": e["label"], "fp": e["fp"], "kind": kind,
                        "passphrase": bool(e["passphrase"]), "made": e["made"],
                        "active": self._temp is not None and
                        seedlib.fingerprint(self._root) == e["fp"]})
        return out

    def seedvault_add(self, secret: str, passphrase: str = "", label: str = "") -> list[dict]:
        self._need_root()
        self._hobbled("the seed vault")
        e = self._vault_entry(secret, passphrase, label)
        if e["fp"] == self._main_key().my_fingerprint.hex():
            raise SignerError("that's your main seed")
        entries = self._load_seedvault()
        if any(x["fp"] == e["fp"] for x in entries):
            raise SignerError("already in the vault")
        if len(entries) >= SEEDVAULT_MAX:
            raise SignerError(f"the vault is full ({SEEDVAULT_MAX})")
        entries.append(e)
        self._save_seedvault(entries)
        return self.seedvault()

    def seedvault_use(self, index: int) -> dict:
        self._need_root()
        entries = self._load_seedvault()
        if not isinstance(index, int) or not 0 <= index < len(entries):
            raise SignerError("no such seed")
        e = entries[index]
        return self.use_temporary(e["secret"], e["passphrase"], e["label"])

    def seedvault_words(self, index: int) -> str:
        """A vault entry's words (no passphrase), e.g. to become CO-SIGN key C."""
        self._need_root()
        self._hobbled("the seed vault")
        entries = self._load_seedvault()
        if not isinstance(index, int) or not 0 <= index < len(entries):
            raise SignerError("no such seed")
        e = entries[index]
        if seedlib.is_xprv(e["secret"]) or e["passphrase"]:
            raise SignerError("needs plain seed words (no passphrase)")
        return e["secret"]

    def seedvault_rename(self, index: int, label: str) -> list[dict]:
        self._need_root()
        entries = self._load_seedvault()
        if not isinstance(index, int) or not 0 <= index < len(entries) or not str(label).strip():
            raise SignerError("no such seed")
        entries[index]["label"] = str(label).strip()[:16]
        self._save_seedvault(entries)
        if self._temp is not None and seedlib.fingerprint(self._root) == entries[index]["fp"]:
            self._temp["label"] = entries[index]["label"]
        return self.seedvault()

    def seedvault_delete(self, index: int) -> list[dict]:
        self._need_root()
        entries = self._load_seedvault()
        if not isinstance(index, int) or not 0 <= index < len(entries):
            raise SignerError("no such seed")
        del entries[index]
        self._save_seedvault(entries)
        return self.seedvault()

    def temporary_secret(self) -> tuple[str, str] | None:
        """The temporary seed in use (to save it to the vault from its screen)."""
        self._need_root()
        return (self._temp["secret"], self._temp["passphrase"]) if self._temp else None

    # ------------------------------------------------------- key teleport
    # KEY TELEPORT (core/teleport.py, COLDCARD's protocol). The receiver's
    # one-time key waits here, encrypted with the main seed, until a package
    # opens with it (or a new one is asked for). Signer screens only.
    def _kt_file(self) -> tuple[str, bytes]:
        key = hmac.new(self._main_key().secret, b"czwallet-teleport-v1", hashlib.sha256).digest()
        name = hashlib.sha256(key).hexdigest()[:16]
        return os.path.join(self.dir, f"kt-{name}.bin"), key

    def kt_rx_key(self, new: bool = False, make: bool = True) -> bytes | None:
        """The waiting receive key: made (and kept) when there's none or new=True."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from . import teleport as kt
        self._need_root()
        self._hobbled("receiving secrets")
        path, key = self._kt_file()
        if os.path.exists(path) and not new:
            with open(path, "rb") as f:
                blob = f.read()
            return AESGCM(key).decrypt(blob[:12], blob[12:], None)
        if not make:
            return None
        k = kt.new_secret()
        nonce = os.urandom(12)
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, k, None))
        return k

    def kt_rx_done(self) -> None:
        """A package opened: that receive key is never used again."""
        self._need_root()
        path, _ = self._kt_file()
        if os.path.exists(path):
            os.remove(path)

    def teleport_secret(self, pin: str) -> tuple[bytes, str]:
        """The seed in use, in COLDCARD's encoding, after the PIN. With a
        passphrase it goes as the master xprv it makes (as COLDCARD does).
        The duress PIN gets the decoy's words, as SHOW SEED WORDS does:
        never the open wallet's key."""
        from . import teleport as kt
        self._hobbled("showing the seed")
        u = self.vault.unlock(pin)                     # counts a try
        root = self._need_root()
        if hashlib.sha256(u.mnemonic.encode()).digest() != getattr(self, "_seed_tag", b""):
            return kt.encode_secret(u.mnemonic), seedlib.fingerprint(
                seedlib.root_key(u.mnemonic, "", self._network))      # the decoy, as it is
        if self._temp is not None:
            secret, pp = self._temp["secret"], self._temp["passphrase"]
        else:
            secret, pp = u.mnemonic, ""
        fp = seedlib.fingerprint(root)
        if seedlib.fingerprint(seedlib.root_key(secret, pp, self._network)) == fp and not pp:
            return kt.encode_secret(secret), fp
        if seedlib.fingerprint(seedlib.root_key(secret, "", self._network)) == fp:
            return kt.encode_secret(secret), fp
        return b"\x01" + root.chain_code + root.key.secret, fp

    def seedvault_secret(self, index: int, pin: str) -> tuple[bytes, str, str]:
        """(encoded, fingerprint, label) of a seed vault entry, for teleport.
        Needs the open wallet's PIN, like sending the seed in use."""
        from . import teleport as kt
        self._need_root()
        self._hobbled("the seed vault")
        self._check_same_wallet(pin)
        entries = self._load_seedvault()
        if not isinstance(index, int) or not 0 <= index < len(entries):
            raise SignerError("no such seed")
        e = entries[index]
        if e["passphrase"]:
            r = seedlib.root_key(e["secret"], e["passphrase"], self._network)
            enc = b"\x01" + r.chain_code + r.key.secret
        else:
            enc = kt.encode_secret(e["secret"])
        return enc, e["fp"], e["label"]

    def _ms_keys(self, pol) -> list[tuple[str, str, bip32.HDKey]]:
        """(fingerprint, path, xpub) of every key in a registered wallet."""
        import re
        out = []
        for fp, path, xk in re.findall(r"\[([0-9a-fA-F]{8})((?:/\d+[hH']?)*)\]([1-9A-HJ-NP-Za-km-z]{100,120})",
                                       pol.descriptor):
            out.append((fp.lower(), path, bip32.HDKey.from_string(xk)))
        return out

    def _my_ms_key(self, pol) -> bip32.HDKey | None:
        mine = self._root.my_fingerprint.hex()
        for fp, path, xk in self._ms_keys(pol):
            if fp == mine:
                k = self._root.derive("m" + path)
                if k.to_public().key.sec() == xk.key.sec():
                    return k
        return None

    def kt_ms_candidates(self, nonce: int) -> list[tuple[str, bytes, bytes]]:
        """For an E package: (sender fingerprint, my private key, his pubkey)
        for every other co-signer of every registered wallet."""
        from . import teleport as kt
        self._need_root()
        out = []
        for pol in self._registry:
            me = self._my_ms_key(pol)
            if me is None:
                continue
            mine = kt.ms_child_secret(me, nonce)
            for fp, _, xk in self._ms_keys(pol):
                if fp != self._root.my_fingerprint.hex():
                    out.append((fp, mine, kt.ms_child_pubkey(xk, nonce)))
        return out

    def kt_ms_target(self, wallet_id: str, fingerprint: str, nonce: int) -> tuple[bytes, bytes]:
        """(my private key, his pubkey) to send a PSBT to one co-signer."""
        from . import teleport as kt
        self._need_root()
        pol = next((p for p in self._registry if p.id == wallet_id), None)
        me = pol and self._my_ms_key(pol)
        if not me:
            raise SignerError("not a wallet this device is part of")
        his = [xk for fp, _, xk in self._ms_keys(pol) if fp == fingerprint.lower()]
        if len(his) != 1 or fingerprint.lower() == self._root.my_fingerprint.hex():
            raise SignerError("no such co-signer")
        return kt.ms_child_secret(me, nonce), kt.ms_child_pubkey(his[0], nonce)

    def ms_cosigners(self, wallet_id: str) -> list[str]:
        self._need_root()
        pol = next((p for p in self._registry if p.id == wallet_id), None)
        if pol is None:
            raise SignerError("unknown wallet")
        return [fp for fp, _, _ in self._ms_keys(pol)]

    # ------------------------------------------------------------ co-sign
    # CO-SIGN (COLDCARD's CCC): a second key, C, kept here with its own
    # spending rules. In a 2-of-3 wallet of A (this seed), C and B (a backup
    # key kept elsewhere), the device signs with A as always and adds C's
    # signature only when the payment fits C's rules: inside the rules one
    # device spends alone; past them it takes B. The rules can't be seen,
    # changed or removed without C's seed words (not the PIN): someone who
    # forces the PIN out of you still meets the limits.
    def _cc_file(self) -> tuple[str, bytes]:
        key = hmac.new(self._main_key().secret, b"czwallet-cosign-v1", hashlib.sha256).digest()
        return os.path.join(self.dir, f"cc-{hashlib.sha256(key).hexdigest()[:16]}.bin"), key

    def _load_cc(self) -> dict | None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._cc_file()
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            blob = f.read()
        return json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], None))

    def _save_cc(self, cc: dict | None) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path, key = self._cc_file()
        if cc is None:
            if os.path.exists(path):
                os.remove(path)
            return
        nonce = os.urandom(12)
        _atomic_write(path, nonce + AESGCM(key).encrypt(nonce, json.dumps(cc).encode(), None))

    def _cc_root(self, cc: dict) -> bip32.HDKey:
        return seedlib.root_key(cc["secret"], "", self._network)

    def cosign_status(self) -> dict:
        """Public only: is it on, and key C's fingerprint and multisig key."""
        self._need_root()
        cc = self._load_cc()
        if not cc:
            return {"on": False}
        root = self._cc_root(cc)
        return {"on": True, "fingerprint": seedlib.fingerprint(root),
                "key": ms.cosigner_key(root, self._network)}

    def cosign_setup(self, secret: str, rules: dict) -> dict:
        self._need_root()
        if self._load_cc():
            raise SignerError("co-sign is already set up")
        m = seedlib.normalize(secret) if isinstance(secret, str) else ""
        if not seedlib.is_valid(m):
            raise SignerError("key C must be valid seed words")
        if seedlib.fingerprint(seedlib.root_key(m, "", self._network)) == \
                self._main_key().my_fingerprint.hex():
            raise SignerError("key C can't be your main seed")
        p = {k: v for k, v in spolicy.DEFAULT.items()}
        try:
            for field, value in (rules or {}).items():
                p = spolicy.change(p, field, value, self._check_address)
        except spolicy.PolicyError as e:
            raise SignerError(str(e))
        p["state"] = {}
        self._save_cc({"secret": m, "rules": p})
        return self.cosign_status()

    _cc_fails = 0

    def _cc_words(self, words: str) -> dict:
        """Proof of key C: its seed words. Three wrong tries lock the signer."""
        self._need_root()
        cc = self._load_cc()
        if not cc:
            raise SignerError("co-sign isn't set up")
        if not isinstance(words, str) or not hmac.compare_digest(
                seedlib.normalize(words).encode(), cc["secret"].encode()):
            Signer._cc_fails += 1
            if Signer._cc_fails >= 3:
                Signer._cc_fails = 0
                self.lock()
                raise SignerError("wrong key C words 3 times: locked")
            raise SignerError("those aren't key C's words")
        Signer._cc_fails = 0
        return cc

    def cosign_rules(self, words: str) -> dict:
        return spolicy.public(dict(self._cc_words(words)["rules"], bypass=None, totp=None))

    def cosign_change(self, words: str, field: str, value) -> dict:
        cc = self._cc_words(words)
        try:
            state = cc["rules"].get("state", {})
            cc["rules"] = spolicy.change(cc["rules"], field, value, self._check_address)
            cc["rules"]["state"] = state
        except spolicy.PolicyError as e:
            raise SignerError(str(e))
        self._save_cc(cc)
        return spolicy.public(dict(cc["rules"], bypass=None, totp=None))

    def cosign_remove(self, words: str) -> None:
        """Forget key C (its words still sign anywhere; wallets stay registered)."""
        self._cc_words(words)
        self._save_cc(None)

    def _cc_judge(self, wallet, sends, spend, fee, fee_rate, outpoints) -> dict | None:
        """For a multisig wallet that has key C: would C sign this, and why not."""
        if wallet is None or isinstance(wallet, str):
            return None
        cc = self._load_cc()
        if not cc:
            return None
        cfp = seedlib.fingerprint(self._cc_root(cc))
        if cfp not in [fp for fp, _, _ in self._ms_keys(wallet)]:
            return None
        rules = dict(cc["rules"], bypass=None, totp=None)
        st = self._policy_day(rules)
        added, replaced = self._cost(st, outpoints, spend + fee)
        why, _ = spolicy.check(rules, sends, spend, fee, fee_rate, time.time(), st["spent"],
                               st.get("last_sign"), day_cost=added, replaces=bool(replaced))
        return {"will": not why, "why": why[0] if why else "", "fingerprint": cfp,
                "cc": cc, "state": st, "added": added, "replaced": replaced}

    # ------------------------------------------------------ spending policy
    def _policy_day(self, rules: dict) -> dict:
        """Today's total for PER DAY: the same day rules as the online cap
        (a clock change alone can't start a new day within one boot)."""
        st = dict(rules.get("state") or {})
        today = dt.date.today().isoformat()
        boot, up = _boot_id(), _boot_clock()
        st.setdefault("spent", 0)
        st.setdefault("signed", [])
        if st.get("day") != today:
            same_boot = st.get("boot") == boot
            if not same_boot or up - st.get("reset_at", 0) >= CAP_DAY_S or not st.get("day"):
                st.update(day=today, spent=0, signed=[], boot=boot, reset_at=up)
        return st

    def policy_info(self) -> dict:
        return spolicy.public(spolicy.load(self.policy_path))

    def policy_locked(self) -> bool:
        p = spolicy.load(self.policy_path)
        return bool(p["bypass"]) or p["damaged"]

    def _hobbled(self, what: str = "that") -> None:
        if self.policy_locked():
            raise SignerError(f"spending policy is locked: {what} needs it unlocked "
                              "(BYPASS PIN) first")

    def _check_bypass(self, rules: dict, bypass_pin: str | None) -> None:
        """A locked policy changes only with the bypass PIN. Wrong ones count
        as wrong PINs, so they can't be guessed endlessly."""
        if rules.get("damaged"):
            raise SignerError("the spending policy file is damaged: restore from your "
                              "seed words to start over")
        if not rules["bypass"]:
            return
        if not bypass_pin or not spolicy.check_bypass(rules["bypass"], bypass_pin):
            failed = self.vault._tries() + 1
            info = self.vault.info()
            self.vault._set_tries(failed)
            left = info["max_tries"] - failed
            if left <= 0:
                self.wipe_all()
                raise Wiped("too many wrong PINs; seed erased")
            from .vault import WrongPin
            raise WrongPin(left)

    def _check_address(self, addr):
        from embit.script import address_to_scriptpubkey
        if not isinstance(addr, str) or len(addr) > 100:
            raise SignerError("not an address for this network")
        a = addr.strip()
        from . import silentpay
        if silentpay.is_address(a):                    # allow-list a silent payment address
            try:
                silentpay.decode(a, self._network or self.vault.info()["network"])
            except silentpay.SilentPaymentError:
                raise SignerError("not an address for this network")
            return a.lower()
        try:
            spk = address_to_scriptpubkey(a)
            net = EMBIT_NETS[NETWORKS[self._network or self.vault.info()["network"]][1]]
            if spk.address(net) != a:
                raise ValueError
        except Exception:
            raise SignerError("not an address for this network")
        return a

    def set_policy(self, pin: str, field: str, value, bypass_pin: str | None = None) -> dict:
        rules = spolicy.load(self.policy_path)
        self._check_bypass(rules, bypass_pin)
        try:
            new = spolicy.change(rules, field, value, self._check_address)
        except spolicy.PolicyError as e:
            raise SignerError(str(e))
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        _atomic_write(self.policy_path, json.dumps(new).encode())
        return spolicy.public(new)

    def set_bypass(self, pin: str, new_bypass: str, bypass_pin: str | None = None) -> dict:
        rules = spolicy.load(self.policy_path)
        self._check_bypass(rules, bypass_pin)
        if len(new_bypass) < 4 or new_bypass == pin:
            raise SignerError("bypass PIN must differ from your PIN (4+ characters)")
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        if self.vault.pin_in_use(new_bypass):
            raise SignerError("that PIN is in use")
        rules["bypass"] = spolicy.hash_bypass(new_bypass, ARGON_T_BYPASS, ARGON_M_BYPASS)
        _atomic_write(self.policy_path, json.dumps(rules).encode())
        return spolicy.public(rules)

    def clear_bypass(self, pin: str, bypass_pin: str) -> dict:
        rules = spolicy.load(self.policy_path)
        if not rules["bypass"]:
            return spolicy.public(rules)
        self._check_bypass(rules, bypass_pin)
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        rules["bypass"] = None
        _atomic_write(self.policy_path, json.dumps(rules).encode())
        return spolicy.public(rules)

    def set_totp(self, pin: str, secret: str | None, code: str = "",
                 bypass_pin: str | None = None) -> dict:
        """Turn phone 2FA on (secret plus a current code from the phone, so a
        typo in the setup can't lock you out) or off (secret None)."""
        rules = spolicy.load(self.policy_path)
        self._check_bypass(rules, bypass_pin)
        if secret is not None:
            if not isinstance(secret, str) or not 16 <= len(secret) <= 64:
                raise SignerError("bad 2FA secret")
            try:
                step = spolicy.verify_code(secret, code, 0)
            except spolicy.PolicyError as e:
                raise SignerError(str(e))
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        rules["totp"] = secret
        st = dict(rules.get("state") or {})
        st["last_step"] = step if secret is not None else 0
        rules["state"] = st
        _atomic_write(self.policy_path, json.dumps(rules).encode())
        return spolicy.public(rules)

    # ----------------------------------------------------------- spend cap
    def _cap_state(self) -> dict:
        """Today's cap, spent and signed list. A new day starts the count
        again, but only for a real new day: the date comes from the clock,
        which a spoofed network time server could move, so within one boot a
        reset also needs 20 hours to have passed on the kernel's boot clock
        (which no time server can touch). After a reboot the date decides."""
        try:
            with open(self.cap_path) as f:
                c = json.load(f)
        except FileNotFoundError:
            c = {"cap": 0, "day": "", "spent": 0}
        today = dt.date.today().isoformat()
        boot, up = _boot_id(), _boot_clock()
        if c["day"] != today:
            same_boot = c.get("boot") == boot
            if not same_boot or up - c.get("reset_at", 0) >= CAP_DAY_S or not c["day"]:
                c = {**c, "day": today, "spent": 0, "signed": [], "boot": boot, "reset_at": up}
        c.setdefault("signed", [])
        return c

    @staticmethod
    def _cost(cap: dict, outpoints: set[str], cost: int) -> tuple[int, list]:
        """What this signature adds to today's total. A replacement (RBF)
        spends the same coins as something already signed today, and at most
        one of the two can ever confirm, so the earlier one's cost is credited."""
        replaced = [e for e in cap["signed"] if outpoints & set(e["in"])]
        credit = sum(e["cost"] for e in replaced)
        return max(0, cost - credit), replaced

    def set_cap(self, pin: str, cap_sats: int) -> dict:
        """0 = no online spending at all (Online mode can only receive)."""
        c = self._cap_state()
        if int(cap_sats) > c["cap"]:
            self._hobbled("raising the online cap")
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        c["cap"] = max(0, int(cap_sats))
        _atomic_write(self.cap_path, json.dumps(c).encode())
        return c

    # ------------------------------------------------------------- PSBTs
    def describe(self, psbt: str) -> dict:
        """Parse and check a PSBT; returns what the confirm screen shows.
        Raises SignerError if anything about it is wrong."""
        root = self._need_root()
        try:
            psbt = PSBT.from_string(psbt)
        except Exception as e:
            raise SignerError(f"unreadable PSBT: {e}")
        if len(psbt.inputs) > MAX_INPUTS or len(psbt.outputs) > MAX_OUTPUTS:
            # a giant PSBT would tie the signer up for minutes on the CM0
            raise SignerError(f"too big: at most {MAX_INPUTS} inputs and "
                              f"{MAX_OUTPUTS} outputs")
        emb = EMBIT_NETS[NETWORKS[self._network][1]]
        coin = NETWORKS[self._network][2]

        def own_branch(scope, script):
            """Single-sig: (account id, branch) if this script is one of our
            own account keys' (BIP84 wpkh or BIP86 key-path Taproot), the
            whole path re-derived here; else (None, None)."""
            def path_ok(path, purpose):
                return (len(path) == 5 and path[0] == purpose + H and path[1] == coin + H
                        and H <= path[2] <= H + accts.MAX_ACCOUNT and path[3] in (0, 1)
                        and path[4] < H)
            for pub, der in scope.bip32_derivations.items():
                path = list(der.derivation)
                if der.fingerprint != root.my_fingerprint or not path_ok(path, 84):
                    continue
                key = root.derive(path).get_public_key()
                if key.sec() == pub.sec() and p2wpkh(key).data == script.data:
                    return accts.make_id("wpkh", path[2] - H), path[3]
            for pub, (leaves, der) in scope.taproot_bip32_derivations.items():
                path = list(der.derivation)
                if leaves or der.fingerprint != root.my_fingerprint or not path_ok(path, 86):
                    continue
                key = root.derive(path).get_public_key()
                if key.xonly() == pub.xonly() and p2tr(key).data == script.data:
                    return accts.make_id("tr", path[2] - H), path[3]
            return None, None

        my_paths: dict[str, list] = {}

        def mine_in(pol):
            """Where this device's key sits in a registered wallet (its origin
            path or paths), re-derived from the seed once per describe."""
            if pol.id not in my_paths:
                my_paths[pol.id] = ms.my_origins(pol.descriptor, root)
            return my_paths[pol.id]

        def multisig_branch(scope, script):
            """(policy, branch) if script belongs to a registered wallet:
            our key's path (its registered origin + branch + index) picks the
            address, the whole wallet is re-derived and must give exactly
            this script. Taproot wallets name keys in their Taproot fields;
            any script leaf the PSBT carries must be one of the re-derived
            wallet's own leaves, and a SegWit script must be the wallet's."""
            derivs = [(pub, der, False) for pub, der in scope.bip32_derivations.items()]
            derivs += [(pub, der, True) for pub, (_leaves, der) in
                       scope.taproot_bip32_derivations.items()]
            for pub, der, tap in derivs:
                if der.fingerprint != root.my_fingerprint:
                    continue
                path = list(der.derivation)
                if len(path) < 3 or path[-2] not in (0, 1) or path[-1] >= H:
                    continue
                mine = root.derive(path).get_public_key()
                if (mine.xonly() != pub.xonly()) if tap else (mine.sec() != pub.sec()):
                    continue
                for pol in self._registry:
                    if pol.taproot != tap or path[:-2] not in mine_in(pol):
                        continue
                    d = pol.derive(path[-2], path[-1])
                    if d.script_pubkey().data != script.data:
                        continue
                    if tap:
                        leaves = {(sc, cb) for sc, _v, cb in ms.tap_leaves(d)} if d.taptree else set()
                        for cb, sc in getattr(scope, "taproot_scripts", {}).items():
                            if (bytes(sc[:-1]), bytes(cb)) not in leaves:
                                raise SignerError("a script in the PSBT isn't this wallet's")
                        mr = getattr(scope, "taproot_merkle_root", None)
                        if mr and d.taptree and bytes(mr) != d.taptree.tweak():
                            raise SignerError("the PSBT's Taproot tree isn't this wallet's")
                    else:
                        ws = getattr(scope, "witness_script", None)
                        if ws is not None and ws.data != d.witness_script().data:
                            raise SignerError("the PSBT's script isn't this wallet's")
                    return pol, path[-2]
            return None, None

        total_in, wallet, vbytes, sigs_present = 0, None, 10.5, 0
        for i, inp in enumerate(psbt.inputs):
            utxo = self._spent_coin(psbt, i)
            if inp.sighash_type is not None and inp.sighash_type not in (0, 1):
                raise SignerError(f"input {i} asks for an unusual signature type; refusing")
            acct, _ = own_branch(inp, utxo.script_pubkey)
            if acct is not None:
                if inp.taproot_merkle_root or inp.taproot_scripts or inp.redeem_script \
                        or inp.witness_script:
                    raise SignerError(f"input {i} has scripts this wallet didn't make")
                this, vb = acct, accts.KINDS[accts.parse(acct)[0]]["input_vb"]
            else:
                pol, _ = multisig_branch(inp, utxo.script_pubkey)
                if pol is None:
                    raise SignerError(f"input {i} is not from this wallet")
                this, vb = pol, pol.input_vbytes()
                sigs_present = max(sigs_present, len(inp.partial_sigs) + len(inp.taproot_sigs))
            if wallet is None:
                wallet = this
            elif wallet != this:
                raise SignerError("inputs come from different wallets")
            total_in += utxo.value
            vbytes += vb

        sp_addrs = self._silent_outputs(psbt, root, wallet)

        outputs, total_out, spend, far = [], 0, 0, []
        for i, out in enumerate(psbt.outputs):
            vout = psbt.tx.vout[i]
            if isinstance(wallet, str):
                # change only counts as change inside the same account
                acct, branch = own_branch(out, vout.script_pubkey)
                if acct != wallet:
                    branch = None
            else:
                # change only counts as change inside the same multisig wallet
                pol, branch = multisig_branch(out, vout.script_pubkey)
                if pol is not wallet:
                    branch = None
            kind = {1: "change", 0: "self"}.get(branch, "send")
            if kind != "send":
                idx = self._out_index(out)
                if idx is not None and idx > FAR_INDEX:
                    far.append(f"{'Change' if kind == 'change' else 'Self'} goes to address "
                               f"#{idx}: your wallet may not show it")
            try:
                addr = sp_addrs.get(i) or vout.script_pubkey.address(emb)
            except Exception:
                addr = "(non-standard)"
            outputs.append({"address": addr, "sats": vout.value, "kind": kind})
            total_out += vout.value
            vbytes += 9 + len(vout.script_pubkey.data)
            if kind == "send":
                spend += vout.value

        fee = total_in - total_out
        if fee <= 0:
            raise SignerError("fee is zero or negative")
        fee_rate = fee / vbytes
        if fee_rate > HARD_FEE_RATE:
            raise SignerError(f"fee rate {fee_rate:.0f} sat/vB is absurd; refusing")

        warnings = list(far)
        if fee_rate > WARN_FEE_RATE:
            warnings.append(f"High fee: {fee_rate:.0f} sat/vB")
        if spend and fee > spend * 0.1:
            warnings.append("Fee is over 10% of the amount sent")

        online = network_is_up()
        cap = self._cap_state()
        outpoints = {f"{i.txid.hex()}:{i.vout}" for i in psbt.tx.vin}
        added, replaced = self._cost(cap, outpoints, spend + fee)
        vault_only = isinstance(wallet, str) and self._rules.get(wallet) == "vault"
        blocked = "VAULT-ONLY ACCOUNT. TURN RADIOS OFF (VAULT MODE)." \
            if vault_only and online else ""
        rules = spolicy.load(self.policy_path)
        pstate = self._policy_day(rules)
        outpoints = {f"{i.txid.hex()}:{i.vout}" for i in psbt.tx.vin}
        sends = [(o["address"], o["sats"]) for o in outputs if o["kind"] == "send"]
        p_added, p_replaced = self._cost(pstate, outpoints, spend + fee)
        why, needs_code = spolicy.check(rules, sends, spend, fee, fee_rate, time.time(),
                                        pstate["spent"], pstate.get("last_sign"),
                                        day_cost=p_added, replaces=bool(p_replaced))
        if why and not blocked:
            blocked = why[0]
        cap_ok = not blocked and ((not online) or added <= cap["cap"] - cap["spent"])
        digest = hashlib.sha256(psbt.tx.serialize()).hexdigest()
        whole = hashlib.sha256(psbt.serialize()).hexdigest()
        summary = {"digest": digest, "outputs": outputs, "inputs": len(psbt.inputs),
                   "total_in": total_in, "spend": spend, "fee": fee,
                   "fee_rate": round(fee_rate, 1), "warnings": warnings,
                   "online": online, "cap": cap, "cap_ok": cap_ok, "cap_cost": added,
                   "replaces_signed": bool(replaced) or bool(p_replaced),
                   "vault_only": vault_only, "blocked": blocked,
                   "policy": why, "needs_code": needs_code,
                   "wallet": ("Single-sig" if wallet == accts.MAIN else accts.label(wallet))
                   if isinstance(wallet, str) else wallet.label,
                   "wallet_id": (None if wallet == accts.MAIN else wallet)
                   if isinstance(wallet, str) else wallet.id,
                   "sigs_needed": 1 if isinstance(wallet, str) else wallet.k,
                   "sigs_present": sigs_present}
        cc = self._cc_judge(wallet, sends, spend, fee, fee_rate, outpoints)
        if cc:
            summary["cosign"] = {"will": cc["will"], "why": cc["why"],
                                 "fingerprint": cc["fingerprint"]}
        if sp_addrs:                                   # the outputs were filled in here:
            summary["psbt"] = psbt.to_string()         # this is the PSBT to sign
            summary["silent"] = len(sp_addrs)
        self._pending = {digest: dict(summary, psbt_hash=whole, _wallet=wallet)}
        self._touch()
        return summary

    # ----------------------------------------------------------- PayJoin
    _payjoin: dict | None = None

    def _keep_payjoin(self, unsigned: PSBT, summary: dict) -> None:
        """The payment just signed, as the PayJoin original: a single-sig
        payment to one address. The receiver's proposal is checked against
        this copy (core/payjoin.py), never against what the app sends back."""
        from . import payjoin as pj
        sends = [i for i, o in enumerate(summary["outputs"]) if o["kind"] == "send"]
        wallet = summary.get("_wallet")
        if not isinstance(wallet, str) or len(sends) != 1 or summary.get("silent"):
            return
        change = [i for i, o in enumerate(summary["outputs"]) if o["kind"] != "send"]
        contribution = int(summary["fee_rate"] * pj.EXTRA_VB) if change else 0
        self._payjoin = {"original": unsigned, "pay": sends[0],
                         "ours": {bytes(unsigned.tx.vout[i].script_pubkey.data) for i in change},
                         "fee_index": change[0] if change else None, "max": contribution,
                         "expires": time.monotonic() + 300}

    def payjoin_params(self) -> dict | None:
        """What the app puts in the PayJoin request (BIP-78's optional params)."""
        p = self._payjoin
        if not p or time.monotonic() > p["expires"]:
            return None
        return {"fee_index": p["fee_index"], "max": p["max"]}

    def sign_payjoin(self, psbt: str) -> str:
        """Sign the receiver's PayJoin proposal, if it passes every check
        against the original kept above: same payment, nothing of yours
        missing, at most the agreed extra fee, your inputs only. One try."""
        from . import payjoin as pj
        root = self._need_root()
        p, self._payjoin = self._payjoin, None
        if not p or time.monotonic() > p["expires"]:
            raise SignerError("no PayJoin payment waiting")
        try:
            prop = PSBT.from_string(psbt)
            if len(prop.inputs) > MAX_INPUTS or len(prop.outputs) > MAX_OUTPUTS:
                raise pj.PayjoinError("too big")
            res = pj.check_proposal(p["original"], prop, p["pay"], p["ours"], p["max"],
                                    p["fee_index"])
        except pj.PayjoinError as e:
            raise SignerError(f"PayJoin refused: {e}")
        except Exception as e:  # noqa: BLE001 - unreadable proposal
            raise SignerError(f"PayJoin refused: {str(e)[:60]}")
        extra = res["extra_fee"]
        if extra:                                      # count the extra fee like any spend
            online = network_is_up()
            cap = self._cap_state()
            if online and cap["spent"] + extra > cap["cap"]:
                raise SignerError("PayJoin refused: over today's online cap")
            rules = spolicy.load(self.policy_path)
            pstate = self._policy_day(rules)
            if rules["per_day"] and pstate["spent"] + extra > rules["per_day"]:
                raise SignerError("PayJoin refused: over today's spending limit")
            if online:
                cap["spent"] += extra
                _atomic_write(self.cap_path, json.dumps(cap).encode())
            if rules["per_day"]:
                pstate["spent"] += extra
                rules["state"] = pstate
                _atomic_write(self.policy_path, json.dumps(rules).encode())
        pj.restore_ours(prop, p["original"])
        mine = {(bytes(i.txid), i.vout) for i in p["original"].inputs}
        if prop.sign_with(root) != len(mine):
            raise SignerError("PayJoin refused: couldn't sign exactly your inputs")
        for inp in prop.inputs:                      # one signature on each of ours, none elsewhere
            ours = (bytes(inp.txid), inp.vout) in mine
            n = len(inp.partial_sigs) + len(inp.taproot_sigs) + \
                (1 if ours and inp.final_scriptwitness is not None and
                 len(inp.final_scriptwitness.items) == 1 else 0)
            if ours and n != 1:
                raise SignerError("PayJoin refused: couldn't sign exactly your inputs")
        self._touch()
        return prop.to_string()

    SP_INFO = b"\x09"                                  # BIP-375 PSBT_OUT_SP_V0_INFO

    def _silent_outputs(self, psbt, root, wallet) -> dict[int, str]:
        """Silent payment outputs (BIP-375's SP_V0_INFO: scan + spend key):
        work out each one's real Taproot output from this wallet's input
        keys (BIP-352) and put it in the transaction, before anything is
        shown or signed. Returns {output index: sp1... address}."""
        from embit.script import Script
        from . import silentpay as sp
        wanted = [(i, out.unknown[self.SP_INFO]) for i, out in enumerate(psbt.outputs)
                  if self.SP_INFO in getattr(out, "unknown", {})]
        if not wanted:
            return {}
        if not isinstance(wallet, str):
            raise SignerError("silent payments go from a single-sig account")
        keys, outpoints = [], []
        for i, inp in enumerate(psbt.inputs):
            vin = psbt.tx.vin[i]
            outpoints.append((vin.txid.hex(), vin.vout))
            ders = [(der, False) for der in inp.bip32_derivations.values()] + \
                [(der, True) for _l, der in inp.taproot_bip32_derivations.values()]
            mine = [(d, tap) for d, tap in ders if d.fingerprint == root.my_fingerprint]
            if len(mine) != 1:
                raise SignerError("silent payments need every input to be this wallet's")
            der, tap = mine[0]
            k = root.derive(list(der.derivation)).key
            if tap:
                k = k.taproot_tweak(b"")
            keys.append((int.from_bytes(k.secret, "big"), tap))
        recips, addrs = [], {}
        for i, info in wanted:
            if len(info) != 66:
                raise SignerError("damaged silent payment output")
            recips.append((bytes(info[:33]), bytes(info[33:])))
            addrs[i] = sp.encode(bytes(info[:33]), bytes(info[33:]), self._network)
        try:
            xonly = sp.outputs(keys, outpoints, recips)
        except sp.SilentPaymentError as e:
            raise SignerError(f"silent payment: {e}")
        for (i, _info), key in zip(wanted, xonly):
            spk = Script(b"\x51\x20" + key)
            psbt.outputs[i].script_pubkey = spk          # psbt.tx is built from these
        return addrs

    def sign(self, psbt: str, digest: str, code: str | None = None, payjoin: bool = False) -> str:
        """Sign only the exact transaction the user just confirmed. code: the
        phone 2FA code, when the spending policy asks for one. payjoin: keep
        this payment as a PayJoin original (sign_payjoin)."""
        root = self._need_root()
        summary = self._pending.get(digest)
        if summary is None:
            raise SignerError("confirm the transaction first")
        try:
            psbt = PSBT.from_string(psbt)
        except Exception as e:
            raise SignerError(f"unreadable PSBT: {e}")
        # The whole PSBT, not only the transaction: the coin amounts and key
        # paths in it are what the confirm screen and the spend cap were based on.
        if hashlib.sha256(psbt.tx.serialize()).hexdigest() != digest or \
                hashlib.sha256(psbt.serialize()).hexdigest() != summary.get("psbt_hash"):
            raise SignerError("transaction changed after confirmation")
        online = network_is_up()
        if summary.get("vault_only") and online:
            raise SignerError("this account is vault-only: turn the radios off to sign")
        cap = self._cap_state()
        outpoints = {f"{i.txid.hex()}:{i.vout}" for i in psbt.tx.vin}
        cost = summary["spend"] + summary["fee"]
        added, replaced = self._cost(cap, outpoints, cost)
        if online and added > cap["cap"] - cap["spent"]:
            left = max(0, cap["cap"] - cap["spent"])
            raise SignerError(f"over today's online cap ({left} sats left); "
                              "switch to Vault mode to send more")
        rules = spolicy.load(self.policy_path)
        pstate = self._policy_day(rules)
        sends = [(o["address"], o["sats"]) for o in summary["outputs"] if o["kind"] == "send"]
        ins = {f"{i.txid.hex()}:{i.vout}" for i in psbt.tx.vin}
        p_added, p_replaced = self._cost(pstate, ins, summary["spend"] + summary["fee"])
        why, needs_code = spolicy.check(rules, sends, summary["spend"], summary["fee"],
                                        summary["fee_rate"], time.time(), pstate["spent"],
                                        pstate.get("last_sign"), day_cost=p_added,
                                        replaces=bool(p_replaced))
        if why:
            raise SignerError("spending policy: " + why[0].lower())
        step = None
        if needs_code:
            if not code:
                raise SignerError("2FA code needed")
            try:
                step = spolicy.verify_code(rules["totp"], code, pstate.get("last_step", 0))
            except spolicy.PolicyError as e:
                raise SignerError(str(e))
        unsigned = PSBT.parse(psbt.serialize())
        n = psbt.sign_with(root)
        if n < len(psbt.inputs):
            raise SignerError("could not sign every input")
        self._payjoin = None
        if payjoin:
            self._keep_payjoin(unsigned, summary)
        if summary.get("cosign", {}).get("will"):
            # key C: checked again now, with its own day total and cooldown
            cc = self._cc_judge(summary["_wallet"], sends, summary["spend"], summary["fee"],
                                summary["fee_rate"], ins)
            if cc and cc["will"] and psbt.sign_with(self._cc_root(cc["cc"])):
                st = cc["state"]
                if summary["spend"]:
                    st["spent"] += cc["added"]
                    st["signed"] = [e for e in st["signed"] if e not in cc["replaced"]]
                    st["signed"].append({"in": sorted(ins), "cost": summary["spend"] + summary["fee"]})
                    if not cc["replaced"]:
                        st["last_sign"] = time.time()
                cc["cc"]["rules"]["state"] = st
                self._save_cc(cc["cc"])
        if summary["spend"] or step is not None:
            if summary["spend"]:
                pstate["spent"] += p_added
                pstate["signed"] = [e for e in pstate["signed"] if e not in p_replaced]
                pstate["signed"].append({"in": sorted(ins),
                                         "cost": summary["spend"] + summary["fee"]})
                if not p_replaced:
                    pstate["last_sign"] = time.time()
            if step is not None:
                pstate["last_step"] = step
            rules["state"] = pstate
            _atomic_write(self.policy_path, json.dumps(rules).encode())
        if online:
            cap["spent"] += added
            cap["signed"] = [e for e in cap["signed"] if e not in replaced]
            cap["signed"].append({"in": sorted(outpoints), "cost": cost})
            _atomic_write(self.cap_path, json.dumps(cap).encode())
        self._pending.clear()
        self._touch()
        return psbt.to_string()

    @staticmethod
    def _spent_coin(psbt, i: int):
        """The coin input i spends, checked. SegWit v0 signatures commit only
        to their own input's amount, so a PSBT that lies about amounts can
        hide a huge fee across two signings (the 2020 "SegWit fee attack").
        So for v0 inputs the full previous transaction must be there, hash to
        the txid being spent, and agree with any witness_utxo. Taproot
        signatures commit to every input's amount, so witness_utxo is enough."""
        inp, txin = psbt.inputs[i], psbt.tx.vin[i]
        prev = inp.non_witness_utxo
        if prev is not None:
            if prev.txid() != txin.txid:
                raise SignerError(f"input {i}: its previous transaction doesn't match")
            if txin.vout >= len(prev.vout):
                raise SignerError(f"input {i} spends an output that doesn't exist")
            coin = prev.vout[txin.vout]
            w = inp.witness_utxo
            if w is not None and (w.value != coin.value or w.script_pubkey.data != coin.script_pubkey.data):
                raise SignerError(f"input {i}: the coin's amount doesn't match its transaction")
            return coin
        coin = inp.witness_utxo
        if coin is None:
            raise SignerError(f"input {i} is missing the coin it spends")
        if coin.script_pubkey.script_type() != "p2tr":
            raise SignerError(f"input {i} is missing its previous transaction, needed to "
                              "check the fee")
        return coin

    @staticmethod
    def _out_index(out):
        for der in out.bip32_derivations.values():
            if der.derivation:
                return der.derivation[-1]
        for _, (_, der) in out.taproot_bip32_derivations.items():
            if der.derivation:
                return der.derivation[-1]
        return None

    # ---------------------------------------------------------- internals
    def _touch(self):
        self._last_use = time.monotonic()

    def _expire(self):
        after = self.lock_after()
        if after == 0:                       # AUTO LOCK OFF: until LOCK NOW or a restart
            return
        limit = max(after, self._quick_hours() * 3600)
        if self._root is not None and time.monotonic() - self._last_use > limit:
            self.lock()

    # ----------------------------------------------------------- auto lock
    # SETUP > AUTO LOCK. Kept here, not in the app: it decides how long the
    # seed stays in memory, so only the signer enforces it. Longer (or OFF)
    # needs the PIN on the signer's screen; shorter is always allowed.
    LOCK_MIN_S, LOCK_MAX_S = 60, 24 * 3600

    def lock_after(self) -> int:
        """Seconds without use before the seed is forgotten; 0 = never."""
        try:
            with open(os.path.join(self.dir, "autolock.json")) as f:
                v = int(json.load(f)["seconds"])
            if v == 0 or self.LOCK_MIN_S <= v <= self.LOCK_MAX_S:
                return v
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            pass
        return self.auto_lock_s

    def _check_lock_after(self, seconds) -> int:
        if isinstance(seconds, bool) or not isinstance(seconds, int) or \
                not (seconds == 0 or self.LOCK_MIN_S <= seconds <= self.LOCK_MAX_S):
            raise SignerError("auto lock must be 1 minute to 24 hours, or off")
        return seconds

    def _save_lock_after(self, seconds: int) -> int:
        _atomic_write(os.path.join(self.dir, "autolock.json"),
                      json.dumps({"seconds": seconds}).encode())
        return seconds

    # SETUP > SCREEN SLEEP: the backlight goes off after this long with no
    # key pressed. Kept by the signer because it owns the screen; it's only
    # a light, so changing it needs no PIN.
    SLEEP_MIN_S, SLEEP_MAX_S, SLEEP_DEFAULT_S = 60, 24 * 3600, 120

    def screen_sleep(self) -> int:
        try:
            with open(os.path.join(self.dir, "screen.json")) as f:
                v = int(json.load(f)["sleep"])
            if v == 0 or self.SLEEP_MIN_S <= v <= self.SLEEP_MAX_S:
                return v
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            pass
        return self.SLEEP_DEFAULT_S

    def set_screen_sleep(self, seconds: int) -> int:
        if isinstance(seconds, bool) or not isinstance(seconds, int) or \
                not (seconds == 0 or self.SLEEP_MIN_S <= seconds <= self.SLEEP_MAX_S):
            raise SignerError("screen sleep must be 1 minute to 24 hours, or never")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        _atomic_write(os.path.join(self.dir, "screen.json"),
                      json.dumps({"sleep": seconds}).encode())
        return seconds

    def set_auto_lock(self, pin: str, seconds: int) -> int:
        """Any value, OFF included. PIN needed."""
        seconds = self._check_lock_after(seconds)
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        return self._save_lock_after(seconds)

    def shorten_auto_lock(self, seconds: int) -> int:
        """No PIN: a shorter timeout only makes things safer."""
        seconds = self._check_lock_after(seconds)
        now = self.lock_after()
        if seconds == 0 or (now != 0 and seconds > now):
            raise SignerError("a longer auto lock needs the PIN")
        return self._save_lock_after(seconds)

    # -------------------------------------------------------- quick unlock
    def _quick_hours(self) -> int:
        try:
            with open(os.path.join(self.dir, "quick.json")) as f:
                return int(json.load(f)["hours"])
        except (FileNotFoundError, ValueError, KeyError):
            return 0

    def set_quick_unlock(self, pin: str, hours: int) -> int:
        """Keep the seed unlocked for up to `hours` of inactivity so the
        screen can be reopened with a fingerprint. 0 turns it off. PIN needed."""
        self._check_same_wallet(pin)   # the open wallet's PIN, not the duress one
        hours = max(0, min(24, int(hours)))
        _atomic_write(os.path.join(self.dir, "quick.json"), json.dumps({"hours": hours}).encode())
        return hours

    def keepalive(self) -> None:
        """A key was pressed on the device: not idle. (Too late if the time
        was already up: the seed is forgotten first, never revived.)"""
        self._expire()
        if self._root is not None:
            self._touch()

    def address(self, wallet_id: str | None = None, index: int = 0, change: bool = False) -> str:
        """An address of one of this signer's wallets, derived here from the
        keys, so the signer's screen can show it without trusting the app."""
        self._need_root()                      # locked: refuses here
        index, branch = int(index), 1 if change else 0
        if not 0 <= index < 2 ** 31:
            raise SignerError("bad address index")
        emb = EMBIT_NETS[NETWORKS[self._network][1]]
        if wallet_id is None or ":" in str(wallet_id):          # a single-sig account
            key = self._account_key(wallet_id, branch, index)
            kind, _ = accts.parse(wallet_id)
            script = p2tr(key) if kind == "tr" else p2wpkh(key)
            return script.address(network=emb)
        for p in self._registry:
            if p.id == wallet_id:
                return p.derive(branch, index).address(network=emb)
        raise SignerError("no such wallet on this device")

    def _account_key(self, account, branch: int, index: int, private: bool = False):
        try:
            kind, n = accts.parse(account)
        except accts.AccountError as e:
            raise SignerError(str(e))
        path = seedlib.account_path(self._network, n, kind) + f"/{branch}/{index}"
        k = self._need_root().derive(path)
        return k.key if private else k.get_public_key()

    def account_info(self, account: str) -> dict:
        """Public descriptors of a single-sig account (core/accounts.py), for
        the app to watch. Public keys only."""
        try:
            kind, n = accts.parse(account)
        except accts.AccountError as e:
            raise SignerError(str(e))
        root = self._need_root()
        recv, change = seedlib.public_descriptors(root, self._network, n, kind)
        return {"id": accts.make_id(kind, n), "kind": kind, "number": n,
                "descriptor": recv, "change_descriptor": change,
                "fingerprint": seedlib.fingerprint(root)}

    def child_seed(self, pin: str, words: int, index: int) -> str:
        self._hobbled("child seeds")
        """A BIP85 child seed. Needs the PIN again: it's a secret that
        controls whatever wallet is made from it."""
        from . import bip85
        root = self._need_root()
        self._check_same_wallet(pin)
        try:
            return bip85.child_mnemonic(root, words, index)
        except ValueError as e:
            raise SignerError(str(e))

    def paper_wallet(self, kind: str = "segwit", rolls: str = "", with_pdf: bool = True) -> dict:
        """A brand-new key, unrelated to the seed, saved as <address>.txt (and
        .pdf) in the signer's own paper/ folder. The app only ever learns the
        address and the file names; cz-backup copies the files to the card."""
        from . import paper
        from .hw.atecc import chip_entropy
        self._need_root()                       # unlocked: the wallet's network
        try:
            secret = paper.dice_key(rolls) if rolls else paper.random_key(chip_entropy())
            w = paper.build(secret, self._network, kind)
            files = paper.save(self.paper_dir, w, with_pdf)
        except paper.PaperError as e:
            raise SignerError(str(e))
        return {"address": w["address"], "files": files, "network": self._network,
                "kind": kind, "dice": bool(rolls)}

    @property
    def paper_dir(self) -> str:
        return os.path.join(self.dir, "paper")

    def sign_message(self, index: int, message: str, fmt: str = "electrum",
                     account: str | None = None) -> dict:
        """Sign a text message with the key of receive address #index of a
        single-sig account. The signer's screen shows the address and the
        whole message before this is called. Taproot: BIP322 only."""
        from . import message as msg
        if not isinstance(index, int) or not 0 <= index < 2 ** 31:
            raise SignerError("bad address index")
        kind, _ = accts.parse(account) if account else ("wpkh", 0)
        if kind == "tr" and fmt != "bip322":
            raise SignerError("Taproot addresses sign with BIP322 only")
        try:
            msg.check_text(message)
            key = self._account_key(account, 0, index, private=True)
            sig = msg.sign(key, message, fmt, taproot=(kind == "tr"))
        except msg.MessageError as e:
            raise SignerError(str(e))
        self._touch()
        return {"address": self.address(wallet_id=account, index=index), "message": message,
                "signature": sig, "format": fmt}

    def touch(self) -> bool:
        """The screen was reopened (e.g. by fingerprint): True if still unlocked."""
        self._expire()
        if self._root is None:
            return False
        self._touch()
        return True

    def _need_root(self) -> bip32.HDKey:
        self._expire()
        if self._root is None:
            raise Locked("signer is locked")
        return self._root


__all__ = ["Signer", "SignerError", "Locked", "VaultError", "network_is_up"]
