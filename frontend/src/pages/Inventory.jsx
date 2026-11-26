import { useMemo, useState } from "react";
import { Boxes, Warehouse, ArrowDownRight, ArrowUpRight } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from "recharts";
import { useApp } from "../App.jsx";
import { useFetch, Kpi, tooltipStyle, axis } from "../components/ui.jsx";
import { RES, fmt, short } from "../api.js";

export default function Inventory() {
  const { event, plan, tick } = useApp();
  const [planFull] = useFetch(plan ? `/plans/${plan.id}` : null, [plan?.id]);
  const [inv] = useFetch(`/events/${event.id}/inventory`, [tick]);
  const [res, setRes] = useState(0);
  const [district, setDistrict] = useState("");
  const [q, setQ] = useState("");

  const r = RES[res];
  const cover = useMemo(() => Object.fromEntries((inv?.centres ?? []).map((c) => [c.centre_id, c])), [inv]);
  const rows = (planFull?.detail?.inventory ?? inv?.centres?.map((c) => {
    const v = RES.map((x) => c.stock[x.key]);
    return { centre_id: c.centre_id, name: c.name, district: c.district, before: v, after: v, transfer_out: [0, 0, 0], transfer_in: [0, 0, 0], shipped: [0, 0, 0] };
  }) ?? []).filter((c) => (!district || c.district === district) && (!q || (c.name + c.centre_id).toLowerCase().includes(q.toLowerCase())));
  const districts = [...new Set((inv?.centres ?? []).map((c) => c.district))].sort();

  const tot = (k) => rows.reduce((a, c) => a + c[k][res], 0);
  const byDistrict = Object.values(rows.reduce((acc, c) => {
    acc[c.district] = acc[c.district] || { district: c.district.slice(0, 5), before: 0, after: 0 };
    acc[c.district].before += c.before[res]; acc[c.district].after += c.after[res];
    return acc;
  }, {}));

  return (
    <>
      <div className="row between" style={{ marginBottom: 16, flexWrap: "wrap" }}>
        <div className="tabs">{RES.map((x, i) => <button key={x.key} className={i === res ? "on" : ""} onClick={() => setRes(i)}>{x.label}</button>)}</div>
        <div className="row">
          <select className="select input" style={{ width: 200 }} value={district} onChange={(e) => setDistrict(e.target.value)}>
            <option value="">All districts</option>{districts.map((d) => <option key={d}>{d}</option>)}
          </select>
          <input className="input" style={{ width: 200 }} placeholder="Search centre" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>

      <div className="grid g4">
        <Kpi icon={Warehouse} value={short(tot("before"))} label="Before" sub={`${r.unit} · ${plan ? `allocation #${plan.id}` : "now"}`} />
        <Kpi icon={ArrowUpRight} value={short(tot("shipped"))} label="Shipped" sub={`${r.unit} to taluks`} />
        <Kpi icon={ArrowDownRight} value={short(tot("transfer_out"))} label="Transferred" sub={`${r.unit} between centres`} />
        <Kpi icon={Boxes} value={short(tot("after"))} label="After" sub={`${r.unit} remaining`} />
      </div>

      <div className="grid mt" style={{ gridTemplateColumns: "minmax(0,1.6fr) minmax(0,1fr)" }}>
        <div className="card">
          <h3><Boxes />Centre Stock · {r.label}<span className="right">{rows.length} centres</span></h3>
          <div className="table-wrap">
            <table className="t">
              <thead>
                <tr><th>Centre</th><th>District</th><th className="num">Before</th><th className="num">Transfer out</th><th className="num">Transfer in</th>
                  <th className="num">Shipped</th><th className="num">After</th><th>Remaining</th><th className="num">Days cover</th></tr>
              </thead>
              <tbody>
                {rows.map((c) => {
                  const b = c.before[res], a = c.after[res];
                  return (
                    <tr key={c.centre_id}>
                      <td><b>{c.centre_id}</b> <span className="muted small">{c.name}</span></td>
                      <td className="muted">{c.district}</td>
                      <td className="num">{fmt(b)}</td>
                      <td className="num neg">{c.transfer_out[res] ? "−" + fmt(c.transfer_out[res]) : "–"}</td>
                      <td className="num pos">{c.transfer_in[res] ? "+" + fmt(c.transfer_in[res]) : "–"}</td>
                      <td className="num">{c.shipped[res] ? fmt(c.shipped[res]) : "–"}</td>
                      <td className="num"><b>{fmt(a)}</b></td>
                      <td><div className="bar"><div style={{ width: `${b > 0 ? Math.min(100, (100 * a) / b) : 0}%` }} /></div></td>
                      <td className="num">{fmt(cover[c.centre_id]?.days_cover?.[r.key], 1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
        <div className="card">
          <h3><Warehouse />By District · {r.label}</h3>
          <div style={{ height: 520 }}>
            <ResponsiveContainer>
              <BarChart data={byDistrict} layout="vertical" margin={{ left: 10, right: 16 }}>
                <CartesianGrid stroke="rgba(139,92,246,.12)" horizontal={false} />
                <XAxis type="number" {...axis} tickFormatter={short} />
                <YAxis type="category" dataKey="district" {...axis} width={52} />
                <Tooltip {...tooltipStyle} formatter={(v) => fmt(v)} />
                <Legend wrapperStyle={{ color: "#a99fd6", fontSize: 12 }} />
                <Bar dataKey="before" name="Before" fill="#5b21b6" radius={[0, 6, 6, 0]} />
                <Bar dataKey="after" name="After" fill="#e040fb" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </>
  );
}
