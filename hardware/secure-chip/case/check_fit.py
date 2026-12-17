"""Fit check for the case: models the board, its parts and the top of the
Cardputer Zero (from the CAD notes), then checks that nothing overlaps and
that the case stays off the microSD slot. Prints PASS/FAIL per check.

The parts are boxes at their datasheet sizes (a little generous), placed
from the same coordinates gen_pcb.py uses.
"""
import sys

import cadquery as cq

import gen_case as G

XY = G.XY


def box(cx, cy, w, h, z0, z1):
    return cq.Workplane("XY").center(*XY(cx, cy)).rect(w, h).extrude(z1 - z0).translate((0, 0, z0))


def cyl(cx, cy, d, z0, z1):
    return cq.Workplane("XY").center(*XY(cx, cy)).circle(d / 2).extrude(z1 - z0).translate((0, 0, z0))


# ------------------------------------------------------------ the board
board = G.board_slab(G.Z_BOARD, G.Z_FRONT)       # the real board, tab notches and all
for (x, y) in G.PEGS:
    board = board.cut(cyl(x, y, G.PEG_HOLE, 0, 10))
F = G.Z_FRONT
parts = {
    # name: (x, y, w, h, height) footprint-body boxes incl. leads/pads, board frame
    # U2 is turned 90 degrees: its 6.0 mm lead span runs along y, 4.9 body along x
    "U2 SOIC-8": (14.3, 12.4, 5.0, 6.2, 1.75),
    "U1 SOT-23": (5.2, 8.0, 3.0, 3.0, 1.12),
    "C1": (8.7, 8.0, 1.7, 0.9, 0.95), "C2": (2.9, 11.2, 0.9, 1.7, 0.95),
    "C3": (10.8, 11.7, 0.9, 1.7, 0.95),
    "R1": (18.5, 10.6, 1.7, 0.9, 0.55), "R2": (20.975, 8.9, 1.7, 0.9, 0.55),
}
solids = {k: box(x, y, w, h, F, F + t) for k, (x, y, w, h, t) in parts.items()}
pins = [(6.61 + 2.54 * i, y) for i in range(7) for y in (2.6, 5.14)]
pin_ends = None
for (x, y) in pins:      # solder side: pin + fillet, tip PIN_TIP above the board
    s = cyl(x, y, 1.0, F, F + G.PIN_TIP)
    pin_ends = s if pin_ends is None else pin_ends.union(s)
solids["header pin ends"] = pin_ends
x0, y0, x1, y1 = G.HEADER_BODY
header_body = box((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, 0, G.Z_BOARD)

# ------------------------------------------------------------ the device's top edge
# board frame: device X = 56.27 - x, device Y = y + 5.98 (CAD notes, upright frame)
dev_y0, dev_y1 = -5.98, 23.2 - 5.98
dev_x0, dev_x1 = 56.27 - 84.0, 56.27            # whole width
device = box((dev_x0 + dev_x1) / 2, (dev_y0 + dev_y1) / 2, dev_x1 - dev_x0, dev_y1 - dev_y0, -12, 0)
for (x, y) in G.PEGS:
    device = device.cut(cyl(x, y, 4.8, -8, 0.1))                 # LEGO holes, 8 deep
sd = (56.27 - 30.15, 4.3 - 5.98, 56.27 - 18.15, 6.25 - 5.98)    # x0, y0, x1, y1
slot = box((sd[0] + sd[2]) / 2, (sd[1] + sd[3]) / 2, sd[2] - sd[0], sd[3] - sd[1], -10, 0.01)
device = device.cut(slot)
vents = []
for (x, y0, y1) in G.VENTS:                                     # vent slots, 2 deep
    v = box(x, (y0 + y1) / 2, G.VENT_W, y1 - y0, -2, 0.01)
    device = device.cut(v)
    vents.append(box(x, (y0 + y1) / 2, G.VENT_W + 0.6, y1 - y0 + 0.6, -2, G.CHANNEL_H - 0.1))
for (x, y) in pins:
    device = device.cut(box(x, y, 1.6, 1.6, -9, 0.1))            # socket openings

tray, lid = G.tray(), G.lid()


def vol(a, b):
    """Overlap volume. A CAD error is an error, never "no overlap" (it used
    to return 0, which would pass every clearance check; review, 17 Dec).
    Only a truly empty result counts as 0."""
    r = a.intersect(b)
    if not r.vals():
        return 0.0
    return sum(v.Volume() for v in r.vals())


ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


check("tray clear of the board", vol(tray, board) < 1e-3, f"{vol(tray, board):.4f} mm3")
check("tray clear of the header body", vol(tray, header_body) < 1e-3)
check("tray clear of the device (pegs fit the LEGO holes)", vol(tray, device) < 1e-3,
      f"{vol(tray, device):.4f} mm3")
tubes_zone = None
for (x, y) in G.PEGS:
    z = cyl(x, y, 2 * G.TUBE_OUT + 0.01, G.Z_FRONT - G.TUBE_PRELOAD - 0.01, G.Z_FRONT + 0.01)
    tubes_zone = z if tubes_zone is None else tubes_zone.union(z)
squeeze = vol(lid, board)
check("lid clear of the board, except the press tubes' squeeze", vol(lid.cut(tubes_zone), board) < 1e-3,
      f"{vol(lid.cut(tubes_zone), board):.4f} mm3")
check(f"press tubes squeeze the board by {G.TUBE_PRELOAD} mm", squeeze > 0.1, f"{squeeze:.3f} mm3")
ov = vol(lid, tray)          # only the snap hooks may touch: they press the window's top edge
hook_zone = None
for side, y0, y1 in G.TABS:
    wall, outer, inner, out = G.tab_x(side)
    xa, xb = sorted((wall - out * 0.1, wall + out * G.SNAP))
    z = box((xa + xb) / 2, (y0 + y1) / 2, xb - xa, y1 - y0 + 0.01, G.WINDOW_TOP - 0.1, G.BEAD_Z[3] + 0.01)
    hook_zone = z if hook_zone is None else hook_zone.union(z)
outside = vol(lid.cut(hook_zone), tray)
check("lid clear of the tray when closed, except the snap hooks", outside < 1e-3, f"{outside:.4f} mm3")
check("snap hooks press on the windows' top edges (pull the lid down)", 1e-4 < ov < 0.2, f"{ov:.4f} mm3")
pad_zone = G.box(*G.PRESS_PAD, F + G.PIN_TIP - G.HEADER_PRELOAD - 0.01, F + G.PIN_TIP + 0.01)
press = vol(lid, pin_ends)
check(f"header press pad bears on all 14 pin tips ({G.HEADER_PRELOAD} mm)",
      all(vol(lid, cyl(x, y, 0.6, F, F + G.PIN_TIP)) > 0.01 for (x, y) in pins), f"{press:.3f} mm3")
for k, s in solids.items():
    if k == "header pin ends":
        check("lid on the pin ends only through the press pad", vol(lid.cut(pad_zone), s) < 1e-3)
        continue
    check(f"lid clear of {k}", vol(lid, s) < 1e-3)
    check(f"tray clear of {k}", vol(tray, s) < 1e-3)

# the case's footprint must not cover the microSD slot (0.3 mm margin)
foot = G.slab(G.GAP + G.WALL, -0.5, 0.5)
near = box((sd[0] + sd[2]) / 2, (sd[1] + sd[3]) / 2, sd[2] - sd[0] + 0.6, sd[3] - sd[1] + 0.6, -1, 1)
check("microSD slot left open (0.3 mm margin)", vol(foot, near) < 1e-3, f"{vol(foot, near):.4f} mm3")
for i, v in enumerate(vents):
    check(f"vent slot {i + 1} under the tray has its air channel", vol(tray, v) < 1e-3,
          f"{vol(tray, v):.4f} mm3")

# lid tubes really press on the board, and the board really rests on the floor
bbx = lambda s: s.val().BoundingBox()
for i, (x, y) in enumerate(G.PEGS):
    touch = cyl(x, y, 2 * G.TUBE_OUT, G.Z_FRONT, G.Z_FRONT + 0.05).cut(cyl(x, y, 2 * G.TUBE_IN, 0, 10))
    check(f"press tube {i + 1} sits on the board face", vol(lid, touch) > 0.05, f"{vol(lid, touch):.3f} mm3")
    # measured in the tray solid, not worked out from the design's numbers
    peg = tray.intersect(cyl(x, y, G.PEG_D_UP + 0.2, G.Z_BOARD, G.Z_TOP + 1))
    peg_top = bbx(peg).zmax if peg.vals() else G.Z_BOARD
    check(f"peg {i + 1} ends below the board face (lid can't land on it)", peg_top < G.Z_FRONT,
          f"peg top z {peg_top:.2f} (measured), board face {G.Z_FRONT:.2f}")
for side, y0, y1 in G.TABS:
    wall, outer, inner, out = G.tab_x(side)
    xa, xb = sorted((wall, wall + out * G.WALL))
    in_wall = box((xa + xb) / 2, (y0 + y1) / 2, xb - xa, y1 - y0, G.BEAD_Z[0], G.BEAD_Z[3])
    check(f"snap {side}: bead reaches {G.SNAP - G.TAB_CLR:.2f} mm into the wall's window",
          vol(lid, in_wall) > 0.1, f"{vol(lid, in_wall):.3f} mm3")
    # while clicking in, the tab bends inward by the bead's overlap: room for it?
    xa, xb = sorted((inner, inner - out * (G.SNAP + 0.1)))
    bent = box((xa + xb) / 2, (y0 + y1) / 2, xb - xa, y1 - y0, G.Z_BOARD, G.Z_TOP)
    check(f"snap {side}: room for the tab to bend past the board", vol(bent, board) < 1e-3)

# grips: clear of the snap windows (to press the beads) and the vent exits
for side, y0, y1 in G.TABS:
    wall, outer, inner, out = G.tab_x(side)
    xa, xb = sorted((wall, wall + out * (G.WALL + G.GRIP_OUT + 0.5)))
    win = box((xa + xb) / 2, (y0 + y1) / 2, xb - xa, y1 - y0 + 0.6, G.BEAD_Z[0] - 0.1, G.WINDOW_TOP)
    ya, yb = G.GRIP_Y[side]
    check(f"grips {side} clear of the snap window", yb < y0 - 0.3 or ya > y1 + 0.3,
          f"grips y {ya}-{yb}, window y {y0}-{y1}")
    gz = min(G.GRIP_Z) - G.GRIP_W / 2
    check(f"grips {side} start above the vent channel exits", gz > G.CHANNEL_H, f"lowest grip z {gz:.2f}")
bb = bbx(tray.union(lid))
over_back = -bb.ymin - dev_y1         # CadQuery Y is -y
check("case within the device's thickness (front)", -bb.ymax >= dev_y0, f"front edge at y {-bb.ymax:.2f}")
print(f"INFO  case reaches {over_back:.2f} mm past the device's back face "
      f"(y {-bb.ymin:.2f} vs {dev_y1:.2f})")
print(f"INFO  case {bb.xlen:.2f} x {bb.ylen:.2f}, {G.H_TOTAL:.2f} mm tall above the device")
print("INFO  header (Samtec HTSW-107-07-T-D): 5.84 mm pins below the body, the same reach as "
      "M5Stack's Cap; short side 2.54 mm leaves ~0.94 mm above the board (the lid's press pad bears on the tips)")
print("FIT OK" if ok else "FIT PROBLEMS")
if __name__ == "__main__":
    sys.exit(0 if ok else 1)
