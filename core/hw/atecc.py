"""
Microchip ATECC608 secure element over Linux I2C (/dev/i2c-1).

Two kinds of chip are recognised:

  trustgo  M5Stack Unit ID (ATECC608B-TNGTLS "Trust&GO", I2C 0x35). Its
           configuration is locked at the factory with P-256 private keys
           that can't be read out. We use one of them for ECDH: the vault key
           mixes in ECDH(chip key, point derived from the PIN), so every PIN
           guess has to go through this physical chip.
  blank    An unconfigured ATECC608 (usually 0x60). Detected and reported.
           The one-time setup for chip-enforced PIN limits is permanent, so
           it's written and validated on real hardware before it's enabled.

Protocol (ATECC608 datasheet): wake by holding SDA low >60 us, then
  [0x03][count][opcode][p1][p2 lo][p2 hi][data...][crc16 lo][crc16 hi]
CRC-16 poly 0x8005, LSB-first, over count..data. Replies: [count][data][crc].
"""
from __future__ import annotations

import hashlib
import sys
import os
import threading
import time

ADDRESSES = (0x35, 0x60)          # Trust&GO (Unit ID), factory default blank
I2C_SLAVE = 0x0703

OP_INFO, OP_READ, OP_GENKEY, OP_ECDH, OP_RANDOM = 0x30, 0x02, 0x40, 0x43, 0x1B
EXEC_MS = {OP_INFO: 2, OP_READ: 2, OP_GENKEY: 120, OP_ECDH: 60, OP_RANDOM: 25,
           0x16: 8, 0x15: 12, 0x28: 14, 0x08: 15, 0x12: 27, 0x17: 33, 0x24: 21,
           0x47: 30, 0x1C: 50}            # Nonce GenDig CheckMac MAC Write Lock Counter SHA DeriveKey
STATUS = {0x01: "checkmac failed", 0x03: "parse error", 0x05: "ECC fault",
          0x07: "self test error", 0x0F: "execution error", 0x11: "after wake",
          0xEE: "watchdog", 0xFF: "CRC error"}


OP_NAMES = {0x30: "Info", 0x02: "Read", 0x40: "GenKey", 0x43: "ECDH", 0x1B: "Random",
            0x16: "Nonce", 0x15: "GenDig", 0x28: "CheckMac", 0x08: "MAC", 0x12: "Write",
            0x17: "Lock", 0x24: "Counter", 0x47: "SHA", 0x1C: "DeriveKey"}


# One chip conversation at a time in this process: a presence check from the
# app (chip_answers) must never wake or sleep a chip in the middle of a
# multi-step PIN check, which would lose its TempKey.
BUS_LOCK = threading.RLock()


class ChipError(Exception):
    def __init__(self, msg: str = "", status: int | None = None):
        super().__init__(msg)
        self.status = status          # the chip's own status byte, when it answered with one


MISCOMPARE, EXEC_ERROR = 0x01, 0x0F


def crc16(data: bytes) -> bytes:
    crc = 0
    for byte in data:
        for i in range(8):
            data_bit = (byte >> i) & 1
            crc_bit = (crc >> 15) & 1
            crc = (crc << 1) & 0xFFFF
            if data_bit != crc_bit:
                crc ^= 0x8005
    return crc.to_bytes(2, "little")


def packet(opcode: int, p1: int, p2: int, data: bytes = b"") -> bytes:
    body = bytes([7 + len(data), opcode, p1, p2 & 0xFF, p2 >> 8]) + data
    return b"\x03" + body + crc16(body)


def parse_reply(raw: bytes) -> bytes:
    if len(raw) < 4 or raw[0] < 4 or raw[0] > len(raw):
        raise ChipError("no reply from secure chip")
    n = raw[0]
    if crc16(raw[:n - 2]) != raw[n - 2:n]:
        raise ChipError("secure chip reply CRC error")
    data = raw[1:n - 2]
    if len(data) == 1 and data[0] != 0x00:
        raise ChipError(f"secure chip: {STATUS.get(data[0], hex(data[0]))}", data[0])
    return data


# --------------------------------------------------------------- transport
class I2CTransport:
    def __init__(self, address: int, bus: str = "/dev/i2c-1"):
        import fcntl
        self._fcntl = fcntl
        self.address = address
        self.bus = bus
        self.fd = os.open(bus, os.O_RDWR)

    def _select(self, addr):
        self._fcntl.ioctl(self.fd, I2C_SLAVE, addr)

    def wake(self):
        # A write to address 0 holds SDA low long enough (at 100 kHz) to wake it.
        try:
            self._select(0x00)
            os.write(self.fd, b"\x00")
        except OSError:
            pass                              # NACK is expected
        time.sleep(0.0015)
        self._select(self.address)
        try:
            reply = os.read(self.fd, 4)
        except OSError:
            raise ChipError("secure chip didn't answer")
        if reply != b"\x04\x11\x33\x43":
            raise ChipError("secure chip didn't wake properly")

    def command(self, pkt: bytes, opcode: int) -> bytes:
        os.write(self.fd, pkt)
        time.sleep(EXEC_MS.get(opcode, 50) / 1000)
        for _ in range(20):                   # chip NACKs until it's done
            try:
                head = os.read(self.fd, 1)
                if not head:
                    continue
                n = head[0]
                rest = os.read(self.fd, n - 1) if n > 1 else b""
                return head + rest
            except OSError:
                time.sleep(0.005)
        raise ChipError("secure chip timed out")

    def sleep(self):
        try:
            os.write(self.fd, b"\x01")
        except OSError:
            pass

    def close(self):
        self.sleep()
        os.close(self.fd)


# ---------------------------------------------------------------- the chip
class ATECC:
    def __init__(self, transport):
        self.t = transport
        self._config: bytes | None = None
        self._session = 0

    def _cmd(self, opcode, p1, p2, data=b""):
        with BUS_LOCK:
            if self._session:                 # inside session(): stay awake
                return self._send(opcode, p1, p2, data)
            self._wake()
            try:
                return self._send(opcode, p1, p2, data)
            finally:
                self.t.sleep()

    def _wake(self):
        self.t.wake()
        self._woke = time.monotonic()

    def _send(self, opcode, p1, p2, data):
        try:
            return parse_reply(self.t.command(packet(opcode, p1, p2, data), opcode))
        except ChipError as e:
            # to the boot log: which command and how long after waking (no data)
            ms = (time.monotonic() - getattr(self, "_woke", time.monotonic())) * 1000
            print(f"chip: {OP_NAMES.get(opcode, hex(opcode))} {p1:#04x} {p2:#06x}: {e}, "
                  f"{ms:.0f} ms after wake", file=sys.stderr, flush=True)
            raise

    def session(self):
        """Keep the chip awake across several commands: sleeping makes it
        forget TempKey and any CheckMac authorization, so a multi-step
        operation (nonce, digest, read) must run inside one session. It's
        short: the chip's watchdog puts it to sleep after about 1.3 s."""
        chip = self

        class _S:
            def __enter__(self_):
                BUS_LOCK.acquire()
                try:
                    if not chip._session:
                        chip._wake()
                except BaseException:
                    BUS_LOCK.release()
                    raise
                chip._session += 1
                return chip

            def __exit__(self_, *exc):
                try:
                    chip._session -= 1
                    if not chip._session:
                        chip.t.sleep()
                finally:
                    BUS_LOCK.release()
                return False
        return _S()

    def raw(self, opcode, p1, p2, data=b""):
        """One command as-is (the blank-chip code builds its own)."""
        return self._cmd(opcode, p1, p2, data)

    def forget_config(self):
        self._config = None

    def info(self) -> bytes:
        return self._cmd(OP_INFO, 0x00, 0x0000)

    def config(self) -> bytes:
        if self._config is None:
            out = b""
            for block in range(4):            # 4 x 32-byte reads of the config zone
                out += self._cmd(OP_READ, 0x80, block << 3)
            self._config = out
        return self._config

    def serial(self) -> bytes:
        c = self.config()
        return c[0:4] + c[8:13]

    @property
    def config_locked(self) -> bool:
        return self.config()[87] != 0x55

    def slot_config(self, slot: int) -> int:
        c = self.config()
        return int.from_bytes(c[20 + 2 * slot:22 + 2 * slot], "little")

    def key_config(self, slot: int) -> int:
        c = self.config()
        return int.from_bytes(c[96 + 2 * slot:98 + 2 * slot], "little")

    def ecdh_slot(self) -> int | None:
        """First P-256 private-key slot that allows ECDH with the result
        returned to us (not written into another slot)."""
        for slot in range(16):
            kc, sc = self.key_config(slot), self.slot_config(slot)
            private = kc & 0x1
            key_type = (kc >> 2) & 0x7
            ecdh_ok = (sc >> 2) & 0x1
            to_slot = (sc >> 3) & 0x1
            if private and key_type == 4 and ecdh_ok and not to_slot:
                return slot
        return None

    def public_key(self, slot: int) -> bytes:
        return self._cmd(OP_GENKEY, 0x00, slot)       # mode 0: compute public, don't change key

    def ecdh(self, slot: int, point_xy: bytes) -> bytes:
        if len(point_xy) != 64:
            raise ChipError("ECDH needs a 64-byte P-256 point")
        out = self._cmd(OP_ECDH, 0x00, slot, point_xy)
        if len(out) != 32:
            raise ChipError("ECDH result not returned (slot set to store it?)")
        return out

    def random(self) -> bytes:
        return self._cmd(OP_RANDOM, 0x00, 0x0000)


# --------------------------------------------------------------- PIN mixing
def pin_point(secret: bytes) -> bytes:
    """Turn the Argon2 output into a P-256 point (X||Y). The chip's ECDH with
    it can only be computed by the chip, and differs for every PIN."""
    from cryptography.hazmat.primitives.asymmetric import ec
    n = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    scalar = int.from_bytes(hashlib.sha256(b"czwallet-se-v1" + secret).digest(), "big") % (n - 1) + 1
    pub = ec.derive_private_key(scalar, ec.SECP256R1()).public_key().public_numbers()
    return pub.x.to_bytes(32, "big") + pub.y.to_bytes(32, "big")


def mix(secret: bytes, chip_shared: bytes) -> bytes:
    return hashlib.sha256(b"czwallet-se-key-v1" + secret + chip_shared).digest()


# --------------------------------------------------------------- simulator
# The config zone of a factory-blank ATECC608B (revision 00006003), read
# from a real chip on 2026-12-01 (serial bytes 2-3 and 8-11 vary). Microchip
# ships it with a sample layout (slots 0-2 P-256 keys, the rest data) and
# both zones unlocked; the I2C address is 0xC0 (0x60) and I2C is on.
BLANK_608B_CONFIG = bytes.fromhex(
    "0123d3e500006003401aff81ee615d00c0000000832087208f20c48f8f8f8f8f9f8faf8f"
    "0000000000000000000000000000af8fffffffff00000000ffffffff0000000000000000"
    "00000000000000000000000000005555ffff0000000000003300330033001c001c001c00"
    "1c001c003c003c003c003c003c003c003c001c00")


class SimulatedChip:
    """Behaves like a Trust&GO chip at the protocol level (wake, CRC,
    Info/Read/GenKey/ECDH). Keys are real P-256 keys, so the vault math is
    exercised exactly as on hardware. blank=True mimics an unlocked chip."""

    def __init__(self, blank: bool = False, seed: bytes | None = None):
        from cryptography.hazmat.primitives.asymmetric import ec
        self.blank = blank
        rnd = seed or os.urandom(32)
        self.keys = {}
        for slot in (0, 2, 3, 4):
            k = int.from_bytes(hashlib.sha256(rnd + bytes([slot])).digest(), "big") % (2 ** 255) + 1
            self.keys[slot] = ec.derive_private_key(k, ec.SECP256R1())
        cfg = bytearray(128)
        cfg[0:4] = b"\x01\x23\x6a\x01"
        cfg[8:13] = rnd[:4] + b"\xee"
        for slot in range(16):
            sc, kc = 0x0000, 0x003C               # data slots by default
            if slot in self.keys:
                sc = 0x2087 if slot == 0 else 0x2007   # ECDH allowed, clear output
                kc = 0x0053                            # private, P-256
            cfg[20 + 2 * slot:22 + 2 * slot] = sc.to_bytes(2, "little")
            cfg[96 + 2 * slot:98 + 2 * slot] = kc.to_bytes(2, "little")
        cfg[86] = 0x55 if blank else 0x00
        cfg[87] = 0x55 if blank else 0x00
        if blank:                             # what a real blank 608B holds (seen 2026-12-01)
            cfg = bytearray(BLANK_608B_CONFIG)
            cfg[2:4] = rnd[:2]                # its own serial number
            cfg[8:12] = rnd[2:6]
        self.cfg = bytes(cfg)
        self.awake = False
        self.calls = 0
        self._pending = b""

    # transport interface
    def wake(self):
        self.awake = True

    def sleep(self):
        self.awake = False

    def close(self):
        pass

    def command(self, pkt: bytes, opcode: int) -> bytes:
        from cryptography.hazmat.primitives.asymmetric import ec
        if not self.awake:
            raise ChipError("secure chip didn't answer")
        self.calls += 1
        body, crc = pkt[1:-2], pkt[-2:]
        if pkt[0] != 0x03 or crc16(body) != crc or body[0] != len(body) + 2:
            return self._reply(b"\xff")
        op, p1, p2, data = body[1], body[2], body[3] | body[4] << 8, body[5:]
        if op == OP_INFO:
            return self._reply(b"\x00\x00\x60\x03")
        if op == OP_READ:
            return self._reply(self.cfg[(p2 >> 3) * 32:(p2 >> 3) * 32 + 32])
        if op == OP_GENKEY and p2 in self.keys:
            n = self.keys[p2].public_key().public_numbers()
            return self._reply(n.x.to_bytes(32, "big") + n.y.to_bytes(32, "big"))
        if op == OP_RANDOM:
            # an unlocked (blank) chip returns this fixed test pattern
            return self._reply(BLANK_RANDOM if self.blank else os.urandom(32))
        if op == OP_ECDH and p2 in self.keys and not self.blank:
            pub = ec.EllipticCurvePublicNumbers(int.from_bytes(data[:32], "big"),
                                                int.from_bytes(data[32:], "big"),
                                                ec.SECP256R1()).public_key()
            return self._reply(self.keys[p2].exchange(ec.ECDH(), pub))
        return self._reply(b"\x0f")

    @staticmethod
    def _reply(data: bytes) -> bytes:
        n = len(data) + 3
        head = bytes([n]) + data
        return head + crc16(head)


# --------------------------------------------------------------- discovery
def open_chip() -> tuple[ATECC | None, dict]:
    """Find a chip. Returns (chip or None, status dict for the UI).
    CZ_SE=sim / sim-blank uses the simulator (desktop + tests)."""
    sim = os.environ.get("CZ_SE")
    if sim in ("sim", "sim-blank"):
        tr = _sim_singleton(sim == "sim-blank")
        if _OPEN.get("sim") is None or _OPEN["sim"].t is not tr:
            _OPEN["sim"] = ATECC(tr)
        chip = _OPEN["sim"]
        st = describe(chip, 0x35 if sim == "sim" else 0x60)
        st.update(where="GROVE" if sim == "sim" else "GPIO", m5=sim == "sim")
        st["found"] = [dict(st)]
        return chip, st
    if sim == "none":
        return None, {"state": "absent", "found": []}
    found = scan_chips()
    if not found:
        return None, {"state": "absent", "found": []}
    # A ready chip (the one a vault can be bound to) before a blank one.
    chip, st = sorted(found, key=lambda cs: cs[1]["state"] != "ready")[0]
    st = dict(st)
    st["found"] = [dict(s) for _, s in found]
    return chip, st


# Where a chip can sit:
#   GROVE  the side port in I2C mode: the keyboard's bus, I2C1 (M5Stack's
#          Unit ID, a Trust&GO at 0x35).
#   GPIO   EXT header pins 3 (SDA) and 1 (SCL) as a bus of their own,
#          /dev/i2c-3, made while running by the root helper when no Cap is
#          on top (tools/ext_bus.py). Not I2C1 (EXT pins 8/10): an unpowered
#          chip there held the keyboard's bus down and the device restarted
#          in a loop.
EXT_BUS = "/dev/i2c-3"
SHARED_BUS = "/dev/i2c-1"


def where(bus: str) -> str:
    return "GPIO" if os.path.realpath(bus) == os.path.realpath(EXT_BUS) else "GROVE"


def chip_buses() -> list[str]:
    forced = os.environ.get("CZ_ATECC_BUS")
    if forced:
        return [forced]
    return [b for b in (SHARED_BUS, EXT_BUS) if os.path.exists(b)]


def scan_chips() -> list[tuple[ATECC, dict]]:
    """Every chip answering, one per (bus, address). Known chips are kept
    open (their config zone is read once) and checked with a cheap Info."""
    out, seen = [], set()
    for key, chip in list(_OPEN.items()):
        if not key.startswith("hw:"):
            continue
        try:
            chip.info()
        except (OSError, ChipError):
            _OPEN.pop(key, None)
            try:
                chip.t.close()
            except Exception:  # noqa: BLE001
                pass
            continue
        seen.add(key)
        out.append((chip, _status(chip)))
    for bus in chip_buses():
        for addr in ADDRESSES:
            key = f"hw:{bus}:{addr}"
            if key in seen:
                continue
            t = None
            try:
                t = I2CTransport(addr, bus)
                chip = ATECC(t)
                chip.info()
            except (OSError, ChipError, ImportError):
                if t is not None:
                    try:
                        os.close(t.fd)
                    except OSError:
                        pass
                continue
            _OPEN[key] = chip
            out.append((chip, _status(chip)))
    return out


def _status(chip: ATECC) -> dict:
    st = describe(chip, chip.t.address)
    bus = getattr(chip.t, "bus", SHARED_BUS)
    st["bus"], st["where"] = bus, where(bus)
    st["m5"] = chip.t.address == 0x35
    return st


_OPEN: dict = {}

# What Random returns while the chip's config zone is unlocked: not random.
BLANK_RANDOM = b"\xff\xff\x00\x00" * 8


def chip_entropy() -> bytes:
    """32 bytes from the chip's hardware random number generator, or b""
    if there's no chip, it fails, or it's a blank chip (which only returns
    a fixed test pattern). Only ever mixed in, never used alone."""
    try:
        chip, _ = open_chip()
        if chip is None:
            return b""
        r = chip.random()
    except Exception:  # noqa: BLE001 - no chip, bus error: just don't use it
        return b""
    if len(r) != 32 or r == BLANK_RANDOM or len(set(r)) < 8:
        return b""
    return r


_SIMS: dict = {}


def _sim_singleton(blank: bool):
    """CZ_SE=sim: a Trust&GO. CZ_SE=sim-blank: a full ATECC608B simulator
    (atecc_sim.Sim608) from the real chip's factory config, so the blank
    chip setup and PIN guard run end to end on the desktop and in tests."""
    key = "blank" if blank else "tng"
    if key not in _SIMS:
        seed = hashlib.sha256(key.encode()).digest()
        if blank:
            from .atecc_sim import Sim608
            _SIMS[key] = Sim608(seed=seed)
        else:
            _SIMS[key] = SimulatedChip(seed=seed)
    return _SIMS[key]


def serial_tag(chip: ATECC) -> str:
    """What the seed file keeps to recognise its chip (not the serial itself)."""
    return hashlib.sha256(chip.serial()).hexdigest()[:16]


def chip_answers(tag: str) -> bool:
    """Is the chip with this serial tag still connected? Cheap enough to ask
    every second: the chip already open answers an Info (one wake), and only
    if none is open is the bus scanned."""
    if os.environ.get("CZ_SE") in ("sim", "sim-blank", "none"):
        chip = find_chip(tag)
        try:
            return chip is not None and bool(chip.info())
        except (OSError, ChipError):
            return False
    known = False
    for key, chip in list(_OPEN.items()):
        if not key.startswith("hw:") or chip._config is None:
            continue
        try:
            if serial_tag(chip) != tag:
                continue
            known = True
            chip.info()
            return True
        except (OSError, ChipError):
            continue
    if known:
        return False          # the chip we know stopped answering: no bus scan (other add-ons)
    return find_chip(tag) is not None


def find_chip(tag: str) -> ATECC | None:
    """The connected chip whose serial_tag is `tag`, wherever it sits."""
    if os.environ.get("CZ_SE") in ("sim", "sim-blank", "none"):
        try:
            chip = open_chip()[0]
            return chip if chip is not None and serial_tag(chip) == tag else None
        except (OSError, ChipError):
            return None
    for chip, st in scan_chips():
        try:
            if serial_tag(chip) == tag:
                return chip
        except (OSError, ChipError):
            continue
    return None


_LOGGED: dict = {}


def _log_blank(chip: ATECC, addr: int) -> None:
    """A blank chip's revision and whole config zone, into the journal (the
    boot log on a test card), at most once a minute: at start, and again on
    opening HARDWARE or RESCAN. Read only: the blank-chip setup is checked
    against what the chip really holds before it writes anything. Nothing
    secret: a blank chip holds no keys yet."""
    try:
        cfg = chip.config()
        if time.monotonic() - _LOGGED.get(cfg, -1e9) < 60:
            return
        _LOGGED[cfg] = time.monotonic()
        rev = chip.info().hex()
        print(f"chip: blank ATECC608 at 0x{addr:02x}, revision {rev}, "
              f"config zone {cfg.hex()}", file=sys.stderr, flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"chip: blank ATECC608 at 0x{addr:02x}, config unreadable: {e}",
              file=sys.stderr, flush=True)


def describe(chip: ATECC, addr: int) -> dict:
    try:
        locked = chip.config_locked
        serial = chip.serial().hex()
    except ChipError as e:
        return {"state": "error", "error": str(e), "address": addr}
    if not locked:
        _log_blank(chip, addr)
        return {"state": "blank", "address": addr, "serial": serial,
                "kind": "Blank ATECC608"}
    from . import atecc_layout as L
    if L.is_ours(chip.config()):
        # set up by Insert Coin as a PIN guard (core/hw/blank_chip.py)
        return {"state": "guard", "address": addr, "serial": serial,
                "kind": "Insert Coin chip", "half": chip.config()[86] == 0x55}
    slot = chip.ecdh_slot()
    if slot is None:
        return {"state": "unusable", "address": addr, "serial": serial,
                "error": "no ECDH key slot"}
    return {"state": "ready", "address": addr, "serial": serial, "slot": slot,
            "kind": "Trust&GO" if addr == 0x35 else "ATECC608"}
