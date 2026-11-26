"""Run the trained GAT on ANY Kerala flood.

Input: a CSV of daily taluk rainfall with columns date, taluk_id, rain_mm
(taluk_ids T01-T63 as in data/processed/taluks.csv). Any dates, any length.
Use rain_from_stations() first if you only have gauge readings.

    python models/gat/predict.py my_rain.csv out.csv [--people-per-unit K]

Output: date, taluk_id, severity (0-1), people_in_need.
people_in_need = K x severity x population. K defaults to the 2018 value
(models/gat/demand_scale.json, anchored on Alappuzha's 301,719 sheltered);
change it for a different scale of event or once real camp counts come in.
"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import common
from gat import SeverityGAT


def load_models():
    return [torch.load(p, weights_only=False) for p in sorted(HERE.glob("gat_seed*.pt"))]


def predict(rain_df, people_per_unit=None, models=None):
    ids, mask, eattr = common.graph()
    m = common.master()
    dates, R = common.rain_matrix(rain_df, ids)
    models = models or load_models()
    sevs = []
    for ck in models:
        static, dyn, pf = common.build_inputs(R, m, ck["norm"])
        r = ck["ridge"]
        prior = torch.tensor(np.c_[(pf - r["mu"]) / r["sd"], np.ones(len(ids))] @ r["w"], dtype=torch.float32)
        net = SeverityGAT(static.shape[1], dyn.shape[2])
        net.load_state_dict(ck["state_dict"]); net.eval()
        with torch.no_grad():
            sev, *_ = net(static, dyn, mask, eattr, prior)
        sevs.append(sev.numpy())
    sev = np.mean(sevs, 0)
    k = people_per_unit or json.load(open(HERE / "demand_scale.json"))["people_per_severity_unit"]
    need = sev * m.population.values[None] * k
    return pd.DataFrame([(dates[t], ids[i], round(float(sev[t, i]), 4), int(need[t, i]))
                         for t in range(len(dates)) for i in range(len(ids))],
                        columns=["date", "taluk_id", "severity", "people_in_need"])


def rain_from_stations(st_df, power=2, k=6, max_km=80):
    """Gauge readings (date, lat, lon, rain_mm) -> daily taluk rainfall by inverse-distance weighting."""
    t = pd.read_csv(common.P / "taluks.csv")
    rows = []
    p = np.pi / 180
    for day, g in st_df.groupby("date"):
        a = (np.sin((g.lat.values[None] - t.lat.values[:, None]) * p / 2) ** 2 + np.cos(t.lat.values[:, None] * p)
             * np.cos(g.lat.values[None] * p) * np.sin((g.lon.values[None] - t.lon.values[:, None]) * p / 2) ** 2)
        d = 12742 * np.arcsin(np.sqrt(a))
        for i in range(len(t)):
            idx = np.argsort(d[i])[:k]
            idx = idx[d[i, idx] <= max_km] if (d[i, idx] <= max_km).any() else idx[:3]
            w = 1 / np.maximum(d[i, idx], 1) ** power
            rows.append((day, t.taluk_id[i], float((w * g.rain_mm.values[idx]).sum() / w.sum())))
    return pd.DataFrame(rows, columns=["date", "taluk_id", "rain_mm"])


if __name__ == "__main__":
    a = sys.argv[1:]
    k = float(a[a.index("--people-per-unit") + 1]) if "--people-per-unit" in a else None
    out = predict(pd.read_csv(a[0]), k)
    out.to_csv(a[1], index=False)
    print(out.groupby("date").people_in_need.sum().to_string())
