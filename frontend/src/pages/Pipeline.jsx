import { Link } from "react-router-dom";
import { CloudRain, Network, Bot, Share2, Scale, KeyRound, Repeat, Activity } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell } from "recharts";
import { useApp } from "../App.jsx";
import { useFetch, Status, tooltipStyle, axis } from "../components/ui.jsx";
import ApprovalPanel from "../components/approval.jsx";
import { fmt, short } from "../api.js";

function Stage({ n, icon: Icon, title, tag, children }) {
  return (
    <div className="stage">
      <span className="num">{n}</span>
      <div className="card">
        <div className="row" style={{ marginBottom: 2 }}><Icon size={20} color="#c084fc" /><h4>{title}</h4></div>
        <div className="tagline">{tag}</div>
        {children}
      </div>
    </div>
  );
}
const Row = ({ l, v }) => <div className="mini-row"><span className="muted">{l}</span><b>{v}</b></div>;

function FedRing({ clients = 14 }) {
  const R = 46, cx = 70, cy = 60;
  const pts = Array.from({ length: clients }, (_, i) => [cx + R * Math.cos((2 * Math.PI * i) / clients - Math.PI / 2), cy + R * Math.sin((2 * Math.PI * i) / clients - Math.PI / 2)]);
  return (
    <svg viewBox="0 0 140 120" style={{ width: "100%", height: 120 }}>
      {pts.map(([x, y], i) => <line key={i} x1={cx} y1={cy} x2={x} y2={y} stroke="#a855f7" strokeOpacity=".45" strokeDasharray="3 3"><animate attributeName="stroke-dashoffset" from="12" to="0" dur="1.2s" repeatCount="indefinite" /></line>)}
      {pts.map(([x, y], i) => <circle key={"c" + i} cx={x} cy={y} r="5" fill="#3b82f6" stroke="#93c5fd" strokeWidth="1" />)}
      <circle cx={cx} cy={cy} r="13" fill="#7c3aed" stroke="#e9d5ff" strokeWidth="1.5" style={{ filter: "drop-shadow(0 0 6px #a855f7)" }} />
      <text x={cx} y={cy + 3.5} textAnchor="middle" fontSize="8" fill="#fff">Avg</text>
    </svg>
  );
}

export default function Pipeline() {
  const { event, plan, tick } = useApp();
  const id = event.id;
  const day = Math.min(event.clock.day, event.clock.days - 1);
  const [g] = useFetch(`/events/${id}/gat?day=${day}`, [tick]);
  const [m] = useFetch(`/events/${id}/metrics`, [tick]);
  const [mm] = useFetch(`/metrics/models`, []);
  const [dec] = useFetch(`/events/${id}/decisions`, [tick]);

  const top = g ? [...g.taluks].sort((a, b) => a.rank - b.rank).slice(0, 3) : [];
  const wet = g ? [...g.taluks].sort((a, b) => (b.rain_mm ?? 0) - (a.rain_mm ?? 0))[0] : null;
  const mean = g ? g.taluks.reduce((a, t) => a + (t.rain_mm ?? 0), 0) / 63 : null;
  const a18 = mm?.allocation?.["2018"] ?? {};
  const fed = a18["MAPPO + federated (FedAvg) + fairness reallocation"];
  const cen = a18["MAPPO (centralised) + fairness reallocation"];
  const s = plan?.summary;
  const waves = (m?.waves ?? []).map((w, i) => ({ i: i + 1, label: `${w.date.slice(5)} W${w.wave + 1}`, pct: w.need_met_pct, tr: w.transfers }));
  const recent = (dec ?? []).slice(0, 8);

  return (
    <>
      <div className="flow">
        <Stage n="1" icon={CloudRain} title="Rainfall" tag={event.name}>
          <Row l="Date" v={g?.date ?? "–"} />
          <Row l="Mean today" v={mean != null ? `${fmt(mean)} mm` : "–"} />
          <Row l="Wettest" v={wet ? `${wet.taluk} · ${fmt(wet.rain_mm)} mm` : "–"} />
          <Row l="Window" v={`${event.clock.days} days`} />
        </Stage>
        <Stage n="2" icon={Network} title="GAT" tag="Taluk severity · 63 nodes">
          <Row l="People in need" v={short(g?.timeline?.[day]?.total)} />
          {top.map((t) => (
            <div key={t.taluk_id} style={{ margin: "7px 0" }}>
              <div className="row between small"><span>{t.taluk}</span><span className="muted">{fmt(t.severity, 3)}</span></div>
              <div className="bar"><div style={{ width: `${100 * t.severity / (top[0]?.severity || 1)}%` }} /></div>
            </div>
          ))}
          <Row l="Attention links" v={g?.attention?.length ?? "–"} />
        </Stage>
        <Stage n="3" icon={Bot} title="MARL" tag="MAPPO · 52 centre agents">
          <Row l="Policy" v={plan?.policy ?? event.policy_name} />
          <Row l="Shipments" v={s?.shipments ?? "–"} />
          <Row l="Active centres" v={s ? `${s.centres}/52` : "–"} />
          <Row l="Need met (proj.)" v={s ? `${fmt(s.projected_need_met_pct, 1)}%` : "–"} />
        </Stage>
        <Stage n="4" icon={Share2} title="Federated Learning" tag="FedAvg · 14 district clients">
          <FedRing />
          <Row l="Federated" v={fed ? `${fmt(fed.need_met_pct, 1)}% · Gini ${fmt(fed.gini_taluk, 3)}` : "–"} />
          <Row l="Centralised" v={cen ? `${fmt(cen.need_met_pct, 1)}% · Gini ${fmt(cen.gini_taluk, 3)}` : "–"} />
        </Stage>
        <Stage n="5" icon={Scale} title="Dynamic Reallocation" tag="Gini-priority centre transfers">
          <Row l="Transfers (this plan)" v={s?.transfers ?? "–"} />
          <Row l="Transfers (event)" v={m?.transfers ?? "–"} />
          <Row l="Gini now" v={fmt(m?.gini_taluk, 3)} />
          <Row l="Worst district" v={m?.worst_district_pct != null ? `${fmt(m.worst_district_pct, 1)}%` : "–"} />
        </Stage>
        <Stage n="6" icon={KeyRound} title="Approval" tag="One-time passphrase">
          <Row l="Allocation" v={plan ? `#${plan.id}` : "–"} />
          <Row l="Status" v={plan ? <Status s={plan.status} /> : event.status} />
          <Row l="Approved" v={m?.decisions?.approved ?? 0} />
          <Link to="/operations" className="btn small" style={{ marginTop: 10, width: "100%", justifyContent: "center" }}>Open</Link>
        </Stage>
      </div>

      <div className="grid mt" style={{ gridTemplateColumns: "minmax(0,1.5fr) minmax(320px,1fr)" }}>
        <div className="grid" style={{ alignContent: "start" }}>
          <div className="card">
            <h3><Activity />Wave by Wave<span className="right">need met per dispatch wave</span></h3>
            <div style={{ height: 230 }}>
              <ResponsiveContainer>
                <BarChart data={waves} margin={{ left: 0, right: 10, top: 8 }}>
                  <CartesianGrid stroke="rgba(139,92,246,.12)" vertical={false} />
                  <XAxis dataKey="label" {...axis} interval="preserveStartEnd" />
                  <YAxis {...axis} domain={[0, 100]} unit="%" width={44} />
                  <Tooltip {...tooltipStyle} formatter={(v, n) => [n === "pct" ? `${fmt(v, 1)}%` : v, n === "pct" ? "need met" : "transfers"]} />
                  <Bar dataKey="pct" radius={[5, 5, 0, 0]} isAnimationActive={false}>{waves.map((w) => <Cell key={w.i} fill={w.tr > 0 ? "#e040fb" : "#7c3aed"} />)}</Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="legend small" style={{ flexDirection: "row", gap: 18 }}>
              <span><span className="sw" style={{ background: "#7c3aed" }} />dispatch</span>
              <span><span className="sw" style={{ background: "#e040fb" }} />dispatch + reallocation</span>
            </div>
          </div>
          <div className="card">
            <h3><Repeat />Re-planning Loop<span className="right">latest decisions</span></h3>
            <table className="t">
              <thead><tr><th>#</th><th>Date</th><th>Wave</th><th>Trigger</th><th>Status</th><th className="num">Shipments</th></tr></thead>
              <tbody>
                {recent.map((p) => (
                  <tr key={p.id}><td>{p.id}</td><td>{p.date}</td><td>{p.wave}</td><td><span className="badge b-info">{p.trigger}</span></td><td><Status s={p.status} /></td><td className="num">{p.summary.shipments}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div style={{ alignSelf: "start" }}><ApprovalPanel compact /></div>
      </div>
    </>
  );
}
