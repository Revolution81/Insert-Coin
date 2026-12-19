# Blank ATECC608: the setup, step by step

The plan is in the project's secure-chip plan; this is how it gets built
without risking a chip by mistake. Setting up a blank chip is permanent
once its config zone is locked, so every step before that is read-only or
reversible, and each step is shown to work before the next starts.

## Steps

| # | What | Touches the chip? | Status |
|---|---|---|---|
| 1 | Log the blank chip's revision and whole config zone (0.9.3) | Reads only | **Done** 2026-12-01 (below) |
| 2 | Commands (Nonce, GenDig, CheckMac, MAC, Counter, DeriveKey, encrypted Read/Write, Lock) and a simulated chip that follows the same rules, cross-checked against Microchip's CryptoAuthLib and COLDCARD's ae.c | No | **Done**: host maths (core/hw/atecc_proto.py, matching CryptoAuthLib's C on 200 random cases); the simulated chip with its rules (core/hw/atecc_sim.py) |
| 3 | The config layout as data, checked by tests: the slot plan below, the I2C address kept at 0xC0 (0x60), I2C kept on | No | **Done** (core/hw/atecc_layout.py; differs from COLDCARD Mk4's only in the address byte and slots 7 and 10) |
| 4 | The PIN flows on the simulator: unlock, wrong PINs counting down, the limit reached, duress, brick, unplugging, a copied card | No | **Done except duress** (core/hw/blank_chip.py, tests/test_blank_chip.py) |
| 5 | DRY RUN on the device: reads the real chip, shows what would be written, writes nothing | Reads only | **Done** 2026-12-07 on 0.9.5: the bootlog's config equals the simulator's, the plan matched byte for byte, no problems |
| 5b | Wired into the wallet (0.9.6): the seed file's "bc" binding, SET UP CHIP, TRIES LEFT, TEST CHIP, a used-up chip, the card audit | No | **Done on the simulator** (tests/test_blank_chip_vault.py, tests/test_hardware.py) |
| 6 | Write the config zone to chip #1 and read it back byte for byte. Before the lock this can be rewritten | Writes, reversible | Owner present: SET UP CHIP does 6 and 7 in one go |
| 7 | Lock the config zone, write the slots, lock the data zone | **Permanent** | Owner present, chip #1 only |
| 8 | Test on chip #1, brick included (it ends that chip: that's the test). The steps: docs/HARDWARE_TEST.md, "Blank chip #1" | | |
| 9 | Only then: SET UP CHIP (or SET UP THE CHIP when making a wallet) for real use | | |

## Things the config must get right (it can't change after the lock)

- **Every slot the plan will ever need is laid out now**: pairing, PIN,
  attempt counter, last good, match count, main secret, duress PIN and
  secret, brick PIN. Features can come later; slots can't.
- **The I2C address stays 0xC0** (0x60). COLDCARD's own layout writes 0xE1
  there because its chip talks on a single wire; copied blindly, the chip
  would stop answering on I2C for good.
- **The try limit is data, not config**: like COLDCARD, Counter0 runs up by
  one per attempt and the chip refuses the PIN key once it reaches the
  match count, which the wallet raises after each right PIN (count + the
  limit, rounded the way the chip needs: low 5 bits zero). So the limit can
  be changed later; 13 is COLDCARD's.
- Reaching the limit makes the chip's secret unusable for good, by design:
  restore from the words with a new chip.

## What the chip holds (step 1, 2026-12-01)

Read from the breadboard chip by 0.9.3, at 0x60 on the top header (GPIO):

- **ATECC608B** (revision 00006003), serial 0123d3e5401aff81ee.
- **Both zones unlocked** (config 0x55, data 0x55), every slot unlocked
  (SlotLocked ffff): nothing has ever been set up, so the plan applies as is.
- I2C on (byte 14 bit 0), address byte 0xC0 (0x60): this must stay.
- ChipOptions 0000, CountMatch off, counters 0 and 1 at zero.
- Microchip's sample layout: slots 0-2 P-256 private keys, 3-7 and 15
  secret data, 8-14 plain data. The setup replaces it.

The simulator's blank chip now starts from exactly this config
(`BLANK_608B_CONFIG` in core/hw/atecc.py).

## Assumptions to confirm on chip #1

The simulator takes the stricter reading wherever Microchip's public
documents don't settle it (core/hw/atecc_sim.py lists them). Each is
checked on test chip #1 after its lock, before chip #2 is touched:

1. Each use of the LimitedUse attempt key adds one to Counter0, and the
   key is refused once Counter0 reaches the match count.
2. ReqAuth gates using a key, not reading or writing a slot it guards.
3. CheckMac authorization lasts until the chip sleeps.

## How the wallet uses it (0.9.6)

- **The seed file** (core/vault.py) gets a `bc` entry: the chip's serial
  tag and the pairing secret. It's part of the authenticated header, so it
  can't be swapped. The keys:
  - `argon = Argon2id(PIN, salt)` as before;
  - `pin_key = HMAC(argon, "insert-coin-chip-pin-v1")` goes to the chip
    (it crosses the wires in clear, as COLDCARD's does);
  - the chip returns its SECRET, read encrypted, only for the right PIN;
  - `vault key = HMAC(SECRET, "insert-coin-chip-vault-v1" + argon)`.
  So the card alone (a copy) has no key, a sniffed `pin_key` gives nothing
  toward the vault key but a slow offline PIN search, and every guess on
  the device costs a chip try.
- **Two counts.** The card's (10, as before; wipes the seed and ends the
  chip when used up) and the chip's (13 in a row, ever). The PIN screen
  shows the lower. Copying the card back resets only the card's.
- **Power cuts.** The pairing secret and the salt go to
  `chip-pairing.pending` on the card before anything is locked; running
  SET UP CHIP again with the same PIN carries on from where it stopped
  (config locked, data locked, PIN set). A PIN change writes
  `seed.vault.new` first, then changes the chip, then swaps the files; at
  unlock, whichever file the chip's PIN opens wins.
- **Unbinding keeps the chip** (UNBIND CHIP, 0.9.20; blank_chip.release
  and roll_pairing):
  1. A release record goes to the card first (`chip-released-<tag>.json`,
     one per chip, still holding the old pairing secret), then the seed
     file without the chip. WIPE never touches these files.
  2. The chip's SECRET is overwritten with random bytes and its PIN slot
     goes back to zeros.
  3. The pairing secret is rolled with DeriveKey. The device sees the
     nonce's RandOut, so it works out the new value (SHA-256 of the old
     key, the command bytes, the serial and TempKey, as the datasheet and
     CryptoAuthLib), and saves it to the record before the chip takes it.

  SET UP CHIP then binds the chip again (a new PIN digest and a new SECRET)
  from this card only. The record outlives a WIPE, so a new wallet can use
  the chip. Older copies of the card hold a pairing secret the chip no
  longer knows.
- **Ending the chip** (blank_chip.brick: the pairing secret is rolled to a
  value nobody keeps) happens on DESTROY CHIP (asked twice), on WIPE while
  the chip is bound, on the card's 10th wrong PIN, and when the TRY LIMIT
  TEST uses it up. Nothing can use the chip after that. (Until 0.9.19,
  STOP USING IT did this too: that's how chip #1 was lost.)
- **Not yet**: duress, wipe and game PINs (each guess at one would cost a
  chip try; duress gets the chip's own slots 7 and 10 later), and moving
  to a new chip without the words.
- **A used-up chip**: the unlock screen says CHIP USED UP and offers WIPE
  without a PIN (none can be proven); it's refused while the chip still
  has tries.
