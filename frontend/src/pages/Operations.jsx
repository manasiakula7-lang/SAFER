import { useMemo, useState, useCallback } from "react";
import { GeoJSON, Polyline, Tooltip } from "react-leaflet";
import { Map as MapIcon, Route as RouteIcon, Truck, Ban, ChevronRight, ChevronLeft, PenLine } from "lucide-react";
import { useApp } from "../App.jsx";
import { useFetch, Stat } from "../components/ui.jsx";
import DrillMap, { ROAD_COL } from "../components/DrillMap.jsx";
import ApprovalPanel from "../components/approval.jsx";
import { api, fmt, short } from "../api.js";

export default function Operations() {
  const { event, plan, tick, geo, refresh, notify } = useApp();
  const id = event.id;
  const day = Math.min(event.clock.day, event.clock.days - 1);
  const [gat] = useFetch(`/events/${id}/gat?day=${day}`, [tick]);
  const [roads] = useFetch(`/events/${id}/roads?day=${day}`, [tick]);
  const [planFull] = useFetch(plan ? `/plans/${plan.id}` : null, [plan?.id]);
  const [showShip, setShowShip] = useState(false);
  const [showRoads, setShowRoads] = useState(true);
  const [closeMode, setCloseMode] = useState(false);
  const [rc, setRc] = useState({ centre: "", taluk: "" });
  const [route, setRoute] = useState(null);
  const [district, setDistrict] = useState(null);
  const [taluk, setTaluk] = useState(null);
  const [editRoads, setEditRoads] = useState(false);
  const goState = () => { setDistrict(null); setTaluk(null); setEditRoads(false); setRoute(null); };
  const goDistrict = (d) => { setDistrict(d); setTaluk(null); setEditRoads(false); setRoute(null); };
  const goTaluk = (t) => { setTaluk(t); setRc((r) => ({ ...r, taluk: t })); setRoute(null); };
  const onRoad = useCallback(async (edge, blocked) => {
    try {
      const r = await api.post(`/events/${id}/roads`, { action: blocked ? "open" : "close", edge_ids: [edge] });
      notify("ok", `Road link ${edge} ${blocked ? "opened" : "closed"}${r.new_plan ? ` · new plan #${r.new_plan}` : ""}`);
      refresh();
    } catch (e) { notify("err", e.message); }
  }, [id, notify, refresh]);

  const tpos = useMemo(() => Object.fromEntries((geo.taluks?.features ?? []).map((f) => [f.properties.taluk_id, [f.properties.lat, f.properties.lon]])), [geo]);
  const tname = useMemo(() => Object.fromEntries((gat?.taluks ?? []).map((t) => [t.taluk_id, t.taluk])), [gat]);
  const cpos = useMemo(() => Object.fromEntries((geo.centres?.features ?? []).map((f) => [f.properties.centre_id, [f.geometry.coordinates[1], f.geometry.coordinates[0]]])), [geo]);
  const geoDistrict = useMemo(() => Object.fromEntries((geo.taluks?.features ?? []).map((f) => [f.properties.taluk_id, f.properties.district])), [geo]);
  const sev = gat ? Object.fromEntries(gat.taluks.map((t) => [t.taluk_id, t.severity])) : null;

  const ships = planFull?.detail?.shipments ?? [];
  const maxFood = Math.max(1, ...ships.map((s) => s.food));
  const top = [...ships].sort((a, b) => b.food - a.food).slice(0, 12);

  const check = async (centre, taluk) => {
    if (!centre || !taluk) return;
    setRc({ centre, taluk });
    try { setRoute(await api.get(`/events/${id}/route?centre_id=${centre}&taluk_id=${taluk}`)); } catch (e) { notify("err", e.message); }
  };

  const onMapClick = useCallback(async (ll) => {
    if (!closeMode) return;
    try {
      const r = await api.post(`/events/${id}/roads`, { action: "close", lat: ll.lat, lon: ll.lng });
      notify("ok", `Road link ${r.effect.edges[0]} closed${r.new_plan ? ` · new plan #${r.new_plan}` : ""}`);
      setCloseMode(false); refresh();
    } catch (e) { notify("err", e.message); }
  }, [closeMode, id, notify, refresh]);


  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.7fr) minmax(330px,1fr)" }}>
      <div className="card">
        <h3>
          {district ? <button className="btn ghost small" onClick={() => (taluk ? goDistrict(district) : goState())}><ChevronLeft />Back</button> : <MapIcon />}
          <span className={"crumb" + (district ? " link" : "")} onClick={goState}>Kerala</span>
          {district && <><ChevronRight size={15} className="muted" /><span className={"crumb" + (taluk ? " link" : "")} onClick={() => goDistrict(district)}>{district}</span></>}
          {taluk && <><ChevronRight size={15} className="muted" /><span className="crumb">{tname[taluk] ?? taluk}</span></>}
          <span className="right">
            {taluk ? <span>OpenStreetMap · live</span> : roads && <span>{roads.blocked} road links blocked</span>}
          </span>
        </h3>
        <div className="map-wrap">
          <DrillMap sev={sev} district={district} taluk={taluk} onDistrict={goDistrict} onTaluk={goTaluk}
            onCentre={(c) => check(c, taluk || rc.taluk)} selCentre={rc.centre} stateRoads={showRoads ? roads : null}
            editRoads={editRoads} onRoad={onRoad} onMapClick={!taluk && closeMode ? onMapClick : null}>
            {showShip && !taluk && ships.filter((x) => !district || geoDistrict[x.taluk_id] === district).map((s, i) => cpos[s.centre_id] && tpos[s.taluk_id] && (
              <Polyline key={i} positions={[cpos[s.centre_id], tpos[s.taluk_id]]}
                pathOptions={{ color: "#c084fc", weight: 0.8 + 4 * (s.food / maxFood), opacity: 0.55 }}>
                <Tooltip sticky>{s.centre_id} → {s.taluk} · {fmt(s.food)} food</Tooltip>
              </Polyline>
            ))}
            {route?.route_normal && <GeoJSON key={"n" + JSON.stringify(rc) + tick} data={route.route_normal} style={{ color: "#cbd5e1", weight: 2.5, dashArray: "5 6", opacity: 0.8 }} />}
            {route?.route_now && <GeoJSON key={"w" + JSON.stringify(rc) + tick} data={route.route_now} style={{ className: "route", color: "#22d3ee", weight: 4 }} />}
            {route?.blocked_links && <GeoJSON key={"b" + JSON.stringify(rc) + tick} data={route.blocked_links} style={{ className: "blocked rb-flood", color: ROAD_COL.flood, weight: 6 }} />}
          </DrillMap>
          <div className="map-tools">
            {taluk ? (
              <button className={"btn small " + (editRoads ? "danger" : "")} onClick={() => setEditRoads(!editRoads)}><PenLine />{editRoads ? "Editing roads · click a road" : "Edit roads"}</button>
            ) : (<>
              <button className={"btn small " + (showShip ? "" : "ghost")} onClick={() => setShowShip(!showShip)}><Truck />Shipments</button>
              <button className={"btn small " + (showRoads ? "" : "ghost")} onClick={() => setShowRoads(!showRoads)}><Ban />Blocked roads</button>
              <button className={"btn small " + (closeMode ? "danger" : "ghost")} onClick={() => setCloseMode(!closeMode)}><MapIcon />{closeMode ? "Click a road…" : "Close road"}</button>
            </>)}
          </div>
          {taluk ? (
            <div className="map-legend legend">
              <div><span className="ln" style={{ background: "#16a34a" }} />Open</div>
              <div><span className="ln" style={{ background: ROAD_COL.flood }} />Blocked · flood</div>
              <div><span className="ln" style={{ background: ROAD_COL.landslide }} />Blocked · landslide</div>
              <div><span className="ln ln-closed" style={{ background: ROAD_COL.closed }} />Closed by report / you</div>
              <div><span className="sw" style={{ background: "#0891b2" }} />Relief centre</div>
              <div><span className="ln" style={{ background: "#22d3ee" }} />Route today</div>
              <div><span className="ln" style={{ background: "#cbd5e1" }} />Normal route</div>
            </div>
          ) : (
            <div className="map-legend legend">
              <div><span className="sw" style={{ background: "#e879f9" }} />Relief centre</div>
              {showShip && <div><span className="ln" style={{ background: "#c084fc" }} />Shipment</div>}
              <div><span className="ln" style={{ background: ROAD_COL.flood }} />Blocked · flood</div>
              <div><span className="ln" style={{ background: ROAD_COL.landslide }} />Blocked · landslide</div>
              <div><span className="ln ln-closed" style={{ background: ROAD_COL.closed }} />Reported closure</div>
              {route && <div><span className="ln" style={{ background: "#22d3ee" }} />Route today</div>}
              <div className="small muted" style={{ marginTop: 4 }}>{district ? "Click a taluk" : "Click a district"}</div>
            </div>
          )}
        </div>
      </div>

      <div className="grid" style={{ alignContent: "start" }}>
        <ApprovalPanel />
        <div className="card">
          <h3><RouteIcon />Route Check</h3>
          <div className="grid g2" style={{ gap: 10 }}>
            <select className="select input" value={rc.centre} onChange={(e) => setRc({ ...rc, centre: e.target.value })}>
              <option value="">Centre</option>
              {(geo.centres?.features ?? []).map((f) => <option key={f.properties.centre_id} value={f.properties.centre_id}>{f.properties.centre_id} · {f.properties.district}</option>)}
            </select>
            <select className="select input" value={rc.taluk} onChange={(e) => setRc({ ...rc, taluk: e.target.value })}>
              <option value="">Taluk</option>
              {(gat?.taluks ?? []).map((t) => <option key={t.taluk_id} value={t.taluk_id}>{t.taluk}</option>)}
            </select>
          </div>
          <button className="btn small" style={{ marginTop: 10 }} disabled={!rc.centre || !rc.taluk} onClick={() => check(rc.centre, rc.taluk)}><RouteIcon />Check</button>
          {district && (
            <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 10 }}>
              {(geo.centres?.features ?? []).filter((f) => f.properties.district === district).map((f) => (
                <button key={f.properties.centre_id} className={"btn small " + (rc.centre === f.properties.centre_id ? "" : "ghost")}
                  disabled={!(taluk || rc.taluk)} onClick={() => check(f.properties.centre_id, taluk || rc.taluk)}>{f.properties.centre_id}</button>
              ))}
            </div>
          )}
          {route && (
            <div className="grid g3 mt" style={{ gap: 10 }}>
              <Stat v={route.reachable ? `${fmt(route.minutes_now)} min` : "Cut off"} l="today" />
              <Stat v={`${fmt(route.minutes_normal)} min`} l="normal" />
              <Stat v={route.rerouted ? `Yes · ${route.blocked_on_normal_route}` : "No"} l="rerouted · links blocked" />
            </div>
          )}
        </div>
        <div className="card">
          <h3><Truck />Largest Shipments<span className="right">{ships.length} total</span></h3>
          <div className="scroll">
            <table className="t">
              <thead><tr><th>Centre</th><th>Taluk</th><th className="num">Food</th><th className="num">Min</th></tr></thead>
              <tbody>
                {top.map((s, i) => (
                  <tr key={i} className={"click" + (rc.centre === s.centre_id && rc.taluk === s.taluk_id ? " sel" : "")} onClick={() => check(s.centre_id, s.taluk_id)}>
                    <td>{s.centre_id}</td><td>{tname[s.taluk_id] ?? s.taluk}</td><td className="num">{short(s.food)}</td><td className="num">{fmt(s.minutes)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
