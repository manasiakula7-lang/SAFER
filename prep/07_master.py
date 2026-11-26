"""Taluk master table (one row per ward) + 2018 impact targets.

taluk_master.csv joins:
  * Census 2011 taluk data (population, households, SC/ST, slums, facilities, access)
  * vulnerability (children 0-6 %, elderly 60+ %, literacy): taluk value if the
    team's block C file has it, else district, else state (see *_src columns);
    disability rate is district-level only (disabled_pct_dist)
  * terrain.csv, hazard.csv, Aug 2018 rainfall summaries
  * designated camps (count, capacity) and main-road length / flood-exposed road share
impact_2018_district.csv: real 2018 outcomes per district (Kaggle compilation of
  KSDMA/IMD figures): fatalities, relief camps, landslides, fully damaged houses,
  Aug rainfall actual/normal; Alappuzha displaced persons from the district report.
impact_2018_taluk_est.csv: ESTIMATE ONLY -- district relief camps and damaged houses
  split to taluks in proportion to flood-exposed population (pop x flood100_pct)
  plus landslide-exposed population. Real ground truth stays at district level.
warnings_daily_district.csv: IMD colour warnings 8-22 Aug 2018 (actual & forecast).
"""
import glob
import numpy as np
import pandas as pd
import geopandas as gpd
from config import RAW, OUT

C = RAW / "C" / "Kerala_14_District_Organized"
t = pd.read_csv(OUT / "taluks.csv")
cen = pd.concat(pd.read_csv(f) for f in glob.glob(str(C / "*" / "25_Census_Taluk_2011_Data.csv")))
cen = cen.rename(columns={"District": "district", "Taluk": "taluk"})
keep = {"Total_Population": "population", "Total_Households": "households", "Urban_Population": "urban_pop",
        "Population_Density_per_sqkm": "density_per_km2", "SC_Percent": "sc_pct", "ST_Percent": "st_pct",
        "Slum_Population": "slum_pop", "Villages_In_Taluk": "villages", "Villages_With_Pucca_Road": "villages_pucca_road",
        "Villages_With_Bus_Service": "villages_bus", "Villages_With_Navigable_Waterway": "villages_waterway",
        "Primary_Health_Centres": "phc", "Community_Health_Centres": "chc", "Hospitals_Allopathic": "hospitals",
        "Senior_Secondary_Schools": "sr_sec_schools"}
m = t.merge(cen[["district", "taluk"] + list(keep)].rename(columns=keep), on=["district", "taluk"])
m["urban_pct"] = (100 * m.urban_pop / m.population).round(1)
m["slum_pct"] = (100 * m.slum_pop / m.population).round(2)
m["pucca_road_village_pct"] = (100 * m.villages_pucca_road / m.villages.replace(0, np.nan)).round(1).fillna(100)
m["waterway_village_pct"] = (100 * m.villages_waterway / m.villages.replace(0, np.nan)).round(1).fillna(0)

# vulnerability: taluk value where the team's file has one, else the district
# aggregate row, else the Kerala state value (Census 2011). *_src says which.
STATE = {"children06_pct": 9.95, "elderly60_pct": 12.6, "literacy_pct": 94.0, "female_literacy_pct": 92.07}
SRC = {"children06_pct": ("18_Age_Distribution.csv", "Children_0_6_Percent_of_Population"),
       "elderly60_pct": ("18_Age_Distribution.csv", "Elderly_60plus_Percent_of_Population"),
       "literacy_pct": ("20_Poverty_Deprivation_Indicators.csv", "Literacy_Rate_Persons"),
       "female_literacy_pct": ("20_Poverty_Deprivation_Indicators.csv", "Literacy_Rate_Female")}
for col, (fn, src) in SRC.items():
    vals, how = [], []
    for d, tk in zip(m.district, m.taluk):
        f = pd.read_csv(C / d / fn)
        tv = f.loc[f.Taluk.astype(str).str.strip() == tk, src].dropna()
        dvv = f.loc[f.Taluk.astype(str).str.startswith("District"), src].dropna()
        if len(tv):
            vals.append(float(tv.iloc[0])); how.append("taluk")
        elif len(dvv):
            vals.append(float(dvv.iloc[0])); how.append("district")
        else:
            vals.append(STATE[col]); how.append("state")
    m[col] = vals; m[col + "_src"] = how
dis = []
for d in m.district.unique():
    ds = pd.read_csv(C / d / "19_Disability_District_Level_C20_2011.csv").iloc[0]
    dis.append((d, round(100 * ds["Total number of disabled persons"] / m[m.district == d].population.sum(), 2)))
m["disabled_pct_dist"] = m.district.map(dict(dis))

m = m.merge(pd.read_csv(OUT / "terrain.csv"), on="taluk_id").merge(pd.read_csv(OUT / "hazard.csv"), on="taluk_id")

r = pd.read_csv(OUT / "rainfall_daily_taluk.csv", parse_dates=["date"]).sort_values(["taluk_id", "date"])
r["r3"] = r.groupby("taluk_id").rain_mm.transform(lambda s: s.rolling(3).sum())
rs = r.groupby("taluk_id").agg(rain_aug_mm=("rain_mm", "sum"), rain_max1d_mm=("rain_mm", "max"), rain_max3d_mm=("r3", "max")).round(1)
cal = pd.read_csv(OUT / "rainfall_calibration.csv")[["district", "normal_rainfall_in_mm"]]
m = m.merge(rs, left_on="taluk_id", right_index=True).merge(cal, on="district")
m["rain_pct_of_normal"] = (100 * m.rain_aug_mm / m.normal_rainfall_in_mm).round(0)
m = m.drop(columns="normal_rainfall_in_mm")

# designated camps
x = pd.read_excel(RAW / "D" / "Item 25" / "Monsoon-Camp-Details-ALL-Kerala.xlsx")
x["cap"] = pd.to_numeric(x.Capacity.astype(str).str.extract(r"(\d+)")[0], errors="coerce")
x = x[pd.to_numeric(x.Y, errors="coerce").between(8, 13) & pd.to_numeric(x.X, errors="coerce").between(74.5, 77.6)]
g = gpd.GeoDataFrame(x, geometry=gpd.points_from_xy(x.X.astype(float), x.Y.astype(float)), crs="EPSG:4326")
tg = gpd.read_file(OUT / "taluks.geojson")[["taluk_id", "geometry"]]
j = gpd.sjoin(g, tg, predicate="within")
cs = j.groupby("taluk_id").agg(designated_camps=("cap", "size"), camp_capacity=("cap", "sum"))
m = m.merge(cs, left_on="taluk_id", right_index=True, how="left").fillna({"designated_camps": 0, "camp_capacity": 0})

e = pd.read_csv(OUT / "road_edges.csv")
rk = e.groupby("taluk_id").apply(lambda s: pd.Series({"main_road_km": s.length_km.sum(),
                                                     "road_flood100_pct": 100 * s[s.flood100_m > 0].length_km.sum() / s.length_km.sum()}),
                                 include_groups=False).round(1)
m = m.merge(rk, left_on="taluk_id", right_index=True, how="left")
m = m.drop(columns=["urban_pop", "slum_pop", "villages_pucca_road", "villages_waterway"])
m.to_csv(OUT / "taluk_master.csv", index=False)

# impact targets
k = pd.read_csv(RAW / "D" / "kaggle" / "district_wise_details.csv")
k["district"] = k.district.replace({"Kasaragode": "Kasaragod"})
k = k.rename(columns={"no_of_camps": "relief_camps_2018", "no_of_landslides": "landslides_2018",
                      "full_damaged_houses": "houses_destroyed_2018", "fatalities": "fatalities_2018",
                      "actual_rainfall_in_mm": "rain_actual_mm", "normal_rainfall_in_mm": "rain_normal_mm"})
k["displaced_2018"] = np.where(k.district == "Alappuzha", 301719, np.nan)
k["district_pop_2011"] = k.district.map(m.groupby("district").population.sum())
k.to_csv(OUT / "impact_2018_district.csv", index=False)

w = m[["taluk_id", "district", "population", "flood100_pct", "ls_high_pct", "ls_mod_pct", "rain_pct_of_normal"]].copy()
w["flood_exposed"] = w.population * w.flood100_pct / 100
w["ls_exposed"] = w.population * (w.ls_high_pct + 0.5 * w.ls_mod_pct) / 100
w["wt"] = (w.flood_exposed + w.ls_exposed) * (w.rain_pct_of_normal / 100)
w["share"] = w.wt / w.groupby("district").wt.transform("sum")
w = w.merge(k[["district", "relief_camps_2018", "houses_destroyed_2018", "fatalities_2018"]], on="district")
est = w[["taluk_id", "district"]].copy()
for c in ["relief_camps_2018", "houses_destroyed_2018", "fatalities_2018"]:
    est[c + "_est"] = (w[c] * w.share).round(1)
est["share_of_district"] = w.share.round(4)
est.to_csv(OUT / "impact_2018_taluk_est.csv", index=False)

wn = pd.read_csv(RAW / "D" / "kaggle" / "warnings_actual_predicted.csv")
wn["district"] = wn.district.replace({"Kasaragode": "Kasaragod"})
wn["date"] = pd.to_datetime(wn.date, format="%m/%d/%Y").dt.date
wn.to_csv(OUT / "warnings_daily_district.csv", index=False)
print(m.shape, "master cols:", len(m.columns)); print(m.isna().sum()[lambda s: s > 0])
print(est.sort_values("relief_camps_2018_est", ascending=False).head(8).to_string())
