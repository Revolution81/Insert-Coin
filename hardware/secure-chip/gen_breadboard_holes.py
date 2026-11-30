"""Breadboard wiring for the blank chip, hole by hole (half-size board,
bottom half a-e and the bottom rails). Matches the table in README.md.

    python3 gen_breadboard_holes.py      -> breadboard-holes.svg
"""
import os

W, H = 1080, 700
X0, DX = 190, 36            # column 1's x, column spacing
COLS = 17
ROWS = {"e": 170, "d": 204, "c": 238, "b": 272, "a": 306}
NEG_Y, POS_Y = 372, 404     # rails: GND by the blue line, 3.3 V by the red line

BLK, RED, BLU, YEL, ORG = "#222", "#d22", "#1f6fe0", "#e0a800", "#f07800"
out = []


def cx(col):
    return X0 + (col - 1) * DX


def hole(col, row):
    return cx(col), ROWS[row]


def rail(col, y):
    return X0 + (col - 1) * DX + DX / 2, y


def text(x, y, s, size=13, fill="#222", w="400", anchor="start"):
    out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" '
               f'fill="{fill}" text-anchor="{anchor}">{s}</text>')


def dot(x, y, col):
    out.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{col}" stroke="#000" stroke-width="1.2"/>')


def wire(p, q, col, bend=0):
    (x1, y1), (x2, y2) = p, q
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - bend
    out.append(f'<path d="M{x1},{y1} Q{mx},{my} {x2},{y2}" fill="none" stroke="{col}" '
               f'stroke-width="5" stroke-linecap="round" opacity="0.92"/>')
    dot(x1, y1, col)
    dot(x2, y2, col)


def part_leg(p, q, body, kind, label, at=0.6, side=1):
    """A two-legged part (resistor or capacitor) from hole p to hole q."""
    (x1, y1), (x2, y2) = p, q
    out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#888" stroke-width="2.5"/>')
    mx, my = x1 + (x2 - x1) * at, y1 + (y2 - y1) * at
    if kind == "R":
        out.append(f'<rect x="{mx-9}" y="{my-20}" width="18" height="40" rx="7" fill="#e8c99a" stroke="#7a5a2a"/>')
        for i, c in enumerate(("#ffd400", "#7b2fbe", "#d22")):   # yellow violet red = 4.7 k
            out.append(f'<rect x="{mx-9}" y="{my-14+i*9}" width="18" height="4" fill="{c}"/>')
    else:
        out.append(f'<rect x="{mx-10}" y="{my-11}" width="20" height="22" rx="5" fill="#2b6cd1" stroke="#123"/>')
    for x, y in (p, q):
        out.append(f'<circle cx="{x}" cy="{y}" r="4.5" fill="#888" stroke="#000"/>')
    text(mx + 16 * side, my + 4, label, 12, "#333", "700", "start" if side > 0 else "end")
    out.append(body)


out.append(f'<rect width="{W}" height="{H}" fill="#fff"/>')
text(30, 38, "Blank secure chip on a breadboard: hole by hole", 22, "#111", "700")
text(30, 62, "Bottom half (rows a–e) and the bottom rails. Cardputer OFF and NFC Cap OFF while wiring. "
     "Nothing on pin 2.", 13, "#555")

# board (everything below is shifted down 40 px, under the titles)
out.append('<g transform="translate(0,40)">')
out.append(f'<rect x="{X0-50}" y="120" width="{COLS*DX+60}" height="310" rx="10" fill="#f3efe6" stroke="#bbb"/>')
out.append(f'<rect x="{X0-50}" y="120" width="{COLS*DX+60}" height="26" fill="#e6e0d2"/>')
text(X0 + COLS * DX, 112, "top half (f–j) not used", 11, "#888", anchor="end")
for r, y in ROWS.items():
    text(X0 - 30, y + 4, r, 13, "#777", "700", "middle")
    for c in range(1, COLS + 1):
        out.append(f'<rect x="{cx(c)-4}" y="{y-4}" width="8" height="8" fill="#555"/>')
for y, col, lab in ((NEG_Y, BLU, "− GND  (blue line)"), (POS_Y, RED, "+ 3.3 V  (red line)")):
    out.append(f'<line x1="{X0-40}" y1="{y-14}" x2="{X0+COLS*DX}" y2="{y-14}" stroke="{col}" stroke-width="2"/>')
    for c in range(1, COLS):
        x, _ = rail(c, y)
        out.append(f'<rect x="{x-4}" y="{y-4}" width="8" height="8" fill="#555"/>')
    text(X0 - 56, y + 4, lab, 13, col, "700", "end")

# 1. regulator in e3 e4 e5 (body drawn in the gap, legs down into row e)
bx = cx(4)
out.append(f'<path d="M{bx-52},{108} L{bx+52},{108} L{bx+52},{84} Q{bx},{44} {bx-52},{84} Z" '
           f'fill="#222" stroke="#000"/>')
text(bx, 80, "MCP1700", 11, "#fff", "700", "middle")
text(bx, 102, "flat side facing you", 9, "#ccc", anchor="middle")
for c, lab in ((3, "GND"), (4, "IN"), (5, "OUT")):
    x, y = hole(c, "e")
    out.append(f'<line x1="{x}" y1="108" x2="{x}" y2="{y}" stroke="#999" stroke-width="3"/>')
    out.append(f'<circle cx="{x}" cy="{y}" r="5" fill="#999" stroke="#000"/>')
    text(x + (-14 if c == 3 else 14 if c == 5 else 0), 40 if c == 4 else 52, lab, 11, "#111", "700",
         "end" if c == 3 else "start" if c == 5 else "middle")
# column numbers in the centre gap, over the regulator's legs
for c in range(1, COLS + 1):
    out.append(f'<rect x="{cx(c)-9}" y="{126}" width="18" height="14" rx="3" fill="#e6e0d2"/>')
    text(cx(c), 137, str(c), 11, "#555", "700", "middle")

# 2. regulator wiring
wire(hole(3, "d"), rail(2, NEG_Y), BLK, 10)
wire(hole(5, "d"), rail(6, POS_Y), RED, -10)
part_leg(hole(4, "c"), rail(3, NEG_Y), "", "C", "C1 1µF", 0.72, -5)
part_leg(hole(5, "c"), rail(5, NEG_Y), "", "C", "C2 1µF", 0.72, 1)

# 3. pull-ups
part_leg(hole(10, "b"), rail(9, POS_Y), "", "R", "R1 4.7k", 0.55, 1)
part_leg(hole(14, "b"), rail(13, POS_Y), "", "R", "R2 4.7k", 0.55, 1)

# 4. Cardputer header (below the board)
hx, hy = 160, 520
out.append(f'<rect x="{hx-20}" y="{hy-24}" width="330" height="84" rx="8" fill="#333"/>')
text(hx + 160, hy + 50, "CARDPUTER TOP HEADER", 11, "#bbb", "700", "middle")
pins = {6: (hx + 40, ORG, "6  5V OUT"), 4: (hx + 120, BLK, "4  GND"),
        3: (hx + 200, BLU, "3  SDA"), 1: (hx + 280, YEL, "1  SCL")}
for n, (x, col, lab) in pins.items():
    out.append(f'<rect x="{x-8}" y="{hy-8}" width="16" height="16" fill="#d4af37" stroke="#000"/>')
    text(x, hy + 28, lab, 12, "#fff", "700", "middle")
wire((pins[6][0], hy), hole(4, "b"), ORG, 40)
wire((pins[4][0], hy), rail(4, NEG_Y), "#555", 20)
wire((pins[3][0], hy), hole(10, "a"), BLU, 40)
wire((pins[1][0], hy), hole(14, "a"), YEL, 50)
text(hx - 20, hy + 74, "Odd pins (1, 3): the row nearest the keyboard.", 12, "#555")
text(hx - 20, hy + 92, "Pin 2 (5V IN): not connected.", 12, "#555")

# 5. the chip (right)
chx, chy = 880, 150
out.append(f'<rect x="{chx}" y="{chy}" width="170" height="120" rx="10" fill="#1a1a1a"/>')
out.append(f'<rect x="{chx+60}" y="{chy+40}" width="40" height="40" fill="#444" stroke="#888"/>')
text(chx + 85, chy + 24, "ADAFRUIT 4314", 12, "#fff", "700", "middle")
text(chx + 85, chy + 104, "blank ATECC608", 11, "#bbb", anchor="middle")
cable = [(RED, rail(16, POS_Y), "red → +"), (BLK, rail(16, NEG_Y), "black → −"),
         (BLU, hole(10, "c"), "blue SDA → c10"), (YEL, hole(14, "c"), "yellow SCL → c14")]
for i, (col, tgt, lab) in enumerate(cable):
    sx, sy = chx, chy + 48 + i * 12
    wire((sx, sy), tgt, col, 30 if i > 1 else -10)
    text(chx + 6, chy + 146 + i * 18, lab, 12, col if col != YEL else "#a07800", "700")

# checks
text(600, 520, "Before the chip goes in (wallet running):", 13, "#111", "700")
text(600, 542, "• pin 6 ≈ 5 V   • + rail ≈ 3.3 V", 13, "#333")
text(600, 566, "Then power off, connect the chip, power on:", 13, "#111", "700")
text(600, 588, "HARDWARE › SECURE CHIP shows GPIO, blank.", 13, "#333")
text(600, 612, "Match the rails by the coloured line on your board.", 12, "#888")

out.append("</g>")
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
       f'font-family="DejaVu Sans, Arial, sans-serif">' + "".join(out) + "</svg>")
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "breadboard-holes.svg"), "w") as f:
    f.write(svg)
print("wrote breadboard-holes.svg")
