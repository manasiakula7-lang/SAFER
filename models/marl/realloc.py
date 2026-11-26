"""Fairness-driven dynamic reallocation between centres (Gini step of the pipeline).

Once a day, before the first dispatch wave:
1. Forecast each taluk's need for the next H days from the GAT severity
   (in a live flood this is the GAT run on the rain forecast; in simulation we
   add +-25% noise to the true future so it is not a perfect forecast).
2. Each taluk's forecast need is split among the centres that can reach it, in
   proportion to stock -> each centre's expected demand.
3. surplus = stock - 1.2 x expected demand; deficit = the reverse.
4. Fairness weight: centres whose districts have had the lowest share of need
   met so far (the bottom of the Gini curve) get priority:
       priority = deficit x (1.5 - district share met so far)
5. Surplus is sent to partner centres (NPART nearest by road) in priority order.
Returns frac [C, NPART, R] for env.transfer().
"""
import numpy as np
from env import WAVES, NPART

H = 2


def fairness_transfers(env, rng=None, H=H):
    g = env.g; t = env.day
    rng = rng or np.random.default_rng(env.cfg.seed * 7 + t)
    fut = env.need[t:t + H].sum(0) * rng.uniform(0.75, 1.25, (g.N, 1))       # [N,R]
    tt, _ = env.day_travel(t)
    reach = np.isfinite(np.take_along_axis(tt, g.cand, 1)) & g.cand_mask
    exp_dem = np.zeros((g.C, 3))
    for r in range(3):
        pool = np.zeros(g.N); np.add.at(pool, g.cand[reach], np.repeat(env.stock[:, r] + 1e-6, reach.sum(1)))
        share = np.where(reach, (env.stock[:, r:r + 1] + 1e-6) / np.maximum(pool[g.cand], 1e-9), 0)
        exp_dem[:, r] = (share * fut[g.cand, r]).sum(1)
    surplus = env.stock - 1.2 * exp_dem
    # district share of need met so far
    need_sofar = env.need[:max(t, 1)].sum(0)[:, 0]; got = env.log["consumed"][:max(t, 1)].sum(0)[:, 0]
    dmet = {}
    for d in set(g.district):
        m = g.district == d
        dmet[d] = got[m].sum() / max(need_sofar[m].sum(), 1e-9) if t > 0 else 0.5
    fair = np.array([1.5 - dmet[d] for d in g.c_district])
    frac = np.zeros((g.C, NPART, 3))
    for r in range(3):
        deficit = np.clip(-surplus[:, r], 0, None) * fair
        for c in np.argsort(-surplus[:, r]):
            spare = surplus[c, r]
            if spare <= 0:
                break
            for j in np.argsort(-deficit[g.partners[c]]):
                q = g.partners[c][j]
                if deficit[q] <= 0 or spare <= 0:
                    continue
                amt = min(spare, deficit[q] / fair[q])
                frac[c, j, r] += amt / max(env.stock[c, r], 1e-9)
                spare -= amt; deficit[q] -= amt * fair[q]
    return frac
