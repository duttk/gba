"""Street-structure and building-spacing metrics per H3 res 9 cell.

Runs and orientation use local streets only (residential, unclassified, living).
Network (drivable roads, Overture segments split at their connectors):
  int_km2     intersections (3+ way) per km2 of land
  four_way    share of intersections that are 4+ way
  dead_end    dead ends / (dead ends + intersections)
  run_m       length-weighted mean length of 'straight runs': streets followed
              straight through intersections (turn < 25 deg)
  orth        intersections whose arms all meet at about 90 or 180 deg (+-15)
  orient_hist 36-bin (5 deg) length-weighted bearing histogram -> orientation order
Blocks (polygons enclosed by those roads): median area (ha), median rectangularity
Buildings: gap to the nearest other footprint (m), median per cell
Writes data/out/structure_r9.parquet."""
import sys, os, json, math, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA
import numpy as np, pandas as pd, geopandas as gpd, shapely, h3, pyarrow.parquet as pq
from collections import defaultdict
raw, out = os.path.join(DATA, "raw"), os.path.join(DATA, "out")
UTM = 32643
T = time.time
t0 = T()
gba_ll = shapely.geometry.shape(json.load(open(f"{out}/gba_boundary.geojson"))["geometry"])
gba = gpd.GeoSeries([gba_ll], crs=4326).to_crs(UTM).iloc[0]
to_cell = lambda xs, ys: [h3.latlng_to_cell(y, x, 9) for x, y in zip(xs, ys)]
def cells_of(geoms_utm):
    p = gpd.GeoSeries(geoms_utm, crs=UTM).to_crs(4326)
    return to_cell(p.x, p.y)

# ---------- 1. split segments at connectors -> pieces between nodes
r = pq.read_table(f"{raw}/roads_topo.parquet").to_pandas()
geo = gpd.GeoSeries.from_wkb(r.geometry, crs=4326).to_crs(UTM).values
pieces = []  # (u, v, geom)
pcls = []
for g, cons, cl in zip(geo, r.connectors, r['class']):
    cons = sorted(cons, key=lambda c: c["at"])
    L = g.length
    for a, b in zip(cons[:-1], cons[1:]):
        if b["at"] - a["at"] <= 0: continue
        sub = shapely.ops.substring(g, a["at"] * L, b["at"] * L)
        if sub.length > 0: pieces.append((a["connector_id"], b["connector_id"], sub)); pcls.append(cl)
print("pieces", len(pieces), f"{T()-t0:.0f}s")
deg = defaultdict(int); npos = {}
for u, v, g in pieces:
    deg[u] += 1; deg[v] += 1
    npos.setdefault(u, g.coords[0]); npos.setdefault(v, g.coords[-1])

# ---------- 2. merge degree-2 chains into edges between junctions
adj = defaultdict(list)
for i, (u, v, g) in enumerate(pieces):
    adj[u].append(i); adj[v].append(i)
used = np.zeros(len(pieces), bool); edges = []  # (start_node, end_node, [piece ids])
def walk(start, pid):
    chain, node = [pid], start
    while True:
        u, v, _ = pieces[chain[-1]]; nxt = v if u == node else u
        if deg[nxt] != 2 or nxt == start: return chain, nxt
        cand = [p for p in adj[nxt] if p != chain[-1] and not used[p]]
        if not cand: return chain, nxt
        used[cand[0]] = True; chain.append(cand[0]); node = nxt
for n, ps in adj.items():
    if deg[n] == 2: continue
    for p in ps:
        if used[p]: continue
        used[p] = True; chain, end = walk(n, p); edges.append((n, end, chain))
for p in np.where(~used)[0]:  # pure loops of degree-2 nodes
    used[p] = True; edges.append((pieces[p][0], pieces[p][1], [p]))
elen = np.array([sum(pieces[p][2].length for p in ch) for _, _, ch in edges])
print("edges", len(edges), f"{T()-t0:.0f}s")

# ---------- 3. straight runs through junctions
def leave_vec(node, chain):
    u, v, g = pieces[chain[0]]
    if u == node:
        p0, p1 = g.interpolate(0), g.interpolate(min(20, g.length))
    else:
        p0, p1 = g.interpolate(g.length), g.interpolate(max(0, g.length - 20))
    return math.atan2(p1.y - p0.y, p1.x - p0.x)
parent = list(range(len(edges)))
def find(i):
    while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
    return i
inc = defaultdict(list)
for ei, (a, b, ch) in enumerate(edges):
    inc[a].append((ei, leave_vec(a, ch)))
    inc[b].append((ei, leave_vec(b, ch[::-1]) if False else None))
# leave vector at end node: walk chain from the end
for ei, (a, b, ch) in enumerate(edges):
    lst = inc[b]
    for k, (e2, ang) in enumerate(lst):
        if e2 == ei and ang is None:
            u, v, g = pieces[ch[-1]]
            if v == b: p0, p1 = g.interpolate(g.length), g.interpolate(max(0, g.length - 20))
            else: p0, p1 = g.interpolate(0), g.interpolate(min(20, g.length))
            lst[k] = (ei, math.atan2(p1.y - p0.y, p1.x - p0.x)); break
orth = {}
for n, lst in inc.items():
    if deg[n] < 3 or len(lst) < 3: continue
    a = sorted(x[1] % (2 * math.pi) for x in lst)
    gaps = [(a[(k + 1) % len(a)] - a[k]) % (2 * math.pi) for k in range(len(a))]
    orth[n] = all(min(abs(math.degrees(g) - t) for t in (90, 180, 270)) <= 15 for g in gaps)
for n, lst in inc.items():
    if deg[n] < 3: continue
    pairs = []
    for i in range(len(lst)):
        for j in range(i + 1, len(lst)):
            if lst[i][0] == lst[j][0]: continue
            d = abs((lst[i][1] - lst[j][1] + math.pi) % (2 * math.pi) - math.pi)  # angle between leaving dirs
            defl = math.pi - d
            if defl < math.radians(25): pairs.append((defl, i, j))
    taken = set()
    for defl, i, j in sorted(pairs):
        if i in taken or j in taken: continue
        taken |= {i, j}; parent[find(lst[i][0])] = find(lst[j][0])
roots = np.array([find(i) for i in range(len(edges))])
runlen = pd.Series(elen).groupby(roots).transform("sum").values
print("runs", len(set(roots)), f"{T()-t0:.0f}s")

# ---------- 4. per-cell network stats
nodes = pd.DataFrame({"id": list(deg), "deg": [deg[k] for k in deg]})
xy = np.array([npos[k] for k in nodes.id])
inside = shapely.contains_xy(gba, xy[:, 0], xy[:, 1])
nodes = nodes[inside]; xy = xy[inside]
nodes["h3"] = cells_of(shapely.points(xy))
nodes["orth"] = nodes.id.map(orth).fillna(False).astype(bool) & (nodes.deg >= 3)
ns = nodes.assign(i3=nodes.deg >= 3, i4=nodes.deg >= 4, d1=nodes.deg == 1).groupby("h3")[["i3", "i4", "d1", "orth"]].sum()
# edge pieces -> cells by midpoint, carrying run length and bearing
pe = np.repeat(np.arange(len(edges)), [len(ch) for _, _, ch in edges])
pid = np.array([p for _, _, ch in edges for p in ch])
LOCAL = {'residential', 'unclassified', 'living_street'}
loc = np.array([pcls[p] in LOCAL for p in pid])
pg = np.array([pieces[p][2] for _, _, ch in edges for p in ch], dtype=object)
mid = shapely.line_interpolate_point(pg, 0.5, normalized=True)
ok = shapely.contains_xy(gba, shapely.get_x(mid), shapely.get_y(mid)) & loc  # local streets only
pe, pg, mid = pe[ok], pg[ok], mid[ok]
pc_ = cells_of(mid)
plen = shapely.length(pg)
st, en = shapely.get_point(pg, 0), shapely.get_point(pg, -1)
bear = np.degrees(np.arctan2(shapely.get_x(en) - shapely.get_x(st), shapely.get_y(en) - shapely.get_y(st))) % 180
P = pd.DataFrame({"h3": pc_, "len": plen, "run": runlen[pe], "bin": (bear // 5).astype(int) % 36})
P["runw"] = P.run * P.len
es = P.groupby("h3").agg(len_m=("len", "sum"), runw=("runw", "sum"))
hist = P.pivot_table(index="h3", columns="bin", values="len", aggfunc="sum", fill_value=0)
hist = hist.reindex(columns=range(36), fill_value=0)
hist.columns = [f"b{c}" for c in hist.columns]
print("network stats", f"{T()-t0:.0f}s")

# ---------- 5. blocks
lines = shapely.union_all(np.array([p[2] for p in pieces], dtype=object))
blocks = gpd.GeoSeries(list(shapely.get_parts(shapely.polygonize(shapely.get_parts(lines)))), crs=UTM)
blocks = blocks[blocks.area > 200]
rp = blocks.representative_point()
blocks = blocks[shapely.contains_xy(gba, rp.x, rp.y)]
rp = blocks.representative_point()
mrr = shapely.minimum_rotated_rectangle(blocks.values)
B = pd.DataFrame({"h3": cells_of(rp.values), "area_ha": blocks.area.values / 1e4,
                  "rect": blocks.area.values / shapely.area(mrr)})
bs = B.groupby("h3").agg(block_ha=("area_ha", "median"), rect=("rect", "median"), n_blocks=("area_ha", "size"))
print("blocks", len(B), f"{T()-t0:.0f}s")

# ---------- 6. building spacing: gap to nearest other footprint
b = pq.read_table(f"{raw}/buildings.parquet", columns=["geometry"]).to_pandas()
bg = gpd.GeoSeries.from_wkb(b.geometry, crs=4326).to_crs(UTM)
cen = bg.centroid
keep = shapely.contains_xy(gba, cen.x, cen.y)
bg, cen = bg[keep].reset_index(drop=True), cen[keep].reset_index(drop=True)
tree = shapely.STRtree(bg.values)
(idx, dist) = tree.query_nearest(bg.values, exclusive=True, return_distance=True, all_matches=False, max_distance=200)
gap = pd.Series(dist, index=idx[0]).groupby(level=0).min().reindex(range(len(bg))).fillna(200).values
G = pd.DataFrame({"h3": cells_of(cen.values), "gap": gap})
gs = G.groupby("h3").agg(gap_m=("gap", "median"), touch=("gap", lambda s: (s < 0.5).mean()))
print("spacing", f"{T()-t0:.0f}s")

S = ns.join(es, how="outer").join(hist, how="outer").join(bs, how="outer").join(gs, how="outer")
S.reset_index(names="h3").to_parquet(f"{out}/structure_r9.parquet")
print("done", len(S), f"{T()-t0:.0f}s")
