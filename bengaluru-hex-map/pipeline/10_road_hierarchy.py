"""Road hierarchy layer: give every Overture road segment inside GBA a tier.

Tiers follow IRC 86-2018 urban road classes and the OSM India tagging convention
(see roads/road-hierarchy-plan.md in the project files):
  1 expressway / elevated   motorway
  2 highway and ring road   trunk            (NH radials, ORR)
  3 arterial                primary          (state highways, city arterials)
  4 sub-arterial            secondary        (MDRs, 80/100 Feet Roads)
  5 collector               tertiary, unclassified
  6 local street            residential, living_street
  7 service road            service          (driveways, campus roads, parking aisles)
  8 class unknown           highway=road     (mostly unnamed, traced from imagery)
Local streets named "... Main Road" or "... Feet Road" get m=1 (OSM often tags these
layout collectors as residential); they stay in tier 6.

Writes web/roads_major.json (tiers 1-5 and the m=1 local streets) and
web/roads_minor.json (other local streets, service, unknown), plus per-tier km in
data/road_tiers_km.csv.
"""
import sys, os, json, re
sys.path.insert(0, os.path.dirname(__file__))
from common import *
import numpy as np, pandas as pd, geopandas as gpd, shapely, pyarrow.parquet as pq

raw, out = os.path.join(DATA, "raw"), os.path.join(DATA, "out")
WEB = os.path.join(os.path.dirname(__file__), "..", "web")
UTM = 32643
TIER = {"motorway": 1, "trunk": 2, "primary": 3, "secondary": 4, "tertiary": 5, "unclassified": 5,
        "residential": 6, "living_street": 6, "service": 7, "unknown": 8}
MAIN = re.compile(r"\b(?:main|feet|ft)\b", re.I)
gba = shapely.geometry.shape(json.load(open(f"{out}/gba_boundary.geojson"))["geometry"])

# --- extract (cached): all road segments with names, route refs, link and bridge flags
src = f"{raw}/roads_full.parquet"
if not os.path.exists(src):
    t = theme_dataset("transportation", "segment").to_table(
        columns=["id", "class", "subclass", "names", "routes", "road_flags", "geometry"],
        filter=bbox_filter(gba.buffer(0.01).bounds) & (pc.field("subtype") == "road")
        & pc.field("class").isin(list(TIER)))
    pq.write_table(t, src)
t = pq.read_table(src).to_pandas()
g = gpd.GeoDataFrame(t.drop(columns="geometry"), geometry=gpd.GeoSeries.from_wkb(t.geometry), crs=4326)
g = g[g["class"].isin(list(TIER)) & g.intersects(gba)].copy()
g["geometry"] = g.intersection(gba)
g = g[g.geom_type.isin(["LineString", "MultiLineString"])]


def name(n):
    return n["primary"] if n is not None and n.get("primary") else ""


def ref(rs):
    """'NH 44 / NH 48', 'SH 35', 'MDR3' from Overture routes (AH numbers dropped)."""
    if rs is None:
        return ""
    out = []
    for r in rs:
        net, rf = r.get("network") or "", r.get("ref")
        if not rf or net == "AsianHighway":
            continue
        lab = ("NH " if net == "IN:NH" else "NE " if net == "IN:NE" else
               "SH " if net.startswith("IN:SH") and not rf.startswith("SH") else "") + rf
        if lab not in out:
            out.append(lab)
    return " / ".join(sorted(out))


def flag(fl, which):
    """Share of the segment's length that carries the flag."""
    if fl is None:
        return 0.0
    s = 0.0
    for f in fl:
        if which in list(f["values"]):
            b = f.get("between")
            s += 1.0 if b is None else float(b[1] - b[0])
    return s


g["t"] = g["class"].map(TIER)
g["n"] = g.names.map(name)
g["r"] = g.routes.map(ref)
g["m"] = ((g.t == 6) & g.n.str.contains(MAIN)).astype(int)
br, tu = g.road_flags.map(lambda f: flag(f, "is_bridge")), g.road_flags.map(lambda f: flag(f, "is_tunnel"))
g["b"] = np.where(tu > 0.5, 2, np.where(br > 0.5, 1, 0))
g["l"] = (g.subclass == "link").astype(int)
g["km"] = g.to_crs(UTM).length / 1000

# --- km per tier (dual carriageways count twice)
km = g.groupby(["t", "class"]).km.sum().round(1).reset_index()
km.to_csv(os.path.join(DATA, "road_tiers_km.csv"), index=False)
print(km.to_string(index=False))
print("tier 6 named Main/Feet km", round(g[g.m == 1].km.sum()))


def write(sub, path, keys, extra=None):
    d = sub.dissolve(keys, as_index=False)
    d["geometry"] = shapely.set_precision(d.geometry.line_merge().simplify(0.00004), 1e-5)
    d = d[~d.geometry.is_empty]
    fc = json.loads(d[keys + ["geometry"]].to_json(drop_id=True))
    fc["features"].sort(key=lambda f: -f["properties"]["t"])  # major tiers drawn last, on top
    fc.update(extra or {})
    for f in fc["features"]:  # drop empty / zero props to save bytes
        f["properties"] = {k: v for k, v in f["properties"].items() if v not in ("", 0) or k == "t"}
    s = json.dumps(fc, separators=(",", ":"), ensure_ascii=False)
    open(path, "w").write(s)
    print(os.path.basename(path), len(fc["features"]), "features", round(len(s) / 1e6, 2), "MB")


keys = ["t", "class", "n", "r", "b", "l", "m"]
tkm = {int(k): round(v) for k, v in g.groupby("t").km.sum().items()}
write(g[(g.t <= 5) | (g.m == 1)], os.path.join(WEB, "roads_major.json"), keys,
      {"km": tkm, "main_km": round(g[g.m == 1].km.sum())})
write(g[(g.t >= 6) & (g.m == 0)], os.path.join(WEB, "roads_minor.json"), ["t", "class", "n", "b"])
