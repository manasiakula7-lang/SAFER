import { Link } from "react-router-dom";
import { AlertTriangle, Box, Users, MapPin, PieChart as PieIcon, TrendingUp, ShieldCheck, ShieldAlert, ArrowRight, CheckCircle2, Hourglass } from "lucide-react";
import { PieChart, Pie, Cell, ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceDot } from "recharts";
import { useState } from "react";
import { useApp } from "../App.jsx";
import Donut from "../components/Donut.jsx";
import { CountUp } from "../components/ambient.jsx";
import { Kpi, KeralaMap, useFetch, tooltipStyle, axis } from "../components/ui.jsx";
import { RES, fmt, short } from "../api.js";

export default function Dashboard() {
  const { event, plan, tick } = useApp();
  const [hov, setHov] = useState(null);
  const id = event.id;
  const day = Math.min(event.clock.day, event.clock.days - 1);
  const [gat] = useFetch(`/events/${id}/gat?day=${day}`, [tick]);
  const [inv] = useFetch(`/events/${id}/inventory`, [tick]);
  const [m] = useFetch(`/events/${id}/metrics`, [tick]);

  const today = m?.daily?.[m.daily.length - 1];
  const peopleToday = gat ? gat.taluks.reduce((a, t) => a + t.people_in_need, 0) : null;
  const unmet = today ? Math.round(today.people_in_need * (1 - Math.min(today.need_met_pct, 100) / 100)) : peopleToday;
  const prev = m?.daily?.[m.daily.length - 2];
  const delta = today && prev ? today.need_met_pct - prev.need_met_pct : null;

  const sev = gat ? Object.fromEntries(gat.taluks.map((t) => [t.taluk_id, t.severity])) : null;

  // stock in person-days so food, water and medicine are comparable
  let donut = [], total = 0;
  if (inv) {
    donut = RES.map((r) => {
      const v = inv.centres.reduce((a, c) => a + c.stock[r.key], 0) / r.perPersonDay;
      return { name: r.label, value: v, color: r.color, raw: inv.centres.reduce((a, c) => a + c.stock[r.key], 0), unit: r.unit };
    });
    total = donut.reduce((a, d) => a + d.value, 0);
  }
  const trend = gat?.timeline?.map((t) => ({ date: t.date.slice(5), people: t.total })) ?? [];
  const cur = trend[day];

  return (
    <>
      <div className="grid g3">
        <Kpi icon={AlertTriangle} value={short(unmet)} label="Unmet Demand"
          sub={unmet === 0 ? <><CheckCircle2 size={14} /> All needs covered</> : `people today of ${short(today?.people_in_need ?? peopleToday)}`}
          tone={unmet === 0 ? "good" : ""} />
        <Kpi icon={Box} value={m?.need_met_pct != null ? `${fmt(m.need_met_pct, 1)}%` : "–"} label="Allocation Coverage"
          sub={delta != null ? `${delta >= 0 ? "↑" : "↓"} ${fmt(Math.abs(delta), 1)} pts vs yesterday` : `${m?.waves_done ?? 0} waves dispatched`}
          tone={delta != null ? (delta >= 0 ? "good" : "bad") : ""} />
        <Kpi icon={Users} value="63" label="Taluks Monitored" sub="Across 14 Districts · 52 relief centres" />
      </div>

      <div className="grid mt" style={{ gridTemplateColumns: "minmax(0,1.15fr) minmax(0,1fr)" }}>
        <div className="card">
          <h3><MapPin />Kerala – Allocation Overview<span className="right">{gat?.date}</span></h3>
          <div className="map-wrap">
            <KeralaMap sev={sev} />
            <div className="map-legend legend">
              <div><span className="sw" style={{ background: "#e879f9", boxShadow: "0 0 8px #e879f9" }} />Relief Centre</div>
              <div><span className="sw" style={{ background: "linear-gradient(90deg,#1e145a,#e040fb)" }} />Taluk severity</div>
            </div>
          </div>
        </div>
        <div className="grid" style={{ gridTemplateRows: "auto 1fr" }}>
          <div className="card">
            <h3><PieIcon />Resource Allocation<span className="right">stock on hand · person-days</span></h3>
            <div className="row" style={{ gap: 24 }}>
              <Donut data={donut} total={total} centre={short(total)} label="person-days" hover={hov} onHover={setHov} />
              <div style={{ flex: 1 }}>
                {donut.map((d, i) => {
                  const pct = total ? Math.round((100 * d.value) / total) : 0;
                  return (
                    <div key={d.name} className={"d-row" + (hov === i ? " on" : "")} onMouseEnter={() => setHov(i)} onMouseLeave={() => setHov(null)} style={{ "--c": d.color }}>
                      <div className="row between">
                        <span className="row"><span className="dot" style={{ background: d.color, boxShadow: `0 0 10px ${d.color}` }} />{d.name}</span>
                        <span className="muted small">{short(d.raw)} {d.unit}</span>
                        <b><CountUp value={`${pct}%`} /></b>
                      </div>
                      <div className="d-bar"><i style={{ width: `${pct}%`, animationDelay: `${0.3 + i * 0.18}s` }} /></div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
          <div className="card">
            <h3><TrendingUp />Disaster Trend<span className="right">people in need · {event.name}</span></h3>
            <div style={{ height: 190 }}>
              <ResponsiveContainer>
                <AreaChart data={trend} margin={{ left: 0, right: 12, top: 8 }}>
                  <defs>
                    <linearGradient id="tr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#a855f7" stopOpacity={0.7} /><stop offset="1" stopColor="#a855f7" stopOpacity={0} /></linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(139,92,246,.12)" vertical={false} />
                  <XAxis dataKey="date" {...axis} />
                  <YAxis {...axis} tickFormatter={short} width={48} />
                  <Tooltip {...tooltipStyle} formatter={(v) => [fmt(v), "people in need"]} />
                  <Area type="monotone" dataKey="people" stroke="#c084fc" strokeWidth={2.5} fill="url(#tr)" />
                  {cur && <ReferenceDot x={cur.date} y={cur.people} r={6} fill="#f5d0fe" stroke="#a855f7" strokeWidth={3} />}
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </div>

      <div className="card banner mt">
        {plan ? (
          <>
            <div className="shield warn"><Hourglass color="#fbbf24" /></div>
            <b>Allocation #{plan.id} – Awaiting Approval</b><span className="sep" />
            <span className="muted">{plan.date} · Wave {plan.wave} · {plan.summary.shipments} shipments · projected {fmt(plan.summary.projected_need_met_pct, 1)}% need met</span>
            <Link to="/operations" className="btn ghost small" style={{ marginLeft: "auto" }}>Review <ArrowRight /></Link>
          </>
        ) : (
          <>
            <div className="shield">{event.status === "finished" ? <ShieldCheck color="#4ade80" /> : <ShieldAlert color="#fbbf24" />}</div>
            <b>{event.status === "finished" ? "Event complete" : "No allocation waiting"}</b><span className="sep" />
            <span className="muted">{m ? `${m.decisions?.approved ?? 0} allocations approved · ${fmt(m.need_met_pct, 1)}% need met` : ""}</span>
            <Link to="/decisions" className="btn ghost small" style={{ marginLeft: "auto" }}>View Details <ArrowRight /></Link>
          </>
        )}
      </div>
    </>
  );
}
