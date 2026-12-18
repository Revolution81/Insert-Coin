"""Fit check for the slide-in cover (gen_slide.py): the board in place,
the pins, and the whole slide-in path, against the same board, parts and
device models as check_fit.py. Prints PASS/FAIL per check.

Run:  python check_slide.py
"""
import contextlib
import io
import sys

with contextlib.redirect_stdout(io.StringIO()):     # reuse the models, not the tray checks
    import check_fit as M
import gen_case as G
import gen_slide as C

box, cyl, vol = M.box, M.cyl, M.vol
cover = C.cover()
pins = C.pins()
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


# ---------------------------------------------------------------- in place
v = vol(cover, M.board)
check("cover clear of the board", v < 1e-3, f"{v:.4f} mm3")
check("cover clear of the header body", vol(cover, M.header_body) < 1e-3)
for k, s in M.solids.items():
    v = vol(cover, s)
    check(f"cover clear of {k}", v < 1e-3, f"{v:.4f} mm3")
v = vol(cover, M.device)
check("cover clear of the device", v < 1e-3, f"{v:.4f} mm3")
# held: ledges under the board's back face and lips over its face (areas, measured
# in a 0.05 mm layer just past the groove's 0.025 mm play)
under = G.board_slab(C.Z_LEDGE - 0.05, C.Z_LEDGE)
over = G.board_slab(C.Z_LIP, C.Z_LIP + 0.05)
for name, region in (("front", G.box(0, 0, 30, 2.0, -5, 15)), ("back", G.box(0, 15.5, 30, 18, -5, 15)),
                     ("left", G.box(0, 6.0, 2.8, 16.45, -5, 15))):
    a = vol(cover, under.intersect(region)) / 0.05
    b = vol(cover, over.intersect(region)) / 0.05
    check(f"{name} edge: ledge under the board and lip over it", a > 2 and b > 2,
          f"ledge {a:.1f} mm2, lip {b:.1f} mm2")
# stop: the board can't go further left
v = vol(cover, M.board.translate((-0.15, 0, 0)))
check("board stops against the left end (0.15 mm further hits)", v > 0.01, f"{v:.3f} mm3")
# the right end is open for the board (that's how it goes in)
v = vol(cover, G.box(26.3, 0.9, 30, 16.45, G.Z_BOARD, G.Z_FRONT))
check("right end open", v < 1e-3)

# ---------------------------------------------------------------- slide-in path
moving = M.board.union(M.header_body)
for s in M.solids.values():
    moving = moving.union(s)
worst = 0.0
for i in range(1, 61):
    dx = 0.5 * i                     # 0.5 .. 30 mm out to the right
    worst = max(worst, vol(cover, moving.translate((dx, 0, 0))))
check("board, parts and header slide in from the right without touching", worst < 1e-3,
      f"worst {worst:.4f} mm3 over 0.5..30 mm")

# ---------------------------------------------------------------- pins
v = vol(pins, M.board)
check("pins clear of the board (through its holes)", v < 1e-3, f"{v:.4f} mm3")
for k, s in M.solids.items():
    check(f"pins clear of {k}", vol(pins, s) < 1e-3)
check("pins clear of the header body", vol(pins, M.header_body) < 1e-3)
v = vol(pins, M.device)
check("pins fit the LEGO holes", v < 1e-3, f"{v:.4f} mm3")
for i, (x, y) in enumerate(G.PEGS):
    v = vol(pins, cyl(x, y, 4.8, -G.PEG_DOWN + 0.6, 0))
    check(f"pin {i + 1} reaches into its LEGO hole", v > 30, f"{v:.1f} mm3")
    v = vol(pins, cyl(x, y, G.PEG_HOLE, G.Z_BOARD, G.Z_FRONT))
    check(f"pin {i + 1} fills the board hole (locks the slide)", v > 28, f"{v:.1f} mm3")
    v = vol(cover, cyl(x, y, C.PIN_D, C.Z_ROOF_IN, C.Z_TOP))
    check(f"pin {i + 1} is a light press fit in the roof", 0.05 < v < 1.0, f"{v:.2f} mm3 overlap")
    v = vol(pins, box(x, y, 7, 7, C.Z_TOP - 0.01, C.Z_TOP + 1))
    check(f"pin {i + 1} head sits on the roof", v > 10, f"{v:.1f} mm3")

# ---------------------------------------------------------------- outside
column = box((M.sd[0] + M.sd[2]) / 2, (M.sd[1] + M.sd[3]) / 2,
             M.sd[2] - M.sd[0] + 0.3, M.sd[3] - M.sd[1] + 0.3, -1, 20)
check("nothing above the microSD slot", vol(cover, column) < 1e-3)
for i, vnt in enumerate(M.vents):
    check(f"vent slot {i + 1} has its air path", vol(cover, vnt) < 1e-3)
bb = cover.val().BoundingBox()
print(f"INFO  cover {bb.xlen:.2f} x {bb.ylen:.2f}, {bb.zlen:.2f} tall, 1.2 mm above the device")
print("FIT OK" if ok else "FIT PROBLEMS")
sys.exit(0 if ok else 1)
