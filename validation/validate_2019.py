"""Test the trained GAT on the August 2019 Kerala floods (never seen in training).

Rain: NWDP manual gauges 20 Jul - 31 Aug 2019 -> taluks by inverse-distance
weighting (no IMD rescaling; Ernakulam and Wayanad have no gauges).
Truth (data/validation/impact_2019_district.csv):
  camp_people = Kudumbashree "people benefitted from community kitchens in
  relief camps", 8-23 Aug 2019 (all 14 districts; a cumulative headcount,
  so it is used for ranking and share, not as a peak).
Compared with two simple baselines: 2018 impact rank (last flood) and
district rainfall total.
"""
import sys
from pathlib import Path
import torch  # load before scipy (MKL clash on some installs)
import numpy as np, pandas as pd
from scipy.stats import spearmanr
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models" / "gat"))
import predict

raw = sys.argv[1]
r = pd.read_csv(raw)
r["date"] = pd.to_datetime(r["Data Acquisition Time"], format="%d-%m-%Y %H:%M").dt.normalize()
r = r[(r.date >= "2019-07-20") & (r.date <= "2019-08-31") & (r.Station != "Pullur")]
r = r.rename(columns={"Manual Daily Rainfall (mm)": "rain_mm", "Latitude": "lat", "Longitude": "lon"})
r = r[r.rain_mm >= 0]
r["date"] = r.date.dt.strftime("%Y-%m-%d")
rain = predict.rain_from_stations(r[["date", "lat", "lon", "rain_mm"]])
out = predict.predict(rain)
out.to_csv(ROOT / "validation" / "severity_2019_taluk.csv", index=False)

t = pd.read_csv(ROOT / "data" / "processed" / "taluks.csv")[["taluk_id", "district", "area_km2"]]
o = out.merge(t)
o = o[(o.date >= "2019-08-08") & (o.date <= "2019-08-23")]
pred = o.groupby("district").people_in_need.sum().rename("gat_need")
peak = o.groupby(["date"]).people_in_need.sum()
truth = pd.read_csv(ROOT / "data" / "validation" / "impact_2019_district.csv").set_index("district")
i18 = pd.read_csv(ROOT / "data" / "processed" / "impact_2018_district.csv").set_index("district")
rw = rain.merge(t); rw = rw[(rw.date >= "2019-08-01") & (rw.date <= "2019-08-23")]
rtot = rw.groupby(["district", "taluk_id"]).rain_mm.sum().reset_index().merge(t).groupby("district").apply(
    lambda x: np.average(x.rain_mm, weights=x.area_km2), include_groups=False).rename("rain_mm")
d = truth.join(pred).join(rtot).join(i18[["relief_camps_2018", "fatalities_2018"]])
d["true_share"] = d.camp_people / d.camp_people.sum()
d["gat_share"] = d.gat_need / d.gat_need.sum()
res = {}
for name, col in [("GAT", "gat_need"), ("Rainfall total", "rain_mm"), ("2018 relief camps", "relief_camps_2018")]:
    res[name] = round(spearmanr(d[col], d.camp_people)[0], 2)
top4 = set(d.camp_people.nlargest(4).index)
res["GAT top-4 hit"] = f"{len(top4 & set(d.gat_need.nlargest(4).index))}/4"
print(d.sort_values("camp_people", ascending=False)[["camp_people", "gat_need", "true_share", "gat_share", "rain_mm"]].round(3).to_string())
print(res)
print("peak day", peak.idxmax(), "statewide", int(peak.max()))
d.round(4).to_csv(ROOT / "validation" / "district_2019_compare.csv")
pd.Series(res).to_json(ROOT / "validation" / "metrics_2019.json")
