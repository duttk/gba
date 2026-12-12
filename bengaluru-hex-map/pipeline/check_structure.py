"""Score each metric on the user's reference areas: k=1 disk (~73 ha) around each point.
AUC = share of (good, worse) pairs that the metric orders correctly (1 = perfect)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import numpy as np, pandas as pd, h3
out = os.path.join(DATA, "out")
d = pd.read_parquet(f"{out}/hex_r9.parquet").set_index("h3")
s = pd.read_parquet(f"{out}/structure_r9.parquet").set_index("h3")
d = d.join(s, how="left")
B = [f"b{i}" for i in range(36)]
d[B + ["i3", "i4", "d1", "orth", "len_m", "runw", "n_blocks"]] = d[B + ["i3", "i4", "d1", "orth", "len_m", "runw", "n_blocks"]].fillna(0)
def phi(h):
    t = h.sum(axis=1, keepdims=True); p = np.where(t > 0, h / np.maximum(t, 1e-9), 0)
    H = -(np.where(p > 0, p * np.log(np.where(p > 0, p, 1)), 0)).sum(axis=1)
    return 1 - ((H - np.log(2)) / (np.log(36) - np.log(2))) ** 2
d["phi_cell"] = phi(d[B].values)

def disk(c):
    cs = [x for x in h3.grid_disk(c, 1) if x in d.index]
    x = d.loc[cs]; land = x.land_m2.sum() / 1e6
    hsum = x[B].sum().values; p = hsum / max(hsum.sum(), 1e-9); p = p[p > 0]
    H = -(p * np.log(p)).sum(); Hg, Hm = np.log(2), np.log(36)
    wavg = lambda col, w: np.average(x[col].fillna(x[col].median() if x[col].notna().any() else 0), weights=w + 1e-9)
    return {
        "bld_ha": x.n_bld.sum() / (land * 100), "cover_pct": (x.cover_pct * x.land_m2).sum() / x.land_m2.sum(),
        "green_pct": wavg("green_pct", x.land_m2), "livable_now": wavg("livable", x.land_m2),
        "int_km2": x.i3.sum() / land, "four_way": x.i4.sum() / max(x.i3.sum(), 1),
        "dead_end": x.d1.sum() / max(x.d1.sum() + x.i3.sum(), 1), "run_m": x.runw.sum() / max(x.len_m.sum(), 1),
        "orient": 1 - ((H - Hg) / (Hm - Hg)) ** 2,
        "orient_local": np.average(x.phi_cell, weights=x.len_m + 1e-9) if x.len_m.sum() > 0 else np.nan,
        "right_angle": x.orth.sum() / max(x.i3.sum(), 1), "block_ha": wavg("block_ha", x.n_blocks),
        "rect": wavg("rect", x.n_blocks), "gap_m": wavg("gap_m", x.n_bld), "touch": wavg("touch", x.n_bld),
        "local_km_km2": x.len_m.sum() / 1000 / land}

A = [("RBI Layout", "good", 12.8884, 77.5805), ("Ramaiah Garden", "mid", 12.8974, 77.5838), ("JP Nagar 5th Phase", "worse", 12.9052, 77.5885),
     ("Banashankari 2nd Stage", "good", 12.9269, 77.5637), ("Basavanagudi", "good", 12.9417, 77.5755), ("Jayanagar", "good", 12.9293, 77.5824),
     ("Thyagaraja Nagar", "worse", 12.9314, 77.5683), ("Jayanagar 3rd Block East", "worse", 12.9316, 77.5886),
     ("Koramangala", "good", 12.9357, 77.6241), ("West of Koramangala", "worse", 12.9245, 77.6110),
     ("New Gurappana Palya", "worse", 12.9170, 77.6060), ("Ejipura", "worse", 12.9452, 77.6275),
     ("Indiranagar", "good", 12.9733, 77.6405), ("Malleshwaram", "good", 13.0027, 77.5703), ("Gayatrinagar", "worse", 13.0000, 77.5590)]
R = pd.DataFrame([{"area": n, "expect": e, **disk(h3.latlng_to_cell(la, lo, 9))} for n, e, la, lo in A]).set_index("area")
if len(sys.argv) > 1 and sys.argv[1] == "all":  # city-wide disk values for ranking
    allc = pd.DataFrame({c: disk(c) for c in d.index[d.ranked]}).T
    allc.to_parquet(f"{out}/disk_metrics_r9.parquet")
R.to_csv(f"{out}/reference_structure.csv")
g, w = R[R.expect == "good"], R[R.expect == "worse"]
def auc(col, higher_better=True):
    a = (g[col].values[:, None] > w[col].values[None, :]).mean()
    return a if higher_better else 1 - a
if __name__ == "__main__":
    pd.set_option("display.width", 250)
    print(R.round(2).to_string())
    print("\nAUC (good beats worse), assuming higher is better / lower is better:")
    for c in R.columns[1:]:
        print(f"  {c:12s} high {auc(c):.2f}  low {auc(c, False):.2f}")
