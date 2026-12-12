"""Compute per-hex metrics for Greater Bengaluru at H3 res 9 and res 8.

building_density = buildings (centroid in cell and in GBA) per hectare of land
road_density     = km of drivable road (clipped to cell and GBA) per km2 of land
land             = cell area inside GBA minus water polygons
joint            = min(percentile rank of building_density, of road_density)
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA
import numpy as np, pandas as pd, geopandas as gpd, shapely, h3
import pyarrow.parquet as pq

UTM = "EPSG:32643"           # metres, for areas and lengths
MIN_LAND_HA = {9: 2.0, 8: 14.0}   # cells with less land are shown but not ranked
WATER_KEEP = {"lake", "reservoir", "pond", "river", "water", "basin",
              "wastewater", "fishpond", "canal"}  # polygon water only
raw, out = os.path.join(DATA, "raw"), os.path.join(DATA, "out")

gba_ll = shapely.geometry.shape(json.load(open(f"{out}/gba_boundary.geojson"))["geometry"])
gba = gpd.GeoSeries([gba_ll], crs=4326).to_crs(UTM).iloc[0]

# --- water (polygons only), clipped to GBA
w = pq.read_table(f"{raw}/water.parquet").to_pandas()
w = gpd.GeoDataFrame(w, geometry=gpd.GeoSeries.from_wkb(w.geometry), crs=4326)
w = w[w.geom_type.isin(["Polygon", "MultiPolygon"]) & w["class"].isin(WATER_KEEP)].to_crs(UTM)
water = shapely.union_all(shapely.make_valid(w.geometry.values)).intersection(gba)
print("water km2 in GBA", round(water.area / 1e6, 1), "GBA km2", round(gba.area / 1e6, 1))

# --- hex grid at res 9 covering GBA (overlap), with land area
cells = sorted(h3.h3shape_to_cells_experimental(h3.geo_to_h3shape(gba_ll), 9, contain="overlap"))
def cell_poly(c):
    return shapely.Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(c)])
hx = gpd.GeoDataFrame({"h3": cells}, geometry=[cell_poly(c) for c in cells], crs=4326).to_crs(UTM)
hx["in_gba"] = hx.geometry.intersection(gba)
hx = hx[~hx["in_gba"].is_empty].copy()
hx["land_m2"] = gpd.GeoSeries(hx["in_gba"], crs=UTM).difference(water).area
hx["geometry"] = gpd.GeoSeries(hx["in_gba"], crs=UTM)
hx = hx.set_geometry("geometry").drop(columns="in_gba")
print("res9 cells", len(hx))

# --- buildings: centroid -> res 9 cell, keep those inside GBA
b = pq.read_table(f"{raw}/buildings.parquet", columns=["geometry", "sources"]).to_pandas()
b["src"] = [s[0]["dataset"] if s is not None and len(s) else "unknown" for s in b["sources"]]
bg = gpd.GeoSeries.from_wkb(b["geometry"], crs=4326)
b = gpd.GeoDataFrame({"src": b["src"]}, geometry=bg.to_crs(UTM))
b["fp_m2"] = b.area
b = b.set_geometry(b.centroid)
b = b[b.within(gba)]
cll = b.geometry.to_crs(4326)
b["h3"] = [h3.latlng_to_cell(y, x, 9) for x, y in zip(cll.x, cll.y)]
print("buildings in GBA", len(b))
b["h3_8"] = [h3.cell_to_parent(c, 8) for c in b["h3"]]
bstat = b.groupby("h3").agg(n_bld=("src", "size"), fp_m2=("fp_m2", "sum"), med_fp=("fp_m2", "median"))
med8 = b.groupby("h3_8").fp_m2.median().rename("med_fp")
srcs = b.pivot_table(index="h3", columns="src", values="fp_m2", aggfunc="size", fill_value=0)
srcs = srcs.rename(columns={"OpenStreetMap": "n_osm", "Google Open Buildings": "n_google",
                            "Microsoft ML Buildings": "n_ms"})

# --- roads: clip to res 9 cells (already clipped to GBA), sum length
r = pq.read_table(f"{raw}/roads.parquet", columns=["class", "geometry"]).to_pandas()
r = gpd.GeoDataFrame({"cls": r["class"]}, geometry=gpd.GeoSeries.from_wkb(r["geometry"], crs=4326)).to_crs(UTM)
j = gpd.sjoin(r, hx[["h3", "geometry"]], predicate="intersects", how="inner")
cellgeom = hx.set_index("h3").geometry
j["len_m"] = shapely.length(shapely.intersection(np.asarray(j.geometry.values), np.asarray(cellgeom.loc[j["h3"]].values)))
rstat = j.groupby("h3").agg(road_m=("len_m", "sum"))
print("road km in GBA", round(j.len_m.sum() / 1000))

base = hx[["h3", "land_m2"]].set_index("h3")
base["cell_m2"] = hx.set_index("h3").area
green = pd.read_parquet(f"{out}/green_r9.parquet").set_index("h3")[["px", "green_px"]]  # from 02b_green.py
d9 = base.join(bstat).join(srcs).join(rstat).join(green).fillna(0)

def finish(d, res):
    d = d.copy()
    land_ha = d.land_m2 / 1e4
    d["ranked"] = land_ha >= MIN_LAND_HA[res]
    d["bld_ha"] = np.where(land_ha > 0, d.n_bld / land_ha.clip(lower=1e-9), 0)
    d["road_km_km2"] = np.where(land_ha > 0, (d.road_m / 1000) / (d.land_m2 / 1e6).clip(lower=1e-9), 0)
    d["green_pct"] = np.where(d.px > 0, 100 * d.green_px / d.px.clip(lower=1), np.nan)
    d["cover_pct"] = np.where(land_ha > 0, 100 * d.fp_m2 / d.land_m2.clip(lower=1e-9), 0).clip(0, 100)
    rk = d[d.ranked]
    d["p_green"] = rk.green_pct.rank(pct=True) * 100
    d["p_cover"] = rk.cover_pct.rank(pct=True) * 100
    d["p_medfp"] = rk.med_fp.where(rk.n_bld >= 5).rank(pct=True) * 100
    # livability: green counts double; low coverage and low building density count once each
    d["livable"] = (2 * d.p_green + (100 - d.p_cover) + (100 - rk.bld_ha.rank(pct=True) * 100)) / 4
    d["p_bld"] = rk.bld_ha.rank(pct=True, method="average") * 100
    d["p_road"] = rk.road_km_km2.rank(pct=True, method="average") * 100
    d["joint"] = np.minimum(d.p_bld, d.p_road)
    # bivariate 3x3: tercile of each (0 low, 1 mid, 2 high); -1 for unranked
    t = lambda p: np.select([p <= 100/3, p <= 200/3], [0, 1], 2)
    d["bi_b"] = np.where(d.ranked, t(d.p_bld.fillna(0)), -1)
    d["bi_r"] = np.where(d.ranked, t(d.p_road.fillna(0)), -1)
    for c in ["n_osm", "n_google", "n_ms"]:
        if c not in d: d[c] = 0
    tot = d.n_bld.replace(0, np.nan)
    d["ml_share"] = ((d.n_google + d.n_ms) / tot * 100).fillna(-1)
    return d

d9 = finish(d9, 9)
sumcols = ["land_m2", "cell_m2", "n_bld", "fp_m2", "n_osm", "n_google", "n_ms", "road_m", "px", "green_px"]
d8 = d9[[c for c in sumcols if c in d9]].copy()
d8["p"] = [h3.cell_to_parent(c, 8) for c in d8.index]
d8 = finish(d8.groupby("p").sum().join(med8).fillna({"med_fp": 0}), 8)

def export(d, res):
    keep = ["n_bld", "bld_ha", "road_km_km2", "cover_pct", "med_fp", "green_pct", "p_green", "p_cover", "p_medfp", "livable", "p_bld", "p_road", "joint",
            "bi_b", "bi_r", "ml_share", "n_osm", "n_google", "n_ms", "land_m2", "ranked"]
    e = d[keep].reset_index().rename(columns={d.index.name or "index": "h3"})
    e.columns = ["h3"] + keep
    e.to_parquet(f"{out}/hex_r{res}.parquet")
    rows = []
    for rr in e.itertuples(index=False):
        rows.append([rr.h3, int(rr.n_bld), round(rr.bld_ha, 2), round(rr.road_km_km2, 2),
                     round(rr.cover_pct, 1),
                     None if pd.isna(rr.p_bld) else round(rr.p_bld, 1),
                     None if pd.isna(rr.p_road) else round(rr.p_road, 1),
                     None if pd.isna(rr.joint) else round(rr.joint, 1),
                     int(rr.bi_b), int(rr.bi_r), round(rr.ml_share, 1),
                     int(rr.n_osm), int(rr.n_google), int(rr.n_ms), round(rr.land_m2 / 1e4, 2),
                     round(rr.med_fp, 0), None if pd.isna(rr.green_pct) else round(rr.green_pct, 1),
                     *[None if pd.isna(v) else round(v, 1) for v in (rr.p_green, rr.p_cover, rr.p_medfp, rr.livable)]])
    json.dump({"fields": ["h3", "n_bld", "bld_ha", "road_km_km2", "cover_pct", "p_bld", "p_road",
                          "joint", "bi_b", "bi_r", "ml_share", "n_osm", "n_google", "n_ms", "land_ha",
                          "med_fp", "green_pct", "p_green", "p_cover", "p_medfp", "livable"],
               "rows": rows}, open(f"{out}/hex_r{res}.json", "w"), separators=(",", ":"))
    rk = e[e.ranked]
    print(f"res{res}: cells {len(e)}, ranked {len(rk)}",
          "bld/ha p50/p90/max", np.round(rk.bld_ha.quantile([.5, .9, 1]).values, 1),
          "road km/km2 p50/p90/max", np.round(rk.road_km_km2.quantile([.5, .9, 1]).values, 1))

export(d9, 9); export(d8, 8)
