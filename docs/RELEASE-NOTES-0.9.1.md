# Insert Coin 0.9.1: first public beta

A Bitcoin wallet for the **M5Stack Cardputer Zero**: it starts with every radio
off, and only the signer, in its own locked-down process, ever touches your
keys. This image is the **Savings edition**: the device boots straight into
Insert Coin and runs nothing else.

> [!WARNING]
> **Beta. No outside security review yet.** The person who wrote it
> reviewed it. Try it on signet or testnet first, and keep only amounts you
> could afford to lose on it until it has had an independent review.
> Your 12 or 24 words are the only backup: write them down on paper.

## Install

1. Download `Insert-Coin-Savings-0.9.1-cardputerzero.img.xz` (about 1.5 GB).
2. **Check its SHA-256** against the one below (and the `.sha256` file):
   - Windows: `certutil -hashfile Insert-Coin-Savings-0.9.1-cardputerzero.img.xz SHA256`
   - macOS / Linux: `shasum -a 256 Insert-Coin-Savings-0.9.1-cardputerzero.img.xz`
3. Burn it to a microSD card (8 GB or more) with M5 Imager or Raspberry Pi
   Imager (*Use custom*). This erases the card.
4. Card in, power on: INSERT COIN, press OK, make or restore a wallet.

SHA-256: `6cdeb75be39e51daa2607c93db802a545abb89f27ac12ebd50654a1ba1ba0381`

The [instruction booklet](https://github.com/Revolution81/Insert-Coin/blob/main/docs/Insert-Coin-Instruction-Booklet.pdf)
covers every screen.

## Updates

Later versions come as a signed update file (`Insert-Coin-Update-X.Y.Z.tar.gz`
and its `.sig`) in a folder named `Insert-Coin-Update` on the card's boot
partition, installed from SETUP › UPDATE. The wallet installs only releases
signed with the project's key (ID `d1b3b27e99714b0a`) and shows the release's
SHA-256 before installing, so you can compare it with one you rebuilt from
the source.

## Add-ons

- **M5Stack Unit ID** (secure chip) in the side (Grove) port: offered when
  you make a wallet; your seed then needs the chip to unlock, so a copied SD
  card is useless. Pulling it out locks the wallet.
- **Unit Fingerprint2** in the side port: quick unlock (ADVANCED).
- **Cap CC1101 & NFC** on the top header, or the **NFC Unit** in the side
  port: SATSCARD and TAPSIGNER cards.
- Swap side-port add-ons with the power off, then hold Tab for a second
  (RESCAN; Fn+R works too). Never
  put a fingerprint sensor on a Grove hub, and leave the Cap's own Grove
  port empty.

## What's been tried on a real Cardputer Zero

- The image boots to the title screen; keyboard, screen and sound.
- Making a wallet; scanning QR codes with the camera.
- Wi-Fi, switching between Vault and Online, syncing over Tor.
- **Receiving and sending on mainnet** (small amounts), including a payment
  signed in Vault mode that went out when switched Online; merging coins.
- Signed updates through SETUP › UPDATE.
- M5's secure chip in the side port: making a wallet locked to it,
  unlocking, unplugging and plugging it back in, LOCK IF PULLED, Fn+R.
- The network cable (Online mode).
- The Spending edition from M5Stack's launcher.
- The fingerprint sensor and the NFC Cap are **detected**; using them
  (enrolling a finger, quick unlock, reading a card) is not confirmed yet.

## Not yet tried on the device

SATSCARD and TAPSIGNER cards, the NFC Unit, fingerprint quick unlock, the
blank chip, animated PSBTs from Sparrow, the Savings account's refusal to
sign while Online, card backups, SHARE FILES, printing paper wallets, the
wipe PIN, login countdown and spending policy, Key Teleport with a real
COLDCARD and the USB stick. Two changes made just before this release
(holding Tab for RESCAN, and the status icon dropping to grey the moment
the network cable comes out) are also still to be tried. They're covered by the test
suite, which shows the code does what it was written to do, not that real
devices agree.

## Checks run for this release

All on the 0.9.1 code:

- **Test suite:** 729 tests pass.
- **Fuzzer:** 20,000 rounds of junk fed to everything that reads data from
  outside the wallet: every one was a clean refusal (no crash, hang or
  runaway memory).
- **Menu crawler:** 44 screens opened without an error.
- **Memory-leak checker:** memory stayed flat through long repeated runs of
  syncing, sharing files, printing and the other long-running jobs.
- **Random-key tester:** 4 runs of 2,500 random key presses each, all clean
  (57 different screens visited). The 0.9.0 test build had 8 more clean
  runs.

## Known limits

- **No outside security review yet** (see above). The threat model, and
  what's known to be weak, is in [SECURITY.md](https://github.com/Revolution81/Insert-Coin/blob/main/SECURITY.md).
- **Blank ATECC608 chips** are detected but their mode (the chip counts
  wrong PINs itself) isn't finished: setting one up is permanent, so it's
  being tested on real chips first.
- **No Lightning**, on purpose.
- Electrum servers are trusted for balances (not for what gets signed): use
  your own node over Tor for privacy and accuracy.

## Reporting problems

Security problems: **privately**, through
[Report a vulnerability](https://github.com/Revolution81/Insert-Coin/security/advisories/new).
Everything else: an issue. Please include the version (SETUP › ABOUT).

Full list of changes: [CHANGELOG.md](https://github.com/Revolution81/Insert-Coin/blob/main/CHANGELOG.md).
