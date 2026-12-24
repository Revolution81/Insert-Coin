<p align="center">
  <img src="docs/Insert-Coin-title.gif" width="640" alt="The Insert Coin title screen: INSERT COIN in gold pixel letters, the O a spinning bitcoin, PRESS OK blinking over a night sky.">
</p>

<h1 align="center">Insert Coin</h1>

<p align="center">
  <b>A Bitcoin wallet for the M5Stack Cardputer Zero, with a 16-bit arcade look.</b><br>
  Starts with every radio off. Only the signer, in its own locked-down process, ever touches your keys.
</p>

<p align="center">
  <a href="docs/Insert-Coin-Instruction-Booklet.pdf">Instruction booklet (PDF)</a> ·
  <a href="SECURITY.md">Security model</a> ·
  <a href="docs/AUDIT.md">Security review</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="LICENSE">License</a> ·
  <a href="docs/HARDWARE_TEST.md">Hardware test plan</a> ·
  <a href="#donate">Donate</a>
</p>

> [!WARNING]
> Insert Coin is new and **has not had an outside security audit**. The same
> person who wrote it reviewed it. Use testnet or signet first, and keep only
> small amounts on it until it has been reviewed independently.

---

It boots to an animated INSERT COIN title screen (the bitcoin is the O, and
"Running bitcoin..." is a nod to Hal Finney's first tweet about Bitcoin), and
OK plays an original chiptune fanfare. Then it's a full wallet: send, receive,
coin control, multisig, inheritance, tap cards, paper wallets, all on the
Cardputer's own screen and keys.

| | | | |
|:-:|:-:|:-:|:-:|
| <img src="docs/screens/04-home.png" width="200" alt="Home screen with balance and menu"> | <img src="docs/screens/05-receive.png" width="200" alt="Receive screen with QR code"> | <img src="docs/screens/06-verify.png" width="200" alt="Signer verifying an address"> | <img src="docs/screens/08-confirm.png" width="200" alt="Signer's confirm-send screen"> |
| **Home** | **Receive** | **Verify on the signer** | **Confirm send** |
| <img src="docs/screens/10-setup.png" width="200" alt="SETUP menu in six groups"> | <img src="docs/screens/20-policy.png" width="200" alt="Spending policy menu"> | <img src="docs/screens/25-countdown.png" width="200" alt="Login countdown"> | <img src="docs/screens/28-print-warning.png" width="200" alt="Print paper wallet warning"> |
| **Setup** | **Spending policy** | **Login countdown** | **Print a paper wallet** |

## Features

**Two modes.** Vault mode (the boot default) has Wi-Fi, Bluetooth and
Ethernet (LAN) switched off: sign PSBTs by animated QR or microSD with Sparrow or
any watch-only wallet. Online mode talks to your own Electrum server, through
Tor by default, and sends straight from the device, limited by a daily
online cap.

**Simple by default.** SETUP › DEVICE › ADVANCED (off out of the box) shows the
power-user tools: Co-Sign, temporary seed, child seeds, Key Teleport,
address explorer, paper wallets, watch-only and label exports, QR format,
and the Taproot choice for new multisig. Off, the menus keep to the
everyday things; a tool that's in use stays visible either way.

**Wallet**
- BIP39 seeds (12, 18 or 24 words) or a master xprv. New seeds mix the kernel RNG, the secure chip
  if fitted, and any dice rolls, coin flips, card shuffles or key mashing you add
- Native SegWit (BIP84) and Taproot (BIP86), several accounts per seed, optional passphrase
- Coin control, labels, fee bumps and cancels (RBF), CSV history export
- Pay silent payment addresses (BIP-352) and PayJoin requests (BIP-78)
- Multisig cosigner (BIP48, SegWit or Taproot), inheritance wallets with a time-locked heir key,
  and any miniscript wallet (Liana, Coldcard, Bitcoin Core) with this device's key
- Child seeds and passwords (BIP85), message signing (BIP137, BIP322)
- Temporary seeds and a Seed Vault of extra seeds; an address explorer
- Key Teleport (COLDCARD-compatible): seeds, notes and PSBTs to another device by QR
- Co-Sign: a 2-of-3 where a second key on the device signs only inside its own rules
- QR in every format that matters: PSBT, UR, BBQr, SeedQR
- SATSCARD and TAPSIGNER over NFC (M5Stack's Cap CC1101 & NFC on top, or the NFC Unit on the side port):
  sweep SATSCARD slots (opened ones too); a TAPSIGNER as its own wallet (Nunchuk-style),
  as a multisig key, set up, backed up and checked, its code changed

**Backups**: seed words, SeedQR, SLIP39 split shares, Seed XOR, and an encrypted card
backup of accounts, multisig wallets, labels, notes, the seed vault and settings
(not your seed itself), with a check that it opens.

**Notes & passwords** kept by the signer, encrypted with the seed.

**Guards**, all on the signer and all changed only with your PIN:
- **Spending policy**: per payment, per day, cooldown, address allow-list, max fee rate
- **Phone 2FA** (TOTP) for every payment or only big ones
- **Bypass PIN** that locks the policy, so your PIN alone can't loosen it or export the seed
- **Login countdown**: a wait of 5 minutes to 24 hours after the right PIN
- **Wipe PIN** (erases everything, device starts like new) and **duress PIN** (opens a decoy wallet)
- **Game PIN**: opens COIN INVADERS, a little space shooter, instead of the wallet, so the
  device looks like a toy (say, at a border). GAME ONLY leaves the wallet locked underneath;
  GAME + WIPE erases everything first. Hold HOME to leave the game
- **Auto lock** after 2 to 15 minutes, a custom time, or never
- Ten wrong PINs erase the wallet; every kind of PIN costs the same time to check

**Extras**: paper wallets kept off the microSD card, printed at home over
encrypted IPP (any AirPrint or IPP Everywhere printer) with a pinned printer certificate, or downloaded with SHARE
FILES (password-protected, local network only, switches itself off), or
SAVE TO USB STICK for your history and PSBTs. Optional
secure chip and fingerprint sensor. One sound switch for the menu boop and
the title fanfare.

## How it's put together

Separate processes, each its own Linux user, so a bug in one doesn't hand
over the others:

| Process | Holds | Network |
|---|---|---|
| **czsigner** | the seed, while unlocked; the screen and keyboard | none |
| **czapp** (the wallet you see) | public keys, history, labels | none |
| **cznet** | nothing | Tor and your Electrum server only |
| **czscan** | nothing; sees the camera | none |
| **czshare** | history exports and paper wallets, while sharing | local network only |
| **czprint** | paper wallets, while printing | local printers only |

The signer doesn't trust the app. It draws its own screens (gold shield in
the corner, your two security words on PIN screens), asks for your PIN and
your YES itself, re-reads every PSBT, re-derives every input and change
output from the seed, needs full previous transactions for SegWit v0 inputs,
checks your spending rules, and signs only the exact PSBT you confirmed.
[SECURITY.md](SECURITY.md) goes through what each process is trusted with
and what's known to be weak.

## Try it on your PC (simulator)

```
pip install -r requirements.txt pygame
python3 sim.py
```

The real app in a window at 3x size. It runs on **signet** (mainnet is off,
because a seed typed into a PC is hot) and simulates Vault/Online without
touching your network settings. Keys follow the Cardputer layout: Enter = OK,
Backspace = DEL, Esc = HOME, F Z X C or the arrow keys move. F12 saves a
screenshot. Data lives in `./simdata`; delete it to start over.

On Windows, put paths with spaces in quotes: `cd "C:\Users\you\Insert Coin"`.

## Install on the Cardputer Zero

Insert Coin comes in two editions. **Pick by how much money it will hold.**

| | **Savings Edition** | **Spending Edition** |
|---|---|---|
| What it is | A wallet image: the device boots into Insert Coin and runs nothing else | An app in M5Stack's launcher, next to your other apps |
| Where from | This project's releases page, burned to a microSD card | M5Stack's CardputerZero Store |
| For | Savings, real amounts | Spending money only, like cash in a pocket |
| Other apps on the device | None | Anything you install from M5Stack's Store, which could reach the wallet while it's open |
| Extras | Vault mode (every radio off), secure chip, fingerprint, NFC cards, card and USB backups, paper wallets, signed updates | Shown in its menus marked SAVINGS, with a link here |
| How it's labelled | **SAVINGS WALLET** on the title screen, *Savings* in the file name | **SPENDING WALLET** on the title screen, **Insert Coin** in the launcher and the Store |

The wallet inside is the same: the signer in its own locked-down process,
your PIN and spending rules, and your 12 or 24 words restore either one. The
difference is what else shares the device. [SECURITY.md](SECURITY.md#app-mode)
has the details.

### Savings Edition

**Wallet image (recommended).** Burn
`Insert-Coin-Savings-<version>-cardputerzero.img.xz` from the releases page
with M5 Imager or Raspberry Pi Imager (*Use custom*), after checking its
SHA-256. It's M5Stack's CardputerZero OS with Insert Coin installed in
dedicated mode by `tools/build_image.sh`, built in public by the *Build
wallet image* workflow, so anyone can see what went in. It fits an 8 GB card
or bigger. It takes **no logins at all**: SSH is off and every account's
password is locked, so the screen and keyboard are the only way in. Browsers,
media players and remote-desktop servers are removed from it.

**Updating.** Releases that only change the wallet come as two files,
`Insert-Coin-Update-<version>.tar.gz` and its `.sig`. Put the card in a PC,
copy both into a folder named `Insert-Coin-Update` on its boot partition (or
onto a USB stick), put the card back and open SETUP › UPDATE. The wallet checks the
signature against the release key built into the image, shows the version
and SHA-256, and installs; the previous version is kept. Releases that need a
newer M5Stack OS come as a new image instead: have your seed words, copy the
card's `czwallet-backup` folder off first, burn, restore from words, and the
wallet offers to bring back your accounts and settings.

*If the image won't start:* put the card in a PC, create an empty file named
`insert-coin-debug.txt` on its boot partition (the part Windows can read),
put it back and power on for 10 minutes. The device then writes its startup
log to `insert-coin-bootlog.txt` on the same partition. Delete both files
afterwards: the log can name your Wi-Fi network.

**Or on the card you already have:** `sudo sh deploy/install.sh --dedicated`,
then `sudo reboot`. `sudo sh deploy/uninstall.sh` brings the launcher back.

### Spending Edition

From M5Stack's CardputerZero Store, once it's published there: open
**Store** on the home screen and install **Insert Coin**. The Store keeps it
updated. Nothing in it runs as root, so a few things are left out and say
SAVINGS in its menus ([docs/SPENDING_EDITION.md](docs/SPENDING_EDITION.md)).

**Before it's in the Store, or to build it yourself**, over SSH on a card
with M5Stack's OS:
```
sudo apt install -y git python3-pip
git clone https://github.com/Revolution81/Insert-Coin.git
cd Insert-Coin && python3 tools/build_store_deb.py
sudo apt install ./build/insert-coin_*_arm64.deb
```
The **Insert Coin** icon appears on the home screen. `sudo apt remove
insert-coin` removes it; the wallet's data stays until you use WIPE DEVICE
first. Keep only spending money on it.

Or run `bash tools/spending/install.sh` there instead: it does the same and
adds an **Insert Coin Update** icon that fetches new versions from GitHub
([how, and what it trusts](docs/SPENDING_EDITION.md)).

**For development**, `sudo sh deploy/install.sh --app` installs the same
edition by hand with its root helpers (Vault mode, backups and updates work
there): **Insert Coin Spending** in the launcher. To update: `cd
~/Insert-Coin && git pull && sudo sh deploy/install.sh --app`;
`sudo sh deploy/uninstall.sh` removes it.

The installer creates the service users, installs the code under
`/opt/czwallet-releases/<version>` with a Python venv, the data folders, the
root helpers (radios on/off, signed updates, backups), a polkit rule for
Wi-Fi, and Tor. Dependencies are pinned with SHA-256 hashes in
`requirements.lock`.

Things to check on a device (keys, screen, network, camera) are in
[docs/HARDWARE_TEST.md](docs/HARDWARE_TEST.md). Try **signet** first: choose
NETWORK on the welcome screen.

## Keys

Menus: **F Z X C** move (the arrows printed on F▲ Z◀ X▼ C▶), **OK** select,
**DEL** back, the **HOME** button home.
Home screen: **S** send, **R** receive, **H** history, **M** mode, **Q** scan
anything, **T** tap a card, **W** wallets, **L** lock.
Receive: **N** new address, **L** label, **V** verify on the signer, **M** sign a message.
Typing: every key types, **fn + F Z X C** moves the cursor, **OK** done, **HOME** cancel.

## Develop

```
pip install -r requirements.txt pytest
python3 -m pytest tests                     # 480 tests, offline
python3 tools/fuzz.py                       # junk input at every parser
python3 tools/monkey.py 10 1500             # random key-mashing robot
python3 tools/leakcheck.py                  # long-running memory loops
python3 tools/shots.py shots/               # screenshots of the real app
```

<details>
<summary>Source layout</summary>

```
app.py                 the app: menus, camera, watch-only wallet
sim.py                 desktop simulator (pygame)
core/
  signer.py            the only code with private keys; checks every PSBT
  signer_service.py    runs the signer as its own user; owns screen and keyboard
  trusted.py           what the app may ask the signer (no PIN or seed ever crosses)
  vault.py             seed encrypted at rest: Argon2id + AES-GCM, PIN tries, wipe
  policy.py            spending policy, TOTP 2FA, bypass PIN
  seed.py              BIP39 seeds and entropy mixing; BIP84 keys
  accounts.py          wpkh:N (BIP84) and tr:N (BIP86) accounts
  wallet.py            watch-only wallet: coins, history, build PSBT, broadcast
  electrum.py, netd.py Electrum client (TLS, Tor) and the cznet relay
  scand.py             czscan: camera + QR decoding, sandboxed
  qr.py, ur.py         what a QR means; UR codes
  multisig.py, inherit.py, split.py, bip85.py, message.py, backup.py
  cktap.py, hw/        SATSCARD/TAPSIGNER, NFC, secure chip, fingerprint
  paper.py, printing.py, ipp.py, mdns.py   paper wallets and printing
  share.py             SHARE FILES web server
  update.py            reproducible release builds, signatures, safe install
ui/                    screens, theme, title, sound, and the signer's own screens
deploy/                systemd units, root helpers, install.sh
tools/                 tests on hardware, releases, fuzzer, monkey, screenshots
tests/                 python3 -m pytest tests
```
</details>

## Security notes, honestly

- **No outside audit yet.** Read [SECURITY.md](SECURITY.md) and
  [docs/AUDIT.md](docs/AUDIT.md) for the threat model, the internal review
  and the known gaps.
- Without the optional secure chip, someone who copies the microSD card can
  try PINs offline against the vault file, slowed only by Argon2 (64 MiB,
  about 1 to 2 s per guess on the CM0). A 6-digit PIN would fall in days that
  way. Use a longer PIN or a passphrase you don't store, or fit the chip.
- Online mode makes it a hot wallet. The online cap and your spending rules
  limit the damage.
- SD cards remap blocks, so wiping can't promise every old copy is gone.
  Treat a lost card as exposed to the offline attack above.
- Keep real savings on the Savings Edition, in Vault mode, or in a multisig
  where this device is one key. The Spending Edition is for spending money.

## Donate

Insert Coin is free and made by one person. If it's useful to you, a
donation helps pay for the work, test devices and an outside security audit.
Bitcoin only, on-chain:

<p>
  <img src="site/img/donate.svg" width="160" alt="QR code of the donation address">
</p>

```
bc1qca69hxsnkwtqn7j9wmjeyg5tutwx38rdwfzx8k
```

## License

**Source-available, not open source.** Anyone may read, audit, build and run
Insert Coin, including paid security reviews, under the
[PolyForm Strict License 1.0.0](LICENSE) plus the extra permissions at the top
of that file. Publishing or distributing it, changed or not, needs written
permission. Third-party libraries and fonts keep their own licenses: see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Found a security problem? Please report it privately: see
[SECURITY.md](SECURITY.md#reporting).

Insert Coin is an independent project, not affiliated with or endorsed by
M5Stack. Cardputer Zero is a product of M5Stack. Bitcoin only.
