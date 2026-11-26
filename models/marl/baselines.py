"""Non-learning allocation baselines, run in the same simulator as MAPPO.

coordinated     like share_by_need, but each taluk's unmet need is divided
                among the centres that can reach it (by their stock), and a
                centre sends only its share -- no double delivery
share_by_need   every centre releases half its stock each wave and splits it
                over reachable candidates in proportion to their unmet need
home_only       each centre serves only the taluks it is the home centre for
optimiser       each wave, a linear program (HiGHS) ships stock to maximise
                severity-weighted need covered for the rest of the day, minus a
                small travel-time cost (the classic operations-research answer)
"""
import numpy as np
from scipy.optimize import linprog
from env import WAVES, K


def share_by_need(env, obs):
    o, s, reach = obs
    g = env.g; t = env.day
    gap = np.clip(env.need[t] / WAVES - env.buffer, 0, None)[:, 0]
    w = gap[g.cand] * reach * g.cand_mask
    w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
    return np.full((g.C, 3), 0.5), w


def coordinated(env, obs):
    """Each taluk's unmet need this wave is split among the centres that can reach
    it, in proportion to their stock; a centre never sends more than its share,
    so centres don't all pile onto the same taluk."""
    o, s, reach = obs
    g = env.g; t = min(env.day, env.T - 1)
    gap = np.clip(env.need[t] / WAVES - env.buffer, 0, None)            # [N,R]
    ok = reach & g.cand_mask
    rel = np.zeros((g.C, 3)); claim = np.zeros((g.C, K))
    for r in range(3):
        pool = np.zeros(g.N)
        np.add.at(pool, g.cand[ok], np.repeat(env.stock[:, r], ok.sum(1)))
        share = np.where(ok, env.stock[:, r:r + 1] / np.maximum(pool[g.cand], 1e-9), 0)
        cl = share * gap[g.cand, r] * ok
        tot = cl.sum(1)
        rel[:, r] = np.clip(tot / np.maximum(env.stock[:, r], 1e-9), 0, 1)
        if r == 0:
            claim = cl
    return rel, claim / np.maximum(claim.sum(1, keepdims=True), 1e-9)


def coordinated_fair(env, obs, beta=6.0):
    """Coordinated rule tilted towards taluks with the lowest share of need met so
    far (hand-tuned fairness tilt, beta=6)."""
    rel, spl = coordinated(env, obs)
    g = env.g; t = min(env.day, env.T - 1)
    met = (env.log["consumed"][:t + 1].sum(0)[:, 0] + 1e-9) / (env.need[:t + 1].sum(0)[:, 0] + 1e-9)
    w = spl * np.exp(beta * (1 - np.clip(met, 0, 1))[g.cand])
    return rel, w / np.maximum(w.sum(1, keepdims=True), 1e-9)


def home_only(env, obs):
    o, s, reach = obs
    g = env.g; t = env.day
    gap = np.clip(env.need[t] / WAVES - env.buffer, 0, None)[:, 0]
    mine = np.array(g.home.tolist())[g.cand] == np.array(g.cent.centre_id.tolist())[:, None]
    w = gap[g.cand] * reach * mine
    w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
    return np.full((g.C, 3), 0.5), w


def optimiser(env, obs):
    o, s, reach = obs
    g = env.g; t = env.day
    tt, _ = env.day_travel(t)
    left = WAVES - env.step_i % WAVES
    cap = np.clip(env.need[t] * left / WAVES - env.buffer, 0, None)  # rest of today's need [N,R]
    pairs = [(c, k) for c in range(g.C) for k in range(K) if reach[c, k] and g.cand_mask[c, k]]
    if not pairs:
        return np.zeros((g.C, 3)), np.zeros((g.C, K))
    release = np.zeros((g.C, 3)); split = np.zeros((g.C, K))
    flows = np.zeros((len(pairs), 3))
    for r in range(3):
        cost = np.array([-(1 + env.sev[t][g.cand[c, k]]) + 1e-4 * tt[c, g.cand[c, k]] for c, k in pairs])
        A, b = [], []
        for c in range(g.C):
            A.append([1.0 if p[0] == c else 0.0 for p in pairs]); b.append(env.stock[c, r])
        for i in range(g.N):
            A.append([1.0 if g.cand[p] == i else 0.0 for p in pairs]); b.append(cap[i, r])
        res = linprog(cost, A_ub=np.array(A), b_ub=np.array(b), bounds=(0, None), method="highs")
        flows[:, r] = res.x if res.success else 0
    for j, (c, k) in enumerate(pairs):
        split[c, k] += flows[j, 0]
    tot = np.zeros((g.C, 3))
    for j, (c, k) in enumerate(pairs):
        tot[c] += flows[j]
    release = np.where(env.stock > 0, tot / np.maximum(env.stock, 1e-9), 0)
    split = split / np.maximum(split.sum(1, keepdims=True), 1e-9)
    return np.clip(release, 0, 1), split


def run(env, policy, seed, transfers=None):
    obs = env.reset(seed)
    while not env.done():
        if transfers is not None and env.step_i % WAVES == 0:
            env.transfer(transfers(env)); obs = env.obs()
        rel, spl = policy(env, obs)
        env.step(rel, spl)
        if not env.done():
            obs = env.obs()
    return env.metrics()
