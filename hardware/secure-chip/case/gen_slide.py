"""Slide-in cover for the secure chip board v2 (CadQuery 2.x).

The snap cover's shape and lettering, but nothing that bends. On the
snap cover, pulling the cover out of the Cardputer swung its tabs open and
left the board behind. Here the board slides in sideways from the right,
into solid grooves along its front, back and left edges, like a cartridge:

  - a ledge under the board along each of those edges (0.3 mm under the
    front edge, where the header sits right behind it; 0.6 under the back
    and left edges) and a lip over the board face, so the board is held
    between them, flat, with no tab to let go;
  - the left end of the groove and a filler in the board's left notch stop
    the board in the right place;
  - two loose pins push down through the roof, through the board's 5 mm
    holes and into the Cardputer's top LEGO holes. They lock the board in
    (it can't slide back out) and take knocks off the header. They are a
    press fit in the roof, so they come out with the cover.

Fitting: slide the board in from the right, header down, until it stops;
push the two pins in; plug the cover into the Cardputer. To get the board
out of the cover, push the pins up from their tips.

Printed roof down, no supports; the pins print head down. Frame and
shared parameters as gen_case.py (board frame: x right, y DOWN from the
parts side; Z above the device's top surface).

Run:  python gen_slide.py   (writes secure-chip-slide*.step/.stl)
"""
import os

import cadquery as cq

import gen_case as G
import gen_cover as S          # the snap cover: outline, lettering, microSD notch

HERE = os.path.dirname(os.path.abspath(__file__))
XY = G.XY

OUTER, OUTER_R, CHAMFER = S.OUTER, S.OUTER_R, S.CHAMFER
Z_TOP, Z_ROOF_IN = S.Z_TOP, S.Z_ROOF_IN          # 9.9, 8.5
Z_BOTTOM = 1.2                                    # walls and ledges end 1.2 above the device

# the groove: the board (Z 2.5..4.1) sits between ledge and lip
GROOVE_PLAY = 0.025                               # above and below the board
Z_LEDGE = G.Z_BOARD - GROOVE_PLAY                 # ledge top
Z_LIP = G.Z_FRONT + GROOVE_PLAY                   # lip underside
EDGE_GAP = 0.1                                    # board edge to groove bottom
# board edges: front y 0.9, back y 16.45, left x 2.0 (right is open)
LEDGE = {"front": 0.3, "back": 0.6, "left": 0.6}  # under the board
LIP = {"front": 0.4, "back": 0.55, "left": 0.3}   # over the board face
FRONT, BACK, LEFT = 0.9, 16.45, 2.0
OPEN = 40.0                                       # everything is cut out to here on the right

NOTCH_FILL = (LEFT - EDGE_GAP, 0.9 + EDGE_GAP, 3.2 - EDGE_GAP, 6.0 - EDGE_GAP)   # in the left notch

# pins
PIN_HEAD_D, PIN_HEAD_H = 6.4, 0.8
PIN_D = 4.9                     # through the roof (press) and the board's 5.0 hole
ROOF_HOLE = 4.85                # 0.05 smaller than the pin: a press fit, so pins stay in the cover
PIN_D_DOWN, PIN_DOWN = G.PEG_D_DOWN, G.PEG_DOWN   # 4.75 into the 4.8 LEGO hole, 4 deep


def rbox(x0, y0, x1, y1, z0, z1, r):
    return S.rbox(x0, y0, x1, y1, z0, z1, r)


def cover():
    x0, y0, x1, y1 = OUTER
    body = rbox(x0, y0, x1, y1, Z_BOTTOM, Z_TOP, OUTER_R).faces(">Z").edges().chamfer(CHAMFER)
    # above the board: inside the lips, up to the roof
    body = body.cut(G.box(LEFT + LIP["left"], FRONT + LIP["front"], OPEN, BACK - LIP["back"],
                          Z_LIP, Z_ROOF_IN))
    # the groove the board slides in
    body = body.cut(G.box(LEFT - EDGE_GAP, FRONT - EDGE_GAP, OPEN, BACK + EDGE_GAP, Z_LEDGE, Z_LIP))
    # under the board: inside the ledges (the header and its body pass here)
    body = body.cut(G.box(LEFT + LEDGE["left"], FRONT + LEDGE["front"], OPEN, BACK - LEDGE["back"],
                          Z_BOTTOM - 1, Z_LEDGE))
    # stop in the left notch
    body = body.union(G.box(*NOTCH_FILL, Z_LEDGE - 0.01, Z_LIP + 0.01))
    # pin holes through the roof
    for (x, y) in G.PEGS:
        body = body.cut(cq.Workplane("XY").center(*XY(x, y)).circle(ROOF_HOLE / 2)
                        .extrude(Z_TOP - Z_ROOF_IN + 2).translate((0, 0, Z_ROOF_IN - 1)))
    body = body.union(S.lettering())
    # microSD corner: open it, and take the front wall back to x 25.9 there
    # (the board's own corner is cut away, so nothing needs holding there,
    # and a thin end of wall would just snap off)
    nx, _ = S.SD_NOTCH
    body = body.cut(G.box(nx, y0 - 1, x1 + 1, FRONT + LIP["front"], -1, Z_TOP + 1))
    return body


def pin(x=0.0, y=0.0):
    """One pin, in place (device frame): head on the roof, tip in the LEGO hole."""
    c = lambda d, z0, z1: (cq.Workplane("XY").center(*XY(x, y)).circle(d / 2)
                           .extrude(z1 - z0).translate((0, 0, z0)))
    head = c(PIN_HEAD_D, Z_TOP, Z_TOP + PIN_HEAD_H).faces(">Z").edges().chamfer(0.3)
    shank = c(PIN_D, G.Z_BOARD - 0.01, Z_TOP + 0.01)
    tip = c(PIN_D_DOWN, -PIN_DOWN, G.Z_BOARD).faces("<Z").chamfer(0.5)
    return head.union(shank).union(tip)


def pins():
    return pin(*G.PEGS[0]).union(pin(*G.PEGS[1]))


def main():
    c = cover()
    for name, s in (("secure-chip-slide", c), ("secure-chip-slide-pin", pin())):
        cq.exporters.export(s, os.path.join(HERE, name + ".step"))
        cq.exporters.export(s, os.path.join(HERE, name + ".stl"), tolerance=0.01, angularTolerance=0.1)
    bb = c.val().BoundingBox()
    print(f"cover {bb.xlen:.2f} x {bb.ylen:.2f} x {bb.zlen:.2f}")


if __name__ == "__main__":
    main()
