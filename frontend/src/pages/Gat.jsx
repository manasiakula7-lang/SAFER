import { useEffect, useMemo, useState } from "react";
import { Polyline, Tooltip as LTooltip } from "react-leaflet";
import { Network, ListOrdered, TrendingUp, Activity, CloudRain, Users, Waypoints, ChevronLeft, ChevronRight } from "lucide-react";
import { Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine, Line, ComposedChart } from "recharts";
import { useApp } from "../App.jsx";
import { KeralaMap, useFetch, Kpi, tooltipStyle, axis } from "../components/ui.jsx";
import { RES, fmt, short, sevColor } from "../api.js";
import GatGraph from "../components/GatGraph.jsx";

export default function Gat() {
  const { event, tick, geo } = useApp();
  const now = Math.min(event.clock.day, event.clock.days - 1);
  const [day, setDay] = useState(now);
  useEffect(() => setDay(now), [now, event.id]);
  const [g] = useFetch(`/events/${event.id}/gat?day=${day}`, [tick]);
  const [layer, setLayer] = useState("severity");
  const [att, setAtt] = useState(true);
  const [sel, setSel] = useState(null);
  const [district, setDistrict] = useState("");
  const [view, setView] = useState("graph");
  const [openD, setOpenD] = useState(null);
  const vals = useMemo(() => {
    if (!g) return null;
    return Object.fromEntries(g.taluks.map((t) => [t.taluk_id, layer === "severity" ? t.severity : layer === "people" ? t.people_in_need : t.rain_mm ?? 0]));
  }, [g, layer]);
  const max = vals ? Math.max(...Object.values(vals)) : 1;
  const pos = useMemo(() => Object.fromEntries((geo.taluks?.features ?? []).map((f) => [f.properties.taluk_id, [f.properties.lat, f.properties.lon]])), [geo]);
  const name = useMemo(() => Object.fromEntries((g?.taluks ?? []).map((t) => [t.taluk_id, t.taluk])), [g]);
  const [inv] = useFetch(`/events/${event.id}/inventory`, [tick]);
  const valOf = (t) => (layer === "severity" ? t.severity : layer === "people" ? t.people_in_need : t.rain_mm ?? 0);
  const fmtV = (v) => (layer === "severity" ? fmt(v, 3) : layer === "people" ? short(v) + " people" : fmt(v, 0) + " mm");

  // district graph: taluks grouped by district, GAT attention summed over the links between two districts
  const dGraph = useMemo(() => {
    if (!g) return null;
    const by = {};
    for (const t of g.taluks) (by[t.district] ??= []).push(t);
    const tD = Object.fromEntries(g.taluks.map((t) => [t.taluk_id, t.district]));
    const nodes = Object.entries(by).map(([d, ts]) => {
      const ppl = ts.reduce((a, t) => a + t.people_in_need, 0);
      const sev = ppl ? ts.reduce((a, t) => a + t.severity * t.people_in_need, 0) / ppl : ts.reduce((a, t) => a + t.severity, 0) / ts.length;
      const rain = ts.reduce((a, t) => a + (t.rain_mm ?? 0), 0) / ts.length;
      const lat = ts.reduce((a, t) => a + (pos[t.taluk_id]?.[0] ?? t.lat), 0) / ts.length, lon = ts.reduce((a, t) => a + (pos[t.taluk_id]?.[1] ?? t.lon), 0) / ts.length;
      const nc = (geo.centres?.features ?? []).filter((f) => f.properties.district === d).length;
      return { id: d, label: d, lat, lon, kind: "district", people: ppl, value: layer === "severity" ? sev : layer === "people" ? ppl : rain, sev, rain, nt: ts.length, nc };
    });
    const maxP = Math.max(1, ...nodes.map((n) => n.people));
    const order = [...nodes].sort((a, b) => b.value - a.value).map((n) => n.id);
    for (const n of nodes) {
      n.size = n.people / maxP; n.badge = order.indexOf(n.id) + 1;
      n.tip = [`${layer === "severity" ? "Severity" : layer === "people" ? "People" : "Rain"}: ${fmtV(n.value)}`, `${n.nt} taluks · ${n.nc} relief centres`, `${short(n.people)} people in need`];
    }
    const m = {};
    for (const e of g.attention) {
      const a = tD[e.source], b = tD[e.target];
      if (!a || !b || a === b) continue;
      const k = a < b ? a + "|" + b : b + "|" + a;
      m[k] = (m[k] ?? 0) + e.attention;
    }
    const edges = Object.entries(m).map(([k, w]) => { const [a, b] = k.split("|"); return { a, b, w, kind: "attention" }; });
    return { nodes, edges };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [g, layer, pos, geo]);

  // one district: its taluks (GAT links between them) and its relief centres (linked to the taluk they sit in)
  const sub = useMemo(() => {
    if (!g || !openD) return null;
    const ts = g.taluks.filter((t) => t.district === openD);
    const ids = new Set(ts.map((t) => t.taluk_id));
    const maxP = Math.max(1, ...g.taluks.map((t) => t.people_in_need));
    const stock = Object.fromEntries((inv?.centres ?? []).map((c) => [c.centre_id, c]));
    const nodes = ts.map((t) => ({
      id: t.taluk_id, label: t.taluk, lat: pos[t.taluk_id]?.[0] ?? t.lat, lon: pos[t.taluk_id]?.[1] ?? t.lon, kind: "taluk",
      value: valOf(t), size: t.people_in_need / maxP, badge: t.rank,
      tip: [`${layer === "severity" ? "Severity" : layer === "people" ? "People" : "Rain"}: ${fmtV(valOf(t))}`, `rank #${t.rank} of 63`, `${short(t.people_in_need)} people in need`],
    }));
    const edges = [];
    const m = {};
    for (const e of g.attention) {
      if (!ids.has(e.source) || !ids.has(e.target)) continue;
      const k = e.source < e.target ? e.source + "|" + e.target : e.target + "|" + e.source;
      m[k] = Math.max(m[k] ?? 0, e.attention);
    }
    for (const [k, w] of Object.entries(m)) { const [a, b] = k.split("|"); edges.push({ a, b, w, kind: "attention" }); }
    for (const f of geo.centres?.features ?? []) {
      const c = f.properties;
      if (c.district !== openD) continue;
      const st = stock[c.centre_id];
      nodes.push({
        id: c.centre_id, label: c.name.length > 26 ? c.name.slice(0, 25) + "…" : c.name, kind: "centre", value: 0, size: 0,
        lat: f.geometry.coordinates[1], lon: f.geometry.coordinates[0], badge: c.centre_id.split("-").pop(),
        tip: [`Relief centre ${c.centre_id}`, `capacity ${fmt(c.capacity_people)} people`,
          ...(st ? RES.map((r) => `${r.label}: ${short(st.stock[r.key])} ${r.unit}`) : [])],
      });
      if (ids.has(c.taluk_id)) edges.push({ a: c.centre_id, b: c.taluk_id, w: 0, kind: "serves" });
    }
    return { nodes, edges };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [g, openD, layer, pos, geo, inv]);
  const openTaluk = (id) => { const t = g?.taluks.find((x) => x.taluk_id === id); if (t) { setOpenD(t.district); setSel(id); } };

  const edges = useMemo(() => {
    if (!g) return [];
    const e = sel ? g.attention.filter((x) => x.target === sel || x.source === sel) : [...g.attention].sort((a, b) => b.attention - a.attention).slice(0, 160);
    return e;
  }, [g, sel]);
  const ranked = useMemo(() => (g ? [...g.taluks].sort((a, b) => a.rank - b.rank) : []), [g]);
  const districts = g ? Object.keys(g.timeline[0]).filter((k) => k !== "date" && k !== "total").sort() : [];
  const tl = (g?.timeline ?? []).map((t) => ({ date: t.date.slice(5), total: t.total, d: district ? t[district] : null }));
  const selT = g?.taluks.find((t) => t.taluk_id === sel);
  const meanRain = g ? g.taluks.reduce((a, t) => a + (t.rain_mm ?? 0), 0) / g.taluks.length : null;

  return (
    <>
      <div className="card row" style={{ marginBottom: 18, gap: 18 }}>
        <span className="muted">Day</span>
        <input type="range" min={0} max={event.clock.days - 1} value={day} onChange={(e) => setDay(Number(e.target.value))} style={{ flex: 1, accentColor: "#a855f7" }} />
        <b style={{ minWidth: 110 }}>{g?.date}</b>
        <div className="tabs">
          {[["severity", "Severity"], ["people", "People"], ["rain", "Rain"]].map(([k, l]) => <button key={k} className={layer === k ? "on" : ""} onClick={() => setLayer(k)}>{l}</button>)}
        </div>
        <div className="tabs">
          {[["graph", "Graph"], ["map", "Map"]].map(([k, l]) => <button key={k} className={view === k ? "on" : ""} onClick={() => setView(k)}>{l}</button>)}
        </div>
        {view === "map" && <button className={"btn small " + (att ? "" : "ghost")} onClick={() => setAtt(!att)}><Waypoints />Attention</button>}
      </div>

      <div className="grid g4">
        <Kpi icon={Activity} value={ranked[0] ? fmt(ranked[0].severity, 3) : "–"} label="Peak Severity" sub={ranked[0] ? `${ranked[0].taluk}, ${ranked[0].district}` : ""} />
        <Kpi icon={Users} value={short(g?.timeline?.[day]?.total)} label="People in Need" sub="statewide" />
        <Kpi icon={CloudRain} value={meanRain != null ? `${fmt(meanRain, 0)} mm` : "–"} label="Mean Rainfall" sub="across 63 taluks" />
        <Kpi icon={Network} value={g?.attention?.length ?? "–"} label="Graph Links" sub="attention on each" />
      </div>

      <div className="grid mt" style={{ gridTemplateColumns: view === "graph" ? "minmax(0,1fr)" : "minmax(0,1.5fr) minmax(0,1fr)" }}>
        <div className="card">
          <h3>
            {view === "graph" && openD ? (
              <><button className="btn ghost small" onClick={() => { setOpenD(null); setSel(null); }}><ChevronLeft />All districts</button>
                <ChevronRight size={16} className="muted" />{openD}<span className="muted small" style={{ fontWeight: 400 }}>· taluks and relief centres</span></>
            ) : (<><Network />{view === "graph" ? "District Graph · " : "Taluk "}{layer === "severity" ? "Severity" : layer === "people" ? "People in Need" : "Rainfall"}</>)}
            <span className="right">{sel ? <button className="btn ghost small" onClick={() => setSel(null)}>{name[sel] ?? sel} ✕</button> : null}</span></h3>
          <div className="map-wrap">
            {view === "graph" ? (openD ? (sub && <GatGraph key={"d-" + openD} nodes={sub.nodes} edges={sub.edges} sel={sel} onSel={setSel}
              canvas={1400} gap={240} rMin={22} rMax={50} fs={19} />)
              : (dGraph && <GatGraph key="all" nodes={dGraph.nodes} edges={dGraph.edges} onOpen={(d) => { setOpenD(d); setSel(null); }}
                coast canvas={1700} gap={330} rMin={44} rMax={80} fs={28} maxAsp={0.9} />)) : (<>
            <KeralaMap sev={vals} label={layer === "severity" ? null : layer === "people" ? "People" : "Rain mm"} tall centres={false}
              onTaluk={setSel} selected={sel}>
              {att && edges.map((e, i) => pos[e.source] && pos[e.target] && (
                <Polyline key={i} positions={[pos[e.source], pos[e.target]]}
                  pathOptions={{ className: "route", color: "#67e8f9", weight: 0.8 + 6 * e.attention, opacity: Math.min(0.95, 0.35 + e.attention * 1.5) }}>
                  <LTooltip sticky>{name[e.source]} → {name[e.target]} · {fmt(e.attention, 3)}</LTooltip>
                </Polyline>
              ))}
            </KeralaMap>
            </>)}
            <div className="map-legend legend" style={view === "graph" ? { minWidth: 150, top: "auto", left: "auto", right: 14, bottom: 14 } : { minWidth: 150 }}>
              <div style={{ height: 8, borderRadius: 4, background: `linear-gradient(90deg, ${sevColor(0)}, ${sevColor(0.5)}, ${sevColor(1)})` }} />
              {(() => { const lv = view === "graph" ? (openD ? sub?.nodes.filter((n) => n.kind === "taluk").map((n) => n.value) : dGraph?.nodes.map((n) => n.value)) : vals && Object.values(vals);
                const f = (v) => (layer === "severity" ? fmt(v, 2) : short(v));
                return lv?.length ? <div className="row between small"><span>{f(Math.min(...lv))}</span><span>{f(Math.max(...lv))}</span></div> : null; })()}
              {(att || view === "graph") && <div><span className="ln" style={{ background: view === "graph" ? "#a78bfa" : "#67e8f9" }} />attention (thicker = stronger)</div>}
              {view === "graph" && <div className="small muted">size = people in need · number = rank</div>}
              {view === "graph" && openD && <div><span className="sw" style={{ background: "#22d3ee", transform: "rotate(45deg)", borderRadius: 2 }} />relief centre</div>}
            </div>
          </div>
          {selT && (
            <div className="grid g4 mt" style={{ gap: 10 }}>
              <div className="stat"><span className="v">#{selT.rank}</span><span className="l">{selT.taluk}</span></div>
              <div className="stat"><span className="v">{fmt(selT.severity, 3)}</span><span className="l">severity</span></div>
              <div className="stat"><span className="v">{short(selT.people_in_need)}</span><span className="l">people in need</span></div>
              <div className="stat"><span className="v">{fmt(selT.susceptibility, 2)}</span><span className="l">susceptibility</span></div>
            </div>
          )}
        </div>
        <div className="card">
          <h3><ListOrdered />Severity Ranking<span className="right">63 taluks</span></h3>
          <div className="table-wrap" style={{ maxHeight: view === "graph" ? 420 : 700 }}>
            <table className="t">
              <thead><tr><th>#</th><th>Taluk</th><th>District</th><th>Severity</th><th className="num">People</th><th className="num">Rain</th></tr></thead>
              <tbody>
                {ranked.map((t) => (
                  <tr key={t.taluk_id} className={"click" + (sel === t.taluk_id ? " sel" : "")} onClick={() => (view === "graph" ? openTaluk(t.taluk_id) : setSel(t.taluk_id))}>
                    <td className="muted">{t.rank}</td><td>{t.taluk}</td><td className="muted small">{t.district}</td>
                    <td><div className="row" style={{ gap: 8 }}><div className="bar" style={{ width: 70 }}><div style={{ width: `${(100 * t.severity) / (ranked[0]?.severity || 1)}%` }} /></div>{fmt(t.severity, 3)}</div></td>
                    <td className="num">{short(t.people_in_need)}</td><td className="num">{fmt(t.rain_mm, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="card mt">
        <h3><TrendingUp />District Timeline
          <span className="right">
            <select className="select input" style={{ width: 200 }} value={district} onChange={(e) => setDistrict(e.target.value)}>
              <option value="">Statewide only</option>{districts.map((d) => <option key={d}>{d}</option>)}
            </select>
          </span>
        </h3>
        <div style={{ height: 260 }}>
          <ResponsiveContainer>
            <ComposedChart data={tl} margin={{ left: 0, right: 16, top: 8 }}>
              <defs><linearGradient id="gt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#a855f7" stopOpacity={0.6} /><stop offset="1" stopColor="#a855f7" stopOpacity={0} /></linearGradient></defs>
              <CartesianGrid stroke="rgba(139,92,246,.12)" vertical={false} />
              <XAxis dataKey="date" {...axis} />
              <YAxis yAxisId="a" {...axis} tickFormatter={short} width={50} />
              {district && <YAxis yAxisId="b" orientation="right" {...axis} tickFormatter={short} width={50} />}
              <Tooltip {...tooltipStyle} formatter={(v, n) => [fmt(v), n]} />
              <Area yAxisId="a" type="monotone" dataKey="total" name="Statewide" stroke="#c084fc" strokeWidth={2.5} fill="url(#gt)" isAnimationActive={false} />
              {district && <Line yAxisId="b" type="monotone" dataKey="d" name={district} stroke="#22d3ee" strokeWidth={2.5} dot={false} isAnimationActive={false} />}
              {tl[day] && <ReferenceLine yAxisId="a" x={tl[day].date} stroke="#f0abfc" strokeDasharray="4 4" />}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>
    </>
  );
}

