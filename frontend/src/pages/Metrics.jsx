import { useEffect, useState } from "react";
import { Gauge, Scale, TriangleAlert, MapPinned, Truck, LineChart as LineIcon, BarChart3, FlaskConical, Brain, Play, RotateCw } from "lucide-react";
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend, Cell } from "recharts";
import { useApp } from "../App.jsx";
import { useFetch, Kpi, tooltipStyle, axis } from "../components/ui.jsx";
import { api, fmt } from "../api.js";

const SHORT = {
  "Share by need": "Share by need", "Home centre only": "Home centre", "Optimiser (LP)": "Optimiser (LP)", "Coordinated share": "Coordinated",
  "Coordinated share + fairness reallocation": "Coord. + realloc", "Coordinated + hand-tuned fairness tilt + reallocation": "Fair rule + realloc",
  "MAPPO (centralised) + fairness reallocation": "MAPPO + realloc", "MAPPO + federated (FedAvg) + fairness reallocation": "Fed-MAPPO + realloc",
};

export default function Metrics() {
  const { event, tick } = useApp();
  const [m] = useFetch(`/events/${event.id}/metrics`, [tick]);
  const [mm] = useFetch(`/metrics/models`, []);
  const [tab, setTab] = useState("event");
  const [cmp, setCmp] = useState(null);
  useEffect(() => {
    let alive = true, t;
    const poll = async () => {
      try {
        const j = await api.get(`/events/${event.id}/compare`);
        if (!alive) return;
        setCmp(j);
        if (j.status === "running") t = setTimeout(poll, 2000);
      } catch { /* ignore */ }
    };
    poll();
    return () => { alive = false; clearTimeout(t); };
  }, [event.id, tick]);
  const runCompare = async () => {
    try { await api.post(`/events/${event.id}/compare`, {}); setCmp({ status: "running", done: 0, total: 8 });
      const loop = async () => { const j = await api.get(`/events/${event.id}/compare`); setCmp(j); if (j.status === "running") setTimeout(loop, 2000); };
      setTimeout(loop, 1500);
    } catch { /* ignore */ }
  };

  const daily = (m?.daily ?? []).map((d) => ({ ...d, date: d.date.slice(5), gini: d.gini_taluk }));
  const dist = (m?.districts ?? []).filter((d) => d.need_met_pct != null).sort((a, b) => a.need_met_pct - b.need_met_pct);
  const alloc = (tab === "event" ? cmp?.results : mm?.allocation?.[tab]) ?? {};
  const allocRows = Object.entries(alloc).map(([k, v]) => ({ name: SHORT[k] ?? k, full: k, ...v, ours: k.startsWith("MAPPO + federated") }));
  const gat = mm?.gat_2018_leave_one_district_out ?? {};
  const v19 = mm?.gat_2019_unseen;

  return (
    <>
      <div className="grid g5">
        <Kpi icon={Gauge} value={m?.need_met_pct != null ? `${fmt(m.need_met_pct, 1)}%` : "–"} label="Need Met" sub={`${m?.waves_done ?? 0} waves`} />
        <Kpi icon={Scale} value={fmt(m?.gini_taluk, 3)} label="Gini (taluks)" sub="0 = equal" />
        <Kpi icon={TriangleAlert} value={m?.worst_taluk_pct != null ? `${fmt(m.worst_taluk_pct, 1)}%` : "–"} label="Worst Taluk" />
        <Kpi icon={MapPinned} value={m?.worst_district_pct != null ? `${fmt(m.worst_district_pct, 1)}%` : "–"} label="Worst District" />
        <Kpi icon={Truck} value={fmt(m?.shipments)} label="Shipments" sub={`${m?.failed_deliveries ?? 0} failed · ${m?.transfers ?? 0} transfers`} />
      </div>

      <div className="grid g2 mt">
        <div className="card">
          <h3><LineIcon />Daily Need Met &amp; Fairness</h3>
          <div style={{ height: 280 }}>
            <ResponsiveContainer>
              <LineChart data={daily} margin={{ left: 0, right: 10, top: 8 }}>
                <CartesianGrid stroke="rgba(139,92,246,.12)" vertical={false} />
                <XAxis dataKey="date" {...axis} />
                <YAxis yAxisId="a" {...axis} domain={[0, 100]} unit="%" width={46} />
                <YAxis yAxisId="b" orientation="right" {...axis} domain={[0, "auto"]} width={46} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 12, color: "#a99fd6" }} />
                <Line yAxisId="a" type="monotone" dataKey="need_met_pct" name="Need met %" stroke="#c084fc" strokeWidth={2.5} dot={{ r: 3 }} />
                <Line yAxisId="b" type="monotone" dataKey="gini" name="Gini" stroke="#22d3ee" strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card">
          <h3><BarChart3 />Need Met by District</h3>
          <div style={{ height: 280 }}>
            <ResponsiveContainer>
              <BarChart data={dist} margin={{ left: 0, right: 10, top: 8 }}>
                <CartesianGrid stroke="rgba(139,92,246,.12)" vertical={false} />
                <XAxis dataKey="district" {...axis} tickFormatter={(d) => d.slice(0, 4)} interval={0} />
                <YAxis {...axis} domain={[0, 100]} unit="%" width={46} />
                <Tooltip {...tooltipStyle} formatter={(v) => [`${fmt(v, 1)}%`, "need met"]} />
                <Bar dataKey="need_met_pct" radius={[6, 6, 0, 0]}>
                  {dist.map((d, i) => <Cell key={i} fill={i < 3 ? "#e040fb" : "#7c3aed"} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card mt">
        <h3><FlaskConical />Allocation Methods
          <span className="right"><div className="tabs">
            <button className={tab === "event" ? "on" : ""} onClick={() => setTab("event")}>This event</button>
            <button className={tab === "2018" ? "on" : ""} onClick={() => setTab("2018")}>2018 floods</button>
            <button className={tab === "2024_test" ? "on" : ""} onClick={() => setTab("2024_test")}>2024 (unseen)</button>
          </div></span>
        </h3>
        {tab === "event" && (
          <div className="row" style={{ gap: 12, marginBottom: 14 }}>
            <span className="muted small">{event.name} · all methods replayed over the whole event, same rain, reports and road closures</span>
            <span style={{ marginLeft: "auto" }} />
            {cmp?.status === "running" ? (
              <><div className="bar" style={{ width: 160 }}><div style={{ width: `${(100 * (cmp.done ?? 0)) / (cmp.total || 8)}%` }} /></div>
                <span className="small muted">{cmp.done ?? 0} / {cmp.total ?? 8} methods</span></>
            ) : (
              <>{cmp?.status === "done" && cmp.stale && <span className="small" style={{ color: "#fbbf24" }}>event has changed since this run</span>}
                {cmp?.status === "failed" && <span className="small" style={{ color: "#fb7185" }}>{cmp.error}</span>}
                <button className="btn small" onClick={runCompare}>{cmp?.status === "done" ? <><RotateCw />Run again</> : <><Play />Run comparison</>}</button></>
            )}
          </div>
        )}
        {tab === "event" && cmp?.status !== "done" ? (
          <div className="empty muted" style={{ padding: 40 }}>{cmp?.status === "running" ? "Running every allocation method on this event…" : "No comparison yet for this event"}</div>
        ) : (
        <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.3fr) minmax(0,1fr)" }}>
          <div className="table-wrap">
            <table className="t">
              <thead><tr><th>Method</th><th className="num">Need met</th><th className="num">Worst taluk</th><th className="num">Worst district</th><th className="num">Gini</th><th className="num">Failed</th></tr></thead>
              <tbody>
                {allocRows.map((r) => (
                  <tr key={r.full} className={r.ours ? "sel" : ""}>
                    <td>{r.ours ? <b>{r.name}</b> : r.name}</td>
                    <td className="num">{fmt(r.need_met_pct, 1)}%</td><td className="num">{fmt(r.worst_taluk_pct, 1)}%</td>
                    <td className="num">{fmt(r.worst_district_pct, 1)}%</td><td className="num">{fmt(r.gini_taluk, 3)}</td><td className="num">{fmt(r.failed_deliveries, 1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ height: 300 }}>
            <ResponsiveContainer>
              <BarChart data={allocRows} layout="vertical" margin={{ left: 10, right: 16 }}>
                <CartesianGrid stroke="rgba(139,92,246,.12)" horizontal={false} />
                <XAxis type="number" {...axis} unit="%" />
                <YAxis type="category" dataKey="name" {...axis} width={120} />
                <Tooltip {...tooltipStyle} cursor={{ fill: "rgba(139,92,246,.1)" }} />
                <Legend wrapperStyle={{ fontSize: 12, color: "#a99fd6" }} />
                <Bar dataKey="worst_taluk_pct" name="Worst taluk %" fill="#e040fb" radius={[0, 5, 5, 0]} isAnimationActive={false} />
                <Bar dataKey="need_met_pct" name="Need met %" fill="#7c3aed" radius={[0, 5, 5, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        )}
      </div>

      <div className="grid g2 mt">
        <div className="card">
          <h3><Brain />GAT validation · 2018 floods (leave one district out)</h3>
          <table className="t">
            <thead><tr><th>Model</th><th className="num">Impact rank corr.</th><th className="num">Warning accuracy</th><th className="num">Within one level</th></tr></thead>
            <tbody>
              {Object.entries(gat).filter(([k]) => k !== "final").map(([k, v]) => (
                <tr key={k} className={k === "GAT" ? "sel" : ""}>
                  <td>{k === "GAT" ? <b>{k}</b> : k}</td>
                  <td className="num">{fmt(v.impact_spearman, 2)}</td>
                  <td className="num">{v.warn_accuracy != null ? `${fmt(100 * v.warn_accuracy, 1)}%` : "–"}</td>
                  <td className="num">{v.warn_within_one != null ? `${fmt(100 * v.warn_within_one, 1)}%` : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h3><Brain />GAT validation · 2019 floods (unseen)</h3>
          {v19 ? (
            <table className="t">
              <thead><tr><th>Measure</th><th className="num">Value</th></tr></thead>
              <tbody>
                <tr className="sel"><td><b>GAT district rank corr.</b></td><td className="num">{fmt(v19.GAT, 2)}</td></tr>
                <tr><td>Rainfall total only</td><td className="num">{fmt(v19["Rainfall total"], 2)}</td></tr>
                <tr><td>Same as 2018 impact</td><td className="num">{fmt(v19["2018 relief camps"], 2)}</td></tr>
                <tr><td>Top-4 districts found</td><td className="num">{v19["GAT top-4 hit"]}</td></tr>
                <tr><td>Peak day (predicted)</td><td className="num">{v19.peak_day_pred}</td></tr>
                <tr><td>People per severity unit (2019)</td><td className="num">{v19.K_2019_implied}</td></tr>
              </tbody>
            </table>
          ) : <div className="muted">–</div>}
        </div>
      </div>
    </>
  );
}
