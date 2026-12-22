"""
Encrypted seed storage (owned by the signer process only), with an
optional duress PIN.

  key  = Argon2id(PIN, salt, 64 MiB, 3 passes)        ~1-2 s on the CM0
  file = header + two slots, each AES-256-GCM(key_i, padded payload)

Two slots, always. One holds the real seed. The other holds either the
decoy wallet (opened by the duress PIN) or random bytes. Both slots are the
same size and look like noise, so the file never reveals whether a duress
PIN exists. Unlocking runs Argon2 once and tries the key on both slots.

A duress unlock can also silently overwrite the real slot ("erase real").

Game PIN: the same idea with a second tag, "g": HMAC(Argon2 key of the game
PIN, "game" or "game+wipe"), random bytes when none is set. A match opens
the arcade game instead of the wallet (and, in game+wipe mode, erases the
vault first). It counts as neither a right nor a wrong PIN: the try counter
goes back to where it was.

Wipe PIN: the header always carries a 32-byte tag "w". With a wipe PIN set
it's HMAC(Argon2 key of the wipe PIN); without one it's random bytes, so the
file never reveals whether a wipe PIN exists. Unlocking computes Argon2 once
(as always) and, if no slot opens, checks the tag: a match erases the vault.

The failed-try counter is bumped *before* each attempt and reset only after
a success, so cutting power mid-attempt doesn't give a free guess. When it
hits the limit the vault is wiped.

Blank chip ("bc"): with an ATECC608B set up by Insert Coin
(core/hw/blank_chip.py) the vault key also needs a 32-byte SECRET that the
chip hands out only for the right PIN, and the chip itself counts wrong PINs
(13 in a row and it refuses for good). The chip sees
pin_key = HMAC(Argon2 key, "insert-coin-chip-pin-v1"), never the Argon2 key
the vault key comes from. A copied card is then useless without the chip,
and the chip's count can't be reset by copying the card back. Duress, wipe
and game PINs aren't offered with it yet (each would cost a chip try).

Honest limits: the counter only stops guessing on the device. Someone who
copies the microSD card can try PINs offline against the file, slowed only
by Argon2. Use a long PIN or an unstored BIP39 passphrase for real
protection of a stolen card.
"""
from __future__ import annotations

import base64
import json
import os
import secrets

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = 2
ARGON_T = int(os.environ.get("CZ_ARGON_T", 3))
ARGON_M = int(os.environ.get("CZ_ARGON_M_KIB", 64 * 1024))
ARGON_P = 4
DEFAULT_MAX_TRIES = 10
PAYLOAD_SIZE = 512             # every slot's plaintext is padded to this
SLOT_SIZE = PAYLOAD_SIZE + 16  # plus the GCM tag


class VaultError(Exception):
    pass


class WrongPin(VaultError):
    def __init__(self, tries_left: int):
        super().__init__(f"wrong PIN, {tries_left} tries left")
        self.tries_left = tries_left


class Wiped(VaultError):
    pass


class WipePinUsed(Wiped):
    """The wipe PIN was entered: the vault is gone, start fresh."""


class GamePinUsed(VaultError):
    """The game PIN was entered: show the arcade game. wiped: the vault was
    erased first (game+wipe mode)."""

    def __init__(self, wiped: bool):
        super().__init__("game")
        self.wiped = wiped


GAME_MODES = ("game", "game+wipe")


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: str) -> bytes:
    return base64.b64decode(s)


def _atomic_write(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _random_slot() -> dict:
    return {"nonce": _b64(secrets.token_bytes(12)), "ct": _b64(secrets.token_bytes(SLOT_SIZE))}


def _pack(payload: dict) -> bytes:
    raw = json.dumps(payload).encode()
    if len(raw) > PAYLOAD_SIZE - 2:
        raise VaultError("secret too long")
    return len(raw).to_bytes(2, "big") + raw + secrets.token_bytes(PAYLOAD_SIZE - 2 - len(raw))


def _unpack(blob: bytes) -> dict:
    n = int.from_bytes(blob[:2], "big")
    return json.loads(blob[2:2 + n])


class Unlocked:
    """What a successful unlock found."""

    def __init__(self, payload: dict, slot: int):
        self.mnemonic = payload["m"]
        self.passphrase = payload.get("pp")          # None = ask every time
        self.decoy = payload.get("kind") == "decoy"
        self.duress_set = bool(payload.get("duress"))
        self.wipe_set = bool(payload.get("wipe"))
        self.game = payload.get("game") if payload.get("game") in GAME_MODES else None
        self.slot = slot

    def __iter__(self):                              # (mnemonic, passphrase), as before
        return iter((self.mnemonic, self.passphrase))


class ChipMissing(VaultError):
    pass


class ChipUsedUp(VaultError):
    """The blank chip reached its try limit (or was ended): the seed on this
    card can't be opened again. Restore from the seed words."""


BC_PIN_LABEL = b"insert-coin-chip-pin-v1"
BC_KEY_LABEL = b"insert-coin-chip-vault-v1"


def _hmac(key: bytes, msg: bytes) -> bytes:
    import hashlib
    import hmac
    return hmac.new(key, msg, hashlib.sha256).digest()


def _argon(pin: str, kdf: dict) -> bytes:
    return hash_secret_raw(pin.encode(), _unb64(kdf["salt"]), time_cost=kdf["t"],
                           memory_cost=kdf["m"], parallelism=kdf["p"], hash_len=32,
                           type=Type.ID)


class _ChipSaid(Exception):
    """Inside unlock: the blank chip refused the PIN, with tries left."""
    def __init__(self, left: int):
        self.left = left


class Vault:
    def __init__(self, directory: str, chip_factory=None, chip_finder=None):
        """chip_factory() -> (ATECC or None, status) for secure-chip binding.
        chip_finder(tag) -> the connected chip with that serial tag, or None
        (core.hw.atecc.find_chip); without one, chip_factory's chip is used."""
        self.dir = directory
        self.path = os.path.join(directory, "seed.vault")
        self.new_path = self.path + ".new"         # a PIN change in progress (blank chip)
        self.pending_path = os.path.join(directory, "chip-pairing.pending")
        self.tries_path = os.path.join(directory, "tries.json")
        self.chip_factory = chip_factory
        self.chip_finder = chip_finder

    # ------------------------------------------------------------ state
    def exists(self) -> bool:
        return os.path.exists(self.path)

    def _read(self) -> dict:
        with open(self.path) as f:
            return json.load(f)

    def info(self) -> dict:
        """Plaintext header: no secrets, and nothing about a duress PIN."""
        raw = self._read()
        return {"network": raw["network"], "max_tries": raw["max_tries"],
                "tries_left": raw["max_tries"] - self._tries(),
                "passphrase_stored": raw["pp_stored"],
                "secure_chip": bool(raw.get("se") or raw.get("bc")),
                "blank_chip": bool(raw.get("bc"))}

    def chip_tag(self) -> str | None:
        """The serial tag of the chip the seed needs, if any."""
        raw = self._read()
        return (raw.get("bc") or raw.get("se") or {}).get("serial")

    def _tries(self) -> int:
        try:
            with open(self.tries_path) as f:
                return int(json.load(f)["failed"])
        except FileNotFoundError:
            return 0

    def _set_tries(self, n: int) -> None:
        _atomic_write(self.tries_path, json.dumps({"failed": n}).encode())

    # ------------------------------------------------------------ crypto
    def _key(self, pin: str, body: dict) -> bytes:
        secret = _argon(pin, body["kdf"])
        if body.get("bc"):
            return self._bc_key(secret, body["bc"])
        se = body.get("se")
        if not se:
            return secret
        # Bound to the secure chip: the chip must compute ECDH on a point
        # derived from this PIN. No chip, no key; every guess needs the chip.
        from .hw.atecc import mix, pin_point
        chip = self._chip(se)
        return mix(secret, chip.ecdh(se["slot"], pin_point(secret)))

    # ------------------------------------------------------- blank chip
    def _find(self, tag: str):
        if self.chip_finder is not None:
            chip = self.chip_finder(tag)
        else:
            import hashlib
            chip = self.chip_factory()[0] if self.chip_factory else None
            if chip is not None and hashlib.sha256(chip.serial()).hexdigest()[:16] != tag:
                chip = None
        return chip

    def _bc(self, bc: dict):
        """The BlankChip for this card's chip, or ChipMissing."""
        from .hw import blank_chip
        chip = self._find(bc["serial"])
        if chip is None:
            raise ChipMissing("the secure chip isn't connected")
        return blank_chip.BlankChip(chip, _unb64(bc["pairing"]))

    def _bc_key(self, argon: bytes, bc: dict) -> bytes:
        """Ask the chip for its SECRET with this PIN; a refusal costs a chip
        try and comes back as _ChipSaid (or ChipUsedUp)."""
        from .hw import blank_chip
        try:
            secret = self._bc(bc).unlock(_hmac(argon, BC_PIN_LABEL))
        except blank_chip.WrongPin as e:
            raise _ChipSaid(e.left)
        except blank_chip.ChipUsedUp:
            raise ChipUsedUp("the chip's try limit is reached: restore from your words")
        except blank_chip.NotThisChip:
            raise ChipUsedUp("the chip no longer answers this card: restore from your words")
        return _hmac(secret, BC_KEY_LABEL + argon)

    def _no_extra_pins(self, what: str) -> None:
        if self.exists() and self._read().get("bc"):
            raise VaultError(f"{what} isn't available with the blank secure chip yet")

    def chip_tries(self) -> tuple[int, int]:
        """(wrong PINs on the chip since the last right one, chip tries left).
        Costs no try, needs no PIN (only the pairing secret on this card)."""
        from .hw import blank_chip
        bc = self._read().get("bc")
        if not bc:
            raise VaultError("the seed isn't on a blank chip")
        try:
            return self._bc(bc).tries()
        except blank_chip.NotThisChip:
            raise ChipUsedUp("the chip no longer answers this card")

    def _chip(self, se: dict):
        import hashlib
        chip, status = self.chip_factory() if self.chip_factory else (None, {})
        if chip is None:
            raise ChipMissing("the secure chip isn't connected")
        if hashlib.sha256(chip.serial()).hexdigest()[:16] != se["serial"]:
            raise ChipMissing("that's a different secure chip")
        return chip

    @staticmethod
    def _aad(body: dict, slot: int) -> bytes:
        head = {x: body[x] for x in ("v", "network", "max_tries", "pp_stored")}
        head["salt"] = body["kdf"]["salt"]
        if body.get("se"):
            head["se"] = body["se"]
        if body.get("bc"):
            head["bc"] = body["bc"]
        head["slot"] = slot
        return json.dumps(head, sort_keys=True).encode()

    def _seal(self, key: bytes, body: dict, slot: int, payload: dict) -> dict:
        nonce = secrets.token_bytes(12)
        ct = AESGCM(key).encrypt(nonce, _pack(payload), self._aad(body, slot))
        return {"nonce": _b64(nonce), "ct": _b64(ct)}

    def _open(self, key: bytes, body: dict, slot: int) -> dict | None:
        s = body["slots"][slot]
        try:
            return _unpack(AESGCM(key).decrypt(_unb64(s["nonce"]), _unb64(s["ct"]),
                                               self._aad(body, slot)))
        except Exception:
            return None

    @staticmethod
    def _wipe_tag(key: bytes) -> bytes:
        import hashlib
        import hmac
        return hmac.new(key, b"insert-coin-wipe-pin-v1", hashlib.sha256).digest()

    @staticmethod
    def _game_tag(key: bytes, mode: str) -> bytes:
        import hashlib
        import hmac
        return hmac.new(key, b"insert-coin-game-pin-v1:" + mode.encode(), hashlib.sha256).digest()

    def _game_mode(self, key: bytes, body: dict) -> str | None:
        """'game', 'game+wipe' or None. Both tags are always computed, so the
        time doesn't tell which (or whether one is set)."""
        import hmac
        g = body.get("g")
        found = None
        tag = _unb64(g) if g else secrets.token_bytes(32)
        for mode in GAME_MODES:
            if hmac.compare_digest(self._game_tag(key, mode), tag) and found is None:
                found = mode
        return found if g else None

    def _is_wipe(self, key: bytes, body: dict) -> bool:
        import hmac
        w = body.get("w")
        return bool(w) and hmac.compare_digest(self._wipe_tag(key), _unb64(w))

    def _try_key(self, key: bytes, body: dict) -> tuple[dict, int] | None:
        found = None
        for slot in (0, 1):            # always try both: same time either way
            p = self._open(key, body, slot)
            if p is not None and found is None:
                found = (p, slot)
        return found

    # ----------------------------------------------------------- create
    def create(self, pin: str, mnemonic: str, network: str, passphrase: str | None = None,
               max_tries: int = DEFAULT_MAX_TRIES, chip_slot: int | None = None,
               blank_chip=None) -> None:
        """chip_slot: lock the seed to the secure chip from the start (its
        key slot), so no copy that opens with the PIN alone ever exists.
        blank_chip: the same with a blank ATECC608, set up now (PERMANENT)."""
        if len(pin) < 4:
            raise VaultError("PIN must be at least 4 characters")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        body = {"v": VERSION, "network": network, "max_tries": max_tries,
                "pp_stored": passphrase is not None,
                "kdf": {"alg": "argon2id", "t": ARGON_T, "m": ARGON_M, "p": ARGON_P,
                        "salt": _b64(secrets.token_bytes(16))},
                "slots": [_random_slot(), _random_slot()],
                "w": _b64(secrets.token_bytes(32)),  # wipe PIN tag: noise until one is set
                "g": _b64(secrets.token_bytes(32))}  # game PIN tag: the same
        if chip_slot is not None:
            import hashlib
            chip, _ = self.chip_factory() if self.chip_factory else (None, {})
            if chip is None:
                raise ChipMissing("the secure chip isn't connected")
            body["se"] = {"slot": chip_slot,
                          "serial": hashlib.sha256(chip.serial()).hexdigest()[:16]}
        slot = secrets.randbelow(2)                   # real seed's slot is random
        if blank_chip is not None:
            body["kdf"], body["bc"], secret, argon = self._bc_setup(pin, blank_chip)
            key = _hmac(secret, BC_KEY_LABEL + argon)
        else:
            key = self._key(pin, body)
        body["slots"][slot] = self._seal(key, body, slot,
                                         {"m": mnemonic, "pp": passphrase, "kind": "real"})
        _atomic_write(self.path, json.dumps(body).encode())
        if blank_chip is not None:
            self._setup_done(body["bc"]["serial"])
        self._set_tries(0)

    # ----------------------------------------------------------- unlock
    def unlock(self, pin: str, login: bool = False) -> Unlocked:
        """login: the unlock screen itself. Only there does the game PIN open
        the game; at any other PIN prompt it's just a wrong PIN."""
        if not self.exists():
            raise Wiped("no seed on this device")
        body = self._read()
        if body.get("se"):
            self._chip(body["se"])             # missing chip isn't a wrong PIN
        if body.get("bc"):
            self._bc(body["bc"])
        failed = self._tries()
        if failed >= body["max_tries"]:
            self.wipe()
            raise Wiped("too many wrong PINs; seed erased")
        self._set_tries(failed + 1)            # count first, see module doc
        chip_left = None
        try:
            key = self._key(pin, body)
        except _ChipSaid as e:                 # the blank chip said no (and counted it)
            key, chip_left = None, e.left
        hit = self._try_key(key, body) if key else None
        if hit is None and key and body.get("bc") and os.path.exists(self.new_path):
            hit = self._finish_change(key)     # a PIN change cut short: the new file
            if hit is not None:
                body = self._read()
        if hit is None and key and self._is_wipe(key, body):
            self.wipe()
            raise WipePinUsed("wiped")
        game = self._game_mode(key, body) if hit is None and key else None
        if game and login:
            if game == "game+wipe":
                self.wipe()
            else:
                self._set_tries(failed)        # neither right nor wrong: as it was
            raise GamePinUsed(wiped=game == "game+wipe")
        if hit is None:
            left = body["max_tries"] - (failed + 1)
            if left <= 0:
                self.wipe()
                raise Wiped("too many wrong PINs; seed erased")
            if chip_left is not None:
                left = min(left, chip_left)
            raise WrongPin(left)
        self._set_tries(0)
        if body.get("bc") and os.path.exists(self.new_path):
            os.remove(self.new_path)           # a change that never reached the chip
        payload, slot = hit
        if payload.get("kind") == "decoy" and payload.get("erase_real"):
            # Duress with erase: destroy the real seed, quietly.
            body["slots"][1 - slot] = _random_slot()
            payload["erase_real"] = False
            body["slots"][slot] = self._seal(self._key(pin, body), body, slot, payload)
            _atomic_write(self.path, json.dumps(body).encode())
        return Unlocked(payload, slot)

    def _finish_change(self, key: bytes):
        """The chip has the new PIN but the card still the old file: the new
        one (written first) opens, so it becomes the seed file."""
        try:
            with open(self.new_path) as f:
                new = json.load(f)
        except (OSError, ValueError):
            return None
        hit = self._try_key(key, new)
        if hit is not None:
            os.replace(self.new_path, self.path)
        return hit

    def check_pin(self, pin: str) -> Unlocked:
        """Like unlock (counts tries); used to confirm sensitive actions."""
        return self.unlock(pin)

    # ------------------------------------------------------------ duress
    def set_duress(self, pin: str, duress_pin: str, decoy_mnemonic: str,
                   erase_real: bool = False) -> None:
        self._no_extra_pins("a duress PIN")
        if duress_pin == pin or len(duress_pin) < 4:
            raise VaultError("duress PIN must differ from your PIN (4+ characters)")
        u = self.unlock(pin)
        body = self._read()
        if u.decoy:
            # In the decoy wallet: look like it worked, never touch the other slot.
            self._reseal(pin, body, u, duress=True)
            return
        other = 1 - u.slot
        dkey = self._key(duress_pin, body)
        if self._is_wipe(dkey, body) or self._game_mode(dkey, body):
            raise VaultError("that PIN is in use")
        body["slots"][other] = self._seal(dkey, body, other, {
            "m": decoy_mnemonic, "pp": "", "kind": "decoy", "erase_real": erase_real})
        key = self._key(pin, body)
        real = {"m": u.mnemonic, "pp": u.passphrase, "kind": "real", "duress": True}
        if u.wipe_set:
            real["wipe"] = True
        if u.game:
            real["game"] = u.game
        body["slots"][u.slot] = self._seal(key, body, u.slot, real)
        _atomic_write(self.path, json.dumps(body).encode())

    def _reseal(self, pin, body, u, duress, wipe=None, game=False):
        """game: False keeps what was there, None clears it, or a mode."""
        payload = {"m": u.mnemonic, "pp": u.passphrase, "kind": "decoy" if u.decoy else "real"}
        if duress:
            payload["duress"] = True
        if u.wipe_set if wipe is None else wipe:
            payload["wipe"] = True
        mode = u.game if game is False else game
        if mode:
            payload["game"] = mode
        body.setdefault("g", _b64(secrets.token_bytes(32)))   # older files: same shape as new
        body["slots"][u.slot] = self._seal(self._key(pin, body), body, u.slot, payload)
        _atomic_write(self.path, json.dumps(body).encode())

    def clear_duress(self, pin: str) -> None:
        u = self.unlock(pin)
        body = self._read()
        if u.decoy:
            self._reseal(pin, body, u, duress=False)
            return
        body["slots"][1 - u.slot] = _random_slot()
        self._reseal(pin, body, u, duress=False)

    # ---------------------------------------------------------- wipe PIN
    def set_wipe_pin(self, pin: str, wipe_pin: str) -> None:
        """A PIN that erases everything when entered at unlock."""
        self._no_extra_pins("a wipe PIN")
        if len(wipe_pin) < 4 or wipe_pin == pin:
            raise VaultError("wipe PIN must differ from your PIN (4+ characters)")
        u = self.unlock(pin)
        body = self._read()
        wkey = self._key(wipe_pin, body)
        if self._try_key(wkey, body) is not None or self._game_mode(wkey, body):
            raise VaultError("that PIN is in use")
        body["w"] = _b64(self._wipe_tag(wkey))
        self._reseal(pin, body, u, duress=u.duress_set, wipe=True)

    def clear_wipe_pin(self, pin: str) -> None:
        u = self.unlock(pin)
        body = self._read()
        body["w"] = _b64(secrets.token_bytes(32))
        self._reseal(pin, body, u, duress=u.duress_set, wipe=False)

    def pin_in_use(self, candidate: str) -> bool:
        """Whether a PIN opens a slot or is the wipe or game PIN. Doesn't count
        a try (only the signer calls it, for a PIN you're choosing, after your PIN)."""
        body = self._read()
        if body.get("bc"):
            return False       # no other PINs exist, and asking the chip would cost a try
        key = self._key(candidate, body)
        return (self._try_key(key, body) is not None or self._is_wipe(key, body)
                or bool(self._game_mode(key, body)))

    # ---------------------------------------------------------- game PIN
    def set_game_pin(self, pin: str, game_pin: str, mode: str) -> None:
        """A PIN that opens the arcade game instead of the wallet; in
        game+wipe mode it erases the vault first."""
        self._no_extra_pins("a game PIN")
        if mode not in GAME_MODES:
            raise VaultError("unknown game PIN mode")
        if len(game_pin) < 4 or game_pin == pin:
            raise VaultError("game PIN must differ from your PIN (4+ characters)")
        u = self.unlock(pin)
        body = self._read()
        gkey = self._key(game_pin, body)
        if self._try_key(gkey, body) is not None or self._is_wipe(gkey, body):
            raise VaultError("that PIN is in use")
        body["g"] = _b64(self._game_tag(gkey, mode))
        self._reseal(pin, body, u, duress=u.duress_set, game=mode)

    def clear_game_pin(self, pin: str) -> None:
        u = self.unlock(pin)
        body = self._read()
        body["g"] = _b64(secrets.token_bytes(32))
        self._reseal(pin, body, u, duress=u.duress_set, game=None)

    # -------------------------------------------------------- change pin
    def change_pin(self, old_pin: str, new_pin: str) -> None:
        if len(new_pin) < 4:
            raise VaultError("PIN must be at least 4 characters")
        u = self.unlock(old_pin)
        body = self._read()
        if body.get("bc"):
            self._bc_change_pin(old_pin, new_pin, body, u)
            return
        key = self._key(new_pin, body)
        if self._open(key, body, 1 - u.slot) is not None or self._is_wipe(key, body) \
                or self._game_mode(key, body):
            raise VaultError("that PIN is already in use")
        payload = {"m": u.mnemonic, "pp": u.passphrase,
                   "kind": "decoy" if u.decoy else "real"}
        if u.duress_set:
            payload["duress"] = True
        if u.wipe_set:
            payload["wipe"] = True
        if u.game:
            payload["game"] = u.game
        body["slots"][u.slot] = self._seal(key, body, u.slot, payload)
        _atomic_write(self.path, json.dumps(body).encode())

    def _bc_change_pin(self, old_pin: str, new_pin: str, body: dict, u: Unlocked) -> None:
        """Crash-safe in three steps: the new file goes next to the old one,
        then the chip takes the new PIN, then the new file replaces the old.
        Cut off anywhere, one of the two PINs still opens (unlock picks the
        file that matches the chip)."""
        if u.decoy:
            return
        from .hw import blank_chip
        old_argon = _argon(old_pin, body["kdf"])
        new_argon = _argon(new_pin, body["kdf"])
        bc = self._bc(body["bc"])
        secret = bc.unlock(_hmac(old_argon, BC_PIN_LABEL))
        new = dict(body)
        new["slots"] = list(body["slots"])
        new["slots"][u.slot] = self._seal(_hmac(secret, BC_KEY_LABEL + new_argon), new, u.slot,
                                          {"m": u.mnemonic, "pp": u.passphrase, "kind": "real"})
        _atomic_write(self.new_path, json.dumps(new).encode())
        try:
            bc.change_pin(_hmac(old_argon, BC_PIN_LABEL), _hmac(new_argon, BC_PIN_LABEL), secret)
        except blank_chip.WrongPin:
            os.remove(self.new_path)
            raise VaultError("the chip didn't take the new PIN; your old PIN still works")
        os.replace(self.new_path, self.path)

    # ------------------------------------------------------- blank chip
    def bind_blank_chip(self, pin: str, chip) -> None:
        """PERMANENT for the chip: lock a blank ATECC608B as this seed's PIN
        guard and re-encrypt the seed with its SECRET. The pairing secret is
        saved to the card before anything is locked, so a power cut at any
        point is picked up by running this again with the same PIN."""
        u = self.unlock(pin)
        if u.decoy:
            return                                     # pretend; never touch the real seed
        body = self._read()
        if body.get("se") or body.get("bc"):
            raise VaultError("the seed already uses a secure chip: stop using that one first")
        kdf, bc, secret, argon = self._bc_setup(pin, chip)
        body["kdf"] = kdf
        body["bc"] = bc
        body["slots"] = [_random_slot(), _random_slot()]
        body["w"] = _b64(secrets.token_bytes(32))       # no wipe, game or duress PIN with it
        body["g"] = _b64(secrets.token_bytes(32))
        body["slots"][u.slot] = self._seal(_hmac(secret, BC_KEY_LABEL + argon), body, u.slot, {
            "m": u.mnemonic, "pp": u.passphrase, "kind": "real"})
        _atomic_write(self.path, json.dumps(body).encode())
        self._setup_done(bc["serial"])

    def _bc_setup(self, pin: str, chip):
        """Set the chip up (or carry on after a cut). The pairing secret and
        the salt are saved to the card first: they're what a second run
        needs to pick up where the first stopped.
        Returns (kdf, bc, SECRET, Argon2 key)."""
        import hashlib
        from .hw import blank_chip
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        tag = hashlib.sha256(chip.serial()).hexdigest()[:16]
        self._migrate_released()
        pending = self.released_chip(tag)       # a chip this card unbound: its own record
        from_released = pending is not None
        if pending is None:
            try:
                with open(self.pending_path) as f:
                    pending = json.load(f)
            except (OSError, ValueError):
                pass
        if not pending or pending.get("serial") != tag:
            pending = {"serial": tag, "pairing": _b64(secrets.token_bytes(32)),
                       "salt": _b64(secrets.token_bytes(16))}
            _atomic_write(self.pending_path, json.dumps(pending).encode())
        kdf = {"alg": "argon2id", "t": ARGON_T, "m": ARGON_M, "p": ARGON_P,
               "salt": pending["salt"]}
        argon = _argon(pin, kdf)
        # A fresh pairing secret as the chip is bound (0.9.26): any older copy
        # of this card, from before or during an unbound time, is then told
        # the chip belongs to another card, without spending a try. Saved to
        # the record (old and new) before the chip takes it, as on UNBIND.
        def save(new: bytes) -> None:
            rec = dict(pending, pairing=_b64(new), old=_b64(old))
            if from_released:
                self._save_released(rec)
            else:
                _atomic_write(self.pending_path, json.dumps(rec).encode())
        try:
            pairing = old = self._pending_pairing(chip, pending)
            pairing, secret = blank_chip.set_up(chip, _hmac(argon, BC_PIN_LABEL), pairing,
                                                roll=save)
        except blank_chip.WrongPin:
            raise VaultError("the chip already has a PIN from a setup cut short: "
                             "use the PIN you chose then")
        except blank_chip.NotThisChip:
            if from_released:                   # a stale copy: another card has bound it since
                try:
                    os.remove(self._released_path(tag))
                except FileNotFoundError:
                    pass
            raise
        return kdf, {"serial": tag, "pairing": _b64(pairing)}, secret, argon

    def end_chip(self) -> bool:
        """Roll the chip's pairing secret away (blank_chip.brick): neither
        this card nor any copy of it can use the chip again. Best effort:
        False if the chip isn't there or didn't take it."""
        try:
            bc = self._read().get("bc")
        except (OSError, ValueError):
            return False
        if not bc:
            return False
        try:
            self._bc(bc).brick()
            return True
        except Exception:  # noqa: BLE001 - unplugged, already ended: nothing more to do
            return False

    def use_up_chip(self, pin: str) -> int:
        """TEST CHIP: prove the try limit. Checks the PIN, then sends wrong
        PINs to the chip until it refuses for good; returns how many it took.
        The seed on this card can't be opened afterwards."""
        from .hw import blank_chip
        u = self.unlock(pin)
        body = self._read()
        if not body.get("bc") or u.decoy:
            raise VaultError("the seed isn't on a blank chip")
        bc = self._bc(body["bc"])
        n = 0
        while n < 64:
            n += 1
            try:
                bc.unlock(secrets.token_bytes(32))
            except blank_chip.WrongPin:
                continue
            except blank_chip.ChipUsedUp:
                break
        try:
            bc.unlock(_hmac(_argon(pin, body["kdf"]), BC_PIN_LABEL))
        except blank_chip.ChipUsedUp:
            return n
        raise VaultError(f"the chip still took the right PIN after {n} wrong ones")

    # ------------------------------------------------------- secure chip
    def bind_chip(self, pin: str, slot: int) -> None:
        """Re-encrypt the seed so it needs the chip from now on. The other
        slot (duress decoy) can't be re-wrapped without its PIN, so it's
        cleared: set the duress PIN again afterwards."""
        import hashlib
        self._no_extra_pins("the M5 chip")
        u = self.unlock(pin)
        if u.decoy:
            return                                     # pretend; never touch the real seed
        chip, _ = self.chip_factory() if self.chip_factory else (None, {})
        if chip is None:
            raise ChipMissing("the secure chip isn't connected")
        body = self._read()
        body["se"] = {"slot": slot, "serial": hashlib.sha256(chip.serial()).hexdigest()[:16]}
        body["slots"] = [_random_slot(), _random_slot()]
        body["w"] = _b64(secrets.token_bytes(32))       # set the wipe PIN again afterwards
        body["g"] = _b64(secrets.token_bytes(32))       # and the game PIN
        body["slots"][u.slot] = self._seal(self._key(pin, body), body, u.slot, {
            "m": u.mnemonic, "pp": u.passphrase, "kind": "real"})
        _atomic_write(self.path, json.dumps(body).encode())

    def unbind_chip(self, pin: str, destroy: bool = False) -> dict:
        """Back to the PIN alone.

        A blank chip is released, not ended (UNBIND CHIP): its SECRET is
        overwritten and its PIN cleared, and its pairing secret is rolled to
        a new one that only this card keeps (chip-pairing.pending, marked
        released), so SET UP CHIP can bind it again from this card while no
        older copy of the card can drive it. destroy=True (DESTROY CHIP)
        ends it instead: nothing can use it again.

        Order, for power cuts: the release record (with the old pairing)
        first, then the seed file without the chip, then the chip. Cut off
        before the chip is done, the record still drives it: SET UP CHIP
        binds it again with the same PIN."""
        u = self.unlock(pin)
        if u.decoy:
            return {}
        body = self._read()
        rec = body.get("bc")
        chip = self._bc(rec) if rec else None          # ChipMissing: nothing has changed
        pin_key = _hmac(_argon(pin, body["kdf"]), BC_PIN_LABEL) if rec else None
        if chip is not None:
            # the seed's own salt: cut off before the chip's PIN is cleared, SET
            # UP CHIP must send the chip the PIN key it already knows (a new
            # salt would make every try "wrong" and use the chip up)
            release = {"serial": rec["serial"], "pairing": rec["pairing"],
                       "salt": body["kdf"]["salt"], "released": True}
            if not destroy:
                self._save_released(release)
        if chip is not None:
            body.pop("bc")
            body["kdf"] = dict(body["kdf"], salt=_b64(secrets.token_bytes(16)))
        body.pop("se", None)
        body["slots"] = [_random_slot(), _random_slot()]
        body["w"] = _b64(secrets.token_bytes(32))
        body["g"] = _b64(secrets.token_bytes(32))
        body["slots"][u.slot] = self._seal(self._key(pin, body), body, u.slot, {
            "m": u.mnemonic, "pp": u.passphrase, "kind": "real"})
        _atomic_write(self.path, json.dumps(body).encode())
        if chip is None:
            return {}
        if destroy:                            # only once the seed no longer needs it
            try:
                chip.brick()
                return {"destroyed": True}
            except Exception as e:  # noqa: BLE001 - not reached: keep a record so it can be
                import sys          # destroyed later (it still has the old PIN and secret)
                print(f"chip: destroy didn't reach the chip: {type(e).__name__}: {e}",
                      file=sys.stderr, flush=True)
                self._save_released(dict(release, destroy_failed=True))
                return {"destroyed": False}
        step = "reset (PIN and SECRET)"
        try:
            chip.release(pin_key)
            step = "new pairing secret"

            def save(new: bytes) -> None:      # both, until the chip has taken one
                self._save_released(dict(release, pairing=_b64(new), old=release["pairing"]))
            new = chip.roll_pairing(save)
            self._save_released(dict(release, pairing=_b64(new)))
        except Exception as e:  # noqa: BLE001 - the seed is safe either way; say so
            import sys
            print(f"chip: unbind: {step} didn't finish: {type(e).__name__}: {e}",
                  file=sys.stderr, flush=True)
            return {"chip_reset": False, "step": step}
        return {"chip_reset": True}

    # --------------------------------------------------- unbound chips
    # Each chip this card unbound has its own record, chip-released-<tag>.json
    # (its pairing secret and salt): a WIPE never touches them, and setting up
    # another chip can't overwrite them. (0.9.20 kept one in
    # chip-pairing.pending; _migrate_released moves it.)
    def _released_path(self, tag: str) -> str:
        return os.path.join(self.dir, f"chip-released-{tag}.json")

    def _save_released(self, rec: dict) -> None:
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        _atomic_write(self._released_path(rec["serial"]), json.dumps(rec).encode())

    def _migrate_released(self) -> None:
        try:
            with open(self.pending_path) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            return
        if rec.get("released"):
            self._save_released(rec)
            os.remove(self.pending_path)

    def released_chips(self) -> dict:
        """{serial tag: record} for every chip this card unbound."""
        import glob
        self._migrate_released()
        out = {}
        for path in glob.glob(os.path.join(self.dir, "chip-released-*.json")):
            try:
                with open(path) as f:
                    rec = json.load(f)
                out[rec["serial"]] = rec
            except (OSError, ValueError, KeyError):
                continue
        return out

    def released_chip(self, tag: str) -> dict | None:
        return self.released_chips().get(tag)

    def released_usable(self, tag: str) -> bool:
        """Whether this card's record for that unbound chip still drives it
        (another copy of the card may have bound it since). Costs no try."""
        rec = self.released_chip(tag)
        if rec is None:
            return False
        chip = self._find(tag)
        if chip is None:
            return False
        from .hw import blank_chip
        bc = blank_chip.BlankChip(chip)
        return any(bc._pairs(_unb64(p)) for p in (rec.get("pairing"), rec.get("old")) if p)

    def setup_resumable(self) -> bool:
        """A setup cut short, or a chip this card unbound: SET UP CHIP may
        work on a chip that's already locked."""
        return os.path.exists(self.pending_path) or bool(self.released_chips())

    def _setup_done(self, tag: str) -> None:
        """The chip is bound: its pending and unbound records go."""
        for p in (self.pending_path, self._released_path(tag)):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass

    def destroy_released_chip(self, tag: str | None = None) -> None:
        """DESTROY CHIP on a chip this card unbound (the one plugged in, or
        the one named): roll its pairing secret away (no one can use it
        again), then forget it. Not reached: nothing changes."""
        from .hw import blank_chip
        recs = self.released_chips()
        for t in ([tag] if tag else list(recs)):
            if t not in recs:
                continue
            chip = self._find(t)
            if chip is None:
                continue
            blank_chip.BlankChip(chip).brick()
            os.remove(self._released_path(t))
            return
        if not recs:
            raise VaultError("no unbound chip on this card")
        raise ChipMissing("the secure chip isn't connected")

    def _pending_pairing(self, chip, pending: dict) -> bytes:
        """The pairing secret the chip knows: the record's, or the one before
        it if a roll was cut off before the chip took the new one."""
        from .hw import blank_chip
        new = _unb64(pending["pairing"])
        old = pending.get("old")
        if old and not blank_chip.BlankChip(chip, new)._pairs(new):
            return _unb64(old)
        return new

    # -------------------------------------------------------------- wipe
    def wipe(self) -> None:
        """Overwrite then delete. (SD cards remap blocks, so overwriting is
        best effort; the file is useless without the PIN anyway.) A blank
        chip bound to this seed is ended first, so no copy of the card can use
        it either. A chip this card unbound guards nothing: its record
        (chip-released-*.json) is never touched, so the next wallet can SET
        UP CHIP with it (DESTROY CHIP ends it)."""
        if self.exists():
            self.end_chip()
        for p in (self.path, self.new_path, self.pending_path, self.tries_path):
            if os.path.exists(p):
                size = os.path.getsize(p)
                with open(p, "r+b") as f:
                    f.write(secrets.token_bytes(max(size, 1)))
                    f.flush()
                    os.fsync(f.fileno())
                os.remove(p)
