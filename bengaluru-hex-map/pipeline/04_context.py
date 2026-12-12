"""Context layers for the web map (no external basemap can load in the private
page): water, major roads, corporation outlines and place labels, simplified."""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
from common import *
import geopandas as gpd, shapely, pyarrow.parquet as pq
raw, out = os.path.join(DATA, "raw"), os.path.join(DATA, "out")
gba = shapely.geometry.shape(json.load(open(f"{out}/gba_boundary.geojson"))["geometry"])
view = gba.buffer(0.03)

def fc(gdf, props, tol, prec=5):
    g = gdf.copy(); g["geometry"] = shapely.set_precision(g.geometry.simplify(tol), 10**-prec)
    g = g[~g.geometry.is_empty]
    return json.loads(g[props + ["geometry"]].to_json(drop_id=True))

w = pq.read_table(f"{raw}/water.parquet").to_pandas()
w = gpd.GeoDataFrame(w, geometry=gpd.GeoSeries.from_wkb(w.geometry), crs=4326)
w = w[w.geom_type.isin(["Polygon", "MultiPolygon"]) & ~w["class"].isin(["swimming_pool", "sea"])]
w = w[w.intersects(view) & (w.to_crs(32643).area > 2000)]
r = pq.read_table(f"{raw}/roads.parquet").to_pandas()
r = gpd.GeoDataFrame(r, geometry=gpd.GeoSeries.from_wkb(r.geometry), crs=4326)
r = r[r["class"].isin(["motorway", "trunk", "primary", "secondary"]) & r.intersects(view)]
corp = gpd.read_file(f"{out}/gba_corporations.geojson")
corp["geometry"] = corp.boundary
corp["name"] = corp["name"].str.replace("Bengaluru ", "").str.replace(" City Corporation", "")

# labels: Overture locality / neighbourhood areas inside GBA, label at a representative point
d = theme_dataset("divisions", "division_area").to_table(
    columns=["names", "subtype", "class", "geometry"], filter=bbox_filter(gba.bounds)
    & pc.field("subtype").isin(["locality", "neighborhood"])).to_pandas()
d = gpd.GeoDataFrame({"name": [n["primary"] for n in d["names"]], "subtype": d["subtype"]},
                     geometry=gpd.GeoSeries.from_wkb(d.geometry), crs=4326)
d = d[~d.name.str.contains("City Corporation") & ~d.name.str.fullmatch("Bengaluru")]
d["a"] = d.to_crs(32643).area / 1e6
d = d[d.representative_point().within(gba)].sort_values("a", ascending=False).drop_duplicates("name")
labels = [{"n": n, "p": [round(p.x, 4), round(p.y, 4)], "a": round(a, 2)}
          for n, p, a in zip(d.name, d.representative_point(), d.a)]

ctx = {"water": fc(w, ["class"], 0.00008, 4), "roads": fc(r.dissolve("class").reset_index().assign(geometry=lambda g: g.geometry.line_merge()), ["class"], 0.0001, 4),
       "corps": fc(corp, ["name"], 0.0001, 4),
       "boundary": fc(gpd.GeoDataFrame({"n": [1]}, geometry=[gba], crs=4326), [], 0.0001, 4), "labels": labels}
json.dump(ctx, open(f"{out}/context.json", "w"), separators=(",", ":"))
print({k: len(v["features"]) if isinstance(v, dict) and "features" in v else len(v) if isinstance(v, list) else 1 for k, v in ctx.items()},
      os.path.getsize(f"{out}/context.json") // 1024, "KB")
