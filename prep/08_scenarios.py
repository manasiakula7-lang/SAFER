"""Simulated flood scenarios: complete input datasets for events that never happened.

Each scenario folder in data/scenarios/<key>/ holds what an operator would feed RESPONDA during a real flood:
  rain.csv     date, taluk_id, rain_mm            daily rainfall per taluk (drives the GAT severity)
  roads.csv    date, wave, lat, lon, action, note  road closures / re-openings as they are reported
  reports.csv  date, wave, kind, text, taluk_id, people, days, centre_id, food, water, med
               field reports arriving during the event (needs, landslides, lost stock)
scenarios.json lists them with the people-per-severity scale (K) used for each.

Rainfall is generated from a simple storm model: monsoon background + one or more storm cells
(Gaussian in space, a time profile, stronger on high ground) + day-to-day noise.  K is chosen so the
peak number of people in need matches a stated target.  Roads and reports are placed where the GAT
says severity is highest, at the time it is highest.

Run from the Responda folder:  python prep/08_scenarios.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import engine  # noqa: E402  (imports torch before scipy)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

OUT = ROOT / "data" / "scenarios"

SCENARIOS = {
    "south_deluge": dict(
        name="Simulated: South Kerala deluge",
        description="A deep depression stalls over central Travancore for a week. Pathanamthitta, Kottayam and "
                    "Alappuzha take the heaviest rain; rivers spill into Kuttanad.",
        start="2027-08-04", days=14, seed=11, background=22, target_peak=1_800_000,
        cells=[dict(lat=9.30, lon=76.75, sigma=0.55, peak=245, day=6.5, width=2.6)]),
    "malabar_cloudburst": dict(
        name="Simulated: Malabar hill cloudburst",
        description="Two short, very intense bursts over the Wayanad and Nilambur hills. Landslides cut "
                    "ghat roads; the coast is mostly spared.",
        start="2027-07-26", days=9, seed=22, background=14, target_peak=400_000,
        cells=[dict(lat=11.62, lon=76.08, sigma=0.32, peak=330, day=2.6, width=0.9),
               dict(lat=11.45, lon=76.25, sigma=0.30, peak=290, day=4.8, width=0.9)]),
    "central_week": dict(
        name="Simulated: Central Kerala flood week",
        description="A seven-day burst over the Periyar and Chalakudy basins. Ernakulam, Thrissur and "
                    "Idukki are hit hardest; the peak comes on day 4.",
        start="2027-08-10", days=7, seed=44, background=20, target_peak=1_200_000,
        cells=[dict(lat=10.15, lon=76.55, sigma=0.5, peak=260, day=3.0, width=1.4)]),
    "statewide_two_spell": dict(
        name="Simulated: Statewide two-spell monsoon",
        description="A long, active monsoon: a first spell over the north, a short break, then a stronger "
                    "spell sweeping the whole state from Kasaragod to Thiruvananthapuram.",
        start="2027-06-20", days=18, seed=33, background=26, target_peak=3_000_000,
        cells=[dict(lat=11.6, lon=75.9, sigma=1.0, peak=165, day=4.0, width=2.0),
               dict(lat=10.6, lon=76.4, sigma=1.3, peak=200, day=12.0, width=2.4, drift=(-0.18, 0.02))]),
}


def make_rain(M, sc):
    rng = np.random.default_rng(sc["seed"])
    tk = M.master.set_index("taluk_id").loc[M.ids]
    lat, lon = tk.lat.values, tk.lon.values
    oro = 1 + 0.7 * np.clip(tk.elev_mean_m.values / 800, 0, 1)          # more rain on the ghats
    dates = pd.date_range(sc["start"], periods=sc["days"]).strftime("%Y-%m-%d")
    T, N = len(dates), len(lat)
    R = np.zeros((T, N))
    for t in range(T):
        base = sc["background"] * (0.6 + 0.4 * np.sin(np.pi * t / T)) * (0.8 + 0.4 * oro / oro.max())
        day = base.copy()
        for c in sc["cells"]:
            dlat, dlon = c.get("drift", (0, 0))
            clat, clon = c["lat"] + dlat * (t - c["day"]), c["lon"] + dlon * (t - c["day"])
            d2 = ((lat - clat) / c["sigma"]) ** 2 + ((lon - clon) * np.cos(np.radians(clat)) / c["sigma"]) ** 2
            prof = np.exp(-0.5 * ((t - c["day"]) / c["width"]) ** 2)
            day += c["peak"] * prof * np.exp(-0.5 * d2) * oro / oro.mean()
        day *= rng.lognormal(0, 0.28, N) * rng.lognormal(0, 0.12)        # local and day-wide variation
        R[t] = np.round(np.clip(day, 0, 450), 1)
    return [[d, tid, float(R[t, i])] for t, d in enumerate(dates) for i, tid in enumerate(M.ids)], dates


def pick_edge(M, taluk, used, rng):
    rank = {"trunk": 0, "primary": 1, "secondary": 2, "tertiary": 3}
    cand = [i for i in range(len(M.e_taluk)) if M.e_taluk[i] == taluk and i not in used]
    if not cand:
        return None
    cand.sort(key=lambda i: (rank.get(M.e_type[i], 4), rng.random()))
    return cand[0]


def main():
    M = engine.Models()
    tk = M.master.set_index("taluk_id")
    names = dict(zip(M.geo.tids, M.taluks.taluk))
    cent = M.geo.cent
    index = {}
    OUT.mkdir(parents=True, exist_ok=True)
    for key, sc in SCENARIOS.items():
        rng = np.random.default_rng(sc["seed"] + 100)
        rows, dates = make_rain(M, sc)
        _, sev, _, _ = M.run_gat(rows)
        pop = M.geo.pop
        k = sc["target_peak"] / (sev * pop[None]).sum(1).max()
        people = sev * pop[None] * k
        peak = int(people.sum(1).argmax())
        order = np.argsort(-(sev[max(peak - 1, 0)]))          # most severe taluks just before the peak
        top = [M.ids[i] for i in order[:8]]
        ls = tk.loc[top, "ls_high_pct"].values + tk.loc[top, "ls_mod_pct"].values

        # roads: closures in the worst taluks around the peak, some re-opened later
        roads, used = [], set()
        for j, t in enumerate(top[:6]):
            e = pick_edge(M, t, used, rng)
            if e is None:
                continue
            used.add(e)
            why = "landslide" if ls[j] > 5 else "flooded"
            d0 = int(np.clip(peak - 1 + rng.integers(-1, 2), 0, len(dates) - 2))
            lat, lon = float(M.e_mid_lat[e]), float(M.e_mid_lon[e])
            roads.append([dates[d0], int(rng.integers(1, 5)), round(lat, 5), round(lon, 5), "close", f"{why} road in {names[t]}"])
            if j % 2 == 0 and d0 + 3 < len(dates):
                roads.append([dates[d0 + 3], 1, round(lat, 5), round(lon, 5), "open", f"road in {names[t]} cleared"])

        # reports: stranded people and needs where severity is high, a landslide, lost stock at a centre
        reps = []
        for j, t in enumerate(top[:6]):
            d = int(np.clip(peak - 2 + j % 4, 0, len(dates) - 1))
            n = int(round(people[d, M.tix[t]] * rng.uniform(0.02, 0.06), -1)) or 50
            what = ["food and drinking water", "food, water and medicines", "drinking water", "medicines and food"][j % 4]
            reps.append([dates[d], int(rng.integers(1, 5)), "need", f"{n} people stranded in {names[t]}, need {what}",
                         t, n, 3, "", "", "", ""])
        lt = top[int(np.argmax(ls))] if len(top) else M.ids[0]
        d = int(np.clip(peak, 0, len(dates) - 1))
        n = int(rng.integers(8, 25)) * 10
        reps.append([dates[d], 2, "road_block", f"Landslide blocks the main road in {names[lt]}, {n} people cut off", lt, n, 4, "", "", "", ""])
        ci = [i for i in range(len(cent)) if cent.taluk_id.iloc[i] in top[:4]] or [0]
        c = cent.iloc[ci[0]]
        reps.append([dates[min(peak + 1, len(dates) - 1)], 1, "stock", f"Flood water entered the store at {c['name']}, part of the food stock lost",
                     c.taluk_id, "", "", c.centre_id, -1500, -2000, 0])

        f = OUT / key
        f.mkdir(exist_ok=True)
        pd.DataFrame(rows, columns=["date", "taluk_id", "rain_mm"]).to_csv(f / "rain.csv", index=False)
        pd.DataFrame(roads, columns=["date", "wave", "lat", "lon", "action", "note"]).to_csv(f / "roads.csv", index=False)
        pd.DataFrame(reps, columns=["date", "wave", "kind", "text", "taluk_id", "people", "days", "centre_id", "food", "water", "med"]).to_csv(f / "reports.csv", index=False)
        index[key] = dict(name=sc["name"], description=sc["description"], start=dates[0], end=dates[-1], days=len(dates),
                          people_per_unit=round(float(k), 4), peak_people=int(people.sum(1).max()), peak_date=dates[peak],
                          worst_taluks=[names[t] for t in top[:3]], road_events=len(roads), reports=len(reps))
        print(key, index[key])
    json.dump(index, open(OUT / "scenarios.json", "w"), indent=1)


if __name__ == "__main__":
    main()
