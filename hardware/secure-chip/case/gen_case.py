"""Snap-together case for the secure chip board v2 (CadQuery 2.x).

Two printed parts:
  - TRAY: a 2.5 mm floor that sits on the Cardputer Zero's top edge, with an
    opening for the header's plastic body, walls round the board, and two
    pegs. Each peg goes down into one of the top LEGO holes and up through
    the board's 5 mm hole, so the case, the board and the header pins are
    all lined up by the same two holes.
  - LID: drops inside the walls and snaps into a groove in them. Two tubes
    under it press the board down round the peg holes (the only places with
    no parts), so the board can't lift when the plug is pulled.

Frame: board coordinates from gen_pcb.py (mm, x right, y DOWN, seen from
the parts side, keyboard side at the top). Z is height above the device's
top surface. CadQuery's Y is -y, so the model reads the right way round
from above.

Run:  python gen_case.py   (writes STEP + STL for both parts into this folder)
"""
import ast
import os

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))


def _from_board(name):
    """Read a constant (OUTLINE, PEGS, PEG_HOLE) from ../gen_pcb.py, so the
    case always follows the board."""
    tree = ast.parse(open(os.path.join(HERE, "..", "gen_pcb.py")).read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


OUTLINE = _from_board("OUTLINE")              # the board itself (with the tab notches)
CASE_OUTLINE = _from_board("CASE_OUTLINE")    # what the case follows
TABS = _from_board("TABS")
PEGS = _from_board("PEGS")
PEG_HOLE = _from_board("PEG_HOLE")

# ---------------------------------------------------------------- settings
# MEASURE: check these against your parts and printer before a final print.
HEADER_BODY_H = 2.5       # male header's plastic body height = floor thickness
BOARD_T = 1.6             # PCB thickness
PARTS_CLEAR = 2.4         # room above the board: SOIC 1.75 + header pin ends trimmed to <= 2
GAP = 0.15                # board edge to wall, all round (0.3 on test print 3:
                          # the board could shift; 15 Dec)
WALL = 1.2                # tray wall
ROOF = 1.2                # lid roof
LID_GAP = 0.08            # lid's locating ribs to the wall, per side (0.15: loose)
RIB = 0.6                 # locating rib thickness (front and back edges only)
RIB_DROP = 1.0            # how far the ribs reach down from the roof
# The snap: two tabs hang from the lid's left and right edges, down past the
# board (through its notches) to just above the floor. A bead on each clicks
# into a window in the tray's side wall. Long, thin tabs flex instead of
# shearing. The bead has a 45-degree lead-in underneath and a steep hook on
# top that sits a hair above the window's top edge, so the hook pulls the lid
# down onto the walls (test print 2: a 45-degree top and 0.1 mm of play left
# the lid loose). To open, press the beads in through the windows; it still
# comes apart and clicks back as often as you like.
TAB_T = 0.55              # tab thickness (0.7 with a 0.35 bead snapped off twice,
                          # 16 Dec: too stiff for PLA bent across its layers)
TAB_CLR = 0.1             # tab to wall
SNAP = 0.40               # bead height: 0.30 mm of it reaches past the wall face
                          # (0.25 on test print 3: lid too loose; 0.35: tabs broke)
BEAD_Z = (2.6, 2.95, 3.35, 3.45)   # bead: 45-degree lead-in, flat, steep hook (z);
                          # 0.4 lower than before, so the tab is longer and bends
                          # more gently (~1.6% strain at full bend, was ~3%)
WINDOW_TOP = 3.38         # the hook's ramp meets this edge: a small pull-down
PEG_DOWN = 4.0            # peg depth into the device's LEGO hole (8 deep)
PEG_D_DOWN = 4.75         # LEGO hole is 4.8: snug; sand or scale if too tight
PEG_D_UP = 4.85           # through the board's 5.0 hole (4.6 let the board slide)
TUBE_IN, TUBE_OUT = 2.4, 2.85   # radii of the press tubes round each peg
HEADER_BODY = (5.34, 1.33, 23.12, 6.41)   # x0, y0, x1, y1 of the 2x7 body (board frame)
BODY_GAP = 0.15           # header body to the floor's opening: the floor holds the
                          # header's body so the pins can't rock (0.3: loose)
# Vent slots on the top edge the case would sit over (device X centre, Y range;
# measured from M5Stack's product photo, not in the CAD model): one from each
# group of four. The tray keeps them open with a channel under its floor.
VENTS_DEVICE = [(54.4, 13.1, 15.8), (29.9, 13.1, 15.8)]
VENT_W = 0.8
VENTS = [(56.27 - x, y0 - 5.98, y1 - 5.98) for (x, y0, y1) in VENTS_DEVICE]   # board frame
CHANNEL_H = 1.0           # channel height under the floor (floor stays 1.5 thick there)
# Header press: a flat pad under the lid that bears on the tips of the 14
# header pins. Plugging the case into the device pushes the header up; with
# only the two tubes (at the far end of the board) the board tipped up at
# the header and the lid sat crooked (16 Dec). The pad holds the header
# itself down, right where the push comes from.
PIN_TIP = 0.94            # pin tips above the board face: 2.54 short side - 1.6 board
                          # MEASURE yours: if a tip stands higher (a pin not fully
                          # seated, a solder blob), raise this or file the tip down
HEADER_PRELOAD = 0.12     # how far the pad reaches past the tips
PRESS_PAD = (5.4, 1.45, 23.0, 6.3)   # x0, y0, x1, y1: over both rows of pins
TUBE_PRELOAD = 0.12       # press tubes reach this far past the board face: the lid
                          # squeezes the board onto the floor (0 let it rattle)
# Grip ridges on the tray's left and right faces (where you pinch it to pull
# it off the device): horizontal, across the pull. They stop short of each
# side's snap window (so the beads can still be pressed in) and start above
# the vent channels' exits.
GRIP_Y = {"L": (6.2, 15.9), "R": (8.7, 15.9)}   # board-frame y range per side
GRIP_Z = (1.6, 3.0, 4.4, 5.8)   # ridge centres above the device
GRIP_W, GRIP_OUT = 0.9, 0.45    # ridge base and reach: 45 degrees, prints without supports

Z_BOARD = HEADER_BODY_H                  # board's back face
Z_FRONT = Z_BOARD + BOARD_T              # board's parts face
Z_TOP = Z_FRONT + PARTS_CLEAR            # top of the walls = underside of the roof
H_TOTAL = Z_TOP + ROOF


def XY(x, y):
    return (x, -y)


def outline(offset, pts=None):
    """The case outline (or pts) grown by offset (mm), as a closed wire on XY."""
    w = cq.Workplane("XY").polyline([XY(*p) for p in (pts or CASE_OUTLINE)]).close()
    return w.offset2D(offset, kind="intersection") if offset else w


def slab(offset, z0, z1):
    return outline(offset).extrude(z1 - z0).translate((0, 0, z0))


def board_slab(z0, z1):
    return outline(0, OUTLINE).extrude(z1 - z0).translate((0, 0, z0))


def box(x0, y0, x1, y1, z0, z1):
    """An axis-aligned box from board-frame corners."""
    return (cq.Workplane("XY").center((x0 + x1) / 2, -(y0 + y1) / 2)
            .rect(abs(x1 - x0), abs(y1 - y0)).extrude(z1 - z0).translate((0, 0, z0)))


def tab_x(side):
    """(wall's inner face, tab's outer face, tab's inner face, outward sign)."""
    xs = [p[0] for p in CASE_OUTLINE]
    if side == "L":
        wall = min(xs) - GAP
        return wall, wall + TAB_CLR, wall + TAB_CLR + TAB_T, -1
    wall = max(xs) + GAP
    return wall, wall - TAB_CLR, wall - TAB_CLR - TAB_T, 1


def tray():
    body = slab(GAP + WALL, 0, Z_TOP)
    body = body.cut(slab(GAP, Z_BOARD, Z_TOP + 1))                     # board pocket
    x0, y0, x1, y1 = HEADER_BODY
    cut = (cq.Workplane("XY").center((x0 + x1) / 2, -(y0 + y1) / 2)
           .rect(x1 - x0 + 2 * BODY_GAP, y1 - y0 + 2 * BODY_GAP).extrude(Z_BOARD + 0.01)
           .translate((0, 0, -0.005)))
    body = body.cut(cut)                                               # header body on the device
    # a window through each side wall for the lid's snap bead
    for side, y0, y1 in TABS:
        wall, _, _, out = tab_x(side)
        xa, xb = sorted((wall - out * 0.05, wall + out * (WALL + 0.5)))
        body = body.cut(box(xa, y0 - 0.3, xb, y1 + 0.3, BEAD_Z[0] - 0.1, WINDOW_TOP))
    # air channels from each covered vent slot out through the side wall
    lo, hi = min(p[0] for p in CASE_OUTLINE), max(p[0] for p in CASE_OUTLINE)
    for (x, y0, y1) in VENTS:
        out = lo - GAP - WALL - 1 if x < (lo + hi) / 2 else hi + GAP + WALL + 1
        xa, xb = sorted((out, x + (0.9 if x < (lo + hi) / 2 else -0.9)))
        body = body.cut(cq.Workplane("XY").center((xa + xb) / 2, -(y0 + y1) / 2)
                        .rect(xb - xa, y1 - y0 + 0.6).extrude(CHANNEL_H + 0.01).translate((0, 0, -0.01)))
    for (x, y) in PEGS:
        down = (cq.Workplane("XY").center(*XY(x, y)).circle(PEG_D_DOWN / 2).extrude(PEG_DOWN)
                .translate((0, 0, -PEG_DOWN)).faces("<Z").chamfer(0.5))
        # up through the board, ending 0.2 below its face so the lid's
        # press tube can never land on it
        up = (cq.Workplane("XY").center(*XY(x, y)).circle(PEG_D_UP / 2)
              .extrude(BOARD_T - 0.2).translate((0, 0, Z_BOARD)).faces(">Z").chamfer(0.3))
        body = body.union(down).union(up)
    # grip ridges, triangular so they print without supports
    for side in ("L", "R"):
        wall, _, _, out = tab_x(side)
        face = wall + out * WALL
        ya, yb = GRIP_Y[side]
        for z in GRIP_Z:
            prof = [(face - out * 0.2, z - GRIP_W / 2), (face + out * GRIP_OUT, z),
                    (face - out * 0.2, z + GRIP_W / 2)]
            r = (cq.Workplane("XZ").polyline(prof).close().extrude(yb - ya))
            bb = r.val().BoundingBox()
            r = r.translate((0, -ya - bb.ymax, 0))       # board y ya..yb -> CadQuery -ya..-yb
            body = body.union(r)
    return body


def lid():
    roof = slab(GAP + WALL, Z_TOP, H_TOTAL)
    # locating ribs along the front and back edges (no snap, no interference)
    band = slab(GAP - LID_GAP, Z_TOP - RIB_DROP, Z_TOP).cut(
        slab(GAP - LID_GAP - RIB, Z_TOP - RIB_DROP - 1, Z_TOP + 1))
    ys = [p[1] for p in CASE_OUTLINE]
    strips = box(3.0, min(ys) - 2, 23.5, min(ys) + 1.0, 0, 20).union(
        box(3.0, max(ys) - 1.0, 25.5, max(ys) + 2, 0, 20))
    part = roof.union(band.intersect(strips))
    # the two snap tabs
    for side, y0, y1 in TABS:
        _, outer, inner, out = tab_x(side)
        xa, xb = sorted((outer, inner))
        part = part.union(box(xa, y0, xb, y1, Z_BOARD + 0.3, Z_TOP + 0.01))
        z0, z1, z2, z3 = BEAD_Z
        prof = [(outer, z0), (outer + out * SNAP, z1), (outer + out * SNAP, z2), (outer, z3),
                (outer - out * 0.2, z3), (outer - out * 0.2, z0)]
        bead = (cq.Workplane("XZ").polyline(prof).close().extrude(y1 - y0))
        bb = bead.val().BoundingBox()
        bead = bead.translate((0, -y0 - bb.ymax, 0))        # board y0..y1 -> CadQuery -y0..-y1
        part = part.union(bead)
    for (x, y) in PEGS:
        tube = (cq.Workplane("XY").center(*XY(x, y)).circle(TUBE_OUT).circle(TUBE_IN)
                .extrude(Z_TOP - Z_FRONT + TUBE_PRELOAD)
                .translate((0, 0, Z_FRONT - TUBE_PRELOAD)))
        part = part.union(tube)
    # the header press pad
    x0, y0, x1, y1 = PRESS_PAD
    part = part.union(box(x0, y0, x1, y1, Z_FRONT + PIN_TIP - HEADER_PRELOAD, Z_TOP + 0.01))
    # markings on top: the arrow points at the keyboard (the screen side)
    top = cq.Workplane("XY").workplane(offset=H_TOTAL)
    # big and deep enough to survive being the first layer on the plate
    part = part.cut(top.center(14.2, -4.5).text("▲ KEYS", 2.6, -0.6, font="DejaVu Sans", kind="bold"))
    part = part.cut(top.center(14.2, -10.9).text("INSERT COIN", 3.0, -0.6, font="DejaVu Sans", kind="bold"))
    # thumbnail notch on the bottom (back-of-device) edge to prise the lid off
    nx, ny = 14.2, CASE_OUTLINE[-1][1] + GAP + WALL
    part = part.cut(cq.Workplane("XY").center(*XY(nx, ny)).rect(5.0, 1.6).extrude(0.8)
                    .translate((0, 0, Z_TOP - 0.01)))
    return part


def main():
    t, lid_ = tray(), lid()
    for name, shape in (("tray", t), ("lid", lid_)):
        cq.exporters.export(shape, os.path.join(HERE, f"secure-chip-case-{name}.step"))
        cq.exporters.export(shape, os.path.join(HERE, f"secure-chip-case-{name}.stl"),
                            tolerance=0.02, angularTolerance=0.1)
    # print orientation: tray as is (pegs need supports or a brim: see README);
    # lid upside down, roof on the bed
    cq.exporters.export(lid_.rotate((0, 0, 0), (1, 0, 0), 180),
                        os.path.join(HERE, "secure-chip-case-lid-print.stl"),
                        tolerance=0.02, angularTolerance=0.1)
    bb = t.union(lid_).val().BoundingBox()
    print(f"case {bb.xlen:.2f} x {bb.ylen:.2f} mm, {H_TOTAL:.2f} mm above the device "
          f"(+{PEG_DOWN} peg below)")
    return t, lid_


if __name__ == "__main__":
    main()
