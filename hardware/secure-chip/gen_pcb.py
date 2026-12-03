"""Builds secure-chip.kicad_pcb (v2): a backpack for the Cardputer Zero's EXT
header that fits the snap-together case in ../secure-chip-case.

Parts on the front (outside), the 2x7 header on the back, its pins plugging
into the device. Coordinates are mm from the board's top-left, seen from the
front with the keyboard side at the top. Seen that way you're looking down
at the top edge from behind the device, so the device's X runs right to
left: device X = 56.27 - x, device Y = y + 5.98 (frame of the CAD notes).

  - header pin 1 (G26) at x 6.61: the end away from the microSD slot
  - the microSD slot starts at x 26.12, just right of the board's top-right
    corner, so that corner is cut away for the case's wall
  - two 5 mm holes over the top LEGO holes for the case's pegs
"""
import os

import pcbnew

FP = "/usr/share/kicad/footprints/"
OX, OY = 100.0, 100.0          # where the board sits on KiCad's canvas
VERSION = "v2"

# outline: 24.3 x 15.55 mm with the top-right corner cut (microSD slot side)
# the case's outline: the top-right corner cut for the microSD slot
CASE_OUTLINE = [(2.0, 0.9), (24.3, 0.9), (24.3, 2.1), (26.3, 2.1), (26.3, 16.45), (2.0, 16.45)]
# the lid's two snap tabs reach down past the board's left and right edges,
# through these notches, to catch in windows in the tray's side walls
# (side, y0, y1 of the tab; the notch is 0.4 longer each way and 1.2 deep)
TABS = [("L", 1.6, 5.6), ("R", 4.1, 8.1)]
NOTCH_DEPTH = 1.2         # (OUTLINE below: each notch = tab +-0.4 in y, this deep)
OUTLINE = [(3.2, 0.9), (24.3, 0.9), (24.3, 2.1), (26.3, 2.1),        # plain numbers: the
           (26.3, 3.7), (25.1, 3.7), (25.1, 8.5), (26.3, 8.5),      # case script reads them
           (26.3, 16.45), (2.0, 16.45), (2.0, 6.0), (3.2, 6.0)]   # the left notch runs to the top edge
PEGS = [(6.17, 13.17), (22.22, 13.17)]      # device LEGO holes X 50.1 / 34.05, Y 19.15
PEG_HOLE = 5.0


def P(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))


b = pcbnew.BOARD()
ds = b.GetDesignSettings()
ds.m_TrackMinWidth = pcbnew.FromMM(0.2)
ds.m_MinClearance = pcbnew.FromMM(0.2)
ds.m_ViasMinSize = pcbnew.FromMM(0.6)
ds.m_MinThroughDrill = pcbnew.FromMM(0.3)
ds.m_CopperEdgeClearance = pcbnew.FromMM(0.4)

nets = {}
for name in ["GND", "+5V", "+3V3", "SDA", "SCL"]:
    n = pcbnew.NETINFO_ITEM(b, name)
    b.Add(n)
    nets[name] = n

# ref -> (library, footprint, value, x, y, rotation, flip, {pad: net})
# SDA and SCL go to pins 3 and 1 (G23 / G26), a bus of their own; pins 8
# and 10 are the keyboard's bus and must stay free (see README).
PARTS = {
    "J1": ("Connector_PinHeader_2.54mm", "PinHeader_2x07_P2.54mm_Vertical",
           "EXT 2x7", 6.61, 2.6, 270, True, {"1": "SCL", "3": "SDA", "4": "GND", "6": "+5V"}),
    # rotated 90: top row 8,7,6,5 left to right
    "U2": ("Package_SO", "SOIC-8_3.9x4.9mm_P1.27mm", "ATECC608B-SSHDA", 14.3, 12.4, 90, False,
           {"4": "GND", "8": "+3V3", "5": "SDA", "6": "SCL"}),
    "U1": ("Package_TO_SOT_SMD", "SOT-23", "MCP1700T-3302E/TT", 5.2, 8.0, 0, False,
           {"1": "GND", "2": "+3V3", "3": "+5V"}),
    "C1": ("Capacitor_SMD", "C_0603_1608Metric", "1uF", 8.7, 8.0, None, False, {"1": "+5V", "2": "GND"}),
    "C2": ("Capacitor_SMD", "C_0603_1608Metric", "1uF", 2.9, 11.2, None, False, {"1": "+3V3", "2": "GND"}),
    "C3": ("Capacitor_SMD", "C_0603_1608Metric", "100nF", 10.8, 11.7, None, False, {"1": "+3V3", "2": "GND"}),
    "R1": ("Resistor_SMD", "R_0603_1608Metric", "4.7k", 18.5, 10.6, None, False, {"1": "+3V3", "2": "SDA"}),
    "R2": ("Resistor_SMD", "R_0603_1608Metric", "4.7k", 20.975, 8.9, None, False, {"1": "+3V3", "2": "SCL"}),
}

fps = {}
for ref, (lib, name, value, x, y, rot, flip, padnets) in PARTS.items():
    f = pcbnew.FootprintLoad(FP + lib + ".pretty", name)
    b.Add(f)
    f.SetReference(ref)
    f.SetValue(value)
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    f.SetPosition(P(x, y))
    if flip:
        f.Flip(f.GetPosition(), False)
    fps[ref] = f
    f.Value().SetVisible(False)
    if rot is not None:
        f.SetOrientationDegrees(rot)
    for pad in f.Pads():
        if pad.GetNumber() in padnets:
            pad.SetNet(nets[padnets[pad.GetNumber()]])


def pad_xy(ref, num):
    p = [q for q in fps[ref].Pads() if q.GetNumber() == num][0].GetPosition()
    return round(pcbnew.ToMM(p.x) - OX, 3), round(pcbnew.ToMM(p.y) - OY, 3)


def orient(ref, want):
    """Try rotations until pad positions satisfy want(pad_xy)."""
    for r in (0, 90, 180, 270):
        fps[ref].SetOrientationDegrees(r)
        if want(lambda n: pad_xy(ref, n)):
            return r
    raise SystemExit(f"no rotation fits {ref}")


same_x = lambda p: abs(p("2")[0] - p("1")[0]) < 0.01
same_y = lambda p: abs(p("2")[1] - p("1")[1]) < 0.01
orient("C1", lambda p: same_y(p) and p("1")[0] < p("2")[0])      # +5V left, GND right
orient("C2", lambda p: same_x(p) and p("1")[1] < p("2")[1])      # +3V3 top, GND below
orient("C3", lambda p: same_x(p) and p("1")[1] < p("2")[1])      # +3V3 top, GND below
orient("R1", lambda p: same_y(p) and p("2")[0] < p("1")[0])      # SDA left, +3V3 right
orient("R2", lambda p: same_y(p) and p("2")[0] < p("1")[0])      # SCL left, +3V3 right

# the header must match the device seen from outside, keyboard side up:
# odd pins 1..13 on the keyboard-side row, left to right; even 2..14 below
assert pad_xy("J1", "1") == (6.61, 2.6), pad_xy("J1", "1")
assert pad_xy("J1", "3") == (9.15, 2.6) and pad_xy("J1", "2") == (6.61, 5.14)
assert pad_xy("J1", "4") == (9.15, 5.14) and pad_xy("J1", "6") == (11.69, 5.14)
assert pad_xy("U2", "8") == (12.395, 9.925) and pad_xy("U2", "5") == (16.205, 9.925)
assert pad_xy("U1", "3") == (6.138, 8.0), pad_xy("U1", "3")

for ref in fps:
    print(ref, {p.GetNumber(): pad_xy(ref, p.GetNumber()) for p in fps[ref].Pads()})


def track(net, pts, w=0.25, layer=pcbnew.F_Cu):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(P(x1, y1))
        t.SetEnd(P(x2, y2))
        t.SetWidth(pcbnew.FromMM(w))
        t.SetLayer(layer)
        t.SetNet(nets[net])
        b.Add(t)


def via(net, x, y):
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(P(x, y))
    v.SetWidth(pcbnew.FromMM(0.6))
    v.SetDrill(pcbnew.FromMM(0.3))
    v.SetNet(nets[net])
    b.Add(v)


BOT = pcbnew.B_Cu
u2 = lambda n: pad_xy("U2", n)
j = lambda n: pad_xy("J1", n)
pd = pad_xy

# SCL (back): pin 1 down between the header columns, across under the
# header row, up to the front at U2.6 and at R2
track("SCL", [j("1"), (7.88, 3.87), (7.88, 7.8), (20.2, 7.8)], layer=BOT)
track("SCL", [(u2("6")[0], 7.8), (u2("6")[0], 8.25)], layer=BOT)
via("SCL", u2("6")[0], 8.25)          # below the track: leaves the back pour a way through
track("SCL", [(u2("6")[0], 8.25), u2("6")])
via("SCL", 20.2, 7.8)
track("SCL", [(20.2, 7.8), pd("R2", "2")])

# SDA (back): pin 3 down the next gap, across above SCL, up at U2.5;
# on the front U2.5 carries on round the chip's corner to R1
track("SDA", [j("3"), (10.42, 3.87), (10.42, 6.45), (u2("5")[0], 6.45)], layer=BOT)
via("SDA", u2("5")[0], 6.45)
track("SDA", [(u2("5")[0], 6.45), u2("5")])
track("SDA", [u2("5"), (u2("5")[0], 10.6), pd("R1", "2")])

# +5V (front): pin 6 down, left under the header row to C1, on to U1 (VI)
c11 = pd("C1", "1")
track("+5V", [j("6"), (j("6")[0], 6.45), (c11[0], 6.45), c11], w=0.3)
track("+5V", [c11, pd("U1", "3")], w=0.3)

# +3V3 (front): U1.2 (VO) -> C2; along y 10 to U2.8 (VCC), C3 on the way;
# under the chip on the back to R1, then round the peg hole to R2
vo = pd("U1", "2")
c21, c31 = pd("C2", "1"), pd("C3", "1")
track("+3V3", [vo, (vo[0], 10.0), (c21[0], 10.0), c21], w=0.3)
track("+3V3", [(vo[0], 10.0), (u2("8")[0], 10.0)], w=0.3)
track("+3V3", [(c31[0], 10.0), c31], w=0.3)
r11, r21 = pd("R1", "1"), pd("R2", "1")
via("+3V3", 9.8, 10.0)
track("+3V3", [(9.8, 10.0), (9.8, 12.6), (18.3, 12.6), (r11[0], 11.6)], w=0.3, layer=BOT)
via("+3V3", r11[0], 11.6)
track("+3V3", [(r11[0], 11.6), r11], w=0.3)
track("+3V3", [r11, (20.6, 10.0), (r21[0], 10.0), r21], w=0.3)

# header GND: down on the back to a via, then to C1's ground on the front
track("GND", [j("4"), (j("4")[0], 7.1)], w=0.4, layer=BOT)
via("GND", j("4")[0], 7.1)
track("GND", [(j("4")[0], 7.1), pd("C1", "2")], w=0.3)
# GND vias next to the other SMD grounds (the pours join them)
for (ref, num, dx, dy) in [("U2", "4", 1.2, 0.0), ("U1", "1", -1.2, 0.0),
                           ("C2", "2", 0.0, 1.05), ("C3", "2", 0.0, 1.05)]:
    x, y = pd(ref, num)
    track("GND", [(x, y), (x + dx, y + dy)], w=0.3)
    via("GND", x + dx, y + dy)

# where each part's label sits (front silkscreen), clear of every pad
REF_AT = {"U2": (14.3, 12.4), "U1": (6.9, 9.3), "C1": (8.7, 9.25), "C2": (2.9, 14.4),
          "C3": (10.8, 9.25), "R1": (18.5, 9.4), "R2": (23.4, 8.9), "J1": (4.3, 6.4)}
for ref, (x, y) in REF_AT.items():
    t = fps[ref].Reference()
    t.SetVisible(True)
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
    t.SetTextThickness(pcbnew.FromMM(0.12))
    t.SetPosition(P(x, y))
    # a footprint's text turns with it in KiCad 7: undo the part's rotation
    t.SetTextAngleDegrees(-fps[ref].GetOrientationDegrees())
    t.SetKeepUpright(True)

# Sir Signer in the top-left corner, one silkscreen colour: his armour,
# helmet and shield are printed, the outline and the visor are left as board
KNIGHT = [".....aaaaaa.....", "....abbbbbba....", "...abcbbbbbba...", "...abaaaaaaba...",
          "...abadaadaba...", "...abbbbbbbba...", "....aaaaaaaa....", "..aaeeeeeaaaaaa.",
          ".aeefeeeagggggga", ".aefeeeeaghhhhga", ".aeeeeeeaghgghga", "..aeeeeeaghhhhga",
          "..aeeeeeagghhgga", "..aeeaeea.agga..", "..abbabba..aa...", "..aaaaaaa......."]
INK = set("bcdefg")         # printed (d = his eyes); "h", the shield's dark gold, stays bare
PX, KX, KY = 0.13, 3.55, 1.25   # between the left tab notch and pin 1


def silk_rect(x1, y1, x2, y2):
    r = pcbnew.PCB_SHAPE(b)
    r.SetShape(pcbnew.SHAPE_T_RECT)
    r.SetStart(P(x1, y1))
    r.SetEnd(P(x2, y2))
    r.SetFilled(True)
    r.SetWidth(0)
    r.SetLayer(pcbnew.F_SilkS)
    b.Add(r)


for row, line in enumerate(KNIGHT):
    col = 0
    while col < 16:
        if line[col] in INK:
            start = col
            while col < 16 and line[col] in INK:
                col += 1
            silk_rect(KX + start * PX, KY + row * PX, KX + col * PX, KY + (row + 1) * PX)
        else:
            col += 1


def edge_segment(p, q):
    s = pcbnew.PCB_SHAPE(b)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(P(*p))
    s.SetEnd(P(*q))
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetWidth(pcbnew.FromMM(0.1))
    b.Add(s)


for p, q in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
    edge_segment(p, q)
# the peg holes: routed cut-outs (no copper, no plating)
for (x, y) in PEGS:
    c = pcbnew.PCB_SHAPE(b)
    c.SetShape(pcbnew.SHAPE_T_CIRCLE)
    c.SetCenter(P(x, y))
    c.SetEnd(P(x + PEG_HOLE / 2, y))
    c.SetLayer(pcbnew.Edge_Cuts)
    c.SetWidth(pcbnew.FromMM(0.1))
    b.Add(c)

# ground pours, both sides, inside the outline
INSET = OUTLINE                 # KiCad keeps the pour 0.4 mm inside the edge by itself
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    z = pcbnew.ZONE(b)
    z.SetLayer(layer)
    z.SetNet(nets["GND"])
    z.SetLocalClearance(pcbnew.FromMM(0.3))
    z.SetMinThickness(pcbnew.FromMM(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in INSET:
        ol.Append(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))
    b.Add(z)


def text(s, x, y, layer=pcbnew.F_SilkS, size=0.8, mirror=False):
    t = pcbnew.PCB_TEXT(b)
    t.SetText(s)
    t.SetPosition(P(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
    t.SetTextThickness(pcbnew.FromMM(size * 0.15))
    t.SetMirrored(mirror)
    b.Add(t)


text(VERSION, 23.75, 3.2, size=0.8)
text("INSERT COIN " + VERSION, 14.2, 15.3, layer=pcbnew.B_SilkS, size=0.8, mirror=True)
text("POWER OFF TO PLUG IN", 14.2, 9.3, layer=pcbnew.B_SilkS, size=0.8, mirror=True)

b.SetFileName("secure-chip.kicad_pcb")
b.Save("secure-chip.kicad_pcb")
# fill the pours on a freshly loaded copy (filling a board built in memory
# crashes KiCad 7's Python module), then check it
b = pcbnew.LoadBoard(os.path.abspath("secure-chip.kicad_pcb"))
b.BuildConnectivity()
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(os.path.abspath("secure-chip.kicad_pcb"))
pcbnew.WriteDRCReport(b, os.path.abspath("drc.rpt"), pcbnew.EDA_UNITS_MILLIMETRES, True)
print(open("drc.rpt").read()[-5000:])
