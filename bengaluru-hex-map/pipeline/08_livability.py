"""Livability v2.1 (2026-12-12): weighted mean of five city-wide percentile ranks, each on
the k=1 disk (~73 ha) around a res 9 cell: green share, low building density, large
street blocks, large building gaps (weight 1 each) and LOCAL street-grid order (weight
0.5): orientation order computed per 10 ha cell, then length-weighted over the disk, so
grids that point different ways in different blocks (Koramangala) are not penalised. The result is
re-expressed as a city percentile (0-100). Cells whose disk has < 5 buildings/ha are
non-residential (campuses, parks, farmland) and get no score.
Needs: 03_metrics.py, 07_structure.py, check_structure.py all. Updates web hex JSON."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import numpy as np, pandas as pd, h3
out = os.path.join(DATA, "out")
web = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web")
NONRES = 5.0
C = pd.read_parquet(f"{out}/disk_metrics_r9.parquet").astype(float)
d9 = pd.read_parquet(f"{out}/hex_r9.parquet").set_index("h3")
r = lambda s, hi=True: (s.rank(pct=True) * 100) if hi else (100 - s.rank(pct=True) * 100)
parts = pd.DataFrame({"green": r(C.green_pct), "lowdens": r(C.bld_ha, False), "blocks": r(C.block_ha),
                      "gap": r(C.gap_m), "grid": r(C.orient_local)})
W = {"green": 1, "lowdens": 1, "blocks": 1, "gap": 1, "grid": 0.5}
raw = sum(parts[k] * w for k, w in W.items()) / sum(W.values())
res = C.bld_ha >= NONRES
liv = raw.where(res).rank(pct=True) * 100
V9 = pd.DataFrame({"orient": C.orient_local, "block_ha": C.block_ha, "gap_m": C.gap_m,
                   "p_orient": r(C.orient_local), "p_block": r(C.block_ha), "p_gap": r(C.gap_m),
                   "livable": liv, "nonres": ~res})
V9.to_parquet(f"{out}/livability_v2_r9.parquet")
print("res9 cells", len(V9), "non-residential", int((~res).sum()))

# res 8: land-weighted means of child values, then re-ranked
x = V9.join(d9[["land_m2", "n_bld"]], how="left")
x["p"] = [h3.cell_to_parent(c, 8) for c in x.index]
wm = lambda g, c: np.average(g[c].dropna(), weights=g.loc[g[c].notna(), "land_m2"] + 1e-9) if g[c].notna().any() else np.nan
g8 = x.groupby("p")
V8 = pd.DataFrame({c: g8.apply(lambda g: wm(g, c)) for c in ["orient", "block_ha", "gap_m", "livable"]})
d8 = pd.read_parquet(f"{out}/hex_r8.parquet").set_index("h3")
V8 = V8.reindex(d8.index)
res8 = d8.bld_ha >= NONRES
V8["livable"] = V8.livable.where(res8 & d8.ranked).rank(pct=True) * 100
for a, b in [("p_orient", "orient"), ("p_block", "block_ha"), ("p_gap", "gap_m")]:
    V8[a] = V8[b].where(d8.ranked).rank(pct=True) * 100
V8["nonres"] = ~res8

def patch(path, V):
    j = json.load(open(path)); f = j["fields"]
    if "livable_v1" not in f:
        f += ["livable_v1", "orient", "block_ha", "gap_m", "p_orient", "p_block", "p_gap", "nonres"]
    i = {k: f.index(k) for k in f}
    for row in j["rows"]:
        while len(row) < len(f): row.append(None)
        if row[i["livable_v1"]] is None: row[i["livable_v1"]] = row[i["livable"]]
        v = V.loc[row[0]] if row[0] in V.index else None
        num = lambda k, nd=2: None if v is None or pd.isna(v[k]) else round(float(v[k]), nd)
        row[i["livable"]] = num("livable", 1)
        for k, nd in [("orient", 2), ("block_ha", 2), ("gap_m", 2), ("p_orient", 1), ("p_block", 1), ("p_gap", 1)]:
            row[i[k]] = num(k, nd)
        row[i["nonres"]] = bool(v["nonres"]) if v is not None else False
    json.dump(j, open(path, "w"), separators=(",", ":"))
for res_, V in [(9, V9), (8, V8)]:
    patch(f"{web}/hex_r{res_}.json", V)
print("patched")
