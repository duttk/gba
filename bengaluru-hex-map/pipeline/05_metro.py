"""Namma Metro lines from Overture rail segments (sourced from OSM), by status:
open = class subway; under construction = rail flag is_under_construction;
proposed = class unknown without that flag (OSM railway=proposed), metro names only."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import geopandas as gpd, shapely, pyarrow.parquet as pq
raw, out = os.path.join(DATA, "raw"), os.path.join(DATA, "out")
p = f"{raw}/rail.parquet"
if not os.path.exists(p):
    t = theme_dataset("transportation", "segment").to_table(
        filter=bbox_filter((77.40, 12.78, 77.82, 13.20)) & (pc.field("subtype") == "rail"))
    pq.write_table(t, p)
rows = pq.read_table(p, columns=["class", "names", "rail_flags", "geometry"]).to_pylist()
NOT_METRO = ("Kanaka", "Mallige", "Parijaata", "Sampige", "Circular", "Toy Train", "Depot", "Pocket Track")
recs = []
for r in rows:
    name = (r["names"] or {}).get("primary") or ""
    uc = any("is_under_construction" in f["values"] for f in (r["rail_flags"] or []))
    if any(k in name for k in NOT_METRO):
        continue
    if r["class"] == "subway":
        st = "construction" if uc else "open"
    elif r["class"] == "unknown":
        if uc: st = "construction"
        elif name: st = "proposed"
        else: continue
    else:
        continue
    recs.append({"status": st, "name": name or "Namma Metro", "geometry": shapely.from_wkb(r["geometry"])})
g = gpd.GeoDataFrame(recs, crs=4326)
g["name"] = g["name"].replace({"ನಮ್ಮ ಮೆಟ್ರೋ": "Namma Metro", "ನಮ್ಮ ಮೆಟ್ರೊ": "Namma Metro"})
g = g.dissolve(["status", "name"]).reset_index()
g["geometry"] = shapely.set_precision(g.geometry.line_merge().simplify(0.00003), 1e-5)
g["km"] = (g.to_crs(32643).length / 1000).round(1)
open(f"{out}/metro.json", "w").write(g.to_json(drop_id=True))
print(g.groupby("status").km.sum(), g[["status", "name", "km"]].to_string())
