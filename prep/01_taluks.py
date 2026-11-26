"""Build the 63 Census-2011 taluk polygons (allocation wards).

Dissolves DataMeet village polygons (kl.geojson, SUB_DIST field) into taluks,
drops Mahe (Puducherry), and attaches the Census taluk code.
Output: taluks.geojson (WGS84) with taluk_id, district, taluk, census_code,
area_km2, centroid lat/lon.
"""
import glob
import geopandas as gpd
import pandas as pd
from config import RAW, OUT, METRIC, WGS84, DISTRICTS

v = gpd.read_file(RAW / "D" / "Item 31" / "kl.geojson")
v = v[v.DISTRICT != "Pondicherry"].copy()
v["geometry"] = v.geometry.make_valid()
t = v.dissolve(by=["DISTRICT", "SUB_DIST"], as_index=False)[["DISTRICT", "SUB_DIST", "geometry"]]
t = t.rename(columns={"DISTRICT": "district", "SUB_DIST": "taluk"})

census = pd.concat(pd.read_csv(f) for f in glob.glob(str(RAW / "C" / "Kerala_14_District_Organized" / "*" / "25_Census_Taluk_2011_Data.csv")))
t = t.merge(census[["District", "Taluk", "Census_SubDistrict_Code"]],
            left_on=["district", "taluk"], right_on=["District", "Taluk"], how="left", validate="1:1")
assert t.Census_SubDistrict_Code.notna().all(), "unmatched taluk"
t = t.drop(columns=["District", "Taluk"]).rename(columns={"Census_SubDistrict_Code": "census_code"})

t["dorder"] = t.district.map({d: i for i, d in enumerate(DISTRICTS)})
t = t.sort_values(["dorder", "taluk"]).reset_index(drop=True).drop(columns="dorder")
t.insert(0, "taluk_id", [f"T{i+1:02d}" for i in range(len(t))])

m = t.to_crs(METRIC)
t["area_km2"] = (m.area / 1e6).round(1)
c = m.representative_point().to_crs(WGS84)  # point guaranteed inside polygon
t["lat"], t["lon"] = c.y.round(5), c.x.round(5)
t["geometry"] = t.geometry.simplify(0.0005)
t.to_file(OUT / "taluks.geojson", driver="GeoJSON")
t.drop(columns="geometry").to_csv(OUT / "taluks.csv", index=False)
print(len(t), "taluks;", t.groupby("district").size().to_dict())
