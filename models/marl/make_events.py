"""Flood scenarios for training and testing the allocators.

Allocation must work for any future flood, so agents train on several
scenarios, not just 2018. Each is a daily taluk rainfall pattern passed through
the step (b) GAT (predict.py) to get severity and people in need.

train:  2018 (8-24 Aug) and four variants of it: 60% and 130% rain, the rain
        map flipped north<->south, and rain shifted one district inland
test:   July 2024 (20 Jul - 5 Aug, Wayanad landslide), never seen in training
Writes events/<name>.csv
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "gat"))
from predict import predict, load_models

P = HERE.parents[1] / "data" / "processed"
OUT = HERE / "events"; OUT.mkdir(exist_ok=True)
t = pd.read_csv(P / "taluks.csv")
r18 = pd.read_csv(P / "rainfall_daily_taluk.csv")
r18 = r18[(r18.date >= "2018-08-08") & (r18.date <= "2018-08-24")]
models = load_models()

def save(name, rain):
    predict(rain, models=models).to_csv(OUT / f"{name}.csv", index=False)
    print(name, rain.date.nunique(), "days")

save("2018", r18)
save("2018_light", r18.assign(rain_mm=r18.rain_mm * 0.6))
save("2018_heavy", r18.assign(rain_mm=r18.rain_mm * 1.3))
order = t.sort_values("lat").taluk_id.tolist()
flip = dict(zip(order, order[::-1]))
save("2018_flipped", r18.assign(taluk_id=r18.taluk_id.map(flip)))
by_lon = t.sort_values(["district", "lon"]).taluk_id.tolist()
inland = {a: b for a, b in zip(by_lon, by_lon[1:] + by_lon[:1])}
save("2018_inland", r18.assign(taluk_id=r18.taluk_id.map(inland)))
save("2024_test", pd.read_csv(P / "example_rain_2024_jul_wayanad.csv"))
