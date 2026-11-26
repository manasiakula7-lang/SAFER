import { useState } from "react";
import { Link } from "react-router-dom";
import { Send, MessageSquareWarning, GitCompareArrows, List } from "lucide-react";
import { useApp } from "../App.jsx";
import { useFetch } from "../components/ui.jsx";
import { api, fmt } from "../api.js";

const KINDS = [["", "Auto"], ["need", "Need"], ["road_block", "Road blocked"], ["road_clear", "Road cleared"], ["stock", "Stock change"]];
const KIND_LABEL = Object.fromEntries(KINDS);

export default function Reports() {
  const { event, tick, refresh, notify, geo } = useApp();
  const id = event.id;
  const [list] = useFetch(`/events/${id}/reports`, [tick]);
  const [gat] = useFetch(`/events/${id}/gat?day=0`, []);
  const [f, setF] = useState({ text: "", kind: "", taluk_id: "", people: "", days: 3, centre_id: "", food: "", water: "", med: "" });
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const tname = Object.fromEntries((gat?.taluks ?? []).map((t) => [t.taluk_id, t.taluk]));

  const submit = async () => {
    setBusy(true);
    const body = { text: f.text || null, kind: f.kind || null, taluk_id: f.taluk_id || null, days: Number(f.days) || 3 };
    if (f.people) body.people = Number(f.people);
    if (f.kind === "stock") { body.centre_id = f.centre_id; body.stock_change = [Number(f.food) || 0, Number(f.water) || 0, Number(f.med) || 0]; }
    try {
      const r = await api.post(`/events/${id}/reports`, body);
      setResult(r);
      notify("ok", `Report #${r.report_id} applied${r.new_plan ? ` · new allocation #${r.new_plan}` : ""}`);
      setF({ ...f, text: "", people: "" });
      refresh();
    } catch (e) { notify("err", e.message); } finally { setBusy(false); }
  };

  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(320px,1fr) minmax(0,1.5fr)" }}>
      <div className="grid" style={{ alignContent: "start" }}>
        <div className="card">
          <h3><MessageSquareWarning />New Report</h3>
          <textarea className="input" rows={4} value={f.text} onChange={set("text")} placeholder="e.g. 50 families stranded in Chengannur need drinking water" />
          <div className="grid g2" style={{ gap: 10 }}>
            <div><label className="f">Type</label>
              <select className="select input" value={f.kind} onChange={set("kind")}>{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
            <div><label className="f">Taluk</label>
              <select className="select input" value={f.taluk_id} onChange={set("taluk_id")}>
                <option value="">From text</option>
                {(gat?.taluks ?? []).map((t) => <option key={t.taluk_id} value={t.taluk_id}>{t.taluk} · {t.district}</option>)}
              </select></div>
            <div><label className="f">People</label><input className="input" type="number" min="0" value={f.people} onChange={set("people")} placeholder="From text" /></div>
            <div><label className="f">Days</label><input className="input" type="number" min="1" max="30" value={f.days} onChange={set("days")} /></div>
          </div>
          {f.kind === "stock" && (
            <div className="grid g2" style={{ gap: 10 }}>
              <div><label className="f">Centre</label>
                <select className="select input" value={f.centre_id} onChange={set("centre_id")}>
                  <option value="">Select</option>
                  {(geo.centres?.features ?? []).map((c) => <option key={c.properties.centre_id} value={c.properties.centre_id}>{c.properties.centre_id} · {c.properties.name}</option>)}
                </select></div>
              <div><label className="f">Food (+/−)</label><input className="input" type="number" value={f.food} onChange={set("food")} /></div>
              <div><label className="f">Water (+/−)</label><input className="input" type="number" value={f.water} onChange={set("water")} /></div>
              <div><label className="f">Medicine (+/−)</label><input className="input" type="number" value={f.med} onChange={set("med")} /></div>
            </div>
          )}
          <button className="btn" style={{ marginTop: 14 }} disabled={busy || event.status !== "active" || (!f.text && !f.kind)} onClick={submit}><Send />Submit</button>
        </div>

        {result && (
          <div className="card">
            <h3><GitCompareArrows />Reallocation<span className="right">{result.new_plan ? `allocation #${result.new_plan}` : "no plan waiting"}</span></h3>
            <div className="small muted" style={{ marginBottom: 10 }}>
              {KIND_LABEL[result.effect.kind] ?? result.effect.kind}
              {result.effect.taluk_id && ` · ${tname[result.effect.taluk_id] ?? result.effect.taluk_id}`}
              {result.effect.people ? ` · ${fmt(result.effect.people)} people` : ""}
              {result.effect.edges ? ` · road link ${result.effect.edges.join(", ")} ${result.effect.closed ? "closed" : "opened"}` : ""}
            </div>
            {result.changes ? (
              <div className="scroll">
                <table className="t">
                  <thead><tr><th>Taluk</th><th className="num">Food before</th><th className="num">After</th><th className="num">Change</th></tr></thead>
                  <tbody>
                    {result.changes.taluks.map((t) => (
                      <tr key={t.id}><td>{tname[t.id] ?? t.id}</td><td className="num">{fmt(t.before)}</td><td className="num">{fmt(t.after)}</td>
                        <td className={"num " + (t.change > 0 ? "pos" : "neg")}>{t.change > 0 ? "+" : ""}{fmt(t.change)}</td></tr>
                    ))}
                    {result.changes.taluks.length === 0 && <tr><td colSpan={4} className="muted">No change this wave</td></tr>}
                  </tbody>
                </table>
              </div>
            ) : <div className="muted small">Applied</div>}
            {result.new_plan && <Link className="btn ghost small" style={{ marginTop: 12 }} to={`/routes?plan=${result.new_plan}`}><GitCompareArrows />See route changes on the map</Link>}
          </div>
        )}
      </div>

      <div className="card">
        <h3><List />Report Log<span className="right">{list?.length ?? 0} reports</span></h3>
        <div className="table-wrap" style={{ maxHeight: 680 }}>
          <table className="t">
            <thead><tr><th>#</th><th>Time</th><th>Type</th><th>Place</th><th className="num">People</th><th>Report</th></tr></thead>
            <tbody>
              {(list ?? []).map((r) => (
                <tr key={r.id}>
                  <td>{r.id}</td>
                  <td className="muted small">{new Date(r.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}<br />wave {r.wave_index + 1}</td>
                  <td><span className={"badge " + (r.kind === "need" ? "b-pending" : r.kind === "road_clear" ? "b-approved" : r.kind === "stock" ? "b-info" : "b-rejected")}>{KIND_LABEL[r.kind] ?? r.kind}</span></td>
                  <td>{r.taluk_id ? tname[r.taluk_id] ?? r.taluk_id : r.centre_id ?? "–"}</td>
                  <td className="num">{r.people ? fmt(r.people) : "–"}</td>
                  <td className="small" style={{ maxWidth: 340 }}>{r.text || <span className="dim">—</span>}</td>
                </tr>
              ))}
              {list?.length === 0 && <tr><td colSpan={6} className="muted">No reports yet</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
