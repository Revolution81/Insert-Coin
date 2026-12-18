# Secure chip board (v2, not yet built)

A 24.3 x 15.6 mm board, in a small snap-together case, that plugs onto the Cardputer Zero's **EXT 2x7 header**
and gives Insert Coin a **blank ATECC608B** secure chip, for the mode where
the chip itself counts wrong PINs.

**Status: designed, not yet built.** The circuit itself works: it's the
breadboard below, confirmed on the device (HARDWARE shows the chip as GPIO).
Build the breadboard version first if you haven't (Adafruit 4314 breakout + MCP1700 + two 1 µF capacitors + two 4.7 kΩ
pull-ups to 3.3 V + male-to-male jumper wires), then order.

## Breadboard test first

![Breadboard wiring](breadboard-test.png)

`breadboard-test.svg` / `.png`, made by `gen_breadboard.py`.

### Hole by hole (half-size board, bottom half a–e, bottom rails)

![Hole-by-hole wiring](breadboard-holes.png)

`breadboard-holes.svg` / `.png`, made by `gen_breadboard_holes.py`.

Bottom rail by the blue line = **GND (−)**, by the red line = **3.3 V (+)**.
Cardputer **off** and the NFC Cap **off** the header while wiring. Nothing
on pin 2 (5V IN).

| Part / wire | Goes |
|---|---|
| MCP1700, flat side facing you | legs in e3, e4, e5 = GND, IN, OUT (check the datasheet) |
| jumper | d3 to − rail |
| jumper | d5 to + rail (makes it 3.3 V) |
| C1, 1 µF | c4 to − rail |
| C2, 1 µF | c5 to − rail |
| R1, 4.7 kΩ | + rail to b10 |
| R2, 4.7 kΩ | + rail to b14 |
| Cardputer pin 6 (5V OUT) | b4 |
| Cardputer pin 4 (GND) | − rail |
| Cardputer pin 3 (SDA, G23) | a10 |
| Cardputer pin 1 (SCL, G26) | a14 |
| chip cable red / black | + rail / − rail |
| chip cable blue (SDA) / yellow (SCL) | c10 / c14 |

Checks before the chip goes in: with the wallet running, pin 6 reads about
5 V and the + rail about 3.3 V. Then power off, plug in the chip, power on:
HARDWARE › SECURE CHIP should say GPIO, blank. Detecting it only reads.
If it won't start, pull pin 6 first (power side), then pins 3 and 1.

## Circuit

- EXT pin 6 (**5V OUT**) -> MCP1700T-3302E/TT -> **3.3 V** for the chip.
  1 µF in, 1 µF out, 100 nF at the chip.
- EXT pin 3 (**G23 SDA**) and pin 1 (**G26 SCL**) to the chip, with 4.7 kΩ
  pull-ups to 3.3 V. That's a **bus of its own** (I2C bus 3, software I2C
  on GPIO23/26). From 0.8.42 the wallet makes that bus by itself while
  running, when no Cap answers on the header: nothing to set, no restart.
  (0.8.41's EXT HEADER setting never took effect: the root helper only
  received the word "extbus".)
- EXT pin 4 GND. **Pin 2 (5V IN) is not connected**: it powers the device.
- The chip answers at **0x60**, alone on its bus.

**Why not pins 8 and 10 (I2C1), as v1 first had it:** that bus carries the
keyboard (0x34), battery gauge (0x55), audio codec (0x10), the IO expander
(0x4F) and the RTC. The chip's power on pin 6 only comes on once the wallet
starts, and until then the unpowered chip and its pull-ups held those wires
down: the keyboard and the IO expander never started, and the IO expander
restarted the Cardputer in a loop (M5 logo, black, M5 logo...). Seen on the
device, 2026-11-26. On its own bus an unpowered or miswired chip can't stop
anything from starting. Board v2 is routed to pins 3 and 1; v1 (pins 8/10)
must not be built.

From M5Stack's schematic (V0.6.1): 5V OUT goes through a load switch
enabled by the IO expander's **HAT_EN** line. M5Stack's system keeps it off
(the "LED" `ext_5v_out`, default off); Insert Coin 0.8.31 and later switch
it on at start and on RESCAN (confirmed on the device with the NFC Cap).
Check with a meter on the breadboard first anyway.

The NFC Cap uses the same EXT header, so it's one or the other: take the
Cap off (device powered off) for this board.

## Building it

![Assembly: where each part goes](secure-chip-assembly.png)

- Parts on the **front** (outside). The **2x7 male header goes on the back**,
  plastic body against the board, pins pointing at the Cardputer, soldered
  on the front. The pin ends on the front must be 2 mm or less, or the lid
  won't close (the HTSW-107-07 below leaves about 1 mm).
- **Header: Samtec HTSW-107-07-T-D** (or TSW-107-07-T-D, same sizes; the
  H is the heat-proof plastic): 2x7, 2.54 mm body, 5.84 mm pins on the
  long side, 2.54 mm on the short side. The short side goes through the
  board from the back and sticks out about 1 mm on the front, so nothing
  needs trimming. The long side goes into the Cardputer's socket: the same
  reach as M5Stack's own CC1101/NFC Cap (about 6 mm, from its drawing).
  The case's pegs hold it straight. TSW-107-14-T-D (8.13 mm) grips deeper
  but only fits if the socket is at least ~8.5 mm deep (unmeasured).
- Seen from the front with the keyboard side at the top (`^ KEYS` on the
  lid), the odd pins (G26 ... G7) are the top row and pin 1 is the
  square pad, top left. In the device's own frame that's the end **away
  from the microSD slot**; the microSD slot is just past the board's
  cut-off top-right corner. Confirmed against the device (3 Dec): held
  from the front, G26 is the right-hand end of the row nearest the screen,
  and M5Stack's labelled photo of the top edge matches the CAD positions
  of the header, LEGO holes, microSD slot and IR window.
- **Power the Cardputer off before plugging it in or out.** The port isn't
  hot-swappable.

## Case (`case/`)

![Case: tray, lid, closed and exploded](case/secure-chip-case.png)

Two printed parts, 27.3 x 18.6 mm and 7.7 mm tall on the device.

- **Tray:** a 2.5 mm floor (the header body's height) with an opening the
  header body sits in, so the body rests on the Cardputer and the board
  rests on the floor. Walls round the board. Two pegs: down into the top
  LEGO holes (4 mm, Ø4.75 for a snug fit in the 4.8 holes) and up through
  the board's two 5 mm holes, ending 0.2 mm below its face. The same holes
  line up the case, the board and the header pins, and the pegs take the
  side loads off the pins. **Test print 1 (3 Dec): pegs a perfect fit in
  the LEGO holes, header opening over the socket, microSD slot clear.**
- **Lid:** sits on the walls, located by short ribs along the front and
  back edges. Two **snap tabs** hang from its left and right edges, down
  past the board through the board's two edge notches to just above the
  floor; a bead on each clicks into a window in the tray's side wall.
  The tabs are long and thin so they bend rather than shear. The bead has
  a 45-degree lead-in underneath and a steep hook on top that sits a hair
  above the window's top edge, so it pulls the lid down onto the walls.
  To open: press the beads in through the windows (or use the thumbnail
  notch on the back edge); it clicks back on as often as you like.
  (Test print 2: a 45-degree top on the bead left the lid loose.)
  **Test print 3 (3 Dec, 0.2 mm nozzle): final.** Snaps tight, smooth,
  crisp lettering, fits the device. Two tubes underneath press the board down round
  the peg holes (the only spots with no parts), so the board can't lift
  when you pull the case off. `▲ KEYS` on top points at the keyboard side.
  (Test print 1 had a ring with a bead all round instead: too stiff, it
  sheared after the first click, and the pegs reached into the lid's
  tubes, so it never closed fully. Both fixed.)
- **Case v2 (15 Dec), after the first real board:** the board shifted
  inside and the lid came off too easily. Tighter now: board-to-wall gap
  0.15 mm (was 0.3), pegs 4.85 mm in the 5 mm holes (4.6), the floor's
  opening hugs the header body (0.15 mm, was 0.3) so the pins can't rock,
  the lid's tubes squeeze the board 0.12 mm onto the floor, and bigger snap
  beads (0.35 mm into the windows, was 0.25). New: grip ridges on the
  left and right faces to pinch it off the device (beside each snap
  window, which stays free for pressing the bead in). Untested print: if the
  pegs or header opening bind, sand lightly or set the values back in
  `gen_case.py`. Built boards use R1/R2 anywhere from 4.7 to 10 kΩ (the
  first one: 5.6 kΩ).
- **Header press pad (16 Dec):** plugging the case in pushed the header
  up, and with only the two tubes at the far end the board tipped and the
  lid sat crooked. The lid now has a flat pad over both rows of pins that
  bears on their tips (0.12 mm squeeze), so the header is held down where
  the push comes from. It assumes the tips stand 0.94 mm above the board
  (the header's 2.54 mm short side): if the lid won't click shut, a tip is
  higher; file it down or set `PIN_TIP` in `gen_case.py`. Only the lid
  changed; a printed v2 tray still fits.
- **Snap tabs (16 Dec):** the v2 lid's tabs snapped off twice when
  fitting: a bigger bead made a short, thick tab bend about 3% (PLA printed
  upright breaks across its layers at around that). Now the tab is thinner
  (0.55 mm) and longer (bead 0.4 mm lower), with a 0.30 mm hook (between
  the loose 0.25 and the 0.35 that broke): about 1.6% at full bend. The
  windows in the tray moved down with the beads, so **print both parts**.
- The footprint stays 0.3 mm clear of the microSD slot, so the card can
  still go in and out with the chip fitted.
  Two of the top edge's eight vent slots sit under the tray (one from each
  group of four; measured from M5Stack's photo, they're not in the CAD
  model): a 1 mm channel under the floor keeps each one open to the side. It reaches 0.7 mm past the back
  face of the device.
- `check_fit.py` models the board, its parts and the device's top edge
  from the CAD notes and checks that nothing overlaps (all pass). The
  device numbers come from M5Stack's model, not a real unit: print the
  tray once and try it on before printing in a nice colour.

**Printing:** on a Bambu printer, open `case/secure-chip-case-P1S.3mf` in
Bambu Studio: both parts on one plate, the lid roof-down, plate set to Cool
Plate SuperTack, and each part's settings attached (0.12 mm layers, 4 walls,
100% infill; tree supports from the build plate and a 4 mm brim for the tray
only). It keeps whichever printer and filament you have selected, so pick
your printer (made for the P1S 0.4) and filament, then slice and print.
Bambu Studio says the file "loads geometry data only": that's about printer
and filament presets, which it deliberately doesn't carry; the per-part
settings and the plate type still load (they show under each part in the
object list). `make_3mf.py` rebuilds it.

Other printers: `secure-chip-case-tray.stl` prints upright (supports under
the floor, build plate only; small brim), `secure-chip-case-lid-print.stl`
roof-down without supports. PLA for the test fit, PETG for the keeper.
If the pegs are too tight in the LEGO holes, change `PEG_D_DOWN` in
`gen_case.py` and rerun it (it rebuilds both parts from the board's outline
in `gen_pcb.py`). Snap too stiff or too loose: `SNAP` (default 0.3 mm; 0.2 mm of it
catches) or `TAB_T` (0.7 mm).

Print at 0.12 mm layers (the project file sets it per part): the bead and
its ramps are only a few layers tall, and the lettering is the lid's first
layer, so it's cut 0.6 mm deep. **Use a 0.2 mm nozzle** (Bambu's 0.2 nozzle on the P1S): it's what made
the final print smooth with crisp lettering; the project file's settings
suit it. A 0.4 nozzle works too, with softer lettering.

### Slide-in cover (`case/gen_slide.py`), not yet printed

![Slide-in cover: cut across, at board height, and views](case/secure-chip-slide.png)

The snap cover's shape and lettering with nothing that bends. On the snap
cover, pulling it out of the Cardputer swung the tabs open and left the
board behind. Here the board slides in from the right into solid grooves
along its front, back and left edges, like a cartridge. A ledge runs under
each of those edges and a lip over the board face. The front ledge is
0.3 mm, since the header sits right behind that edge; the back and left are
0.6 mm. The groove has 0.025 mm of play above and below the board. Two loose
pins push through the roof, through the board's holes and into the LEGO
holes. They lock the board in and take knocks off the header, and they're
a light press fit in the roof, so they come out with the cover.
`check_slide.py` checks the board in place, the pins, and the whole
slide-in path, with nothing touching. `secure-chip-slide-P1S.3mf` has the
cover (roof down) and both pins (head down), with no supports.

Fitting: slide the board in from the right, header down, until it stops.
Push the two pins in, then plug the cover into the Cardputer. To take the
board out of the cover, push the pins up by their tips.

### Snap cover (`case/gen_cover.py`), not yet printed

![Snap cover: at board height, a tab cut through, and views](case/secure-chip-cover.png)

The owner's favourite: a one-piece cover first drawn by ChatGPT, rebuilt
here so it fits. It's the same shape: 27.3 x 18.55 mm, a chamfered roof, four posts on
the board face, fillers in the board's two edge notches, raised "Keys ↓" on
the keyboard side and "Insert Coin" on the back, and a snap tab each side
that hooks under the board. Printed roof down, no supports
(`secure-chip-cover-P1S.3mf`).

Changes from that file:
- **The right way round.** The original was a mirror image of the board
  (fillers and tabs on the wrong sides). Every feature is now placed in the
  board's own frame and checked by `check_cover.py`.
- **Stronger tabs.** The originals snapped at the root. These are wider
  (5.4 mm, was 3.85), taper from 0.9 to 0.55 mm, hang from inside the roof
  (a round-topped groove behind them makes them 0.8 mm longer), and hook
  0.6 mm under the board (was 0.46; a 0.35 mm hook on the first print let
  the board pull out too easily). They bend 1.15% clicking on, against
  1.49% plus a square corner before. The hook's catch is flat, so it still
  locks the board in. **PETG** bends much further than PLA before it breaks,
  so it is the safer filament for the tabs.
- **Pegs** through the board's holes into the LEGO holes, with a collar round
  each on the board face.
- **The corner over the microSD slot is notched**, so a card can still go in.

## Files

| File | What |
|---|---|
| `secure-chip.kicad_sch`, `.kicad_pcb`, `.kicad_pro` | KiCad 7 project |
| `secure-chip-schematic.pdf` | the schematic |
| `secure-chip-assembly.png` | where each part goes, which way round, and what each header pin is |
| `fab/secure-chip-gerbers.zip` | upload to JLCPCB / PCBWay (2 layers, 1.6 mm) |
| `fab/secure-chip-bom.csv`, `fab/secure-chip-cpl.csv` | parts list and placement, for assembly |
| `gen_sch.py`, `gen_pcb.py`, `make_fab.sh` | the design is generated by these; `make_fab.sh` rebuilds and re-checks everything |
| `check_net.py`, `check_pcb.py`, `drc.rpt` | netlist and copper checked against the intended connections; KiCad DRC: 0 violations |
| `case/gen_case.py`, `case/check_fit.py` | the case (CadQuery 2.x) and its fit check |
| `case/*.step`, `case/*.stl` | the case parts; `-lid-print.stl` is the lid turned for printing |
| `case/gen_cover.py`, `case/check_cover.py`, `case/make_cover_3mf.py` | the snap cover, its fit check and its P1S plate (`secure-chip-cover*`) |
| `case/gen_slide.py`, `case/check_slide.py`, `case/make_slide_3mf.py` | the slide-in cover and pins, their fit check and P1S plate (`secure-chip-slide*`) |

Part of Insert Coin; same license as the rest of the repository.
