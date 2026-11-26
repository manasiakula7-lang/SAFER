"""Graph attention network for taluk severity (step b).

Dense GATv2 (63 nodes, so an adjacency mask is simpler than a graph library).
Edge attention also sees the edge's road travel time and shared-border flag.

forward(static, dyn) -> per (day, taluk):
  severity  in (0,1)   main output, passed to the allocation step
  warn_logit            used for the daily IMD-warning auxiliary loss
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
        self.drop = dropout
        self.res = nn.Linear(d_in, heads * d_out, bias=False)

    def forward(self, x, mask, eattr):
        # x [B,N,d_in]; mask [N,N] bool (j -> i allowed, incl. self); eattr [N,N,edge_dim]
        B, N, _ = x.shape
        h = self.W(x).view(B, N, self.h, self.d)
        e = self.We(eattr).view(N, N, self.h, self.d)
        z = F.leaky_relu(h[:, :, None] + h[:, None, :] + e[None], 0.2)  # [B,i,j,H,D]
        score = (z * self.a).sum(-1)  # [B,i,j,H]
        score = score.masked_fill(~mask[None, :, :, None], float("-inf"))
        att = torch.softmax(score, dim=2)
        att = F.dropout(att, self.drop, self.training)
        out = torch.einsum("bijh,bjhd->bihd", att, h).reshape(B, N, self.h * self.d)
        return F.elu(out + self.res(x)), att


class SeverityGAT(nn.Module):
    def __init__(self, d_static, d_dyn, hidden=16, heads=2, dropout=0.2, use_graph=True):
        super().__init__()
        self.use_graph = use_graph
        self.inp = nn.Linear(d_static + d_dyn, hidden * heads)
        self.g1 = GATv2Layer(hidden * heads, hidden, heads, dropout=dropout)
        self.g2 = GATv2Layer(hidden * heads, hidden, heads, dropout=dropout)
        self.sev = nn.Linear(hidden * heads, 1)
        self.warn = nn.Linear(hidden * heads, 1)
        self.drop = nn.Dropout(dropout)

    def forward(self, static, dyn, mask, eattr):
        T, N, _ = dyn.shape
        x = torch.cat([static[None].expand(T, -1, -1), dyn], -1)
        x = self.drop(F.elu(self.inp(x)))
        if self.use_graph:
            x, a1 = self.g1(x, mask, eattr)
            x, a2 = self.g2(self.drop(x), mask, eattr)
        else:  # ablation: same network, attention restricted to self-loops
            eye = torch.eye(N, dtype=torch.bool)
            x, a1 = self.g1(x, eye, eattr)
            x, a2 = self.g2(self.drop(x), eye, eattr)
        return torch.sigmoid(self.sev(x)).squeeze(-1), self.warn(x).squeeze(-1), a2
