"""
A simulated ATECC608B that enforces the rules the blank-chip setup relies
on, so the setup and PIN code can be tested before a real chip is locked.

It answers the same packets as the real chip (same transport interface as
atecc.I2CTransport: wake, sleep, command). Its rules follow Microchip's
public documents, CryptoAuthLib and COLDCARD's ae.c/pins.c. Where the
behaviour isn't public in full (the complete datasheet is under NDA), it
takes the STRICTER reading, so code that works here should work on the
chip; each such point is marked ASSUMED and gets checked on test chip #1:

- ASSUMED: every use of a LimitedUse key (here: the HMAC with the attempt
  key) adds one to Counter0, and the key is refused once Counter0 reaches
  the CountMatch value (COLDCARD counts failures as Counter0 - last good,
  and never adds to the counter on a failed attempt itself).
- ASSUMED: ReqAuth gates using a key (GenDig, CheckMac, MAC, HMAC,
  DeriveKey), not reading or writing the slot it's the ReadKey/WriteKey of.
- ASSUMED: data slots can't be read before the data zone is locked.
- Sleep (or a power cut) forgets TempKey and any authorization.
"""
from __future__ import annotations

import hashlib
import hmac
import os

from . import atecc_proto as P
from .atecc import BLANK_608B_CONFIG, crc16

OP_INFO, OP_READ, OP_WRITE, OP_LOCK, OP_NONCE = 0x30, 0x02, 0x12, 0x17, 0x16
OP_GENDIG, OP_CHECKMAC, OP_MAC, OP_SHA, OP_COUNTER = 0x15, 0x28, 0x08, 0x47, 0x24
OP_DERIVEKEY, OP_RANDOM = 0x1C, 0x1B

OK, MISCOMPARE, PARSE, EXEC = 0x00, 0x01, 0x03, 0x0F
COUNTER_MAX = 2097151


class Refused(Exception):
    def __init__(self, status: int, why: str):
        super().__init__(why)
        self.status = status


WATCHDOG_MS = 1000      # the real chip's is 1.3 s (typical); kept shorter here for margin


def _cost_ms(op: int, pkt: bytes) -> float:
    """Roughly what a command takes on the device: its execution time (the
    driver waits EXEC_MS), plus the I2C transfer and the Linux overhead."""
    from .atecc import EXEC_MS
    return EXEC_MS.get(op, 50) + 3 + len(pkt) * 0.1


class Sim608:
    """Also models the chip's watchdog: from wake, the chip has about 1.3 s
    before it falls asleep (forgetting TempKey and any CheckMac
    authorization), and it refuses a command that won't finish in time
    (status 0xEE). longest_awake_ms says how close any wake came."""

    def __init__(self, config: bytes = BLANK_608B_CONFIG, seed: bytes | None = None):
        self.config = bytearray(config)
        rnd = seed or os.urandom(32)
        self.config[2:4] = rnd[:2]
        self.config[8:12] = rnd[2:6]
        self.data = [bytearray(32) for _ in range(16)]
        self.counters = [0, 0]
        self.awake = False
        self.awake_ms = 0.0
        self.longest_awake_ms = 0.0
        self.log: list[tuple] = []            # (opcode, p1, p2) of every command
        self.unplugged = False
        self._forget()

    # ---------------------------------------------------------- state
    def _forget(self):
        self.tempkey = None          # (value, source_random, gendig_slot or None)
        self.auth = None             # slot authorized by CheckMac
        self.hmac_key = None

    @property
    def sn(self) -> bytes:
        return bytes(self.config[0:4] + self.config[8:13])

    @property
    def config_locked(self) -> bool:
        return self.config[87] != 0x55

    @property
    def data_locked(self) -> bool:
        return self.config[86] != 0x55

    def slot_config(self, slot):
        return int.from_bytes(self.config[20 + 2 * slot:22 + 2 * slot], "little")

    def key_config(self, slot):
        return int.from_bytes(self.config[96 + 2 * slot:98 + 2 * slot], "little")

    def match_value(self) -> int | None:
        cm = self.config[18]
        if not (self.config_locked and cm & 0x01):
            return None
        raw = self.data[cm >> 4]
        return int.from_bytes(raw[0:4], "little") & ~31

    # ------------------------------------------------------ transport
    def wake(self):
        if self.unplugged:
            raise OSError("no chip")
        if not self.awake:
            self.awake_ms = 0.0
        self.awake = True

    def sleep(self):
        self.awake = False
        self._forget()

    def close(self):
        self.sleep()

    def unplug(self):
        self.unplugged = True
        self.sleep()

    def command(self, pkt: bytes, opcode: int) -> bytes:
        if self.unplugged:
            raise OSError("no chip")
        if not self.awake:
            raise OSError("chip asleep: no ACK")
        cost = _cost_ms(pkt[2] if len(pkt) > 2 else 0, pkt)
        if self.awake_ms + cost > WATCHDOG_MS:
            return self._reply(bytes([0xEE]))     # won't finish before the watchdog
        self.awake_ms += cost
        self.longest_awake_ms = max(self.longest_awake_ms, self.awake_ms)
        body = pkt[1:]
        n = body[0]
        if crc16(body[:n - 2]) != body[n - 2:n]:
            return self._reply(bytes([0xFF]))
        op, p1 = body[1], body[2]
        p2 = body[3] | (body[4] << 8)
        data = bytes(body[5:n - 2])
        self.log.append((op, p1, p2))
        try:
            out = self._run(op, p1, p2, data)
        except Refused as r:
            if op not in (OP_CHECKMAC,):
                self.tempkey = None
            return self._reply(bytes([r.status]))
        return self._reply(out if out else bytes([OK]))

    @staticmethod
    def _reply(data: bytes) -> bytes:
        body = bytes([len(data) + 3]) + data
        return body + crc16(body)

    # ------------------------------------------------------- commands
    def _run(self, op, p1, p2, data):
        h = {OP_INFO: self._info, OP_READ: self._read, OP_WRITE: self._write,
             OP_LOCK: self._lock, OP_NONCE: self._nonce, OP_GENDIG: self._gendig,
             OP_CHECKMAC: self._checkmac, OP_MAC: self._mac, OP_SHA: self._sha,
             OP_COUNTER: self._counter, OP_DERIVEKEY: self._derivekey,
             OP_RANDOM: self._random}.get(op)
        if h is None:
            raise Refused(PARSE, f"opcode {op:#x} not simulated")
        return h(p1, p2, data)

    def _info(self, p1, p2, data):
        return bytes.fromhex("00006003")

    def _use_key(self, slot: int, *, need_random: bool = True) -> bytes:
        """The rules for using a slot's key in a crypto command."""
        if not self.data_locked:
            raise Refused(EXEC, "keys can't be used before the data zone is locked")
        kc, sc = self.key_config(slot), self.slot_config(slot)
        if kc & 0x40 and need_random and not (self.tempkey and self.tempkey[1]):
            raise Refused(EXEC, f"slot {slot} needs a random TempKey")
        if kc & 0x80 and self.auth != (kc >> 8) & 0x0F:
            raise Refused(EXEC, f"slot {slot} needs authorization by slot {(kc >> 8) & 0x0F}")
        if sc & 0x20:                                   # LimitedUse (ASSUMED behaviour)
            match = self.match_value()
            if match is not None:
                if self.counters[0] >= match:
                    raise Refused(EXEC, f"slot {slot} used up (Counter0 at CountMatch)")
                self.counters[0] += 1
        return bytes(self.data[slot])

    def _read(self, p1, p2, data):
        zone, big = p1 & 0x03, bool(p1 & 0x80)
        if zone == 0:
            start = ((p2 >> 3) & 0x1F) * 32 if big else (p2 & 0x1F) * 4
            return bytes(self.config[start:start + (32 if big else 4)])
        if zone != 2 or not big:
            raise Refused(PARSE, "only 32-byte data reads are simulated")
        slot, block = (p2 >> 3) & 0x0F, p2 >> 8
        if block:
            raise Refused(PARSE, "only block 0 of a slot is simulated")
        if not self.data_locked:
            raise Refused(EXEC, "data reads before the data lock (ASSUMED refused)")
        sc = self.slot_config(slot)
        value = bytes(self.data[slot])
        if not sc & 0x80:                               # not secret: clear read
            return value
        if not sc & 0x40:
            raise Refused(EXEC, f"slot {slot} is secret and not readable")
        tk = self.tempkey
        if not tk or tk[2] != (sc & 0x0F):
            raise Refused(EXEC, f"slot {slot} needs a GenDig of slot {sc & 0x0F} first")
        self.tempkey = None
        return P.read_decrypt(value, tk[0])

    def _write(self, p1, p2, data):
        zone, big = p1 & 0x03, bool(p1 & 0x80)
        if zone == 0:
            if self.config_locked:
                raise Refused(EXEC, "config zone is locked")
            if big or len(data) != 4:
                raise Refused(PARSE, "config is written 4 bytes at a time")
            word = p2 & 0x1F
            if word < 4 or word == 21:
                raise Refused(EXEC, f"config word {word} isn't writable")
            self.config[word * 4:word * 4 + 4] = data
            return b""
        if zone != 2 or not big:
            raise Refused(PARSE, "only 32-byte data writes are simulated")
        slot, block = (p2 >> 3) & 0x0F, p2 >> 8
        if block:
            raise Refused(PARSE, "only block 0 of a slot is simulated")
        if not self.config_locked:
            raise Refused(EXEC, "data writes need the config zone locked")
        if not self.data_locked:                       # setup: clear writes to any slot
            if len(data) != 32:
                raise Refused(PARSE, "32 bytes")
            self.data[slot][:] = data
            return b""
        sc = self.slot_config(slot)
        wc = sc >> 12
        if wc == 0:
            if len(data) != 32:
                raise Refused(PARSE, "32 bytes")
            self.data[slot][:] = data
            return b""
        if not wc & 0x4:
            raise Refused(EXEC, f"slot {slot} can never be written")
        if len(data) != 64:
            raise Refused(PARSE, "an encrypted write is 32 bytes and a 32-byte MAC")
        tk = self.tempkey
        self.tempkey = None
        if not tk or tk[2] != (sc >> 8) & 0x0F:
            raise Refused(EXEC, f"slot {slot} needs a GenDig of slot {(sc >> 8) & 0x0F} first")
        plain = P.read_decrypt(data[:32], tk[0])
        if not hmac.compare_digest(P.write_mac(tk[0], p1, p2, self.sn, plain), data[32:]):
            raise Refused(EXEC, "write MAC wrong")
        self.data[slot][:] = plain
        return b""

    def _lock(self, p1, p2, data):
        if p1 & 0x03 == 0:
            if self.config_locked:
                raise Refused(EXEC, "already locked")
            if not p1 & 0x80 and crc16(bytes(self.config)) != p2.to_bytes(2, "little"):
                raise Refused(EXEC, "config CRC doesn't match")
            self.config[87] = 0x00
            return b""
        if p1 & 0x03 == 1:
            if not self.config_locked:
                raise Refused(EXEC, "lock the config zone first")
            if self.data_locked:
                raise Refused(EXEC, "already locked")
            if not p1 & 0x80:
                raise Refused(PARSE, "data lock with CRC isn't simulated")
            self.config[86] = 0x00
            return b""
        raise Refused(PARSE, "lock mode not simulated")

    def _nonce(self, p1, p2, data):
        if p1 & 0x03 not in (0, 1) or len(data) != 20:
            raise Refused(PARSE, "only random nonces are simulated")
        rand = os.urandom(32)
        self.tempkey = (P.nonce_tempkey(rand, data, p1 & 0x03), True, None)
        return rand

    def _gendig(self, p1, p2, data):
        if not self.tempkey:
            raise Refused(EXEC, "no TempKey")
        if p1 == P.GENDIG_ZONE_DATA:
            slot = p2 & 0x0F
            value = self._use_key(slot)
            self.tempkey = (P.gendig_data(value, slot, self.sn, self.tempkey[0]),
                            self.tempkey[1], slot)
        elif p1 == P.GENDIG_ZONE_COUNTER:
            self.tempkey = (P.gendig_counter(p2, self.counters[p2], self.sn, self.tempkey[0]),
                            self.tempkey[1], None)
        else:
            raise Refused(PARSE, "GenDig zone not simulated")
        return b""

    def _checkmac(self, p1, p2, data):
        if p1 != 0x01 or len(data) != 77:
            raise Refused(PARSE, "only CheckMac mode 1 is simulated")
        tk = self.tempkey
        self.tempkey = None
        if not tk or not tk[1]:
            raise Refused(EXEC, "CheckMac needs a random TempKey")
        self.tempkey = tk                               # for _use_key's ReqRandom check
        key = self._use_key(p2 & 0x0F)
        self.tempkey = None
        want = P.checkmac_response(key, tk[0], data[64:77], self.sn)
        if not hmac.compare_digest(want, data[32:64]):
            self.auth = None
            raise Refused(MISCOMPARE, "CheckMac miscompare")
        self.auth = p2 & 0x0F
        return b""

    def _mac(self, p1, p2, data):
        if not p1 & P.MAC_BLOCK2_TEMPKEY or p1 & P.MAC_BLOCK1_TEMPKEY:
            raise Refused(PARSE, "only MAC with the slot key and TempKey is simulated")
        tk = self.tempkey
        if not tk or bool(p1 & P.MAC_SOURCE_FLAG) == tk[1]:
            raise Refused(EXEC, "TempKey missing or its source doesn't match the mode")
        key = self._use_key(p2 & 0x0F)
        self.tempkey = None
        return P.mac_response(p1, p2 & 0x0F, key, tk[0], self.sn)

    def _sha(self, p1, p2, data):
        mode = p1 & 0x07
        if mode == 4:                                   # HMAC start with a slot's key
            self.hmac_key = self._use_key(p2 & 0x0F, need_random=False)
            return b""
        if mode == 2 and self.hmac_key is not None:     # finalize
            key, self.hmac_key = self.hmac_key, None
            return hmac.new(key, data[:p2], hashlib.sha256).digest()
        raise Refused(EXEC, "SHA mode not simulated or no HMAC started")

    def _counter(self, p1, p2, data):
        if p2 not in (0, 1):
            raise Refused(PARSE, "counter 0 or 1")
        if p1 == 1:
            if self.counters[p2] >= COUNTER_MAX:
                raise Refused(EXEC, "counter at its maximum")
            self.counters[p2] += 1
        elif p1 != 0:
            raise Refused(PARSE, "counter mode")
        return self.counters[p2].to_bytes(4, "little")

    def _derivekey(self, p1, p2, data):
        slot = p2 & 0x0F
        wc = self.slot_config(slot) >> 12
        if not wc & 0x2 or wc & 0x8:
            raise Refused(EXEC, f"slot {slot} doesn't allow DeriveKey without a MAC")
        tk = self.tempkey
        if not tk or not tk[1]:
            raise Refused(EXEC, "DeriveKey needs a random TempKey")
        parent = self._use_key(slot)
        self.tempkey = None
        self.data[slot][:] = P.derive_key_roll(parent, slot, self.sn, tk[0], p1)
        return b""

    def _random(self, p1, p2, data):
        if not self.config_locked:
            return bytes([0xFF, 0xFF, 0x00, 0x00] * 8)  # what an unlocked chip gives
        return os.urandom(32)
