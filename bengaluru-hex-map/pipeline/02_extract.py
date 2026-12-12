"""Extract Overture buildings, drivable road segments and water polygons that
touch the GBA boundary's bounding box, and save them as local GeoParquet-ish
files (WKB geometry column)."""
import sys, os, json, time
sys.path.insert(0, os.path.dirname(__file__))
from common import *
import pyarrow as pa, pyarrow.parquet as pq
import shapely

out = os.path.join(DATA, "raw")
gba = shapely.geometry.shape(json.load(open(os.path.join(DATA, "out", "gba_boundary.geojson")))["geometry"])
b = gba.buffer(0.01).bounds
ROAD_CLASSES = ["motorway", "trunk", "primary", "secondary", "tertiary",
                "unclassified", "residential", "living_street"]

def pull(theme, typ, cols, extra=None, name=None):
    t0 = time.time()
    f = bbox_filter(b)
    if extra is not None:
        f = f & extra
    t = theme_dataset(theme, typ).to_table(columns=cols, filter=f)
    pq.write_table(t, f"{out}/{name}.parquet")
    print(name, t.num_rows, f"{time.time()-t0:.0f}s")

which = sys.argv[1:] or ["water", "roads", "buildings"]
if "water" in which:
    pull("base", "water", ["id", "subtype", "class", "geometry"], name="water")
if "roads" in which:
    pull("transportation", "segment", ["id", "subtype", "class", "geometry"],
         (pc.field("subtype") == "road") & pc.field("class").isin(ROAD_CLASSES), name="roads")
if "buildings" in which:
    pull("buildings", "building", ["id", "geometry", "sources", "bbox"], name="buildings")
