# Step (c): MARL allocation with federated learning + fairness reallocation

The full chain for any Kerala flood:

**GAT severity (step b) → MAPPO dispatch by every relief centre → trained with federated learning (FedAvg) → daily Gini-driven reallocation between centres**

## Simulator (env.py)

* **Episode:** a flood window, with 4 dispatch waves per day (every 6 h).
  Demand comes from the GAT's `people_in_need`, for any dates.
* **Resources** (KSDMA minimum relief standards, per person per day): 1 food ration (2,400 kcal),
  20 L water, and 1/50 of a medical kit.
* **52 relief centres** with simulated stock. The opening stock is 2 days of their area's expected
  need. The daily state resupply follows the need curve (one-day lag, ±20% noise). Total supply over
  the event is 70% of need, because relief is scarce.
* **Roads:** each day, main-road links close at random. The chance of closing rises with the GAT
  severity there and the link's 100-year flood depth, or with landslide susceptibility. Travel
  times are recomputed on the remaining network. Goods sent to a cut-off taluk do not arrive.
* Each centre can serve up to 8 candidate taluks (all of its district first, then the nearest).
  It can also transfer stock to its 6 nearest centres, once a day.

## Allocators compared (baselines.py, realloc.py, mappo.py)

| Method | Idea |
|---|---|
| Share by need | each centre sends half its stock, split by unmet need |
| Home centre only | each taluk is served only by its nearest centre |
| Optimiser (LP) | linear program each wave, maximising severity-weighted need covered |
| Coordinated share | each taluk's unmet need is divided among the centres that can reach it, so no double delivery |
| + fairness reallocation | daily centre-to-centre transfers of surplus stock, prioritising districts with the lowest share of need met so far (Gini step) |
| + hand-tuned fairness tilt | the coordinated rule tilted towards under-served taluks |
| **MAPPO** | each centre sets 4 knobs every wave (fairness tilt, vulnerability weight, severity weight, release amount) from its own observation. One shared policy (parameter sharing), centralised critic, PPO. The reward is need met minus the Gini of cumulative fulfilment, half statewide and half over the centre's own taluks |
| **MAPPO + federated** | 14 district clients. Each trains on its own centres only, with a local critic that sees only its own data. Only network weights are averaged (FedAvg via Flower's `aggregate`) |

Training floods: 2018 (8-24 Aug) plus 4 variants of it (60% and 130% rain, the rain map flipped
north/south, and rain shifted inland), with 8 random road-closure patterns each.
Test: 5 **new** road-closure patterns on 2018, and the **July 2024 flood, never seen in training**.

## Results (mean of 5 test runs)

**2018** (supply = 66% of need, so 66% is the ceiling):

| Method | Need met | Worst taluk | Worst district | Gini (lower = fairer) |
|---|---|---|---|---|
| Share by need | 63.5% | 13.2% | 34.3% | 0.180 |
| Home centre only | 60.2% | 22.0% | 23.8% | 0.211 |
| Optimiser (LP) | **64.0%** | 6.4% | 8.0% | 0.266 |
| Coordinated + reallocation | 63.9% | 22.4% | 39.9% | 0.160 |
| Hand-tuned fair rule + reallocation | 63.6% | 28.2% | 41.5% | 0.139 |
| **MAPPO + reallocation** | 63.8% | **30.3%** | 40.9% | 0.135 |
| **MAPPO + FedAvg + reallocation** | 63.5% | 29.7% | **42.0%** | **0.133** |

**July 2024, unseen flood:**

| Method | Need met | Worst taluk | Worst district | Gini |
|---|---|---|---|---|
| Optimiser (LP) | **57.9%** | 3.0% | 12.9% | 0.240 |
| Coordinated + reallocation | 57.1% | 28.0% | 28.5% | 0.183 |
| Hand-tuned fair rule + reallocation | 56.0% | **30.0%** | **30.2%** | **0.166** |
| **MAPPO + reallocation** | 57.3% | 29.8% | 30.2% | 0.176 |
| **MAPPO + FedAvg + reallocation** | 57.2% | 21.2% | 21.9% | 0.167 |

**What this shows:**
* Every method meets about the same share of need, because supply is the limit. The difference
  is who gets it. The optimiser meets slightly more but leaves some taluks with only 3-6%.
  MAPPO keeps the worst-served taluk at about 30% and has the lowest inequality, for 0.2 points
  less need met.
* On 2018, MAPPO and the federated version are the fairest of all methods. The federated version
  keeps each district's data local and costs only 0.3 points of need met.
* On the unseen 2024 flood, centralised MAPPO stays close to the best on every measure.
  The federated version keeps a low Gini but lets one district fall to 22%, so it generalises
  less evenly.
* Honest note: MAPPO's gain over the hand-tuned fair rule is small. Five earlier designs (dev/)
  that picked every taluk share directly never beat the simple rules, because with 52 agents
  sharing one reward each centre gets too little learning signal. Learning 4 knobs on top of a
  good rule was the design that worked.
* The fairness reallocation alone adds 0.1-0.3 points of need met. Most of its value is in the
  dashboard: it shows which centres moved stock where, and why.

## Files

* env.py, baselines.py, realloc.py, mappo.py, make_events.py, train_all.py
* events/*.csv: flood scenarios (GAT output)
* actor_central.pt, actor_federated.pt: trained policies
* metrics.json, train_*.log
* For the dashboard (federated policy, 2018):
  * plan_2018_federated.csv: every shipment (wave, centre, taluk, amounts, travel time)
  * inventory_2018_federated.csv: each centre's stock before every wave
  * transfers_2018_federated.csv: centre-to-centre reallocations
* dev/: earlier MAPPO versions, kept for the write-up

Run: `pip install torch scipy pandas flwr`, then `python models/marl/make_events.py`, then
`python models/marl/train_all.py central` (about 30 min), `... federated` (about 60 min),
and `... eval`.
