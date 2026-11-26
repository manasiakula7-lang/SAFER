"""Pick 3-4 simulated relief centres per district from the real camp list.

Source: KSDMA Monsoon-Camp-Details-ALL-Kerala.xlsx (6,377 designated camps).
Rule: 4 centres in districts with >= 4 taluks, else 3  -> 52 centres.
Method per district:
  1. keep camps with valid coordinates inside the district;
  2. k-means (k = 3/4) on the camp locations (camps follow settlements),
     so centres are spread across the populated parts of the district;
  3. in each cluster choose the camp maximising
        capacity (log)  + 0.5 if government-owned
        - 2 if inside the 100-yr flood zone  - 0.3 * km to the main road graph
     i.e. large, public, dry, and reachable buildings.
     A pick closer than 12 km to an already chosen centre is skipped.
Each taluk's home centre = the centre in its district with the shortest
free-flow road travel time.
Outputs: relief_centres.csv, taluk_home_centre.csv
"""
import glob
import re
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from scipy.cluster.vq import kmeans2
from scipy.spatial import cKDTree
from config import RAW, OUT, DISTRICTS

np.random.seed(7)
x = pd.read_excel(RAW / "D" / "Item 25" / "Monsoon-Camp-Details-ALL-Kerala.xlsx")
x = x.rename(columns={"Y": "lat", "X": "lon"})
x["capacity"] = pd.to_numeric(x.Capacity.astype(str).str.extract(r"(\d+)")[0], errors="coerce")
x["govt"] = x.Ownership.astype(str).str.lower().str.startswith(("gov", "pub", "lsg", "panch", "munic"))
x = x[pd.to_numeric(x.lat, errors="coerce").between(8, 13) & pd.to_numeric(x.lon, errors="coerce").between(74.5, 77.6)]
x["lat"] = x.lat.astype(float); x["lon"] = x.lon.astype(float)
x = x[x.capacity.notna() & (x.capacity > 0)]

taluks = gpd.read_file(OUT / "taluks.geojson")
pop = pd.concat(pd.read_csv(f) for f in glob.glob(str(RAW / "C" / "Kerala_14_District_Organized" / "*" / "25_Census_Taluk_2011_Data.csv")))
taluks = taluks.merge(pop[["District", "Taluk", "Total_Population"]], left_on=["district", "taluk"], right_on=["District", "Taluk"])
camps = gpd.GeoDataFrame(x, geometry=gpd.points_from_xy(x.lon, x.lat), crs="EPSG:4326")
camps = gpd.sjoin(camps, taluks[["taluk_id", "district", "geometry"]], predicate="within").drop(columns="index_right")
camps = camps[camps.District.str.lower().str[:5] == camps.district.str.lower().str[:5]]

fp = glob.glob(str(RAW / "D30" / "**" / "Kerala_Flood_100_yr_Historical.tif"), recursive=True)[0]
with rasterio.open(fp) as r:
    v = np.array([s[0] for s in r.sample(list(zip(camps.lon, camps.lat)))], dtype="float64")
camps["flood100_m"] = np.where((v > 0) & (v < 1e6), v / 100, 0).round(2)

nodes = pd.read_csv(OUT / "road_nodes.csv")
k = np.cos(np.radians(10.5))
tree = cKDTree(np.c_[nodes.lon * k, nodes.lat])
dist, idx = tree.query(np.c_[camps.lon * k, camps.lat])
camps["road_km"] = (dist * 111).round(2)
camps["road_node"] = nodes.node_id.values[idx]
camps["score"] = np.log1p(camps.capacity) + 0.5 * camps.govt - 2 * (camps.flood100_m > 0) - 0.3 * camps.road_km

rows, home = [], []
for d in DISTRICTS:
    td = taluks[taluks.district == d].reset_index(drop=True)
    kk = 4 if len(td) >= 4 else 3
    cd = camps[camps.district == d]
    # population-weighted k-means on camp points (camp density ~ settlement density)
    pts = np.c_[cd.lon * k, cd.lat]
    best = None
    for s in range(10):
        c, lab = kmeans2(pts, kk, minit="++", seed=s)
        if len(set(lab)) == kk:
            inertia = ((pts - c[lab]) ** 2).sum()
            if best is None or inertia < best[0]:
                best = (inertia, c, lab)
    _, cen, lab = best
    order = np.argsort(-cen[:, 1])  # north to south numbering
    for n, ci in enumerate(order, 1):
        cl = cd[lab == ci]
        chosen = [(r_["lat"], r_["lon"]) for r_ in rows if r_["district"] == d]
        far = cl[[all(np.hypot((c_.lon - lo) * k, c_.lat - la) * 111 >= 12 for la, lo in chosen)
                  for c_ in cl.itertuples()]]
        pick = (far if len(far) else cl).sort_values("score", ascending=False).iloc[0]
        nm = re.sub(r"\s+", " ", str(pick.Camp)).strip()
        nm = re.split(r",?\s*\d\.\s", " " + nm)[1] if re.match(r"^1\.\s", nm) else nm
        nm = nm.split(", ")[0] if len(nm) > 60 else nm
        rows.append(dict(centre_id=f"{d[:3].upper()}-{n}", district=d, name=nm.strip(' ,.'),
                         lat=round(pick.lat, 5), lon=round(pick.lon, 5), taluk_id=pick.taluk_id,
                         lsg=pick.LSG, village=pick.Village, ownership=pick.Ownership,
                         capacity_people=int(pick.capacity), flood100_m=pick.flood100_m,
                         road_km=pick.road_km, road_node=int(pick.road_node),
                         cluster_camps=len(cl), cluster_capacity=int(cl.capacity.sum())))
cent = pd.DataFrame(rows)

# home centre per taluk = quickest centre by road within the same district
import networkx as nx
e = pd.read_csv(OUT / "road_edges.csv")
H = nx.Graph()
H.add_weighted_edges_from(zip(e.u, e.v, e.minutes))
tn = pd.read_csv(OUT / "taluk_road_node.csv").set_index("taluk_id").node_id
cent["minutes_to_taluk"] = None
for d in DISTRICTS:
    c = cent[cent.district == d]
    times = {cid: nx.single_source_dijkstra_path_length(H, n, weight="weight") for cid, n in zip(c.centre_id, c.road_node)}
    for t in taluks[taluks.district == d].taluk_id:
        best = min(times, key=lambda cid: times[cid].get(tn[t], 1e9))
        home.append(dict(taluk_id=t, district=d, home_centre=best, minutes=round(times[best][tn[t]], 1)))
cent = cent.drop(columns="minutes_to_taluk")
pd.DataFrame(home).to_csv(OUT / "taluk_home_centre.csv", index=False)
cent.to_csv(OUT / "relief_centres.csv", index=False)
print(len(cent), "centres"); print(cent[["centre_id", "name", "capacity_people", "flood100_m", "road_km"]].to_string())
