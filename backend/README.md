# Step (d): backend

FastAPI + PostgreSQL (own database `responda2`, port **8100**). Nothing from the first prototype is imported.

## Pipeline (per event)

1. **Rainfall in**: a preset (2018, 2019, 2024 in `data/events/`), an uploaded CSV
   (`date,taluk_id,rain_mm` or gauge readings `date,lat,lon,rain_mm`), or new rain sent
   during the event (`POST /api/events/{id}/rain`).
2. **GAT** (`models/gat`) gives each taluk's daily severity and people in need
   (people = severity x population x `people_per_unit`, settable per event).
3. **Fairness reallocation** (`models/marl/realloc.py`): at the start of each day,
   centres with spare stock send it to nearby centres whose districts are worst served so far (Gini step).
4. **MAPPO trained with federated learning** (`actor_federated.pt`) plans every
   dispatch wave (4 per day): how much each of the 52 centres sends to which taluks.
   Other policies can be chosen per event: `central`, `fair_rule`, `optimiser`.
5. The plan waits for **approval with a one-time passphrase**: printed in the server
   window (and, in demo mode, at `GET /api/approver/inbox`). 10 minutes, 3 tries, then
   locked. On approval the wave is applied and a success message is returned.
6. **Reports** (typed or free text), **road closures/openings** and **new rainfall**
   change the state; the waiting plan is replaced by a new one and the changes are returned.

Every change is stored in the `actions` table, so after a restart each event is
rebuilt exactly (same stock, same roads, same pending plan).

## Run (Windows, from the Responda folder)

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements-prep.txt -r requirements-backend.txt
psql -U postgres -f backend\setup_db.sql      # once
python -m backend                             # http://localhost:8100/docs
python -m pytest backend\tests -q             # 11 tests, uses a temporary SQLite file
```

Settings (environment variables, all optional): `RESPONDA_DB`
(default `postgresql+psycopg://responda:responda@localhost:5432/responda2`),
`RESPONDA_PORT` (8100), `RESPONDA_OTP_MINUTES` (10), `RESPONDA_OTP_TRIES` (3),
`RESPONDA_DEMO_INBOX` (1 = show passphrases at /api/approver/inbox; set 0 for real use).

## Endpoints (all under /api)

| | |
|---|---|
| `GET presets`, `GET policies`, `GET geo/taluks`, `GET geo/centres`, `GET geo/roads` | reference data |
| `POST events` `{preset}` or `{rain}` / `{stations}`; `POST events/upload` (CSV) | start an event (runs the GAT, proposes the first plan) |
| `GET events`, `GET events/{id}` | events, clock (day, wave) |
| `POST events/{id}/rain` | new rainfall: GAT re-run from today, re-plan |
| `GET events/{id}/gat?day=` | GAT page: severity, rank, people per taluk, attention links, district timeline |
| `GET events/{id}/inventory` | stock and days of cover per centre |
| `GET events/{id}/plan`, `POST events/{id}/plan` | plan waiting for approval / make a new one |
| `GET plans/{id}` | shipments, transfers, inventory before / transfer out / shipped / after |
| `POST plans/{id}/approve` `{approver, passphrase}` | apply; returns success message, next plan |
| `POST plans/{id}/reject`, `POST plans/{id}/resend` | reject / new passphrase |
| `GET approver/inbox` | demo only: pending passphrases |
| `GET events/{id}/decisions?status=` | all decisions page |
| `POST events/{id}/reports`, `GET events/{id}/reports` | field reports (need, road_block, road_clear, stock) |
| `GET events/{id}/roads?day=` | blocked roads (flood, landslide, reported) as GeoJSON |
| `POST events/{id}/roads` `{action: close/open, lat, lon or edge_ids}` | manual closure/opening |
| `GET events/{id}/route?centre_id=&taluk_id=` | route today vs normal route, blocked links on it |
| `GET events/{id}/metrics`, `GET metrics/models` | metrics page: live event + offline model results |

Free-text reports are read by simple rules: kind from keywords (landslide, blocked,
reopened, warehouse...), place from taluk or district names, people from numbers
("30 families" = 120 people). "Landslide ... 200 people stranded in Nilambur" closes the
nearest main road and adds 200 people's need for 3 days.

Road blocks are simulated each day from flood depth and landslide susceptibility x GAT
severity (as in step c); reported closures are added on top.
