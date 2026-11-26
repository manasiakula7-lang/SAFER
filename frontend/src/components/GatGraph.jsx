import { useEffect, useMemo, useRef, useState } from "react";
import { ZoomIn, ZoomOut, Maximize2 } from "lucide-react";
import { fmt, sevColor } from "../api.js";

/*
  Generic GAT network view.
  nodes: [{ id, label, lat, lon, value, size (0..1), kind: "district" | "taluk" | "centre", badge, tip: [lines] }]
  edges: [{ a, b, w, kind: "attention" | "serves" }]
*/

function buildLayout(nodes, edges, { coast, W, gap, maxAsp }) {
  if (!nodes.length) return { pos: {}, W, H: W };
  const raw = nodes.map((n) => [n.lon, n.lat]);
  let pts;
  if (coast) {
    // Kerala is a thin diagonal strip: lay it out along the coast (north at the top, inland to the right)
    const nN = raw.reduce((a, p) => (p[1] > a[1] ? p : a)), sN = raw.reduce((a, p) => (p[1] < a[1] ? p : a));
    const L = Math.hypot(sN[0] - nN[0], sN[1] - nN[1]) || 1, u = [(sN[0] - nN[0]) / L, (sN[1] - nN[1]) / L];
    pts = raw.map(([x, y]) => [(x - nN[0]) * -u[1] + (y - nN[1]) * u[0], (x - nN[0]) * u[0] + (y - nN[1]) * u[1]]);
    const e = raw.reduce((a, p, k) => (p[0] > raw[a][0] ? k : a), 0), w = raw.reduce((a, p, k) => (p[0] < raw[a][0] ? k : a), 0);
    if (pts[e][0] < pts[w][0]) pts = pts.map(([x, y]) => [-x, y]);
  } else {
    pts = raw.map(([x, y]) => [x, -y]);
  }
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const asp = Math.min(maxAsp, Math.max(0.6, (y1 - y0) / (x1 - x0 || 1)));
  const H = W * asp, PAD = gap * 0.8;
  const P = pts.map(([x, y]) => [PAD + ((x - x0) / (x1 - x0 || 1)) * (W - 2 * PAD), PAD + ((y - y0) / (y1 - y0 || 1)) * (H - 2 * PAD)]);
  const home = P.map((p) => [...p]);
  const ix = Object.fromEntries(nodes.map((n, k) => [n.id, k]));
  const links = edges.map((e) => [ix[e.a], ix[e.b]]).filter(([a, b]) => a != null && b != null);
  // even out the spacing: nodes push apart, links act as springs, each node is held near its place
  for (let it = 0; it < 300; it++) {
    const cool = 1 - it / 340;
    for (let a = 0; a < P.length; a++) for (let b = a + 1; b < P.length; b++) {
      let dx = P[b][0] - P[a][0], dy = P[b][1] - P[a][1];
      if (!dx && !dy) { dx = a % 2 ? 1 : -1; dy = 1; }
      const d = Math.hypot(dx, dy);
      if (d < gap) { const k = ((gap - d) / d / 2) * cool; P[a][0] -= dx * k; P[a][1] -= dy * k; P[b][0] += dx * k; P[b][1] += dy * k; }
    }
    for (const [a, b] of links) {
      const dx = P[b][0] - P[a][0], dy = P[b][1] - P[a][1], d = Math.hypot(dx, dy) || 0.01;
      if (d > gap * 1.9) { const k = ((d - gap * 1.9) / d) * 0.04; P[a][0] += dx * k; P[a][1] += dy * k; P[b][0] -= dx * k; P[b][1] -= dy * k; }
    }
    for (let a = 0; a < P.length; a++) { P[a][0] += (home[a][0] - P[a][0]) * 0.02; P[a][1] += (home[a][1] - P[a][1]) * 0.02; }
  }
  return { pos: Object.fromEntries(nodes.map((n, k) => [n.id, P[k]])), W, H };
}

export default function GatGraph({ nodes, edges, sel, onSel, onOpen, height = 820, coast = false, canvas = 1500, gap = 210, rMin = 16, rMax = 36, fs = 17, maxAsp = 1.7 }) {
  const [hover, setHover] = useState(null);
  const [vb, setVb] = useState([0, 0, canvas, canvas]);
  const [grab, setGrab] = useState(false);
  const svgRef = useRef(null);
  const drag = useRef(null);

  const key = nodes.map((n) => n.id).join(",") + "|" + edges.length;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const { pos, W, H } = useMemo(() => buildLayout(nodes, edges, { coast, W: canvas, gap, maxAsp }), [key, coast, canvas, gap, maxAsp]);

  const att = edges.filter((e) => e.kind !== "serves");
  const wmax = Math.max(1e-6, ...att.map((e) => e.w));
  const vals = nodes.filter((n) => n.kind !== "centre").map((n) => n.value);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const color = (n) => (n.kind === "centre" ? "#22d3ee" : sevColor(hi > lo ? (n.value - lo) / (hi - lo) : 0.6));

  // wheel zoom around the cursor (non-passive so the page does not scroll)
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (ev) => {
      ev.preventDefault();
      const r = el.getBoundingClientRect();
      setVb(([x, y, w, h]) => {
        const f = ev.deltaY > 0 ? 1.12 : 1 / 1.12;
        const nw = Math.min(W * 1.6, Math.max(350, w * f)), nh = (nw * h) / w;
        const px = x + ((ev.clientX - r.left) / r.width) * w, py = y + ((ev.clientY - r.top) / r.height) * h;
        return [px - ((px - x) * nw) / w, py - ((py - y) * nh) / h, nw, nh];
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [W]);

  const fit = (only) => {
    const el = svgRef.current;
    const ar = el && el.clientHeight ? el.clientWidth / el.clientHeight : 1.4;
    const pts = (only ? only.map((id) => pos[id]) : Object.values(pos)).filter(Boolean);
    if (!pts.length) return;
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    let [x0, x1, y0, y1] = [Math.min(...xs) - 150, Math.max(...xs) + 150, Math.min(...ys) - 100, Math.max(...ys) + 140];
    let w = x1 - x0, h = y1 - y0;
    if (only && w < 1300) { x0 -= (1300 - w) / 2; w = 1300; }
    if (w / h < ar) { const nw = h * ar; x0 -= (nw - w) / 2; w = nw; } else { const nh = w / ar; y0 -= (nh - h) / 2; h = nh; }
    setVb([x0, y0, w, h]);
  };

  const into = sel ? Object.fromEntries(edges.filter((e) => e.a === sel || e.b === sel).map((e) => [e.a === sel ? e.b : e.a, e])) : {};
  const nb = new Set(sel ? [sel, ...Object.keys(into)] : []);
  const nbKey = [...nb].join(",");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => fit(), [pos]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (sel && pos[sel]) fit(nbKey.split(",")); }, [nbKey]);
  const zoom = (f) => setVb(([x, y, w, h]) => { const nw = w * f, nh = h * f; return [x + (w - nw) / 2, y + (h - nh) / 2, nw, nh]; });

  const onDown = (ev) => { drag.current = { x: ev.clientX, y: ev.clientY, vb, moved: false }; setGrab(true); };
  const onMove = (ev) => {
    const d = drag.current;
    if (!d || !grab) return;
    const sc = d.vb[2] / svgRef.current.clientWidth;
    const dx = ev.clientX - d.x, dy = ev.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
    if (d.moved) setVb([d.vb[0] - dx * sc, d.vb[1] - dy * sc, d.vb[2], d.vb[3]]);
  };
  const onUp = () => setGrab(false);
  const wasDrag = () => drag.current?.moved;
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const h = hover && byId[hover];

  return (
    <div className="gat-graph" style={{ height }}>
      <svg ref={svgRef} viewBox={vb.join(" ")} preserveAspectRatio="xMidYMid meet"
        style={{ width: "100%", height: "100%", display: "block", cursor: grab ? "grabbing" : "grab", userSelect: "none" }}
        onMouseDown={onDown} onMouseMove={onMove} onMouseUp={onUp} onMouseLeave={onUp}
        onClick={() => { if (!wasDrag() && onSel) onSel(null); }}>
        <defs>
          <filter id="ng-glow" x="-80%" y="-80%" width="260%" height="260%">
            <feGaussianBlur stdDeviation="9" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
          <pattern id="ng-grid" width="60" height="60" patternUnits="userSpaceOnUse">
            <circle cx="30" cy="30" r="1.5" fill="#8b5cf6" opacity=".3" />
          </pattern>
          {nodes.map((n) => (
            <radialGradient key={n.id} id={"ng-" + n.id} cx="35%" cy="30%" r="75%">
              <stop offset="0" stopColor="#ffffff" stopOpacity=".9" />
              <stop offset=".28" stopColor={color(n)} />
              <stop offset="1" stopColor={color(n)} stopOpacity=".6" />
            </radialGradient>
          ))}
        </defs>
        <rect x={-W} y={-H} width={W * 3} height={H * 3} fill="url(#ng-grid)" />

        <g strokeLinecap="round">
          {edges.map((e) => {
            const p = pos[e.a], q = pos[e.b];
            if (!p || !q) return null;
            const on = sel ? e.a === sel || e.b === sel : true;
            if (e.kind === "serves") {
              return <line key={e.a + e.b} x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} stroke="#22d3ee" strokeWidth="3" strokeDasharray="8 8" strokeOpacity={sel && !on ? 0.06 : 0.6} />;
            }
            const r = e.w / wmax;
            return <line key={e.a + e.b} x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]}
              stroke={sel && on ? "#67e8f9" : "#a78bfa"} strokeWidth={2 + 16 * r}
              strokeOpacity={sel ? (on ? 0.9 : 0.05) : 0.2 + 0.6 * r} />;
          })}
        </g>

        {nodes.map((n) => {
          const p = pos[n.id];
          if (!p) return null;
          const c = color(n);
          const r = rMin + (rMax - rMin) * Math.sqrt(Math.max(0, n.size));
          const isSel = n.id === sel, dim = sel && !nb.has(n.id);
          const lw = n.label.length * fs * 0.56 + 22;
          const below = p[1] + r * (n.kind === "centre" ? 1.45 : 1) + 12;
          const click = (e) => { e.stopPropagation(); if (wasDrag()) return; if (onOpen) onOpen(n.id); else if (onSel) onSel(n.id); };
          return (
            <g key={n.id} opacity={dim ? 0.18 : 1} style={{ cursor: "pointer" }} onClick={click}
              onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
              {n.kind === "centre" ? (
                <>
                  <rect x={p[0] - r} y={p[1] - r} width={2 * r} height={2 * r} rx={r * 0.35} transform={`rotate(45 ${p[0]} ${p[1]})`}
                    fill={`url(#ng-${n.id})`} filter="url(#ng-glow)" stroke={isSel ? "#fff" : "#a5f3fc"} strokeWidth={isSel ? 3 : 1.5} />
                  <text x={p[0]} y={p[1] + 5} fontSize="14" fontWeight="700" fill="#06283d" textAnchor="middle" pointerEvents="none">{n.badge}</text>
                </>
              ) : (
                <>
                  <circle cx={p[0]} cy={p[1]} r={r + 8} fill="none" stroke={c} strokeOpacity={isSel ? 0.9 : 0.45}
                    strokeWidth={isSel ? 3 : 1.5} strokeDasharray={isSel ? "none" : "3 6"} />
                  <circle cx={p[0]} cy={p[1]} r={r} fill={`url(#ng-${n.id})`} filter="url(#ng-glow)"
                    stroke={isSel ? "#fff" : "#f5d0fe"} strokeOpacity={isSel ? 1 : 0.7} strokeWidth={isSel ? 3 : 1.5} />
                  <text x={p[0]} y={p[1] + r * 0.28} fontSize={Math.min(26, r * 0.75)} fontWeight="700" fill={hi > lo && (n.value - lo) / (hi - lo) < 0.4 ? "#ffffff" : "#1a0b3d"} textAnchor="middle" pointerEvents="none">{n.badge}</text>
                </>
              )}
              <g pointerEvents="none">
                <rect x={p[0] - lw / 2} y={below} width={lw} height={fs + 12} rx={(fs + 12) / 2}
                  fill="#0e0828" fillOpacity=".95" stroke={isSel ? "#fff" : n.kind === "centre" ? "rgba(34,211,238,.6)" : "rgba(168,85,247,.6)"} />
                <text x={p[0]} y={below + fs + 1} fontSize={fs} fill="#efeaff" textAnchor="middle">{n.label}</text>
              </g>
            </g>
          );
        })}

        {sel && Object.entries(into).filter(([, e]) => e.kind !== "serves").map(([o, e]) => {
          const p = pos[o], q = pos[sel];
          if (!p || !q) return null;
          const mx = q[0] + (p[0] - q[0]) * 0.55, my = q[1] + (p[1] - q[1]) * 0.55;
          return (
            <g key={"w" + o} pointerEvents="none">
              <rect x={mx - 30} y={my - 15} width="60" height="30" rx="15" fill="#0e0828" stroke="#67e8f9" />
              <text x={mx} y={my + 6} fontSize="16" fontWeight="600" fill="#a5f3fc" textAnchor="middle">{fmt(e.w, 2)}</text>
            </g>
          );
        })}
      </svg>

      <div className="gat-graph-tools">
        <button className="btn small ghost" onClick={() => zoom(1 / 1.3)} title="Zoom in"><ZoomIn /></button>
        <button className="btn small ghost" onClick={() => zoom(1.3)} title="Zoom out"><ZoomOut /></button>
        <button className="btn small ghost" onClick={() => fit()} title="Fit to screen"><Maximize2 /></button>
      </div>

      {h && (
        <div className="gat-graph-tip">
          <b>{h.label}</b>
          {h.tip.map((t, i) => <div key={i} className={i ? "muted" : ""}>{t}</div>)}
        </div>
      )}
    </div>
  );
}
