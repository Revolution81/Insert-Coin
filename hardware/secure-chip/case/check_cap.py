"""Fit check for the one-piece cap (gen_cap.py), against the same board,
parts and device models as check_fit.py. Prints PASS/FAIL per check.

Run:  python check_cap.py
"""
import contextlib
import io
import sys

import cadquery as cq

with contextlib.redirect_stdout(io.StringIO()):     # reuse the models, not the tray checks
    import check_fit as M
import gen_cap as C
import gen_case as G

box, cyl, vol = M.box, M.cyl, M.vol
F = G.Z_FRONT
cap = C.cap()
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


# where the cap is allowed to touch the board: rib bites, posts' and collars' press
allowed = None
for axis, a, b in C.RIBS:
    z = (box(a, b, 1.2, 1.2, 0, 10) if axis == "y" else box(a, b, 1.2, 1.2, 0, 10))
    allowed = z if allowed is None else allowed.union(z)
press = None
for (x0, y0, x1, y1) in C.POSTS:
    z = G.box(x0, y0, x1, y1, F - C.PRESS - 0.01, F + 0.01)
    press = z if press is None else press.union(z)
for (x, y) in G.PEGS:
    press = press.union(cyl(x, y, C.COLLAR_D + 0.01, F - C.PRESS - 0.01, F + 0.01))

touch = vol(cap, M.board)
stray = vol(cap.cut(allowed).cut(press), M.board)
check("cap clear of the board except ribs, posts and collars", stray < 1e-3, f"{stray:.4f} mm3")
for i, (axis, a, b) in enumerate(C.RIBS):
    v = vol(cap, M.board.intersect(box(a, b, 1.2, 1.2, 0, 10)))
    check(f"grip rib {i + 1} bites the board edge", 0.03 < v < 0.3, f"{v:.3f} mm3")
for i, (x0, y0, x1, y1) in enumerate(C.POSTS):
    v = vol(cap, M.board.intersect(G.box(x0, y0, x1, y1, 0, 10)))
    check(f"post {i + 1} presses the board face", v > 0.05, f"{v:.3f} mm3")
for i, (x, y) in enumerate(G.PEGS):
    v = vol(cap, M.board.intersect(cyl(x, y, C.COLLAR_D + 0.01, 0, 10)))
    check(f"collar {i + 1} presses round the peg hole", v > 0.5, f"{v:.3f} mm3")
check("cap clear of the header body", vol(cap, M.header_body) < 1e-3)
check("cap clear of the device (pegs fit the LEGO holes)", vol(cap, M.device) < 1e-3,
      f"{vol(cap, M.device):.4f} mm3")
for k, s in M.solids.items():
    v = vol(cap, s)
    check(f"cap clear of {k}", v < 1e-3, f"{v:.4f} mm3")
# the roof and pin tips: 0.3 mm room (pins vary)
for k, (x, y, w, h, t) in M.parts.items():
    room = C.Z_ROOF - (F + t)
    check(f"roof above {k}", room >= 0.3, f"{room:.2f} mm")
# the pegs really are in the LEGO holes and through the board
for i, (x, y) in enumerate(G.PEGS):
    down = vol(cap, cyl(x, y, 4.8, -G.PEG_DOWN + 0.6, 0))
    check(f"peg {i + 1} reaches into its LEGO hole", down > 30, f"{down:.1f} mm3")
    thru = vol(cap, cyl(x, y, G.PEG_HOLE, G.Z_BOARD, F))
    check(f"peg {i + 1} fills the board hole", thru > 25, f"{thru:.1f} mm3")
# footprint off the microSD slot
foot = cap.intersect(G.box(-20, -20, 60, 40, -0.5, 0.5))
check("microSD slot left open (0.3 mm margin)", vol(foot, M.near) < 1e-3, f"{vol(foot, M.near):.4f} mm3")
for i, v in enumerate(M.vents):
    check(f"vent slot {i + 1} has its air path", vol(cap, v) < 1e-3, f"{vol(cap, v):.4f} mm3")
# the board can go in: everything under the board's back face that sits
# inside the board outline must be clear (ribs' lead-ins aside)
bb = cap.val().BoundingBox()
check("cap within the device's thickness (front)", -bb.ymax >= M.dev_y0, f"front edge at y {-bb.ymax:.2f}")
print(f"INFO  cap reaches {-bb.ymin - M.dev_y1:.2f} mm past the device's back face")
print(f"INFO  cap {bb.xlen:.2f} x {bb.ylen:.2f}, {C.H:.2f} mm tall above the device")
print("FIT OK" if ok else "FIT PROBLEMS")
sys.exit(0 if ok else 1)
