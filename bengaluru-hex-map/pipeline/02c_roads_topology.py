"""Re-extract the drivable road segments with their connectors (intersections and
other nodes along each segment) for street-structure metrics."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import pyarrow.parquet as pq, shapely
gba = shapely.geometry.shape(json.load(open(os.path.join(DATA, "out", "gba_boundary.geojson")))["geometry"])
CLS = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street"]
t = theme_dataset("transportation", "segment").to_table(
    columns=["id", "class", "geometry", "connectors"],
    filter=bbox_filter(gba.buffer(0.01).bounds) & (pc.field("subtype") == "road") & pc.field("class").isin(CLS))
pq.write_table(t, os.path.join(DATA, "raw", "roads_topo.parquet")); print(t.num_rows)
