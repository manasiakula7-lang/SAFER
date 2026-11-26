"""Train centralised + federated MAPPO, evaluate against baselines (step c).

python models/marl/train_all.py [central|federated|eval]
Training: scenarios 2018, 2018_light/heavy/flipped/inland; road-block draws 0-7.
Evaluation: unseen road-block draws 100-104 on 2018, and on 2024_test (a flood
never used in training). Outputs actor_*.pt, metrics.json, plan_*.csv.
"""
import json
import sys
import time
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from env import Geography, ReliefEnv, Config, RES, WAVES
from mappo import Actor, train_central, train_federated, evaluate
import baselines as B

torch.set_num_threads(2)
mode = sys.argv[1] if len(sys.argv) > 1 else "eval"
g = Geography()
ev = lambda n: ReliefEnv(g, pd.read_csv(HERE / "events" / f"{n}.csv"), Config())
TRAIN = ["2018", "2018_light", "2018_heavy", "2018_flipped", "2018_inland"]
ITERS = int(__import__('os').environ.get('ITERS', 1500))

if mode in ("central", "federated"):
    envs = [ev(n) for n in TRAIN]
    for e in envs:
        e.record = False
    t = time.time()
    log = open(HERE / f"train_{mode}.log", "w")
    pr = lambda m: (print(m, flush=True), log.write(m + "\n"), log.flush())
    actor = (train_central if mode == "central" else train_federated)(envs, ITERS, list(range(8)), log=pr)
    torch.save(actor.state_dict(), HERE / f"actor_{mode}.pt")
    pr(f"done in {time.time() - t:.0f}s")
    sys.exit()

# ---------- evaluation ----------
o, _, _ = ev("2018").reset(0)
pols = {}
for m in ["central", "federated"]:
    a = Actor(o.shape[1]); a.load_state_dict(torch.load(HERE / f"actor_{m}.pt")); a.eval(); pols[m] = a
res = {}
for event in ["2018", "2024_test"]:
    env = ev(event)
    rows = {}
    from realloc import fairness_transfers as FT
    for name, fn, tr in [("Share by need", B.share_by_need, None), ("Home centre only", B.home_only, None),
                         ("Optimiser (LP)", B.optimiser, None), ("Coordinated share", B.coordinated, None),
                         ("Coordinated share + fairness reallocation", B.coordinated, FT),
                         ("Coordinated + hand-tuned fairness tilt + reallocation", B.coordinated_fair, FT)]:
        rows[name] = [B.run(env, fn, s, tr) for s in range(100, 105)]
    for name, key in [("MAPPO (centralised) + fairness reallocation", "central"), ("MAPPO + federated (FedAvg) + fairness reallocation", "federated")]:
        rows[name] = [evaluate(env, pols[key], s) for s in range(100, 105)]
    res[event] = {k: {m: round(float(np.mean([r[m] for r in v])), 3) for m in v[0]} for k, v in rows.items()}
    print(event); print(pd.DataFrame(res[event]).T.to_string())
json.dump(res, open(HERE / "metrics.json", "w"), indent=2)

# plan + inventory export for the dashboard (federated policy, 2018, draw 100)
env = ev("2018"); evaluate(env, pols["federated"], 100)
sh = pd.DataFrame(env.log["shipments"], columns=["step", "centre_id", "taluk_id", *RES, "travel_min"])
sh["date"] = [env.dates[s // WAVES] for s in sh.step]; sh["wave"] = sh.step % WAVES + 1
sh.round(2).to_csv(HERE / "plan_2018_federated.csv", index=False)
st = np.array(env.log["stock"])  # [steps, C, R]
inv = pd.DataFrame([(env.dates[t // WAVES], t % WAVES + 1, g.cent.centre_id[c], *st[t, c].round(1))
                    for t in range(len(st)) for c in range(g.C)], columns=["date", "wave", "centre_id", *RES])
inv.to_csv(HERE / "inventory_2018_federated.csv", index=False)
pd.DataFrame(env.log["transfers"], columns=["step", "from_centre", "to_centre", *RES, "travel_min"]).round(2).to_csv(
    HERE / "transfers_2018_federated.csv", index=False)
