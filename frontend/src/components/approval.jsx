import { useState } from "react";
import { Link } from "react-router-dom";
import { KeyRound, Check, X, Inbox, RefreshCw, ShieldCheck } from "lucide-react";
import { useApp } from "../App.jsx";
import { api, fmt, short } from "../api.js";
import { Stat, Status } from "./ui.jsx";

function stored() {
  try { return localStorage.getItem("responda.approver") || ""; } catch { return ""; }
}

export default function ApprovalPanel({ compact }) {
  const { plan, event, refresh, notify } = useApp();
  const [who, setWho] = useState(stored());
  const [phrase, setPhrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [inbox, setInbox] = useState(null);
  const [last, setLast] = useState(null);

  if (!plan) {
    return (
      <div className="card">
        <h3><ShieldCheck />Approval</h3>
        {last ? <div className="row" style={{ alignItems: "flex-start" }}><Check color="#4ade80" /><span>{last}</span></div>
          : <div className="muted">{event.status === "finished" ? "Event complete." : "No allocation waiting."}</div>}
      </div>
    );
  }
  const s = plan.summary;

  const approve = async () => {
    setBusy(true);
    try {
      try { localStorage.setItem("responda.approver", who); } catch { /* ignore */ }
      const r = await api.post(`/plans/${plan.id}/approve`, { approver: who, passphrase: phrase });
      notify("ok", r.message); setLast(r.message); setPhrase(""); setInbox(null); refresh();
    } catch (e) { notify("err", e.message); refresh(); } finally { setBusy(false); }
  };
  const reject = async () => {
    setBusy(true);
    try { const r = await api.post(`/plans/${plan.id}/reject`, { approver: who || "operator" }); notify("ok", r.message); refresh(); }
    catch (e) { notify("err", e.message); } finally { setBusy(false); }
  };
  const showInbox = async () => {
    try {
      const r = await api.get("/approver/inbox");
      const mine = r.find((x) => x.plan_id === plan.id);
      setInbox(mine ? mine.passphrase : "–");
    } catch (e) { notify("err", e.message); }
  };
  const resend = async () => {
    try { await api.post(`/plans/${plan.id}/resend`); setInbox(null); notify("ok", "New passphrase issued"); } catch (e) { notify("err", e.message); }
  };

  return (
    <div className="card">
      <h3><KeyRound />Allocation #{plan.id}<span className="right"><Status s={plan.status} /></span></h3>
      <div className="row muted small" style={{ marginTop: -6, marginBottom: 12, flexWrap: "wrap" }}>
        <span>{plan.date} · Wave {plan.wave}</span><span className="badge b-info">{plan.trigger}</span><span>{plan.policy}</span>
      </div>
      <div className="grid g3" style={{ gap: 12 }}>
        <Stat v={s.shipments} l="shipments" />
        <Stat v={s.centres} l="centres" />
        <Stat v={s.transfers} l="transfers" />
        <Stat v={`${fmt(s.projected_need_met_pct, 1)}%`} l="need met (proj.)" />
        <Stat v={short(s.food)} l="food rations" />
        <Stat v={short(s.water)} l="water litres" />
      </div>
      {!compact && plan.supersedes && <div className="small dim" style={{ marginTop: 10 }}>replaces #{plan.supersedes} · <Link className="chip-link" to={`/routes?plan=${plan.id}`}>see route changes</Link></div>}
      <label className="f">Approver</label>
      <input className="input" value={who} onChange={(e) => setWho(e.target.value)} placeholder="Name" />
      <label className="f">One-time passphrase</label>
      <input className="input otp" value={phrase} onChange={(e) => setPhrase(e.target.value)} placeholder="word-word-00"
        onKeyDown={(e) => e.key === "Enter" && who && phrase && approve()} />
      <div className="row" style={{ marginTop: 12, flexWrap: "wrap" }}>
        <button className="btn" disabled={busy || !who || !phrase} onClick={approve}><Check />Approve</button>
        <button className="btn danger" disabled={busy} onClick={reject}><X />Reject</button>
        <button className="btn ghost small" onClick={showInbox} style={{ marginLeft: "auto" }}><Inbox />Approver inbox</button>
        <button className="btn ghost small" onClick={resend} title="New passphrase"><RefreshCw /></button>
      </div>
      {inbox && <div className="small" style={{ marginTop: 10 }}>Passphrase: <span className="otp" style={{ color: "#f0abfc" }}>{inbox}</span></div>}
    </div>
  );
}
