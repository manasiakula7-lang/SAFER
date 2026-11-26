"""Elevation, slope and land cover per taluk.

Downloads (once, into RAW/ext):
  * Copernicus GLO-90 DEM tiles (AWS open data, ~90 m)
  * ESA WorldCover 2021 v200 land cover, read at its 1/8 overview (~80 m)
Outputs terrain.csv: elev_mean_m, low_lying_pct (<10 m), slope_mean_deg,
steep_pct (>20 deg, landslide-prone), and land-cover shares
(built_pct, crop_pct, tree_pct, water_pct, wetland_pct).
"""
import os
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.merge import merge
from rasterio.mask import mask
from rasterio.enums import Resampling
from config import RAW, OUT

os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
EXT = RAW / "ext"; EXT.mkdir(parents=True, exist_ok=True)
taluks = gpd.read_file(OUT / "taluks.geojson")

# ---------- DEM ----------
dem_path = EXT / "kerala_dem90.tif"
if not dem_path.exists():
    srcs = []
    for lat in range(8, 13):
        for lon in range(74, 78):
            n = f"Copernicus_DSM_COG_30_N{lat:02d}_00_E{lon:03d}_00_DEM"
            u = f"/vsicurl/https://copernicus-dem-90m.s3.amazonaws.com/{n}/{n}.tif"
            try:
                srcs.append(rasterio.open(u))
            except Exception:
                pass  # ocean tile, does not exist
    arr, tr = merge(srcs, bounds=(74.8, 8.1, 77.5, 12.9))
    prof = srcs[0].profile | dict(height=arr.shape[1], width=arr.shape[2], transform=tr,
                                  driver="GTiff", compress="deflate", tiled=True)
    prof.pop("blockxsize", None); prof.pop("blockysize", None)
    with rasterio.open(dem_path, "w", **prof) as d:
        d.write(arr)

with rasterio.open(dem_path) as d:
    z = d.read(1).astype("float32"); tr = d.transform; crs = d.crs
lat_c = np.deg2rad(10.5)
dx = tr.a * 111320 * np.cos(lat_c); dy = -tr.e * 110540
gy, gx = np.gradient(z, dy, dx)
slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")
slope_path = EXT / "kerala_slope90.tif"
with rasterio.open(dem_path) as d:
    p = d.profile
with rasterio.open(slope_path, "w", **p | dict(dtype="float32")) as s:
    s.write(slope, 1)

def zonal(path, fn):
    out = []
    with rasterio.open(path) as r:
        for g in taluks.geometry:
            a, _ = mask(r, [g], crop=True, filled=False)
            v = a[0].compressed()
            out.append(fn(v))
    return out

rows = pd.DataFrame({"taluk_id": taluks.taluk_id})
e = zonal(dem_path, lambda v: (v.mean(), (v < 10).mean() * 100))
rows["elev_mean_m"] = [round(float(a), 1) for a, _ in e]
rows["low_lying_pct"] = [round(float(b), 1) for _, b in e]
s = zonal(slope_path, lambda v: (v.mean(), (v > 20).mean() * 100))
rows["slope_mean_deg"] = [round(float(a), 2) for a, _ in s]
rows["steep_pct"] = [round(float(b), 1) for _, b in s]

# ---------- Land cover ----------
lc_path = EXT / "kerala_worldcover80.tif"
if not lc_path.exists():
    srcs = []
    for t in ["N06E075", "N09E075", "N12E075", "N12E072", "N09E072", "N06E072"]:
        u = f"/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{t}_Map.tif"
        try:
            srcs.append(rasterio.open(u, overview_level=2))  # overview 8 -> ~80 m
        except Exception:
            pass
    arr, tr = merge(srcs, bounds=(74.8, 8.1, 77.5, 12.9), resampling=Resampling.nearest)
    prof = dict(driver="GTiff", dtype="uint8", count=1, height=arr.shape[1], width=arr.shape[2],
                transform=tr, crs="EPSG:4326", compress="deflate", nodata=0)
    with rasterio.open(lc_path, "w", **prof) as d:
        d.write(arr)

classes = {"tree_pct": [10], "crop_pct": [40], "built_pct": [50], "water_pct": [80],
           "wetland_pct": [90, 95], "grass_shrub_pct": [20, 30]}
lc = zonal(lc_path, lambda v: {k: round(float(np.isin(v, c).mean() * 100), 1) for k, c in classes.items()})
rows = pd.concat([rows, pd.DataFrame(lc)], axis=1)
rows.to_csv(OUT / "terrain.csv", index=False)
print(rows.describe().round(1).to_string())
