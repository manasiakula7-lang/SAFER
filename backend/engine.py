"""The live pipeline for one flood event:

  rainfall --GAT--> taluk severity + people in need
           --fairness reallocation (Gini)--> centre-to-centre transfers (start of each day)
           --MAPPO actor trained with federated learning--> dispatch plan (each wave)
           --one-time passphrase--> applied to the simulator
  field reports / road closures / new rainfall change the state and trigger a new plan.

Every change is stored as an Action so an event can be rebuilt exactly after a restart.
"""
import torch  # noqa: F401  (load before scipy: avoids an MKL clash on some installs)
import copy
import json
import re
import sys
import threading

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from config import DATA, GAT_DIR, MARL_DIR, ROOT

sys.path.insert(0, str(GAT_DIR))
sys.path.insert(0, str(MARL_DIR))
import common  # noqa: E402  (models/gat)
from gat import SeverityGAT  # noqa: E402
from env import Config, Geography, ReliefEnv, RES, PER_PERSON, WAVES  # noqa: E402  (models/marl)
import baselines  # noqa: E402
import mappo  # noqa: E402
import realloc  # noqa: E402

POLICIES = {"federated": "MAPPO (federated)", "central": "MAPPO (central)",
            "fair_rule": "Coordinated fair rule", "optimiser": "Optimiser (LP)"}
EVENTS_DIR = ROOT / "data" / "events"
SCEN_DIR = ROOT / "data" / "scenarios"
TEMPLATE_DIR = ROOT / "data" / "templates"


class Models:
    """Data and trained models, loaded once per server."""

    def __init__(self):
        self.geo = Geography()
        g = self.geo
        self.ids, self.mask, self.eattr = common.graph()
        assert list(self.ids) == g.tids
        self.master = common.master()
        self.gat = [torch.load(p, weights_only=False) for p in sorted(GAT_DIR.glob("gat_seed*.pt"))]
        self.k_default = json.load(open(GAT_DIR / "demand_scale.json"))["people_per_severity_unit"]
        self.presets = json.load(open(EVENTS_DIR / "presets.json"))
        sc = SCEN_DIR / "scenarios.json"
        self.scenarios = json.load(open(sc)) if sc.exists() else {}
        self._actors = {}
        self.taluks = pd.read_csv(DATA / "taluks.csv").set_index("taluk_id").loc[g.tids]
        self.tix = {t: i for i, t in enumerate(g.tids)}
        self.cix = {c: i for i, c in enumerate(g.cent.centre_id)}
        e = pd.read_csv(DATA / "road_edges.csv")
        self.e_type = e.road_type.values
        self.e_taluk = e.taluk_id.values
        nodes = pd.read_csv(DATA / "road_nodes.csv")
        self.n_lon, self.n_lat = nodes.lon.values, nodes.lat.values
        gj = json.load(open(DATA / "road_edges.geojson"))
        self.e_geom = {}
        for f in gj["features"]:
            self.e_geom[int(f["properties"]["edge_id"])] = f["geometry"]["coordinates"]
        mid = np.array([self.e_geom[i][len(self.e_geom[i]) // 2] for i in range(len(e))])
        self.e_mid_lon, self.e_mid_lat = mid[:, 0], mid[:, 1]
        # node pair -> edge ids (for turning a node path back into road links)
        self.pair = {}
        for i, (a, b) in enumerate(zip(g.eu, g.ev)):
            self.pair.setdefault((min(a, b), max(a, b)), []).append(i)
        self.tnames = self.taluks.taluk.str.lower().tolist()
        self.dnames = sorted(set(g.district))

    def actor(self, name, d):
        if name not in self._actors:
            a = mappo.Actor(d)
            a.load_state_dict(torch.load(MARL_DIR / f"actor_{name}.pt", weights_only=False))
            a.eval()
            self._actors[name] = a
        return self._actors[name]

    def scenario_files(self, key):
        """A simulated scenario's full dataset: rainfall, road events and field reports."""
        d = SCEN_DIR / key
        rd = lambda n: pd.read_csv(d / n) if (d / n).exists() else None  # noqa: E731
        return rd("rain.csv"), rd("roads.csv"), rd("reports.csv"), rd("stock.csv"), self.scenarios[key]

    def preset_rain(self, key):
        p = self.presets[key]
        return pd.read_csv(EVENTS_DIR / p["file"]).values.tolist(), p

    def run_gat(self, rain_rows):
        """GAT on any daily taluk rainfall. Returns dates, severity [T,N], daily attention [T,N,N], susceptibility [N]."""
        df = pd.DataFrame(rain_rows, columns=["date", "taluk_id", "rain_mm"])
        df["date"] = df.date.astype(str)
        dates, R = common.rain_matrix(df, self.ids)
        sevs, atts, suscs = [], [], []
        for ck in self.gat:
            static, dyn, pf = common.build_inputs(R, self.master, ck["norm"])
            r = ck["ridge"]
            prior = torch.tensor(np.c_[(pf - r["mu"]) / r["sd"], np.ones(len(self.ids))] @ r["w"], dtype=torch.float32)
            net = SeverityGAT(static.shape[1], dyn.shape[2])
            net.load_state_dict(ck["state_dict"]); net.eval()
            with torch.no_grad():
                sev, _, _, susc, _ = net(static, dyn, self.mask, self.eattr, prior)
                _, ah = net.h1(dyn, self.mask, self.eattr)
            sevs.append(sev.numpy()); atts.append(ah.mean(-1).numpy()); suscs.append(susc.numpy())
        return dates, np.mean(sevs, 0), np.mean(atts, 0), np.mean(suscs, 0)

    def nearest_edge(self, lat, lon, max_km=3.0):
        dx = (self.e_mid_lon - lon) * 111.32 * np.cos(np.radians(lat))
        dy = (self.e_mid_lat - lat) * 110.57
        d = np.hypot(dx, dy)
        i = int(d.argmin())
        return (i, float(d[i])) if d[i] <= max_km else (None, float(d[i]))

    def taluk_at(self, lat, lon):
        d = np.hypot((self.taluks.lon.values - lon) * np.cos(np.radians(lat)), self.taluks.lat.values - lat)
        return self.geo.tids[int(d.argmin())]


class LiveEnv(ReliefEnv):
    """The step (c) simulator plus road closures/openings reported during the event."""

    def __init__(self, geo, severity, cfg):
        super().__init__(geo, severity, cfg)
        self.manual = {}  # edge index -> (from_day, closed?)

    def road_state(self, t):
        blocked, slow = super().road_state(t)
        if self.manual:
            blocked = blocked.copy()
            for e, (d0, closed) in self.manual.items():
                if t >= d0:
                    blocked[e] = closed
        return blocked, slow

    def invalidate(self, from_day):
        for cache in (self._tt_cache, self._cc_cache):
            for k in [k for k in cache if k[1] >= from_day]:
                del cache[k]


def r3(x):
    return [round(float(v), 1) for v in x]


class Live:
    """In-memory state of one event."""

    def __init__(self, M: Models, ev):
        self.M, self.ev = M, ev
        self.lock = threading.RLock()
        self.rain = [list(r) for r in ev.rain]
        self.dates, sev, self.att, self.susc = M.run_gat(self.rain)
        self.gat_people = sev * M.geo.pop[None] * ev.people_per_unit
        self.report_people = np.zeros_like(self.gat_people)
        sdf = pd.DataFrame([(self.dates[t], M.geo.tids[i], sev[t, i], self.gat_people[t, i])
                            for t in range(len(self.dates)) for i in range(M.geo.N)],
                           columns=["date", "taluk_id", "severity", "people_in_need"])
        self.env = LiveEnv(M.geo, sdf, Config(supply_ratio=ev.supply_ratio, seed=ev.seed))
        self.env.reset(ev.seed)
        self.waves = []  # outcome of each applied wave

    # ---------------- state ----------------
    @property
    def day(self):
        return min(self.env.day, self.env.T - 1)

    def clock(self):
        e = self.env
        return dict(step=e.step_i, day=e.day, wave=e.step_i % WAVES, waves_per_day=WAVES, days=e.T,
                    date=self.dates[self.day], finished=e.done(), dates=self.dates)

    def _set_people(self, from_day=0):
        e = self.env
        e.people[from_day:] = self.gat_people[from_day:] + self.report_people[from_day:]
        e.need = e.people[..., None] * PER_PERSON

    # every state change goes through mutate() (live and when rebuilding after a restart)
    def mutate(self, kind, p):
        e = self.env
        if kind == "need":
            i = self.M.tix[p["taluk_id"]]
            d0 = p["from_day"]
            self.report_people[d0:d0 + p["days"], i] += p["people"]
            self._set_people(d0)
        elif kind == "road":
            for edge in p["edges"]:
                e.manual[int(edge)] = (p["from_day"], p["closed"])
            e.invalidate(p["from_day"])
        elif kind == "stock":
            c = self.M.cix[p["centre_id"]]
            e.stock[c] = np.maximum(e.stock[c] + np.array(p["delta"]), 0)
        elif kind == "rain":
            new = {(r[0], r[1]): r[2] for r in p["rows"]}
            self.rain = [[d, t, new.pop((d, t), v)] for d, t, v in self.rain]
            d0 = p["from_day"]
            dates, sev, att, susc = self.M.run_gat(self.rain)
            self.gat_people[d0:] = (sev * self.M.geo.pop[None] * self.ev.people_per_unit)[d0:]
            e.sev[d0:] = sev[d0:]; self.att[d0:] = att[d0:]; self.susc = susc
            self._set_people(d0)
            e.invalidate(d0)
        elif kind == "apply":
            self.apply_arrays(p)
        else:
            raise ValueError(kind)

    # ---------------- planning ----------------
    def _policy(self, env, obs):
        p = self.ev.policy
        if p in ("federated", "central"):
            actor = self.M.actor(p, obs[0].shape[1])
            with torch.no_grad():
                a = actor.dist(torch.tensor(obs[0])).mean.numpy()
            base, feats = mappo.base_action(env, obs)
            return mappo.to_env_action(a, obs[2], env.g.cand_mask, base, feats)
        if p == "fair_rule":
            return baselines.coordinated_fair(env, obs)
        if p == "optimiser":
            return baselines.optimiser(env, obs)
        raise ValueError(p)

    @staticmethod
    def _run(env, arrays):
        """Apply one wave to env: daily fairness transfers (if any) then dispatch."""
        if arrays.get("frac") is not None:
            env.transfer(np.array(arrays["frac"]))
        env.step(np.array(arrays["release"]), np.array(arrays["split"]))

    def apply_arrays(self, arrays):
        before = self.env.log["consumed"][self.day].copy()
        f0, s0, t0 = self.env.log["failed"], len(self.env.log["shipments"]), len(self.env.log["transfers"])
        d, w = self.env.day, self.env.step_i % WAVES
        wn = self.env.need[d] / WAVES
        self._run(self.env, arrays)
        got = self.env.log["consumed"][d] - before
        out = dict(day=d, wave=w, date=self.dates[d],
                   need_met_pct=round(100 * float((got.sum(0) / np.maximum(wn.sum(0), 1e-9)).mean()), 1),
                   failed=int(self.env.log["failed"] - f0), shipments=len(self.env.log["shipments"]) - s0,
                   transfers=len(self.env.log["transfers"]) - t0)
        self.waves.append(out)
        return out

    def propose(self):
        """Dry-run the next wave on a copy of the simulator; returns (summary, detail, arrays)."""
        env = self.env
        if env.done():
            return None
        g = env.g
        sim = copy.deepcopy(env, memo={id(g): g})
        before = env.stock.copy()
        frac = None
        n_tr, n_sh, f0 = len(sim.log["transfers"]), len(sim.log["shipments"]), sim.log["failed"]
        if sim.step_i % WAVES == 0:
            frac = realloc.fairness_transfers(sim)
            sim.transfer(frac)
        after_tr = sim.stock.copy()
        obs = sim.obs()
        rel, spl = self._policy(sim, obs)
        d = sim.day
        wn = sim.need[d] / WAVES
        c0 = sim.log["consumed"][d].copy()
        sim.step(rel, spl)
        got = sim.log["consumed"][d] - c0
        ships = sim.log["shipments"][n_sh:]
        trs = sim.log["transfers"][n_tr:]
        shipped = np.zeros_like(before)
        for (_, c, _, *amt, _) in ships:
            shipped[self.M.cix[c]] += amt[:3]
        t_in = np.zeros_like(before)
        for (_, a, b, *amt, _) in trs:
            t_in[self.M.cix[b]] += amt[:3]
        t_out = before - after_tr
        after = before - t_out - shipped
        cent = g.cent
        tal = self.M.taluks
        inventory = [dict(centre_id=cent.centre_id[c], name=cent.name[c], district=cent.district[c],
                          before=r3(before[c]), transfer_out=r3(t_out[c]), transfer_in=r3(t_in[c]),
                          shipped=r3(shipped[c]), after=r3(after[c])) for c in range(g.C)]
        shipments = [dict(centre_id=c, taluk_id=t, taluk=tal.taluk[t], district=tal.district[t],
                          food=round(float(a), 1), water=round(float(b), 1), med=round(float(m), 1),
                          minutes=round(float(mi), 0) if np.isfinite(mi) else None)
                     for (_, c, t, a, b, m, mi) in ships]
        transfers = [dict(from_centre=a, to_centre=b, food=round(float(x), 1), water=round(float(y), 1),
                          med=round(float(z), 1), minutes=round(float(mi), 0)) for (_, a, b, x, y, z, mi) in trs]
        per_taluk = got[:, 0] / np.maximum(wn[:, 0], 1e-9)
        detail = dict(inventory=inventory, shipments=shipments, transfers=transfers,
                      taluk_need_met=[dict(taluk_id=g.tids[i], pct=round(100 * float(min(per_taluk[i], 1)), 1))
                                      for i in range(g.N) if wn[i, 0] > 1e-6])
        summary = dict(shipments=len(ships), centres=len({s["centre_id"] for s in shipments}),
                       transfers=len(trs), food=round(float(shipped[:, 0].sum()), 0),
                       water=round(float(shipped[:, 1].sum()), 0), med=round(float(shipped[:, 2].sum()), 1),
                       projected_need_met_pct=round(100 * float((got.sum(0) / np.maximum(wn.sum(0), 1e-9)).mean()), 1),
                       projected_failed=int(sim.log["failed"] - f0),
                       stock_before=r3(before.sum(0)), stock_after=r3(after.sum(0)))
        arrays = dict(frac=None if frac is None else frac.tolist(), release=np.asarray(rel).tolist(),
                      split=np.asarray(spl).tolist())
        return summary, detail, arrays

    # ---------------- reading ----------------
    def inventory(self):
        e, g = self.env, self.env.g
        wn = e.need[self.day]
        home_need = np.array([wn[g.home.values == cid].sum(0) for cid in g.cent.centre_id])
        cover = e.stock / np.maximum(home_need, 1e-9)
        cent = g.cent
        return [dict(centre_id=cent.centre_id[c], name=cent.name[c], district=cent.district[c],
                     taluk_id=cent.taluk_id[c], lat=float(cent.lat[c]), lon=float(cent.lon[c]),
                     capacity_people=int(cent.capacity_people[c]), stock=dict(zip(RES, r3(e.stock[c]))),
                     days_cover=dict(zip(RES, [round(float(min(x, 99)), 1) for x in cover[c]])))
                for c in range(g.C)]

    def gat_day(self, day):
        e, g, M = self.env, self.env.g, self.M
        t = min(max(day, 0), e.T - 1)
        sev = e.sev[t]
        rank = (-sev).argsort().argsort() + 1
        taluks = [dict(taluk_id=g.tids[i], taluk=M.taluks.taluk.iloc[i], district=g.district[i],
                       lat=float(M.taluks.lat.iloc[i]), lon=float(M.taluks.lon.iloc[i]),
                       severity=round(float(sev[i]), 4), rank=int(rank[i]),
                       susceptibility=round(float(self.susc[i]), 3),
                       people_in_need=int(e.people[t, i]), from_reports=int(self.report_people[t, i]),
                       rain_mm=None) for i in range(g.N)]
        rain = {(d, tid): v for d, tid, v in self.rain}
        for x in taluks:
            x["rain_mm"] = rain.get((self.dates[t], x["taluk_id"]))
        A, mk = self.att[t], self.M.mask.numpy()
        # every link of the GAT graph, with that day's attention weight
        edges = [dict(source=g.tids[j], target=g.tids[i], attention=round(float(A[i, j]), 4))
                 for i in range(g.N) for j in range(g.N) if i != j and mk[i, j]]
        timeline = []
        for tt in range(e.T):
            s = pd.Series(e.people[tt]).groupby(g.district).sum()
            timeline.append(dict(date=self.dates[tt], total=int(s.sum()), **{k: int(v) for k, v in s.items()}))
        return dict(day=t, date=self.dates[t], taluks=taluks, attention=edges, timeline=timeline)

    METHODS = [
        ("Share by need", "share", None), ("Home centre only", "home", None), ("Optimiser (LP)", "lp", None),
        ("Coordinated share", "coord", None), ("Coordinated share + fairness reallocation", "coord", "ft"),
        ("Coordinated + hand-tuned fairness tilt + reallocation", "fair", "ft"),
        ("MAPPO (centralised) + fairness reallocation", "central", None),
        ("MAPPO + federated (FedAvg) + fairness reallocation", "federated", None)]

    def compare_methods(self, progress=None):
        """Run every allocation method over this whole event (its rain, GAT severity, reports and road
        changes) from day 1, on the event's own road-block draw. Same measures as the offline evaluation."""
        with self.lock:
            base = copy.deepcopy(self.env, memo={id(self.env.g): self.env.g})
        fns = dict(share=baselines.share_by_need, home=baselines.home_only, lp=baselines.optimiser,
                   coord=baselines.coordinated, fair=baselines.coordinated_fair)
        out = {}
        for k, (name, key, tr) in enumerate(self.METHODS):
            env = copy.deepcopy(base, memo={id(base.g): base.g})
            if key in fns:
                m = baselines.run(env, fns[key], self.ev.seed, realloc.fairness_transfers if tr else None)
            else:
                obs = env.reset(self.ev.seed)
                m = mappo.evaluate(env, self.M.actor(key, obs[0].shape[1]), self.ev.seed)
            out[name] = {a: round(float(b), 3) for a, b in m.items() if isinstance(b, (int, float, np.floating, np.integer))}
            if progress:
                progress(k + 1, len(self.METHODS))
        return out

    def metrics(self):
        e, g = self.env, self.env.g
        d, w = e.day, e.step_i % WAVES
        need = e.need[:d].sum(0)
        if d < e.T:
            need = need + e.need[d] * (w / WAVES)
        got = e.log["consumed"].sum(0)
        live = need[:, 0] > 1
        ratio = (got / np.maximum(need, 1e-9)).mean(1)
        out = dict(waves_done=e.step_i,
                   need_met_pct=round(100 * float((got.sum(0) / np.maximum(need.sum(0), 1e-9)).mean()), 1) if live.any() else None,
                   worst_taluk_pct=round(100 * float(ratio[live].min()), 1) if live.any() else None,
                   gini_taluk=round(e.gini(np.clip(ratio[live], 0, 1)), 3) if live.any() else None,
                   failed_deliveries=int(e.log["failed"]), shipments=int(e.log["sent"]),
                   transfers=len(e.log["transfers"]),
                   stock_now=dict(zip(RES, r3(e.stock.sum(0)))))
        dn = pd.Series(need[:, 0]).groupby(g.district).sum()
        dg = pd.Series(got[:, 0]).groupby(g.district).sum()
        out["districts"] = [dict(district=k, need_met_pct=round(100 * float(dg[k] / dn[k]), 1) if dn[k] > 1 else None,
                                 people_in_need_today=int(e.people[min(d, e.T - 1)][g.district == k].sum()))
                            for k in self.M.dnames]
        vals = [x["need_met_pct"] for x in out["districts"] if x["need_met_pct"] is not None]
        out["worst_district_pct"] = min(vals) if vals else None
        daily = []
        for t in range(min(d + 1, e.T)):
            frac = 1.0 if t < d else w / WAVES
            if frac == 0:
                break
            nd = e.need[t] * frac; gt = e.log["consumed"][t]
            lv = nd[:, 0] > 1
            r = (gt / np.maximum(nd, 1e-9)).mean(1)
            daily.append(dict(date=self.dates[t], need_met_pct=round(100 * float((gt.sum(0) / np.maximum(nd.sum(0), 1e-9)).mean()), 1),
                              gini_taluk=round(e.gini(np.clip(r[lv], 0, 1)), 3), people_in_need=int(e.people[t].sum())))
        out["daily"] = daily
        out["waves"] = self.waves
        return out

    # ---------------- roads ----------------
    def blocked_roads(self, day):
        e, M = self.env, self.M
        t = min(max(day, 0), e.T - 1)
        sim_b, reason, _ = e.sim_blocked(t)
        blocked, _ = e.road_state(t)
        feats = []
        for i in np.nonzero(blocked | (sim_b & ~blocked))[0]:
            man = e.manual.get(int(i))
            if man and t >= man[0]:
                why = "reported closed" if man[1] else "reopened"
            else:
                why = "flood" if reason[i] == 1 else "landslide"
            feats.append(dict(type="Feature", geometry=dict(type="LineString", coordinates=M.e_geom[int(i)]),
                              properties=dict(edge_id=int(i), reason=why, road_type=M.e_type[i],
                                              taluk_id=M.e_taluk[i], blocked=bool(blocked[i]))))
        return dict(type="FeatureCollection", features=feats, date=self.dates[t],
                    blocked=int(blocked.sum()), total_links=int(len(blocked)))

    def taluk_roads(self, taluk_id, day):
        """Every main-road link in one taluk with its state today (open, flooded, landslide, closed by a report)."""
        e, M = self.env, self.M
        t = min(max(day, 0), e.T - 1)
        sim_b, reason, slow = e.sim_blocked(t)
        blocked, _ = e.road_state(t)
        feats = []
        for i in np.nonzero(M.e_taluk == taluk_id)[0]:
            man = e.manual.get(int(i))
            if man and t >= man[0]:
                why = "reported closed" if man[1] else ("reopened" if sim_b[i] else "open")
            elif blocked[i]:
                why = "flood" if reason[i] == 1 else "landslide"
            else:
                why = "open"
            feats.append(dict(type="Feature", geometry=dict(type="LineString", coordinates=M.e_geom[int(i)]),
                              properties=dict(edge_id=int(i), state=why, road_type=M.e_type[i], blocked=bool(blocked[i]),
                                              manual=bool(man and t >= man[0]), slow=round(float(slow[i]), 2))))
        return dict(type="FeatureCollection", features=feats, date=self.dates[t], taluk_id=taluk_id,
                    blocked=int(sum(f["properties"]["blocked"] for f in feats)), total_links=len(feats))

    def _graph(self, blocked, slow):
        g = self.env.g
        w = g.emin * slow
        keep = ~blocked
        u, v, ww = np.r_[g.eu[keep], g.ev[keep]], np.r_[g.ev[keep], g.eu[keep]], np.r_[w[keep], w[keep]]
        o = np.lexsort((ww, v, u))
        u, v, ww = u[o], v[o], ww[o]
        first = np.r_[True, (u[1:] != u[:-1]) | (v[1:] != v[:-1])]  # keep the quickest of parallel links
        return csr_matrix((ww[first], (u[first], v[first])), shape=(g.nn, g.nn)), w

    def _path(self, src, dst, blocked, slow):
        G, w = self._graph(blocked, slow)
        dist, pred = dijkstra(G, indices=src, return_predecessors=True, directed=False)
        if not np.isfinite(dist[dst]):
            return None, None
        nodes = [dst]
        while nodes[-1] != src:
            nodes.append(pred[nodes[-1]])
        nodes = nodes[::-1]
        edges = []
        for a, b in zip(nodes[:-1], nodes[1:]):
            cands = [i for i in self.M.pair[(min(a, b), max(a, b))] if not blocked[i]]
            edges.append(min(cands, key=lambda i: w[i]))
        return float(dist[dst]), edges

    def ship_routes(self, shipments, day=None):
        """Road links used by each centre -> taluk delivery on the given day's roads (one Dijkstra per centre).
        Returns ({"C|T": [edge ids]}, [blocked edge ids])."""
        e, g, M = self.env, self.env.g, self.M
        t = self.day if day is None else min(max(day, 0), e.T - 1)
        blocked, slow = e.road_state(t)
        G, w = self._graph(blocked, slow)
        out, by_c = {}, {}
        for x in shipments:
            by_c.setdefault(x["centre_id"], set()).add(x["taluk_id"])
        for cid, tids in by_c.items():
            src = g.c_node[M.cix[cid]]
            dist, pred = dijkstra(G, indices=src, return_predecessors=True, directed=False)
            for tid in tids:
                dst = g.t_node[M.tix[tid]]
                if not np.isfinite(dist[dst]):
                    continue
                nodes = [dst]
                while nodes[-1] != src:
                    nodes.append(pred[nodes[-1]])
                nodes = nodes[::-1]
                edges = []
                for a, b in zip(nodes[:-1], nodes[1:]):
                    cands = [i for i in M.pair[(min(a, b), max(a, b))] if not blocked[i]]
                    edges.append(int(min(cands, key=lambda i: w[i])))
                out[f"{cid}|{tid}"] = edges
        return out, [int(i) for i in np.flatnonzero(blocked)]

    def route(self, centre_id, taluk_id, day=None):
        e, g, M = self.env, self.env.g, self.M
        t = self.day if day is None else min(max(day, 0), e.T - 1)
        c, i = M.cix[centre_id], M.tix[taluk_id]
        src, dst = g.c_node[c], g.t_node[i]
        blocked, slow = e.road_state(t)
        nb = np.zeros_like(blocked)
        m_now, e_now = self._path(src, dst, blocked, slow)
        m_norm, e_norm = self._path(src, dst, nb, np.ones_like(slow))
        hit = [x for x in (e_norm or []) if blocked[x]]
        geo = lambda es: dict(type="MultiLineString", coordinates=[M.e_geom[x] for x in es]) if es else None
        return dict(centre_id=centre_id, taluk_id=taluk_id, date=self.dates[t], reachable=m_now is not None,
                    minutes_now=round(m_now, 0) if m_now is not None else None,
                    minutes_normal=round(m_norm, 0) if m_norm is not None else None,
                    rerouted=bool(e_now is not None and set(e_now) != set(e_norm or [])),
                    blocked_on_normal_route=len(hit), route_now=geo(e_now), route_normal=geo(e_norm),
                    blocked_links=geo(hit))


# ---------------- field reports ----------------
ROAD_WORDS = ("road blocked", "road closed", "blocked", "landslide", "washed away", "bridge collapsed", "cut off", "submerged road")
CLEAR_WORDS = ("cleared", "reopened", "road open", "now open", "passable")
STOCK_WORDS = ("warehouse", "godown", "stock lost", "stock damaged", "supplies lost", "received supplies")
FAMILY = 4


def parse_text(M, text):
    """Very small rule-based reader for free-text reports."""
    t = text.lower()
    kind = "road_clear" if any(w in t for w in CLEAR_WORDS) else "road_block" if any(w in t for w in ROAD_WORDS) else \
        "stock" if any(w in t for w in STOCK_WORDS) else "need"
    taluk = next((M.geo.tids[i] for i, n in enumerate(M.tnames) if re.search(rf"\b{re.escape(n)}\b", t)), None)
    district = next((d for d in M.dnames if d.lower() in t), None)
    people = None
    m = re.search(r"(\d[\d,]*)\s*(families|family|households)", t)
    if m:
        people = int(m.group(1).replace(",", "")) * FAMILY
    else:
        m = re.search(r"(\d[\d,]*)\s*(people|persons|residents|villagers|stranded|members|children|elderly)?", t)
        if m and (m.group(2) or kind == "need"):
            people = int(m.group(1).replace(",", ""))
    res = [r for r, ws in (("food", ("food", "rice", "ration", "meal")), ("water", ("water", "drinking")),
                           ("med", ("medic", "doctor", "insulin", "first aid", "injur"))) if any(w in t for w in ws)]
    return dict(kind=kind, taluk_id=taluk, district=district, people=people, resources=res)
