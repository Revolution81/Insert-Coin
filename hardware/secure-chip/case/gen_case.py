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


OUTLINE = _from_board("OUTLINE")
PEGS = _from_board("PEGS")
PEG_HOLE = _from_board("PEG_HOLE")

# ---------------------------------------------------------------- settings
# MEASURE: check these against your parts and printer before a final print.
HEADER_BODY_H = 2.5       # male header's plastic body height = floor thickness
BOARD_T = 1.6             # PCB thickness
PARTS_CLEAR = 2.4         # room above the board: SOIC 1.75 + header pin ends trimmed to <= 2
GAP = 0.3                 # board edge to wall, all round
WALL = 1.2                # tray wall
ROOF = 1.2                # lid roof
LID_GAP = 0.15            # lid plug to wall, per side
RING = 0.7                # lid plug ring thickness
RING_DROP = 1.3           # how far the ring reaches down from the roof
SNAP = 0.35               # snap bead height (into the wall groove)
PEG_DOWN = 4.0            # peg depth into the device's LEGO hole (8 deep)
PEG_D_DOWN = 4.75         # LEGO hole is 4.8: snug; sand or scale if too tight
PEG_D_UP = 4.6            # through the board's 5.0 hole
TUBE_IN, TUBE_OUT = 2.4, 2.85   # radii of the press tubes round each peg
HEADER_BODY = (5.34, 1.33, 23.12, 6.41)   # x0, y0, x1, y1 of the 2x7 body (board frame)
BODY_GAP = 0.3
# Vent slots on the top edge the case would sit over (device X centre, Y range;
# measured from M5Stack's product photo, not in the CAD model): one from each
# group of four. The tray keeps them open with a channel under its floor.
VENTS_DEVICE = [(54.4, 13.1, 15.8), (29.9, 13.1, 15.8)]
VENT_W = 0.8
VENTS = [(56.27 - x, y0 - 5.98, y1 - 5.98) for (x, y0, y1) in VENTS_DEVICE]   # board frame
CHANNEL_H = 1.0           # channel height under the floor (floor stays 1.5 thick there)

Z_BOARD = HEADER_BODY_H                  # board's back face
Z_FRONT = Z_BOARD + BOARD_T              # board's parts face
Z_TOP = Z_FRONT + PARTS_CLEAR            # top of the walls = underside of the roof
H_TOTAL = Z_TOP + ROOF


def XY(x, y):
    return (x, -y)


def outline(offset):
    """The board outline grown by offset (mm), as a closed wire on XY."""
    w = cq.Workplane("XY").polyline([XY(*p) for p in OUTLINE]).close()
    return w.offset2D(offset, kind="intersection") if offset else w


def slab(offset, z0, z1):
    return outline(offset).extrude(z1 - z0).translate((0, 0, z0))


def tray():
    body = slab(GAP + WALL, 0, Z_TOP)
    body = body.cut(slab(GAP, Z_BOARD, Z_TOP + 1))                     # board pocket
    x0, y0, x1, y1 = HEADER_BODY
    cut = (cq.Workplane("XY").center((x0 + x1) / 2, -(y0 + y1) / 2)
           .rect(x1 - x0 + 2 * BODY_GAP, y1 - y0 + 2 * BODY_GAP).extrude(Z_BOARD + 0.01)
           .translate((0, 0, -0.005)))
    body = body.cut(cut)                                               # header body on the device
    # groove for the lid's snap beads, all round the inside of the walls
    zg = Z_TOP - RING_DROP / 2
    groove = slab(GAP + SNAP + 0.1, zg - 0.45, zg + 0.45).cut(slab(GAP - 0.01, zg - 1, zg + 1))
    body = body.cut(groove)
    # air channels from each covered vent slot out through the side wall
    lo, hi = min(p[0] for p in OUTLINE), max(p[0] for p in OUTLINE)
    for (x, y0, y1) in VENTS:
        out = lo - GAP - WALL - 1 if x < (lo + hi) / 2 else hi + GAP + WALL + 1
        xa, xb = sorted((out, x + (0.9 if x < (lo + hi) / 2 else -0.9)))
        body = body.cut(cq.Workplane("XY").center((xa + xb) / 2, -(y0 + y1) / 2)
                        .rect(xb - xa, y1 - y0 + 0.6).extrude(CHANNEL_H + 0.01).translate((0, 0, -0.01)))
    for (x, y) in PEGS:
        down = (cq.Workplane("XY").center(*XY(x, y)).circle(PEG_D_DOWN / 2).extrude(PEG_DOWN)
                .translate((0, 0, -PEG_DOWN)).faces("<Z").chamfer(0.5))
        up = (cq.Workplane("XY").center(*XY(x, y)).circle(PEG_D_UP / 2)
              .extrude(BOARD_T + 0.4).translate((0, 0, Z_BOARD)).faces(">Z").chamfer(0.3))
        body = body.union(down).union(up)
    return body


def lid():
    roof = slab(GAP + WALL, Z_TOP, H_TOTAL)
    ring = slab(GAP - LID_GAP, Z_TOP - RING_DROP, Z_TOP).cut(
        slab(GAP - LID_GAP - RING, Z_TOP - RING_DROP - 1, Z_TOP + 1))
    zg = Z_TOP - RING_DROP / 2
    # the bead: flat on top (holds the lid in), a 45-degree ramp underneath
    # (three steps) so it slides into the walls and prints without support
    part = roof.union(ring)
    for frac, z0 in ((1.0, zg - 0.12), (2 / 3, zg - 0.24), (1 / 3, zg - 0.36)):
        step = slab(GAP - LID_GAP + SNAP * frac, z0, zg + 0.3).cut(slab(GAP - LID_GAP - 0.01, zg - 1, zg + 1))
        part = part.union(step)
    # cut the ring and bead at the middle of each long side so they can flex
    for x in (14.2,):
        for y in (OUTLINE[0][1], OUTLINE[-1][1]):
            part = part.cut(cq.Workplane("XY").center(*XY(x, y)).rect(1.2, 4).extrude(RING_DROP + 0.01)
                            .translate((0, 0, Z_TOP - RING_DROP - 0.005)))
    for (x, y) in PEGS:
        tube = (cq.Workplane("XY").center(*XY(x, y)).circle(TUBE_OUT).circle(TUBE_IN)
                .extrude(Z_TOP - Z_FRONT).translate((0, 0, Z_FRONT)))
        part = part.union(tube)
    # markings on top: the arrow points at the keyboard (the screen side)
    top = cq.Workplane("XY").workplane(offset=H_TOTAL)
    part = part.cut(top.center(14.2, -4.6).text("▲ KEYS", 2.0, -0.4, font="DejaVu Sans", kind="bold"))
    part = part.cut(top.center(14.2, -10.4).text("INSERT COIN", 2.4, -0.4, font="DejaVu Sans", kind="bold"))
    # thumbnail notch on the bottom (back-of-device) edge to prise the lid off
    nx, ny = 14.2, OUTLINE[-1][1] + GAP + WALL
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
