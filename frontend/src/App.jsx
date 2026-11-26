import { Component, createContext, useCallback, useContext, useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation, Navigate } from "react-router-dom";
import {
  LayoutDashboard, Workflow, Route as RouteIcon, Map as MapIcon, Boxes, MessageSquareWarning, Network, ListChecks, BarChart3, CalendarRange, CalendarClock,
} from "lucide-react";
import { api } from "./api.js";
import Dashboard from "./pages/Dashboard.jsx";
import Pipeline from "./pages/Pipeline.jsx";
import Operations from "./pages/Operations.jsx";
import Inventory from "./pages/Inventory.jsx";
import Reports from "./pages/Reports.jsx";
import Gat from "./pages/Gat.jsx";
import Decisions from "./pages/Decisions.jsx";
import Metrics from "./pages/Metrics.jsx";
import Events from "./pages/Events.jsx";
import RouteChanges from "./pages/RouteChanges.jsx";
import { Toast } from "./components/ui.jsx";
import { Backdrop, SideArt } from "./components/ambient.jsx";

const Ctx = createContext(null);
export const useApp = () => useContext(Ctx);

const NAV = [
  ["Overview", [["/", "Dashboard", LayoutDashboard], ["/pipeline", "Integrated Pipeline", Workflow]]],
  ["Operations", [["/operations", "Operations", MapIcon], ["/routes", "Route Changes", RouteIcon], ["/inventory", "Inventory", Boxes], ["/reports", "Reports", MessageSquareWarning]]],
  ["Analysis", [["/gat", "Risk Network", Network], ["/decisions", "Decisions", ListChecks], ["/metrics", "Metrics", BarChart3]]],
  ["Setup", [["/events", "Events", CalendarRange]]],
];

const TITLES = {
  "/": ["Kerala Disaster Response", "Dashboard", "Real-Time Resource Allocation • Powered by Fed-GAT-MARL"],
  "/pipeline": ["Integrated", "Pipeline", "GAT → MARL → Federated Learning → Dynamic Reallocation"],
  "/operations": ["Allocation", "Operations", "Live map • Road blocks • Approval"],
  "/routes": ["Route", "Changes", "Before and after every dynamic reallocation"],
  "/inventory": ["Centre", "Inventory", "Stock before and after allocation"],
  "/reports": ["Field", "Reports", "Continuous reports • Dynamic reallocation"],
  "/gat": ["Risk", "Network", "Graph Attention Network (GAT) • How flood risk links areas • District timeline"],
  "/decisions": ["Allocation", "Decisions", "Every plan and its approval"],
  "/metrics": ["Performance", "Metrics", "Need met • Fairness • Model results"],
  "/events": ["Flood", "Events", "Start or switch a flood event"],
};

function readStored() {
  try { return Number(localStorage.getItem("responda.event")) || null; } catch { return null; }
}

export default function App() {
  const [online, setOnline] = useState(null);
  const [events, setEvents] = useState([]);
  const [eventId, setEventIdState] = useState(readStored());
  const [event, setEvent] = useState(null);
  const [plan, setPlan] = useState(null);
  const [tick, setTick] = useState(0);
  const [toast, setToast] = useState(null);
  const [geo, setGeo] = useState({ taluks: null, centres: null });
  const loc = useLocation();

  const setEventId = (id) => {
    setEventIdState(id);
    try { localStorage.setItem("responda.event", String(id)); } catch { /* ignore */ }
  };
  const notify = useCallback((kind, text) => { setToast({ kind, text, at: Date.now() }); }, []);
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    Promise.all([api.get("/geo/taluks"), api.get("/geo/centres")]).then(([taluks, centres]) => setGeo({ taluks, centres })).catch(() => {});
  }, []);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        await api.get("/health");
        const evs = await api.get("/events");
        if (!alive) return;
        setOnline(true); setEvents(evs);
        let id = eventId;
        if (!id || !evs.find((e) => e.id === id)) {
          id = evs.find((e) => e.status === "active")?.id ?? evs[0]?.id ?? null;
          if (id) setEventId(id);
        }
        if (id) {
          const [ev, pl] = await Promise.all([api.get(`/events/${id}`), api.get(`/events/${id}/plan`).catch(() => null)]);
          if (!alive) return;
          setEvent(ev); setPlan(pl);
        } else { setEvent(null); setPlan(null); }
      } catch {
        if (alive) setOnline(false);
      }
    };
    load();
    const t = setInterval(load, 10000);
    return () => { alive = false; clearInterval(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId, tick]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.kind === "ok" ? 6000 : 8000);
    return () => clearTimeout(t);
  }, [toast]);

  const title = TITLES[loc.pathname] || TITLES["/"];
  const c = event?.clock;
  const ctx = { online, events, eventId, setEventId, event, plan, tick, refresh, notify, geo };

  return (
    <Ctx.Provider value={ctx}>
      <div className="app">
        <Backdrop />
        <aside className="sidebar">
          <div className="brand">
            <img src="/logo.svg" alt="" />
            <div className="name">SAFER</div>
            <div className="tag">Smart Allocation For<br />Emergency Relief</div>
          </div>
          <nav className="nav">
            {NAV.map(([group, items]) => (
              <div key={group}>
                <div className="nav-group">{group}</div>
                {items.map(([to, label, Icon]) => (
                  <NavLink key={to} to={to} end={to === "/"}><Icon />{label}</NavLink>
                ))}
              </div>
            ))}
          </nav>
          <SideArt />
          <div className="status-pill">
            <span className={"dot" + (online === false ? " off" : online === null ? " wait" : "")} />
            {online === false ? "System Offline" : "System Online"}
          </div>
        </aside>

        <main className="main">
          <div className="header">
            <div>
              <h1>{title[0]} <span className="accent">{title[1]}</span></h1>
              <div className="sub">{title[2]}</div>
            </div>
            <div className="header-right">
              <div className="chip-box">
                <span className={"dot" + (event?.status === "active" ? "" : " wait")} />
                {event?.status === "active" ? "Live" : event ? "Finished" : "No event"}
              </div>
              {events.length > 0 && (
                <div className="chip-box">
                  <select value={eventId ?? ""} onChange={(e) => setEventId(Number(e.target.value))}>
                    {events.map((e) => <option key={e.id} value={e.id}>#{e.id} {e.name}</option>)}
                  </select>
                </div>
              )}
              {c && (
                <div className="chip-box">
                  <CalendarClock size={17} color="#c084fc" />
                  {new Date(c.date + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}
                  <span className="muted">Day {Math.min(c.day + 1, c.days)}/{c.days} · Wave {c.finished ? "–" : c.wave + 1}/{c.waves_per_day}</span>
                </div>
              )}
            </div>
          </div>

          {online === false && <div className="card" style={{ marginBottom: 18, borderColor: "rgba(255,77,109,.5)" }}>Backend not reachable on port 8100.</div>}

          <ErrorBoundary key={loc.pathname}>
          <div className="page-anim" key={loc.pathname}>
          <Routes>
            <Route path="/" element={<Gate><Dashboard /></Gate>} />
            <Route path="/pipeline" element={<Gate><Pipeline /></Gate>} />
            <Route path="/operations" element={<Gate><Operations /></Gate>} />
            <Route path="/routes" element={<Gate><RouteChanges /></Gate>} />
            <Route path="/inventory" element={<Gate><Inventory /></Gate>} />
            <Route path="/reports" element={<Gate><Reports /></Gate>} />
            <Route path="/gat" element={<Gate><Gat /></Gate>} />
            <Route path="/decisions" element={<Gate><Decisions /></Gate>} />
            <Route path="/metrics" element={<Gate><Metrics /></Gate>} />
            <Route path="/events" element={<Events />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
          </div>
          </ErrorBoundary>
        </main>
        {toast && <Toast {...toast} onClose={() => setToast(null)} />}
      </div>
    </Ctx.Provider>
  );
}

function Gate({ children }) {
  const { event, online, events } = useApp();
  if (online && events.length === 0) {
    return (
      <div className="card empty">
        <div className="big" style={{ marginBottom: 10 }}>No flood event</div>
        <NavLink to="/events" className="btn">Start an event</NavLink>
      </div>
    );
  }
  if (!event) return <div className="card empty">Loading…</div>;
  return children;
}

class ErrorBoundary extends Component {
  constructor(p) { super(p); this.state = { err: null }; }
  static getDerivedStateFromError(err) { return { err }; }
  render() {
    if (this.state.err) {
      return (
        <div className="card empty">
          <div className="big" style={{ marginBottom: 8 }}>This page could not load</div>
          <div className="muted small" style={{ marginBottom: 14 }}>{String(this.state.err.message || this.state.err)}</div>
          <button className="btn" onClick={() => window.location.reload()}>Reload</button>
        </div>
      );
    }
    return this.props.children;
  }
}
