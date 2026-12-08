"""
A TAPSIGNER as a wallet of its own: the card holds the key, this device
watches its addresses and builds transactions, and the card signs them when
tapped. Native SegWit at m/84h/coin h/0h, the way Nunchuk and Coinkite's
apps use the card, so the same card shows the same addresses there.

Where the trust sits: unlike your seed's wallets, the review before signing
is shown by this app (the card talks to the app's NFC reader, not the
signer), and the card signs what it's given. The key itself never leaves
the card; the code on its back is needed for every signature.

The wallets list lives in the app's settings (public keys only):
  {"id": "card-<xfp>-<network>", "name", "xfp", "descriptor", "change"}
"""
from __future__ import annotations

import os
import re
import time

from embit.psbt import PSBT

from . import config

_ID = re.compile(r"^card-[0-9a-f]{8}-[a-z0-9]{1,10}$")
_KEY = r"\[([0-9a-f]{8})/84h/(\d+)h/0h\]([1-9A-HJ-NP-Za-km-z]{100,120})"
_DESC = re.compile(r"^wpkh\(" + _KEY + r"/([01])/\*\)$")
BACKUP_NAME = re.compile(r"^InsertCoin-tapsigner-([0-9a-f]{8})-\d{8}-\d{6}\.aes$")


class CardWalletError(ValueError):
    pass


def make_entry(key: dict, network: str, name: str = "TAPSIGNER") -> dict:
    """From cktap.Card.single_key(): the settings entry for this card."""
    e = {"id": f"card-{key['xfp']}-{network}", "name": name[:16] or "TAPSIGNER",
         "xfp": key["xfp"], "descriptor": key["descriptor"], "change": key["change"]}
    return validate(e, network)


def validate(e: dict, network: str) -> dict:
    """Check an entry (from settings or a restored backup): the right shape,
    one xpub for both branches, this network's coin type, a working key."""
    from embit.descriptor import Descriptor
    from .config import NETWORKS
    if not isinstance(e, dict):
        raise CardWalletError("bad card wallet")
    try:
        rid, xfp, d, c = (str(e["id"]), str(e["xfp"]), str(e["descriptor"]), str(e["change"]))
    except KeyError:
        raise CardWalletError("bad card wallet")
    m1, m2 = _DESC.match(d), _DESC.match(c)
    if not (_ID.match(rid) and m1 and m2) or m1.group(4) != "0" or m2.group(4) != "1":
        raise CardWalletError("bad card wallet")
    if m1.groups()[:3] != m2.groups()[:3] or m1.group(1) != xfp or rid != f"card-{xfp}-{network}":
        raise CardWalletError("bad card wallet")
    if int(m1.group(2)) != NETWORKS[network][2]:
        raise CardWalletError("card wallet is for another network")
    try:
        Descriptor.from_string(d).derive(0).script_pubkey()
    except Exception:  # noqa: BLE001
        raise CardWalletError("bad card wallet")
    name = "".join(ch for ch in str(e.get("name", "TAPSIGNER")) if 32 <= ord(ch) < 127)[:16]
    return {"id": rid, "name": name or "TAPSIGNER", "xfp": xfp, "descriptor": d, "change": c}


def watch_info(e: dict) -> dict:
    """What export_watch_only shows: the receive descriptor."""
    return {"descriptor": e["descriptor"]}


def describe(wallet, psbt_b64: str) -> dict:
    """The review before the card signs, read from the PSBT by this wallet
    (the same fields the signer's CONFIRM SEND screen uses)."""
    psbt = PSBT.from_string(psbt_b64)
    total_in = 0
    for i in range(len(psbt.inputs)):
        u = psbt.utxo(i)
        if u.script_pubkey.data.hex() not in wallet._scripts:
            raise CardWalletError("an input isn't this card's")
        total_in += u.value
    outputs, spend, total_out = [], 0, 0
    for o in psbt.tx.vout:
        own = wallet._scripts.get(o.script_pubkey.data.hex())
        kind = "change" if own and own[0] == 1 else "send"
        try:
            addr = o.script_pubkey.address(wallet.net)
        except Exception:  # noqa: BLE001
            addr = o.script_pubkey.data.hex()
        outputs.append({"kind": kind, "address": addr, "sats": o.value})
        total_out += o.value
        if kind == "send":
            spend += o.value
    fee = total_in - total_out
    if fee < 0:
        raise CardWalletError("outputs are more than inputs")
    vsize = wallet._vsize(len(psbt.tx.vin), len(psbt.tx.vout))
    rate = round(fee / vsize, 1) if vsize else 0
    warnings = []
    if rate > 1000 or (fee > 100_000 and fee > total_out // 10):
        warnings.append("very high fee")
    return {"outputs": outputs, "spend": spend, "fee": fee, "fee_rate": rate,
            "inputs": len(psbt.inputs), "cap_ok": True, "warnings": warnings}


# ------------------------------------------------------------ backups
def save_backup(data: bytes, xfp: str) -> str:
    """The card's encrypted backup to the app's exports folder, then (on
    the device) to the card's PC-readable side, InsertCoin-exports/. It's
    useless without the backup key printed on the card's back."""
    d = os.path.join(config.APP_DIR, "exports")
    os.makedirs(d, exist_ok=True)
    name = f"InsertCoin-tapsigner-{xfp}-{time.strftime('%Y%m%d-%H%M%S')}.aes"
    tmp = os.path.join(d, name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, os.path.join(d, name))
    from .history_export import _copy_to_card
    _copy_to_card(name)
    return name


def latest_backup(xfp: str) -> bytes | None:
    d = os.path.join(config.APP_DIR, "exports")
    try:
        names = sorted(n for n in os.listdir(d)
                       if BACKUP_NAME.match(n) and BACKUP_NAME.match(n).group(1) == xfp)
    except FileNotFoundError:
        return None
    if not names:
        return None
    with open(os.path.join(d, names[-1]), "rb") as f:
        return f.read(4096)
