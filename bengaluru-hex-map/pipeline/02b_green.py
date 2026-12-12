"""Green share per H3 res 9 cell from Sentinel-2 L2A (AWS open data, sentinel-cogs).
NDVI = (B08 - B04) / (B08 + B04), per-pixel median of three clear dry-season
scenes; a 10 m pixel counts as green when NDVI >= GREEN_NDVI. Water pixels
(Overture water polygons) are excluded. Writes data/out/green_r9.parquet."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import numpy as np, pandas as pd, geopandas as gpd, shapely, h3, rasterio
from rasterio.windows import from_bounds
from rasterio.features import rasterize
import pyarrow.parquet as pq

SCENES = ["S2B_43PGQ_20260122_0_L2A", "S2B_43PGQ_20260201_0_L2A", "S2C_43PGQ_20260206_0_L2A"]
BASE = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/43/P/GQ/2026"
GREEN_NDVI = 0.4
out, raw = os.path.join(DATA, "out"), os.path.join(DATA, "raw")
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
if os.path.exists("/root/.ccr/ca-bundle.crt"):
    os.environ.setdefault("CURL_CA_BUNDLE", "/root/.ccr/ca-bundle.crt")

gba_ll = shapely.geometry.shape(json.load(open(f"{out}/gba_boundary.geojson"))["geometry"])
gba = gpd.GeoSeries([gba_ll], crs=4326).to_crs(32643).iloc[0]
xmin, ymin, xmax, ymax = gba.bounds

ndvis = []
for sid in SCENES:
    m = sid.split("_")[2][4:6].lstrip("0")
    bands = {}
    for b in ["B04", "B08", "SCL"]:
        with rasterio.open(f"{BASE}/{m}/{sid}/{b}.tif") as src:
            win = from_bounds(xmin, ymin, xmax, ymax, src.transform).round_offsets().round_lengths()
            if b == "SCL":  # 20 m -> 10 m
                shape = bands["B04"].shape
                arr = src.read(1, window=win, out_shape=shape)
            else:
                arr = src.read(1, window=win).astype("float32")
                transform = src.window_transform(win)
            bands[b] = arr
    # STAC lists offset -0.1, but vegetation red DNs here are well under 1000, so these
    # COGs are already harmonised: offset is a constant shift either way; use DNs as-is.
    nodata = (bands["B04"] == 0) | (bands["B08"] == 0)
    r, n = bands["B04"], bands["B08"]
    nd = (n - r) / (n + r)
    bad = np.isin(bands["SCL"], [0, 1, 3, 8, 9, 10]) | nodata  # nodata, saturated, shadow, cloud, cirrus
    nd[bad] = np.nan
    ndvis.append(nd); print(sid, nd.shape, f"masked {bad.mean():.3%}")
ndvi = np.nanmedian(np.stack(ndvis), axis=0)
H, W = ndvi.shape
with rasterio.open(f"{raw}/ndvi_median.tif", "w", driver="GTiff", height=H, width=W, count=1, dtype="float32",
                   crs="EPSG:32643", transform=transform, compress="deflate") as dst:
    dst.write(ndvi.astype("float32"), 1)

# rasterize res 9 cells (clipped to GBA) and water
cells = sorted(h3.h3shape_to_cells_experimental(h3.geo_to_h3shape(gba_ll), 9, contain="overlap"))
poly = lambda c: shapely.Polygon([(x, y) for y, x in h3.cell_to_boundary(c)])
hx = gpd.GeoSeries([poly(c) for c in cells], crs=4326).to_crs(32643).intersection(gba)
ids = rasterize(((g, i + 1) for i, g in enumerate(hx) if not g.is_empty), out_shape=(H, W), transform=transform, dtype="int32")
w = pq.read_table(f"{raw}/water.parquet").to_pandas()
w = gpd.GeoSeries.from_wkb(w.geometry, crs=4326)
w = w[w.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(32643)
water = rasterize(((g, 1) for g in w if g.intersects(gba)), out_shape=(H, W), transform=transform, dtype="uint8").astype(bool)

ok = (ids > 0) & ~water & ~np.isnan(ndvi)
idx = ids[ok] - 1
tot = np.bincount(idx, minlength=len(cells))
grn = np.bincount(idx, weights=(ndvi[ok] >= GREEN_NDVI), minlength=len(cells))
mnd = np.bincount(idx, weights=ndvi[ok], minlength=len(cells))
df = pd.DataFrame({"h3": cells, "px": tot, "green_px": grn, "ndvi_sum": mnd})
df[df.px > 0].to_parquet(f"{out}/green_r9.parquet")
print("cells", (df.px > 0).sum(), "GBA green share", round(grn.sum() / tot.sum() * 100, 1), "%")
