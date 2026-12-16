# maps

Exploring open map data with FOSS tools (H3 hexes, GeoPandas, deck.gl).

- [`bengaluru-hex-map/`](bengaluru-hex-map/): building density, road and building
  concentration, green cover and a livability score for Greater Bengaluru on H3 hexes.

Code is MIT licensed (see `LICENSE`). Data files are derived from Overture Maps /
OpenStreetMap (ODbL) and Copernicus Sentinel-2; see the attribution section in
[`bengaluru-hex-map/README.md`](bengaluru-hex-map/README.md).

## Live map

`bengaluru-hex-map/web/` is published to GitHub Pages by
[`.github/workflows/pages.yml`](.github/workflows/pages.yml) on every push to `main`
that touches that folder. With the repository named `gba`, the map is at
https://duttk.github.io/gba/ and the ward map at https://duttk.github.io/gba/wards.html.
