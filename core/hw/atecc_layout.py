"""
The config zone Insert Coin writes to a blank ATECC608B, and what each slot
is for. Once the config zone is locked none of this can change, so every
slot the plan will ever need is laid out here, used now or not.

Based on COLDCARD's Mk4 layout (mk4-bootloader/ae_config.h), which runs
the same chip in the same role, with Insert Coin's changes:

- the I2C address stays 0xC0 (0x60): COLDCARD writes 0xE1 because its chip
  talks on a single wire, and on I2C that would lose the chip for good;
- slot 7 is a second PIN digest (duress) instead of COLDCARD's ECC key for
  its second chip, and slot 10 the duress secret, read with slot 7;
- slots 8 and 11-14 are kept as spare secret slots.

See docs/BLANK_CHIP.md for the steps and the project's secure-chip plan.
"""
from __future__ import annotations

from .atecc import BLANK_608B_CONFIG

# slot numbers
PAIRING = 1        # shared with this device: unlocks the PIN slots; also the IO key
STRETCH = 2        # random HMAC key, never leaves the chip (spare: Argon2 stretches)
MAIN_PIN = 3       # digest of the main PIN (via ATTEMPT); unlocks the secret
ATTEMPT = 4        # random HMAC key, LimitedUse: every PIN attempt counts
LAST_GOOD = 5      # Counter0 after the last right PIN
MATCH_COUNT = 6    # Counter0 value where ATTEMPT stops for good
DURESS_PIN = 7     # digest of the duress PIN
SPARE_8 = 8
SECRET = 9         # 32 random bytes, mixed into the vault key
DURESS_SECRET = 10
SPARES = (11, 12, 13, 14)

TRY_LIMIT = 13     # wrong PINs in a row before the chip refuses for good (data: can change)

# SlotConfig and KeyConfig, slot 0..15 (16-bit values as the chip reads them)
SLOT_CONFIG = (
    0x0000,  # 0  unused, plain data
    0x218F,  # 1  pairing: secret, never readable, never written (DeriveKey roll only)
    0x808F,  # 2  stretch: secret, never written after the data lock
    0x438F,  # 3  main PIN: secret, encrypted writes with itself
    0x80AF,  # 4  attempt: secret, LimitedUse (Counter0), never written
    0x4300,  # 5  last good: readable, encrypted writes with slot 3
    0x4300,  # 6  match count: readable, encrypted writes with slot 3
    0x478F,  # 7  duress PIN: secret, encrypted writes with itself
    0x43C3,  # 8  spare: secret, encrypted read/write with slot 3
    0x43C3,  # 9  secret: encrypted read with slot 3, encrypted write with slot 3
    0x47C7,  # 10 duress secret: encrypted read/write with slot 7
    0x43C3,  # 11 spare
    0x43C3,  # 12 spare
    0x43C3,  # 13 spare
    0x438F,  # 14 spare: secret, encrypted writes with slot 3
    0x0000,  # 15 unused
)
KEY_CONFIG = (
    0x003C,  # 0
    0x005C,  # 1  ReqRandom
    0x01BC,  # 2  ReqAuth by slot 1
    0x01FC,  # 3  ReqRandom, ReqAuth by slot 1
    0x01BC,  # 4  ReqAuth by slot 1
    0x01DC,  # 5  ReqRandom, ReqAuth by slot 1
    0x01DC,  # 6
    0x01FC,  # 7  like slot 3
    0x03DC,  # 8  ReqRandom, ReqAuth by slot 3
    0x03DC,  # 9
    0x07DC,  # 10 ReqRandom, ReqAuth by slot 7
    0x03DC,  # 11
    0x03DC,  # 12
    0x03DC,  # 13
    0x01DC,  # 14
    0x003C,  # 15
)

I2C_ADDRESS_BYTE = 0xC0           # address 0x60, as the chip ships
COUNT_MATCH = (MATCH_COUNT << 4) | 0x01   # CountMatch on, key in slot 6
CHIP_OPTIONS = 0x1502             # IO protection key = slot 1, ECDH/KDF output protected


def config_for(current: bytes) -> bytes:
    """The 128 bytes to write, starting from what the chip holds now: bytes
    0-15 (serial, revision, I2C enable) and 84-89 (UserExtra, locks, slot
    locks) are the chip's own and are never written."""
    if len(current) != 128:
        raise ValueError("a config zone is 128 bytes")
    c = bytearray(current)
    c[16] = I2C_ADDRESS_BYTE
    c[17] = 0x00
    c[18] = COUNT_MATCH
    c[19] = 0x00                              # ChipMode as shipped
    for slot in range(16):
        c[20 + 2 * slot:22 + 2 * slot] = SLOT_CONFIG[slot].to_bytes(2, "little")
        c[96 + 2 * slot:98 + 2 * slot] = KEY_CONFIG[slot].to_bytes(2, "little")
    c[52:68] = bytes.fromhex("ffffffff00000000ffffffff00000000")   # counters at zero
    c[68:84] = bytes(16)                      # UseLock, VolatileKeyPermission, SecureBoot,
    c[72] = 0xF0                              # KdflvLoc as COLDCARD's (no KDF IV), rest zero
    c[90:92] = CHIP_OPTIONS.to_bytes(2, "little")
    c[92:96] = bytes(4)                       # X509 formats: none
    problems = check(bytes(c), current)
    if problems:
        raise ValueError("; ".join(problems))
    return bytes(c)


def is_ours(config: bytes) -> bool:
    """A config zone Insert Coin wrote and locked: the slot and key
    settings, CountMatch and ChipOptions all as laid out here."""
    if len(config) != 128 or config[87] == 0x55 or config[18] != COUNT_MATCH:
        return False
    if config[90:92] != CHIP_OPTIONS.to_bytes(2, "little"):
        return False
    for slot in range(16):
        if config[20 + 2 * slot:22 + 2 * slot] != SLOT_CONFIG[slot].to_bytes(2, "little"):
            return False
        if config[96 + 2 * slot:98 + 2 * slot] != KEY_CONFIG[slot].to_bytes(2, "little"):
            return False
    return True


def check(planned: bytes, current: bytes) -> list[str]:
    """Everything that must hold before a config zone may be written or
    locked. An empty list means it's safe."""
    out = []
    if len(planned) != 128:
        return ["not 128 bytes"]
    if planned[0:16] != current[0:16]:
        out.append("bytes 0-15 (serial, revision, I2C enable) would change")
    if planned[84:90] != current[84:90]:
        out.append("bytes 84-89 (UserExtra, lock bytes, slot locks) would change")
    if planned[16] != 0xC0:
        out.append(f"I2C address byte is {planned[16]:#04x}: the chip would stop answering at 0x60")
    if not planned[14] & 0x01:
        out.append("I2C would be switched off")
    if planned[0:2] != b"\x01\x23" or planned[12] != 0xEE:
        out.append("not an ATECC608 serial number")
    if planned[4:8] != bytes.fromhex("00006003"):
        out.append(f"revision {planned[4:8].hex()} isn't the ATECC608B this layout was made for")
    if current[87] != 0x55:
        out.append("the config zone is already locked")
    if current[86] != 0x55:
        out.append("the data zone is already locked")
    if planned[18] != COUNT_MATCH:
        out.append("CountMatch isn't on slot 6")
    for slot in (PAIRING, STRETCH, MAIN_PIN, ATTEMPT, DURESS_PIN, SECRET, DURESS_SECRET):
        sc = int.from_bytes(planned[20 + 2 * slot:22 + 2 * slot], "little")
        if not sc & 0x80:
            out.append(f"slot {slot} isn't secret")
    sc4 = int.from_bytes(planned[20 + 2 * ATTEMPT:22 + 2 * ATTEMPT], "little")
    if not sc4 & 0x20:
        out.append("the attempt key isn't LimitedUse: the try limit wouldn't hold")
    return out


def describe(config: bytes) -> list[str]:
    """Readable lines for a config zone (the DRY RUN shows these)."""
    lines = [f"I2C address {config[16] >> 1:#04x}, CountMatch {config[18]:#04x}, "
             f"ChipOptions {int.from_bytes(config[90:92], 'little'):#06x}"]
    for slot in range(16):
        sc = int.from_bytes(config[20 + 2 * slot:22 + 2 * slot], "little")
        kc = int.from_bytes(config[96 + 2 * slot:98 + 2 * slot], "little")
        lines.append(f"slot {slot:2d}: {sc:04x} {kc:04x}")
    return lines


def default_blank() -> bytes:
    return BLANK_608B_CONFIG
