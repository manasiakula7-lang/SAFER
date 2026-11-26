"""Taluk graph + daily feature tensor for the GAT (step b).

Graph: 63 taluk nodes. Edge if the taluks share a border, or if the main-road
travel time between them is <= 40 min (supply can move between them quickly).
Edge attributes: travel minutes, shared-border flag.

Node features per day (1-31 Aug 2018):
  static  (25): exposure, vulnerability, terrain, hazard, coping capacity
  dynamic  (7): rain today, 3-day, 7-day, cumulative, % of normal so far,
                IMD forecast warning level for the district (0-3), forecast-available flag
Targets:
  warn_actual  (district x day, 8-22 Aug): IMD observed warning level 0-3
  impact index (district): mean z-score of per-capita relief camps, houses
                destroyed, fatalities and landslides per 1000 km2 (real 2018)
Writes graph.npz and features.npz next to this file.
"""
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd

HERE = Path(__file__).parent
P = HERE.parents[1] / "data" / "processed"
LEVEL = {"Green": 0, "Yellow": 1, "Orange": 2, "Red": 3}

m = pd.read_csv(P / "taluk_master.csv")
ids = m.taluk_id.tolist(); n = len(ids)
g = gpd.read_file(P / "taluks.geojson").set_index("taluk_id").loc[ids].to_crs("EPSG:32643")
tt = pd.read_csv(P / "taluk_travel_min.csv", index_col=0).loc[ids, ids].values

border = np.zeros((n, n), bool)
buf = g.geometry.buffer(50)
for i in range(n):
    border[i] = buf.intersects(buf.iloc[i]).values
np.fill_diagonal(border, False)
road = (tt <= 40) & ~np.eye(n, dtype=bool)
A = border | road | road.T
src, dst = np.nonzero(A)
emin = np.minimum(tt[src, dst], tt[dst, src])
np.savez(HERE / "graph.npz", src=src, dst=dst, minutes=emin, border=border[src, dst].astype(np.float32), ids=np.array(ids))
print(f"{n} nodes, {len(src)//2} undirected edges ({border.sum()//2} border, {(road & ~border).sum()//2} road-only); "
      f"isolated: {int((A.sum(1)==0).sum())}")

# ---------- static features ----------
s = pd.DataFrame(index=m.index)
s["log_pop"] = np.log(m.population)
s["log_density"] = np.log(m.density_per_km2)
for c in ["elderly60_pct", "children06_pct", "disabled_pct_dist", "literacy_pct", "sc_pct", "st_pct", "slum_pct",
          "elev_mean_m", "low_lying_pct", "slope_mean_deg", "steep_pct", "built_pct", "water_pct", "wetland_pct",
          "flood10_pct", "flood100_pct", "flood100_depth_m", "ls_high_pct", "ls_mod_pct",
          "pucca_road_village_pct", "waterway_village_pct", "road_flood100_pct"]:
    s[c] = m[c]
s["camp_cap_per_1k"] = 1000 * m.camp_capacity / m.population
s["hosp_per_100k"] = 1e5 * (m.hospitals + m.chc + m.phc) / m.population
s = s.fillna(0)
static = ((s - s.mean()) / s.std().replace(0, 1)).values.astype(np.float32)

# ---------- dynamic features ----------
r = pd.read_csv(P / "rainfall_daily_taluk.csv", parse_dates=["date"]).pivot(index="date", columns="taluk_id", values="rain_mm")[ids]
days = r.index; T = len(days)
R = r.values
r3 = r.rolling(3, min_periods=1).sum().values
r7 = r.rolling(7, min_periods=1).sum().values
cum = r.cumsum().values
normal_daily = pd.read_csv(P / "impact_2018_district.csv").set_index("district").rain_normal_mm / 31
nd = m.district.map(normal_daily).values
pct_norm = cum / (nd[None] * np.arange(1, T + 1)[:, None])

w = pd.read_csv(P / "warnings_daily_district.csv", parse_dates=["date"])
w["district"] = w.district.replace({"Kozhikkode": "Kozhikode"})
fc = np.zeros((T, n)); fflag = np.zeros((T, n)); act = np.full((T, len(set(m.district))), np.nan)
dists = sorted(m.district.unique())
for row in w.itertuples():
    if row.date not in days:
        continue
    t = days.get_loc(row.date)
    cols = (m.district == row.district).values
    fc[t, cols] = LEVEL[row.predicted_rainfall]; fflag[t, cols] = 1
    act[t, dists.index(row.district)] = LEVEL[row.actual_rainfall]

dyn = np.stack([np.log1p(R), np.log1p(r3), np.log1p(r7), np.log1p(cum), np.log1p(pct_norm), fc / 3, fflag], -1)
mu, sd = dyn.reshape(-1, dyn.shape[-1]).mean(0), dyn.reshape(-1, dyn.shape[-1]).std(0)
mu[-2:], sd[-2:] = 0, 1
dyn = ((dyn - mu) / sd).astype(np.float32)

# ---------- district impact target ----------
k = pd.read_csv(P / "impact_2018_district.csv").set_index("district").loc[dists]
area = m.groupby("district").area_km2.sum().loc[dists]
parts = pd.DataFrame({
    "camps_pc": np.log1p(1e5 * k.relief_camps_2018 / k.district_pop_2011),
    "houses_pc": np.log1p(1e5 * k.houses_destroyed_2018 / k.district_pop_2011),
    "deaths_pc": np.log1p(1e6 * k.fatalities_2018 / k.district_pop_2011),
    "slides_area": np.log1p(1e3 * k.landslides_2018 / area),
})
z = (parts - parts.mean()) / parts.std()
impact = z.mean(axis=1)
print(pd.concat([parts.round(2), impact.rename("impact_index").round(2)], axis=1).sort_values("impact_index").to_string())

np.savez(HERE / "features.npz", static=static, static_names=np.array(list(s.columns), dtype=str), dyn=dyn,
         dyn_names=np.array(["rain", "rain3", "rain7", "rain_cum", "pct_normal", "imd_forecast", "has_forecast"]),
         days=np.array([d.strftime("%Y-%m-%d") for d in days]), districts=np.array(dists),
         node_district=np.array([dists.index(d) for d in m.district]), pop=m.population.values,
         warn_actual=act, impact=impact.values.astype(np.float32))
