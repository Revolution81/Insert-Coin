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
| 4 | The PIN flows on the simulator: unlock, wrong PINs counting down, the limit reached, duress, brick, unplugging, a copied card | No | **Done except duress** (core/hw/blank_chip.py, tests/test_blank_chip.py). Not yet wired into the signer |
| 5 | DRY RUN on the device: reads the real chip, shows what would be written, writes nothing | Reads only | |
| 6 | Write the config zone to chip #1 and read it back byte for byte. Before the lock this can be rewritten | Writes, reversible | Owner present |
| 7 | Lock the config zone, write the slots, lock the data zone | **Permanent** | Owner present, chip #1 only |
| 8 | Test on chip #1, brick included (it ends that chip: that's the test) | | |
| 9 | Only then: SETUP › HARDWARE › SECURE CHIP › SET UP CHIP for real use | | |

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

## Notes for wiring it into the signer

- The PIN key sent to the chip's HMAC crosses the wires in clear (COLDCARD
  does the same): derive it separately from the vault key (its own label),
  so sniffing it gives nothing toward the seed.
- A SECRET of all zeros means a setup cut short (power lost before the
  secret was written): treat as not set up.
- Duress on the chip (slots 7 and 10) is laid out but not built: until it
  is, a blank-chip wallet has no duress PIN (like binding the M5 chip,
  which clears it).
