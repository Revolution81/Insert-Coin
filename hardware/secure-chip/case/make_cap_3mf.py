"""Writes secure-chip-cap-P1S.3mf: the one-piece cap (gen_cap.py) on a
Bambu Studio plate, roof down, with its settings attached. Same format and
rules as make_3mf.py (printer and filament stay whatever you have selected).

  plate: Bambu Cool Plate SuperTack (or textured PEI)
  cap:   0.12 mm layers, 4 walls, 100% infill, Arachne walls,
         no supports (nothing overhangs), no brim
"""
import os

import gen_cap as C
import make_3mf as M

M.OUT = os.path.join(M.HERE, "secure-chip-cap-P1S.3mf")
M.PARTS = [("Insert Coin chip cap", C.cap, True, 0.0, {**M.COMMON, "enable_support": "0",
                                                        "brim_type": "no_brim"})]

if __name__ == "__main__":
    M.main()
