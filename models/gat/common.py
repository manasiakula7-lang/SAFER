"""Inputs shared by training (train.py) and inference on any flood (predict.py).

Everything event-specific is computed from the daily taluk rainfall you pass
in, so the same code works for 2018 or any future Kerala flood.

  static traits (fixed per taluk): exposure, vulnerability, terrain, flood /
      landslide hazard maps, coping capacity  -> standardised with 2018-fit stats
  daily inputs: log rain today, 3-day, 7-day  -> standardised with 2018-fit stats
  event rain (from the same rainfall): each taluk's max 3-day and max 7-day
      rain over the window -> used by the susceptibility prior
"""
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).parent
P = HERE.parents[1] / "data" / "processed"

STATIC_COLS = ["log_pop", "log_density", "elderly60_pct", "disabled_pct_dist", "st_pct", "low_lying_pct",
               "steep_pct", "water_pct", "flood100_pct", "flood100_depth_m", "ls_high_pct",
               "road_flood100_pct", "camp_cap_per_1k"]
PRIOR_STATIC = ["flood100_pct", "ls_high_pct", "steep_pct", "low_lying_pct", "elderly60_pct"]
PRIOR_COLS = PRIOR_STATIC + ["event_max3d_mm", "event_max7d_mm"]


def master():
    m = pd.read_csv(P / "taluk_master.csv")
    m["log_pop"] = np.log(m.population)
    m["log_density"] = np.log(m.density_per_km2)
    m["camp_cap_per_1k"] = 1000 * m.camp_capacity / m.population
    return m


def graph():
    G = np.load(HERE / "graph.npz")
    ids = list(G["ids"]); N = len(ids)
    mask = torch.eye(N, dtype=torch.bool); mask[G["src"], G["dst"]] = True
    eattr = torch.zeros(N, N, 2)
    eattr[G["src"], G["dst"], 0] = torch.tensor(np.log1p(G["minutes"]) / 4, dtype=torch.float32)
    eattr[G["src"], G["dst"], 1] = torch.tensor(G["border"])
    return ids, mask, eattr


def rain_matrix(df, ids):
    """df: columns date, taluk_id, rain_mm (any dates). Returns (dates, [T,N] array)."""
    r = df.pivot(index="date", columns="taluk_id", values="rain_mm").reindex(columns=ids).fillna(0).sort_index()
    return list(r.index), r.values.astype(float)


def daily_raw(R):
    r = pd.DataFrame(R)
    return np.stack([np.log1p(R), np.log1p(r.rolling(3, min_periods=1).sum().values),
                     np.log1p(r.rolling(7, min_periods=1).sum().values)], -1)


def event_rain(R):
    r = pd.DataFrame(R)
    return np.c_[r.rolling(3, min_periods=1).sum().max().values, r.rolling(7, min_periods=1).sum().max().values]


def build_inputs(R, m, norm):
    """R [T,N] daily rain; norm = dict of 2018-fit standardisation stats."""
    s = (m[STATIC_COLS].fillna(0).values - norm["s_mu"]) / norm["s_sd"]
    d = (daily_raw(R) - norm["d_mu"]) / norm["d_sd"]
    pf = np.c_[m[PRIOR_STATIC].values.astype(float), event_rain(R)]
    return (torch.tensor(s, dtype=torch.float32), torch.tensor(d, dtype=torch.float32), pf)


def fit_norm(R, m):
    s = m[STATIC_COLS].fillna(0).values; d = daily_raw(R).reshape(-1, 3)
    return dict(s_mu=s.mean(0), s_sd=np.where(s.std(0) > 0, s.std(0), 1), d_mu=d.mean(0), d_sd=d.std(0))
