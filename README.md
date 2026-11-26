# SAFER (Smart Allocation For Emergency Relief)

Formerly called RESPONDA v2. Internal names (database responda2, RESPONDA_* settings, folder name) are unchanged.

Taluk-level AI disaster response for any Kerala flood (2018 is the training case): GAT severity, then
multi-agent RL allocation trained with federated learning, then Gini-fair dynamic
reallocation. Fully separate from the first prototype.

Status: **(a) data prep, (b) GAT, (c) MARL + FL + fairness reallocation, (d) backend, (e) dashboard done** (1 Nov 2026). Results: models/gat/README.md, models/marl/README.md, validation/ (GAT on the unseen 2019 floods).
Run: `python -m backend` (port 8100, database responda2; backend/README.md), then
`cd frontend; npm install; npm run dev` and open http://localhost:5174 (frontend/README.md).

## Layout

```
prep/             data-prep scripts 01-07 (+ run_all.py, config.py)
data/processed/   outputs used by every later step  (commit these)
models/gat/       step (b) severity GAT: code, weights, daily taluk severity
models/marl/      step (c) simulator, baselines, MAPPO + FedAvg, fairness reallocation
backend/          step (d) FastAPI + PostgreSQL: live pipeline, approvals, reports, roads
frontend/         step (e) React dashboard (9 pages)
data/events/      preset flood rainfall (2018, 2019, 2024) for the backend
validation/       GAT tested on the 2019 floods (truth in data/validation/)
data/external/    Copernicus 90 m DEM, ESA WorldCover land cover (Kerala crop)
data/raw/         your unpacked blocks A-D (not needed unless you re-run prep)
docs/             step_a_overview.png
```

## Wards and centres

* **63 taluk wards** = Census 2011 taluks (dissolved from the DataMeet village map),
  because population, camps and village data all use these 63. IDs T01-T63,
  ordered south to north by district.
* **52 simulated relief centres**: 4 per district, 3 in districts with fewer than
  4 taluks (Kannur, Kasaragod, Kozhikode, Wayanad). Each is a real designated camp
  building from the KSDMA camp list, chosen per k-means cluster for large capacity,
  government ownership, outside the 100-year flood zone and close to a main road,
  with at least 12 km between centres. Stock levels will be simulated in step (c).

## Output files (data/processed)

| File | What | Source |
|---|---|---|
| taluks.geojson / .csv | 63 ward polygons, area, interior point | DataMeet kl.geojson + Census codes |
| terrain.csv | mean elevation, % below 10 m, slope, % steep >20 deg, land-cover shares | Copernicus DEM 90 m, ESA WorldCover 2021 |
| rainfall_daily_taluk.csv | daily rain 1-31 Aug 2018 per taluk | 59 NWDP gauges, IDW, scaled to IMD district Aug totals |
| rainfall_calibration.csv | per-district scale factors | |
| hazard.csv | % area flooded at 10-500 yr return periods, 100-yr depth, % high/moderate landslide susceptibility | KSDMA rasters, GSI polygons |
| road_nodes.csv, road_edges.csv/.geojson | main-road graph (trunk to tertiary), 24k junctions, 34k links, travel minutes, flood depth at each link | OSM (block A) |
| taluk_road_node.csv, taluk_travel_min.csv | taluk snap points, 63x63 travel times | |
| relief_centres.csv | 52 centres with capacity, road node | KSDMA camp list |
| taluk_home_centre.csv | quickest centre per taluk | |
| taluk_master.csv | one row per ward, 58 columns joining all of the above + Census | all |
| impact_2018_district.csv | real 2018 outcomes per district: fatalities, relief camps, landslides, houses destroyed | Kaggle compilation of KSDMA/IMD |
| impact_2018_taluk_est.csv | **estimate** of those split to taluks by flood/landslide-exposed population | derived |
| warnings_daily_district.csv | IMD colour warnings 8-22 Aug 2018 | Kaggle |

## Known limits

* Real 2018 impact exists only per district; taluk figures are estimates.
  Step (b) will train the GAT so that taluk scores add up to the real district totals.
* No gauges in Ernakulam or Wayanad; their daily rain comes from neighbouring
  gauges and is scaled to the IMD district total.
* Children/elderly/literacy are taluk-level for 10 taluks, district-level for 48,
  and the Kerala state value for Kottayam (empty in block C). See the *_src columns.
* Disability is district-level only. 2018 river levels, road closures and centre
  stock are not public and will be simulated.

## Re-running prep (optional)

You do NOT need this to use SAFER: data/processed already holds every output.
Only re-run if you change a prep script.

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-prep.txt   # includes geopandas
python prep\run_all.py
```
Unpack blocks into data\raw as listed in prep\config.py first. Step 02 downloads
DEM/land cover from AWS (skipped if data\raw\ext already has them).
