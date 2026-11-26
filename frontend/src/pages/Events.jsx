import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CalendarPlus, Upload, List, FlaskConical, Radio, History, Download, FileSpreadsheet, CloudRain, Ban, MessageSquareWarning, Boxes, X, Inbox, RotateCcw, Trash2 } from "lucide-react";
import { useApp } from "../App.jsx";
import { useFetch } from "../components/ui.jsx";
import { api, fmt, short } from "../api.js";

const FILES = [
  { key: "file", label: "Rainfall", icon: CloudRain, need: true, templates: [["rainfall_taluk.csv", "per taluk"], ["rainfall_stations.csv", "rain gauges"]], cols: "date, taluk_id, rain_mm  ·  or  ·  date, lat, lon, rain_mm" },
  { key: "roads", label: "Road closures", icon: Ban, templates: [["roads.csv", "template"]], cols: "date, wave, lat, lon, action (close/open), note" },
  { key: "reports", label: "Field reports", icon: MessageSquareWarning, templates: [["reports.csv", "template"], ["taluk_list.csv", "taluk ids"]], cols: "date, wave, kind, text, taluk_id, people, days, centre_id, food, water, med" },
  { key: "stock", label: "Centre stock", icon: Boxes, templates: [["stock.csv", "template"], ["centre_list.csv", "centre ids"]], cols: "centre_id, food, water, med" },
];

export default function Events() {
  const { events, setEventId, eventId, refresh, notify, tick } = useApp();
  const [presets] = useFetch("/presets", []);
  const [scenarios] = useFetch("/scenarios", []);
  const [policies] = useFetch("/policies", []);
  const [feed] = useFetch(eventId ? `/events/${eventId}/feed` : null, [eventId, tick]);
  const [mode, setMode] = useState("sim");
  const [scen, setScen] = useState("south_deluge");
  const [f, setF] = useState({ preset: "2018", name: "", policy: "federated", k: "", supply: 0.7, seed: 0 });
  const [files, setFiles] = useState({});
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const kHint = mode === "sim" ? scenarios?.[scen]?.people_per_unit : mode === "past" ? presets?.[f.preset]?.people_per_unit : 0.1758;
  const nameHint = mode === "sim" ? scenarios?.[scen]?.name : mode === "past" ? presets?.[f.preset]?.name : files.file?.name.replace(/\.csv$/i, "") ?? "Real flood";

  const start = async () => {
    setBusy(true);
    try {
      let ev;
      if (mode === "real") {
        if (!files.file) throw new Error("Add a rainfall file first");
        const fd = new FormData();
        for (const x of FILES) if (files[x.key]) fd.append(x.key, files[x.key]);
        fd.append("name", f.name || nameHint);
        fd.append("policy", f.policy); fd.append("supply_ratio", String(f.supply)); fd.append("seed", String(f.seed));
        if (f.k) fd.append("people_per_unit", String(f.k));
        ev = await api.upload("/events/upload", fd);
      } else {
        ev = await api.post("/events", {
          ...(mode === "sim" ? { scenario: scen } : { preset: f.preset }),
          name: f.name || null, policy: f.policy, supply_ratio: Number(f.supply), seed: Number(f.seed),
          people_per_unit: f.k ? Number(f.k) : null,
        });
      }
      setEventId(ev.id); refresh();
      notify("ok", `Event #${ev.id} started · ${ev.name}` + (ev.scheduled_items ? ` · ${ev.scheduled_items} road/report items scheduled` : ""));
      nav("/");
    } catch (e) { notify("err", e.message); } finally { setBusy(false); }
  };

  const [armed, setArmed] = useState(null);   // {id, kind}: second click confirms
  useEffect(() => { if (!armed) return undefined; const t = setTimeout(() => setArmed(null), 4000); return () => clearTimeout(t); }, [armed]);
  const act = async (e, kind) => {
    if (armed?.id !== e.id || armed?.kind !== kind) { setArmed({ id: e.id, kind }); return; }
    setArmed(null); setBusy(true);
    try {
      if (kind === "restart") {
        await api.post(`/events/${e.id}/restart`);
        setEventId(e.id); notify("ok", `Event #${e.id} restarted from day 1`);
      } else {
        await api.del(`/events/${e.id}`);
        notify("ok", `Event #${e.id} removed`);
      }
      refresh();
    } catch (err) { notify("err", err.message); } finally { setBusy(false); }
  };
  const isArmed = (e, k) => armed?.id === e.id && armed?.kind === k;

  const fdone = (feed ?? []).filter((x) => x.status !== "waiting").length;

  return (
    <>
      <div className="card">
        <h3><CalendarPlus />New Event</h3>
        <div className="tabs big-tabs">
          <button className={mode === "sim" ? "on" : ""} onClick={() => setMode("sim")}><FlaskConical size={16} />Simulated scenario</button>
          <button className={mode === "real" ? "on" : ""} onClick={() => setMode("real")}><Radio size={16} />Real event · upload data</button>
          <button className={mode === "past" ? "on" : ""} onClick={() => setMode("past")}><History size={16} />Past flood replay</button>
        </div>

        {mode === "sim" && (
          <div className="grid g2 mt" style={{ gap: 14 }}>
            {Object.entries(scenarios ?? {}).map(([k, s]) => (
              <div key={k} className={"choice" + (scen === k ? " on" : "")} onClick={() => setScen(k)}>
                <div className="row between"><b>{s.name.replace(/^Simulated:\s*/, "")}</b><span className="small muted">{s.days} days</span></div>
                <div className="small muted" style={{ margin: "6px 0 10px" }}>{s.description}</div>
                <div className="grid g3" style={{ gap: 8 }}>
                  <div className="stat"><span className="v">{short(s.peak_people)}</span><span className="l">peak people</span></div>
                  <div className="stat"><span className="v">{s.road_events}</span><span className="l">road events</span></div>
                  <div className="stat"><span className="v">{s.reports}</span><span className="l">field reports</span></div>
                </div>
                <div className="small" style={{ marginTop: 10 }}><span className="muted">Worst hit:</span> {s.worst_taluks.join(", ")}</div>
                <div className="small muted">{s.start} → {s.end} · peak {s.peak_date}</div>
                <div className="row" style={{ gap: 6, marginTop: 10, flexWrap: "wrap" }}>
                  {["rain.csv", "roads.csv", "reports.csv"].map((n) => (
                    <a key={n} className="chip-link" href={`/api/scenarios/${k}/${n}`} onClick={(e) => e.stopPropagation()}><Download size={13} />{n}</a>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        {mode === "real" && (
          <div className="grid g4 mt" style={{ gap: 14 }}>
            {FILES.map((x) => {
              const fl = files[x.key];
              return (
                <div key={x.key} className={"choice" + (fl ? " on" : "")} style={{ cursor: "default" }}>
                  <div className="row between"><span className="row" style={{ gap: 8 }}><x.icon size={17} color="#c084fc" /><b>{x.label}</b></span>
                    <span className={"badge " + (x.need ? "b-pending" : "b-superseded")}>{x.need ? "required" : "optional"}</span></div>
                  <div className="small dim" style={{ margin: "8px 0 10px", minHeight: 34 }}>{x.cols}</div>
                  {fl ? (
                    <div className="row between file-pill"><span className="row" style={{ gap: 6 }}><FileSpreadsheet size={15} />{fl.name}</span>
                      <button className="btn ghost small" onClick={() => setFiles({ ...files, [x.key]: undefined })}><X /></button></div>
                  ) : (
                    <label className="btn ghost small" style={{ width: "100%", justifyContent: "center" }}>
                      <Upload />Choose CSV
                      <input type="file" accept=".csv" hidden onChange={(e) => setFiles({ ...files, [x.key]: e.target.files?.[0] })} />
                    </label>
                  )}
                  <div className="row" style={{ gap: 6, marginTop: 10, flexWrap: "wrap" }}>
                    {x.templates.map(([n, l]) => <a key={n} className="chip-link" href={`/api/templates/${n}`}><Download size={13} />{l}</a>)}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {mode === "past" && (
          <div className="grid g3 mt" style={{ gap: 14 }}>
            {Object.entries(presets ?? {}).map(([k, p]) => (
              <div key={k} className={"choice" + (f.preset === k ? " on" : "")} onClick={() => setF({ ...f, preset: k })}>
                <b>{p.name}</b>
                <div className="small muted" style={{ marginTop: 6 }}>Observed rainfall · {k}</div>
              </div>
            ))}
          </div>
        )}

        <div className="grid mt" style={{ gridTemplateColumns: "minmax(0,2fr) repeat(4, minmax(0,1fr)) auto", gap: 12, alignItems: "end" }}>
          <div><label className="f">Name</label><input className="input" value={f.name} onChange={set("name")} placeholder={nameHint} /></div>
          <div><label className="f">Allocation policy</label>
            <select className="select input" value={f.policy} onChange={set("policy")}>
              {Object.entries(policies ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></div>
          <div><label className="f">People per severity unit</label>
            <input className="input" type="number" step="0.001" value={f.k} onChange={set("k")} placeholder={kHint != null ? String(kHint) : ""} /></div>
          <div><label className="f">Supply ratio</label>
            <input className="input" type="number" step="0.05" min="0.1" max="3" value={f.supply} onChange={set("supply")} /></div>
          <div><label className="f">Seed</label>
            <input className="input" type="number" value={f.seed} onChange={set("seed")} /></div>
          <button className="btn" disabled={busy || (mode === "real" && !files.file)} onClick={start}><CalendarPlus />{busy ? "Starting…" : "Start event"}</button>
        </div>
      </div>

      <div className="grid mt" style={{ gridTemplateColumns: "minmax(0,1.25fr) minmax(0,1fr)" }}>
        <div className="card">
          <h3><List />Events</h3>
          <div className="table-wrap" style={{ maxHeight: 420 }}>
            <table className="t">
              <thead><tr><th>#</th><th>Name</th><th>Status</th><th>Created</th><th></th></tr></thead>
              <tbody>
                {events.map((e) => (
                  <tr key={e.id} className={e.id === eventId ? "sel" : ""}>
                    <td>{e.id}</td><td>{e.name}<div className="small muted">{policies?.[e.policy] ?? e.policy}</div></td>
                    <td><span className={"badge " + (e.status === "active" ? "b-approved" : "b-superseded")}>{e.status}</span></td>
                    <td className="small muted">{new Date(e.created_at).toLocaleString()}</td>
                    <td><div className="row ev-acts">
                      {e.id !== eventId && <button className="btn ghost small" onClick={() => { setEventId(e.id); nav("/"); }}>Open</button>}
                      <button className={"btn ghost small" + (isArmed(e, "restart") ? " warn" : "")} disabled={busy} title="Restart from day 1" onClick={() => act(e, "restart")}>
                        <RotateCcw />{isArmed(e, "restart") ? "Confirm restart" : "Restart"}</button>
                      <button className={"btn ghost small danger" + (isArmed(e, "delete") ? " armed" : "")} disabled={busy} title="Remove event" onClick={() => act(e, "delete")}>
                        <Trash2 />{isArmed(e, "delete") ? "Confirm remove" : ""}</button>
                    </div></td>
                  </tr>
                ))}
                {events.length === 0 && <tr><td colSpan={5} className="muted">None</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
        <div className="card">
          <h3><Inbox />Incoming Data<span className="right">{feed?.length ? `${fdone} of ${feed.length} arrived` : "none for this event"}</span></h3>
          <div className="table-wrap" style={{ maxHeight: 420 }}>
            <table className="t">
              <thead><tr><th>Day</th><th>Wave</th><th>Type</th><th>Item</th><th>Status</th></tr></thead>
              <tbody>
                {(feed ?? []).map((x) => (
                  <tr key={x.id}>
                    <td>{x.day + 1}</td><td>{x.wave}</td>
                    <td className="small">{{ need: "Need", road_block: "Road closed", road_clear: "Road open", stock: "Stock" }[x.kind] ?? x.kind ?? "Report"}</td>
                    <td className="small">{x.text ?? (x.lat != null ? `${fmt(x.lat, 3)}, ${fmt(x.lon, 3)}` : x.taluk_id)}{x.result && <div className="small" style={{ color: "#ff4d6d" }}>{x.result}</div>}</td>
                    <td><span className={"badge " + (x.status === "applied" ? "b-approved" : x.status === "failed" ? "b-rejected" : "b-pending")}>{x.status === "waiting" ? "scheduled" : x.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}
