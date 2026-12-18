"""Fit check for the snap cover (gen_cover.py), against the same board,
parts and device models as check_fit.py, plus a bending estimate for the
snap tabs compared with the original cover's. Prints PASS/FAIL per check.

Run:  python check_cover.py
"""
import contextlib
import io
import sys

with contextlib.redirect_stdout(io.StringIO()):     # reuse the models, not the tray checks
    import check_fit as M
import gen_case as G
import gen_cover as C

box, cyl, vol = M.box, M.cyl, M.vol
F = G.Z_FRONT
cover = C.cover()
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


# the crush ribs bite the peg holes' edges on purpose; everything else stays clear
holes = None
for (x, y) in G.PEGS:
    h = cyl(x, y, C.RIB_D + 0.2, -10, 20)
    holes = h if holes is None else holes.union(h)
v = vol(cover.cut(holes), M.board)
check("cover clear of the board (fillers in the notches, posts on the face)", v < 1e-3, f"{v:.4f} mm3")
for i, (x, y) in enumerate(G.PEGS):
    v = vol(cover, M.board.intersect(cyl(x, y, C.RIB_D + 0.2, -10, 20)))
    check(f"peg {i + 1}: crush ribs bite the hole's edge", 0.1 < v < 1.0, f"{v:.3f} mm3 of 0.1 mm bite")
check("cover clear of the header body", vol(cover, M.header_body) < 1e-3)
v = vol(cover, M.device)
check("cover clear of the device (pegs fit the LEGO holes)", v < 1e-3, f"{v:.4f} mm3")
for k, s in M.solids.items():
    v = vol(cover, s)
    check(f"cover clear of {k}", v < 1e-3, f"{v:.4f} mm3")

# the fillers really sit in the notches (the original's were on the wrong sides)
for i, (x0, y0, x1, y1) in enumerate(C.FILLERS):
    inside = G.box(x0, y0, x1, y1, G.Z_BOARD, F)
    check(f"notch filler {i + 1} in the board's notch", vol(inside, M.board) < 1e-3)
# posts and collars bear on the board face: a thin layer just above it
skin = G.board_slab(F, F + 0.05)
for i, p in enumerate(C.POSTS):
    v = vol(cover, skin.intersect(G.box(*p, 0, 10)))
    check(f"post {i + 1} on the board face", v > 0.02, f"{v:.3f} mm3")
for i, (x, y) in enumerate(G.PEGS):
    v = vol(cover, skin.intersect(cyl(x, y, C.COLLAR_D, 0, 10)))
    check(f"collar {i + 1} on the board face", v > 0.3, f"{v:.3f} mm3")
    v = vol(cover, cyl(x, y, 4.8, -G.PEG_DOWN + 0.6, 0))
    check(f"peg {i + 1} reaches into its LEGO hole", v > 30, f"{v:.1f} mm3")
    v = vol(cover, cyl(x, y, G.PEG_HOLE, G.Z_BOARD, F))
    check(f"peg {i + 1} fills the board hole", v > 25, f"{v:.1f} mm3")
# the hooks are under the board's back face, within 0.1 mm of it
under = G.board_slab(G.Z_BOARD - 0.1, G.Z_BOARD)
for side in ("L", "R"):
    TY = C.TAB_Y[side]
    x0, x1 = (1.0, 3.0) if side == "L" else (25.3, 27.3)
    v = vol(cover, under.intersect(G.box(x0, TY[0], x1, TY[1], -1, 10)))
    check(f"tab {side}: hook under the board edge ({C.CATCH} mm)", v > 0.05, f"{v:.3f} mm3")
    # room for it to swing out past the board edge: nothing outside the tab
    xo0, xo1 = (C.OUTER[0] - 1.0, C.OUTER[0] + C.WALL - C.TAB_T_ROOT - 0.01) if side == "L" else \
        (C.mx(C.OUTER[0] + C.WALL - C.TAB_T_ROOT - 0.01), C.mx(C.OUTER[0] - 1.0))
    v = vol(cover, G.box(xo0, TY[0], xo1, TY[1], C.TAB_BOTTOM, C.Z_ROOF_IN - 0.05))
    check(f"tab {side}: free to bend outward", v < 1e-3, f"{v:.4f} mm3")
# microSD slot: nothing over it, at any height (the card goes in from above)
near = M.near.translate((0, 0, 0))
column = box((M.sd[0] + M.sd[2]) / 2, (M.sd[1] + M.sd[3]) / 2,
             M.sd[2] - M.sd[0] + 0.3, M.sd[3] - M.sd[1] + 0.3, -1, 20)
v = vol(cover, column)
check("nothing above the microSD slot (0.15 mm margin)", v < 1e-3, f"{v:.4f} mm3")


# ---------------------------------------------------------------- tab bending
def peak_strain(t_root, t_tip, length, deflection, n=400):
    """Largest bending strain in a tapered cantilever pushed sideways by
    `deflection` at its free end (beam theory; width cancels out)."""
    ds = length / n
    t = [t_root + (t_tip - t_root) * (i + 0.5) / n for i in range(n)]
    s = [(i + 0.5) * ds for i in range(n)]
    # deflection per unit P/(E w): integral of 12 (L-s)^2 / t^3
    d1 = sum(12 * (length - si) ** 2 / ti ** 3 * ds for si, ti in zip(s, t))
    p = deflection / d1                       # P / (E w)
    return max(6 * p * (length - si) / ti ** 2 for si, ti in zip(s, t))


L_new = C.TAB_ROOT_Z - (C.HOOK_TOP - C.HOOK_FLAT / 2)
old = peak_strain(0.86, 0.86, 6.3, 0.46)          # measured from the original 3MF
new = peak_strain(C.TAB_T_ROOT, C.TAB_T_TIP, L_new, C.CATCH)
print(f"INFO  tab bending while it snaps over the board: original {old * 100:.2f}% "
      f"(plus a square inside corner), this one {new * 100:.2f}% (round-topped groove)")
print(f"INFO  tab width: original 3.85 mm, these {C.TAB_Y['L'][1] - C.TAB_Y['L'][0]:.1f} (left) and "
      f"{C.TAB_Y['R'][1] - C.TAB_Y['R'][0]:.1f} mm (right)")
check("tabs bend less than the original's", new < 0.8 * old, f"{new * 100:.2f}%")
bb = cover.val().BoundingBox()
print(f"INFO  cover {bb.xlen:.2f} x {bb.ylen:.2f}")
print("FIT OK" if ok else "FIT PROBLEMS")
sys.exit(0 if ok else 1)
