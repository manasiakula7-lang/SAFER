"""Train + evaluate the two-branch severity GAT (step b). v1 = gat_v1.py/train_v1.py.

Supervision is real 2018 data at district level (no taluk ground truth exists):
  1. impact loss: each district's population-weighted mean taluk susceptibility
     should equal its impact index (camps, houses, deaths, landslides).
     Susceptibility = ridge prior (fitted only on training districts) + GAT
     correction; the correction is L2-penalised so it is used only where the
     neighbours genuinely help.
  2. warning loss: district-mean warn logit vs IMD *observed* warning level
     (ordinal, 8-22 Aug) -- teaches the day-to-day timing.
Evaluation: leave-one-district-out (14 folds): the held-out district's impact
and warnings are hidden in training. 3 seeds per fold, averaged.
Baselines under the same protocol: hazard index (no training), ridge regression
on district features, the same network with the graph switched off (no-graph),
and IMD's own forecast for the warning task.
Final model: trained on all 14 districts (3 seeds), exports severity + demand.
"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).parent))
from gat import SeverityGAT

torch.set_num_threads(4)
HERE = Path(__file__).parent
P = HERE.parents[1] / "data" / "processed"
import common
D = np.load(HERE / "features.npz")
ND = len(D["districts"])
ids, mask, eattr = common.graph(); N = len(ids)
_m = common.master()
_dates, R18 = common.rain_matrix(pd.read_csv(P / "rainfall_daily_taluk.csv"), ids)
NORM = common.fit_norm(R18, _m)
static, dyn, _pf = common.build_inputs(R18, _m, NORM)
KEEP, DYN_KEEP = common.STATIC_COLS, ["rain", "rain3", "rain7"]
nd = torch.tensor(D["node_district"]); pop = torch.tensor(D["pop"], dtype=torch.float32)
warn = torch.tensor(D["warn_actual"], dtype=torch.float32)  # [T, ND] nan where missing
impact = torch.tensor(D["impact"])
M = torch.zeros(ND, N); M[nd, torch.arange(N)] = pop; M = M / M.sum(1, keepdim=True)  # pop weights
EVENT = slice(7, 31)  # 8-31 Aug


def district_peak(sev):
    peak = sev[EVENT].topk(3, dim=0).values.mean(0)  # [N]
    return M @ peak


def ridge_prior(train_d, alpha=1.0):
    # fit on district aggregates (pop-weighted), apply to each taluk
    Xd = M.numpy() @ _pf
    mu, sd = Xd[train_d].mean(0), Xd[train_d].std(0)
    Z = np.c_[(Xd - mu) / sd, np.ones(ND)]
    w = np.linalg.solve(Z[train_d].T @ Z[train_d] + alpha * np.eye(Z.shape[1]), Z[train_d].T @ D["impact"][train_d])
    Zt = np.c_[(_pf - mu) / sd, np.ones(N)]
    ridge_prior.last = dict(w=w, mu=mu, sd=sd)
    return torch.tensor(Zt @ w, dtype=torch.float32)


def fit(train_d, seed, use_graph=True, epochs=300):
    torch.manual_seed(seed)
    prior = ridge_prior(train_d)
    net = SeverityGAT(static.shape[1], dyn.shape[2], use_graph=use_graph)
    ab = torch.nn.Parameter(torch.tensor([1.0, 0.0]))  # impact = a*peak + b
    th = torch.nn.Parameter(torch.tensor([-1.0, 0.0, 1.0]))  # ordinal thresholds
    opt = torch.optim.AdamW(list(net.parameters()) + [ab, th], lr=5e-3, weight_decay=1e-2)
    tr = torch.zeros(ND, dtype=torch.bool); tr[train_d] = True
    wmask = ~torch.isnan(warn) & tr[None]
    for ep in range(epochs):
        net.train(); opt.zero_grad()
        sev, wl, _, susc, resid = net(static, dyn, mask, eattr, prior)
        pred = M @ susc
        l_imp = F.mse_loss(pred[tr], impact[tr]) + 0.5 * resid.pow(2).mean()
        dwl = (wl @ M.T)  # [T, ND] district warn logit
        cdf = torch.sigmoid(dwl[..., None] - torch.sort(th).values)  # P(level > k)
        tgt = torch.stack([(warn > k).float() for k in range(3)], -1)
        l_w = F.binary_cross_entropy(cdf[wmask], torch.nan_to_num(tgt)[wmask])
        # severity should rise with the warning signal too (shared timing)
        l_link = F.mse_loss((sev @ M.T)[wmask], (torch.nan_to_num(warn) / 3)[wmask])
        loss = l_imp + 0.5 * l_w + 0.2 * l_link
        loss.backward(); opt.step()
    net.eval()
    with torch.no_grad():
        sev, wl, att, susc, _ = net(static, dyn, mask, eattr, prior)
        pred = M @ susc
        dwl = wl @ M.T
        lvl = (torch.sigmoid(dwl[..., None] - torch.sort(th).values) > 0.5).sum(-1)
    fit.last = (net, prior)
    return sev, pred, lvl, att


def warn_metrics(pred_lvl, true_lvl):
    ok = ~np.isnan(true_lvl)
    p, t = pred_lvl[ok], true_lvl[ok].astype(int)
    f1 = []
    for c in range(4):
        tp = ((p == c) & (t == c)).sum(); fp = ((p == c) & (t != c)).sum(); fn = ((p != c) & (t == c)).sum()
        f1.append(2 * tp / max(2 * tp + fp + fn, 1))
    return dict(accuracy=float((p == t).mean()), within_one=float((abs(p - t) <= 1).mean()), macro_f1=float(np.mean(f1)))


SEEDS = [0, 1, 2]
FINAL_ONLY = '--final-only' in sys.argv
res = json.load(open(HERE / 'metrics.json')) if FINAL_ONLY else {}
warn_np = D["warn_actual"]
for name, use_graph in ([] if FINAL_ONLY else [("GAT", True), ("No-graph (same net, self-loops only)", False)]):
    imp_pred = np.zeros(ND); w_pred = np.full_like(warn_np, np.nan)
    for d in range(ND):
        tr = [x for x in range(ND) if x != d]
        ps, ls = [], []
        for s in SEEDS:
            _, pred, lvl, _ = fit(tr, s, use_graph)
            ps.append(pred[d].item()); ls.append(lvl[:, d].numpy())
        imp_pred[d] = np.mean(ps)
        w_pred[:, d] = np.round(np.mean(ls, 0))
        print(name, D["districts"][d], round(imp_pred[d], 2), "true", round(float(impact[d]), 2), flush=True)
    res[name] = dict(impact_spearman=float(spearmanr(imp_pred, D["impact"]).statistic),
                     impact_mae=float(np.abs(imp_pred - D["impact"]).mean()),
                     **{f"warn_{k}": v for k, v in warn_metrics(w_pred, warn_np).items()},
                     impact_pred=imp_pred.round(3).tolist())

# ---- baselines (cheap, always recomputed) ----
m = pd.read_csv(P / "taluk_master.csv")
dists = list(D["districts"])
agg = pd.DataFrame(M.numpy() @ _pf, columns=common.PRIOR_COLS)  # same 7 features as the prior
z = (agg - agg.mean()) / agg.std()
haz = (z.flood100_pct + z.ls_high_pct + z.event_max7d_mm).values / 3
res["Hazard index (flood + landslide + rain, no training)"] = dict(
    impact_spearman=float(spearmanr(haz, D["impact"]).statistic), impact_pred=haz.round(3).tolist())
X = np.c_[z.values, np.ones(ND)]; rp = np.zeros(ND)
for d in range(ND):
    tr = [x for x in range(ND) if x != d]
    w = np.linalg.solve(X[tr].T @ X[tr] + 1.0 * np.eye(X.shape[1]), X[tr].T @ D["impact"][tr])
    rp[d] = X[d] @ w
res["Ridge regression on district features"] = dict(
    impact_spearman=float(spearmanr(rp, D["impact"]).statistic), impact_mae=float(np.abs(rp - D["impact"]).mean()),
    impact_pred=rp.round(3).tolist())
fc_lvl = np.full_like(warn_np, np.nan)
wdf = pd.read_csv(P / "warnings_daily_district.csv", parse_dates=["date"]).replace({"Kozhikkode": "Kozhikode"})
L = {"Green": 0, "Yellow": 1, "Orange": 2, "Red": 3}
days = list(D["days"])
for r in wdf.itertuples():
    fc_lvl[days.index(r.date.strftime("%Y-%m-%d")), dists.index(r.district)] = L[r.predicted_rainfall]
res["IMD's own forecast (warning task)"] = {f"warn_{k}": v for k, v in warn_metrics(fc_lvl, warn_np).items()}

# ---- final model on all districts ----
sevs, atts = [], []
for s in SEEDS:
    sev, pred, _, att = fit(list(range(ND)), s, True)
    net_, prior_ = fit.last
    torch.save({'state_dict': net_.state_dict(), 'ridge': ridge_prior.last, 'norm': NORM,
                'prior_cols': common.PRIOR_COLS, 'static_cols': KEEP}, HERE / f'gat_seed{s}.pt')
    sevs.append(sev.numpy()); atts.append(att.mean(-1).numpy())  # avg over heads
sev = np.mean(sevs, 0)  # [T, N]
att = np.mean(atts, 0)  # [i, j]

# demand: people needing relief = k * severity * population, k anchored so that
# Alappuzha's peak equals the 301,719 people it actually sheltered (district report)
ala = [i for i, d in enumerate(D["node_district"]) if dists[d] == "Alappuzha"]
peak_ala = (sev[:, ala] * D["pop"][ala]).sum(1).max()
k = 301719 / peak_ala
json.dump({"people_per_severity_unit": float(k), "anchor": "Alappuzha 2018 peak sheltered 301,719"},
          open(HERE / "demand_scale.json", "w"), indent=2)
need = sev * D["pop"][None] * k
out = pd.DataFrame([(days[t], ids[i], round(float(sev[t, i]), 4), int(need[t, i])) for t in range(len(days)) for i in range(N)],
                   columns=["date", "taluk_id", "severity", "people_in_need"])
out.to_csv(HERE / "severity_daily_taluk.csv", index=False)
edges = pd.DataFrame([(ids[j], ids[i], round(float(att[i, j]), 4)) for i, j in zip(*np.nonzero(mask.numpy())) if i != j],
                     columns=["from_taluk", "to_taluk", "attention"])
edges.to_csv(HERE / "attention_edges.csv", index=False)
res["final"] = dict(demand_scale_k=float(k), statewide_peak_people_in_need=int(need.sum(1).max()),
                    peak_day=days[int(need.sum(1).argmax())])
for kk, v in res.items():
    print(kk, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in v.items() if a != "impact_pred"})
json.dump(res, open(HERE / "metrics.json", "w"), indent=2)
