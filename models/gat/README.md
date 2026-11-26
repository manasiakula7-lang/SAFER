# Step (b): GAT severity model

Daily severity (0-1) and people in need for each of the 63 taluks, 1-31 Aug 2018.
These outputs feed the MARL allocation in step (c).

## Works for any Kerala flood

RESPONDA is meant for future floods, and 2018 is the training and demo case. Nothing event-specific
is stored in the model. Every rain-based input is computed from the daily rainfall you give it:

* `predict.py my_rain.csv out.csv` takes daily taluk rainfall (date, taluk_id, rain_mm) for
  any dates and returns severity and people in need.
* `rain_from_stations()` turns raw gauge readings (date, lat, lon, rain_mm) into taluk rainfall.
* `demand_scale.json` holds K, the people-per-severity scale. It defaults to the 2018 value;
  pass `--people-per-unit` to change it.

Unseen-flood check: July 2024 rain (Wayanad landslide, from block B v6 telemetry, file
`example_severity_2024_jul_wayanad.csv`). The model peaks on 30 Jul, the day of the landslide,
with no 2018 dates involved. Its limits on that event:
1. The landslide was very local (Meppadi, in Vythiri taluk), and Vythiri ranks 15th of 63 that day,
   so taluk level is too coarse for a single-village landslide.
2. With the 2018 K the statewide total of 3.2 million is far too high for a smaller event.
   Severity is a relative score, so K must be set for each event, for example from the first
   day's camp count. A proper second-event test needs that event's district impact figures.

## Design

`severity[day, taluk] = sigmoid(susceptibility[taluk] + hazard[day, taluk])`

* **Susceptibility** (how badly a taluk suffers): a ridge-regression prior on 5 fixed taluk
  traits (flood-zone %, high-landslide %, steep %, low-lying %, elderly %) plus 2 numbers from
  the current event's rain (each taluk's max 3-day and max 7-day rain). It is fitted only on the
  training districts. A 2-layer GATv2 over the taluk graph adds a penalised correction from
  neighbouring taluks.
* **Hazard** (how bad today's weather is): today's, 3-day and 7-day rain with non-negative weights,
  so more rain can never lower severity. It is mixed across neighbours by GATv2 attention and
  also drives a head that predicts the IMD daily warning colour.
* **Graph:** 63 taluks with 147 links, from shared borders plus road links under 40 min.
  Attention also sees each link's travel time and whether it is a border.

## Training targets (real 2018 data, district level only)

1. A district impact index: the mean z-score of relief camps, houses destroyed and deaths
   (all per capita) and landslides per km².
2. The IMD observed warning level per district per day, 8-22 Aug.

There is no taluk-level ground truth. Taluk detail comes from taluk features and the graph.

## Results (2018, leave-one-district-out: each district hidden in turn, 3 seeds)

| Model | District impact rank corr. | Impact MAE | Warning accuracy | Within one level | Warning macro-F1 |
|---|---|---|---|---|---|
| **GAT (this model)** | **0.76** | **0.30** | **69.5%** | 93.3% | **0.57** |
| Same network, graph switched off | 0.77 | 0.29 | 69.5% | 93.8% | 0.56 |
| Ridge regression (same 7 features) | 0.77 | 0.30 | - | - | - |
| Hazard index, no training | 0.81 | - | - | - | - |
| IMD's own forecast | - | - | 41.4% | 77.1% | 0.35 |

* On daily warnings the model is far ahead of IMD's same-day forecast (69.5% vs 41.4%).
* On the district ranking, every method lands between 0.76 and 0.81. With only 14 districts that
  difference is noise. A swap of one or two districts moves the score by about 0.05, so no method
  can be called better on this data.
* What the GAT adds is the daily, taluk-level severity the allocation needs, which a district-level
  regression or hazard score cannot give.
* With one flood and 14 districts, the graph links do not measurably improve accuracy. Earlier
  versions (dev/) scored 72% on warnings but ranked districts at 0.48, or peaked on the wrong day.

**Demand (2018):** people_in_need = K x severity x population. K is set so that Alappuzha's peak
equals the 301,719 people it actually sheltered. Statewide peak: 4.4 million on 16 Aug, against
roughly 5.4 million officially affected.

## Files

* common.py: input building shared by training and prediction
* predict.py: run on any flood's rainfall
* demand_scale.json: K
* build_graph.py: builds graph.npz and features.npz
* gat.py: the model
* train.py: held-out evaluation, baselines and final training (`--final-only` skips the evaluation)
* gat_seed{0,1,2}.pt: final weights (average the 3)
* severity_daily_taluk.csv: date, taluk_id, severity, people_in_need
* attention_edges.csv: neighbour attention, for the GAT page
* metrics.json, train.log: all numbers above
* dev/: first two versions, kept for the write-up

Run: `pip install torch scipy pandas geopandas`, then `python models/gat/build_graph.py`
and `python models/gat/train.py` (about 30 min on CPU).
