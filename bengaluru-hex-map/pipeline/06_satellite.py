"""Sentinel-2 true-colour basemap for the web map: median of the TCI (true colour,
8-bit) images of three clear scenes, reprojected to Web Mercator and cut into
JPEG tiles that deck.gl BitmapLayers place by their lon/lat bounds."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import numpy as np, shapely, rasterio
from rasterio.warp import transform_bounds, reproject, Resampling, calculate_default_transform
from rasterio.windows import from_bounds
from PIL import Image

SCENES = ["S2B_43PGQ_20260122_0_L2A", "S2B_43PGQ_20260201_0_L2A", "S2C_43PGQ_20260206_0_L2A"]
BASE = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/43/P/GQ/2026"
TILES = 3            # 3 x 3 tiles
QUALITY = 80
if os.path.exists("/root/.ccr/ca-bundle.crt"):
    os.environ.setdefault("CURL_CA_BUNDLE", "/root/.ccr/ca-bundle.crt")
out = os.path.join(DATA, "out")
web = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "sat")
os.makedirs(web, exist_ok=True)

gba = shapely.geometry.shape(json.load(open(f"{out}/gba_boundary.geojson"))["geometry"])
lon0, lat0, lon1, lat1 = gba.buffer(0.04).bounds
stack = []
for sid in SCENES:
    m = sid.split("_")[2][4:6].lstrip("0")
    with rasterio.open(f"{BASE}/{m}/{sid}/TCI.tif") as src:
        b = transform_bounds(4326, src.crs, lon0, lat0, lon1, lat1)
        win = from_bounds(*b, src.transform).round_offsets().round_lengths()
        arr = src.read(window=win); tr = src.window_transform(win); crs = src.crs
    stack.append(arr); print(sid, arr.shape)
tci = np.median(np.stack(stack), axis=0).astype("uint8")

# reproject to Web Mercator
dst_tr, W, H = calculate_default_transform(crs, "EPSG:3857", tci.shape[2], tci.shape[1],
                                          *rasterio.transform.array_bounds(tci.shape[1], tci.shape[2], tr))
merc = np.zeros((3, H, W), "uint8")
for i in range(3):
    reproject(tci[i], merc[i], src_transform=tr, src_crs=crs, dst_transform=dst_tr, dst_crs="EPSG:3857",
              resampling=Resampling.bilinear)
# gentle stretch: TCI is dark over cities; per-band 1-99.5 percentile + gamma
img = merc.astype("float32")
valid = merc.sum(0) > 0
for i in range(3):
    lo, hi = np.percentile(img[i][valid], [1, 99.5])
    img[i] = np.clip((img[i] - lo) / (hi - lo), 0, 1) ** 0.85 * 255
img = np.moveaxis(img.astype("uint8"), 0, -1)

meta = []
xs, ys = np.linspace(0, W, TILES + 1).astype(int), np.linspace(0, H, TILES + 1).astype(int)
for r in range(TILES):
    for c in range(TILES):
        x0, x1, y0, y1 = xs[c], xs[c + 1], ys[r], ys[r + 1]
        name = f"s2_{r}{c}.jpg"
        Image.fromarray(img[y0:y1, x0:x1]).save(f"{web}/{name}", quality=QUALITY, optimize=True, progressive=True)
        mx0, my0 = dst_tr * (x0, y1); mx1, my1 = dst_tr * (x1, y0)
        bl = transform_bounds("EPSG:3857", 4326, mx0, my0, mx1, my1)
        meta.append({"f": f"sat/{name}", "b": [round(v, 6) for v in bl]})
json.dump(meta, open(f"{web}/tiles.json", "w"))
print(W, H, sum(os.path.getsize(f"{web}/{m['f'][4:]}") for m in meta) // 1024, "KB")
