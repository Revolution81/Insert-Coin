"""
Two NFC readers, both built on ST's ST25R3916:

  Cap CC1101 & NFC   plugs onto the EXT header; the NFC chip and a CC1101
                     sub-GHz radio share SPI0.
  Unit NFC (U216)    a small Grove unit on I2C, address 0x50, on the side
                     port in I2C mode (core/hw/grove.py). That's I2C1, the
                     keyboard's bus, which the app must never open, so the
                     signer relays transfers to 0x50 alone (RelayI2C).

NFC: reader mode only, ISO 14443-A up to ISO-DEP (14443-4), which is what
Coinkite's SATSCARD and TAPSIGNER speak (core/cktap.py). The field is on
only while a TAP screen is up.

CC1101: this wallet never uses it. At start it's reset and put to sleep
(power-down), and HARDWARE shows it asleep. Nothing here can transmit on it.

Register map, commands and the start-up sequence follow M5Stack's
M5Unit-NFC library (MIT License, Copyright (c) 2025 M5Stack Technology
CO LTD), translated to Python over Linux spidev. Unverified on hardware:
which SPI bus/chip-selects the Cardputer Zero routes to the Cap
(CZ_NFC_SPI, CZ_CC1101_SPI), the supply setting (3.3 V assumed) and the
timing of a Python polling loop. tools/hwtest.py nfc steps through it.

CZ_NFC=sim-satscard|sim-tapsigner|none   simulator / disable
"""
from __future__ import annotations

import os
import time

# ------------------------------------------------------- ST25R3916 constants
OP_READ, OP_LOAD_FIFO, OP_READ_FIFO, SPACE_B = 0x40, 0x80, 0x9F, 0xFB
REG_IO1, REG_IO2, REG_OPCTRL, REG_MODE, REG_BITRATE, REG_ISO14443A = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05
REG_PT_DEF, REG_AUX_DEF = 0x08, 0x0A
REG_RX1, REG_RX2, REG_RX3, REG_RX4 = 0x0B, 0x0C, 0x0D, 0x0E
REG_NRT1, REG_TIMER_EMV = 0x10, 0x12
REG_MASK_MAIN, REG_IRQ_MAIN = 0x16, 0x1A
REG_FIFO1, REG_COLL = 0x1E, 0x20
REG_NTX1 = 0x22
REG_ANT1, REG_ANT2, REG_TXDRV, REG_PT_MOD = 0x26, 0x27, 0x28, 0x29
REG_EFD_ON, REG_EFD_OFF, REG_AUX_DISP, REG_IC_ID = 0x2A, 0x2B, 0x31, 0x3F
B_EMD, B_CORR1, B_CORR2, B_RES_AM = 0x05, 0x0C, 0x0D, 0x2A
B_OVER1, B_OVER2, B_UNDER1, B_UNDER2 = 0x30, 0x31, 0x32, 0x33

CMD_SET_DEFAULT, CMD_STOP, CMD_TX_CRC, CMD_TX_NOCRC = 0xC1, 0xC2, 0xC4, 0xC5
CMD_REQA, CMD_WUPA, CMD_RESET_RXGAIN, CMD_ADJUST_REG = 0xC6, 0xC7, 0xD5, 0xD6
CMD_INITIAL_FIELD_ON = 0xC8                  # RF collision avoidance, then the field
CMD_CLEAR_FIFO, CMD_TEST_ACCESS = 0xDB, 0xFC

EN, RX_EN, TX_EN, WU = 0x80, 0x40, 0x08, 0x04
ANTCL, NO_CRC_RX, DIS_CORR = 0x01, 0x80, 0x04
OSC_OK = 0x10
# 32-bit IRQ word: main << 24 | timer/nfc << 16 | error << 8 | passive target
I_OSC, I_RXS, I_RXE, I_TXE, I_COL = 0x80 << 24, 0x20 << 24, 0x10 << 24, 0x08 << 24, 0x04 << 24
I_NRE = 0x40 << 16
I_ERRORS = 0xB0 << 8          # crc, soft and hard framing (not parity: as M5Stack's library)
IC_TYPE = 0x05

FC = 13.56e6


class NFCError(Exception):
    pass


def crc_a(data: bytes) -> bytes:
    """ISO 14443-A CRC (init 0x6363, reflected 0x8408), little-endian."""
    crc = 0x6363
    for b in data:
        b ^= crc & 0xFF
        b = (b ^ (b << 4)) & 0xFF
        crc = (crc >> 8) ^ (b << 8) ^ (b << 3) ^ (b >> 4)
    return bytes([crc & 0xFF, crc >> 8])


def bcc(data: bytes) -> int:
    x = 0
    for b in data:
        x ^= b
    return x


# --------------------------------------------------------------- SPI bus
class SPI:
    def __init__(self, bus: int, dev: int, mode: int, hz: int = 4_000_000):
        import spidev                                   # apt: python3-spidev
        self.s = spidev.SpiDev()
        self.s.open(bus, dev)
        self.s.mode = mode
        self.s.max_speed_hz = hz

    def xfer(self, data: list[int]) -> list[int]:
        return self.s.xfer2(list(data))

    def close(self):
        self.s.close()


class GpioCsSPI(SPI):
    """SPI whose chip select is a plain GPIO. On the Cardputer Zero the Cap's
    NFC chip sits on GPIO22 (hardware CE0 is the screen, CE1 the CC1101), so
    the bus runs with no_cs and this pin frames each transfer."""

    def __init__(self, bus: int, dev: int, mode: int, cs: int, hz: int = 4_000_000):
        from .gpio import OutputPin
        super().__init__(bus, dev, mode, hz)
        try:
            self.s.no_cs = True                         # leave CE1 (the CC1101) high
            self.cs = OutputPin(cs, 1, "czwallet-nfc-cs")
        except Exception:
            self.s.close()
            raise

    def xfer(self, data: list[int]) -> list[int]:
        self.cs.set(0)
        try:
            return self.s.xfer2(list(data))
        finally:
            self.cs.set(1)

    def close(self):
        try:
            self.s.no_cs = False
        except Exception:  # noqa: BLE001
            pass
        self.s.close()
        self.cs.close()


# --------------------------------------------------------------- I2C bus
I2C_RDWR, I2C_M_RD = 0x0707, 0x0001
SHARED_BUS = "/dev/i2c-1"          # keyboard, I/O expander, codec: never from the app


class I2C:
    """The ST25R3916's I2C mode, behind the same xfer() as SPI: the first
    byte (and the space-B prefix) says whether it's a read; a read is a
    write of that header, a repeated start, then the data (as M5Stack's
    library does it). Writes are one message."""

    def __init__(self, path: str, address: int = 0x50, shared_ok: bool = False):
        if os.path.realpath(path) == os.path.realpath(SHARED_BUS) and not shared_ok and \
                os.environ.get("CZ_NFC_I2C_SHARED") != "1":
            raise NFCError("not on I2C1: it's the keyboard's bus")
        self.path, self.address = path, address
        self.fd = os.open(path, os.O_RDWR)

    @staticmethod
    def header_len(data) -> int:
        """0 for a write; else how many bytes of data are the read header."""
        b = data[0]
        if b == OP_READ_FIFO or 0x40 <= b <= 0x7F:
            return 1
        if b == SPACE_B and len(data) > 1 and 0x40 <= data[1] <= 0x7F:
            return 2
        return 0

    def _rdwr(self, msgs: list[tuple[int, bytes | int]]) -> bytes:
        import ctypes
        import fcntl

        class Msg(ctypes.Structure):
            _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                        ("len", ctypes.c_uint16), ("buf", ctypes.POINTER(ctypes.c_uint8))]

        class Data(ctypes.Structure):
            _fields_ = [("msgs", ctypes.POINTER(Msg)), ("nmsgs", ctypes.c_uint32)]
        arr = (Msg * len(msgs))()
        bufs = []
        for i, (flags, payload) in enumerate(msgs):
            if flags & I2C_M_RD:
                buf = (ctypes.c_uint8 * payload)()
                n = payload
            else:
                buf = (ctypes.c_uint8 * len(payload)).from_buffer_copy(bytes(payload))
                n = len(payload)
            bufs.append(buf)
            arr[i] = Msg(self.address, flags, n, ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)))
        fcntl.ioctl(self.fd, I2C_RDWR, Data(arr, len(msgs)))
        return bytes(bufs[-1]) if msgs[-1][0] & I2C_M_RD else b""

    def xfer(self, data: list[int]) -> list[int]:
        data = list(data)
        h = self.header_len(data)
        if not h:
            self._rdwr([(0, bytes(data))])
            return [0] * len(data)
        got = self._rdwr([(0, bytes(data[:h])), (I2C_M_RD, len(data) - h)])
        return [0] * h + list(got)

    def close(self):
        os.close(self.fd)


UNIT_ADDRESS = 0x50


class RelayI2C(I2C):
    """The NFC Unit on the side (Grove) port, in I2C mode: that's I2C1, the
    keyboard's bus, which the app never opens. The signer passes each
    transfer to address 0x50 only, after checking an ST25R3916 answers
    there (TrustedSigner.nfc_unit_xfer); every card byte is handled here,
    in the app, as for the Cap."""

    path = "GROVE"

    def __init__(self, relay, address: int = UNIT_ADDRESS):
        self.relay, self.address = relay, address

    def _rdwr(self, msgs):
        wire = [[f, p] if f & I2C_M_RD else [f, bytes(p).hex()] for f, p in msgs]
        return bytes.fromhex(self.relay(wire))

    def close(self):
        pass


def _spi_from_env(var: str, default: str, mode: int) -> SPI:
    bus, dev = os.environ.get(var, default).split(".")
    return SPI(int(bus), int(dev), mode)


# The Cap CC1101 & NFC on the Cardputer Zero's EXT header (M5's Cap-Bus map,
# matched pin for pin to the Zero's header): SPI0 CLK/MOSI/MISO, CC1101 CS
# on CE1 (GPIO7, spidev0.1), NFC CS on GPIO22, NFC IRQ on GPIO23, the Cap's
# power switch on GPIO26, CC1101 GDO0 on GPIO14 (the UART's TX!).
CAP_POWER = 26
CAP_NFC_CS = 22
_CAP: dict = {}


class _Skip(Exception):
    pass


EXT_BUS = "/dev/i2c-3"          # EXT pins 3/1 as I2C for a secure chip (tools/ext_bus.py)


def _cap_power() -> None:
    """Switch the Cap on (once per process). Refused while GPIO23/26 are a
    secure chip's I2C bus."""
    if "power" in _CAP:
        return
    if os.path.exists(os.environ.get("CZ_EXT_BUS", EXT_BUS)):
        raise OSError("EXT pins are a chip's I2C bus")
    from .gpio import OutputPin
    pin = int(os.environ.get("CZ_CAP_POWER", CAP_POWER))
    _CAP["power"] = OutputPin(pin, 1, "czwallet-cap-power")
    time.sleep(0.05)


def release_cap() -> None:
    """Let go of the Cap's power pin (GPIO26), so the chip bus can have it."""
    pin = _CAP.pop("power", None)
    if pin is not None:
        try:
            pin.set(0)
        finally:
            pin.close()


def _cap_nfc_spi() -> SPI:
    spec = os.environ.get("CZ_NFC_SPI", "0.1")
    bus, dev = spec.split(".")
    cs = os.environ.get("CZ_NFC_CS", str(CAP_NFC_CS))
    if cs == "hw":                                       # the spidev's own CE line
        return SPI(int(bus), int(dev), 1)
    return GpioCsSPI(int(bus), int(dev), 1, int(cs))


# --------------------------------------------------------------- ST25R3916
class ST25R3916:
    def __init__(self, spi, vdd_5v: bool = False, i2c: bool = False):
        self.spi = spi                                 # SPI, or I2C (same xfer)
        self.vdd_5v = vdd_5v
        self.i2c = i2c
        self.field = False
        # Extra wall-clock time on top of the chip's own timer. Over the
        # Unit's I2C relay one register read is a few ms, so a host-side
        # deadline equal to the chip's could pass between two reads while a
        # frame was still arriving (0.9.12: "garbled answer" on a good tap).
        # The chip's no-response timer still ends a silent wait early.
        self.slack_ms = 250 if i2c else 20

    # register access ---------------------------------------------------
    def read(self, reg: int, n: int = 1) -> bytes:
        return bytes(self.spi.xfer([OP_READ | reg] + [0] * n)[1:])

    def read8(self, reg: int) -> int:
        return self.read(reg)[0]

    def write(self, reg: int, *vals: int):
        self.spi.xfer([reg & 0x3F] + list(vals))

    def write_b(self, reg: int, val: int):
        self.spi.xfer([SPACE_B, reg & 0x3F, val])

    def modify(self, reg: int, set_bits: int, clear_bits: int):
        self.write(reg, (self.read8(reg) & ~clear_bits | set_bits) & 0xFF)

    def cmd(self, c: int, *data: int):
        self.spi.xfer([c] + list(data))

    def irqs(self) -> int:
        return int.from_bytes(self.read(REG_IRQ_MAIN, 4), "big")

    def wait(self, mask: int, timeout_ms: float) -> int:
        """Collect interrupts until one in `mask` (or the chip's own
        no-response timer) fires, or timeout_ms + slack_ms pass. Always reads
        once more after the deadline, so a slow bus can't miss the end."""
        end = time.monotonic() + (timeout_ms + self.slack_ms) / 1000
        seen = 0
        while True:
            late = time.monotonic() > end
            seen |= self.irqs()
            if seen & (mask | I_NRE) or late:
                return seen if seen & mask else seen | I_NRE

    def fifo_count(self) -> tuple[int, int]:
        s1, s2 = self.read(REG_FIFO1, 2)
        return s1 | ((s2 & 0xC0) << 2), (s2 >> 1) & 0x07

    def fifo_read(self, n: int) -> bytes:
        return bytes(self.spi.xfer([OP_READ_FIFO] + [0] * n)[1:]) if n else b""

    def fifo_load(self, data: bytes):
        self.spi.xfer([OP_LOAD_FIFO] + list(data))

    def tx_count(self, nbytes: int, nbits: int = 0):
        v = ((nbytes & 0x1FF) << 3) | (nbits & 7)
        self.write(REG_NTX1, v >> 8, v & 0xFF)

    def set_timeout(self, ms: float):
        """No-response timer, in 4096/fc steps (timer control nrt_step=1)."""
        nrt = min(0xFFFF, max(1, round((ms / 1000) / (4096 / FC))))
        self.write(REG_NRT1, nrt >> 8, nrt & 0xFF)

    # setup -------------------------------------------------------------
    def identity(self) -> tuple[int, int]:
        v = self.read8(REG_IC_ID)
        return (v >> 3) & 0x1F, v & 0x07

    def start(self):
        for _ in range(5):
            kind, rev = self.identity()
            if kind == IC_TYPE and rev:
                break
            time.sleep(0.02)
        else:
            raise NFCError("no ST25R3916 answering on " + ("I2C" if self.i2c else "SPI"))
        self.cmd(CMD_STOP)
        self.modify(REG_OPCTRL, 0, TX_EN | RX_EN)
        time.sleep(0.002)
        self.cmd(CMD_SET_DEFAULT)
        self.cmd(CMD_TEST_ACCESS, 0x04, 0x10)          # overheat-protection workaround
        # SPI: MISO pull-downs + IO drive level; I2C: drive level only (and
        # i2c_thd 0: the Pi's I2C runs at 100 kHz). 3.3 V supply unless told.
        self.write(REG_IO1, 0x00)
        self.write(REG_IO2, (0x04 if self.i2c else 0x1C) | (0x00 if self.vdd_5v else 0x80))
        self.write(REG_TXDRV, (13 & 0x0F) << 4)
        self.modify(REG_IO1, 0x07, 0x07)                # no MCU clock output
        self.write_b(B_RES_AM, 0x80)
        self.modify(REG_IO2, 0x20, 0)                   # AAT D/A on
        self.write_b(B_RES_AM, 0x00)
        self.write(REG_EFD_ON, 0x13)
        self.write(REG_EFD_OFF, 0x02)
        self.modify(REG_PT_DEF, 0x50, 0xF0)
        self.write(REG_PT_MOD, 0x5F)
        self.write_b(B_EMD, 0x40)
        self.write(REG_ANT1, 0x82)
        self.write(REG_ANT2, 0x82)
        self.modify(REG_OPCTRL, 0x03, 0)                # external field detector: auto
        self.cmd(CMD_CLEAR_FIFO)
        self.write(REG_MASK_MAIN, 0xFF, 0xFF, 0x00, 0xFF)
        self.irqs()
        if not self.read8(REG_OPCTRL) & EN:             # oscillator on
            self.modify(REG_MASK_MAIN, 0, 0x80)
            self.irqs()
            self.modify(REG_OPCTRL, EN, 0)
            got = self.wait(I_OSC, 50)
            self.modify(REG_MASK_MAIN, 0x80, 0)
            if not got & I_OSC and not self.read8(REG_AUX_DISP) & OSC_OK:
                raise NFCError("NFC oscillator didn't start")
        self.write(REG_MASK_MAIN, 0, 0, 0, 0)
        self.cmd(CMD_ADJUST_REG)
        time.sleep(0.005)
        self._nfc_a()

    def _nfc_a(self):
        self.cmd(CMD_STOP)
        self.modify(REG_OPCTRL, 0, WU)
        self.write(REG_MODE, 0x08 | 0x01)               # initiator, ISO14443A, nfc_ar auto
        self.write(REG_BITRATE, 0x00)                   # 106 kbit/s both ways
        self.write(REG_ISO14443A, 0x00)
        self.modify(REG_AUX_DEF, 0, DIS_CORR)
        for reg, val in ((B_OVER1, 0x40), (B_OVER2, 0x03), (B_UNDER1, 0x40), (B_UNDER2, 0x03),
                         (B_CORR1, 0x47), (B_CORR2, 0x00)):
            self.write_b(reg, val)
        self.write(REG_RX1, 0x08)
        self.write(REG_RX2, 0x2D)
        self.write(REG_RX3, 0xD8)
        self.write(REG_RX4, 0x22)
        self.cmd(CMD_RESET_RXGAIN)
        self.write(REG_MASK_MAIN, 0, 0, 0, 0x02)
        # nrt step 4096/fc (set_timeout counts in those); mrt step 64/fc, so the
        # receiver opens ~75 us after sending. 0.9.11 had mrt step 512/fc (that
        # is M5Stack's *card emulation* setting): the receiver stayed shut
        # ~600 us, past the card's answer to REQA at ~90 us, so no card was
        # ever heard (found 8 Dec on the device, Cap and Unit alike)
        self.write(REG_TIMER_EMV, 0x01)

    def field_on(self):
        """As M5Stack's library: the chip's own collision avoidance switches
        the field on, then the transmitter and receiver are enabled."""
        self.cmd(CMD_STOP)
        self.cmd(CMD_INITIAL_FIELD_ON)
        time.sleep(0.005)
        self.modify(REG_OPCTRL, TX_EN | RX_EN, 0)
        self.field = True
        time.sleep(0.005)                               # guard time before the first command

    def field_off(self):
        self.cmd(CMD_STOP)
        self.modify(REG_OPCTRL, 0, TX_EN | RX_EN)
        self.field = False

    # frames ------------------------------------------------------------
    def _receive(self, timeout_ms: float, want: int = 1) -> bytes:
        irq = self.wait(I_RXE | I_COL, timeout_ms)
        if irq & I_COL:
            raise NFCError("more than one card in the field")
        if not irq & I_RXE:
            if irq & I_RXS:                             # started, never ended
                # the end may be a read away: look once more before giving up
                irq |= self.wait(I_RXE, self.slack_ms)
            if not irq & I_RXE:
                if irq & I_ERRORS:
                    raise NFCError("garbled answer")
                if not irq & I_RXS:
                    raise NFCError("no answer")
                # as M5Stack's library: a start without an end, read what came
                end = time.monotonic() + timeout_ms / 1000
                while self.fifo_count()[0] < want and time.monotonic() < end:
                    pass
        # An error flag together with the end of the frame: read it anyway,
        # the CRC check decides (as M5Stack's library)
        n, _ = self.fifo_count()
        return self.fifo_read(n)

    def transceive(self, frame: bytes, timeout_ms: float = 10, crc: bool = True) -> bytes:
        """Send with CRC; return the answer with its CRC checked and removed."""
        self.set_timeout(timeout_ms)
        self.write(REG_ISO14443A, 0x00)
        self.modify(REG_AUX_DEF, 0, NO_CRC_RX)
        self.irqs()
        self.cmd(CMD_CLEAR_FIFO)
        self.fifo_load(frame)
        self.tx_count(len(frame))
        self.cmd(CMD_TX_CRC if crc else CMD_TX_NOCRC)
        rx = self._receive(timeout_ms, 3)
        if len(rx) < 3 or crc_a(rx[:-2]) != rx[-2:]:
            raise NFCError("bad CRC")
        return rx[:-2]

    def reqa(self) -> bytes | None:
        self.set_timeout(4)
        self.write(REG_ISO14443A, ANTCL)
        self.modify(REG_AUX_DEF, NO_CRC_RX, 0)
        self.irqs()
        self.cmd(CMD_CLEAR_FIFO)
        self.cmd(CMD_REQA)
        irq = self.wait(I_RXE | I_RXS | I_COL, 4)
        if not irq & (I_RXE | I_RXS):
            return None
        time.sleep(0.001)
        n, _ = self.fifo_count()
        atqa = self.fifo_read(n)
        return atqa[:2] if len(atqa) >= 2 else None

    def select(self) -> tuple[bytes, int]:
        """Anticollision and select, cascade levels 1-3 (one card only).
        Returns (UID, SAK)."""
        uid = b""
        for level in (1, 2, 3):
            sel = 0x91 + 2 * level
            self.set_timeout(8)
            self.write(REG_ISO14443A, ANTCL)
            self.modify(REG_AUX_DEF, 0, NO_CRC_RX)      # as M5Stack's library
            self.irqs()
            self.cmd(CMD_CLEAR_FIFO)
            self.fifo_load(bytes([sel, 0x20]))
            self.tx_count(2)
            self.cmd(CMD_TX_NOCRC)
            got = self._receive(8, 5)
            if len(got) != 5 or bcc(got[:4]) != got[4]:
                raise NFCError("anticollision failed")
            sak = self.transceive(bytes([sel, 0x70]) + got, 8)
            if not sak:
                raise NFCError("no SAK")
            uid += got[1:4] if got[0] == 0x88 else got[:4]
            if not sak[0] & 0x04:                       # UID complete
                return uid, sak[0]
        raise NFCError("UID too long")

    def close(self):
        try:
            self.field_off()
        except Exception:  # noqa: BLE001
            pass
        # hand back the bus and the chip-select pin: a RESCAN opens them
        # again (left open, the next probe got "GPIO22 in use" and the
        # CC1101 read 0xFF because spidev0.1 was still in no_cs mode)
        try:
            self.spi.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- ISO-DEP
FSC_TABLE = [16, 24, 32, 40, 48, 64, 96, 128, 256]
FSDI = 5                                           # we take frames of up to 64 bytes
RETRIES = 2                                        # R(NAK)s per block before giving up


class IsoDep:
    """ISO 14443-4 block protocol over a transceive(frame, timeout) function:
    RATS, I-blocks with chaining both ways, R-ACK, WTX."""

    def __init__(self, transceive):
        self.tx = transceive
        self.bn = 0
        self.fsc = 32
        self.fwt_ms = 77
        self.frames = self.resends = 0                 # for the log: the last exchange

    def rats(self) -> bytes:
        # FSD 64, CID 0: as M5Stack's library. The card chains longer answers
        # into 64-byte frames, each short enough to read whole over the relay
        # (0.9.12 asked for 256-byte frames)
        ats = None
        for attempt in range(2):                       # a lost RATS may be sent again
            try:
                ats = self.tx(bytes([0xE0, FSDI << 4]), 10)
                break
            except NFCError:
                if attempt:
                    raise
        if not ats or ats[0] != len(ats):
            raise NFCError("bad ATS")
        t0 = ats[1] if len(ats) > 1 else 0x02
        self.fsc = FSC_TABLE[min(t0 & 0x0F, 8)]
        i = 2 + bool(t0 & 0x10)                        # skip TA
        if t0 & 0x20 and len(ats) > i:                 # TB: FWI in the high nibble
            fwi = ats[i] >> 4
            self.fwt_ms = min(5000, 256 * 16 / FC * (1 << fwi) * 1000 + 5)
        self.bn = 0
        return ats

    def exchange(self, inf: bytes) -> bytes:
        self.frames = self.resends = 0
        room = self.fsc - 3                            # PCB + CRC
        chunks = [inf[i:i + room] for i in range(0, len(inf), room)] or [b""]
        for k, chunk in enumerate(chunks):
            last = k == len(chunks) - 1
            pcb = 0x02 | self.bn | (0 if last else 0x10)
            resp = self._send(bytes([pcb]) + chunk)
            self.bn ^= 1
            if not last:
                if resp[0] & 0xF6 != 0xA2:            # expect R(ACK)
                    raise NFCError("card didn't acknowledge")
        out = b""
        while True:
            if resp[0] & 0xE2 != 0x02:
                raise NFCError("unexpected block from the card")
            out += resp[1:]
            if not resp[0] & 0x10:
                return out
            resp = self._send(bytes([0xA2 | self.bn]))     # R(ACK): next part
            self.bn ^= 1

    def _tx(self, frame: bytes, timeout_ms: float) -> bytes:
        """One block; a lost or damaged answer is asked for again with
        R(NAK) (ISO 14443-4 rule 4), up to RETRIES times."""
        try:
            return self.tx(frame, timeout_ms)
        except NFCError as e:
            if "more than one card" in str(e):
                raise
            err = e
        for _ in range(RETRIES):
            self.resends += 1
            try:
                r = self.tx(bytes([0xB2 | self.bn]), timeout_ms)
            except NFCError as e:
                err = e
                continue
            if (r and r[0] & 0xF6 == 0xA2 and frame[0] & 0xF2 == 0x02
                    and not frame[0] & 0x10):
                # R(ACK) to our R(NAK): the card never got our block. Again.
                try:
                    return self.tx(frame, timeout_ms)
                except NFCError as e:
                    err = e
                    continue
            return r
        raise err

    def _send(self, frame: bytes) -> bytes:
        self.frames += 1
        resp = self._tx(frame, self.fwt_ms)
        for _ in range(60):                            # S(WTX): card wants more time
            if not resp or resp[0] & 0xF7 != 0xF2:
                break
            wtxm = resp[1] & 0x3F
            resp = self._tx(bytes([0xF2, wtxm]), self.fwt_ms * max(1, wtxm))
        if not resp:
            raise NFCError("empty block")
        return resp

    def apdu(self, data: bytes) -> tuple[bytes, int]:
        r = self.exchange(data)
        if len(r) < 2:
            raise NFCError("short APDU reply")
        return r[:-2], int.from_bytes(r[-2:], "big")


# --------------------------------------------------------------- readers
class Tag:
    def __init__(self, uid: bytes, transmit):
        self.uid = uid
        self.transmit = transmit


class Reader:
    """Hardware reader: poll() finds one ISO-DEP card, or returns None."""
    kind = "ST25R3916"

    def __init__(self, chip: ST25R3916):
        self.chip = chip

    TRIES = 3

    def poll(self) -> Tag | None:
        """A card that answered but then failed to connect is tried again
        with the field switched off and on (it starts over), TRIES times in
        all, before the error is shown."""
        for attempt in range(self.TRIES):
            if not self.chip.field:
                self.chip.field_on()
                self._log("field on")
            try:
                return self._activate()
            except NFCError as e:
                self._log(f"failed (try {attempt + 1}): {e}")
                if attempt == self.TRIES - 1 or "not a tap card" in str(e):
                    raise
                self.chip.field_off()
                time.sleep(0.01)
        return None

    def _activate(self) -> Tag | None:
        step = "waking it"
        try:
            atqa = self.chip.reqa()
            if atqa is None:
                self._log("no card")
                return None
            self._log(f"card answered: ATQA {atqa.hex()}")
            step = "selecting it"
            uid, sak = self.chip.select()
            self._log(f"selected: UID {len(uid)} bytes, SAK {sak:02x}")
            if not sak & 0x20:
                raise NFCError("that card doesn't speak ISO-DEP (not a tap card)")
            step = "opening it"
            dep = IsoDep(self.chip.transceive)
            ats = dep.rats()
            self._log(f"ISO-DEP: ATS {len(ats)} bytes, frame {dep.fsc}, wait {dep.fwt_ms:.0f} ms")
            return Tag(uid, self._logged(dep))
        except NFCError as e:
            if "(" in str(e) or "not a tap card" in str(e):
                raise
            raise NFCError(f"{e} ({step})") from e

    def _logged(self, dep):
        """The card's APDU function, logging failures (never the data)."""
        def apdu(data: bytes):
            try:
                r, sw = dep.apdu(data)
            except NFCError as e:
                self._log(f"exchange failed: {e}")
                raise NFCError(f"{e} (talking to it)") from e
            self._log(f"reply: {len(r)} bytes, sw {sw:04x}, {dep.frames} frames, "
                      f"{dep.resends} resent")
            return r, sw
        return apdu

    def _log(self, what: str) -> None:
        """To the boot log, each change once (no card numbers or data)."""
        if what != getattr(self, "_last", None):
            self._last = what
            import sys
            print(f"nfc: {what}", file=sys.stderr, flush=True)

    def stop(self):
        self.chip.field_off()
        self._log("field off")

    def close(self):
        self.chip.close()


class SimReader:
    """Simulator: a card is in the field while `present` is True."""
    kind = "simulated"

    def __init__(self, card):
        self.card = card
        self.present = False
        self.field = False

    def poll(self) -> Tag | None:
        self.field = True
        if not self.present:
            return None
        return Tag(b"\x04\x5a\x11\x22\x33\x44\x55", self.card.transmit)

    def stop(self):
        self.field = False

    def close(self):
        self.field = False


# ---------------------------------------------------------------- CC1101
class CC1101:
    """Only ever reset and put to sleep."""
    SRES, SIDLE, SPWD = 0x30, 0x36, 0x39
    PARTNUM, VERSION = 0x30, 0x31

    def __init__(self, spi: SPI):
        self.spi = spi

    def status(self, reg: int) -> int:
        return self.spi.xfer([reg | 0xC0, 0])[1]            # burst bit = status register

    IOCFG0, GDO_HIZ = 0x02, 0x2E

    def sleep(self) -> dict:
        self.spi.xfer([self.SRES])
        time.sleep(0.002)
        part, ver = self.status(self.PARTNUM), self.status(self.VERSION)
        # after reset GDO0 puts out a clock, and on the Zero GDO0 is wired to
        # the UART's TX pin (the Grove port): tri-state it so the fingerprint
        # sensor's line is left alone
        self.spi.xfer([self.IOCFG0, self.GDO_HIZ])
        self.spi.xfer([self.SIDLE])
        self.spi.xfer([self.SPWD])
        ok = part == 0x00 and ver in (0x04, 0x14)
        return {"state": "asleep" if ok else "unknown", "version": ver}


# ---------------------------------------------------------------- discovery
_SIM: dict = {}


def sim_reader() -> SimReader | None:
    return _SIM.get("reader")


def open_reader(unit_relay=None, cap: bool = True) -> tuple[object | None, dict]:
    """(reader or None, status for HARDWARE). Also puts the CC1101 to sleep.
    cap: look for the Cap on the EXT header (not while a chip has its pins).
    unit_relay: the signer's relay to the NFC Unit on the side port."""
    mode = os.environ.get("CZ_NFC", "auto")
    if mode == "none":
        return None, {"state": "absent"}
    if mode.startswith("sim"):
        if os.environ.get("CZ_NFC_SIM_READER") == "unit" and unit_relay is None:
            return None, {"state": "absent", "errors": ["Grove: not in I2C mode"]}
        if "reader" not in _SIM:
            from core.cktap import SimSatscard, SimTapsigner
            card = SimTapsigner() if mode == "sim-tapsigner" else SimSatscard()
            _SIM["reader"] = SimReader(card)
        unit = os.environ.get("CZ_NFC_SIM_READER") == "unit"
        return _SIM["reader"], {"state": "ready", "kind": "simulated",
                                "reader": "unit" if unit else "cap",
                                "where": "GROVE" if unit else "GPIO",
                                "bus": "I2C (simulated)" if unit else "SPI (simulated)",
                                "subghz": {"state": "absent" if unit else "asleep"}}
    errors = []
    sub = {"state": "absent"}
    if not cap:
        errors.append("Cap: EXT pins hold a chip")
    try:
        if not cap:
            raise _Skip
        _cap_power()
    except _Skip:
        pass
    except Exception as e:  # noqa: BLE001 - no GPIO access, or the chip's bus owns it
        errors.append(f"Cap power: {e}"[:40])
    if not errors:
        try:
            cc = _spi_from_env("CZ_CC1101_SPI", "0.1", mode=0)
            try:
                sub = CC1101(cc).sleep()
            finally:
                cc.close()                             # the NFC side reuses this spidev
        except Exception as e:  # noqa: BLE001
            sub = {"state": "absent", "error": str(e)[:40]}
    try:                                               # the Cap, on SPI
        if errors:
            raise _Skip
        bus = _cap_nfc_spi()
        chip = ST25R3916(bus, vdd_5v=os.environ.get("CZ_NFC_5V") == "1")
        try:
            chip.start()
        except Exception:
            bus.close()
            raise
        kind, rev = chip.identity()
        return Reader(chip), {"state": "ready", "reader": "cap", "kind": f"ST25R3916 rev {rev}",
                              "where": "GPIO", "bus": "SPI", "subghz": sub}
    except _Skip:
        pass
    except Exception as e:  # noqa: BLE001 - no Cap, no spidev, wrong bus
        errors.append(f"Cap: {e}"[:40])
    try:                                               # the Unit, on the side port
        if unit_relay is None:
            raise NFCError("side port not in I2C mode")
        bus = RelayI2C(unit_relay)
        chip = ST25R3916(bus, vdd_5v=os.environ.get("CZ_NFC_5V") == "1", i2c=True)
        try:
            chip.start()
        except Exception:
            bus.close()
            raise
        kind, rev = chip.identity()
        return Reader(chip), {"state": "ready", "reader": "unit", "kind": f"ST25R3916 rev {rev}",
                              "where": "GROVE", "bus": f"I2C (side port) 0x{bus.address:02x}",
                              "subghz": sub}
    except Exception as e:  # noqa: BLE001 - no Unit, no bus
        if unit_relay is not None:                     # else it wasn't looked for
            errors.append(f"Unit: {e}"[:40])
    return None, {"state": "absent", "error": errors[0], "errors": errors, "subghz": sub}
