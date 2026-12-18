"""Writes secure-chip-slide-P1S.3mf: the slide-in cover (roof down) and its
two pins (head down) on one Bambu Studio plate, settings attached. Same
format and rules as make_3mf.py (printer and filament stay whatever you
have selected).

  plate: Bambu Cool Plate SuperTack
  all:   0.12 mm layers, 4 walls, 100% infill, no supports, no brim
"""
import os

import gen_slide as C
import make_3mf as M

M.OUT = os.path.join(M.HERE, "secure-chip-slide-P1S.3mf")
CFG = {**M.COMMON, "enable_support": "0", "brim_type": "no_brim"}
M.PARTS = [("Insert Coin slide-in cover", C.cover, True, -8.0, CFG),
           ("pin 1", C.pin, True, 14.0, CFG),
           ("pin 2", C.pin, True, 24.0, CFG)]

if __name__ == "__main__":
    M.main()
