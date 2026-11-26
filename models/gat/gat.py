"""Two-branch graph attention network for taluk severity (step b).

severity[t,i] = sigmoid(susceptibility[i] + hazard[t,i])

  susceptibility branch: a ridge-regression prior (fitted on the training
      districts' real 2018 impact, applied per taluk) plus a GATv2 correction
      over the taluk graph, so a taluk can borrow from its neighbours.
      (exposure, vulnerability, terrain, flood/landslide hazard). Answers
      "how badly does this taluk suffer when it rains hard" and lets a taluk
      borrow from its neighbours (e.g. downstream of hilly, landslide-prone ones).
  hazard branch: per day, a rain score (today, 3-day, 7-day rain; weights kept
      non-negative so more rain never lowers it) mixed across neighbouring
      taluks by GATv2 attention. Answers "how bad is today's weather here and
      next door". It also drives the daily IMD-warning head.

Dense attention with an adjacency mask (63 nodes). Edge attention also sees
road travel time and a shared-border flag.
"""
import torch
import torch.nn as nn
import torch.nn.functional as F


class GATv2Layer(nn.Module):
    def __init__(self, d_in, d_out, heads, edge_dim=2, dropout=0.2):
        super().__init__()
        self.h, self.d = heads, d_out
        self.W = nn.Linear(d_in, heads * d_out, bias=False)
        self.We = nn.Linear(edge_dim, heads * d_out, bias=False)
        self.a = nn.Parameter(torch.randn(heads, d_out) * 0.1)
        self.res = nn.Linear(d_in, heads * d_out, bias=False)
        self.drop = dropout

    def forward(self, x, mask, eattr):
        B, N, _ = x.shape
        h = self.W(x).view(B, N, self.h, self.d)
        e = self.We(eattr).view(N, N, self.h, self.d)
        z = F.leaky_relu(h[:, :, None] + h[:, None, :] + e[None], 0.2)
        score = (z * self.a).sum(-1).masked_fill(~mask[None, :, :, None], float("-inf"))
        att = torch.softmax(score, dim=2)
        out = torch.einsum("bijh,bjhd->bihd", F.dropout(att, self.drop, self.training), h)
        return F.elu(out.reshape(B, N, -1) + self.res(x)), att


class SeverityGAT(nn.Module):
    def __init__(self, d_static, d_dyn, hidden=8, heads=2, dropout=0.3, use_graph=True):
        super().__init__()
        self.use_graph = use_graph
        H = hidden * heads
        self.s1 = GATv2Layer(d_static, hidden, heads, dropout=dropout)
        self.s2 = GATv2Layer(H, hidden, heads, dropout=dropout)
        self.s_out = nn.Linear(H, 1)
        self.h1 = GATv2Layer(d_dyn, hidden, heads, dropout=dropout)
        self.wr = nn.Parameter(torch.zeros(d_dyn))   # rain weights, kept >= 0
        self.hb = nn.Parameter(torch.tensor(-1.0))
        self.wa = nn.Parameter(torch.tensor(1.0))     # warning scale, kept >= 0
        self.wb = nn.Parameter(torch.tensor(0.0))
        self.drop = nn.Dropout(dropout)

    def forward(self, static, dyn, mask, eattr, prior):
        T, N, _ = dyn.shape
        m = mask if self.use_graph else torch.eye(N, dtype=torch.bool)
        s, _ = self.s1(static[None], m, eattr)
        s, att = self.s2(self.drop(s), m, eattr)
        resid = self.s_out(s)[0, :, 0]                     # graph correction
        susc = prior + resid                               # [N]
        # hazard: a rain score that can only rise with more rain (non-negative
        # weights), mixed over neighbours by graph attention (rain upstream /
        # next door matters). Monotone by construction, so dry days stay calm.
        rain_score = (dyn * F.softplus(self.wr)).sum(-1)    # [T,N]
        _, ah = self.h1(dyn, m, eattr)                      # [T,i,j,H]
        haz = torch.einsum("tij,tj->ti", ah.mean(-1), rain_score) + self.hb
        sev = torch.sigmoid(susc[None] + haz)
        warn = F.softplus(self.wa) * haz + self.wb
        return sev, warn, att[0], susc, resid
