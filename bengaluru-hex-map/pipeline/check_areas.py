"""Compare metrics for the user's reference areas: each area = res 9 cell at the
point plus its 6 neighbours (~73 ha). Values are land-weighted where it matters."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import pandas as pd, numpy as np, h3
d = pd.read_parquet(os.path.join(DATA, "out", "hex_r9.parquet")).set_index("h3")
A = [  # name, expectation, lat, lng  (OSM/Overture points; screenshot-estimated where marked *)
 ("RBI Layout", "good", 12.8884, 77.5805), ("Ramaiah Garden*", "mid", 12.8974, 77.5838), ("JP Nagar 5th Phase", "worse", 12.9052, 77.5885),
 ("Banashankari 2nd Stage", "good", 12.9269, 77.5637), ("Basavanagudi", "good", 12.9417, 77.5755), ("Jayanagar", "good", 12.9293, 77.5824),
 ("Thyagaraja Nagar", "worse", 12.9314, 77.5683), ("Jayanagar 3rd Block East", "worse", 12.9316, 77.5886),
 ("Koramangala", "good", 12.9357, 77.6241), ("West of Koramangala*", "worse", 12.9245, 77.6110)]
rows = []
for n, e, la, lo in A:
    cs = [c for c in h3.grid_disk(h3.latlng_to_cell(la, lo, 9), 1) if c in d.index]
    x = d.loc[cs]; w = x.land_m2
    av = lambda c: np.average(x[c].fillna(x[c].mean()), weights=w)
    rows.append({"area": n, "expect": e, "bld_ha": av("bld_ha"), "cover_pct": av("cover_pct"),
                 "med_fp_m2": x.med_fp.median(), "green_pct": av("green_pct"), "livable": av("livable"),
                 "joint": av("joint")})
t = pd.DataFrame(rows).round(1)
print(t.to_string(index=False))
t.to_csv(os.path.join(DATA, "out", "reference_areas.csv"), index=False)
