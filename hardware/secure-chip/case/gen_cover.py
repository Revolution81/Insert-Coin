"""Snap cover for the secure chip board v2 (CadQuery 2.x).

The owner's favourite design: a one-piece snap cover first drawn by
ChatGPT (InsertCoin-GPIOFront-P1S.3mf, 17 Dec). Its shape is kept: 27.3 x
18.55 mm, 1.4 mm roof with a 0.4 mm chamfer, 1.2 mm walls ending at the
board's back face, four posts on the board face, two fillers in the board's
edge notches, raised "Keys" + arrow on the keyboard side and "Insert Coin"
on the back, and a snap tab on each side that hooks under the board.

What changed, and why:
  - The original file was a mirror image of the board (its notch fillers
    and tabs sat on the wrong sides). Here every feature is placed in the
    board's own frame (gen_case.py: x right, y DOWN from the parts side,
    Z above the device), so it can't come out mirrored.
  - Stronger tabs. The originals snapped at the root: 0.86 mm thick, 3.85
    wide, a square inside corner at the roof, and a 0.46 mm hook, which
    bent them about 1.5% (across the print layers, PLA's weak direction)
    with the square corner making it worse. Now: 5.4 mm wide, 0.9 mm at
    the root tapering to 0.55 at the hook, 0.8 mm longer (they hang from
    inside the roof, freed by a round-topped groove behind them, with
    0.6 mm of roof left above), round-ended slots, and a 0.35 mm hook.
    They bend less than half as far (check_cover.py prints the figures).
    The hook's catch is flat, so it locks the board in however soft the
    tab is.
  - Pegs: down through the board's 5 mm holes into the top LEGO holes, with
    a collar round each pressing the board face.
  - The corner over the microSD slot is notched, like the board's corner.

Printed roof down, no supports.

Run:  python gen_cover.py   (writes secure-chip-cover.step/.stl and -print.stl)
"""
import os

import cadquery as cq

import gen_case as G

HERE = os.path.dirname(os.path.abspath(__file__))
XY = G.XY

# ---------------------------------------------------------------- shape (board frame)
OUTER = (0.5, -0.6, 27.8, 17.95)      # x0, y0, x1, y1
OUTER_R = 2.05
CHAMFER = 0.4                         # roof's top edge
WALL = 1.2
POCKET_R = 0.85
Z_BOARD, Z_FRONT = G.Z_BOARD, G.Z_FRONT          # 2.5, 4.1
Z_ROOF_IN = 8.5                       # underside of the roof (4.4 mm over the board face)
Z_TOP = 9.9                           # 1.4 mm roof
MID_X = (OUTER[0] + OUTER[2]) / 2     # 14.15: the cover is symmetric about this x

FILLERS = [(1.65, 2.33, 2.85, 5.33), (25.45, 4.22, 26.65, 8.0)]      # in the edge notches
POSTS = [(3.6, 1.5, 4.86, 4.2), (23.62, 2.56, 24.7, 5.0),           # beside the header
         (2.3, 14.7, 3.85, 16.17), (24.45, 14.7, 26.0, 16.17)]      # back corners
POST_R = 0.21

# microSD slot (device top, in front of the board's right corner): keep it open
SD_NOTCH = (25.9, 0.45)               # cut the cover where x > 25.9 and y < 0.45

# ---------------------------------------------------------------- tabs
TAB_Y = {"L": (6.3, 15.6),             # along each side edge: as wide as the board's solid
         "R": (8.8, 15.6)}             # edge allows (left notch ends at y 6.0, right at 8.5)
SLOT = 0.7                            # slot width either side of a tab
TAB_T_ROOT = 0.9                      # thickness at the roof
TAB_T_TIP = 0.55                      # thickness at the hook
TAB_ROOT_Z = 9.3                      # the tab hangs from here: a groove behind it frees it
GROOVE = 0.5                          # up into the roof (0.6 mm of roof left above), longer = gentler
TAB_BOTTOM = 1.0                      # tab's lower end (Z), 1.0 above the device
CATCH = 0.6                           # hook reaches this far under the board edge (0.35 first print: too easy to pull out)
HOOK_TOP = Z_BOARD - 0.05             # catch face, just under the board's back face
HOOK_FLAT = 0.35                      # flat height of the hook before its lead-in

# ---------------------------------------------------------------- pegs
COLLAR_D = 5.8
PEG_D_THRU = 4.8           # core through the board's 5.0 hole, with:
RIBS = 4                   # crush ribs that grip the hole's edge, so the board stays in the
RIB_D = 5.2                # cover when you pull the cover out of the Cardputer (the tabs alone
RIB_W = 0.5                # swing open when pulled). 0.1 mm bite each side; full height from
RIB_LEAD = 0.5             # 0.5 above the board's back face, tapered below that to lead in
PEG_D_DOWN, PEG_DOWN = G.PEG_D_DOWN, G.PEG_DOWN  # 4.75 into the 4.8 LEGO hole, 4 deep

# ---------------------------------------------------------------- lettering
FONT = "/usr/share/fonts/truetype/google-fonts/ofl/anton/Anton-Regular.ttf"
LETTER_H = 3.6                        # height of the capitals
LETTER_OUT = 0.28
LETTER_Z = 5.9                        # centre height


def rbox(x0, y0, x1, y1, z0, z1, r):
    b = G.box(x0, y0, x1, y1, z0, z1)
    return b.edges("|Z").fillet(r) if r else b


def mx(x):
    """Mirror an x across the cover's centre line (left side -> right side)."""
    return 2 * MID_X - x


def tab(side):
    """One snap tab, as a side profile (x, Z) swept along TAB_Y. Left side
    is drawn; the right is its mirror."""
    wall_out, wall_in = OUTER[0], OUTER[0] + WALL               # 0.5, 1.7
    edge = 2.0                                                   # board's left edge
    hook = edge + CATCH
    flat_bot = HOOK_TOP - HOOK_FLAT
    lead_bot = flat_bot - (hook - wall_in)                       # 45-degree lead-in
    prof = [(wall_in - TAB_T_ROOT, TAB_ROOT_Z + 0.01),           # outer face at the root
            (wall_in - TAB_T_TIP, TAB_BOTTOM),                   # outer face at the bottom
            (wall_in, TAB_BOTTOM), (wall_in, lead_bot),
            (hook, flat_bot), (hook, HOOK_TOP), (wall_in, HOOK_TOP),
            (wall_in, TAB_ROOT_Z + 0.01)]
    if side == "R":
        prof = [(mx(x), z) for x, z in reversed(prof)]
    y0, y1 = TAB_Y[side]
    t = cq.Workplane("XZ").polyline(prof).close().extrude(y1 - y0)
    bb = t.val().BoundingBox()
    t = t.translate((0, -y0 - bb.ymax, 0))                       # board y y0..y1
    return t


def slots(side):
    """The two slots that free a tab from the wall, with round ends at the roof."""
    TY = TAB_Y[side]
    x0, x1 = OUTER[0] - 0.1, OUTER[0] + WALL + 0.05
    if side == "R":
        x0, x1 = mx(x1), mx(x0)
    out = None
    r = SLOT / 2
    for ya, yb in ((TY[0] - SLOT, TY[0]), (TY[1], TY[1] + SLOT)):
        s = G.box(x0, ya, x1, yb, TAB_BOTTOM - 1, TAB_ROOT_Z - r)
        end = (cq.Workplane("YZ").center(-(ya + yb) / 2, TAB_ROOT_Z - r).circle(r)
               .extrude(x1 - x0).translate((x0, 0, 0)))
        s = s.union(end)
        out = s if out is None else out.union(s)
    # the wall between them goes (the tab replaces it), and a groove up into
    # the roof behind the tab, round-topped, frees it up to TAB_ROOT_Z
    out = out.union(G.box(x0, TY[0] - 0.01, x1, TY[1] + 0.01, TAB_BOTTOM - 1, TAB_ROOT_Z))
    w = OUTER[0] + WALL                                          # 1.7, the tab's inner face
    g0, g1 = (w, w + GROOVE) if side == "L" else (mx(w) - GROOVE, mx(w))
    rg = GROOVE / 2
    groove = G.box(g0, TY[0], g1, TY[1], Z_ROOF_IN - 0.01, TAB_ROOT_Z - rg)
    top = (cq.Workplane("XZ").center((g0 + g1) / 2, TAB_ROOT_Z - rg).circle(rg)
           .extrude(TY[1] - TY[0]))
    bb = top.val().BoundingBox()
    return out.union(groove).union(top.translate((0, -TY[0] - bb.ymax, 0)))


def arrow(h):
    """A down arrow, h tall, as a closed polyline on the XZ workplane."""
    w, s = 0.95 * h, 0.36 * h            # head width, shaft width
    head = 0.55 * h
    return [(-s / 2, h / 2), (s / 2, h / 2), (s / 2, -h / 2 + head), (w / 2, -h / 2 + head),
            (0, -h / 2), (-w / 2, -h / 2 + head), (-s / 2, -h / 2 + head)]


def words(text, with_arrow=False):
    kw = dict(halign="left", valign="bottom")
    if os.path.exists(FONT):
        kw["fontPath"] = FONT
    else:
        kw["kind"] = "bold"
    t = cq.Workplane("XZ").text(text, 1.0, LETTER_OUT, **kw)
    # scale so the capitals are LETTER_H tall (cap height of the first letter)
    first = cq.Workplane("XZ").text(text[0], 1.0, LETTER_OUT, **kw).val().BoundingBox()
    k = LETTER_H / first.zlen
    t = cq.Workplane("XZ").text(text, k, LETTER_OUT, **kw)
    bb = t.val().BoundingBox()
    base = first.zmin * k                 # baseline: capitals sit on it
    if with_arrow:
        x = bb.xmax + 0.9 + 0.95 * LETTER_H / 2
        a = (cq.Workplane("XZ").polyline([(x + px, base + LETTER_H / 2 + pz) for px, pz in arrow(LETTER_H)])
             .close().extrude(LETTER_OUT))
        t = t.union(a)
        bb = t.val().BoundingBox()
    # centre the capitals' band on (0, 0)
    return t.translate((-(bb.xmin + bb.xmax) / 2, 0, -(base + LETTER_H / 2)))


def lettering():
    # keyboard side (y min, the front): reads from the front; the XZ plane
    # faces -Y, so turn it round to face +Y (CadQuery), i.e. the front
    f = words("Keys", with_arrow=True).rotate((0, 0, 0), (0, 0, 1), 180)
    bb = f.val().BoundingBox()
    f = f.translate((MID_X, -OUTER[1] - bb.ymin - 0.001, LETTER_Z))
    # back (y max): the XZ plane already faces -Y (CadQuery) = the back
    b = words("Insert Coin")
    bb = b.val().BoundingBox()
    b = b.translate((MID_X, -OUTER[3] - bb.ymax + 0.001, LETTER_Z))
    return f.union(b)


def crush_ribs(x, y):
    """Vertical ribs on the peg where it passes through the board: square
    ribs reaching RIB_D across, cut back to a cone at the bottom (where they
    enter the hole first, as the cover goes on) so they ride in and crush."""
    h = Z_FRONT - Z_BOARD
    rib = cq.Workplane("XY").box(RIB_D / 2, RIB_W, h, centered=(False, True, False))
    ribs = None
    for i in range(RIBS):
        r = rib.rotate((0, 0, 0), (0, 0, 1), 45 + 90 * i)
        ribs = r if ribs is None else ribs.union(r)
    # a cone from PEG_D_THRU across at the bottom, widening to RIB_D at RIB_LEAD
    # up, capped at RIB_D: the ribs' lead-in
    rr0, rr1 = PEG_D_THRU / 2, RIB_D / 2
    cone = cq.Workplane("XY").add(cq.Solid.makeCone(rr0, rr0 + (rr1 - rr0) * h / RIB_LEAD, h))
    ribs = ribs.intersect(cone).intersect(cq.Workplane("XY").circle(rr1).extrude(h))
    return ribs.translate((*XY(x, y), Z_BOARD))


def cover():
    x0, y0, x1, y1 = OUTER
    body = rbox(x0, y0, x1, y1, Z_BOARD, Z_TOP, OUTER_R).faces(">Z").edges().chamfer(CHAMFER)
    body = body.cut(rbox(x0 + WALL, y0 + WALL, x1 - WALL, y1 - WALL, Z_BOARD - 0.01, Z_ROOF_IN, POCKET_R))
    for f in FILLERS:
        body = body.union(rbox(*f, Z_BOARD, Z_ROOF_IN + 0.01, 0.2))
    for p in POSTS:
        body = body.union(rbox(*p, Z_FRONT, Z_ROOF_IN + 0.01, POST_R))
    for side in ("L", "R"):
        body = body.cut(slots(side)).union(tab(side))
    for (x, y) in G.PEGS:
        c = lambda d, z0, z1: (cq.Workplane("XY").center(*XY(x, y)).circle(d / 2)
                               .extrude(z1 - z0).translate((0, 0, z0)))
        body = body.union(c(COLLAR_D, Z_FRONT, Z_ROOF_IN + 0.01))
        body = body.union(c(PEG_D_THRU, Z_BOARD - 0.01, Z_FRONT + 0.01))
        body = body.union(crush_ribs(x, y))
        body = body.union(c(PEG_D_DOWN, -PEG_DOWN, Z_BOARD).faces("<Z").chamfer(0.5))
    body = body.union(lettering())
    # microSD corner: notch the shell, keeping a wall round the notch
    nx, ny = SD_NOTCH
    body = body.cut(G.box(nx, y0 - 1, x1 + 1, ny, -1, Z_TOP + 1))
    body = body.union(G.box(nx - WALL, y0 + WALL - 0.01, nx + 0.01, ny + WALL, Z_BOARD, Z_TOP - CHAMFER)
                      .union(G.box(nx - WALL, ny, x1 - WALL + 0.01, ny + WALL, Z_BOARD, Z_TOP - CHAMFER)))
    return body


def main():
    c = cover()
    cq.exporters.export(c, os.path.join(HERE, "secure-chip-cover.step"))
    cq.exporters.export(c, os.path.join(HERE, "secure-chip-cover.stl"), tolerance=0.01, angularTolerance=0.1)
    p = c.rotate((0, 0, 0), (1, 0, 0), 180)
    p = p.translate((0, 0, -p.val().BoundingBox().zmin))
    cq.exporters.export(p, os.path.join(HERE, "secure-chip-cover-print.stl"), tolerance=0.01, angularTolerance=0.1)
    bb = c.val().BoundingBox()
    print(f"cover {bb.xlen:.2f} x {bb.ylen:.2f}, {Z_TOP - Z_BOARD:.2f} tall above the board's back "
          f"(+ pegs to Z {bb.zmin:.2f})")


if __name__ == "__main__":
    main()
