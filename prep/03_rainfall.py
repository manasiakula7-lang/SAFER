"""Daily rainfall per taluk, 1-31 Aug 2018.

1. 60 manual rain gauges (NWDP, 08:30 daily). Pullur is dropped: its
   coordinates are a placeholder (10.0N, 76.0E) far from Kasaragod.
2. For each day, inverse-distance weighting (power 2, 6 nearest reporting
   gauges within 80 km) to each taluk's interior point. Ernakulam and
   Wayanad have no gauges, so they start from neighbouring gauges.
3. Each district's August total is rescaled to the IMD district actual
   (Kaggle district_wise_details.csv), which fixes the no-gauge districts
   and gauge gaps. Daily shape comes from gauges, monthly volume from IMD.
Outputs: rainfall_daily_taluk.csv (taluk_id, date, rain_mm),
rainfall_calibration.csv (per-district scale factors).
"""
import numpy as np
import pandas as pd
from config import RAW, OUT

r = pd.read_csv(RAW / "B18" / "Block B" / "rainfall_manual_daily_kerala-sw_kl_1991_2020.csv")
r["date"] = pd.to_datetime(r["Data Acquisition Time"], format="%d-%m-%Y %H:%M").dt.normalize()
r = r[(r.date >= "2018-08-01") & (r.date <= "2018-08-31") & (r.Station != "Pullur")]
r = r.rename(columns={"Manual Daily Rainfall (mm)": "mm", "Latitude": "lat", "Longitude": "lon"})
r = r[r.mm >= 0]

t = pd.read_csv(OUT / "taluks.csv")
def km(lat1, lon1, lat2, lon2):
    p = np.pi / 180
    a = np.sin((lat2 - lat1) * p / 2) ** 2 + np.cos(lat1 * p) * np.cos(lat2 * p) * np.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(a))

rows = []
for day, g in r.groupby("date"):
    d = km(t.lat.values[:, None], t.lon.values[:, None], g.lat.values[None], g.lon.values[None])
    for i in range(len(t)):
        idx = np.argsort(d[i])[:6]
        idx = idx[d[i, idx] <= 80] if (d[i, idx] <= 80).any() else idx[:3]
        w = 1 / np.maximum(d[i, idx], 1) ** 2
        rows.append((t.taluk_id[i], day.date(), float((w * g.mm.values[idx]).sum() / w.sum())))
rd = pd.DataFrame(rows, columns=["taluk_id", "date", "rain_mm"])

k = pd.read_csv(RAW / "D" / "kaggle" / "district_wise_details.csv")
k["district"] = k.district.replace({"Kasaragode": "Kasaragod"})
tot = rd.groupby("taluk_id").rain_mm.sum().rename("aug_idw").reset_index().merge(t[["taluk_id", "district", "area_km2"]])
dist = tot.groupby("district").apply(lambda x: np.average(x.aug_idw, weights=x.area_km2), include_groups=False).rename("idw_mm").reset_index()
dist = dist.merge(k[["district", "actual_rainfall_in_mm", "normal_rainfall_in_mm"]])
dist["scale"] = (dist.actual_rainfall_in_mm / dist.idw_mm).round(3)
rd = rd.merge(t[["taluk_id", "district"]]).merge(dist[["district", "scale"]])
rd["rain_mm"] = (rd.rain_mm * rd.scale).round(1)
rd[["taluk_id", "date", "rain_mm"]].sort_values(["taluk_id", "date"]).to_csv(OUT / "rainfall_daily_taluk.csv", index=False)
dist.round(1).to_csv(OUT / "rainfall_calibration.csv", index=False)
print(dist.round(2).to_string())
print(rd.groupby("date").rain_mm.mean().round(0).loc[lambda s: s > 50])
