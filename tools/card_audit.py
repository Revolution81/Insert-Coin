"""
card_audit.py: attack a copy of a TEST wallet's microSD card the way a thief
with a PC would, and say what they'd get.

Use it on a test wallet only. Never type your real seed or PIN into a PC.

  1. Make an image of the test card. On Windows: Win32 Disk Imager, pick the
     card's drive, type a file name (e.g. card.img), press "Read".
  2. py -m pip install argon2-cffi cryptography embit
  3. py tools\\card_audit.py card.img
     It asks for the test wallet's PIN and, optionally, its words.

What it does, without using any of the wallet's own code:

  A. Finds every copy of the seed file (seed.vault) anywhere in the image,
     including old copies left in free space by earlier saves.
  B. For each copy, tries the PIN you give it the way a thief would: Argon2
     on a PC, then AES-GCM. A copy locked to a secure chip must NOT open
     with the PIN alone (the key also needs the chip's answer). A wallet
     with no chip will open: that's the control, so you can see the test
     really works.
  C. Searches the whole image for anything that should never be in plain
     text: the words (whole or any 3 in a row), the seed, the master keys,
     account xpubs and the first addresses (needs `embit` and the words),
     plus anything you pass with --find, and the PIN if it's 6+ long.

What it can't see: blocks the card itself has remapped internally (wear
levelling). Those never show up in an image, from this tool or a thief's.

Exit code 0 = nothing found that a thief could use without the chip.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import mmap
import os
import re
import sys
import time

try:
    from argon2.low_level import Type, hash_secret_raw
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    sys.exit("Needs: py -m pip install argon2-cffi cryptography   (embit too, for addresses)")

VAULT_START = re.compile(rb'\{"v": \d+, "network": "')
MAX_VAULT = 16384


def b64(s: str) -> bytes:
    return base64.b64decode(s)


# ------------------------------------------------------------ seed file copies
def find_vaults(data) -> list[dict]:
    """Every parseable seed.vault body in the image, deduplicated by content."""
    seen, out = {}, []
    dec = json.JSONDecoder()
    for m in VAULT_START.finditer(data):
        chunk = bytes(data[m.start():m.start() + MAX_VAULT]).decode("latin-1")
        try:
            body, _ = dec.raw_decode(chunk)
        except ValueError:
            continue                                   # a torn or overwritten copy
        if not isinstance(body, dict) or "kdf" not in body or "slots" not in body:
            continue
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        if key in seen:
            seen[key]["offsets"].append(m.start())
            continue
        rec = {"body": body, "offsets": [m.start()]}
        seen[key] = rec
        out.append(rec)
    return out


def aad(body: dict, slot: int) -> bytes:
    """The authenticated header, rebuilt from the file format (core/vault.py docs)."""
    head = {x: body[x] for x in ("v", "network", "max_tries", "pp_stored")}
    head["salt"] = body["kdf"]["salt"]
    if body.get("se"):
        head["se"] = body["se"]
    if body.get("bc"):
        head["bc"] = body["bc"]
    head["slot"] = slot
    return json.dumps(head, sort_keys=True).encode()


def chip_of(body: dict) -> dict | None:
    """The chip a copy is locked to: "se" (M5 / Trust&GO) or "bc" (a blank
    ATECC608 set up by Insert Coin)."""
    return body.get("bc") or body.get("se") or None


def pin_only_key(pin: str, body: dict) -> bytes:
    k = body["kdf"]
    return hash_secret_raw(pin.encode(), b64(k["salt"]), time_cost=k["t"], memory_cost=k["m"],
                           parallelism=k["p"], hash_len=32, type=Type.ID)


def try_open(key: bytes, body: dict):
    for slot in (0, 1):
        s = body["slots"][slot]
        try:
            raw = AESGCM(key).decrypt(b64(s["nonce"]), b64(s["ct"]), aad(body, slot))
        except Exception:
            continue
        n = int.from_bytes(raw[:2], "big")
        return json.loads(raw[2:2 + n]), slot
    return None


# ------------------------------------------------------------ what to look for
def secrets_from_words(words: str, passphrase: str, network: str) -> list[tuple[str, str]]:
    """(label, text) pairs that must never appear in plain text."""
    ws = words.split()
    out = [("the words", " ".join(ws))]
    for i in range(len(ws) - 2):
        out.append((f"words {i + 1}-{i + 3} in a row", " ".join(ws[i:i + 3])))
    try:
        from embit import bip32, bip39, script
        from embit.networks import NETWORKS
    except ImportError:
        print("  (embit not installed: searching for the words only, not keys or addresses)")
        return out
    try:
        seed = bip39.mnemonic_to_seed(" ".join(ws), password=passphrase)
    except ValueError:
        print("  (those words fail the BIP39 checksum: typo? Searching for the words only)")
        return out
    out.append(("the seed (hex)", seed.hex()))
    out.append(("the entropy (hex)", bip39.mnemonic_to_bytes(" ".join(ws)).hex()))
    nets = {"main": ["main"], "bitcoin": ["main"]}.get(network, ["main", "test", "regtest", "signet"])
    for netname in dict.fromkeys(nets + ["main"]):
        net = NETWORKS.get(netname)
        if net is None:
            continue
        root = bip32.HDKey.from_seed(seed, version=net["xprv"])
        out.append((f"master private key ({netname})", root.to_base58()))
        coin = 0 if netname == "main" else 1
        for purpose, kind in ((84, "wpkh"), (86, "tr"), (49, "sh-wpkh"), (44, "pkh")):
            acct = root.derive(f"m/{purpose}h/{coin}h/0h")
            out.append((f"account xprv {purpose}' ({netname})", acct.to_base58()))
            out.append((f"account xpub {purpose}' ({netname})", acct.to_public().to_base58(version=net["xpub"])))
            for change in (0, 1):
                for i in range(20):
                    pub = acct.derive([change, i]).key.get_public_key()
                    sc = {"wpkh": lambda: script.p2wpkh(pub), "tr": lambda: script.p2tr(pub),
                          "sh-wpkh": lambda: script.p2sh(script.p2wpkh(pub)),
                          "pkh": lambda: script.p2pkh(pub)}[kind]()
                    out.append((f"address {purpose}' {'change' if change else 'receive'} #{i} ({netname})",
                                sc.address(net)))
        for path, label in (("m/48h/{c}h/0h/2h", "multisig 48'/2'"), ("m/48h/{c}h/0h/1h", "multisig 48'/1'")):
            acct = root.derive(path.format(c=coin))
            out.append((f"account xpub {label} ({netname})", acct.to_public().to_base58(version=net["xpub"])))
    return out


TOKEN = re.compile(rb"[a-z0-9]{20,}")
CHUNK, OVERLAP = 64 << 20, 4096


def search(data, needles: list[tuple[str, str]]) -> list[tuple[str, int, bytes]]:
    """One pass over the image, lower-cased chunk by chunk. Keys, addresses
    and hex are matched as whole tokens against a set; the word phrases (any
    case, separated by spaces, commas, dashes or newlines) by one regex."""
    tokens, phrases = {}, []
    for label, text in needles:
        t = text.lower()
        if " " in t or len(t) < 20 or not t.isalnum():
            phrases.append((label, t))
        else:
            tokens[t.encode()] = label
    rx = None
    if phrases:
        pats = [b"(?P<p%d>%s)" % (k, rb"[\s,\-]+".join(re.escape(w.encode()) for w in t.split(" ")))
                for k, (_, t) in enumerate(phrases)]
        rx = re.compile(b"|".join(pats))
    hits, seen = [], set()
    total = len(data)
    for start in range(0, total, CHUNK):
        end = min(total, start + CHUNK + OVERLAP)
        low = bytes(data[start:end]).lower()
        found = []
        if tokens:
            for m in TOKEN.finditer(low):
                if m.group() in tokens:
                    found.append((tokens[m.group()], m.start(), m.end()))
        if rx:
            for m in rx.finditer(low):
                found.append((phrases[int(m.lastgroup[1:])][0], m.start(), m.end()))
        for label, a, b in found:
            off = start + a
            if (label, off) in seen:
                continue                               # from the overlap
            seen.add((label, off))
            hits.append((label, off, bytes(data[max(0, off - 40):start + b + 40])))
        if total > 2 * CHUNK:
            print(f"\r  {min(end, total) / total:4.0%}", end="", flush=True)
    if total > 2 * CHUNK:
        print()
    return hits


def printable(b: bytes) -> str:
    return "".join(chr(c) if 32 <= c < 127 else "." for c in b)


# ------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", help="card image (or a copied seed.vault file)")
    ap.add_argument("--pin", help="the TEST wallet's PIN (asked if left out)")
    ap.add_argument("--words", help="the TEST wallet's words (asked if left out; Enter to skip)")
    ap.add_argument("--passphrase", default="", help="BIP39 passphrase, if the test wallet has one")
    ap.add_argument("--find", action="append", default=[], help="any other text to look for (repeatable)")
    a = ap.parse_args()

    print("Insert Coin card audit. TEST WALLETS ONLY.\n")
    pin = a.pin
    while pin is None:
        pin = getpass.getpass("Test wallet PIN (hidden): ")
        if getpass.getpass("Same PIN again: ") != pin:
            print("They don't match; again.")
            pin = None
    words = a.words if a.words is not None else input("Test wallet words (Enter to skip): ").strip()
    words = " ".join(words.lower().split())

    size = os.path.getsize(a.image)
    with open(a.image, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        print(f"\nImage: {a.image}, {size / 1e9:.2f} GB\n")
        problems = []

        # A + B -------------------------------------------------------
        print("A/B. Seed file copies, and whether the PIN alone opens them")
        t0 = time.time()
        vaults = find_vaults(data)
        print(f"  found {len(vaults)} different cop{'y' if len(vaults) == 1 else 'ies'} "
              f"({time.time() - t0:.0f} s)")
        if not vaults:
            print("  No seed file found. Is this the right card, with a wallet on it?")
            problems.append("no seed file found")
        opened_words, network, any_chip = None, "", False
        for n, v in enumerate(vaults, 1):
            body = v["body"]
            network = network or body.get("network", "")
            chip = bool(chip_of(body))
            any_chip |= chip
            where = ", ".join(f"{o / 1e6:.1f} MB" for o in v["offsets"][:4])
            print(f"\n  copy {n} at {where}{' ...' if len(v['offsets']) > 4 else ''}")
            kind = "blank chip, PIN guard" if body.get("bc") else "M5 chip"
            print(f"    locked to a secure chip: {'YES' if chip else 'no'}"
                  + (f" ({kind}, chip id {chip_of(body).get('serial', '?')})" if chip else ""))
            t1 = time.time()
            hit = try_open(pin_only_key(pin, body), body)
            print(f"    PIN alone, as a thief would try it ({time.time() - t1:.1f} s per guess here): "
                  + ("OPENS IT" if hit else "does not open it"))
            if hit:
                payload, _ = hit
                ws = payload.get("m", "").split()
                print(f"    -> a thief with this card and this PIN gets the {len(ws)} words "
                      f"(starting '{ws[0] if ws else '?'}...')"
                      + (f" and the stored passphrase" if payload.get("pp") else ""))
                opened_words = opened_words or " ".join(ws)
                if chip:
                    problems.append(f"copy {n} is marked chip-locked but opens with the PIN alone")
        chip_copies = [v for v in vaults if chip_of(v["body"])]
        plain_copies = [i + 1 for i, v in enumerate(vaults) if not chip_of(v["body"])]
        if any(v["body"].get("bc") for v in vaults):
            print("\n  Blank chip: even a thief holding this card AND the chip gets 13 PIN")
            print("  guesses in a row, ever: the chip counts them, and copying the card back")
            print("  doesn't reset its count.")
        if chip_copies and plain_copies:
            opens = [n for n in plain_copies
                     if try_open(pin_only_key(pin, vaults[n - 1]["body"]), vaults[n - 1]["body"])]
            if opens:
                problems.append(f"old cop{'y' if len(opens) == 1 else 'ies'} {opens} from before the chip "
                                "was bound still open with the PIN alone")
                print("\n  !! The wallet is chip-locked now, but older copies made before the chip was")
                print("     bound are still in the card's free space and open with the PIN alone.")
                print("     Fix: new wallets made WITH the chip (setup asks) never write such a copy.")
        elif vaults and not chip_copies and not opened_words:
            problems.append("the PIN didn't open any copy: check the PIN (this wallet has no chip, "
                            "so the right PIN should open it)")
        elif vaults and not chip_copies:
            print("\n  This wallet isn't locked to a chip, so the PIN alone opens it (expected).")
            print("  Its protection on a stolen card is the PIN's strength: Argon2 makes each")
            print("  guess slow, but a short PIN can still be guessed on a fast PC.")

        # C ------------------------------------------------------------
        print("\nC. Searching the whole image for secrets in plain text")
        if opened_words and not words:
            words = opened_words
            print("  (using the words the PIN opened above)")
        needles = []
        if words:
            needles += secrets_from_words(words, a.passphrase, network)
        needles += [(f"--find '{s}'", s) for s in a.find]
        if len(pin) >= 6:
            needles.append(("the PIN", pin))
        if not needles:
            print("  Nothing to search for: give the words (or --find text) to run this part.")
        else:
            print(f"  looking for {len(needles)} things ...")
            t0 = time.time()
            hits = search(data, needles)
            print(f"  done in {time.time() - t0:.0f} s")
            if hits:
                for label, off, ctx in hits[:40]:
                    print(f"  FOUND {label} at {off / 1e6:.1f} MB: ...{printable(ctx)}...")
                if len(hits) > 40:
                    print(f"  ... and {len(hits) - 40} more")
                problems.append(f"{len(hits)} secret(s) found in plain text")
            else:
                print("  none found")

    print("\n" + "=" * 60)
    if any_chip:
        print("Wallet is chip-locked.")
    if problems:
        print("RESULT: PROBLEMS FOUND")
        for p in problems:
            print("  - " + p)
        print("Send this output (not your card image) so it can be fixed.")
        return 1
    if vaults and not any_chip:
        print("RESULT: as expected for a wallet without a chip (control): nothing in plain")
        print("text; the PIN alone opens the seed file. Now try a chip-locked test wallet.")
        return 0
    print("RESULT: PASS. No copy opens with the PIN alone, and nothing secret is in plain text.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
