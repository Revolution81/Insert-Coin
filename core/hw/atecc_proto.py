"""
ATECC608 host-side maths: what the wallet computes so it agrees with the
chip on TempKey, digests and MACs without the secrets ever crossing the
wires in clear. Pure functions, no I/O.

Each follows the byte layout of Microchip's CryptoAuthLib (lib/host/
atca_host.c: atcah_nonce, atcah_gen_dig, atcah_check_mac, atcah_mac,
atcah_write_auth_mac, atcah_encode_counter_match) and COLDCARD's ae.c,
which drives the same chip. tests/test_atecc_proto.py checks every
function against CryptoAuthLib's own C, compiled from source, on random
inputs. `sn` is always the chip's 9-byte serial number.
"""
from __future__ import annotations

import hashlib

OP_NONCE, OP_GENDIG, OP_MAC, OP_CHECKMAC, OP_WRITE = 0x16, 0x15, 0x08, 0x28, 0x12
OP_DERIVEKEY = 0x1C

GENDIG_ZONE_DATA = 0x02
GENDIG_ZONE_COUNTER = 0x04

# MAC mode bits
MAC_BLOCK2_TEMPKEY = 0x01        # second 32 bytes are TempKey (else the challenge)
MAC_BLOCK1_TEMPKEY = 0x02        # first 32 bytes are TempKey (else the slot's key)
MAC_SOURCE_FLAG = 0x04
MAC_INCLUDE_OTP_88 = 0x10
MAC_INCLUDE_OTP_64 = 0x20
MAC_INCLUDE_SN = 0x40


def _sha(*parts: bytes) -> bytes:
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def _check(name: str, value: bytes, size: int) -> None:
    if len(value) != size:
        raise ValueError(f"{name} must be {size} bytes, got {len(value)}")


def nonce_tempkey(rand_out: bytes, num_in: bytes, mode: int = 0x00) -> bytes:
    """Nonce in random mode (0 or 1): TempKey = SHA-256(RandOut, NumIn,
    0x16, mode, 0x00). NumIn is the host's 20 bytes, RandOut the chip's 32."""
    _check("rand_out", rand_out, 32)
    _check("num_in", num_in, 20)
    if mode not in (0x00, 0x01):
        raise ValueError("only Nonce's random modes are used")
    return _sha(rand_out, num_in, bytes([OP_NONCE, mode, 0x00]))


def gendig_data(slot_value: bytes, slot: int, sn: bytes, tempkey: bytes) -> bytes:
    """GenDig over a data slot (zone 2): the new TempKey."""
    _check("slot_value", slot_value, 32)
    _check("sn", sn, 9)
    _check("tempkey", tempkey, 32)
    if not 0 <= slot <= 15:
        raise ValueError("slot is 0..15")
    return _sha(slot_value, bytes([OP_GENDIG, GENDIG_ZONE_DATA, slot, 0x00,
                                   sn[8], sn[0], sn[1]]), bytes(25), tempkey)


def gendig_counter(counter: int, value: int, sn: bytes, tempkey: bytes) -> bytes:
    """GenDig over a monotonic counter (zone 4): proves its value to us."""
    _check("sn", sn, 9)
    _check("tempkey", tempkey, 32)
    if counter not in (0, 1):
        raise ValueError("counter is 0 or 1")
    return _sha(bytes(32), bytes([OP_GENDIG, GENDIG_ZONE_COUNTER, counter, 0x00,
                                  sn[8], sn[0], sn[1], 0x00]),
                value.to_bytes(4, "little"), bytes(20), tempkey)


def checkmac_response(slot_key: bytes, block2: bytes, other_data: bytes, sn: bytes,
                      otp: bytes | None = None) -> bytes:
    """ClientResp for CheckMac: SHA-256 over the slot's key, the second
    block (TempKey in mode 0x01, which is how it's used here), OtherData
    and the serial number's fixed bytes."""
    _check("slot_key", slot_key, 32)
    _check("block2", block2, 32)
    _check("other_data", other_data, 13)
    _check("sn", sn, 9)
    msg = bytearray(88)
    msg[0:32] = slot_key
    msg[32:64] = block2
    msg[64:68] = other_data[0:4]
    if otp is not None:
        _check("otp", otp, 8)
        msg[68:76] = otp
    msg[76:79] = other_data[4:7]
    msg[79] = sn[8]
    msg[80:84] = other_data[7:11]
    msg[84:86] = sn[0:2]
    msg[86:88] = other_data[11:13]
    return _sha(bytes(msg))


def mac_response(mode: int, key_id: int, block1: bytes, block2: bytes, sn: bytes,
                 otp: bytes | None = None) -> bytes:
    """What the MAC command returns, for checking a TempKey we expect (the
    wallet's way of telling a real chip from a man in the middle)."""
    _check("block1", block1, 32)
    _check("block2", block2, 32)
    _check("sn", sn, 9)
    head = bytes([OP_MAC, mode, key_id & 0xFF, key_id >> 8])
    if mode & MAC_INCLUDE_OTP_88:
        _check("otp", otp or b"", 11)
        mid = bytes(otp)
    else:
        mid = (bytes(otp[:8]) if (mode & MAC_INCLUDE_OTP_64 and otp) else bytes(8)) + bytes(3)
    full_sn = mode & MAC_INCLUDE_SN
    tail = (bytes([sn[8]]) + (sn[4:8] if full_sn else bytes(4))
            + sn[0:2] + (sn[2:4] if full_sn else bytes(2)))
    return _sha(block1, block2, head, mid, tail)


def write_encrypted(data: bytes, tempkey: bytes) -> bytes:
    """An encrypted Write's input: the 32 bytes XOR TempKey."""
    _check("data", data, 32)
    _check("tempkey", tempkey, 32)
    return bytes(a ^ b for a, b in zip(data, tempkey))


def write_mac(tempkey: bytes, p1: int, p2: int, sn: bytes, data: bytes) -> bytes:
    """An encrypted Write's input MAC, over the plain data."""
    _check("tempkey", tempkey, 32)
    _check("sn", sn, 9)
    _check("data", data, 32)
    return _sha(tempkey, bytes([OP_WRITE, p1, p2 & 0xFF, p2 >> 8, sn[8], sn[0], sn[1]]),
                bytes(25), data)


def read_decrypt(cipher: bytes, tempkey: bytes) -> bytes:
    """An encrypted Read's reply, back to plain (the same XOR)."""
    return write_encrypted(cipher, tempkey)


def counter_match(value: int) -> bytes:
    """The 32 bytes for the CountMatch slot: the match value (a multiple of
    32) little-endian, twice, then zeros."""
    if value % 32 or not 0 <= value <= 2097151:
        raise ValueError("a count match is a multiple of 32, at most 2097151")
    v = value.to_bytes(4, "little")
    return v + v + bytes(24)


def data_p2(slot: int, block: int = 0, offset: int = 0) -> int:
    """Param2 addressing a 32-byte block (or a 4-byte word) of a data slot."""
    return (block << 8) | (slot << 3) | offset


def derive_key_roll(parent: bytes, slot: int, sn: bytes, tempkey: bytes, mode: int = 0x00) -> bytes:
    """DeriveKey (Roll, target = parent): the slot's new value. Used to
    destroy a key: the TempKey comes from a random nonce nobody keeps."""
    _check("parent", parent, 32)
    _check("sn", sn, 9)
    _check("tempkey", tempkey, 32)
    return _sha(parent, bytes([OP_DERIVEKEY, mode, slot & 0xFF, slot >> 8, sn[8], sn[0], sn[1]]),
                bytes(25), tempkey)
