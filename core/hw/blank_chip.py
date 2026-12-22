"""
A blank ATECC608B set up as Insert Coin's PIN guard (docs/BLANK_CHIP.md).

What the chip does once set up:
- every PIN attempt goes through an HMAC with a key that never leaves the
  chip (ATTEMPT), which counts the attempt in Counter0; after TRY_LIMIT
  wrong PINs in a row the chip refuses that key for good;
- the PIN's digest unlocks a 32-byte SECRET, read encrypted over the wires;
- only this device can drive it: everything starts with proving the
  PAIRING secret (CheckMac), and the brick rolls that secret away.

Follows COLDCARD's pins.c/ae.c (the same chip, the same role), checked
step by step against core/hw/atecc_sim.py. `pin_key` everywhere is the
32 bytes the signer derives from the PIN (Argon2): the chip never sees a
PIN, and nothing here can tell a PIN from a wrong one without the chip.
"""
from __future__ import annotations

import hashlib
import hmac
import os

from . import atecc_layout as L
from . import atecc_proto as P
from .atecc import EXEC_ERROR, MISCOMPARE, ATECC, ChipError, crc16

OP_READ, OP_WRITE, OP_LOCK, OP_NONCE, OP_GENDIG = 0x02, 0x12, 0x17, 0x16, 0x15
OP_CHECKMAC, OP_MAC, OP_SHA, OP_COUNTER, OP_DERIVEKEY = 0x28, 0x08, 0x47, 0x24, 0x1C
MAC_MODE = P.MAC_INCLUDE_SN | P.MAC_BLOCK2_TEMPKEY        # 0x41, as COLDCARD
ZEROS = bytes(32)


class WrongPin(Exception):
    def __init__(self, left: int):
        super().__init__(f"wrong PIN, {left} left")
        self.left = left


class ChipUsedUp(Exception):
    """The try limit was reached, or the chip was bricked: it can't unlock anything again."""


class NotThisChip(Exception):
    """The chip doesn't know this device's pairing secret (another chip, or bricked)."""


class BlankChip:
    def __init__(self, chip: ATECC, pairing: bytes | None = None):
        self.chip = chip
        self.pairing = pairing

    # ------------------------------------------------------------ basics
    def _sn(self) -> bytes:
        return self.chip.serial()

    def _nonce(self) -> bytes:
        num_in = os.urandom(20)
        rand = self.chip.raw(OP_NONCE, 0x00, 0x0000, num_in)
        return P.nonce_tempkey(rand, num_in)

    def _pair_unlock(self) -> None:
        tk = self._nonce()
        od = os.urandom(13)
        resp = P.checkmac_response(self.pairing, tk, od, self._sn())
        try:
            self.chip.raw(OP_CHECKMAC, 0x01, L.PAIRING, bytes(32) + resp + od)
        except ChipError as e:
            # only the chip's own "doesn't match" means another pairing (or an
            # ended chip); a glitch, a watchdog or a missing reply stays a
            # ChipError: never read as "this card can't use the chip"
            if e.status == MISCOMPARE:
                raise NotThisChip("the chip doesn't know this device") from e
            raise

    def _gendig(self, slot: int, value: bytes) -> bytes:
        tk = self._nonce()
        self.chip.raw(OP_GENDIG, P.GENDIG_ZONE_DATA, slot)
        return P.gendig_data(value, slot, self._sn(), tk)

    def _tempkey_is(self, expected: bytes) -> bool:
        """Ask the chip for a MAC over its TempKey with the pairing key: it
        matches ours only if the chip computed the same TempKey."""
        got = self.chip.raw(OP_MAC, MAC_MODE, L.PAIRING)
        want = P.mac_response(MAC_MODE, L.PAIRING, self.pairing, expected, self._sn())
        return hmac.compare_digest(got, want)

    def _slot_holds(self, slot: int, value: bytes) -> bool:
        return self._tempkey_is(self._gendig(slot, value))

    def _encrypted_write(self, slot: int, write_slot: int, write_key: bytes, data: bytes):
        tk = self._gendig(write_slot, write_key)
        p1, p2 = 0x82, P.data_p2(slot)
        self.chip.raw(OP_WRITE, p1, p2, P.write_encrypted(data, tk)
                      + P.write_mac(tk, p1, p2, self._sn(), data))

    def _encrypted_read(self, slot: int, read_slot: int, read_key: bytes) -> bytes:
        tk = self._gendig(read_slot, read_key)
        return P.read_decrypt(self.chip.raw(OP_READ, 0x82, P.data_p2(slot)), tk)

    def _read_clear(self, slot: int) -> bytes:
        return self.chip.raw(OP_READ, 0x82, P.data_p2(slot))

    def _counter(self, add: int = 0) -> int:
        value = None
        for _ in range(add):
            value = int.from_bytes(self.chip.raw(OP_COUNTER, 0x01, 0), "little")
        if value is None:
            value = int.from_bytes(self.chip.raw(OP_COUNTER, 0x00, 0), "little")
        return value

    def _attempt_digest(self, pin_key: bytes) -> bytes:
        """HMAC with the chip's ATTEMPT key (counts in Counter0), then mixed
        with the pairing secret since the HMAC crosses the wires in clear
        (COLDCARD's ae_mixin_key)."""
        try:
            self.chip.raw(OP_SHA, 0x04, L.ATTEMPT)
            out = self.chip.raw(OP_SHA, 0xC2, 32, pin_key)
        except ChipError as e:
            # just paired, so the chip refusing the key is the limit; but say
            # so only once its counters agree (a glitch is just an error)
            if e.status == EXEC_ERROR and self.tries()[1] == 0:
                raise ChipUsedUp("the chip's try limit is reached") from e
            raise
        return hashlib.sha256(self.pairing + pin_key + bytes([L.ATTEMPT]) + out).digest()

    # ------------------------------------------------------------ state
    def tries(self) -> tuple[int, int]:
        """(wrong PINs since the last right one, tries left)."""
        with self.chip.session():
            self._pair_unlock()
            count = self._counter()
            last_good = int.from_bytes(self._read_clear(L.LAST_GOOD)[0:4], "little")
            match = int.from_bytes(self._read_clear(L.MATCH_COUNT)[0:4], "little") & ~31
        return max(0, count - last_good), max(0, match - count)

    def has_pin(self) -> bool:
        """Whether a PIN is set (slot 3 no longer zeros). Costs no try."""
        with self.chip.session():
            self._pair_unlock()
            return not self._slot_holds(L.MAIN_PIN, ZEROS)

    # ------------------------------------------------------------- unlock
    def unlock(self, pin_key: bytes) -> bytes:
        """The SECRET, for the right PIN. A wrong one costs a try (WrongPin
        says how many are left); none left raises ChipUsedUp.

        Each step is its own short wake: the chip's watchdog sends it to
        sleep about 1.3 s after waking, so nothing long runs in one go."""
        with self.chip.session():
            self._pair_unlock()
            digest = self._attempt_digest(pin_key)
        with self.chip.session():
            self._pair_unlock()
            right = self._slot_holds(L.MAIN_PIN, digest)
        if not right:
            with self.chip.session():
                count = self._counter()
                self._pair_unlock()
                match = int.from_bytes(self._read_clear(L.MATCH_COUNT)[0:4], "little") & ~31
            left = max(0, match - count)
            if not left:
                raise ChipUsedUp("that was the last try: the chip can't unlock again")
            raise WrongPin(left)
        self._good_login(digest)
        with self.chip.session():
            self._pair_unlock()
            return self._encrypted_read(L.SECRET, L.MAIN_PIN, digest)

    def _good_login(self, digest: bytes) -> None:
        """After a right PIN: allow TRY_LIMIT more, as COLDCARD does (the
        match count is a multiple of 32, so Counter0 is bumped up to it).
        The bumps (up to ~30 Counter commands) each get their own wake."""
        count = self._counter()
        mc = (count + L.TRY_LIMIT + 32) & ~31
        bump = (mc - L.TRY_LIMIT) - count
        with self.chip.session():
            self._pair_unlock()
            self._encrypted_write(L.MATCH_COUNT, L.MAIN_PIN, digest, P.counter_match(mc))
        new = self._counter(add=bump)
        if new != count + bump or new >= mc:
            raise ChipError("chip counter didn't move as expected")
        with self.chip.session():
            self._pair_unlock()
            self._encrypted_write(L.LAST_GOOD, L.MAIN_PIN, digest,
                                  new.to_bytes(4, "little") + bytes(28))

    # ---------------------------------------------------------- change PIN
    def change_pin(self, old_key: bytes | None, new_key: bytes, secret: bytes | None = None) -> bytes:
        """Set a new PIN (old_key None: the chip's first PIN, slot 3 still
        zeros). Keeps the SECRET, or sets `secret` (first time: a new random
        one). Returns the SECRET."""
        with self.chip.session():
            self._pair_unlock()
            if old_key is None:
                old_digest = ZEROS
                if not self._slot_holds(L.MAIN_PIN, ZEROS):
                    raise ChipError("the chip already has a PIN")
            else:
                old_digest = self._attempt_digest(old_key)
        if old_key is not None:
            with self.chip.session():
                self._pair_unlock()
                if not self._slot_holds(L.MAIN_PIN, old_digest):
                    raise WrongPin(-1)
            if secret is None:
                with self.chip.session():
                    self._pair_unlock()
                    secret = self._encrypted_read(L.SECRET, L.MAIN_PIN, old_digest)
        with self.chip.session():
            self._pair_unlock()
            new_digest = self._attempt_digest(new_key)
        with self.chip.session():
            self._pair_unlock()
            self._encrypted_write(L.MAIN_PIN, L.MAIN_PIN, old_digest, new_digest)
        with self.chip.session():
            self._pair_unlock()
            if not self._slot_holds(L.MAIN_PIN, new_digest):
                raise ChipError("the new PIN didn't take")
        if secret is None:
            secret = os.urandom(32)
        with self.chip.session():
            self._pair_unlock()
            self._encrypted_write(L.SECRET, L.MAIN_PIN, new_digest, secret)
        self._good_login(new_digest)
        with self.chip.session():
            self._pair_unlock()
            if self._encrypted_read(L.SECRET, L.MAIN_PIN, new_digest) != secret:
                raise ChipError("the secret didn't read back")
        return secret

    # ------------------------------------------------------------- release
    def release(self, pin_key: bytes) -> None:
        """UNBIND: the chip stops guarding this seed but stays usable. The
        SECRET is overwritten with random bytes (so no copy of the card can
        ever open the seed with it) and the PIN slot goes back to zeros, as
        on a freshly set-up chip, so SET UP CHIP can give it a new PIN and
        a new SECRET later. Needs the right PIN (a wrong one: WrongPin).
        Call roll_pairing afterwards so old card copies can't drive it."""
        with self.chip.session():
            self._pair_unlock()
            digest = self._attempt_digest(pin_key)
        with self.chip.session():
            self._pair_unlock()
            if not self._slot_holds(L.MAIN_PIN, digest):
                raise WrongPin(-1)
        with self.chip.session():
            self._pair_unlock()
            self._encrypted_write(L.SECRET, L.MAIN_PIN, digest, os.urandom(32))
        with self.chip.session():
            self._pair_unlock()
            self._encrypted_write(L.MAIN_PIN, L.MAIN_PIN, digest, ZEROS)
        with self.chip.session():
            self._pair_unlock()
            if not self._slot_holds(L.MAIN_PIN, ZEROS):
                raise ChipError("the chip's PIN didn't clear")

    def roll_pairing(self, save) -> bytes:
        """Roll the pairing secret to a new value this device works out (the
        chip mixes the old one with a random nonce whose result we see), so
        only the card that keeps the new value can drive the chip; every
        older copy of the card is locked out. save(new) is called before the
        chip changes (keep both old and new until this returns: a cut in
        between leaves the chip on one of the two). Returns the new secret."""
        for _ in range(3):
            new = None
            try:
                with self.chip.session():
                    num_in = os.urandom(20)
                    rand = self.chip.raw(OP_NONCE, 0x00, 0x0000, num_in)
                    tk = P.nonce_tempkey(rand, num_in)
                    new = P.derive_key_roll(self.pairing, L.PAIRING, self._sn(), tk)
                    save(new)
                    self.chip.raw(OP_DERIVEKEY, 0x00, L.PAIRING)
            except (ChipError, OSError):
                pass                            # a glitch: see below which secret it has now
            if new is not None and self._pairs(new):
                self.pairing = new
                return new
            if not self._pairs(self.pairing):
                raise ChipError("the chip knows neither the old nor the new pairing secret")
            # still on the old one (the nonce timed out, or the reply was lost): again
        raise ChipError("couldn't change the chip's pairing secret")

    def _pairs(self, pairing: bytes) -> bool:
        """Whether the chip knows this pairing secret. Costs nothing."""
        saved = self.pairing
        self.pairing = pairing
        try:
            with self.chip.session():
                self._pair_unlock()
            return True
        except NotThisChip:
            return False
        finally:
            self.pairing = saved

    # --------------------------------------------------------------- brick
    def brick(self) -> None:
        """Roll the pairing secret away with a random value nobody keeps:
        the chip never answers this device again, so the SECRET (and with
        it the encrypted seed on the card) is gone for good."""
        for _ in range(3):
            try:
                with self.chip.session():
                    num_in = os.urandom(20)
                    self.chip.raw(OP_NONCE, 0x00, 0x0000, num_in)
                    self.chip.raw(OP_DERIVEKEY, 0x00, L.PAIRING)
                return
            except (ChipError, OSError):
                continue
        raise ChipError("couldn't brick the chip")


# ================================================================ setup
def plan(chip: ATECC) -> tuple[bytes, bytes, list[str]]:
    """(current config, planned config, problems). Reads only."""
    chip.forget_config()
    current = chip.config()
    try:
        planned = L.config_for(current)
        return current, planned, []
    except ValueError as e:
        return current, current, str(e).split("; ")


def write_config(chip: ATECC, planned: bytes) -> None:
    """Step 6: write the config zone and read it back. Still reversible:
    nothing is locked."""
    current = chip.config()
    problems = L.check(planned, current)
    if problems:
        raise ChipError("; ".join(problems))
    for word in range(4, 32):                 # each write its own wake (watchdog)
        if word == 21:                        # UserExtra and the lock bytes: never written
            continue
        chunk = planned[word * 4:word * 4 + 4]
        if chunk != current[word * 4:word * 4 + 4]:
            chip.raw(OP_WRITE, 0x00, word, chunk)
    chip.forget_config()
    back = chip.config()
    if back != planned:
        diff = [i for i in range(128) if back[i] != planned[i]]
        raise ChipError(f"config read back differs at bytes {diff}")


def lock_config(chip: ATECC, planned: bytes) -> None:
    """Step 7a, PERMANENT: lock the config zone. The chip checks the CRC of
    what it holds against `planned`'s, so a difference refuses the lock."""
    chip.forget_config()
    if chip.config() != planned:
        raise ChipError("the chip's config isn't the planned one: not locking")
    crc = crc16(planned)
    chip.raw(OP_LOCK, 0x00, crc[0] | (crc[1] << 8))
    chip.forget_config()
    if not chip.config_locked:
        raise ChipError("config lock didn't take")


def write_slots(chip: ATECC, pairing: bytes) -> None:
    """Step 7b: the data slots' first values, in clear (the data zone is
    still unlocked). Random keys are made here and never kept; the PIN and
    the secret are set later, encrypted, by change_pin."""
    values = {
        L.PAIRING: pairing,
        L.STRETCH: os.urandom(32),
        L.MAIN_PIN: ZEROS,
        L.ATTEMPT: os.urandom(32),
        L.LAST_GOOD: ZEROS,
        L.MATCH_COUNT: P.counter_match(1024),     # COLDCARD's start value
        L.DURESS_PIN: ZEROS,
    }
    for slot in range(16):                    # each write its own wake (watchdog)
        if slot in (0, 15):
            continue
        chip.raw(OP_WRITE, 0x82, P.data_p2(slot), values.get(slot, ZEROS))


def lock_data(chip: ATECC) -> None:
    """Step 7c, PERMANENT: lock the data zone (no CRC, as COLDCARD)."""
    chip.raw(OP_LOCK, 0x81, 0x0000)
    chip.forget_config()
    if chip.config()[86] == 0x55:
        raise ChipError("data lock didn't take")


def set_up(chip: ATECC, pin_key: bytes, pairing: bytes | None = None,
           roll=None) -> tuple[bytes, bytes]:
    """Steps 6 and 7 in one go (with the owner's yes before calling it):
    returns (pairing secret, SECRET). The signer keeps the pairing secret
    on the card; the SECRET goes into the vault key.

    Picks up where an earlier run stopped (power cut, unplugged): pass the
    same pairing secret (and the same pin_key) and every step already done
    is skipped. Without a pairing secret only a blank chip is accepted.
    roll(new): roll the pairing secret just before the PIN is set, saving
    the new one with it first (0.9.26)."""
    chip.forget_config()
    cfg = chip.config()
    if cfg[87] == 0x55 or pairing is None:            # config unlocked: a blank chip
        current, planned, problems = plan(chip)
        if problems:
            raise ChipError("; ".join(problems))
        pairing = pairing or os.urandom(32)
        write_config(chip, planned)
        lock_config(chip, planned)
        chip.forget_config()
        cfg = chip.config()
    if not L.is_ours(cfg):
        raise ChipError("this chip was locked by something else")
    if cfg[86] == 0x55:                               # data zone still open
        write_slots(chip, pairing)
        lock_data(chip)
    bc = BlankChip(chip, pairing)
    if bc.has_pin():                                  # set before the stop: just read it
        secret = bc.unlock(pin_key)
        if secret == ZEROS:                           # stopped before the SECRET went in
            secret = bc.change_pin(pin_key, pin_key, os.urandom(32))
        return pairing, secret
    if roll is not None:
        # a fresh pairing secret before the PIN goes in (the PIN digest is
        # mixed with it, so this can only happen while no PIN is set): any
        # copy of the card holding the old one is told the chip belongs to
        # another card, without spending a try. roll(new) saves it first.
        pairing = bc.roll_pairing(roll)
    return pairing, bc.change_pin(None, pin_key)
