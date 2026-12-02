"""
Which Insert Coin this is. The Spending Edition's Store build
(CZ_STORE=1, set by its services) runs with no root helpers at all, so whatever needs one is left
out: those menu items say SAVINGS and explain what the Savings Edition (the
wallet image) does there. See docs/SPENDING_EDITION.md.
"""
from __future__ import annotations

import os

PROJECT_URL = "https://github.com/Revolution81/Insert-Coin"


def store() -> bool:
    return os.environ.get("CZ_STORE") == "1"


# What each left-out feature does, for its SAVINGS screen. Keys are the
# menu labels (and MODE, TAP, SAVINGS ACCOUNT for the other ways in).
SAVINGS_ONLY: dict[str, tuple[str, list[str]]] = {
    "MODE": ("VAULT MODE", [
        "Every radio switched off,",
        "and payments signed by QR or",
        "SD card: cold storage on a",
        "device that never goes online."]),
    "HARDWARE": ("ADD-ONS", [
        "M5's secure chip: a copied SD",
        "card is useless without it.",
        "Fingerprint quick unlock.",
        "NFC: SATSCARD and TAPSIGNER."]),
    "TAP": ("NFC CARDS", [
        "Sweep a SATSCARD, or use a",
        "TAPSIGNER as a multisig key,",
        "with M5's Cap CC1101 & NFC",
        "or the NFC Unit."]),
    "CARD BACKUP": ("CARD BACKUP", [
        "Your accounts, wallets and",
        "labels, encrypted with your",
        "seed, on the SD card's side",
        "a PC can read."]),
    "EXPORT HISTORY": ("EXPORT HISTORY", [
        "Every payment as a CSV",
        "spreadsheet, on the SD card's",
        "side a PC can read."]),
    "SAVE TO USB STICK": ("USB STICK", [
        "History, PSBTs, labels and",
        "the watch-only wallet onto a",
        "USB stick."]),
    "SHARE FILES": ("SHARE FILES", [
        "A small web page on your",
        "Wi-Fi for downloading your",
        "history and paper wallets."]),
    "PAPER WALLETS": ("PAPER WALLETS", [
        "Brand-new keys as printable",
        "PDFs, sent straight to a",
        "Wi-Fi printer."]),
    "SAVINGS ACCOUNT": ("SAVINGS ACCOUNT", [
        "A Taproot account the signer",
        "only signs for with every",
        "radio off."]),
}

# Shown at the end of each SAVINGS screen and on SETUP › SAVINGS EDITION.
WHERE = ["In the Savings Edition: the",
         "wallet image for a microSD",
         "card. Free, same wallet, your",
         "words restore it there.",
         "OK: the link as a QR."]

ABOUT = ["This is the SPENDING EDITION:",
         "a wallet for small amounts",
         "that runs with M5Stack's",
         "launcher and its other apps.",
         "",
         "The SAVINGS EDITION is the",
         "wallet image: the device",
         "runs nothing else, every",
         "radio can be switched off,",
         "and it adds the secure chip,",
         "fingerprint, NFC cards, card",
         "and USB backups, paper",
         "wallets and signed updates.",
         "Your 12/24 words restore",
         "this wallet there.",
         "OK: the link as a QR."]
