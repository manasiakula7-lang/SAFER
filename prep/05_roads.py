"""Road graph from the main OSM roads (block A extraction).

Keeps trunk/primary/secondary/tertiary (+ links). OSM ways share vertices at
junctions, so the graph is built from shared coordinates, then chains of
degree-2 vertices are merged into one edge. Largest connected component only.
Free-flow speeds (km/h): trunk 50, primary 40, secondary 35, tertiary 30, links 25.
Each edge gets its taluk (midpoint) and the 100-yr / 10-yr flood depth at its
midpoint, used later to simulate road blocks.
Outputs:
  road_nodes.csv  node_id, lat, lon
  road_edges.csv  edge_id, u, v, road_type, length_km, speed_kmh, minutes,
                  taluk_id, flood10_m, flood100_m
  road_edges.geojson  simplified geometry for the map
  taluk_road_node.csv taluk_id -> nearest graph node (snap distance)
  taluk_travel_min.csv 63x63 free-flow travel time matrix (minutes)
"""
import glob
import numpy as np
import pandas as pd
import geopandas as gpd
import networkx as nx
import rasterio
from shapely import wkt
from shapely.geometry import LineString
from scipy.spatial import cKDTree
from config import RAW, OUT

SPEED = {"trunk": 50, "primary": 40, "secondary": 35, "tertiary": 30}
f = RAW / "A" / "KERALA_MASTER_DATA" / "04_Geographic_Datasets" / "01_Road_Network" / "kerala_road_network.csv"
d = pd.read_csv(f, usecols=["Road_ID", "Geometry", "Road_Type"])
d = d[d.Road_Type.str.replace("_link", "").isin(SPEED.keys())]

def hav(a, b):
    lat1, lon1, lat2, lon2 = map(np.radians, (a[1], a[0], b[1], b[0]))
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(h))

G = nx.Graph()
for rid, geom, rt in d.itertuples(index=False):
    g = wkt.loads(geom)
    lines = g.geoms if g.geom_type == "MultiLineString" else [g]
    sp = 25 if rt.endswith("_link") else SPEED[rt]
    for ln in lines:
        cs = [(round(x, 6), round(y, 6)) for x, y in ln.coords]
        for a, b in zip(cs, cs[1:]):
            if a == b:
                continue
            L = hav(a, b)
            if G.has_edge(a, b) and G[a][b]["minutes"] <= L / sp * 60:
                continue
            G.add_edge(a, b, length=L, speed=sp, minutes=L / sp * 60, rt=rt.replace("_link", ""))

G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
print("raw vertices", G.number_of_nodes())

# contract degree-2 chains
junction = {n for n in G if G.degree(n) != 2}
edges, seen = [], set()
for j in junction:
    for nb in G[j]:
        if (j, nb) in seen:
            continue
        path = [j, nb]
        while path[-1] not in junction:
            nxt = [x for x in G[path[-1]] if x != path[-2]][0]
            path.append(nxt)
        for a, b in zip(path, path[1:]):
            seen.add((a, b)); seen.add((b, a))
        segs = [G[a][b] for a, b in zip(path, path[1:])]
        edges.append((path, sum(s["length"] for s in segs), sum(s["minutes"] for s in segs),
                      max(segs, key=lambda s: s["length"])["rt"]))
# pure cycles with no junction are ignored (rare)

nodes = sorted({p[0] for p, *_ in edges} | {p[-1] for p, *_ in edges})
nid = {n: i for i, n in enumerate(nodes)}
nd = pd.DataFrame({"node_id": range(len(nodes)), "lon": [n[0] for n in nodes], "lat": [n[1] for n in nodes]})
ed = pd.DataFrame({
    "edge_id": range(len(edges)),
    "u": [nid[p[0]] for p, *_ in edges], "v": [nid[p[-1]] for p, *_ in edges],
    "road_type": [rt for *_, rt in edges],
    "length_km": [round(L, 3) for _, L, _, _ in edges],
    "minutes": [round(m, 3) for _, _, m, _ in edges],
})
ed["speed_kmh"] = (ed.length_km / (ed.minutes / 60)).round(1)
geoms = [LineString(p) for p, *_ in edges]
gdf = gpd.GeoDataFrame(ed, geometry=geoms, crs="EPSG:4326")
mid = gdf.geometry.interpolate(0.5, normalized=True)

taluks = gpd.read_file(OUT / "taluks.geojson")
j = gpd.sjoin(gpd.GeoDataFrame(geometry=mid, crs="EPSG:4326"), taluks[["taluk_id", "geometry"]], how="left", predicate="within")
gdf["taluk_id"] = j.groupby(level=0).taluk_id.first().values

for yr, col in [(10, "flood10_m"), (100, "flood100_m")]:
    p = glob.glob(str(RAW / "D30" / "**" / f"Kerala_Flood_{yr}_yr_Historical.tif"), recursive=True)[0]
    with rasterio.open(p) as r:
        v = np.array([x[0] for x in r.sample([(pt.x, pt.y) for pt in mid])], dtype="float64")
    v[(v < 0) | (v > 1e6)] = 0
    gdf[col] = (v / 100).round(2)

gdf = gdf[gdf.taluk_id.notna()].reset_index(drop=True)  # drop edges outside Kerala
gdf["edge_id"] = range(len(gdf))
keep = set(gdf.u) | set(gdf.v)
nd = nd[nd.node_id.isin(keep)]
gdf.drop(columns="geometry").to_csv(OUT / "road_edges.csv", index=False)
nd.to_csv(OUT / "road_nodes.csv", index=False)
g2 = gdf[["edge_id", "road_type", "taluk_id", "flood100_m", "geometry"]].copy()
g2["geometry"] = g2.geometry.simplify(0.0003)
g2.to_file(OUT / "road_edges.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)

# taluk -> nearest node, travel matrix
H = nx.Graph()
for e in gdf.itertuples():
    if not H.has_edge(e.u, e.v) or H[e.u][e.v]["w"] > e.minutes:
        H.add_edge(e.u, e.v, w=e.minutes)
H = H.subgraph(max(nx.connected_components(H), key=len)).copy()
ndc = nd[nd.node_id.isin(H.nodes)].reset_index(drop=True)
tree = cKDTree(np.c_[ndc.lon * np.cos(np.radians(10.5)), ndc.lat])
dist, idx = tree.query(np.c_[taluks.lon * np.cos(np.radians(10.5)), taluks.lat])
tn = pd.DataFrame({"taluk_id": taluks.taluk_id, "node_id": ndc.node_id.values[idx], "snap_km": (dist * 111).round(2)})
tn.to_csv(OUT / "taluk_road_node.csv", index=False)
M = pd.DataFrame(index=taluks.taluk_id, columns=taluks.taluk_id, dtype=float)
for a, na in zip(tn.taluk_id, tn.node_id):
    L = nx.single_source_dijkstra_path_length(H, na, weight="w")
    M.loc[a] = [round(L.get(nb, np.nan), 1) for nb in tn.node_id]
M.to_csv(OUT / "taluk_travel_min.csv")
print(len(nd), "nodes", len(gdf), "edges", round(gdf.length_km.sum()), "km;",
      "snap km max", tn.snap_km.max(), "; matrix NaN", int(M.isna().sum().sum()),
      "; edges flooded in 100yr", int((gdf.flood100_m > 0).sum()))
