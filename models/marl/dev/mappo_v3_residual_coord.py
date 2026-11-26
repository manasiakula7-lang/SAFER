"""MAPPO relief allocators: centralised and federated (FedAvg) training.

Every relief centre is an agent. All agents share one actor network (parameter
sharing), so the same policy works for any number of centres or any flood.
Residual policy: the action ADJUSTS the coordinated share-by-need rule instead of starting
from nothing (v1 in dev/ learnt from scratch and stayed below the simple rules):
  3 release adjustments: release = sigmoid(logit(0.5) + a)  -> how much food /
                         water / medicine to send this wave
  K split adjustments:   split  ~ (unmet-need share + 0.02) * exp(a) over
                         reachable candidates               -> where it goes
At a = 0 the agent behaves exactly like the coordinated rule (baselines.py); RL learns when to hold
stock back, and which taluks (vulnerable, cut-off, about to peak) to favour.
Reward (every wave, per centre): half shared, half local. Each half is the
  demand-weighted share of need met in the wave minus the Gini of each taluk's
  cumulative share of need met so far -- statewide for the shared half, over
  the centre's own candidate taluks for the local half (credit assignment).

Centralised MAPPO: one critic sees the global state (all taluks' unmet need).
Federated (FL): each district is a client that keeps its own copy of the actor
and a local critic which only sees its own centres' observations. Clients train
on their own centres' experience; only network weights go to the server, which
averages them (FedAvg, weighted by samples). Raw stock/need data never leaves
a district. Same algorithm as Flower's FedAvg strategy (see fl_flower.py).
"""
import copy
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from env import K, WAVES

LAMBDA = 1.0
from realloc import fairness_transfers as TRANSFERS  # pipeline: MARL dispatch + fairness reallocation


class Actor(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(d, 128), nn.Tanh(), nn.Linear(128, 128), nn.Tanh(), nn.Linear(128, 3 + K))
        self.log_std = nn.Parameter(torch.full((3 + K,), -1.2))
        nn.init.zeros_(self.net[-1].weight); nn.init.zeros_(self.net[-1].bias)

    def dist(self, o):
        return torch.distributions.Normal(self.net(o), self.log_std.exp())


class Critic(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(d, 128), nn.Tanh(), nn.Linear(128, 128), nn.Tanh(), nn.Linear(128, 1))

    def forward(self, s):
        return self.net(s).squeeze(-1)


def to_env_action(a, reach, cand_mask, base):
    brel, bspl = base
    a = np.clip(np.asarray(a), -6, 6)
    lg = np.log(np.clip(brel, 0.01, 0.99) / (1 - np.clip(brel, 0.01, 0.99)))
    release = 1 / (1 + np.exp(-(lg + a[:, :3])))
    ok = reach & cand_mask
    w = (bspl + 0.01) * np.exp(a[:, 3:]) * ok
    return release, w / np.maximum(w.sum(1, keepdims=True), 1e-9)


def base_action(env, obs):
    import baselines
    return baselines.coordinated(env, obs)


def rollout(env, seed, actors, crit_fn, deterministic=False, transfers=None):
    """actors: list (len C) of Actor per centre (shared objects). crit_fn(o, s) -> values per centre.
    transfers: optional daily centre-to-centre reallocation rule (realloc.fairness_transfers)."""
    o, s, reach = env.reset(seed)
    buf = dict(o=[], s=[], a=[], lp=[], v=[], r=[], d=[])
    groups = {}
    for c, act in enumerate(actors):
        groups.setdefault(id(act), (act, []))[1].append(c)
    while True:
        if transfers is not None and env.step_i % WAVES == 0:
            env.transfer(transfers(env)); o, s, reach = env.obs()
        ot = torch.tensor(o)
        a = np.zeros((env.g.C, 3 + K), np.float32); lp = np.zeros(env.g.C, np.float32)
        with torch.no_grad():
            for act, idx in groups.values():
                dist = act.dist(ot[idx])
                x = dist.mean if deterministic else dist.sample()
                a[idx] = x.numpy(); lp[idx] = dist.log_prob(x).sum(-1).numpy()
            v = crit_fn(ot, torch.tensor(s)).numpy()
        rel, spl = to_env_action(a, reach, env.g.cand_mask, base_action(env, (o, s, reach)))
        r, done = env.step(rel, spl)
        for k_, x in zip(["o", "s", "a", "lp", "v", "r", "d"], [o, s, a, lp, v, r, done]):
            buf[k_].append(x)
        if done:
            break
        o, s, reach = env.obs()
    return buf


def gae(r, v, gamma=0.99, lam=0.95):
    # r [T, C] (half shared, half the centre's own taluks), v [T, C] -> adv [T, C]
    T = len(r); adv = np.zeros_like(v); last = 0
    for t in reversed(range(T)):
        nv = v[t + 1] if t + 1 < T else 0
        delta = r[t] + gamma * nv - v[t]
        last = delta + gamma * lam * last * (t + 1 < T)
        adv[t] = last
    return adv, adv + v


def ppo_update(actor, critic, opt, O, A, LP, ADV, RET, CIN, epochs=4, clip=0.2, ent=1e-3):
    ADV = (ADV - ADV.mean()) / (ADV.std() + 1e-8)
    for _ in range(epochs):
        d = actor.dist(O)
        lp = d.log_prob(A).sum(-1)
        ratio = (lp - LP).exp()
        pl = -torch.min(ratio * ADV, ratio.clamp(1 - clip, 1 + clip) * ADV).mean()
        vl = F.mse_loss(critic(CIN), RET)
        loss = pl + 0.5 * vl - ent * d.entropy().sum(-1).mean()
        opt.zero_grad(); loss.backward()
        nn.utils.clip_grad_norm_(list(actor.parameters()) + list(critic.parameters()), 0.5)
        opt.step()


def train_central(envs, iters, seeds, log=print):
    o, s, _ = envs[0].reset(0)
    actor, critic = Actor(o.shape[1]), Critic(s.shape[0])
    opt = torch.optim.Adam(list(actor.parameters()) + list(critic.parameters()), lr=1e-3)
    rng = np.random.default_rng(0)
    for it in range(iters):
        env = envs[rng.integers(len(envs))]; seed = int(rng.choice(seeds))
        C = env.g.C
        b = rollout(env, seed, [actor] * C, lambda ot, st: critic(st).expand(C), transfers=TRANSFERS)
        v = np.array(b["v"]); r = np.array(b["r"])
        adv, ret = gae(r, v)
        O = torch.tensor(np.concatenate(b["o"])); A = torch.tensor(np.concatenate(b["a"]))
        LP = torch.tensor(np.concatenate(b["lp"]))
        S = torch.tensor(np.repeat(np.array(b["s"]), C, 0))
        ppo_update(actor, critic, opt, O, A, LP, torch.tensor(adv.ravel(), dtype=torch.float32),
                   torch.tensor(ret.ravel(), dtype=torch.float32), S)
        if it % 25 == 0:
            log(f"central it {it} return {r.mean(1).sum():.2f} met {env.metrics()['need_met_pct']}")
    return actor


def local_state(o, idx):
    # a district's critic sees only its own centres' observations (mean + max)
    x = o[idx]
    return torch.cat([x.mean(0), x.max(0).values])


def train_federated(envs, rounds, seeds, local_epochs=4, log=print):
    g = envs[0].g
    o, s, _ = envs[0].reset(0)
    D = o.shape[1]
    clients = sorted(set(g.c_district))
    members = {d: [c for c in range(g.C) if g.c_district[c] == d] for d in clients}
    gactor, gcritic = Actor(D), Critic(2 * D)
    rng = np.random.default_rng(0)
    for rd in range(rounds):
        env = envs[rng.integers(len(envs))]; seed = int(rng.choice(seeds))
        local = {d: (copy.deepcopy(gactor), copy.deepcopy(gcritic)) for d in clients}
        actors = [None] * g.C
        for d in clients:
            for c in members[d]:
                actors[c] = local[d][0]
        def crit_fn(ot, st):
            v = torch.zeros(g.C)
            for d in clients:
                v[members[d]] = local[d][1](local_state(ot, members[d]))
            return v
        b = rollout(env, seed, actors, crit_fn, transfers=TRANSFERS)
        v = np.array(b["v"]); r = np.array(b["r"])
        adv, ret = gae(r, v)
        O = np.array(b["o"]); A = np.array(b["a"]); LP = np.array(b["lp"])
        states, n = {}, {}
        for d in clients:
            idx = members[d]
            act, cri = local[d]
            opt = torch.optim.Adam(list(act.parameters()) + list(cri.parameters()), lr=1e-3)
            Ot = torch.tensor(O[:, idx].reshape(-1, D))
            CIN = torch.stack([local_state(torch.tensor(O[t]), idx) for t in range(len(O))])
            CIN = CIN.repeat_interleave(len(idx), 0)
            ppo_update(act, cri, opt, Ot, torch.tensor(A[:, idx].reshape(-1, A.shape[-1])),
                       torch.tensor(LP[:, idx].ravel()), torch.tensor(adv[:, idx].ravel(), dtype=torch.float32),
                       torch.tensor(ret[:, idx].ravel(), dtype=torch.float32), CIN, epochs=local_epochs)
            states[d] = (act.state_dict(), cri.state_dict()); n[d] = len(idx)
        # FedAvg
        tot = sum(n.values())
        for model, j in [(gactor, 0), (gcritic, 1)]:
            avg = {k: sum(states[d][j][k] * (n[d] / tot) for d in clients) for k in states[clients[0]][j]}
            model.load_state_dict(avg)
        if rd % 25 == 0:
            log(f"fed round {rd} return {r.mean(1).sum():.2f} met {env.metrics()['need_met_pct']}")
    return gactor


def evaluate(env, actor, seed, transfers=None):
    rollout(env, seed, [actor] * env.g.C, lambda ot, st: torch.zeros(env.g.C), deterministic=True,
            transfers=TRANSFERS if transfers is None else transfers)
    return env.metrics()
