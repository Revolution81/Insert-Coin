# Spending Edition (M5Stack Store)

Insert Coin comes in two editions, named for what they're for:

- **Savings Edition**: the wallet image. The device boots into Insert Coin
  and runs nothing else; every radio can be switched off; the add-ons work.
- **Spending Edition**: an app next to M5Stack's other apps, from M5Stack's
  CardputerZero Store, for small amounts.

This page is about the Spending Edition as the Store gets it, its **Store
build**: installed and updated from the Store, with **nothing running as
root**. It's a full hot wallet for small amounts, and a way to try Insert
Coin before burning the Savings Edition to a card. (`deploy/install.sh
--app` installs the same edition by hand, with its root helpers: for
development.)

Built by `tools/build_store_deb.py` into `build/insert-coin_<version>_arm64.deb`;
the Store listing is `store/app-builder.json`.

## Why it's different

The Store rejects any app with a root service, and its reviewers expect
none at all. The Savings Edition and the hand-installed Spending Edition use root
in a few narrow helpers (sudo rules for radios, card copies, file sharing,
updates, the add-on ports, the power chip). The Store build has none of
them, so whatever needs root is left out and shows **SAVINGS** in gold in
its menu, with a screen saying what it does and a QR to the project.

| Kept | Left out (Savings Edition only) |
|---|---|
| Create / restore (words, dice, SeedQR, split shares, Seed XOR, xprv) | VAULT MODE: every radio off, signing by QR or SD card |
| Receive, send, history, coins, merge, fee bumps | HARDWARE: secure chip, fingerprint, NFC Cap / Unit (and TAP) |
| Scanning QR codes (camera), animated PSBTs | CARD BACKUP, EXPORT HISTORY to the card |
| Multisig, inheritance, miniscript, accounts | SAVE TO USB STICK, SHARE FILES |
| Tor, your own server, explorer | PAPER WALLETS and printing |
| PINs (duress, wipe, game), login countdown, spending policy, online cap | SAVINGS accounts (vault-only) |
| Notes & passwords, child seeds, Key Teleport, message signing | SETUP › UPDATE (the Store updates it) |
| Appearance, sound, screen sleep, COIN INVADERS | Joining Wi-Fi from the wallet (the device's own settings do it) |

## The security model, unchanged where it counts

The same processes as every edition, each its own Linux user, each
sandboxed by systemd exactly as in `deploy/*.service` (the store units are
generated from them):

- **signer** (`czsigner`): the seed, the PIN, the screen and the keyboard;
  no network;
- **app** (`czapp`): menus and the watch-only wallet; no network of its own;
- **net** (`cznet`): Tor and the Electrum connection; can't read any wallet
  files;
- **scan** (`czscan`): the camera and zbar; no network, nothing else;
- **power** (`czpower`): the battery gauge and the screen light (I2C and
  GPIO groups, read-only gauge commands).

What changes: nothing has root at run time, and nothing asks the system for
a permission. A session starts by **socket activation**: the home-screen
icon runs `/usr/share/APPLaunch/bin/insert-coin`, which connects to
`/run/insert-coin/session.sock` (only group `insertcoin`, which the
launcher's user joins at install, may connect). systemd then starts the
wallet and, through its dependencies, the signer, network, camera and power
services. When the wallet closes (SETUP › EXIT TO MENU) those stop by
themselves (`StopWhenUnneeded=yes`), so the signer forgets the seed. Nothing
starts at boot: only the socket listens.

## What you give up compared with the Savings Edition

- **Radios stay on**: the wallet runs online, on whatever network the
  CardputerZero has joined. That's what a spending wallet is, but it's why
  savings belong on the wallet image.
- **Updates come from the Store**, signed by M5Stack's package repository,
  not by the project's release key. Whoever controls that repository could
  ship a version of this app. (The Savings Edition installs only releases
  signed with key `d1b3b27e99714b0a`.)
- **Python packages come from Debian** (python3-cryptography, -argon2, -pil,
  -qrcode, -pyzbar, -evdev), signed by Debian's archive, instead of the
  hash-locked versions in `requirements.lock`. The two pure-Python packages
  Debian doesn't have (embit, shamir-mnemonic) are bundled, checked against
  the lock's SHA-256 at build time.
- **The rest of the device runs as usual**: M5Stack's launcher and other
  Store apps share the system. On the wallet image nothing else runs.

## Install by hand, with a Insert Coin Update icon

On a card with M5Stack's own system, in its Terminal or over SSH:

```
sudo apt-get update && sudo apt-get install -y git
git clone --depth 1 https://github.com/Revolution81/Insert-Coin ~/coin
bash ~/coin/tools/spending/install.sh
sudo reboot
```

**Insert Coin Update** on the home screen then fetches the newest version, shows
what changed, asks, builds it, checks that it starts, and installs it. B
goes back to the version before. SETUP › UPDATE in the wallet still says
the Store does it: ignore that until the Store has it.

These updates trust GitHub, not the release key: anyone who can push to the
repo can change the wallet. Small amounts only. To remove both:
`sudo apt remove insert-coin` and
`sudo rm /usr/share/APPLaunch/applications/insert-coin-update.desktop`.

## Install one package file by hand

```
sudo apt install ./insert-coin_0.9.2_arm64.deb
```

Then open Insert Coin from the home screen. To remove it:
`sudo apt remove insert-coin`. The wallet's data (`/var/lib/insert-coin`,
the encrypted seed included) is kept on remove and purge alike, so
uninstalling never loses a wallet by accident: to erase it, use SETUP ›
WIPE DEVICE in the wallet first.

## Publishing

On your PC, with M5Stack's `czdev` (github.com/m5stack/CardputerZero-AppBuilder):

```
czdev login
cd store
czdev publish --deb ../build/insert-coin_<version>_arm64.deb
```

The first release needs a short video of it running on a real device, posted
in the publish pull request; later versions are merged automatically once
they pass validation.
