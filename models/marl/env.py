"""Relief-allocation simulator for any Kerala flood (step c).

One episode = a flood window, split into WAVES dispatch rounds per day.
Inputs are generic: a per-taluk daily severity / people-in-need table (from the
GAT's predict.py, for any dates) plus the fixed geography from step (a).

Resources (KSDMA minimum relief standards):
  food   1 ration (2,400 kcal) per person per day
  water  20 litres per person per day
  med    1 medical kit per 50 people per day
Centres: the 52 relief centres. Stock is simulated: an opening stock plus a
daily state resupply that follows the statewide need curve (one-day lag,
+-20% noise), sized so that over the event supply covers SUPPLY_RATIO of total
need (relief is scarce, which is when allocation matters).
Roads: each day, main-road links are blocked at random: flood-zone links with a
chance rising with that taluk's severity and the link's 100-yr flood depth,
and links in landslide-prone taluks with a chance rising with severity and
landslide share. Travel times are recomputed on the remaining graph
(scipy Dijkstra). Unreachable shipments fail and stay at the centre.
Each wave, every centre decides how much of each resource to release and how
to split it over its candidate taluks (up to K nearest by road, incl. all of
its district). Delivered goods fill a taluk buffer; each wave the taluk uses
up to 1/WAVES of its daily need from that buffer.
"""
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

ROOT = Path(__file__).resolve().parents[2]
P = ROOT / "data" / "processed"
RES = ["food", "water", "med"]
PER_PERSON = np.array([1.0, 20.0, 1 / 50])  # per person per day
WAVES = 4
K = 8  # candidate taluks per centre
NPART = 6  # transfer partner centres per centre


@dataclass
class Config:
    supply_ratio: float = 0.7      # event supply / event need
    opening_days: float = 2.0      # opening stock = this many days of the area's expected need
    block_scale: float = 0.6       # road-block intensity
    wave_minutes: float = 360.0    # 6-hour waves
    seed: int = 0


class Geography:
    """Fixed data, loaded once and shared across episodes."""
    def __init__(self):
        self.taluks = pd.read_csv(P / "taluk_master.csv")
        self.tids = self.taluks.taluk_id.tolist()
        self.N = len(self.tids)
        self.cent = pd.read_csv(P / "relief_centres.csv")
        self.C = len(self.cent)
        self.home = pd.read_csv(P / "taluk_home_centre.csv").set_index("taluk_id").loc[self.tids].home_centre
        e = pd.read_csv(P / "road_edges.csv")
        nodes = pd.read_csv(P / "road_nodes.csv")
        self.node_ix = {n: i for i, n in enumerate(nodes.node_id)}
        self.nn = len(nodes)
        self.eu = e.u.map(self.node_ix).values; self.ev = e.v.map(self.node_ix).values
        self.emin = e.minutes.values
        self.e_taluk = e.taluk_id.map({t: i for i, t in enumerate(self.tids)}).fillna(-1).astype(int).values
        self.e_flood = e.flood100_m.values
        ls = (self.taluks.ls_high_pct + 0.5 * self.taluks.ls_mod_pct).values / 100
        self.e_ls = np.where(self.e_taluk >= 0, ls[self.e_taluk.clip(0)], 0)
        tn = pd.read_csv(P / "taluk_road_node.csv").set_index("taluk_id").loc[self.tids].node_id
        self.t_node = tn.map(self.node_ix).values
        self.c_node = self.cent.road_node.map(self.node_ix).values
        self.base_tt = self.travel(np.zeros(len(e), bool))
        self.base_cc = self.last_cc
        # transfer partners: the P nearest other centres by road
        self.partners = np.argsort(self.base_cc, 1)[:, 1:NPART + 1]
        # candidates: own-district taluks first, then nearest others, up to K
        dist_of = self.taluks.district.values
        self.cand = np.zeros((self.C, K), int); self.cand_mask = np.zeros((self.C, K), bool)
        for c in range(self.C):
            own = [i for i in np.argsort(self.base_tt[c]) if dist_of[i] == self.cent.district[c]]
            other = [i for i in np.argsort(self.base_tt[c]) if dist_of[i] != self.cent.district[c]]
            lst = (own + other)[:K]
            self.cand[c, :len(lst)] = lst; self.cand_mask[c, :len(lst)] = True
        self.pop = self.taluks.population.values.astype(float)
        self.vuln = ((self.taluks.elderly60_pct + self.taluks.children06_pct) / 100).values
        self.district = self.taluks.district.values
        self.c_district = self.cent.district.values

    def travel(self, blocked, slow=None):
        w = self.emin * (1 if slow is None else slow)
        keep = ~blocked
        g = csr_matrix((np.r_[w[keep], w[keep]], (np.r_[self.eu[keep], self.ev[keep]], np.r_[self.ev[keep], self.eu[keep]])),
                       shape=(self.nn, self.nn))
        d = dijkstra(g, indices=self.c_node, directed=False)
        self.last_cc = d[:, self.c_node]  # [C, C] centre-to-centre minutes
        return d[:, self.t_node]  # [C, N] minutes, inf = unreachable


class ReliefEnv:
    def __init__(self, geo: Geography, severity: pd.DataFrame, cfg: Config = Config()):
        """severity: columns date, taluk_id, severity, people_in_need (from GAT)."""
        self.g, self.cfg = geo, cfg
        sv = severity.pivot(index="date", columns="taluk_id", values="severity")[geo.tids].sort_index()
        pn = severity.pivot(index="date", columns="taluk_id", values="people_in_need")[geo.tids].sort_index()
        self.dates = list(sv.index); self.T = len(self.dates)
        self.sev = sv.values; self.people = pn.values.astype(float)
        self.need = self.people[..., None] * PER_PERSON  # [T,N,R] per day
        self.rng = np.random.default_rng(cfg.seed)
        self.record = True  # set False during training for speed
        self._tt_cache = {}
        self._cc_cache = {}

    # ---------- roads ----------
    def sim_blocked(self, t):
        """Simulated road blocks for day t: (blocked [E] bool, reason [E] 0 open / 1 flood / 2 landslide, slow [E])."""
        g = self.g
        rng = np.random.default_rng(hash((self.cfg.seed, t)) % 2**32)
        s = np.where(g.e_taluk >= 0, self.sev[t][g.e_taluk.clip(0)], 0)
        p_flood = np.clip(self.cfg.block_scale * s ** 2 * np.minimum(g.e_flood / 2, 1), 0, 0.95)
        p_slide = np.clip(self.cfg.block_scale * 0.15 * s ** 2 * g.e_ls, 0, 0.5)
        blocked = rng.random(len(s)) < 1 - (1 - p_flood) * (1 - p_slide)
        reason = np.where(blocked, np.where(p_flood >= p_slide, 1, 2), 0)
        slow = 1 + 1.5 * s ** 2  # heavy rain slows everything
        return blocked, reason, slow

    def road_state(self, t):
        """Blocked links and slow-down factors used for routing on day t (overridden by the live backend)."""
        blocked, _, slow = self.sim_blocked(t)
        return blocked, slow

    def day_travel(self, t):
        key = (self.cfg.seed, t)
        if key not in self._tt_cache:
            blocked, slow = self.road_state(t)
            self._tt_cache[key] = (self.g.travel(blocked, slow), blocked)
            self._cc_cache[key] = self.g.last_cc
        return self._tt_cache[key]

    def day_cc(self, t):
        self.day_travel(t)
        return self._cc_cache[(self.cfg.seed, t)]

    # ---------- episode ----------
    def reset(self, seed=None):
        if seed is not None:
            self.cfg.seed = seed
        g, c = self.g, self.cfg
        total_need = self.need.sum((0, 1))                                    # [R]
        home_ix = g.home.map({cid: i for i, cid in enumerate(g.cent.centre_id)}).values
        share = np.bincount(home_ix, weights=g.pop * (0.2 + g.taluks.flood100_pct.values / 100 + g.e_ls.mean()),
                            minlength=g.C)
        share = share / share.sum()
        rng = np.random.default_rng(c.seed)
        noise = rng.uniform(0.8, 1.2, (g.C, 1))
        budget = c.supply_ratio * total_need
        daily_mean = budget / self.T
        self.opening = share[:, None] * daily_mean[None] * c.opening_days * noise   # [C,R]
        remaining = np.maximum(budget - self.opening.sum(0), 0)
        # the state sends more when need is high: daily resupply follows the
        # statewide need curve with a one-day lag and +-20% noise
        curve = self.need[:, :, 0].sum(1)
        curve = np.r_[curve[:1], curve[:-1]] * rng.uniform(0.8, 1.2, self.T)
        wday = curve / curve.sum()
        self.resupply = share[None, :, None] * wday[:, None, None] * remaining[None, None]  # [T,C,R]
        self.stock = self.opening.copy()
        self.buffer = np.zeros((g.N, len(RES)))
        self.in_transit = []  # (arrive_step, taluk, R vector, centre)
        self.c_transit = []  # (arrive_step, centre, R vector)
        self.step_i = 0
        self.log = dict(consumed=np.zeros((self.T, g.N, len(RES))), shipments=[], transfers=[], failed=0, sent=0, stock=[])
        return self.obs()

    @property
    def day(self):
        return self.step_i // WAVES

    def done(self):
        return self.step_i >= self.T * WAVES

    def wave_need(self):
        return self.need[self.day] / WAVES  # [N,R]

    def obs(self):
        """Per-centre observation [C, D] and global state [S]."""
        g = self.g; t = min(self.day, self.T - 1)
        tt, _ = self.day_travel(t)
        wn = self.need[t] / WAVES + 1e-9                                       # [N,R]
        gap = np.clip(wn - self.buffer, 0, None) / wn                           # unmet share [N,R]
        cov = self.buffer / wn                                                  # buffer cover (waves)
        own_need = np.array([wn[g.home.values == cid].sum(0) for cid in g.cent.centre_id]) + 1e-9
        f = [np.log1p(self.stock / own_need), np.full((g.C, 1), (self.step_i % WAVES) / WAVES),
             np.full((g.C, 1), t / max(self.T - 1, 1))]
        cand = g.cand
        tcand = np.take_along_axis(tt, cand, 1)
        reach = np.isfinite(tcand) & (tcand <= 3 * self.cfg.wave_minutes)
        nserv = np.zeros(g.N); np.add.at(nserv, cand[reach & g.cand_mask], 1)
        gap_abs = np.clip(wn - self.buffer, 0, None)[:, 0]
        met_cum = (self.log["consumed"][:t + 1].sum(0)[:, 0] + 1e-9) / (self.need[:t + 1].sum(0)[:, 0] + 1e-9)
        per = np.stack([gap[cand][..., 0], gap[cand][..., 1], gap[cand][..., 2], met_cum[cand],
                        np.log1p(gap_abs[cand] / (self.stock[:, :1] + 1)), nserv[cand] / 4,
                        np.log1p(np.clip(cov[cand].mean(-1), 0, 20)), self.sev[t][cand],
                        np.where(reach, np.log1p(np.nan_to_num(tcand, posinf=0)) / 6, -1), reach.astype(float),
                        g.vuln[cand] * 3, np.log1p(wn[cand][..., 0]) / 10], -1) * g.cand_mask[..., None]
        o = np.concatenate(f + [per.reshape(g.C, -1)], 1).astype(np.float32)
        s = np.concatenate([gap.ravel(), self.sev[t], np.log1p(self.stock / own_need).ravel(),
                            [(self.step_i % WAVES) / WAVES, t / max(self.T - 1, 1)]]).astype(np.float32)
        return o, s, reach

    def transfer(self, frac):
        """Centre-to-centre reallocation, once a day before the first wave.
        frac [C, NPART, R]: share of each resource's stock sent to each partner centre.
        Goods arrive after the road travel time; if the partner is cut off they stay."""
        g = self.g; t = self.day
        cc = self.day_cc(t)
        frac = np.clip(frac, 0, 1)
        tot = frac.sum(1, keepdims=True)
        frac = np.where(tot > 0.9, frac * 0.9 / np.maximum(tot, 1e-9), frac)  # keep >= 10%
        moved = 0.0
        for c in range(g.C):
            for j, q in enumerate(g.partners[c]):
                amt = self.stock[c] * frac[c, j]
                if amt.sum() <= 0 or not np.isfinite(cc[c, q]):
                    continue
                self.stock[c] -= amt
                self.c_transit.append((self.step_i + int(cc[c, q] // self.cfg.wave_minutes), q, amt))
                moved += amt[0]
                if self.record:
                    self.log["transfers"].append((self.step_i, g.cent.centre_id[c], g.cent.centre_id[q], *amt, float(cc[c, q])))
        return moved

    def step(self, release, split):
        """release [C,R] fraction of stock to send; split [C,K] weights over candidates (rows sum to 1)."""
        g = self.g; t = self.day
        self.log["stock"].append(self.stock.copy())  # inventory before this wave
        tt, _ = self.day_travel(t)
        send = self.stock * np.clip(release, 0, 1)
        tcand = np.take_along_axis(tt, g.cand, 1)
        reach = np.isfinite(tcand) & g.cand_mask
        w = np.where(reach, split, 0)
        w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
        nsent = 0
        for c in range(g.C):
            if send[c].sum() <= 0 or w[c].sum() <= 0:
                continue
            for k in np.nonzero(w[c] > 1e-3)[0]:
                amt = send[c] * w[c, k]
                arrive = self.step_i + int(tcand[c, k] // self.cfg.wave_minutes)
                self.in_transit.append((arrive, g.cand[c, k], amt, c))
                self.stock[c] -= amt
                nsent += 1
                if self.record:
                    self.log["shipments"].append((self.step_i, g.cent.centre_id[c], g.tids[g.cand[c, k]], *amt, float(tcand[c, k])))
        # shipments to unreachable taluks are not sent at all (counted as failed attempts)
        self.log["failed"] += int(((split > 1e-3) & ~reach & g.cand_mask).sum())
        self.log["sent"] += nsent
        # arrivals: re-check reachability on the arrival day (a road may close en route)
        keep = []
        for (a, i, amt, c) in self.in_transit:
            if a <= self.step_i:
                if np.isfinite(tt[c, i]):
                    self.buffer[i] += amt
                else:
                    self.stock[c] += amt; self.log["failed"] += 1
            else:
                keep.append((a, i, amt, c))
        self.in_transit = keep
        keep = []
        for (a, q, amt) in self.c_transit:
            if a <= self.step_i:
                self.stock[q] += amt
            else:
                keep.append((a, q, amt))
        self.c_transit = keep
        # consumption
        wn = self.wave_need()
        used = np.minimum(self.buffer, wn)
        self.buffer -= used
        self.log["consumed"][t] += used
        fr = (used / np.maximum(wn, 1e-12)).mean(1)
        mask = wn[:, 0] > 1e-6
        # reward: need met this wave minus the Gini of each taluk's share of need
        # met SO FAR (cumulative), so lasting unfairness is penalised every wave
        cum = self.log["consumed"][:t + 1].sum(0)[:, 0] / np.maximum(self.need[:t].sum(0)[:, 0] + wn[:, 0] * (self.step_i % WAVES + 1), 1e-9)
        glob = float(np.average(fr[mask], weights=wn[mask, 0]) - self.gini(np.clip(cum[mask], 0, 1)))
        # per-centre credit: the same score over the centre's own candidate taluks
        local = np.zeros(g.C)
        for c in range(g.C):
            ix = g.cand[c][g.cand_mask[c] & mask[g.cand[c]]]
            if len(ix):
                local[c] = np.average(fr[ix], weights=wn[ix, 0]) - self.gini(np.clip(cum[ix], 0, 1))
        reward = 0.5 * glob + 0.5 * local  # [C]
        self.step_i += 1
        if self.step_i % WAVES == 0 and not self.done():
            self.stock += self.resupply[self.day]                              # daily state resupply
        return reward, self.done()

    @staticmethod
    def gini(x):
        x = np.sort(np.asarray(x, float)); n = len(x)
        if n == 0 or x.sum() == 0:
            return 0.0
        return float((2 * np.arange(1, n + 1) - n - 1) @ x / (n * x.sum()))

    def reward(self, fr, w, lam=1.0):
        return float(np.average(fr, weights=w) - lam * self.gini(fr))

    def metrics(self):
        need = self.need.sum(0); got = self.log["consumed"].sum(0)               # [N,R]
        ratio = (got / np.maximum(need, 1e-12)).mean(1)
        live = need[:, 0] > 1
        dist = pd.Series(got[:, 0]).groupby(self.g.district).sum() / pd.Series(need[:, 0]).groupby(self.g.district).sum()
        return dict(need_met_pct=round(100 * got.sum(0).__truediv__(need.sum(0)).mean(), 1),
                    worst_taluk_pct=round(100 * ratio[live].min(), 1),
                    worst_district_pct=round(100 * dist.min(), 1),
                    gini_taluk=round(self.gini(ratio[live]), 3),
                    failed_deliveries=self.log["failed"], shipments=self.log["sent"],
                    stock_left_pct=round(100 * (self.stock.sum(0) / (self.opening.sum(0) + self.resupply[1:].sum((0, 1)))).mean(), 1))
