import { useEffect, useMemo } from "react";
import { MapContainer, GeoJSON, CircleMarker, Tooltip, TileLayer, ZoomControl, Pane, useMap } from "react-leaflet";
import L from "leaflet";
import { sevColor, fmt } from "../api.js";
import { useApp } from "../App.jsx";
import { useFetch } from "./ui.jsx";

const KERALA = [[8.17, 74.85], [12.8, 77.42]];

function FitTo({ bounds }) {
  const map = useMap();
  const key = JSON.stringify(bounds);
  useEffect(() => {
    if (bounds) map.flyToBounds(bounds, { padding: [16, 16], duration: 0.6 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, key]);
  return null;
}

function ClickCatcher({ onClick }) {
  const map = useMap();
  useEffect(() => {
    if (!onClick) return undefined;
    const h = (e) => onClick(e.latlng);
    map.on("click", h);
    return () => { map.off("click", h); };
  }, [map, onClick]);
  return null;
}

export const ROAD_COL = { flood: "#ff1a1a", landslide: "#ffcc00", closed: "#8b0000" };

const ROAD_STYLE = {
  open: { color: "#16a34a", weight: 3, opacity: 0.7 },
  reopened: { color: "#16a34a", weight: 5, opacity: 0.95, dashArray: "2 6" },
  flood: { color: ROAD_COL.flood, weight: 6, opacity: 1, className: "rb-flood" },
  landslide: { color: ROAD_COL.landslide, weight: 6, opacity: 1, className: "rb-slide" },
  "reported closed": { color: ROAD_COL.closed, weight: 7, opacity: 1, dashArray: "8 6", className: "rb-closed" },
};

/**
 * Kerala -> district -> taluk drill-down.
 * Kerala and district levels draw taluk polygons (no tiles); the taluk level opens live OpenStreetMap
 * with every main road in the taluk coloured by today's state.
 */
export default function DrillMap({ sev, district, taluk, onDistrict, onTaluk, onCentre, selCentre, stateRoads, editRoads, onRoad, onMapClick, children }) {
  const { geo, event, tick } = useApp();
  const day = Math.min(event.clock.day, event.clock.days - 1);
  const [troads] = useFetch(taluk ? `/events/${event.id}/roads/taluk/${taluk}?day=${day}` : null, [tick, taluk]);

  const feats = geo.taluks?.features ?? [];
  const dFeats = useMemo(() => (district ? { type: "FeatureCollection", features: feats.filter((f) => f.properties.district === district) } : null), [feats, district]);
  const tFeat = useMemo(() => (taluk ? feats.find((f) => f.properties.taluk_id === taluk) : null), [feats, taluk]);
  const bounds = useMemo(() => {
    if (tFeat) return L.geoJSON(tFeat).getBounds();
    if (dFeats?.features.length) return L.geoJSON(dFeats).getBounds();
    return KERALA;
  }, [tFeat, dFeats]);

  const vals = sev ? Object.values(sev) : [];
  const lo = vals.length ? Math.min(...vals) : 0, hi = vals.length ? Math.max(...vals) : 1;
  const col = (id) => sevColor(sev && hi > lo ? ((sev[id] ?? 0) - lo) / (hi - lo) : 0.5, 1);
  const centres = (geo.centres?.features ?? []).filter((c) => !district || c.properties.district === district);
  const level = taluk ? "taluk" : district ? "district" : "state";
  const dTaluks = new Set((dFeats?.features ?? []).map((f) => f.properties.taluk_id));
  const roadsHere = stateRoads && district ? { ...stateRoads, features: stateRoads.features.filter((f) => dTaluks.has(f.properties.taluk_id)) } : stateRoads;

  return (
    <div className={"map tall" + (level === "taluk" ? " osm-map" : "")}>
      <MapContainer bounds={KERALA} zoomSnap={0.25} zoomControl={false} scrollWheelZoom style={{ height: "100%", width: "100%" }}>
        <ZoomControl position="bottomleft" />
        <FitTo bounds={bounds} />
        <ClickCatcher onClick={onMapClick} />
        {level === "taluk" && (
          <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19}
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' />
        )}

        {level === "state" && geo.taluks && (
          <GeoJSON key={"s" + JSON.stringify(vals.slice(0, 63).map((v) => Math.round(v * 1000)))} data={geo.taluks}
            style={(f) => ({ className: "taluk", color: "#a78bfa", weight: 0.8, fillColor: col(f.properties.taluk_id), fillOpacity: 0.8 })}
            onEachFeature={(f, layer) => {
              const p = f.properties;
              layer.bindTooltip(`<b>${p.district}</b><br/>${p.taluk}${sev ? `<br/>Severity: ${fmt(sev[p.taluk_id], 3)}` : ""}`, { sticky: true });
              layer.on("click", (e) => { L.DomEvent.stopPropagation(e); onDistrict(p.district); });
              layer.on("mouseover", () => layer.setStyle({ weight: 2.2, color: "#f5d0fe" }));
              layer.on("mouseout", () => layer.setStyle({ weight: 0.8, color: "#a78bfa" }));
            }} />
        )}

        {level === "district" && dFeats && (
          <GeoJSON key={"d" + district + JSON.stringify(vals.slice(0, 63).map((v) => Math.round(v * 1000)))} data={dFeats}
            style={(f) => ({ className: "taluk", color: "#f5d0fe", weight: 1.6, fillColor: col(f.properties.taluk_id), fillOpacity: 0.85 })}
            onEachFeature={(f, layer) => {
              const p = f.properties;
              layer.bindTooltip(`<b>${p.taluk}</b>${sev ? `<br/>${fmt(sev[p.taluk_id], 3)}` : ""}`, { permanent: true, direction: "center", className: "tlabel" });
              layer.on("click", (e) => { L.DomEvent.stopPropagation(e); onTaluk(p.taluk_id); });
              layer.on("mouseover", () => layer.setStyle({ weight: 3, color: "#ffffff" }));
              layer.on("mouseout", () => layer.setStyle({ weight: 1.6, color: "#f5d0fe" }));
            }} />
        )}

        {level === "taluk" && tFeat && (
          <GeoJSON key={"t" + taluk} data={tFeat} interactive={false}
            style={{ color: "#7c3aed", weight: 3, dashArray: "8 6", fill: true, fillColor: "#7c3aed", fillOpacity: 0.06 }} />
        )}
        {level === "taluk" && troads && (
          <GeoJSON key={"r" + taluk + tick + editRoads + JSON.stringify(troads.features.map((f) => f.properties.state[0]))} data={troads}
            style={(f) => { const st = ROAD_STYLE[f.properties.state] ?? ROAD_STYLE.open; return { ...st, className: [st.className, editRoads ? "road-edit" : ""].join(" ").trim() }; }}
            onEachFeature={(f, layer) => {
              const p = f.properties;
              layer.bindTooltip(`${p.road_type} road · <b>${p.state}</b>${p.slow > 1.05 ? `<br/>travel ×${p.slow}` : ""}${editRoads ? `<br/><i>click to ${p.blocked ? "open" : "close"}</i>` : ""}`, { sticky: true });
              layer.on("click", (e) => { L.DomEvent.stopPropagation(e); if (editRoads) onRoad(p.edge_id, p.blocked); });
            }} />
        )}

        {level !== "taluk" && roadsHere && (
          <GeoJSON key={"b" + district + tick + roadsHere.features.length} data={roadsHere} interactive={false}
            style={(f) => ({ className: "blocked " + (f.properties.reason === "landslide" ? "rb-slide" : f.properties.reason === "reported closed" ? "rb-closed" : "rb-flood"),
              weight: f.properties.reason === "reported closed" ? 4.5 : 2.6, opacity: 1,
              color: f.properties.reason === "landslide" ? ROAD_COL.landslide : f.properties.reason === "reported closed" ? ROAD_COL.closed : ROAD_COL.flood,
              dashArray: f.properties.reason === "reported closed" ? "6 4" : null })} />
        )}

        <Pane name="centres" style={{ zIndex: 650 }}>
        {(level === "state" ? geo.centres?.features ?? [] : centres).map((c) => {
          const p = c.properties, on = p.centre_id === selCentre;
          return (
            <CircleMarker key={p.centre_id} pane="centres" center={[c.geometry.coordinates[1], c.geometry.coordinates[0]]} radius={level === "state" ? 4.5 : on ? 10 : 8}
              pathOptions={{ className: "glow", color: on ? "#ffffff" : "#f5d0fe", weight: on ? 3 : 1.5, fillColor: level === "taluk" ? "#0891b2" : "#e879f9", fillOpacity: 1 }}
              eventHandlers={{ click: (e) => { L.DomEvent.stopPropagation(e); if (onCentre && level !== "state") onCentre(p.centre_id); } }}>
              <Tooltip permanent={level !== "state"} direction="top" offset={[0, -8]} className={level !== "state" ? "clabel" : ""}>
                {level === "state" ? `${p.centre_id} · ${p.name}` : p.centre_id}
              </Tooltip>
            </CircleMarker>
          );
        })}
        </Pane>
        {children}
      </MapContainer>
    </div>
  );
}
