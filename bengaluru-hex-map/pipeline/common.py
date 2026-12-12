"""Shared settings for the Greater Bengaluru hex pipeline."""
import os
import pyarrow.fs as pafs
import pyarrow.dataset as ds
import pyarrow.compute as pc

RELEASE = "2026-11-18.0"  # pinned Overture release
BUCKET = "overturemaps-us-west-2"
# generous bbox around Greater Bengaluru (lon/lat); final clip uses the boundary
BBOX = (77.30, 12.70, 77.95, 13.30)
DATA = os.path.join(os.path.dirname(__file__), "..", "data")


def s3():
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    kw = dict(anonymous=True, region="us-west-2")
    if proxy:
        kw["proxy_options"] = proxy
    return pafs.S3FileSystem(**kw)


def theme_dataset(theme, typ):
    path = f"{BUCKET}/release/{RELEASE}/theme={theme}/type={typ}/"
    return ds.dataset(path, filesystem=s3(), format="parquet")


def bbox_filter(b=BBOX):
    xmin, ymin, xmax, ymax = b
    f = pc.field
    return ((f("bbox", "xmin") < xmax) & (f("bbox", "xmax") > xmin)
            & (f("bbox", "ymin") < ymax) & (f("bbox", "ymax") > ymin))
