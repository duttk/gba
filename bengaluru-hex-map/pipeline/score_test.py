"""Compare candidate livability formulas on the reference areas. Ranks are city-wide
percentiles of k=1 disk values over all ranked res 9 cells."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import pandas as pd, numpy as np, h3
out = os.path.join(DATA, "out")
C = pd.read_parquet(f"{out}/disk_metrics_r9.parquet").astype(float)
R = pd.read_csv(f"{out}/reference_structure.csv").set_index("area")
def pct(col, high=True):  # percentile of reference values within the city-wide distribution
    s = C[col].dropna().sort_values().values
    f = lambda v: 100 * np.searchsorted(s, v, side="right") / len(s)
    return (R[col].map(f) if high else 100 - R[col].map(f)), (C[col].rank(pct=True) * 100 if high else 100 - C[col].rank(pct=True) * 100)
comp = {"green": ("green_pct", True), "lowdens": ("bld_ha", False), "lowcover": ("cover_pct", False),
        "blocks": ("block_ha", True), "gap": ("gap_m", True), "grid": ("orient", True), "grid_local": ("orient_local", True), "rightang": ("right_angle", True), "lowint": ("int_km2", False)}
P = {k: pct(c, h)[0] for k, (c, h) in comp.items()}
PC = {k: pct(c, h)[1] for k, (c, h) in comp.items()}
F = {
  "current (2 green + low cover + low density)": {"green": 2, "lowcover": 1, "lowdens": 1},
  "A: 2 green + low density + blocks + gap + grid": {"green": 2, "lowdens": 1, "blocks": 1, "gap": 1, "grid": 1},
  "B: green + low density + blocks + gap + grid": {"green": 1, "lowdens": 1, "blocks": 1, "gap": 1, "grid": 1},
  "E: B with local grid (10 ha windows)": {"green": 1, "lowdens": 1, "blocks": 1, "gap": 1, "grid_local": 1},
  "F: B with right-angle share": {"green": 1, "lowdens": 1, "blocks": 1, "gap": 1, "rightang": 1},
  "G: B without grid": {"green": 1, "lowdens": 1, "blocks": 1, "gap": 1},
  "H: B with local grid at half weight": {"green": 1, "lowdens": 1, "blocks": 1, "gap": 1, "grid_local": 0.5},
  "C: 2 green + low density + blocks + gap": {"green": 2, "lowdens": 1, "blocks": 1, "gap": 1},
  "D: green + grid + blocks": {"green": 1, "grid": 1, "blocks": 1}}
g, w = R.expect == "good", R.expect == "worse"
res = {}
for name, wts in F.items():
    sc = sum(P[k] * v for k, v in wts.items()) / sum(wts.values())
    city = sum(PC[k] * v for k, v in wts.items()) / sum(wts.values())
    sc = sc.map(lambda v: 100 * (city.dropna() <= v).mean())  # re-express as city percentile
    auc = (sc[g].values[:, None] > sc[w].values[None, :]).mean()
    gap_ = sc[g].min() - sc[w].max()
    res[name] = sc.round(0)
    print(f"{name:50s} AUC {auc:.2f}   worst good {sc[g].min():.0f} vs best worse {sc[w].max():.0f}")
T = pd.DataFrame(res); T.insert(0, "expect", R.expect)
pd.set_option("display.width", 250); print(T.to_string())
T.to_csv(f"{out}/score_candidates.csv")
# campuses and other non-residential checks
for n, la, lo in [("IISc campus", 13.0219, 77.5671), ("NIMHANS campus", 12.9393, 77.5962), ("Lalbagh", 12.9507, 77.5848)]:
    c = h3.latlng_to_cell(la, lo, 9)
    if c in C.index:
        v = {k: PC[k].get(c) for k in comp}
        print(n, "bld/ha %.1f" % C.loc[c, "bld_ha"], {k: None if pd.isna(x) else round(x) for k, x in v.items()})
