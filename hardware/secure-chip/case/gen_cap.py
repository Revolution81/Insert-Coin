"""One-piece cap for the secure chip board v2 (CadQuery 2.x).

The owner liked a one-piece cap (another model's design, 17 Dec) better
than the two-part tray and lid, but that file was mirrored for this board
and its thin clip arms snapped. This is the same idea, built around the
real board in the same frame and checked by check_cap.py against the same
board, parts and device models as the tray and lid:

  - walls all round the board, from the Cardputer's top surface up to a
    roof, so the header is hidden and the cap sits flat on the device
    (it can't sit skew when the header pushes up);
  - no clip arms: the board is held by a snug pocket with six small
    crush ribs, and by the two pegs through its 5 mm holes. Nothing bends,
    so nothing snaps;
  - the pegs go on down into the top LEGO holes, so knocks go into the
    Cardputer's body, not the header's solder joints;
  - two posts beside the header and a collar round each peg press the
    board, and with it the header, down;
  - grip ridges on the left and right faces, "INSERT COIN" on the front.

Printed roof down: walls, ribs, posts and pegs all grow straight up, no
supports. Frame and shared parameters as gen_case.py (board frame, y down;
Z above the device's top surface; CadQuery Y = -y).

Run:  python gen_cap.py   (writes secure-chip-cap.step/.stl and -print.stl)
"""
import os

import cadquery as cq

import gen_case as G

HERE = os.path.dirname(os.path.abspath(__file__))
XY = G.XY

# ---------------------------------------------------------------- settings
# MEASURE: a first print is a test. Loose on the board: raise RIB_BITE by
# 0.05. Hard to push on: lower it, or scrape the ribs with a knife.
CAP_GAP = 0.10            # board edge to wall
CAP_WALL = 1.3
CAP_ROOF = 1.4
RIB_R = 0.35              # crush ribs: radius of the round
RIB_BITE = 0.10           # how far each rib reaches past the board edge
RIBS = [("y", 9.0, 0.9), ("y", 19.0, 0.9),       # (axis, x, edge y) front edge
        ("y", 9.0, 16.45), ("y", 19.0, 16.45),   # back edge
        ("x", 2.0, 12.0), ("x", 26.3, 12.0)]     # (axis, edge x, y) left, right
POSTS = [(3.4, 2.3, 4.6, 4.3),                   # x0, y0, x1, y1: left of the header
         (23.4, 2.3, 24.6, 3.5)]                 # right of it (clear of the corner cut)
COLLAR_D = 5.8            # round each peg, roof to board face (clear of C2)
PRESS = 0.08              # posts and collars reach this far past the board face
PEG_D_THRU = 4.85         # through the board's 5.0 hole
LETTERS = "INSERT COIN"
LETTER_H = 2.6
LETTER_OUT = 0.4

Z_BOARD, Z_FRONT = G.Z_BOARD, G.Z_FRONT
Z_ROOF = Z_FRONT + 1.75 + 0.6                    # SOIC 1.75 + 0.6 room
H = Z_ROOF + CAP_ROOF                            # height above the device


def cyl(x, y, d, z0, z1):
    return cq.Workplane("XY").center(*XY(x, y)).circle(d / 2).extrude(z1 - z0).translate((0, 0, z0))


def rib(axis, a, b):
    """A crush rib: a round reaching RIB_BITE past the board edge (with a
    lead-in at the bottom, where the board comes in), rooted in the wall."""
    inward = (1 if b < 8 else -1) if axis == "y" else (1 if a < 14 else -1)
    edge = b if axis == "y" else a
    c = edge + inward * (RIB_BITE - RIB_R)              # centre of the round
    lo, hi = sorted((c, edge - inward * (CAP_GAP + 0.3)))
    z0, z1 = Z_BOARD - 0.4, Z_ROOF + 0.01
    if axis == "y":
        rnd = cyl(a, c, 2 * RIB_R, z0, z1)
        root = G.box(a - RIB_R, lo, a + RIB_R, hi, z0, z1)
    else:
        rnd = cyl(c, b, 2 * RIB_R, z0, z1)
        root = G.box(lo, b - RIB_R, hi, b + RIB_R, z0, z1)
    return rnd.faces("<Z").chamfer(0.3).union(root)


def cap():
    body = G.outline(CAP_GAP + CAP_WALL).extrude(H)
    body = body.cut(G.outline(CAP_GAP).extrude(Z_ROOF + 0.01).translate((0, 0, -0.01)))  # pocket
    # air: a notch through the bottom of the wall over each vent slot
    lo, hi = min(p[0] for p in G.CASE_OUTLINE), max(p[0] for p in G.CASE_OUTLINE)
    for (x, y0, y1) in G.VENTS:
        xa, xb = (lo - 4, x + 0.9) if x < (lo + hi) / 2 else (x - 0.9, hi + 4)
        body = body.cut(G.box(xa, y0 - 0.3, xb, y1 + 0.3, -0.01, G.CHANNEL_H))
    for r in RIBS:
        body = body.union(rib(*r))
    for (x0, y0, x1, y1) in POSTS:
        body = body.union(G.box(x0, y0, x1, y1, Z_FRONT - PRESS, Z_ROOF + 0.01))
    # pegs: collar (roof to board face), through the board, down into the LEGO hole
    for (x, y) in G.PEGS:
        collar = cyl(x, y, COLLAR_D, Z_FRONT - PRESS, Z_ROOF + 0.01)
        thru = cyl(x, y, PEG_D_THRU, Z_BOARD - 0.01, Z_FRONT + 0.01)
        down = cyl(x, y, G.PEG_D_DOWN, -G.PEG_DOWN, Z_BOARD).faces("<Z").chamfer(0.5)
        body = body.union(collar).union(thru).union(down)
    # grip ridges on the left and right faces, above the vent notches
    for out, face in ((-1, lo - CAP_GAP - CAP_WALL), (1, hi + CAP_GAP + CAP_WALL)):
        for z in (2.0, 3.6, 5.2, 6.8):
            prof = [(face - out * 0.2, z - 0.45), (face + out * 0.45, z), (face - out * 0.2, z + 0.45)]
            r = cq.Workplane("XZ").polyline(prof).close().extrude(11.0)
            bb = r.val().BoundingBox()
            body = body.union(r.translate((0, -4.0 - bb.ymax, 0)))      # board y 4..15
    # raised lettering on the front face (the screen side)
    front = min(p[1] for p in G.CASE_OUTLINE) - CAP_GAP - CAP_WALL
    try:
        t = cq.Workplane("XZ").text(LETTERS, LETTER_H, LETTER_OUT, kind="bold",
                                    halign="center", valign="center")
        # the XZ plane faces -Y (the back); turn it to face +Y, the front,
        # or the letters read backwards there (caught in the render, 17 Dec)
        t = t.rotate((0, 0, 0), (0, 0, 1), 180)
        bb = t.val().BoundingBox()
        # front face: x from the outline's left to the corner cut, centre 13.15
        t = t.translate((13.15 - (bb.xmin + bb.xmax) / 2, -front - bb.ymin - 0.001,
                         H / 2 + 0.5 - (bb.zmin + bb.zmax) / 2))
        bb = t.val().BoundingBox()
        print(f"lettering x {bb.xmin:.2f}..{bb.xmax:.2f}, z {bb.zmin:.2f}..{bb.zmax:.2f}, "
              f"stands out to y {-bb.ymax:.2f} (face {front:.2f})")
        body = body.union(t)
    except Exception as e:      # no font: the cap is fine without letters
        print("lettering skipped:", e)
    return body


def main():
    c = cap()
    cq.exporters.export(c, os.path.join(HERE, "secure-chip-cap.step"))
    cq.exporters.export(c, os.path.join(HERE, "secure-chip-cap.stl"), tolerance=0.01, angularTolerance=0.1)
    p = c.rotate((0, 0, 0), (1, 0, 0), 180)
    bb = p.val().BoundingBox()
    p = p.translate((0, 0, -bb.zmin))
    cq.exporters.export(p, os.path.join(HERE, "secure-chip-cap-print.stl"), tolerance=0.01, angularTolerance=0.1)
    bb = c.val().BoundingBox()
    print(f"cap {bb.xlen:.2f} x {bb.ylen:.2f}, {H:.2f} tall (+{G.PEG_DOWN} peg below)")


if __name__ == "__main__":
    main()
