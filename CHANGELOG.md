# Changelog

Newest first. Version numbers follow `core/version.py`; every release is signed (see `tools/release.py`).

## 0.9.28: Insert Coin Update, for the hand-installed Spending Edition

- `tools/spending/install.sh` builds and installs the Spending Edition on a
  card with M5Stack's own system and adds an **Insert Coin Update** icon.
- **Insert Coin Update** fetches the newest version from GitHub, shows what
  changed and asks first. It builds it and starts it out of sight with a
  throwaway wallet (`check.py`); only if that works is it installed. The
  version before is kept, and B goes back to it. It stops if the wallet is
  open or GitHub's history was rewritten. Wallet data is never touched.
- **These updates aren't signed with the release key**: they trust GitHub
  over HTTPS, so whoever can push to the repo can change the wallet. That's
  why it's only for small amounts. The Savings Edition still takes signed
  updates only, and none of this is in the Store package.
- ABOUT shows the commit in the Spending Edition too. Rebuilds reuse the
  four Python packages already downloaded, after checking them again.
- Simulator and stand-in tested; not yet tried on the device.

## 0.9.27: theme touch-ups

- The "///" marks in the bottom corners of Neon Bay, Sakura, Aurora and
  Orbit are gone.
- REMASTERED: the menu box is 7 pixels shorter, so the mode line ("VAULT
  MODE - RADIOS OFF") sits as far below it as in the other themes.
- The top bar is the same in every theme, and a test now keeps it that way.
- Simulator checked; not yet seen on the device.

## 0.9.26: an old copy of the card can't spend the chip's tries

- **Found on the device 21 Dec.** A card copied while the chip was unbound
  still held the chip's pairing secret. After the other card bound the
  chip, the old copy's attempts reached it, failed against the new PIN,
  and each one cost a chip try without the copy's own count moving. That
  went on until the chip refused for good. The owner caught the gap on 19
  Dec with two cards, and a chip was used up this way on 21 Dec.
- **SET UP CHIP now rolls the pairing secret as it binds,** just before
  the new PIN goes in: the PIN digest is mixed with the pairing secret, so
  it can only happen then. It uses the same steps as UNBIND: the new secret
  is saved with the old one before the chip takes it, and a cut anywhere
  resumes. Any older copy of the card, from before, during or after an
  unbound time, is then refused at the pairing check, **before any PIN
  try**: "That chip is bound to another card (or another copy of this one)
  now. No try was used." Its stale record is dropped.
- **The SECURE CHIP menu checks the record against the chip** (no try
  used) before offering SET UP CHIP on an unbound chip. A stale card sees
  "Set up by another card, or destroyed", not "free" or "Setup was cut
  short".
- **Binding, unbinding and destroying no longer look stuck** (found by the
  owner). The work used to start the instant OK was pressed, and Argon2
  keeps all four cores busy, so the screen could stay frozen on the PIN for
  several seconds. Now the busy screen reaches the panel first (0.3 s), and
  for chip jobs it says "Takes up to 20 seconds. Keep the chip plugged in.
  Keys do nothing until done." It always ignored keys; now it says so.
- Tests: the owner's case (a stale copy refused three times with the
  right PIN, chip count unchanged), the roll on bind for fresh and unbound
  chips, a bind cut off mid-roll, and the menu on a stale card. 962 pass.
- Not yet tried on a real chip: UNBIND, copy the card, SET UP CHIP on the
  original, then try the copy.

## 0.9.25: Keep the selected theme through unlock and signing

The lock screen and PIN prompt now show the saved landscape. The signer
draws its own screens using a built-in theme name captured when a prompt
starts. Unknown or missing names use Classic. Custom RGB colors stay on the
app side. The gold shield, security words, warning colors and QR codes
keep their original roles. Volume and toast overlays follow the theme.
Simulator changes pending physical device confirmation.

## 0.9.24: The saved theme follows you to the title screen

The next launch uses the theme saved under SETUP > APPEARANCE > THEME.
Classic keeps its original title. Each other theme has a matching landscape,
logo palette and animation. Previewing and canceling leaves the saved choice
alone. The startup chime, controls and signer screens are unchanged.
Simulator tested. Physical reboot still needs checking.

## 0.9.23: Classic Remastered

Choose REMASTERED under SETUP > APPEARANCE > THEME. The original Classic
remains the default. The new theme adds a moonlit castle, a spinning coin,
six pixel icons and a jeweled menu. While the receive QR is open, newly
synced outputs to that address show a treasure chest with their status.
Standard online sends show an airship after broadcast, then the original
transaction details. Offline outbox, PayJoin, replacements and signer screens
keep their existing flows. Tested in simulation, pending hardware checks.

## 0.9.22: pixel-art themes (source candidate)

SETUP > APPEARANCE > THEME adds Neon Bay, Sakura, Aurora and Orbit.
Use left/right to change in place or press OK to preview the home screen.
In preview, OK saves and DEL cancels. Classic remains the default.
An explicit box color overrides the theme's panel color. Cycle BOX COLOR
to THEME to restore the matching palette. Signer screens stay classic.
Simulator only. Physical display and keys still need confirmation.

## 0.9.21: unbound chips can't be lost; a failed destroy says so

From an outside review (ChatGPT) of 0.9.20, each point checked against
the code and confirmed.
- **Each unbound chip has its own record**, `chip-released-<tag>.json`,
  never shared with a setup in progress (0.9.20 used `chip-pairing.pending`
  for both).
  - **WIPE no longer deletes and rewrites it.** A power cut in that gap
    would have lost the chip the way chip #1 was lost. Neither the vault's
    nor the signer's wipe touches these files at all.
  - **Setting up a different chip can't overwrite it**, so several unbound
    chips can each be set up again later.
  - A 0.9.20 record is moved over automatically.
- **DESTROY CHIP on a bound chip that isn't reached** no longer shows "CHIP
  DESTROYED". It shows NOT DESTROYED (the seed uses the PIN alone, the chip
  still works, plug it in and DESTROY again) and keeps a record so that
  second try works. Before, the failure was swallowed.
- **ABOUT shows the build's git commit**, as in "Insert Coin 0.9.21
  (ea0b60f)". `tools/release.py build` writes it into the update file as
  BUILD. Builds stay reproducible: the same commit gives the same file.
- **The updater only installs a higher version**, so changes after a
  version is installed need the next number. That's why this is 0.9.21:
  it also carries 0.9.20's last two fixes (HISTORY labels, the unbind
  result screen).
- **Boot log** (a full image or reinstall is needed, since updates don't
  replace system services): the previous boot's log is kept as
  `insert-coin-bootlog-previous.txt`, and the secure chip lines are
  gathered near the top.
- **The lock screen shows the chip's count when it's lower** (found by the
  owner: TRIES LEFT can only be reached after the right PIN, which resets
  the chip's count, so it always said 13). Before the first try, the PIN
  screen reads the chip's count (no PIN needed). If the chip has seen wrong
  PINs the card hasn't, which means the card was copied back to reset its
  count, the hearts show the chip's count and the screen says "Chip saw N
  wrong PINs since unlock".
- Tests: multiple chips, WIPE never touching the record, the signer's wipe,
  the failed destroy, migration from 0.9.20, the copied-back card on the
  lock screen. 935 pass.
- Still open: the TAPSIGNER derive signature (not relied on; the account
  checks are).

## 0.9.20: UNBIND CHIP keeps the chip; DESTROY CHIP is its own choice

- **Found 18 Dec on the device: STOP USING IT destroyed the blank chip.**
  It rolled the chip's pairing secret to a random value nobody kept, so no
  wallet could set the chip up again. Its confirmation only said "the chip
  is ended", which didn't make clear the chip would be destroyed. Chip #1
  was lost this way (it was the sacrificial test chip, and the test wallet
  is fine).
- **UNBIND CHIP** (was STOP USING IT): the seed goes back to the PIN alone and
  the chip stays usable. The chip's SECRET is overwritten and its PIN
  cleared. Its pairing secret is rolled to a new value only this card
  keeps (DeriveKey with a nonce whose result the device works out, the
  same maths as Microchip's datasheet and CryptoAuthLib). So **SET UP CHIP
  binds it again**, for this wallet or a new one, even after a WIPE, while
  every older copy of the card is locked out. The new secret goes to the
  card before the chip takes it, and both are kept until it has. A power
  cut anywhere leaves the seed opening with the PIN and the chip bindable.
- **DESTROY CHIP**: a separate row, asked twice. First on the hardware menu,
  then "REALLY DESTROY?" on the signer's own screen, both defaulting to NO,
  both in plain words. Then the PIN. Works on a bound chip and on one this
  card unbound.
- Plain warnings wherever a chip can be destroyed:
  - **WIPE** with a bound chip says the chip is DESTROYED too, and that
    UNBIND CHIP keeps it.
  - **The last PIN try** says "LAST TRY: next wipes seed + chip".
  - **The TRY LIMIT TEST** says it destroys the chip.
- A WIPE ends a chip only while it's bound to that seed. An unbound chip
  guards nothing, so the next wallet can set it up.
- A chip this card can't use now says "Set up by another card, or
  destroyed", not "Locked to another card's seed". The device can't tell
  the two apart.
- The M5 chip's row is called UNBIND CHIP too. It was always rebindable.
- An unbind whose chip step doesn't finish (seen 18 Dec on a real chip)
  now ends on a CHIP UNBOUND screen. It says the seed uses the PIN alone
  and names the chip step that didn't finish, which the boot log records
  too ("chip: unbind: ..."). Before, it was a red line cut off at 40
  letters on the PIN screen. Any PIN-screen error too long for its line
  now opens in full.
- **HISTORY shows a transaction's whole label when it fits** ("Consolidation"
  lost only its last letter to a 12-letter cut). Lists now fit the
  right-hand text to the room beside the amount and end it with "..." only
  when it really doesn't fit.
- **Confirmed on the device (18 Dec, a fresh blank chip on the top
  header):** DRY RUN, SET UP CHIP, everyday unlock and sending, wrong PINs,
  missing chip (pulled while on and off), CHANGE PIN, and **UNBIND then SET
  UP CHIP again, five times, with no tries used**. So the real chip agrees
  with the device's working-out of the rolled pairing secret. One earlier
  unbind ended with "the chip wasn't fully reset" (the screen fixed below).
  Its boot log was lost to a restart, so the cause is unknown; SET UP CHIP
  bound the chip again afterwards. Still to do: the copied-card test.

## 0.9.19: card accounts checked field by field (outside review)

From an outside review of 0.9.18 (17 Dec):
- **A card's account is only saved if everything it reported agrees**: the
  derived key, its chain code (a different chain code gives different
  addresses from the same key), the master key, the depth and child
  number, the path the card says it's on, and that both xpubs are public.
  0.9.18 compared only the key and depth. For both USE AS ITS OWN WALLET
  and USE AS MULTISIG KEY. A mismatch names the fields (never values) on
  screen and in the boot log. Agreement among one card's answers isn't
  proof the card is honest; it catches a card or link that got it wrong.
- The unexplained TAPSIGNER derive signature (9 Dec) is still not relied
  on; the log now says "signature unverified", and tries the xpubs' chain
  codes too, so a real card's log may finally show what it signs.
  **Keep TAPSIGNER card wallets off real funds until a real card has been
  checked end to end** (addresses and a test spend against Nunchuk).
- CHANGE CODE refuses anything but 0-9 before talking to the card
  (str.isdigit() takes other scripts' digits; the keypad already only
  offers 0-9).
- Chip case fit check: a CAD error is now an error, not "no overlap"; the
  pegs' height is measured in the tray, not worked out from the design.
- Not yet confirmed with a real card.

## 0.9.18: SATSCARD's next slot can be set up

- **Found 9 Dec on the device: after sweeping slot 1, the card showed "Slot
  2 of 10: UNUSED" with only OPENED SLOTS and DONE, no way to get a new
  address.** A real card moves to the next slot by itself when one is
  opened (Coinkite's protocol: "The active slot number increases by one");
  the wallet offered setup only while the card stayed on the opened slot,
  which is how the simulated card behaved. Now an unused slot shows SET UP
  THIS SLOT, and the simulated card moves on the same way as a real one.
- The card's last slot, once opened, says "All slots used."
- Not yet confirmed with a real card.

## 0.9.17: TAPSIGNER wallet set-up doesn't hang on the path signature

- **Found 9 Dec on the device with 0.9.16: the card's signature on its
  "moved to the path" reply matched neither of its keys**, in the form
  Coinkite's document and emulator describe. Coinkite's own library
  doesn't check that signature when it sets the path either, and the
  wallet's safety doesn't rest on it: the account key the card names must
  equal its xpub (now also the right depth, and for the multisig key too),
  and every signature the card makes when spending is verified. So a
  mismatch is now noted in the boot log (`nfc: derive: ...`), not fatal.
- Not yet confirmed with a real card.

## 0.9.16: TAPSIGNER as its own wallet

- **Found 9 Dec on the device with 0.9.15: USE AS ITS OWN WALLET stopped
  at "the card's signature doesn't check out".** When the card moves to
  the wallet's path it signs its answer; the wallet checked that signature
  only against the derived key (as Coinkite's protocol document says),
  while Coinkite's own library checks it against the card's master key.
  Either of the card's two keys is now accepted; the account key is still
  checked against the card's own xpub before anything is saved.
- The boot log says which key signed (`nfc: derive: signed by the ...
  key`), or that neither did.
- The 0.9.15 boot log shows the genuine check passing on the TAPSIGNER.
- Not yet confirmed with a real card.

## 0.9.15: genuine cards show as genuine

- **Found 9 Dec on the device with 0.9.14: both cards (SATSCARD and
  TAPSIGNER) now read and work, but each said "not verified as genuine".**
  The factory certificates on real cards use the signature header for a
  compressed key (31-34); the wallet only accepted 27-30 and 39-42, so the
  chain back to Coinkite's factory key couldn't be followed. It now reads
  the header the same way Coinkite's own library does. The factory key
  itself and the rest of the check are unchanged: a card still has to
  prove it holds its key, and its certificates must lead to Coinkite.
- If a check fails, the boot log says which part (`nfc: genuine: ...`).
- Not yet confirmed with a real card.

## 0.9.14: the card's first reply is understood

- **Found 9 Dec on the device with 0.9.13: the NFC Unit now connects to
  the card every time** (the boot log shows it answering, selected and
  opened on each tap), but CAN'T READ IT said "garbled reply: indefinite
  lengths not supported". The card's first reply uses a form of CBOR our
  strict reader refused (a list or text whose end is marked instead of
  counted). That form is now read, still with the same size and depth
  limits.
- If a reply still can't be read, the message says at which byte, and the
  boot log gets a line per exchange (`nfc: reply: N bytes, sw 9000,
  frames, resent`): sizes and counts only, never the card's data.
- Not yet confirmed with a real card.

## 0.9.13: a good tap reads through, not "garbled"

- **Fixed (found 8 Dec on the device, NFC Unit): the card was heard, then
  CAN'T READ IT said "garbled answer" though it was held still.** Over the
  Unit's I2C relay each register read takes a few ms, and the wallet gave
  up waiting for the end of a frame on the same 10 ms the chip uses, so a
  frame still arriving looked broken. The chip's own timer now decides
  when nobody answered; the wallet just waits long enough to see it.
- Frames from the card are now at most 64 bytes (M5Stack's default; the
  card splits longer answers), and a damaged frame is asked for again
  (ISO 14443-4 R(NAK)) instead of shown as an error. A card that fails to
  connect is tried three times, field off and on between, before any
  message; the first exchange gets one more go too.
- The message now says at which step it failed (waking it, selecting it,
  opening it, talking to it).
- Not yet confirmed with a real card.

## 0.9.12: the NFC reader hears cards

- **Fixed (found 8 Dec on the device, Cap and Unit alike): both readers
  were found, but no card was ever detected.** The reader set its
  receive-mask timer in 512/fc steps (a value from M5Stack's *card
  emulation* setup), which kept the receiver shut ~600 us after asking
  "any card there?"; cards answer at ~90 us. Now 64/fc steps, as M5Stack's
  reader code. Also as M5Stack's library: the field goes on through the
  chip's collision avoidance, the anticollision answer is read the same
  way, and a parity flag alone no longer throws a good frame away.
- Each NFC step goes to the boot log once (field on, no card, card
  answered, selected, ISO-DEP, or where it failed), with no card numbers
  or data, so the next try shows exactly how far it got.
- Not yet confirmed with a real card.

## 0.9.11: SATSCARD and TAPSIGNER in full

Never tried on real cards yet (docs/HARDWARE_TEST.md 8a): it follows
Coinkite's protocol document and passes against simulated cards.

- **TAPSIGNER as a wallet of its own** (TAPSIGNER › USE AS ITS OWN WALLET):
  native SegWit at m/84h, the same addresses Nunchuk shows for the card.
  This device watches; to send, it shows the transaction and you tap the
  card and type its code. It's listed under WALLETS (tagged CARD), with its
  public descriptor for Sparrow, and comes back with card backups.
- **SET UP CARD** for a new TAPSIGNER (it picks its key, once), **BACK UP
  CARD** (the card's own encrypted backup, to InsertCoin-exports on the
  microSD and as a QR), **CHECK BACKUP** (opened on the signer's screen with
  the key from the card's back: is it really this card's key?), and
  **CHANGE CODE** (the card insists on a backup first).
- The TAPSIGNER menu checks the card is a genuine Coinkite card, as the
  SATSCARD menu does.
- **SATSCARD › OPENED SLOTS**: every slot opened before (here or in
  another app), with what's left on it, and SWEEP for those coins. An
  opened current slot shows its address and balance too.
- The card's own signature on a key change (derive) is now checked.
- Codes up to 32 digits (a TAPSIGNER's changed code can be longer than 6).
- TAP CARD says where to hold the card: on the NFC Unit when that's the
  reader, on the back for the Cap.

## 0.9.10: a glitch is never "used up"

- **Fixed (found by tonight's overnight tests, never seen on the device):**
  a one-off chip error during unlock (a watchdog, a garbled reply) could
  be read as the chip's own verdict: "the chip doesn't know this device"
  or CHIP USED UP, which offers WIPE without a PIN. Now only the chip's
  actual "doesn't match" status means another pairing, and "used up" also
  needs the chip's counters to agree. Anything else is a plain error; the
  next try works.
- **Fixed: the TRY LIMIT TEST's "TEST PASSED" screen couldn't be drawn**
  (a window colour the screens don't have), which would have crashed the
  signer's screen at the end of the test. The chip test now draws every
  new screen, so this kind of mistake fails the tests.
- **Fixed the same mistake in VERIFY BACKUP** (since 0.8.x): with every copy
  fine, its BACKUP CHECK screen asked for the same missing colour, so a
  good check would have crashed the signer's screen. A new test checks
  every window colour any screen asks for.
- SET UP CHIP?'s warning fits one page; TEST CHIP › HOW TO TEST lists the
  pull-while-unlocked check.
- Overnight checks on the simulator (watchdog modelled): chip #1's night
  replayed (0.9.6's failed setup and 2-try unlocks, at 8 different
  watchdog timings), then 0.9.10 on the same chip and card: 40 unlocks in
  a row, each first try, and the whole 10c checklist through the wipe;
  the once-a-second pull check hammered alongside 30 unlocks and two PIN
  changes, 0 errors (without the chip lock it broke an unlock).

## 0.9.9: LOCK IF PULLED for the blank chip

- **LOCK IF PULLED** (SECURE CHIP, on by default) now works for the blank
  chip too, wherever it's wired: while the wallet is open the chip is asked
  once a second whether it's still there (one wake, no PIN, no try). Missing
  three times in a row, about a second in all, and the wallet locks; plug
  it back in and the PIN opens it. Before, only the side port's M5 chip was
  watched. The setting is shared by both chips.
- Chip commands in the signer now take turns (one lock for the chip bus),
  so the once-a-second check can never land in the middle of a PIN check.
  The check talks only to the chip it already knows (one Info command at
  its own address); when that chip stops answering it doesn't scan the
  buses, so add-ons sharing them (NFC Unit on the side port) aren't
  disturbed.

## 0.9.8: the right chip says MISSING

- **Fixed: HARDWARE › M5 SECURE CHIP said MISSING** once the seed was on a
  blank chip (it took "the seed needs a chip" to mean the M5 one). Now only
  the chip the seed really needs can say MISSING.
- A chip command that fails is written to the boot log (which command, and
  how long after the chip woke; never any data), so the next problem shows
  exactly where.

## 0.9.7: the blank chip's watchdog

- **Fixed (found on chip #1, 7 Dec): "secure chip: watchdog"** during SET
  UP CHIP, and unlocks that needed 2-3 tries afterwards. The chip falls
  asleep about 1.3 s after it wakes, and 0.9.6 ran a whole PIN step in one
  wake, up to ~30 Counter bumps included; each retry got further because
  fewer bumps were left. Every step now gets its own short wake (the longest
  well under 0.3 s), and the simulator models the watchdog so the tests
  catch it. Nothing on the chip was lost: it writes the new limit before
  the bumps, and a setup cut short before the secret went in gets one now.

## 0.9.6: the blank chip in the wallet

Not yet tried on a real chip: the next step is the sacrificial test on
chip #1 (docs/HARDWARE_TEST.md, 10c).

- **SET UP CHIP** (SETUP › DEVICE › HARDWARE › SECURE CHIP, on a blank
  ATECC608B; PERMANENT): locks the chip as your seed's PIN guard and
  re-encrypts the seed with a secret only the chip hands out, for the right
  PIN. A copied SD card is then useless without the chip, and the chip
  allows 13 wrong PINs in a row, ever: copying the card back doesn't reset
  its count. Making a new wallet with a blank chip plugged in offers **SET
  UP THE CHIP** first, so no copy that opens with the PIN alone is ever
  written. A power cut during setup is safe: run it again with the same PIN.
- **TRIES LEFT** (the chip's own count) and **TEST CHIP** (the steps, and a
  TRY LIMIT TEST that uses the chip up, for test chips).
- **CHIP USED UP**: when the chip refuses for good, the unlock screen says
  so and offers WIPE (restore from your words).
- WIPE, the 10th wrong PIN and STOP USING IT end the chip (no copy of the
  card can use it again). Duress, wipe and game PINs aren't offered with
  the blank chip yet.
- PIN changes on the blank chip are crash-safe (the new file is written
  before the chip changes).
- **Card audit** (tools/card_audit.py) knows blank-chip seed files.
- The desktop simulator's blank chip (CZ_SE=sim-blank) is now the full
  ATECC608B simulator, so the whole setup runs on a PC.

## 0.9.5: the two editions, by name

- **Savings Edition** (the wallet image) and **Spending Edition** (the app,
  from M5Stack's Store) everywhere: ABOUT names the edition under the
  version, and the README, SECURITY.md, the site, the booklet and the Store
  listing use the two names. "Store edition" is gone: the Store is where
  the Spending Edition comes from, its *Store build*
  (docs/SPENDING_EDITION.md, was STORE_EDITION.md). `install.sh --app`
  installs the same edition by hand, for development.
- **License**: a new Additional Permission lets M5Stack's CardputerZero
  Store host, mirror and distribute the packages Revolution81 publishes
  there, unchanged, with their listing, and lets anyone install and use
  them from it. Everything else in the license is unchanged.
- **Spending Edition build**: the four bundled Python packages come from
  PyPI only. On the device, Raspberry Pi OS's /etc/pip.conf adds piwheels,
  whose rebuilt copy of shamir-mnemonic has other bytes: the build refused
  it (its SHA-256 isn't in requirements.lock), as it should. pip now reads
  no config file for these downloads. Confirmed on the device: it builds
  and installs, and opens from the home screen.

## 0.9.4

- **Blank chip: DRY RUN** (SETUP › DEVICE › HARDWARE › SECURE CHIP, on a
  blank chip; not yet tried on the device). Reads the chip and says what
  the setup would do: how many config bytes it would write, that the I2C
  address stays 0x60, the try limit, and that the lock is permanent. It
  writes nothing. The current and planned config zones go to the journal,
  so a test card's boot log shows them byte for byte.
- **Blank chip, built and tested in software** (not in the menus beyond
  the dry run; docs/BLANK_CHIP.md):
  - the chip's maths (core/hw/atecc_proto.py), matching Microchip's own
    CryptoAuthLib, compiled from source, on 200 random cases;
  - a simulated ATECC608B (core/hw/atecc_sim.py) that starts from the real
    chip's factory config and enforces its rules, taking the stricter
    reading wherever Microchip's public documents don't settle it;
  - the config layout (core/hw/atecc_layout.py): COLDCARD Mk4's, except the
    I2C address byte (kept at 0x60) and the duress slots, with checks that
    refuse a layout that would lose the chip;
  - setup, unlock, a try limit counted in the chip (13 wrong PINs in a row,
    then never again, the right PIN included), change PIN, and the brick
    (core/hw/blank_chip.py), with 21 tests: copying the card doesn't reset
    the count, another device gets nothing, nothing secret crosses the
    wires in clear after setup.

## 0.9.3

- **Blank chip, step 1: read its factory settings** (read only). With a
  blank ATECC608 found, the signer writes the chip's revision and its whole
  config zone to the journal, at start and again on opening HARDWARE or
  RESCAN (at most once a minute), so a test card's boot log shows what the
  chip really holds before the setup writes anything. A test checks only
  Read and Info commands are sent. Seen on the device: the blank chip on the
  breadboard (top header pins 3 and 1) shows as SECURE CHIP: GPIO.

## 0.9.2: the store edition

- **Insert Coin in M5Stack's Store** (built, not yet tried on the device or
  submitted). A spending wallet that installs and updates from the
  CardputerZero's Store: `tools/build_store_deb.py` makes
  `insert-coin_0.9.2_arm64.deb`, and `store/` holds the listing (six
  screenshots, the icon, `app-builder.json`). See docs/STORE_EDITION.md.
  - **Nothing runs as root**, as the Store requires. The same signer, app,
    network and camera services as every edition, each its own user and
    sandbox (made from `deploy/*.service`), plus a power service for the
    battery and screen light. A session starts by socket activation (the
    home-screen icon connects; only the launcher's user may) and the
    services stop by themselves when the wallet closes, so the signer
    forgets the seed. Nothing starts at boot.
  - **What needs root says SAVINGS**, in gold, with a screen on what it does
    and a QR to the project: Vault mode, the add-ons (secure chip,
    fingerprint, NFC and TAP), card backup, history export, USB stick,
    SHARE FILES, paper wallets, Savings accounts. SETUP › SAVINGS EDITION
    lists everything the full edition adds. UPDATE says the Store does it.
  - Wi-Fi is joined from the device's own settings; offline shows
    OFFLINE - NO NETWORK rather than Vault mode.
  - Python packages come from Debian (signed by its archive); the four
    pure-Python ones it lacks are bundled, each checked against
    requirements.lock's SHA-256. The full test suite passes with Debian
    13's versions (cryptography 43, argon2-cffi 21, Pillow 11).
  - The wallet's data is kept when the app is removed or purged; WIPE
    DEVICE erases it.

## 0.9.1: first public beta

The first release meant for people other than the developer: a wallet
image and everything since 0.8.27 below (0.8.28 to 0.9.0 were test builds
on one device). **Beta: no outside security review yet. Small amounts
only.** What has and hasn't been tried on a real Cardputer Zero is listed
in the release notes.

- **Hold Tab for RESCAN** (not yet tried on the device): hold Tab for a
  second on any of the app's screens, typing too, to look for add-ons again.
  Easier to find than Fn+R, which still works. A quick tap is still Tab, but
  it now acts when the key comes up rather than when it goes down, so a
  hold never first fills in a word or shows a PIN. On the signer's own
  screens (PIN entry) a long Tab is just Tab. HARDWARE, the booklet and the
  site say "hold Tab".
- **Pulling the network cable** (seen on the device, fix not yet tried):
  the status bar switched from the cable icon to a *connected* Wi-Fi icon
  for up to a minute, then went grey. The server connection had gone
  through the cable, but nothing noticed it was dead until the next sync
  failed. Now the connection is dropped the moment the cable comes out
  (grey icon) and the wallet tries again at once, over Wi-Fi if it's
  joined.

- **LOCK IF PULLED** (0.8.59, confirmed on the device; HARDWARE › M5 SECURE
  CHIP, on by default):
  pulling the seed's chip out of the side port locks an open wallet at
  once, like taking a key out (CHIP PULLED OUT: LOCKED). Unlocking then
  needs the chip back in, and the PIN. Before, the seed stayed in the
  signer's memory until LOCK, auto lock or a restart (the chip is only
  needed to unlock). The side-port watch notices within a quarter second.
  Not for a chip on the top header, which isn't watched while running.
- **HARDWARE follows the ports** (0.8.59, confirmed on the device): seen on the device, the menu
  still listed the M5 chip after it was unplugged. The list now updates as
  soon as a unit comes or goes, and a screen about that unit (M5 SECURE
  CHIP...) closes back to HARDWARE, since what it offered no longer holds.
- **Fn+R rescans from any screen** (0.8.58, confirmed on the device): the same safe scan as
  HARDWARE › RESCAN (the fingerprint question first, I2C only if nothing
  answers), from any of the app's screens, while typing too. A note along
  the bottom then says what's on each port (SIDE: M5 CHIP / TOP: NOTHING).
  Not on the signer's own screens (PIN, seed words), which keep every key
  from the app; the chip the seed needs is found by itself there (0.8.57).
  M5's keyboard driver reports Fn as its own key: Fn+R is recognised that
  way and as a held modifier. If it does nothing on the device, a test
  card's boot log shows what Fn+R sends.
- **Notes when add-ons come and go** (0.8.58): M5 CHIP UNPLUGGED,
  FINGERPRINT FOUND, SECURE CHIP FOUND, for 3 seconds at the bottom of the
  screen, so you know what the side port did without opening HARDWARE.
  Booklet: fn+R on the controls page and in the POWER-UPS swap box.
- **The seed's chip can be unplugged and plugged back in** (0.8.57). Seen
  on the device: with the M5 chip pulled out and the wallet locked, the PIN
  said "Secure chip not connected" even after the chip went back in, until
  a restart. Now, while the seed is locked to a chip that isn't connected,
  the side port is checked every few seconds the same way as at start: the
  fingerprint question first (with fresh power), and only with no answer a
  brief look for the chip on I2C. Found, the port stays on I2C and the PIN
  works within about 10 seconds. A fingerprint sensor that answers is
  still never put on I2C, and without a chip-locked seed the watch still
  never switches to I2C.
- **New wallets can use the secure chip from the start** (0.8.56, confirmed
  on the device with the M5 chip on the side port). With a
  usable chip plugged in, setup asks SECURE CHIP? (USE THE CHIP / NO CHIP)
  before the PIN. Chosen, the seed is written locked to the chip the first
  time, so the card never holds a copy that opens with the PIN alone
  (binding later from HARDWARE re-encrypts, but the SD card may keep the
  old copy in remapped blocks). Without a chip, setup asks nothing new.

- **A PayJoin receiver answering with JSON that isn't an object**
  (`"no"`, `[1]`) crashed the error message; found by the fuzzer's 20,000
  rounds (0.8.55). The other rounds, the menu crawler and the memory-leak
  run (no leaks) were clean.
- **Fuzzing found two bugs** (0.8.54):
  - **The config.txt edit could cut the owner's lines.** If our block's
    end marker had been damaged, the next run's removal stretched to the
    new block's end, taking whatever sat between. Now only a whole,
    intact block is ever removed; damaged text is left alone (an extra
    `gpio=4=op,dl` is harmless).
  - **A malformed chip list crashed the hardware scan.** It's now ignored.
  - New fuzz targets: the signer's NFC relay checks, its byte replies,
    the EXT bus helper's overlay listing, the config.txt block and the
    chip list.
- **Side-port units checked 4 times a second** (0.8.53, was 2): after
  an M5 chip or NFC Unit is pulled, the port is back on UART within
  about a quarter second, before the next plug can go in.
- **RESCAN finds whatever's on the side port** (0.8.52), and LOOK FOR
  CHIP / NFC is gone.
  - Start and RESCAN ask for the fingerprint on serial first, giving the
    port fresh power. Only if nothing answers does the port go to I2C,
    and only while an M5 chip or NFC Unit answers there.
  - A healthy fingerprint sensor always answers first, so it's never put
    on the keyboard's bus. The background watch never switches to I2C.
  - **Anything unplugged** from the port while it's on I2C puts the whole
    port back on UART within half a second.
  - The M5 chip and the NFC Unit on a Grove hub are both found.
  - Booklet: power off to swap, then RESCAN; never put the fingerprint on
    a hub.
- **Fingerprint tools are ADVANCED** (0.8.51). ADD A FINGER and QUICK
  UNLOCK only show with SETUP › DEVICE › ADVANCED on, or once fingers
  are saved or quick unlock is on, so they can still be turned off and
  deleted. Quick unlock is a convenience that keeps the seed unlocked for
  hours, and the sensor takes the side port the M5 chip could use.
  HARDWARE still shows where the sensor is. Booklet: ★ on the
  FINGERPRINT power-up.
- **Hot-swapping can't put a serial unit on the keyboard's bus**
  (0.8.50). A Unit Fingerprint2 stopped answering for good after a
  hot-swap. Its serial output had been on the keyboard's I2C bus for
  about 3 s, fighting it (a loopback test showed the Cardputer's side
  still works, and the 0.8.41 code doesn't find it either). Now:
  - **The side port is never switched to I2C on a guess.** It only
    switches for HARDWARE › LOOK FOR CHIP / NFC, for the unit found
    there last time, or for the chip the seed needs. Even then, only
    when nothing has answered on UART. LOOK FOR CHIP / NFC refuses while
    a fingerprint sensor is in, and warns before switching.
  - **A unit pulled out puts the port back on UART within half a
    second** (checked twice a second, and a miss is re-checked at once),
    before anything else can be plugged in. It then has to be asked for
    again.
  - **Booklet (POWER-UPS):** swap side-port add-ons with the power off;
    use LOOK FOR CHIP / NFC for the M5 chip or the NFC Unit.
- **Fingerprint diagnostics** (0.8.47). Fresh power didn't help (the
  0.8.46 log), and neither did removing the config.txt line. When nothing
  answers, the boot log now shows the UART pins' setup (`pinctrl get
  4,14,15`) and one try at 57600, 9600, 19200 and 38400 baud. These
  reads change nothing, and run three times at most per start.
- **Fingerprint sensor missed** (0.8.46, the fresh-power fix didn't
  help). Plugged in at
  start or while running, it was never found from 0.8.42 on. The boot
  logs show Unit Fingerprint2 answering within a second of its 5 V coming
  on (when it was found), and not at all later. 0.8.42 asked it about
  3 s after power-on, behind the new GPIO-header scan. The fix:
  - the side port is asked first;
  - unless its 5 V just came on, the 5 V is switched off and on before
    asking (only while the port is on UART);
  - the hot-swap watch does the same every 8 s.
- **Title to wallet faster again** (0.8.46): the hardware scan isn't
  repeated straight after the title screen's.
- **Hot-swapping the side port** (0.8.44). With M5's chip in and the port
  on I2C, swapping in the fingerprint sensor put its serial line on the
  keyboard's bus: the boot log shows 1,800 failed keyboard reads, and the
  keys were dead until it came out. Now a watcher checks the I2C unit
  every 1.5 s. Two misses in a row put the port back on UART, so keys
  come back within about 3 s, and a fingerprint sensor plugged in then is
  found without RESCAN. An M5 chip or NFC Unit plugged in still needs
  RESCAN (that switches the port to I2C, which is done only on request).
- **HARDWARE colours** (0.8.45, back as they were): the word says where
  (GROVE side, GPIO top); its colour says the state: white found, gold
  the seed needs it, blue a blank chip or quick unlock on, red missing.
- The boot log confirms the chip bus on the GPIO header can be made and
  removed while running (`i2c-gpio 3.i2c: using lines ...`).
- **M5's secure chip on the side port stopped the start** (0.8.43, confirmed
  on the device: it starts and HARDWARE finds it). GPIO4 picks the side port's wires (low =
  UART, high = I2C1, the keyboard's bus) and floats high on its default
  pull-up until Linux sets it low about 14 s in, while the side port's
  5 V is still off. The unpowered Unit ID then sat on the keyboard's bus
  just as the power chip started, as the breadboard chip on pins 8/10
  did. The update adds `gpio=4=op,dl` to config.txt, in a marked block
  with a backup (config.txt.insertcoin-bak): the boot firmware drives it
  low, to UART, from power-on. That's the level Linux sets anyway, so
  nothing else changes. It takes effect from the next start.
- **HARDWARE finds add-ons by itself** (0.8.42). The menu is now M5
  SECURE CHIP, SECURE CHIP, FINGERPRINT and NFC, each NONE or where it
  is: GROVE (the side port) or GPIO (the header on top). The Cap and the
  NFC Unit are both just NFC. EXT HEADER is gone.
  - **0.8.41's EXT HEADER never did anything:** the root helper passes
    on only its first word, so `extbus chip` arrived as `extbus` and was
    refused. Its commands are one word now, and a test checks that.
  - **Side port:** fingerprint (UART) is asked first. If nothing answers,
    the port switches to I2C (GPIO4, M5's `grove_fun`) and looks for M5's
    chip (0x35) or the NFC Unit (0x50). It stays on I2C only while
    something answers there, since it's then the keyboard's bus.
  - **NFC Unit on the side port:** the app still never opens the
    keyboard's bus. The signer relays its transfers to address 0x50
    only, after an ST25R3916 has answered there, and only while the port
    is on I2C. Card data is still handled in the app.
  - **Blank chip on top (pins 3/1):** when no Cap answers, the root
    helper makes the chip's I2C bus while running (`dtoverlay i2c-gpio`)
    and hands it to the signer. If no chip is there, it removes the bus
    again. Nothing is written to config.txt, so nothing can stop the next
    start.
  - With both a Trust&GO and a blank chip fitted, the ready one is used.
- **Fixed: boot loop with a secure chip on the EXT header** (0.8.41).
  Wired to pins 8 and 10, the chip shared I2C1 with the keyboard and the
  IO expander; its power (pin 6) only comes on once the wallet starts, so
  at power-on the unpowered chip held the bus down, the IO expander never
  got its "system up" and restarted the Cardputer (M5 logo, black, M5
  logo...). The chip goes on a bus of its own, pin 3 SDA and pin 1 SCL
  (the setting for it, EXT HEADER, didn't work: replaced in 0.8.42). Breadboard diagram and board notes
  updated; the board drawing itself still needs rerouting before ordering.
- **Unlocking** (0.8.40): while the PIN is checked, one gem slides back and
  forth instead of the row filling up, which on the device read like a
  count (2 lit one time, 3 the next) though it only showed how far the
  animation had got.
- **Snappier menus** (0.8.39). Each key press used to cost two app frames
  (press and release) and four panel writes (the signer redrew the old
  frame on every key before the app's new one arrived, then waited up to
  30 ms to notice it). Now: one frame per press, the signer redraws only
  when the app's frame comes in and wakes for it at once, unchanged frames
  aren't sent or written to the panel, and the night sky behind every
  menu (most of a frame's drawing) is drawn once and reused: a menu frame
  takes about a quarter of the time it did.
- **Start-up flicker** (0.8.39): the backlight is dimmed to its lowest step
  while the panel is set up and turned back up with the first real frame,
  so what's left of the flash happens in the dark (0.8.36 made it shorter).
- **COIN INVADERS** (0.8.39): shots and bombs are checked every 2 px of the
  way, so at the device's frame rate a shot can't pass through an invader
  between frames; the score moved right of the signer's corner, which it
  always paints (black when the app has the screen, gold when the signer
  does).
- **Site and booklet** brought up to 0.8.38: the booklet's SETUP MAP is the
  new layout (★ marks the ADVANCED tools), SHIELDS has the game PIN, HOUSE
  RULES and POWER-UPS point to the new places; the site gains TRICK PINS,
  PRIVACY (silent payments, PayJoin), CO-SIGN and TOOLBOX cards, marked
  "new in 0.8.38" until an image carries them. The four SCREEN TOUR pages
  are gone, and a STATUS BAR page (p. 9) explains every icon in the strip
  along the top: 17 pages.
- **Menus regrouped** (0.8.38): SETUP is now SECURITY, WALLETS, BACKUP,
  NETWORK, FILES, TOOLS, DEVICE, UPDATE, ABOUT, WIPE DEVICE. SECURITY holds
  PINS, LIMITS (ONLINE CAP, SPENDING POLICY, CO-SIGN) and AUTO LOCK; LOCK NOW
  shows only with fingerprint quick unlock on (otherwise L does the same).
  WALLETS left TOOLS for the top level. DISPLAY & SOUND became DEVICE, with
  HARDWARE and ADVANCED. A switch that shows or hides rows keeps the cursor
  on itself.
- **GAME PIN** (0.8.38, SECURITY › PINS): at unlock it opens COIN INVADERS
  instead of the wallet. GAME ONLY leaves the wallet locked underneath; GAME
  + WIPE erases everything first, so afterwards the device starts like new.
  One stage that repeats a little faster each wave: five rows of invaders,
  shields, a bonus saucer, three lives, score and a saved high score. Z / C
  move, OK fires, hold HOME 1.5 s to leave. See SECURITY.md for how it hides.
- **SECURITY › PINS** (0.8.37): CHANGE PIN, DURESS PIN, WIPE PIN and LOGIN
  COUNTDOWN in their own menu (the blank chip's brick PIN will join them);
  SECURITY keeps AUTO LOCK, SPENDING POLICY, CO-SIGN, ONLINE CAP, HARDWARE
  and LOCK NOW.
- **SETUP › ADVANCED** (0.8.36), off by default: hides Co-Sign, temporary
  seed, child seeds, Key Teleport, address explorer, paper wallets, the
  watch-only and label exports, QR format, and the SegWit/Taproot choice in
  NEW MULTISIG (SegWit when off). Anything in use (a temporary seed loaded,
  Co-Sign on, BBQr chosen) stays in its menu either way.
- **Unlock without the pop-up**: the PIN is checked on the PIN screen itself
  (gems light in turn, UNLOCKING... underneath) instead of a busy window
  flashing up for the second Argon2 takes.
- **Start-up flicker**: the framebuffer is cleared to black before and after
  the panel's mode set, so leftover memory no longer flashes white down one
  side between the M5 logo and the title (to be confirmed on the device).

- **Fixed: DELETE ALL on a sleeping fingerprint sensor.** The boot log
  showed it: asleep, the sensor answers every command with code 0xFE (a
  proper reply, so the "no answer" wake-up never ran). 0xFE now wakes it
  and asks again. Also two flaky tests fixed (a random x that wasn't a
  point; an xpub ending in "h").
- **Fingerprint commands in the boot log**: each command, the sensor's
  reply bytes and how long it took (finger polling only when it fails), to
  find why DELETE ALL still doesn't clear on the device. No templates or
  images are ever read, so nothing secret is logged.
- **NFC Cap found on the device** (and still found after RESCAN in 0.8.33,
  confirmed in its boot log) (boot log: ST25R3916 rev 2, CC1101
  version 0x14 put to sleep), which confirms the pin map. Fixed: the next
  scan (opening HARDWARE, RESCAN) lost it again ("GPIO22 in use"), because
  closing the reader didn't release the SPI bus and chip-select pin.
- **Fingerprint sensor asleep.** Unit Fingerprint2 sleeps after 10 s
  without a command (its default) and then ignores everything but
  "activate", so DELETE ALL did nothing when chosen after a pause. Every
  command that gets no answer now wakes the sensor and asks once more.
- **Fingerprint count after adding or deleting.** Saving and erasing write
  the sensor's flash and can take over a second; the old 1-second timeout
  cut those replies off, and the late reply was then read as the answer to
  the next command (0 saved after a save; DELETE ALL looked like it did
  nothing). Longer timeouts for those commands, stale replies dropped
  before each command, the count re-read once the sensor has settled, the
  next free slot read from the sensor (a second finger no longer
  overwrites the first), DELETE ALL says if the sensor didn't clear, and
  only one handle on the serial port at a time.
- **Add-on power, the way M5's system does it.** (confirmed: the
  fingerprint sensor is found.) The boot log showed both
  5 V outputs off and held by the kernel: M5Stack's overlay makes them
  gpio-leds named grove_5v_out and ext_5v_out (default off), switched through
  /sys/class/leds/<name>/brightness. The app now writes 1 there (gpio group,
  M5's own tmpfiles rule) at start and on RESCAN; the root helper does the
  same as a fallback.
- **Add-on diagnostics in the boot log.** The 5 V outputs are switched one
  at a time (0.8.29 asked for both at once and the kernel refused with
  EBUSY, so neither came on), and a read-only report (tools/hwdiag.py)
  records who holds each GPIO line, the pin functions, the M5IOE1's GPIO
  registers, the boot config and the serial/SPI devices. The fingerprint
  screen tells "nothing received" from "received, garbled".
- **Add-ons got no power (not yet confirmed fixed).** The Grove port's and the EXT header's
  5 V are switched by the M5IOE1 chip (lines 3 and 12), which M5Stack's
  launcher used to switch on; the wallet image turns that launcher off, so
  the fingerprint sensor and the NFC Cap stayed unpowered. The app now has
  the root helper switch both on at start (cz-backup addons).
- **NFC Cap pins** (confirmed on the device in 0.8.31's boot log). The Cap's pins are now matched to the
  Zero's EXT header: its power switch (GPIO26) is switched on, the NFC chip
  is selected on GPIO22 instead of the screen's CE0, and the CC1101's GDO0,
  wired to the Grove port's UART TX, is tri-stated so it can't jam the
  fingerprint sensor. The NFC and FINGERPRINT screens now say why nothing
  was found.
- **Updates can bring system changes.** A signed update now carries a fixed
  list of system steps (tools/migrate.py; the first gives the app the gpio
  group the Cap needs), run as root right after installing. On a device
  updated by an older helper, the app asks for them once at start and
  restarts itself.

- **ADDRESS EXPLORER** (SETUP › TOOLS): every receive and change address with
  its balance and label, verified on the signer's screen, 20 more at a time.
- **CARD BACKUP › VERIFY**: opens every backup on the device, card and USB
  stick and shows which open with this seed.
- **18-word seeds** everywhere 12 and 24 work (create, dice, restore, child
  seeds, split shares of 27 words).
- **IMPORT XPRV**: restore from a master private key (typed or scanned).
- **NOTES & PASSWORDS** (SETUP › TOOLS): notes and passwords kept by the
  signer, encrypted with the seed, carried in card backups; passwords as QR;
  **BIP85 passwords** derived from the seed.
- **SEED XOR** (COLDCARD's format): split a seed into 2 to 4 normal-looking
  seeds, and restore from them.
- **TEMPORARY SEED** and the **SEED VAULT** (SETUP › TOOLS): use another seed
  (words, xprv, Seed XOR parts, a child seed) until LOCK without touching the
  stored one; keep up to 20 extra seeds encrypted with the main one.
- **KEY TELEPORT** (SETUP › TOOLS, COLDCARD's protocol): send a message,
  notes, a vault seed or the seed in use to another device by QR, with two
  passwords said out loud; multisig PSBTs go to a co-signer with no setup.
- **CO-SIGN** (SETUP › SECURITY, COLDCARD's CCC idea): key C on the device
  signs a 2-of-3 only inside its own rules; the rules change only with key
  C's words.
- **Taproot multisig** (NEW MULTISIG › TAPROOT): tr(NUMS, sortedmulti_a),
  built, signed and finalized on the device.
- **Miniscript wallets** (IMPORT DESCRIPTOR): any wsh(...) or Taproot tree
  with this device's key (Liana, Coldcard, Bitcoin Core); the device checks
  and signs, the wallet that made it finalizes.
- **LAN**: the Ethernet port works in Online mode, with a plug icon (green
  on your own server, blue on the default); off with the radios in Vault.
- **SAVE TO USB STICK** (SETUP › FILES): your history CSVs, PSBTs, signed
  transactions, labels and watch-only descriptor onto a stick in the USB-A
  port. Nothing to switch or install.
- **Unit NFC (U216)** as a second NFC reader (its own I2C bus, never the
  keyboard's); HARDWARE › NFC says CAP or UNIT NFC.
- **Silent payments, sending** (BIP-352): pay an sp1q… address from any
  single-sig account; the signer works out the real output and shows the
  sp1q address on the confirm screen. Checked against all of BIP-352's
  test vectors.
- **PayJoin, sending** (BIP-78): paying a request with a PayJoin link
  (BTCPay and others) lets the receiver add a coin, for privacy; the
  signer checks the receiver can't take a sat more, and the normal payment
  goes out if anything fails.
- Text always fits its window: wrapped by real width, reflowed, and split
  into pages (LEFT/RIGHT) when long.

## 0.8.27: first update with the new names

An update for the 0.8.26 wallet image, delivered as
`Insert-Coin-Update-0.8.27.tar.gz` in the `Insert-Coin-Update` folder.

- Spending edition: each session now also runs the power helper, so the
  battery reads the real fuel gauge and SCREEN SLEEP really switches the
  light off (both were only wired up for the wallet image); leaving the
  wallet switches the light back on for the launcher.

## 0.8.26: updates named Insert Coin

- Update files are now **Insert-Coin-Update-X.Y.Z.tar.gz** (and `.sig`),
  matching the wallet image's name, and go in a folder named
  **Insert-Coin-Update** on the card's boot partition. The old
  `czwallet-…` names and `czwallet-update` folder still work. Devices on
  0.8.25 or older only know the old names: for them, rename the two files
  to `czwallet-X.Y.Z.tar.gz` and `czwallet-X.Y.Z.tar.gz.sig` (the signature
  doesn't cover the file name, only the version and contents).
- Release checks: 480 tests, fuzzer, menu crawler, random-key runs and the
  memory-leak run all clean. Fixed in the review:
  - Names of keys that do nothing were written to the system log on every
    device; now only on test cards, as intended (never letters or digits).
  - On the device, PRINT and VIEW ALL always ask the printing service, so a
    stopped service shows as such instead of "no paper wallets".
  - SHARE FILES' 30-second give-up can't itself fail.
- Booklet: a quiet hint, somewhere near the end.

## 0.8.25: the first signed update

The first release delivered through SETUP › UPDATE instead of a new card
image, to check updates end to end on a 0.8.24 wallet image. The wallet is
the same as 0.8.24, plus:

- After an update, the printing, camera and file-sharing services restart
  on the new code too (only those already running), not just the signer,
  the network relay and the wallet.
- **Fixed: a release built on Windows was refused** as an "unsafe entry"
  (correctly: its file names used `\`). `release.py build` now writes `/`
  names, Linux line endings and executable bits from the file's own `#!`
  line, so a release is the same bytes on Windows, macOS or Linux; a
  `.gitattributes` keeps Windows checkouts from changing line endings.

## 0.8.24: steadier outbox screen

From the second session on the device:
- **Fixed: SHARE FILES listed no paper wallets.** The sharing service
  decided whether it was on the device by looking for the card's folder,
  which its sandbox only shows once a history export exists; without one it
  looked in the simulator's folder. It now goes by the root helper, like
  the rest of the wallet.
- **PAPER WALLETS › VIEW ALL** lists every paper wallet kept on the device;
  OK shows its deposit address as a QR. (Addresses only: the keys stay in
  the paper folder, for PRINT and SHARE FILES.)
- **Fixed: a Canon TS6500 said it took no page format.** When asking a
  printer what it supports, the wallet repeated the name
  `requested-attributes` before every item instead of sending one list, so
  strict printers answered only the first question (the model name) and
  never listed their formats. It's one list now, with a fallback to asking
  for "all"; the test printer is now as strict as a real one; and CAN'T
  PRINT shows what the printer did list.
- **Prints on any driverless printer.** Printers that take neither JPEG nor
  PDF over IPP (a Canon PIXMA TS6500 in testing) now get the page as PWG
  Raster (required by IPP Everywhere) or Apple Raster (required by
  AirPrint), packed by the wallet itself at the printer's own resolution.
  JPEG and PDF are still used when the printer takes them.
- **Fixed: SHARE FILES stayed on "Starting...".** The sharing service wrote
  its status file readable only by itself, so the app's screen never saw
  the page come up. It's readable now (it holds the address, fingerprint
  and time left, nothing secret), and if the service hasn't come up after
  30 seconds the screen says so instead of waiting forever.
- Sharing paper wallets with the default password is now a warning (CHANGE
  PASSWORD?, with BACK picked) instead of a refusal: SHARE ANYWAY is your
  call.
- **Fixed: PRINT said no paper wallets had been made, and SHARE FILES
  couldn't start.** The app starts its root helpers (cz-backup, cz-share,
  cz-update) with sudo, but sudo keeps the app's sandbox, a read-only view
  of the disk, so every helper that writes failed: paper wallets never moved
  to the paper folder, SHARE FILES couldn't write its settings, card backups
  and history exports never reached the card's PC-readable side, and SETUP ›
  UPDATE couldn't have installed. Those helpers now re-run themselves as a
  one-off systemd job outside the sandbox (the app's own sandbox is
  unchanged). PRINT and SHARE FILES retry the paper move first, and a
  failed move or copy is shown instead of a "saved" message.
- **Release-candidate checks**: the full test suite (455 tests) and the
  memory-leak run (random keys on every screen, signing, QR, SHARE FILES,
  printing, Electrum) are clean. Fixed in the review: tapping Fn on its own
  and then A could turn the next A into mute while typing; Fn now only
  works as M5Stack's keyboard sends it (Fn+A/S/D held together).
- Website and instruction booklet updated: no clock, Fn+A/S/D volume keys
  on the controls page, fresh screenshots.
- After signing in Vault mode the screen is now **SAVED TO OUTBOX** and says
  plainly that the payment sends itself when you go Online. A small payment
  shows one steady QR instead of flipping through parts (bigger ones still
  animate). OK closes it; the payment stays in the outbox either way.
- Animated QR codes play slower (2 parts a second), and the arrow keys
  pause them and step one part at a time; PART n/N shows PAUSED.
- **Faster updates**: running `deploy/install.sh` again skips system
  packages that are already installed, Python packages when
  `requirements.lock` hasn't changed, and the interface setup, so an update
  mostly just copies the new code. `--full` redoes everything.
- **Fixed: the screen froze after an install or update** (M5Stack's menu
  stopped responding). The installer ran raspi-config to switch on SPI and
  I2C for add-ons, live, on the buses the screen and keyboard already use.
  It now does that only when building the wallet image; a running device is
  left as it is.
- **Fixed: the first 0.8.24 wallet images couldn't boot** (stuck on M5Stack's
  logo). The build's shrink step ran before the partition was ready, failed,
  and a cleanup helper had switched off stop-on-error, so the build carried
  on and cut the partition shorter than its filesystem. The build now waits
  for the partitions, stops on any error, and refuses to finish unless the
  shrunk filesystem checks clean, fits its partition and mounts.
- **Fixed: the wallet image stopped at a text screen** after Linux started.
  The radios-off step called NetworkManager, which can block forever early in
  boot, and the wallet waited behind it (a oneshot has no timeout). Now the
  kernel's rfkill cuts the radios first, NetworkManager gets 10 seconds, and
  the step 30. The signer also waits for the panel and keyboard instead of
  crashing when it starts before them, and the wallet's services never stop
  being restarted.
- **Fixed: the wallet image still didn't reach the title screen**: the
  signer couldn't find the keyboard. M5Stack's own OS gives it a fixed name
  that the image lacks, and the fallback search asked for devices it could
  also write to, while the signer is (on purpose) only allowed to read the
  keyboard. The search is now read-only, our own udev rule gives the keyboard
  that fixed name, and the signer waits for the keyboard itself, not just any
  input device. The new boot log found it.
- **Wallet image polish** from the first boot that reached the title:
  the keyboard lights no longer keep walking Aa → Fn → Sym (the image now
  sets the light chip's READY register, which M5Stack's launcher normally
  does); the Linux console's blinking cursor no longer shows over the
  screen; sounds play on the speaker instead of HDMI; and the code is
  compiled once at install and update, so screens open without a delay.
- The fanfare plays in full on the wallet image: the codec and speaker
  amp wake up with each sound and swallowed all but the last note, so it
  now starts after a longer silence. With no sound server to set the volume
  there, the sounds are made at about a quarter level (CZ_SOUND_LEVEL).
- Typing "fi" no longer leaves a gap before the cursor (the text was drawn
  with ligatures on the device, so "fi" became one narrower glyph).
- **Power switch**: M5Stack's own driver (powerfail-suo, in their November
  OS) makes the card read-only half a second after the switch moves, then
  the power is cut: nothing is left half-written. The wallet's own
  shutdown screen and watcher are gone; the screen simply goes dark.
- **Volume keys**: Fn+D louder, Fn+S quieter, Fn+A sound off/on, with a
  volume bar in the middle of the screen; saved. The menu boop is now
  pitched for the Cardputer's little speaker (it played a note too low
  for it to make, so it was silent).
- **Battery reading fixed**: the level can't show full while the voltage
  says the battery is nearly flat (an uncalibrated fuel gauge claimed 100%
  on a battery so low the camera reset the device), and the plug symbol
  shows when the cable is in and the battery is full (the gauge says
  "Full", not "Charging", then). The boot log lists the gauge's readings.
- **Battery level from the real fuel gauge**: Linux drives the Cardputer
  Zero's BQ27220 as a "bq27210", reading the wrong registers, so its
  percentage was nonsense. The root power service now reads the BQ27220's
  own state of charge, voltage and current every 2 s for the wallet.
- Test cards (insert-coin-debug.txt) log every key pressed in menus and
  save the boot log every minute for 30 minutes.
- **Fn+A (mute) no longer crashes the wallet**: python-evdev names that key
  code with a tuple of aliases ("KEY_MIN_INTERESTING", "KEY_MUTE"), which
  went to the app link as-is and crashed the signer. Names are now always
  one string, preferring the one the wallet knows.
- The keyboard reader is whole again (a test build broke it and the
  screen stayed blank); a test now checks it.
- **Screen sleep turns the light off for real**: brightness 0 disables the
  backlight PWM, and the M5IOE1 then hands the pin (line 9) back to its
  GPIO setting, which was never set low, so the screen stayed lit. The
  signer raises a flag and the root power service sets line 9 low
  (deploy/cz-light); brightness back up gives the pin to the PWM again.
- **Screen sleep works**: the signer's sandbox made all of /sys
  read-only, so turning the backlight off silently failed and the screen
  never went dark. The backlight's brightness file is now writable for it.
- **Built on M5Stack's 2026-11-19 stable CardputerZero OS** (was the
  2026-09-29 image). Its keyboard driver has the Fn layer: Fn+A mute,
  Fn+S volume down, Fn+D volume up. The old one had no Fn layer at all,
  so Fn never reached the wallet; the build now stops if a base image's
  keyboard lacks it.
- M5Stack's boot splash (`fb_load`, new in their November OS) is switched
  off in the wallet image: it held the screen and the wallet drew behind
  the logo.
  The signer then switches the panel on itself (unblank and mode set):
  on the new OS the screen otherwise stayed black.
- **No clock on screen**: showing the right time needs the time zone, and
  finding that out automatically means telling a server where you are.
  The sync line and HISTORY say how long ago instead (SYNCED 5 MIN AGO,
  3D AGO); a transaction's details add its exact time, marked "shown in
  UTC". The CLOCK setting is gone.
- Keys the wallet doesn't use are named in the journal on test cards
  (never letters or digits), to see what a keyboard sends.
- **The Konami code moved to the title screen**, with its own secret
  jingle: UP UP DOWN DOWN LEFT RIGHT LEFT RIGHT B A, then OK. It's no
  longer on the PIN screen, so no PIN text is reserved for it.
- Menu boops play on the wallet image: the speaker amp woke too slowly
  for a 35 ms sound. Sound now goes through one stream kept open while
  sounds are in use (closed after 90 s of quiet), and the title screen
  wakes it so the fanfare starts at once.
- Wi-Fi networks show up in Online mode on the wallet image: going Online
  now also turns on NetworkManager's own Wi-Fi switch (off on M5Stack's
  base image until its setup wizard runs), and the scan waits for fresh
  results instead of reading an empty list right after the radio wakes.
- After setting the PIN on a new or restored wallet, the 12/24 WORDS menu
  no longer flashes up before READY!: the app shows ONE MOMENT... while it
  opens the wallet.
- Entering recovery words waits 10 minutes before the prompt cancels itself
  (other signer prompts still cancel after 2 minutes left alone).
- The battery shows the charging bolt only while it's really charging: the
  fuel gauge also says "Full" on battery, which showed the bolt unplugged.
- **Opt-in boot log** for the wallet image, which has no logins: an empty
  `insert-coin-debug.txt` on the card's boot partition makes it write its
  startup log there (`insert-coin-bootlog.txt`) 1, 3 and 10 minutes after
  power-on. Without that file it does nothing.
- **Wallet image locked down and smaller.** The Savings image now has SSH
  switched off (including the boot-partition switch), every account's
  password locked and cloud-init disabled, so nothing can log in over the
  network or be added from files on the card. Browsers (Firefox, Chromium),
  VLC, the RealVNC and wayvnc remote-desktop servers, Thonny and the Imager
  are removed: about 1.1 GB less, and less code to attack. After installing,
  the build shrinks the image (600 MB kept free) to 6.4 GiB, so it fits an
  8 GB card.
- **Signed updates are live.** The project's release key (Ed25519, key ID
  `d1b3b27e99714b0a`) is in `deploy/release_keys.txt`; every install and the
  wallet image trust it, and SETUP › UPDATE accepts only releases it signed.
- Screens where you choose a PIN (new, change, wipe, duress, bypass) now say
  **4-16 letters, numbers or symbols**: PINs were never digits only, and a
  longer mixed one is far harder to guess from a copied card.
- Removed a widely copied example address (bc1qxy2kgd...) from an unused
  preview drawing: it belongs to someone and holds coins people sent by
  mistake. A test now fails if any real mainnet address appears in the app.
- There's a secret on the UNLOCK screen. (Reviewers: `ui/egg.py`. It's
  checked before the PIN, spends no try, opens nothing, and its key
  sequence is refused as any kind of PIN.)
- The merge confirm screen no longer offers TAB: SHOW FULL ADDRESS, since a
  merge sends nothing to an outside address.

## 0.8.23: savings and spending editions

Insert Coin now comes in two clearly labelled editions, so nobody puts
savings on the wrong one.

- **Savings edition**: the wallet image (now named
  `Insert-Coin-Savings-<version>-cardputerzero.img.xz`) or
  `deploy/install.sh --dedicated`. The device runs nothing else. The title
  screen says SAVINGS WALLET in green.
- **Spending edition**: app mode, `deploy/install.sh --app`. The launcher
  icon is *Insert Coin Spending*, the title screen says SPENDING WALLET in
  orange, the welcome screen says small amounts only, and an orange notice
  explains why before a seed is created or restored. The installer prints the
  same warning.
- README, website, SECURITY.md and the image release notes explain the
  difference side by side. The M5Stack Store version was dropped: the Store
  doesn't allow apps that need root, and the wallet's isolation needs it.

## 0.8.22: merge coins, app mode, wallet image

**Merge coins.** COINS › M merges the coins you picked with OK (or every coin
when none are picked) into one coin at a fresh address of the same wallet.
The fee list starts with the cheapest, the summary mentions the privacy cost
(the coins are linked afterwards), and the signer's screen shows MERGE n
COINS INTO 1 / YOU KEEP. Coin rows now show their address.

**App mode.** `deploy/install.sh --app` (the default when M5Stack's launcher
is installed) puts an Insert Coin icon on the CardputerZero home screen.
Each session starts in Vault mode; SETUP › EXIT TO MENU (also on the welcome
screen, and HOME on the lock screen) locks, stops every wallet service and
puts Wi-Fi and the backlight back. The desktop's PipeWire is paused for the
session so the wallet has the speaker. See SECURITY.md › App mode for what
it gives up compared with a dedicated install.

**Dedicated mode** masks M5Stack's launcher and desktop audio properly
instead of fighting them.

**Wallet image.** `tools/build_image.sh` and the *Build wallet image*
workflow turn M5Stack's CardputerZero OS into a burnable Insert Coin image
(dedicated mode), published as a draft release with its SHA-256.

**Checks.** 416 tests; fuzzer 5,000 rounds plus new targets (server strings,
the keymap file, power readings), which found and fixed non-UTF-8 crashes in
two file readers; monkey tester 16 x 2,500 keys; leak checker clean.

## 0.8.21: first night on a real Cardputer Zero

Tested on M5Stack's Debian 13 image. Everything below came from using it.

**Fixes found on the device.** The panel stayed black: Pillow 12 removed the
RGB565 packer (own conversion now) and M5's launcher leaves the backlight at
0 (turned up at start). Sound plays through PipeWire, with a short lead-in so
the speaker wakes in time. Wi-Fi joins through explicit NetworkManager
profiles (its `wifi connect` fails on this image). The keyboard driver does
the sym layer itself; those codes are read now. The camera picture is turned
the right way up. Plain messages instead of tracebacks for Ctrl+C, a busy
keyboard and a missing Tor.

**New.**
- Every start is in Vault mode until you choose Online.
- SETUP › NETWORK shows the Wi-Fi network you're on.
- The battery shows a lightning bolt while charging.
- SCREEN SLEEP (DISPLAY & SOUND): screen off after 2 minutes idle, or 5, 10,
  15, custom, never. The waking key does nothing else.
- FEE FROM AMOUNT?: when the amount fits but amount + fee doesn't, take the
  fee out of the amount instead of failing.
- Your own node: the Wi-Fi icon is green on a server you set, blue on the
  public default; home servers (umbrel.local, 192.168.x.x) are reached
  directly instead of through Tor; SERVER scans your node's QR (TAB).
- Menus: only UP/DOWN move the cursor; WALLETS marks the open one IN USE.

## 0.8.20: wipe PIN, login countdown, spending policy

**Keyboard matched to a production Cardputer Zero.** The arrows are printed
on **F**▲ Z◀ X▼ C▶, not D, so UP is now F (and fn+F in text fields). The
sym layer now follows the real keycaps: Q~ W` E_ R- T+ Y= U[ I] O{ P}
A; S: D' G" H< J> K\ L| V, B. N/ M?. The booklet's controls page shows the
real layout, with the HOME button left of the screen and TAB on the right.

All in SETUP › SECURITY, all set on the signer's gold screen with your PIN.

**WIPE PIN.** A second PIN that, entered at unlock, erases everything (the
seed, settings, the spending policy, paper wallets, history exports) and the
device starts like new: title screen, then welcome. Nothing on screen says a
wipe happened. The vault file looks the same with or without one.

**LOGIN COUNTDOWN.** After a correct PIN the wallet waits before it opens:
5, 15, 30 or 60 minutes, CUSTOM (1 to 1440), or OFF. The signer enforces it;
no key skips it; HOME gives up. Any change needs your PIN.

**SPENDING POLICY.** Rules the signer checks before every payment, in Vault
and Online mode, each optional:
- PER PAYMENT and PER DAY limits (fee bumps aren't counted twice)
- COOLDOWN between payments (5 choices or custom; fee bumps exempt)
- ALLOWED ADDRESSES: add by QR or typing, turn the allow-list on or off
- PHONE 2FA: a 6-digit code from an authenticator app, for every payment or
  only above an amount you choose (needs the clock set: go Online once)
- MAX FEE: your own fee ceiling (default 1,000 sat/vB)
- BYPASS PIN: locks the policy. Changing it then needs the bypass PIN and
  your PIN, and seed words, SeedQR, split backups and child seeds can't be
  shown until it's removed, so a thief who learns your PIN still can't get
  around the rules. Wrong bypass PINs count as wrong PINs.

The online daily cap is still there, renamed ONLINE CAP.

Also in this release, from a full bug, leak and attack round (see
docs/AUDIT.md, 0.8.20 addendum): WIPE DEVICE and ten wrong PINs now clear
the app's data too; PSBTs over 500 inputs or outputs are refused; fee bumps
show REPLACE TX in Vault mode too; a crash on the welcome screen after a wipe
in the simulator is fixed; new `tools/leakcheck.py` and attack tests.

## 0.8.19: print paper wallets on your Wi-Fi printer

TOOLS › PAPER WALLETS is now a menu: **MAKE NEW** (as before) and **PRINT**,
which sends a paper wallet straight to a printer on your home network, no
computer in between. Most printers from the last decade work (IPP
Everywhere / AirPrint, no driver needed).

1. Pick the paper wallet (by its address).
2. Pick a printer found on your network, or TYPE ADDRESS (its IP).
3. The first time, compare the printer's fingerprint and TRUST it.
4. A warning: this sends a private key to that printer. PRINT or CANCEL.

Safety rules:
- Online mode only, and **local network only**: printers are reached by
  local IP address, never by name, so no job can go to the internet or a
  cloud print service. The device's firewall enforces the same.
- **Encrypted printing only (IPPS).** Printers that only take unencrypted
  jobs are listed as NO TLS and refused.
- The printer's certificate is **pinned** when you trust it. If it changes,
  nothing is sent and you're told.
- Printing runs in its own locked-down service (`czprint`) that can read the
  paper folder; the app never sees the key.

Pages print as a 300 dpi JPEG (or the PDF, for printers that only take PDF).
`tools/fake_printer.py` is a pretend printer for trying it in the simulator.

## 0.8.18: SETUP in groups

SETUP was one list of 28 items; it's now six groups plus three direct items:

- **SECURITY**: CHANGE PIN, AUTO LOCK, SPEND CAP, DURESS PIN, HARDWARE, LOCK NOW
- **BACKUP**: SHOW SEED WORDS, SEEDQR BACKUP, SPLIT BACKUP, CARD BACKUP
- **NETWORK**: WI-FI, SERVER, TOR, EXPLORER
- **FILES**: SHARE FILES, EXPORT HISTORY, EXPORT LABELS, EXPORT WATCH-ONLY
- **TOOLS**: PAPER WALLETS, CHILD SEEDS, WALLETS
- **DISPLAY & SOUND**: APPEARANCE, SOUND, QR FORMAT
- **UPDATE**, **ABOUT**, and **WIPE DEVICE** last, below the fold.

Finishing something in a group (a PIN prompt, a new server) brings you back
to that group with the cursor where it was. The layout lives in
`SETUP_GROUPS` in `ui/flow.py`, so moving an item is a one-line change.

## 0.8.17: AUTO LOCK, and sharing keeps the wallet awake

- **SETUP › AUTO LOCK**: 2, 5, 10 or 15 minutes, CUSTOM (any number of
  minutes from 1 to 1440) or OFF. It's how long with no key pressed before
  the wallet locks and the signer forgets the seed. The signer keeps and
  enforces the setting: a shorter time applies straight away, a longer one
  (or OFF) asks for your PIN on the signer's screen. OFF means it stays
  unlocked until LOCK NOW or a restart.
- **Every key counts**: the signer now treats any key press as "in use",
  not only keys on its own screens, so you're no longer asked for the PIN
  after two minutes of busy menu use. A seed that already timed out is never
  brought back by a key press.
- **SHARE FILES keeps the wallet awake**: while the sharing screen is up,
  AUTO LOCK waits, so only the time limit you picked ends the share. The
  idle count restarts when sharing stops.

## 0.8.16: one SOUND switch

SETUP › SOUND is now a single ON/OFF switch (LEFT/RIGHT or OK). OFF silences
everything: the title screen's fanfare and the menu boop. It's saved, so it
stays the way you left it after a restart. Turning it back on plays one boop.
The title screen always plays FANFARE; the other coin sounds and the separate
MENU SOUND setting are gone.

## 0.8.15: security review fixes

A full internal review (`docs/AUDIT.md`), with a regression test for each
fix in `tests/test_audit.py`:

- The signer now checks every SegWit v0 input against its full previous
  transaction, closing the SegWit fee attack.
- Signing needs the exact PSBT you confirmed, not only the same transaction.
- Moving the clock can't refill the online spend cap.
- Paper wallets can't be shared behind the default SHARE password.
- Change sent to a far-away address gets a warning; odd signature types
  are refused up front.
- The Electrum client caps reply size, so a hostile server can't exhaust
  the relay's memory.

- Paper wallets no longer go on the card, where any program could read
  them. They're kept in a folder only SHARE FILES can read: download them
  there (PAPER WALLETS: INCLUDE, with your own password). Any left on the
  card by an older version are moved off it.

## 0.8.14: menu sound back on by default

The menu boop is **on by default** again, to match the title screen's sound.
SETUP › MENU SOUND still turns it off, and SETUP › SOUND OFF silences
everything.

## 0.8.13: the FANFARE title sound

Pressing OK on the title screen now plays **FANFARE**, a chiptune treasure
fanfare: "da-da-da-DAAA" on two square-wave voices with a triangle bass and
noise hats, like an old console's sound chip, the last note holding with a
wobble. An original tune made in `ui/sound.py`, nothing sampled. It's the new
default; ARCADE, CHUTE, 8-BIT, KA-CHUNK, CREDIT and ARPEGGIO are all still in
SETUP › SOUND (your saved choice is kept, so pick FANFARE there if you've
already set one).

The title screen now makes its sound in the background while it's showing, so
OK plays it straight away on the device too.

## 0.8.12: ARCADE coin-up, menu sound off by default

New default title sound, **ARCADE**: the punch of the coin and a low thump,
then a quick run up a C major chord (C, E, G) landing on a ringing high C with
an E under it. Sweet FM bells with every overtone in tune, muffled as if heard
from inside the cabinet, with a bit of cabinet echo, in the spirit of 90s
fighting-game coin-ups. An original sound made in `ui/sound.py`, nothing
sampled. CHUTE, 8-BIT,
KA-CHUNK, CREDIT and ARPEGGIO are all still in SETUP › SOUND.

The menu boop is now **off by default**; turn it on in SETUP › MENU SOUND.

Already set up? Your saved choice stays as it was: pick ARCADE in SETUP ›
SOUND to hear the new one.

## 0.8.11: menu sounds

Moving through menus now plays one short, low note (35 ms) each time the
cursor moves, and the same note for OK and BACK/HOME. It's a single steady note with a gentle start (no click at the
front), at under half the coin sound's level. Holding a key down repeats at most one every 40 ms.

SETUP › MENU SOUND turns them ON or OFF; SETUP › SOUND OFF silences
everything. The signer's own screens (PIN, seed words) stay silent, typing is
silent, and changing SETUP › SOUND plays only the coin sound you land on.

## 0.8.10: coin sounds

The title screen's sound is now a coin dropping down the chute: it hits the
slot, bounces, rattles down the metal chute and lands in the coin box. SETUP ›
SOUND picks it with LEFT/RIGHT, playing each as you land on it:
**CHUTE** (the default until 0.8.12), **8-BIT** (the chute through an old 4-bit sound chip),
**KA-CHUNK** (the coin mech's latch accepting the coin), **CREDIT** (a two-tone
credit blip), **ARPEGGIO** (the original 0.8.2 Insert Coin chime, sample for sample), or
**OFF**. All synthesized in `ui/sound.py`, nothing sampled or copied from any
game. The first four are evened out to the same loudness; ARPEGGIO keeps its
original level so it sounds exactly as it first shipped.

## 0.8.9: the real Cardputer Zero keyboard

Checked against a photo of the device: the up arrow is printed on **D**
(not F), so menus move with **D Z X C**, and **fn + D Z X C** moves the text
cursor. The symbol layer now matches the keycaps: Q~ W` E+ R- T/ Y\ U{ I}
O[ P] F| G= H: J; K_ L? V< B> N' M" and , gives `.`. The Cardputer Zero has no
ESC key: its **HOME** button (beside the screen) goes home, so on-screen hints
say HOME (Esc still works on a PC). The instruction booklet's Controls page
shows the real layout.

## 0.8.8: share files over Wi-Fi

SETUP › SHARE FILES (`core/share.py`, `ui/share_flow.py`) puts a small web
page on your local network, like M5Launcher's file manager, for downloading
history CSVs and (only if you choose INCLUDE) paper wallets. Scan the QR on
the screen with a phone, or type the address (`https://192.168.x.x:8443`).

- Login **admin / bitcoin** by default; change it under PASSWORD (6+
  characters; empty puts the default back). 5 wrong tries lock the page for
  30 s, doubling each time. Stored as a PBKDF2 hash.
- Download only: no uploads at all. Paper wallets can be deleted from the
  page once saved; nothing else can be changed.
- Starts only from that screen, only in Online mode, and stops when you leave
  it or after the TIME LIMIT (5/10/15/30 min), whichever is first.
- Local network only: public internet addresses are refused by the server
  and, on the device, by the kernel (systemd `IPAddressAllow`); it never
  opens ports on your router.
- HTTPS with the device's own certificate. Browsers warn the first time;
  compare the FINGERPRINT on the wallet's screen.
- On the device it's its own service (`deploy/czshare.service`) and user
  (`czshare`) that can see the two export folders and nothing else; the app
  itself still has no network access and starts/stops it through the root
  helper `cz-share`. In the simulator it runs inside the app; on Windows,
  allow Python through the firewall on private networks when asked.

## 0.8.7: paper wallets

SETUP › PAPER WALLETS works like COLDCARD's (Advanced/Tools › Paper Wallets):
a brand-new private key that has **nothing to do with your seed**, saved to
the card as

- `<address>.txt`: deposit address, private key (WIF and 32-byte hex), a
  Bitcoin Core `importdescriptors` command (with checksum), and both as QR
  codes drawn with Unicode block characters (needs UTF-8 and a white
  background);
- `<address>.pdf` (PRINTABLE PDF on/off): one letter-size page, deposit QR on
  top, a fold line, the private key QR below, in Insert Coin's pixel font.
  No template tool needed.

Options: ADDRESS TYPE (SegWit `bc1q`/`tb1q` or classic `1`/`m`/`n`), USE DICE
(99+ rolls; the key is SHA-256 of the rolls as typed, so another tool can
check it), GENERATE WALLET (kernel randomness plus the secure chip's, if
connected). Make as many as you like, then DONE.

Sir Signer makes the key and writes the files into his own folder; the app
only ever learns the address. `cz-backup paper` then moves them to
`/var/lib/czwallet/paper/`, readable only by root and SHARE FILES (since
0.8.15; earlier versions put them on the card), and deletes the signer's
copies. In the simulator they stay in `simdata/signer/paper/`.
Code: `core/paper.py`, `ui/secure_flows.py` (paper). For small amounts only.

## 0.8.6: track transactions

- **TRACK IT**: HISTORY › a transaction › SHOW TXID now shows a QR of the
  transaction's mempool.space link (scan it with a phone and the page opens),
  with the TXID written out; LEFT/RIGHT or TAB switches to a QR of just the
  TXID. Links follow the network (mainnet, `/testnet4`, `/signet`).
- **Export history**: HISTORY › SAVE ALL TO CARD (or SETUP › EXPORT HISTORY)
  saves every transaction as a CSV spreadsheet: date, status, amount in sats
  and BTC, fee, TXID, label and link (`core/history_export.py`). On the device
  the root helper copies it to `InsertCoin-exports/` on the card's
  PC-readable side (the ten newest per wallet); in the simulator it lands in
  `simdata/app/exports/`. No keys, but it lists every payment, so the wallet
  asks first. Labels can't sneak spreadsheet formulas in.
- **EXPLORER** (SETUP): point links at your own mempool server, e.g. over Tor
  (`http://xxxx.onion`). Empty = mempool.space.

## 0.8.5: box color presets

BOX COLOR is now one setting: flip through nine ready-made colors with
LEFT/RIGHT, or pick CUSTOM and press OK for the RGB sliders. See 0.8.3.

## 0.8.4: settings change in place

On/off and pick-one settings (SETUP: TOR, QR FORMAT, SOUND; APPEARANCE:
BALANCE DIGITS; WELCOME: NETWORK) now change with LEFT/RIGHT (or OK) and the
cursor stays on them. The selected one shows `< VALUE >`. Coming back to SETUP
from editing the server, the spend cap or the duress PIN also returns to that
item instead of the top, and menus refresh their values when you come back.

## 0.8.3: appearance

SETUP › APPEARANCE (`ui/appearance.py`):

- **Balance digits**: ALL BIG (`0.02150000`, the default) or SMALL SATS
  (the last three digits small and dim, as before).
- **Box color**: LEFT/RIGHT flips through ready-made colors, applied as you
  go: CLASSIC, EMERALD, GRAPE, RUBY, SUNSET, TEAL, ROSE, SLATE, MIDNIGHT, then
  CUSTOM. OK on CUSTOM opens red, green and blue sliders that recolor the
  boxes as you slide (UP/DOWN picks a color, LEFT/RIGHT moves it by 8,
  PAGE UP/DOWN by 32; OK keeps it, DEL or ESC puts it back). Your custom mix
  is remembered while you try the presets. Colors too bright for white text
  are toned down automatically. (0.8.5)
  Sir Signer's screens (PIN, words, confirm) always keep the classic blue,
  on the device and in the simulator, so his screens stay recognisable.

Also: the COINS list says PENDING, like HISTORY, instead of PEND.

## 0.8.2: Insert Coin

The project has a name. On screen: the animated title screen at boot
(`ui/title.py`), an original synthesized coin-up chime when you press OK
(`ui/sound.py`, played with `aplay` on the device's 1 W speaker, or through
the PC speakers in the simulator), and a SOUND switch in SETUP. The name is
also on the ABOUT screen, the simulator window and the service descriptions.

Unchanged on purpose: the internal names (`czwallet` folders, users,
services, update files and the labels mixed into backup and storage keys).
Renaming those would break existing installs, backups and saved data for no
visible gain.

## 0.8.1: bug hunt

Three new test tools, which now run alongside the unit tests:

- `tools/fuzz.py` throws damaged and hostile data at every parser that reads
  outside input (QR codes, UR and BBQr animations, descriptors, card replies).
- `tools/monkey.py` drives the whole app with random key presses (30 runs x
  2,500 keys reached 104 screens).
- `tools/crawl.py` opens every menu item a few levels deep.

They found, and 0.8.1 fixes:

- Six kinds of junk QR code that crashed the app instead of showing an error:
  a broken PSBT in base64 or hex, a BBQr frame with a negative number, a
  Lightning invoice inside an animated code, UR parts claiming absurd sizes
  (one made the app try to allocate gigabytes), and deeply nested CBOR.
- A garbled tap-card reply gave a confusing error.
- Amounts typed in BTC used floating-point maths; now exact, and more than
  8 decimals is refused.
- A menu whose list shrank while open could crash on OK.
- A PSBT missing its previous outputs gave a technical error; now a plain refusal.
- Wrong addresses now say what's wrong: another coin (Ethereum, Litecoin,
  Bitcoin Cash, Dogecoin, Tron, Cardano, Dash, Lightning), the other Bitcoin
  network (mainnet vs signet/testnet), or a typo (bad checksum). Legacy
  Bitcoin Cash and Bitcoin SV addresses look exactly like old Bitcoin `1...`
  ones and can't be told apart by any wallet.
- Crash net: any remaining bug in a screen now logs to `crash.log`, shows
  "OOPS" and returns home instead of quitting (repeated crashes still restart).

Also on Windows: the simulator now starts (it imported a Unix-only feature),
saves the seed file as binary, and runs in UTF-8 mode.

---

## Before 0.8: how it was built

The wallet was built in phases before the first numbered release. Kept here for reviewers who want to know why things are the way they are.

### Features (phase 1)

- Create (12/24 words, optional dice) or restore, with a backup check
- Optional BIP39 passphrase, asked every unlock or stored encrypted
- PIN with hearts for tries; wipes after 10 wrong tries
- BIP84 native SegWit, mainnet / testnet4 / signet / regtest
- Receive with QR, fresh-address on demand, gap-limit scanning
- Send with fee presets from the server or custom sat/vB, send-max,
  coin control (COINS screen), RBF enabled
- History with confirmations, coin list, Electrum server and Tor settings
- Show seed words (PIN), change PIN, lock, wipe

### Features (phase 2: camera and QR)

- **Q** on the home screen scans anything: an address or `bitcoin:` payment
  request starts a send (amount filled in), a PSBT goes to signing, a signed
  transaction can be broadcast
- **TAB** on the SEND TO screen scans an address instead of typing it
- Animated QR in and out using **BBQr**, read in any order, with a part counter
- **Air-gapped signing with Sparrow:** SETUP > EXPORT WATCH-ONLY shows the
  descriptor (Z/C switches to xpub). Sparrow builds the transaction and shows
  it as BBQr, you scan it with Q, check it on the confirm screen, sign, and
  Sparrow scans the signed PSBT back off the screen
- Sending in Vault mode now also shows the signed transaction as a QR, so any
  online wallet can broadcast it

In Sparrow, turn on BBQr for animated QRs (it uses UR by default). UR codes
aren't supported yet; the scanner says so if it sees one.

### Features (phase 3: fee bumps, labels, simulator)

- **Bump fee / cancel (RBF):** HISTORY > pick an unconfirmed payment.
  BUMP FEE keeps the payment and raises the fee (adding a coin if needed);
  CANCEL TX replaces it with one that pays everything back to you. Works in
  Vault mode too: the outbox copy is swapped for the new one. The signer
  credits a replacement against the online spend cap, since only one of the
  two can ever confirm.
- **Labels (BIP329 style):** L on the receive screen labels an address;
  LABEL on a transaction labels it; a `label=` in a scanned payment request
  is saved for you. History shows labels, and they follow a fee bump.
  (`WalletService.export_labels()` gives BIP329 JSON Lines; a way to get
  them off the device comes later.)
- **Desktop simulator** (`sim.py`): see below.

### Features (phase 4: UR, duress, backups)

- **UR codes** (Sparrow's default animated QR) read and written, including
  the fountain-coded parts, so frames the camera misses are recovered from
  later ones. Checked against the spec's test vectors. SETUP > QR FORMAT
  picks UR (default) or BBQr for signed PSBTs; scanning accepts both.
- **Label export:** SETUP > EXPORT LABELS shows BIP329 labels as an
  animated QR.
- **Duress PIN** (SETUP > DURESS PIN): a second PIN that opens a decoy
  wallet, optionally also erasing the real seed. The vault file always has
  two identical-looking slots, so nobody can tell from the file whether a
  duress PIN exists; one Argon2 run checks both. Inside the decoy, the
  settings show no duress PIN and setting one changes nothing real. Put a
  small amount in the decoy so it looks used.
- **SeedQR backup** (SETUP > SEEDQR BACKUP): the seed as a SeedSigner
  Standard SeedQR with guide lines to copy onto a SeedQR card, and
  RESTORE > SCAN SEEDQR to restore from one.
- **Encrypted history:** the wallet's history file is encrypted with a key
  only available after unlocking, so a copied SD card shows no balances,
  addresses or labels, and not how many wallets the device holds.

### Features (phase 5: multisig)

- **k-of-n multisig** (`wsh(sortedmulti(...))`, BIP48 keys): the format
  Sparrow, Coldcard, SeedSigner, Keystone and Nunchuk share.
- **W** on the home screen (or SETUP > WALLETS) switches between the
  single-sig wallet and any multisig wallets; the home screen shows which.
- **NEW MULTISIG**: pick 2-of-3, 2-of-2 or 3-of-5, scan each cosigner's
  key QR, check the fingerprints, name it. The device then shows the
  descriptor to load into Sparrow and every cosigner. **Back it up.**
- **IMPORT DESCRIPTOR**: scan one exported from Sparrow (apostrophes,
  `/0/*` and checksums are all accepted).
- **MY COSIGNER KEY**: this device's `[fingerprint/48'/c'/0'/2']xpub` as a QR.
- **Spending**: build and sign on the device; it shows the half-signed PSBT
  ("Signed 1 of 2") as an animated QR for a cosigner, and Q scans their
  signature back. With enough signatures it broadcasts (Online) or goes to
  the outbox (Vault). The pending PSBT survives a restart.
- PSBTs made elsewhere (Sparrow as coordinator) are signed the usual way:
  Q, check, sign, show QR.

How the signer stays safe with multisig:
- Registered wallets live in a file encrypted with a key derived from the
  seed, so the decoy (duress) seed sees only its own and the file shows
  nothing.
- Every multisig input is checked by re-deriving the whole registered
  policy; an unregistered wallet's PSBT is refused.
- "Change" only counts as change inside the same wallet as the inputs.
  Moving single-sig coins into a multisig is a payment, so the online spend
  cap applies.

### Features (phase 6: hardware add-ons)

SETUP > HARDWARE shows what's plugged in, and the status bar shows an icon
for each detected add-on:

| Icon | Meaning |
|---|---|
| shield, gold | secure chip in use: the seed needs it to unlock |
| shield, grey | chip detected, not in use yet |
| shield, red | the seed needs the chip, but it's missing |
| fingerprint, cyan | fingerprint quick unlock is on |
| fingerprint, grey | sensor detected, quick unlock off |

**Secure chip: M5Stack Unit ID (ATECC608B Trust&GO).** USE IT binds the
vault to the chip: the key becomes Argon2(PIN) mixed with the chip's ECDH on
a point derived from that PIN. A copied SD card is useless without this
exact chip, and every PIN guess has to go through it (about 20 a second).
Use an 8+ character PIN with it. If the chip dies, restore from your seed
words. Binding clears the duress PIN (set it again after).

**Blank ATECC608 chips** are detected and shown. Their mode, where the chip
itself enforces a hard limit on PIN tries, needs a one-time setup that
permanently locks the chip's configuration, so it's being finished and
tested on a real chip before it's switched on.

**Fingerprint: M5Stack Unit Fingerprint2.** ADD A FINGER (press and lift 3
times), then QUICK UNLOCK for 1, 4 or 8 hours. After a PIN unlock, L locks
just the screen and a finger reopens it; the signer keeps the seed for that
window. After the window, a reboot, or SETUP > LOCK NOW, the PIN is needed
again. The sensor only reports "match", so a finger is a convenience, never
a key.

Wiring: the fingerprint unit goes in the Grove port (UART mode, set at
boot). I2C units (secure chip, NFC) go on the EXT header's I2C pins
(8 = SDA, 10 = SCL) with a Grove-to-jumper cable, or are soldered inside.
`sudo python3 tools/hwtest.py` checks both read-only and prints what it
finds. Simulator: `python3 sim.py --with-chip --with-finger` (hold F2 as
your finger).

### Features (phase 7: inheritance wallets)

An inheritance wallet has two keys: the **owner** can spend any time; the
**heir** can spend a coin only once it has sat unmoved for a set time.

```
wsh(or_d(pk(OWNER/<0;1>/*),and_v(v:pkh(HEIR/<0;1>/*),older(N))))
```

The same template Liana uses, so the heir can also use Liana. The device
can play either role.

- **W > NEW INHERITANCE**: pick I'M THE OWNER or I'M THE HEIR, scan the
  other person's key QR (MY COSIGNER KEY on their device, or an xpub with
  its origin), pick the delay (3 months to 15 months; on test networks also
  10 blocks and 1 day), check the fingerprints, name it. Then give the heir
  a copy of the descriptor (SHOW DESCRIPTOR). **Both of you need it.**
- **The timer runs per coin**, from the block it confirmed in. The home
  screen shows it: as owner, a gold "REFRESH SOON" a month before the heir
  could spend and a red warning once they can; as heir, when the next coin
  unlocks and how much already has.
- **REFRESH TIMER** (owner, from the wallet's menu under W) moves every coin
  back into the same wallet, which restarts the timer. The signer sees it as
  a payment of 0 to someone else, so the online spend cap doesn't block it.
- **The heir's send** only uses unlocked coins and sets each input's
  sequence to the delay, which the script checks (BIP68/112). Offline, it
  uses the last known block height; it asks you to go Online once if it
  has none.
- The longest delay is 65,535 blocks (about 15 months), a limit of
  Bitcoin's relative timelocks.

Every spend in the tests (single-sig, multisig, owner, heir, refresh) is
run through a small Bitcoin script interpreter (`tests/script_vm.py`) that
checks the signatures and the timelock against the actual transaction, and
an heir spend with a sequence one block too short is shown to fail.

### Features (phase 8: split backups)

- **SETUP > SPLIT BACKUP** (PIN): your seed as 2-of-3, 3-of-5 or 2-of-2
  SLIP39 shares (Trezor's Shamir backup format, using their MIT-licensed
  reference library). Any K papers rebuild the wallet; fewer reveal
  nothing. The device shows each share (20 words for a 12-word seed, 33 for
  24), then checks two random words from every paper.
- **RESTORE > SPLIT SHARES**: type shares one at a time; the device reads
  how many are needed from the first, refuses a repeated paper or one from
  a different split, and rebuilds your original words.
- What's split is the entropy behind your BIP39 words, so the shares give
  back exactly those words. A SLIP39 wallet such as a Trezor would open a
  *different* wallet from them; to use the shares elsewhere, recover with
  Trezor's `shamir recover` tool and turn the result back into BIP39 words.
- Tested against all 45 official SLIP39 test vectors, and every K-subset of
  shares is checked to rebuild the seed.

Word entry, everywhere seeds or shares are typed: type 4 letters and press
SPACE (or OK/TAB). A word typed in full is taken at once unless a longer
word starts with it ("act" waits, since "action" exists). The last word
always waits for OK.

### Phase 9: hardening

**Networking moved out of the app.** A third service, `cznet`
(`core/netd.py`), is now the only thing that talks to the internet: Tor,
TLS and the Electrum connection. It has no keys, no screen, no keyboard and
can't read the wallet's files. The app itself has no IP networking at all
and reaches the Electrum server only through cznet, which relays just the
seven Electrum calls the wallet uses, with checked parameters, and only for
the app's user. A bug in the network-facing code now lands somewhere with
nothing to steal.

**Reproducible, signed releases and offline updates.**

```
python3 tools/release.py keygen     # once, on your PC: Ed25519 key, passphrase-protected
python3 tools/release.py build      # dist/czwallet-X.Y.Z.tar.gz, same SHA-256 every time
python3 tools/release.py sign       # dist/czwallet-X.Y.Z.tar.gz.sig
```

Put your public key in `/etc/czwallet/release_keys.txt` on the device.
To update, copy the `.tar.gz` and `.sig` into a `czwallet-update` folder on
the microSD boot partition (or a USB stick) and open SETUP > UPDATE. It
shows the version, the signing key and the SHA-256 (anyone can rebuild the
release from source and compare). A root helper re-checks everything itself,
unpacks only plain files, and switches `/opt/czwallet` to the new release;
the previous one stays for rollback. Older versions and releases that need
new Python packages are refused.

**[SECURITY.md](SECURITY.md)**: the threat model for reviewers: what each
process holds, what breaking each one gives an attacker, and the known gaps.
At the time the biggest gap was that the app read the PIN and drew the
confirm screen. Phase 10 closed it.

### Phase 10: the trusted path

**The signer now owns the screen and keyboard.** The app draws its menus
as before, but sends each frame to the signer, which puts it on the panel,
and gets your key presses from the signer. Whenever the signer needs you,
it takes over: the app's frames stop being shown and your keys stop
reaching it. That covers:

- **PIN entry**: unlocking, and every setting that needs the PIN (spend
  cap, change PIN, duress PIN, secure chip, quick unlock, wipe);
- **seeds**: new wallets (words made, shown and checked there, dice rolls
  too), restoring from words or split shares, the passphrase, showing your
  words, SeedQR and split backups;
- **confirming**: every signature (sends, fee bumps, cancels, inheritance
  refreshes, PSBTs from other wallets, multisig) and registering a multisig
  or inheritance wallet;
- **checking a receive address**: R then **V** shows the address the
  signer derived from your keys; if the app showed a different one, you
  get a red MISMATCH warning.

How to tell it's the signer:

- **The gold shield in the top-left corner.** The signer draws that corner
  on every frame, last, over whatever the app drew: gold while it has the
  screen, blank otherwise.
- **Your security words** on every PIN screen: two words made for this
  device and kept in the signer's folder, which the app can't read. You see
  them when you set your PIN. A PIN screen without them isn't the signer's:
  don't type your PIN there.

What this changes: the app has no way to ask for or receive your PIN, seed
words or passphrase, and can't fake the screen you say YES on. The signer's
whole request list is in `core/trusted.py`. The one seed that still passes
through the app is one scanned from a SeedQR (the camera belongs to the
app); the signer says so when you use it.

On the device the panel gets its own group (`deploy/60-czwallet-screen.rules`)
and only the signer is in it and in `input`.

### Phase 11: the QR sandbox

Reading a QR code means running camera pixels through zbar (C) and
libcamera (C++). A booby-trapped QR that exploited either would run code
in whatever process did the decoding, which used to be the app. Now it's
**czscan** (`core/scand.py`), a fourth service with nothing in it worth
having: its own empty network namespace, no wallet, signer or update
files, no screen or keyboard, a syscall filter, and only the camera
devices. The app no longer has the camera at all (it left the `video`
group).

The app asks czscan to start or stop, and gets back two things in fixed
shapes: a 132x99 grayscale preview and the decoded text (UTF-8, 8 KB at
most). Anything else ends the session. The camera is only open while a
scan screen is up. A compromised czscan can make the app "scan" any text,
which a QR code could do anyway; a scanned PSBT still needs your YES on the
signer's screen.

In the simulator and tests the camera runs in-process as before; the
sandbox wire has its own tests (`tests/test_scan.py`).

#### Seed randomness

A new seed hashes together every source the device has (`new_mnemonic` in
`core/seed.py`), each under its own label:

- **Linux's random number generator**, always: 32 bytes from `getrandom`,
  which waits until the kernel's generator is seeded (the Pi's hardware
  RNG and hardware timing noise feed it);
- **camera noise**: czscan hashes four 640x480 brightness (Y) frames (image
  sensors are noisy even in the dark); skipped if there's no camera or the
  frames come out identical;
- **the secure chip's hardware RNG**, only if a chip is connected (a blank,
  unlocked chip returns a fixed pattern, so it's skipped);
- **anything you add yourself** on the NEW WALLET screen, as many as you
  like before picking 12 or 24 words:
  - **ADD DICE ROLLS**: about 2.6 bits a roll;
  - **ADD KEY MASHING**: type at random; the microsecond timing between
    keys is what counts, credited at 2 bits a key (none for a held key
    auto-repeating);
  - **ADD COIN FLIPS**: H or T, 1 bit each;
  - **ADD CARD SHUFFLE**: type a shuffled deck in order (AS 7H TD...),
    up to about 226 bits for all 52 cards.

The NEW WALLET screen (on the signer) lists the device's sources and the
bits you added. Because everything is hashed together, the seed is at least
as strong as the best source: a broken or hostile one can't weaken the
others.

**DICE ONLY** (advanced) is the exception: the seed comes from your rolls
alone (50+ for 12 words, 99+ for 24), so you can check it elsewhere. The
entropy is SHA-256 of the rolls exactly as typed: `printf '%s' 3615... |
sha256sum`, then the first 32 hex characters (12 words) or all 64 (24 words)
in any BIP39 tool that takes entropy. Only as good as your dice and your
honesty: roll, never pick.

### Phase 12: locked dependencies, message signing, child seeds

**Hash-locked packages.** `requirements.lock` pins every Python package
(and their dependencies) to an exact version and the SHA-256 of every file
PyPI has for it. The installer uses `pip --require-hashes`, so a swapped or
tampered package is refused. Wheels only, so nothing runs at install time;
the one source package (embit, pure Python) is built with apt's
setuptools, and evdev now comes from apt. `python3 tools/lock.py`
regenerates the lock when you bump a version in its `PINS`; review the diff.

**Sign a message** (R, then **M**): type or scan a message, pick a format,
and the signer shows the address and the whole message on its own screen
(YES stays disabled until you've scrolled through all of it). You get the
signature as a QR; TAB shows the full signed-message block. Formats:
STANDARD (what Electrum and Sparrow write), BIP137 (Trezor), BIP322 (the
newest; checked against BIP322's own test vectors). Single-sig addresses.

**Child seeds** (SETUP > CHILD SEEDS, BIP85): pick 12 or 24 words and a
child number, enter your PIN, and the signer shows a separate seed for
another wallet, as words or a SeedQR. Your main backup can always
re-create it from the same number; the child reveals nothing about the
main seed. Checked against BIP85's test vectors.

### Phase 13: Taproot and multiple accounts

**W > NEW ACCOUNT** adds another single-sig wallet from the same seed:

- **SAVINGS**: a Taproot account the signer makes **vault-only**. It won't
  sign anything from Savings while any radio is on, so even someone who
  took over the device online can't move those coins. Receive any time;
  to spend, switch to Vault mode. Setting it asks for your PIN on the
  signer's screen.
- **SPENDING**: an everyday Taproot account, online sends allowed (under
  the daily spend cap).
- **CUSTOM TAPROOT** (bc1p..., BIP86) or **CUSTOM SEGWIT** (bc1q..., BIP84):
  name it yourself.

Each takes the next free account number for its type. In WALLETS, an
account's menu has **VAULT ONLY ON/OFF**: either way needs the PIN on the
signer, so the app can't quietly loosen it. Rules are stored by the signer,
encrypted per seed (a duress decoy has its own). Moving coins from Savings
to Spending is an ordinary send done in Vault mode. The WALLETS
list shows MAIN (the original), your accounts, then any multisig or
inheritance wallets; HIDE takes an account off the list without touching
its coins (add the same account again to see them). All accounts come back
from your one backup, and Sparrow or Bitcoin Core find the same addresses
with the same derivation paths.

What works per account: receive (with V to verify on the signer), send,
RBF bump/cancel, coin control, labels, watch-only export (the `tr(...)`
descriptor for Taproot), and message signing (BIP322 only for Taproot;
classic formats can't express a Taproot signature).

On the signer: every input must re-derive to one of its own account keys
(the full BIP84/86 path, the key, and for Taproot the tweaked output key),
all inputs must come from the same account, and change only counts as
change inside that account; sending to another of your own accounts shows
as a payment. Taproot inputs must be key-path only: a PSBT with script
leaves or a merkle root is refused. The confirm screen names the account
(e.g. TAPROOT #0). Fees use 57.5 vB per Taproot input (68 for SegWit), so
Taproot sends are a bit cheaper.

Checked against BIP86's test vectors and BIP322's Taproot vector; every
Taproot spend in the tests is verified with a real Schnorr signature check
against the output key.

### Phase 14: card backup

**SETUP > CARD BACKUP** saves everything about your setup except the seed:
extra accounts and their names, multisig and inheritance wallets (their
descriptors), vault-only rules, every wallet's labels, and settings
(server, Tor, QR format). Not in it: the seed, passphrase, PIN, duress
setup, chip binding, fingerprint and spend cap; history comes back from
the network.

- **Encrypted with a key from your seed** (and passphrase): AES-256-GCM,
  key derived by the signer. Only the same seed opens it, and the same key
  proves nobody edited it. Someone who finds the card learns nothing.
- **Where:** the app's folder, plus a copy in `czwallet-backup/` on the
  card's FAT partition so a PC can read it and you can keep a copy
  elsewhere (`deploy/cz-backup`, a root helper that takes only a checked
  file name and never follows symlinks). The five newest per seed are
  kept. Restore also looks on USB sticks under /media.
- **Restore** (CARD BACKUP > RESTORE BACKUP, newest first) shows on the
  signer's screen what it would bring back, then merges it: it only adds,
  never removes, and can't loosen a rule. Each multisig wallet is
  re-checked and must include this device's key.
- **After restoring from words**, if the card has a backup for that seed,
  the device offers to restore it right away.

### Phase 15: NFC tap cards (the Cap CC1101 & NFC)

Press **T** on the home screen and hold a card to the back.

- **SATSCARD**: shows the current slot (sealed or unsealed), its address
  (proven by the card's signature and matched against what the card
  reports), whether it's a genuine Coinkite card (certificate chain to
  Coinkite's factory key) and, Online, its balance. **SWEEP TO WALLET**
  asks for the 6-digit code on the back, unseals the slot (permanent),
  checks the key really is the slot's, and sends everything to the open
  wallet's next address. If the broadcast fails, the signed sweep stays in
  the outbox. **SET UP NEXT SLOT** readies the next one.
- **TAPSIGNER** as a multisig cosigner: in NEW MULTISIG press **TAB** on
  the scan screen to tap the card instead of scanning a QR; it gives its
  BIP48 key. To spend, this device signs, then **T** > SIGN PENDING TX
  has the card sign (each signature checked against the key the PSBT
  names) and the transaction is finished.

The NFC field is on only while a TAP screen or a card's menu is up. The
card's code goes to the card via ECDH, never in clear. The CC1101 sub-GHz
radio on the same Cap is reset and put to sleep at start and never used;
HARDWARE > NFC + SUB-GHZ shows both, and the status bar shows an NFC icon
(cyan while the field is on).

Built from Coinkite's protocol document and M5Stack's MIT-licensed
ST25R3916 library (register map and start-up sequence). **Unverified on
real hardware**: the card simulators implement the document's card side,
so the tests show this code follows the document, not that real cards
agree; and which SPI bus and chip-selects the Cardputer Zero gives the Cap
is a guess (`CZ_NFC_SPI=0.0`, `CZ_CC1101_SPI=0.1`). Run
`sudo python3 tools/hwtest.py nfc` with a card on the back first; try it
with a SATSCARD holding a few sats before trusting more to it.

Simulator: `python3 sim.py --with-satscard` (or `--with-tapsigner`), F3
puts the card on the reader; its code is 123456.

Next phases from the plan: Lightning.
