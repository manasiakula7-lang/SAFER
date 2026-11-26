import { useEffect, useMemo, useState } from "react";
import { useSearchParams, Link } from "react-router-dom";
import { MapContainer, GeoJSON, CircleMarker, Tooltip, Pane, ZoomControl, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";
import { GitCompareArrows, Route as RouteIcon, ArrowRightLeft, Ban, Plus, Minus, Scale, History } from "lucide-react";
import { useApp } from "../App.jsx";
import { useFetch, Kpi } from "../components/ui.jsx";
import { ROAD_COL } from "../components/DrillMap.jsx";
import { fmt, short } from "../api.js";

const KERALA = [[8.15, 74.85], [12.8, 77.45]];
const COL = { new: "#1d4ed8", old: "#111827", both: "#7c3aed", reopened: "#16a34a" };
const STATUS = {
  rerouted: ["Re-routed", "b-pending"], added: ["Added", "b-approved"], dropped: ["Dropped", "b-rejected"],
  resized: ["Amount changed", "b-superseded"], same: ["Same", "b-superseded"],
};

function Fit({ bounds }) {
  const map = useMap();
  const key = bounds ? bounds.toBBoxString() : "k";
  useEffect(() => {
    map.flyToBounds(bounds && bounds.isValid() ? bounds : KERALA, { padding: [30, 30], duration: 0.6, maxZoom: 12 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, key]);
  return null;
}

const arrow = (a, b, d = 0) => (a == null && b == null ? "–" : `${a == null ? "–" : fmt(a, d)} → ${b == null ? "–" : fmt(b, d)}`);

export default function RouteChanges() {
  const { event, geo, tick } = useApp();
  const [params, setParams] = useSearchParams();
  const [list] = useFetch(`/events/${event.id}/replans`, [tick]);
  const [allRoutes, setAll] = useState(false);
  const [showSame, setShowSame] = useState(false);
  const [sel, setSel] = useState(null);
  const pid = Number(params.get("plan")) || list?.[0]?.id || null;
  const [ch, err] = useFetch(pid ? `/events/${event.id}/route-changes/${pid}?all_routes=${allRoutes}` : null, [allRoutes]);
  useEffect(() => { setSel(null); }, [pid]);

  const geomById = useMemo(() => {
    const m = {};
    for (const f of ch?.roads.features ?? []) m[f.properties.edge_id] = f.geometry.coordinates;
    return m;
  }, [ch]);
  const selRow = ch?.rows.find((r) => r.key === sel);
  const lines = (ids) => ({ type: "FeatureCollection", features: ids.filter((i) => geomById[i]).map((i) => ({ type: "Feature", geometry: { type: "LineString", coordinates: geomById[i] }, properties: {} })) });
  const bounds = useMemo(() => {
    if (!ch) return null;
    const src = selRow ? lines([...selRow.edges_before, ...selRow.edges_after]) : { type: "FeatureCollection", features: [...ch.roads.features.filter((f) => f.properties.use !== "both"), ...ch.road_changes.features.filter((f) => f.properties.on_old_route)] };
    return src.features.length ? L.geoJSON(src).getBounds() : null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ch, sel]);

  const cent = useMemo(() => Object.fromEntries((geo.centres?.features ?? []).map((c) => [c.properties.centre_id, c])), [geo]);
  const rows = (ch?.rows ?? []).filter((r) => showSame || r.status !== "same").sort((a, b) => "rerouted added dropped resized same".indexOf(a.status) - "rerouted added dropped resized same".indexOf(b.status));
  const touched = new Set((ch?.rows ?? []).filter((r) => r.status !== "same").map((r) => r.centre_id));
  const tchanges = (ch?.transfers ?? []).filter((t) => t.status !== "same");

  if (list && list.length === 0) {
    return (
      <div className="card empty">
        <div className="big" style={{ marginBottom: 8 }}>No re-plans yet</div>
        <div className="row" style={{ justifyContent: "center", gap: 10 }}>
          <Link to="/reports" className="btn ghost">Send a field report</Link>
          <Link to="/operations" className="btn ghost">Close a road</Link>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="card">
        <h3><History />Re-plans<span className="right">{list?.length ?? 0} this event</span></h3>
        <div className="replan-strip">
          {(list ?? []).map((p) => (
            <button key={p.id} className={"replan-chip" + (p.id === pid ? " on" : "")} onClick={() => setParams({ plan: String(p.id) })}>
              <div className="row between"><b>#{p.replaces} → #{p.id}</b><span className="small muted">{p.date} · W{p.wave}</span></div>
              <div className="small trig">{p.trigger}</div>
            </button>
          ))}
        </div>
      </div>

      {err && <div className="card mt" style={{ borderColor: "rgba(255,77,109,.5)" }}>{err}</div>}

      {ch && (
        <>
          <div className="grid g5 mt">
            <Kpi icon={RouteIcon} value={String(ch.counts.rerouted)} label="Re-routed" sub="same delivery, new roads" />
            <Kpi icon={Plus} value={String(ch.counts.added)} label="New deliveries" />
            <Kpi icon={Minus} value={String(ch.counts.dropped)} label="Dropped deliveries" />
            <Kpi icon={Ban} value={String(ch.newly_blocked)} label="Newly blocked links" sub={`${ch.newly_blocked_on_old_routes} were on old routes`} tone={ch.newly_blocked_on_old_routes ? "bad" : ""} />
            <Kpi icon={Scale} value={`${fmt(ch.need_met_after, 1)}%`} label="Need met (projected)" sub={`was ${fmt(ch.need_met_before, 1)}%`} tone={ch.need_met_after >= ch.need_met_before ? "good" : "bad"} />
          </div>

          <div className="grid mt" style={{ gridTemplateColumns: "minmax(0,1.7fr) minmax(0,1fr)" }}>
            <div className="card">
              <h3><GitCompareArrows />Allocation #{ch.replaces} → #{ch.plan}<span className="right">{ch.date} · wave {ch.wave} · {ch.trigger}</span></h3>
              <div className="map tall osm-map" style={{ position: "relative" }}>
                <MapContainer bounds={KERALA} zoomSnap={0.25} zoomControl={false} scrollWheelZoom style={{ height: "100%", width: "100%" }}>
                  <ZoomControl position="bottomleft" />
                  <Fit bounds={bounds} />
                  <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19}
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' />
                  {geo.taluks && <GeoJSON data={geo.taluks} interactive={false} style={{ color: "#7c3aed", weight: 1, dashArray: "4 4", fill: false, opacity: 0.6 }} />}
                  <GeoJSON key={"r" + ch.plan + allRoutes} data={ch.roads}
                    style={(f) => {
                      const u = f.properties.use;
                      const dim = selRow ? 0.25 : 1;
                      return u === "new" ? { color: COL.new, weight: 4, opacity: dim, className: "rc-new" }
                        : u === "old" ? { color: COL.old, weight: 3, opacity: 0.85 * dim, dashArray: "6 6" }
                          : { color: COL.both, weight: 2, opacity: 0.55 * dim };
                    }} />
                  <GeoJSON key={"b" + ch.plan} data={ch.road_changes}
                    style={(f) => f.properties.state === "reopened" ? { color: COL.reopened, weight: 4, opacity: 0.9 }
                      : { color: ROAD_COL.flood, weight: f.properties.on_old_route ? 7 : 4, opacity: 1, className: "rb-flood" }}
                    onEachFeature={(f, l) => l.bindTooltip(f.properties.state + (f.properties.on_old_route ? " · was on a delivery route" : ""), { sticky: true })} />
                  {selRow && <GeoJSON key={"sb" + sel} data={lines(selRow.edges_before)} style={{ color: COL.old, weight: 4, dashArray: "6 6", opacity: 0.95 }} />}
                  {selRow && <GeoJSON key={"sa" + sel} data={lines(selRow.edges_after)} style={{ color: COL.new, weight: 7, opacity: 1, className: "rc-new" }} />}
                  <Pane name="rc-centres" style={{ zIndex: 650 }}>
                    {Object.values(cent).map((c) => {
                      const id = c.properties.centre_id, on = touched.has(id) || selRow?.centre_id === id;
                      return (
                        <CircleMarker key={id} pane="rc-centres" center={[c.geometry.coordinates[1], c.geometry.coordinates[0]]} radius={on ? 7 : 4}
                          pathOptions={{ className: on ? "glow" : "", color: "#f5d0fe", weight: on ? 2 : 1, fillColor: on ? "#e879f9" : "#7c5cbf", fillOpacity: on ? 1 : 0.6 }}>
                          <Tooltip>{id} · {c.properties.name}</Tooltip>
                        </CircleMarker>
                      );
                    })}
                  </Pane>
                </MapContainer>
                <div className="map-tools">
                  <button className={"btn ghost small" + (allRoutes ? " on" : "")} onClick={() => setAll(!allRoutes)}><RouteIcon />All routes</button>
                  {sel && <button className="btn ghost small" onClick={() => setSel(null)}>Show all changes</button>}
                </div>
                <div className="map-legend legend">
                  <div><span className="ln" style={{ background: COL.new }} />New route</div>
                  <div><span className="ln ln-dash" style={{ borderColor: COL.old }} />Old route (dropped)</div>
                  <div><span className="ln" style={{ background: COL.both }} />Unchanged</div>
                  <div><span className="ln" style={{ background: ROAD_COL.flood }} />Newly blocked</div>
                  <div><span className="ln" style={{ background: COL.reopened }} />Reopened</div>
                </div>
              </div>
              {ch.approx && <div className="small dim" style={{ marginTop: 8 }}>Routes for this older plan were rebuilt from today's roads.</div>}
            </div>

            <div className="card">
              <h3><ArrowRightLeft />Changed Deliveries
                <span className="right"><label className="row" style={{ gap: 6, cursor: "pointer" }}><input type="checkbox" checked={showSame} onChange={(e) => setShowSame(e.target.checked)} />show unchanged</label></span></h3>
              <div className="table-wrap" style={{ maxHeight: 560 }}>
                <table className="t">
                  <thead><tr><th>Centre → Taluk</th><th>Change</th><th>Food</th><th>Min</th></tr></thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.key} className={"click" + (r.key === sel ? " sel" : "")} style={{ cursor: "pointer" }} onClick={() => setSel(r.key === sel ? null : r.key)}>
                        <td><b>{r.centre_id}</b> → {r.taluk}<div className="small muted">{r.district}</div></td>
                        <td><span className={"badge " + STATUS[r.status][1]}>{STATUS[r.status][0]}</span></td>
                        <td className="small">{arrow(r.before?.food, r.after?.food)}</td>
                        <td className="small">{arrow(r.before?.minutes, r.after?.minutes)}</td>
                      </tr>
                    ))}
                    {rows.length === 0 && <tr><td colSpan={4} className="muted">No delivery changed</td></tr>}
                  </tbody>
                </table>
              </div>
              {tchanges.length > 0 && (
                <>
                  <div className="nav-group" style={{ margin: "16px 0 6px" }}>Centre-to-centre transfers</div>
                  <table className="t">
                    <tbody>
                      {tchanges.map((t) => (
                        <tr key={t.key}><td><b>{t.from_centre}</b> → <b>{t.to_centre}</b></td>
                          <td><span className={"badge " + STATUS[t.status][1]}>{STATUS[t.status][0]}</span></td>
                          <td className="small">{short(t.food_after ?? t.food_before)} food</td></tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </div>
          </div>
        </>
      )}
    </>
  );
}
