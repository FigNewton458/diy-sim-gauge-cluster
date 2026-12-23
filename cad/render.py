"""Preview images of the parts (PNG, cad/out/). Run after plate.py's parameters change."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import cadquery as cq
from cadquery.vis import show
import plate as P

OUT = P.OUT
parts = P.main()
pl = parts["mounting_plate"]
views = {
    "plate_back":  (pl, dict(roll=180, elevation=180, zoom=1.6)),
    "plate_front": (pl, dict(roll=0, elevation=0, zoom=1.6)),
    "plate_back_iso": (pl, dict(roll=180, elevation=215, zoom=1.6)),
    "coupon_ring_back": (parts["coupon_ring"], dict(roll=180, elevation=210, zoom=1.4)),
    "coupon_oled_back": (parts["coupon_oled"], dict(roll=180, elevation=210, zoom=1.4)),
}
for name, (obj, kw) in views.items():
    show(obj, width=1600, height=900, screenshot=str(OUT / f"{name}.png"), interact=False, **kw)
    print("wrote", name)
