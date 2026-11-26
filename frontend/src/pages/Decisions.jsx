import { useState } from "react";
import { ListChecks, X, CheckCircle2 } from "lucide-react";
import { useApp } from "../App.jsx";
import { useFetch, Status, Stat } from "../components/ui.jsx";
import { fmt, short } from "../api.js";

const FILTERS = ["all", "approved", "pending", "superseded", "rejected", "locked"];

export default function Decisions() {
  const { event, tick } = useApp();
  const [st, setSt] = useState("all");
  const [list] = useFetch(`/events/${event.id}/decisions`, [tick]);
  const [open, setOpen] = useState(null);
  const [detail] = useFetch(open ? `/plans/${open}` : null, [open]);
  const rows = (list ?? []).filter((p) => st === "all" || p.status === st);
  const count = (s) => (list ?? []).filter((p) => s === "all" || p.status === s).length;

  return (
    <>
      <div className="tabs" style={{ marginBottom: 16 }}>
        {FILTERS.map((f) => <button key={f} className={st === f ? "on" : ""} onClick={() => setSt(f)}>{f[0].toUpperCase() + f.slice(1)} · {count(f)}</button>)}
      </div>
      <div className="card">
        <h3><ListChecks />All Decisions<span className="right">{rows.length}</span></h3>
        <div className="table-wrap" style={{ maxHeight: 720 }}>
          <table className="t">
            <thead>
              <tr><th>#</th><th>Date</th><th>Wave</th><th>Status</th><th>Trigger</th><th>Policy</th><th className="num">Shipments</th><th className="num">Centres</th>
                <th className="num">Transfers</th><th className="num">Need met</th><th>Approver</th><th>Decided</th></tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className={"click" + (open === p.id ? " sel" : "")} onClick={() => setOpen(p.id)}>
                  <td><b>{p.id}</b></td><td>{p.date}</td><td>{p.wave}</td><td><Status s={p.status} /></td>
                  <td className="small">{p.trigger}{p.supersedes ? <span className="dim"> · replaces #{p.supersedes}</span> : ""}</td>
                  <td className="small muted">{p.policy}</td>
                  <td className="num">{p.summary.shipments}</td><td className="num">{p.summary.centres}</td><td className="num">{p.summary.transfers}</td>
                  <td className="num">{fmt(p.outcome?.need_met_pct ?? p.summary.projected_need_met_pct, 1)}%</td>
                  <td>{p.approver ?? "–"}</td>
                  <td className="small muted">{p.decided_at ? new Date(p.decided_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {open && (
        <div className="drawer">
          <div className="row between"><h2 style={{ margin: 0 }}>Allocation #{open}</h2><X style={{ cursor: "pointer" }} onClick={() => setOpen(null)} /></div>
          {detail && (
            <>
              <div className="row" style={{ margin: "10px 0 16px", flexWrap: "wrap" }}><Status s={detail.status} /><span className="badge b-info">{detail.trigger}</span><span className="muted small">{detail.date} · wave {detail.wave} · {detail.policy}</span></div>
              {detail.message && <div className="card row" style={{ alignItems: "flex-start", marginBottom: 14 }}><CheckCircle2 color={detail.status === "approved" ? "#4ade80" : "#fb7185"} /><span>{detail.message}</span></div>}
              <div className="grid g3" style={{ gap: 12 }}>
                <Stat v={detail.summary.shipments} l="shipments" /><Stat v={detail.summary.centres} l="centres" /><Stat v={detail.summary.transfers} l="transfers" />
                <Stat v={short(detail.summary.food)} l="food" /><Stat v={short(detail.summary.water)} l="water L" /><Stat v={short(detail.summary.med)} l="med kits" />
                <Stat v={`${fmt(detail.summary.projected_need_met_pct, 1)}%`} l="projected" />
                <Stat v={detail.outcome ? `${fmt(detail.outcome.need_met_pct, 1)}%` : "–"} l="achieved" />
                <Stat v={detail.outcome?.failed ?? detail.summary.projected_failed} l="failed deliveries" />
              </div>
              {detail.detail.transfers.length > 0 && (
                <>
                  <h4>Centre transfers</h4>
                  <table className="t"><thead><tr><th>From</th><th>To</th><th className="num">Food</th><th className="num">Min</th></tr></thead>
                    <tbody>{detail.detail.transfers.map((t, i) => <tr key={i}><td>{t.from_centre}</td><td>{t.to_centre}</td><td className="num">{fmt(t.food)}</td><td className="num">{fmt(t.minutes)}</td></tr>)}</tbody></table>
                </>
              )}
              <h4>Shipments</h4>
              <div className="table-wrap" style={{ maxHeight: 420 }}>
                <table className="t"><thead><tr><th>Centre</th><th>Taluk</th><th className="num">Food</th><th className="num">Water</th><th className="num">Med</th><th className="num">Min</th></tr></thead>
                  <tbody>{[...detail.detail.shipments].sort((a, b) => b.food - a.food).map((s, i) => (
                    <tr key={i}><td>{s.centre_id}</td><td>{s.taluk}</td><td className="num">{fmt(s.food)}</td><td className="num">{short(s.water)}</td><td className="num">{fmt(s.med, 1)}</td><td className="num">{fmt(s.minutes)}</td></tr>
                  ))}</tbody></table>
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}
