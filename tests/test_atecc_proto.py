"""ATECC608 host maths (core/hw/atecc_proto.py) against Microchip's own.

tests/data_atecc_kat.json holds answers from CryptoAuthLib 3.9's C
(lib/host/atca_host.c, compiled from source with a small harness) for
random inputs: 10 of each calculation. Set CZ_CAL_HARNESS to that
harness's path to compare 200 fresh random cases as well."""
import json
import os
import random
import subprocess

import pytest

from core.hw import atecc_proto as p

KAT = json.load(open(os.path.join(os.path.dirname(__file__), "data_atecc_kat.json")))
H = bytes.fromhex


def mine(kind, args):
    if kind == "nonce":
        return p.nonce_tempkey(H(args[0]), H(args[1]), args[2]).hex()
    if kind == "gendig":
        return p.gendig_data(H(args[0]), args[1], H(args[2]), H(args[3])).hex()
    if kind == "gendigc":
        return p.gendig_counter(args[0], args[1], H(args[2]), H(args[3])).hex()
    if kind == "checkmac":
        return p.checkmac_response(H(args[0]), H(args[1]), H(args[2]), H(args[3])).hex()
    if kind == "mac":
        return p.mac_response(args[0], args[1], H(args[2]), H(args[3]), H(args[4])).hex()
    if kind == "writemac":
        tk, p1, p2, sn, data = H(args[0]), args[1], args[2], H(args[3]), H(args[4])
        return p.write_encrypted(data, tk).hex() + " " + p.write_mac(tk, p1, p2, sn, data).hex()
    if kind == "cmatch":
        return p.counter_match(args[0])[:8].hex()
    raise AssertionError(kind)


@pytest.mark.parametrize("case", KAT, ids=lambda c: c["kind"])
def test_matches_microchip(case):
    assert mine(case["kind"], case["args"]) == case["want"]


def test_every_kind_is_covered():
    assert {c["kind"] for c in KAT} == {"nonce", "gendig", "gendigc", "checkmac",
                                        "mac", "writemac", "cmatch"}


def test_layout_matches_coldcard():
    """COLDCARD's ae.c builds the same messages by hand: GenDig and the
    write MAC with SN[8]=0xEE, SN[0:2]=0x01 0x23, as every 608 has."""
    import hashlib
    sn = bytes.fromhex("0123d3e5401aff81ee")
    key, tk, data = bytes(range(32)), bytes(range(32, 64)), bytes(range(64, 96))
    want = hashlib.sha256(key + bytes([0x15, 2, 9, 0, 0xEE, 0x01, 0x23]) + bytes(25) + tk).digest()
    assert p.gendig_data(key, 9, sn, tk) == want
    want = hashlib.sha256(tk + bytes([0x12, 0x82, 6 << 3, 0, 0xEE, 0x01, 0x23]) + bytes(25)
                          + data).digest()
    assert p.write_mac(tk, 0x82, p.data_p2(6), sn, data) == want


def test_counter_match_rules():
    assert p.counter_match(1024)[:8] == (1024).to_bytes(4, "little") * 2
    assert p.counter_match(1024)[8:] == bytes(24)
    for bad in (1, 33, -32, 2097152):
        with pytest.raises(ValueError):
            p.counter_match(bad)


def test_rejects_wrong_sizes():
    with pytest.raises(ValueError):
        p.nonce_tempkey(bytes(31), bytes(20))
    with pytest.raises(ValueError):
        p.gendig_data(bytes(32), 16, bytes(9), bytes(32))
    with pytest.raises(ValueError):
        p.checkmac_response(bytes(32), bytes(32), bytes(12), bytes(9))


@pytest.mark.skipif(not os.environ.get("CZ_CAL_HARNESS"), reason="CryptoAuthLib harness not built")
def test_fresh_random_cases_against_the_c():
    rng = random.Random()
    lines, cases = [], []
    for i in range(200):
        r = lambda n: bytes(rng.getrandbits(8) for _ in range(n))  # noqa: E731
        sn, tk = r(9), r(32)
        kind = ("gendig", "checkmac", "writemac", "nonce")[i % 4]
        if kind == "gendig":
            v, s = r(32), rng.randrange(16)
            lines.append(f"gendig {v.hex()} {s} {sn.hex()} {tk.hex()}")
            cases.append(p.gendig_data(v, s, sn, tk).hex())
        elif kind == "checkmac":
            k, od = r(32), r(13)
            lines.append(f"checkmac {k.hex()} {tk.hex()} {od.hex()} {sn.hex()}")
            cases.append(p.checkmac_response(k, tk, od, sn).hex())
        elif kind == "writemac":
            data, p2 = r(32), p.data_p2(rng.randrange(16), rng.randrange(3))
            lines.append(f"writemac {tk.hex()} 82 {p2:04x} {sn.hex()} {data.hex()}")
            cases.append(p.write_encrypted(data, tk).hex() + " " + p.write_mac(tk, 0x82, p2, sn, data).hex())
        else:
            ro, ni = r(32), r(20)
            lines.append(f"nonce {ro.hex()} {ni.hex()} 00")
            cases.append(p.nonce_tempkey(ro, ni).hex())
    ref = subprocess.run([os.environ["CZ_CAL_HARNESS"]], input="\n".join(lines) + "\n",
                         capture_output=True, text=True, check=True).stdout.split("\n")
    assert cases == ref[:len(cases)]
