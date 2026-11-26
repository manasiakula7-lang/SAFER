"""Flood and landslide hazard per taluk (KSDMA, Item 30).

Flood: KSDMA historical flood return-probability rasters (10/25/50/100/200/500 yr),
~90 m, values = flood depth (assumed cm; non-flooded cells are nodata/0).
  flood{N}_pct  = % of taluk area flooded in the N-year flood
  flood100_depth_m = mean depth (m) over flooded cells, 100-yr flood
Landslide: GSI susceptibility polygons (High/Moderate/Low) per district;
Alappuzha has none (coastal plain), so its shares are 0.
  ls_high_pct, ls_mod_pct = % of taluk area
"""
import glob
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.mask import mask
from config import RAW, OUT, METRIC

I30 = RAW / "D30" / "Item 30"
taluks = gpd.read_file(OUT / "taluks.geojson")
rows = pd.DataFrame({"taluk_id": taluks.taluk_id})

def find(yr):
    return [f for f in glob.glob(str(RAW / "D30" / "**" / f"Kerala_Flood_{yr}_yr_Historical.tif"), recursive=True)][0]

for yr in [10, 25, 50, 100, 200, 500]:
    pct, depth = [], []
    with rasterio.open(find(yr)) as r:
        px_km2 = (r.res[0] * 111.32) * (r.res[1] * 110.54)
        for g, area, lat in zip(taluks.geometry, taluks.area_km2, taluks.lat):
            a, _ = mask(r, [g], crop=True, filled=False)
            v = a[0].compressed().astype("float64")
            fl = v[(v > 0) & (v < 1e6)]
            n_in = area / (px_km2 * np.cos(np.deg2rad(lat)))
            pct.append(round(min(100.0, 100 * fl.size / n_in), 2))
            depth.append(round(float(fl.mean()) / 100, 2) if fl.size else 0.0)
    rows[f"flood{yr}_pct"] = pct
    if yr == 100:
        rows["flood100_depth_m"] = depth

# rasterise GSI landslide classes onto the flood-raster grid (fast, robust)
from rasterio.features import rasterize
from rasterio.io import MemoryFile
code = {"High": 3, "Moderate": 2, "Low": 1}
with rasterio.open(find(100)) as r:
    tr, shape, crs = r.transform, r.shape, r.crs
lsr = np.zeros(shape, dtype="uint8")
for f in glob.glob(str(RAW / "D30" / "x" / "ls" / "*" / "*" / "*_GSI_LS.shp")):
    g = gpd.read_file(f).to_crs(crs)
    for cls in ["Low", "Moderate", "High"]:
        geoms = [x for x in g[g.Susceptibi == cls].geometry if x is not None]
        if geoms:
            lsr = np.maximum(lsr, rasterize(geoms, out_shape=shape, transform=tr, fill=0,
                                            default_value=code[cls], dtype="uint8"))
hi, mo = [], []
with MemoryFile() as mf:
    with mf.open(driver="GTiff", height=shape[0], width=shape[1], count=1, dtype="uint8",
                 transform=tr, crs=crs, nodata=255) as m:
        m.write(lsr, 1)
        for g in taluks.geometry:
            a_, _ = mask(m, [g], crop=True, filled=False)
            v = a_[0].compressed()
            hi.append(round(100 * float((v == 3).mean()), 1) if v.size else 0.0)
            mo.append(round(100 * float((v == 2).mean()), 1) if v.size else 0.0)
rows["ls_high_pct"], rows["ls_mod_pct"] = hi, mo
rows.to_csv(OUT / "hazard.csv", index=False)
print(rows.describe().round(1).T.to_string())
