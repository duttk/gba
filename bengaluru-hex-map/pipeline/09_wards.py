"""GBA 369 final wards (Dec 2025) -> web/wards.json, web/zones.json, web/corporations.json.

Source: OpenCity "GBA Final Wards Map With Population - Dec 2025"
(gba-369-wards-december-2025.kml, dataset gba-wards-delimitation-2025). data.opencity.in
blocks scripted downloads, so by default this reads kaun-city/kaun's GeoJSON conversion of
that KML at a pinned commit. Pass a local path (the KML converted to GeoJSON, or kaun's file)
as the first argument to use another copy.

Corporation and zone borders are made by dissolving the wards, so no ward crosses them.
Population (2011-based) is dropped.
"""
import json
import os
import sys
import urllib.request

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import mapping

HERE = os.path.dirname(__file__)
WEB = os.path.join(HERE, "..", "web")
RAW = os.path.join(HERE, "..", "data", "raw")
SRC_URL = ("https://raw.githubusercontent.com/kaun-city/kaun/"
           "e056ae8bd2253ae3b9e067ef2cbffd20b8693b42/apps/web/public/bengaluru-gba-369.geojson")
CRS = "EPSG:32643"  # UTM 43N, metres
TOL = 5.0           # simplification tolerance, m
EXPECT_KM2 = 717.2


def load():
    if len(sys.argv) > 1:
        return gpd.read_file(sys.argv[1])
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, "gba369_wards_dec2025.geojson")
    if not os.path.exists(path):
        urllib.request.urlretrieve(SRC_URL, path)
    return gpd.read_file(path)


def polys(geoms):
    """make_valid, then keep only polygon parts (drops stray lines/points)."""
    out = []
    for g in shapely.make_valid(geoms):
        if g.geom_type in ("Polygon", "MultiPolygon"):
            out.append(g)
        else:
            parts = [p for p in getattr(g, "geoms", []) if p.geom_type in ("Polygon", "MultiPolygon")]
            out.append(shapely.union_all(parts))
    return np.array(out, dtype=object)


def round_coords(obj, nd=5):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(obj[0], nd), round(obj[1], nd)]
        return [round_coords(o, nd) for o in obj]
    return obj


def fc(gdf, props):
    feats = []
    for _, r in gdf.to_crs(4326).iterrows():
        g = mapping(r.geometry)
        feats.append({"type": "Feature",
                      "properties": {k: (r[k].item() if hasattr(r[k], "item") else r[k]) for k in props},
                      "geometry": {"type": g["type"], "coordinates": round_coords(g["coordinates"])}})
    return {"type": "FeatureCollection", "features": feats}


def label_point(geom):
    # largest part's pole of inaccessibility, so the label sits inside the shape
    parts = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
    big = max(parts, key=lambda p: p.area)
    return shapely.maximum_inscribed_circle(big, 10).coords[0]


def main():
    w = load().set_crs(4326, allow_override=True).to_crs(CRS)
    w["geometry"] = polys(w.geometry.values)
    w["ward_no"] = w.ward_no.astype(int)
    w["key"] = w.corporation + "-" + w.ward_no.astype(str)
    w["zone_label"] = w.zone_name + " (Zone " + w.zone.str.extract(r"(\d+)$")[0] + ")"
    w = w.rename(columns={"assembly_constituency": "assembly"})

    # checks on the source
    assert len(w) == 369 and w.key.nunique() == 369, f"expected 369 unique wards, got {len(w)}/{w.key.nunique()}"
    assert w.corporation.nunique() == 5, w.corporation.unique()
    for c in ["ward_name", "corporation", "assembly", "division", "subdivision", "zone_name"]:
        assert w[c].notna().all() and (w[c].astype(str).str.strip() != "").all(), f"missing {c}"
    km2 = w.area.sum() / 1e6
    assert abs(km2 - EXPECT_KM2) / EXPECT_KM2 < 0.01, f"area {km2:.1f} km2"

    # simplify as a coverage so neighbours keep shared edges
    w["geometry"] = polys(shapely.coverage_simplify(w.geometry.values, TOL))
    w = w[~w.geometry.is_empty]
    assert len(w) == 369

    # overlaps / gaps after simplification
    union = shapely.union_all(w.geometry.values)
    overlap_ha = (w.area.sum() - union.area) / 1e4
    parts = list(union.geoms) if union.geom_type == "MultiPolygon" else [union]
    gaps = [shapely.Polygon(r) for p in parts for r in p.interiors]
    gap_ha = max([g.area for g in gaps] + [0]) / 1e4
    assert overlap_ha < 0.5 and gap_ha < 0.5, f"overlap {overlap_ha:.2f} ha, largest gap {gap_ha:.2f} ha"

    zones = w.dissolve(["corporation", "zone_name", "zone_label"]).reset_index()
    corps = w.dissolve("corporation").reset_index()
    corps["n_wards"] = corps.corporation.map(w.corporation.value_counts())
    corps["area_km2"] = (corps.area / 1e6).round(1)
    lp = gpd.GeoSeries([shapely.Point(label_point(g)) for g in corps.geometry], crs=CRS).to_crs(4326)
    corps["label"] = [[round(p.x, 5), round(p.y, 5)] for p in lp]
    wl = gpd.GeoSeries([shapely.Point(label_point(g)) for g in w.geometry], crs=CRS).to_crs(4326)
    w["label"] = [[round(p.x, 5), round(p.y, 5)] for p in wl]

    os.makedirs(WEB, exist_ok=True)
    wp = ["key", "ward_no", "ward_name", "corporation", "assembly", "division", "subdivision", "zone_label", "label"]
    out = {"wards.json": fc(w, wp),
           "zones.json": fc(zones, ["corporation", "zone_label"]),
           "corporations.json": fc(corps, ["corporation", "n_wards", "area_km2", "label"])}
    for name, obj in out.items():
        with open(os.path.join(WEB, name), "w") as f:
            json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    print(f"{len(w)} wards, {w.corporation.nunique()} corporations, {len(zones)} zones "
          f"({zones.groupby('corporation').size().to_dict()}), {km2:.1f} km2; "
          f"overlap {overlap_ha:.3f} ha, largest gap {gap_ha:.3f} ha")
    for name in out:
        print(f"  web/{name}: {os.path.getsize(os.path.join(WEB, name)) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
