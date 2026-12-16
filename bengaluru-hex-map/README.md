# Greater Bengaluru density hex map

H3 hex map of Greater Bengaluru (GBA, the 5 city corporations, about 717 km²) showing
building density, road and building concentration, green cover, street structure and a
livability score. Static web page (`web/index.html`) plus a Python pipeline that builds
its data from open sources.

## Run the map

    cd web && python -m http.server 8000    # then open http://localhost:8000

The page loads deck.gl 9.4.2 and h3-js 4.5.0 from unpkg. The satellite basemap is
bundled as JPEG tiles in `web/sat/`.

The left panel has three sections: Roads (simple grey or coloured by type), Hexagons
(building density, road density, livability score, green share, street grid, block size;
10 ha cells only) and other layers (metro, water, boundaries). The other metrics
(both packed tight, building × road mix, coverage, gaps, building size, data source) and
the 74 ha cells are still in the data files but no longer shown.

## Rebuild the data

All FOSS: pyarrow, shapely, geopandas, h3, rasterio, pillow. Reads a pinned Overture
release straight from its public S3 bucket and Sentinel-2 from AWS `sentinel-cogs`.
Settings (release, bbox) live in `pipeline/common.py`.

    pip install pyarrow shapely geopandas h3 rasterio pillow pandas numpy
    python pipeline/01_boundary.py          # GBA = union of 5 city corporations (OSM via Overture divisions)
    python pipeline/02_extract.py           # buildings, drivable roads, water in the GBA bbox -> data/raw
    python pipeline/02b_green.py            # Sentinel-2 NDVI green share per res 9 cell -> data/out/green_r9.parquet
    python pipeline/02c_roads_topology.py   # roads with connectors
    python pipeline/03_metrics.py           # H3 res 9 + res 8 metrics -> data/out/hex_r9.json, hex_r8.json (+ parquet)
    python pipeline/04_context.py           # water, major roads, outlines for the map -> data/out/context.json
    python pipeline/05_metro.py             # Namma Metro lines by status (OSM via Overture rail) -> data/out/metro.json
    python pipeline/06_satellite.py         # Sentinel-2 true-colour basemap tiles -> web/sat/ (about 5.8 MB)
    cp data/out/{hex_r8.json,hex_r9.json,context.json,metro.json} web/
    python pipeline/07_structure.py         # intersections, dead ends, straight runs, orientation, blocks, building gaps -> data/out/structure_r9.parquet
    python pipeline/check_structure.py all  # reference areas + city-wide k=1 disk metrics
    python pipeline/score_test.py           # compares candidate formulas -> data/score_candidates.csv
    python pipeline/08_livability.py        # final livability score -> patches web/hex_r*.json

## Ward map

`web/wards.html` shows the 369 final GBA wards (Dec 2025) over the same Sentinel-2
basemap, shaded by corporation, with zone and corporation borders and ward details on hover.

    python pipeline/09_wards.py             # -> web/wards.json, zones.json, corporations.json

It reads kaun-city/kaun's GeoJSON copy of OpenCity's "GBA Final Wards Map With Population -
Dec 2025" KML at a pinned commit, because data.opencity.in blocks scripts. Pass another copy
as the first argument to use it. Corporation and zone borders are made by merging the wards.

## Road hierarchy

The main map has a "Road hierarchy" layer that colours every road by type, following the
urban road classes of IRC 86-2018 and the Indian OSM tagging convention:

| Tier | Type | OSM `highway` |
|---|---|---|
| 1 | Expressway / elevated | motorway |
| 2 | Highway and ring road (NH radials, ORR) | trunk |
| 3 | Arterial (state highways, major city roads) | primary |
| 4 | Sub-arterial | secondary |
| 5 | Collector | tertiary, unclassified |
| 6 | Local street | residential, living_street |
| 7 | Service road | service |
| 8 | Type unknown | road |

Local streets named "... Main Road" or "... Feet Road" are flagged (`m` in the data) but
stay in tier 6. Km per tier are in `data/road_tiers_km.csv`.

    python pipeline/10_road_hierarchy.py    # -> web/roads_major.json (tiers 1-5), web/roads_minor.json (6-8)

The minor file (about 9 MB, 1.8 MB gzipped) loads only when tiers 6 to 8 are switched on.

`python pipeline/check_areas.py` prints the reference-area check (`data/reference_areas.csv`).

The pipeline writes to `data/raw/` and `data/out/` (both git-ignored). The small derived
tables committed in `data/` are copies of those outputs, kept for reference.

DuckDB spatial was planned but its extensions could not be downloaded in the build
environment; the SQL route can be swapped in without changing outputs.

## Metrics

- **Building density**: building count per hectare of land.
- **Road and building concentration**: cells where both road length and building
  coverage are high (not a ratio).
- **Green share**: share of the cell with NDVI ≥ 0.4, median of three clear Sentinel-2
  scenes, Jan–Feb 2026.
- Building coverage, median footprint, street grid order, block size and building gaps
  are also shown as their own views.

## Livability score (v2.1)

A weighted mean of five city-wide percentile ranks, each measured on the k=1 disk
(about 73 ha) around a res 9 cell:

| Component | Better when | Weight |
|---|---|---|
| Green share | higher | 1 |
| Building density (bldg/ha) | lower | 1 |
| Street block size | larger | 1 |
| Gap between buildings | larger | 1 |
| Local street-grid order | higher | 0.5 |

Grid order is computed per 10 ha cell and then length-weighted over the disk, so areas
whose grids point different ways from block to block (for example Koramangala) are not
penalised. The weighted mean is re-expressed as a city percentile (0–100). Cells whose
disk has fewer than 5 buildings/ha are treated as non-residential (campuses, parks,
farmland) and get no score. Res 8 values are land-weighted means of their res 9
children, ranked again.

The weights were chosen against 15 reference areas judged by eye (`data/reference_areas.csv`,
`data/reference_structure.csv`); all 15 come out in the expected order. Candidate formulas
and their scores are in `data/score_candidates.csv`. The earlier v1 score,
(2 × green rank + low-coverage rank + low-density rank) / 4, is kept as `livable_v1` in the
web JSON.

## Licence and attribution

Code: MIT (see `LICENSE` at the repository root).

Data in `data/` and `web/` is derived from:

- **Overture Maps Foundation** (release 2026-11-18.0), which includes
  © OpenStreetMap contributors, available under the
  [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/);
  Google Open Buildings (CC BY 4.0); and Microsoft Building Footprints (ODbL).
  The derived databases are shared under the ODbL.
- **Contains modified Copernicus Sentinel-2 data 2026**, accessed via the
  AWS Sentinel-2 COGs open data collection.
