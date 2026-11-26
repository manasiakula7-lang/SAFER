import { CountUp } from "./ambient.jsx";
import { useEffect, useState } from "react";
import { MapContainer, GeoJSON, CircleMarker, Tooltip, Pane, useMap } from "react-leaflet";
import { CheckCircle2, XCircle, X } from "lucide-react";
import { api, sevColor, fmt } from "../api.js";
import { useApp } from "../App.jsx";

export function useFetch(path, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    if (!path) { setData(null); return undefined; }
    api.get(path).then((d) => alive && (setData(d), setError(null))).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  return [data, error];
}

export function Toast({ kind, text, onClose }) {
  return (
    <div className={"toast " + (kind === "ok" ? "ok" : "err")}>
      {kind === "ok" ? <CheckCircle2 color="#4ade80" /> : <XCircle color="#fb7185" />}
      <div style={{ flex: 1 }}>{text}</div>
      <X size={16} style={{ cursor: "pointer", opacity: 0.7 }} onClick={onClose} />
    </div>
  );
}

export function Kpi({ icon: Icon, value, label, sub, tone }) {
  return (
    <div className="card kpi">
      <div className="ic"><Icon /></div>
      <div>
        <div className="v"><CountUp value={value} /></div>
        <div className="l">{label}</div>
        {sub && <div className={"s " + (tone || "")}>{sub}</div>}
      </div>
    </div>
  );
}

export function Status({ s }) {
  return <span className={"badge b-" + s}>{s}</span>;
}

export function Stat({ v, l }) {
  return <div className="stat"><span className="v">{v}</span><span className="l">{l}</span></div>;
}

const KERALA = [[8.15, 74.85], [12.8, 77.45]];

function FitKerala() {
  const map = useMap();
  useEffect(() => { map.fitBounds(KERALA, { padding: [6, 6] }); }, [map]);
  return null;
}

/** Kerala taluk map without base tiles (dark glass look). sev: {taluk_id: value}. */
export function KeralaMap({ sev, maxSev, label, onTaluk, selected, tall, children, centres = true, onMapClick }) {
  const { geo } = useApp();
  const key = JSON.stringify([sev ? Object.values(sev).slice(0, 63).map((v) => Math.round(v * 1000)) : 0, selected, maxSev]);
  // colour by position between today's lowest and highest value, so differences stay visible on peak days
  const vals = sev ? Object.values(sev) : [];
  const lo = vals.length ? Math.min(...vals) : 0;
  const hi = maxSev ?? (vals.length ? Math.max(...vals) : 1);
  return (
    <div className={"map" + (tall ? " tall" : "")}>
      <MapContainer bounds={KERALA} zoomSnap={0.25} zoomControl scrollWheelZoom style={{ height: "100%", width: "100%" }}>
        <FitKerala />
        {onMapClick && <ClickCatcher onClick={onMapClick} />}
        {geo.taluks && (
          <GeoJSON
            key={key}
            data={geo.taluks}
            style={(f) => {
              const id = f.properties.taluk_id;
              const v = sev ? sev[id] ?? 0 : 0.35;
              return {
                className: "taluk", color: id === selected ? "#f5d0fe" : "#a78bfa", weight: id === selected ? 2.4 : 0.8,
                fillColor: sevColor(hi > lo ? (v - lo) / (hi - lo) : 0.5, 1), fillOpacity: 0.8,
              };
            }}
            onEachFeature={(f, layer) => {
              const p = f.properties;
              const v = sev ? sev[p.taluk_id] : null;
              layer.bindTooltip(`<b>${p.taluk}</b><br/>${p.district}${v != null ? `<br/>${label || "Severity"}: ${fmt(v, label ? 0 : 3)}` : ""}`, { sticky: true });
              if (onTaluk) layer.on("click", () => onTaluk(p.taluk_id));
            }}
          />
        )}
        <Pane name="centres" style={{ zIndex: 650 }}>
        {centres && geo.centres && geo.centres.features.map((c) => (
          <CircleMarker key={c.properties.centre_id} pane="centres" center={[c.geometry.coordinates[1], c.geometry.coordinates[0]]} radius={4.5}
            pathOptions={{ className: "glow", color: "#f5d0fe", weight: 1.5, fillColor: "#e879f9", fillOpacity: 1 }}>
            <Tooltip>{c.properties.centre_id} · {c.properties.name}</Tooltip>
          </CircleMarker>
        ))}
        </Pane>
        {children}
      </MapContainer>
    </div>
  );
}

function ClickCatcher({ onClick }) {
  const map = useMap();
  useEffect(() => {
    const h = (e) => onClick(e.latlng);
    map.on("click", h);
    return () => { map.off("click", h); };
  }, [map, onClick]);
  return null;
}

export function SideArt() {
  return (
    <svg className="side-art" viewBox="0 0 240 120" preserveAspectRatio="xMidYMax slice">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#1a0b45" stopOpacity="0" /><stop offset="1" stopColor="#3b1a7a" /></linearGradient>
        <linearGradient id="water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5b2bb5" stopOpacity=".7" /><stop offset="1" stopColor="#12083a" /></linearGradient>
      </defs>
      <rect width="240" height="120" fill="url(#sky)" />
      <g fill="#120838" opacity=".95">
        <path d="M40 92 C42 70 44 55 47 38" stroke="#120838" strokeWidth="3" fill="none" />
        <path d="M47 38 c-12-6-24-2-30 6 c10-4 20-4 30-6z M47 38 c10-10 24-10 32-4 c-12-1-22 0-32 4z M47 38 c-4-12-14-18-24-18 c8 4 16 10 24 18z M47 38 c6-12 16-16 26-14 c-10 3-18 8-26 14z" />
        <path d="M190 92 C188 74 186 60 182 46" stroke="#120838" strokeWidth="3" fill="none" />
        <path d="M182 46 c-12-6-22-2-28 6 c10-4 19-4 28-6z M182 46 c10-9 22-9 30-3 c-11-1-20 0-30 3z M182 46 c-3-11-12-16-21-16 c7 4 14 9 21 16z" />
        <path d="M110 92 v-16 l18 -12 l18 12 v16z" />
        <rect x="0" y="90" width="240" height="4" />
      </g>
      <rect y="94" width="240" height="26" fill="url(#water)" />
      <g stroke="#a78bfa" strokeOpacity=".25" strokeWidth="1"><line x1="20" y1="102" x2="70" y2="102" /><line x1="120" y1="108" x2="190" y2="108" /><line x1="60" y1="114" x2="110" y2="114" /></g>
    </svg>
  );
}

export const tooltipStyle = {
  contentStyle: { background: "#1a0f42", border: "1px solid rgba(168,85,247,.5)", borderRadius: 10, color: "#efeaff" },
  labelStyle: { color: "#c4b5fd" },
  itemStyle: { color: "#efeaff" },
};
export const axis = { stroke: "#6f66a0", tick: { fill: "#a99fd6", fontSize: 11 } };
