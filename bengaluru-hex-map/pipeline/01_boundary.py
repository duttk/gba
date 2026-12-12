"""Build the Greater Bengaluru (GBA) boundary as the union of its five city
corporations, taken from Overture divisions (sourced from OpenStreetMap)."""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
from common import *
import shapely
from shapely import wkb
from shapely.ops import unary_union

CORPS = ["Bengaluru Central City Corporation", "Bengaluru East City Corporation",
         "Bengaluru North City Corporation", "Bengaluru South City Corporation",
         "Bengaluru West City Corporation"]
d = theme_dataset("divisions", "division_area")
t = d.to_table(columns=["id", "names", "subtype", "class", "geometry", "sources"],
               filter=bbox_filter() & (pc.field("subtype") == "locality"))
feats, geoms = [], []
for r in t.to_pylist():
    n = r["names"]["primary"]
    if n in CORPS and r["class"] == "land":
        g = wkb.loads(r["geometry"]); geoms.append(g)
        src = [s.get("record_id") for s in (r["sources"] or [])]
        print(n, round(g.area, 5), src)
        feats.append({"type": "Feature", "properties": {"name": n},
                      "geometry": shapely.geometry.mapping(g)})
assert len(geoms) == 5, f"found {len(geoms)} corporations"
gba = unary_union(geoms).buffer(0)
out = os.path.join(DATA, "out")
json.dump({"type": "FeatureCollection", "features": feats}, open(f"{out}/gba_corporations.geojson", "w"))
json.dump({"type": "Feature", "properties": {"name": "Greater Bengaluru (union of 5 corporations)"},
           "geometry": shapely.geometry.mapping(gba)}, open(f"{out}/gba_boundary.geojson", "w"))
print("bounds", gba.bounds, "parts", len(getattr(gba, "geoms", [gba])))
