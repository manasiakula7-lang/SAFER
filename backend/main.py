"""SAFER (Smart Allocation For Emergency Relief) API.

Run from the Responda folder:  uvicorn backend.main:app --port 8100
(or: python -m backend)        Docs: http://localhost:8100/docs
"""
import io
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd  # noqa: E402
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
import engine  # noqa: E402  (loads torch before scipy)
import otp  # noqa: E402
from sqlalchemy import text  # noqa: E402
from db import Action, Event, Feed, Plan, Report, make_session  # noqa: E402

log = logging.getLogger("responda")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# ---------------- request bodies ----------------
class NewEvent(BaseModel):
    name: str | None = None
    preset: str | None = Field(None, description="2018, 2019 or 2024")
    scenario: str | None = Field(None, description="a simulated scenario key (see /api/scenarios)")
    rain: list[tuple[str, str, float]] | None = Field(None, description="[[date, taluk_id, rain_mm], ...]")
    stations: list[tuple[str, float, float, float]] | None = Field(None, description="[[date, lat, lon, rain_mm], ...]")
    people_per_unit: float | None = None
    supply_ratio: float = Field(0.7, gt=0, le=3)
    seed: int = 0
    policy: str = "federated"


class Approve(BaseModel):
    approver: str = Field(..., min_length=1, max_length=80)
    passphrase: str


class Reject(BaseModel):
    approver: str = Field(..., min_length=1, max_length=80)
    reason: str | None = None


class NewReport(BaseModel):
    text: str | None = None
    kind: str | None = Field(None, description="need | road_block | road_clear | stock (read from text if empty)")
    taluk_id: str | None = None
    centre_id: str | None = None
    lat: float | None = None
    lon: float | None = None
    people: int | None = Field(None, ge=0, le=2_000_000)
    days: int = Field(3, ge=1, le=30)
    stock_change: tuple[float, float, float] | None = Field(None, description="food, water, med added (+) or lost (-)")


class RoadChange(BaseModel):
    action: str = Field(..., pattern="^(close|open)$")
    edge_ids: list[int] | None = None
    lat: float | None = None
    lon: float | None = None


class RainUpdate(BaseModel):
    rain: list[tuple[str, str, float]] | None = None
    stations: list[tuple[str, float, float, float]] | None = None


# ---------------- app ----------------
def create_app(db_url=None):
    app = FastAPI(title="SAFER · Smart Allocation For Emergency Relief", version="2.0")
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS, allow_methods=["*"], allow_headers=["*"])
    Session = make_session(db_url or config.DB_URL)
    M = engine.Models()
    lives: dict[int, engine.Live] = {}
    jobs: dict[int, dict] = {}   # method comparison per event

    def db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    # ---------- helpers ----------
    def get_event(s, eid):
        ev = s.get(Event, eid)
        if not ev:
            raise HTTPException(404, "event not found")
        return ev

    def get_live(s, ev):
        if ev.id not in lives:
            live = engine.Live(M, ev)
            for a in s.query(Action).filter_by(event_id=ev.id).order_by(Action.id):
                live.mutate(a.kind, a.payload)
            lives[ev.id] = live
        return lives[ev.id]

    def record(s, ev, live, kind, payload):
        live.mutate(kind, payload)
        s.add(Action(event_id=ev.id, kind=kind, payload=payload))

    def pending_plan(s, ev):
        return s.query(Plan).filter(Plan.event_id == ev.id, Plan.status == "pending").order_by(Plan.id.desc()).first()

    def new_plan(s, ev, live, trigger="scheduled", supersedes=None):
        res = live.propose()
        if res is None:
            ev.status = "finished"
            return None
        summary, detail, arrays = res
        c = live.clock()
        detail["routes"], detail["blocked"] = live.ship_routes(detail["shipments"], c["day"])
        phrase, salt, h = otp.make()
        p = Plan(event_id=ev.id, step_i=c["step"], day=c["day"], wave=c["wave"], date=c["date"], policy=ev.policy,
                 trigger=trigger, supersedes=supersedes, summary=summary, detail=detail, arrays=arrays,
                 otp_hash=h, otp_salt=salt, otp_plain=phrase if config.DEMO_INBOX else None,
                 otp_expires=datetime.now(timezone.utc) + timedelta(minutes=config.OTP_MINUTES))
        s.add(p); s.flush()
        log.warning("APPROVAL NEEDED  plan %s  event %s  %s wave %s  passphrase: %s", p.id, ev.id, c["date"], c["wave"] + 1, phrase)
        return p

    def plan_diff(old, new):
        def by(detail, key):
            out = {}
            for x in detail["shipments"]:
                out[x[key]] = out.get(x[key], 0) + x["food"]
            return out
        ch = {}
        for key in ("taluk_id", "centre_id"):
            a, b = by(old.detail, key), by(new.detail, key)
            rows = [dict(id=k, before=round(a.get(k, 0), 1), after=round(b.get(k, 0), 1), change=round(b.get(k, 0) - a.get(k, 0), 1))
                    for k in sorted(set(a) | set(b))]
            ch[key.split("_")[0] + "s"] = [r for r in rows if abs(r["change"]) > max(1.0, 0.01 * max(r["before"], r["after"]))]
        ch["summary_before"], ch["summary_after"] = old.summary, new.summary
        return ch

    def replan(s, ev, live, trigger):
        """State changed: replace the pending plan (if any) with a fresh one and report what moved."""
        old = pending_plan(s, ev)
        if old is None:
            return None, None
        old.status = "superseded"; old.otp_plain = None; old.decided_at = datetime.now(timezone.utc)
        new = new_plan(s, ev, live, trigger=trigger, supersedes=old.id)
        return new, (plan_diff(old, new) if new else None)

    def plan_out(p, full=True):
        d = dict(id=p.id, event_id=p.event_id, status=p.status, date=p.date, day=p.day, wave=p.wave + 1,
                 policy=engine.POLICIES.get(p.policy, p.policy), trigger=p.trigger, supersedes=p.supersedes,
                 created_at=p.created_at, decided_at=p.decided_at, approver=p.approver, message=p.message,
                 summary=p.summary, outcome=p.outcome, passphrase_expires=p.otp_expires, attempts=p.attempts)
        if full:
            d["detail"] = {k: v for k, v in p.detail.items() if k not in ("routes", "blocked")}
        return d

    def event_out(ev, live):
        return dict(id=ev.id, name=ev.name, created_at=ev.created_at, status=ev.status, policy=ev.policy,
                    policy_name=engine.POLICIES.get(ev.policy), people_per_unit=ev.people_per_unit,
                    supply_ratio=ev.supply_ratio, seed=ev.seed, clock=live.clock())

    def rain_rows(rain, stations):
        if rain:
            rows = [[str(d)[:10], t, float(v)] for d, t, v in rain]
        elif stations:
            st = pd.DataFrame(stations, columns=["date", "lat", "lon", "rain_mm"])
            st["date"] = st.date.astype(str).str[:10]
            import predict  # models/gat
            rows = predict.rain_from_stations(st[st.rain_mm >= 0]).values.tolist()
        else:
            raise HTTPException(422, "give rain (date, taluk_id, rain_mm) or stations (date, lat, lon, rain_mm)")
        bad = sorted({t for _, t, _ in rows if t not in M.tix})
        if bad:
            raise HTTPException(422, f"unknown taluk ids: {bad[:5]}")
        return rows

    def apply_report(s, ev, live, body: NewReport):
        """Apply one field report (typed, uploaded or scheduled) to the event state. Raises HTTPException."""
        parsed = engine.parse_text(M, body.text) if body.text else {}
        kind = body.kind or parsed.get("kind") or "need"
        taluk = body.taluk_id or parsed.get("taluk_id")
        if not taluk and body.lat is not None and body.lon is not None:
            taluk = M.taluk_at(body.lat, body.lon)
        if not taluk and parsed.get("district"):
            ix = [i for i, d in enumerate(M.geo.district) if d == parsed["district"]]
            taluk = M.geo.tids[max(ix, key=lambda i: live.env.sev[live.day, i])]
        if taluk and taluk not in M.tix:
            raise HTTPException(422, "unknown taluk_id")
        day = live.day
        effect = dict(kind=kind, parsed=parsed)
        if kind == "need":
            people = body.people if body.people is not None else parsed.get("people")
            if not taluk or not people:
                raise HTTPException(422, "a need report needs a place (taluk, lat/lon or name in text) and a number of people")
            pay = dict(taluk_id=taluk, people=int(people), from_day=day, days=body.days)
            record(s, ev, live, "need", pay); effect.update(pay)
        elif kind in ("road_block", "road_clear"):
            edges = []
            if body.lat is not None and body.lon is not None:
                e, dkm = M.nearest_edge(body.lat, body.lon)
                if e is None:
                    raise HTTPException(422, f"no main road within 3 km (nearest {dkm:.1f} km)")
                edges = [e]
            elif taluk:
                # no coordinates: close the busiest open main link in that taluk
                blocked, _ = live.env.road_state(day)
                cand = [i for i in range(len(M.e_taluk)) if M.e_taluk[i] == taluk and blocked[i] == (kind == "road_clear")]
                rank = {"trunk": 0, "primary": 1, "secondary": 2, "tertiary": 3}
                cand.sort(key=lambda i: (rank.get(M.e_type[i], 4), -M.geo.emin[i]))
                edges = cand[:1]
            if not edges:
                raise HTTPException(422, "a road report needs lat/lon or a taluk")
            pay = dict(edges=edges, closed=kind == "road_block", from_day=day)
            record(s, ev, live, "road", pay); effect.update(pay)
            people = body.people if body.people is not None else parsed.get("people")
            if kind == "road_block" and people and taluk:  # e.g. "landslide ... 200 people stranded"
                need = dict(taluk_id=taluk, people=int(people), from_day=day, days=body.days)
                record(s, ev, live, "need", need); effect["need"] = need; effect["people"] = int(people)
        elif kind == "stock":
            cid = body.centre_id
            if not cid or cid not in M.cix or body.stock_change is None:
                raise HTTPException(422, "a stock report needs centre_id and stock_change [food, water, med]")
            pay = dict(centre_id=cid, delta=list(body.stock_change))
            record(s, ev, live, "stock", pay); effect.update(pay)
        else:
            raise HTTPException(422, "kind must be need, road_block, road_clear or stock")
        r = Report(event_id=ev.id, step_i=live.env.step_i, kind=kind, taluk_id=taluk, centre_id=body.centre_id,
                   lat=body.lat, lon=body.lon, people=effect.get("people"), text=body.text, effect=effect)
        s.add(r); s.flush()
        return r, effect

    def apply_due(s, ev, live):
        """Apply scheduled data whose time has come (day and wave reached). Returns how many were applied."""
        if live.env.done():
            return 0
        c = live.clock()
        n = 0
        due = (s.query(Feed).filter(Feed.event_id == ev.id, Feed.status == "waiting")
               .order_by(Feed.day, Feed.wave, Feed.id).all())
        for f in due:
            if (f.day, f.wave) > (c["day"], c["wave"]):
                break
            try:
                r, _ = apply_report(s, ev, live, NewReport(**f.item))
                f.status, f.report_id, f.result = "applied", r.id, None
                n += 1
            except HTTPException as e:
                f.status, f.result = "failed", str(e.detail)
        return n

    def _num(v):
        return None if v is None or (isinstance(v, float) and v != v) or str(v).strip() == "" else float(v)

    def _txt(v):
        return None if v is None or (isinstance(v, float) and v != v) or str(v).strip() == "" else str(v).strip()

    def feed_items(dates, roads_df=None, reports_df=None):
        """Road and report files -> [(day, wave0, NewReport fields)]. Rows outside the event dates are skipped."""
        ix = {d: i for i, d in enumerate(dates)}
        out, skipped = [], 0
        tname = {n: M.geo.tids[i] for i, n in enumerate(M.tnames)}

        def when(r):
            d = ix.get(str(r.get("date", ""))[:10])
            w = _num(r.get("wave")) or 1
            return d, int(min(max(w, 1), engine.WAVES)) - 1

        if roads_df is not None:
            need = {"date", "lat", "lon"}
            if not need <= set(roads_df.columns):
                raise HTTPException(422, "roads file needs columns date, lat, lon (and optional wave, action, note)")
            for r in roads_df.to_dict("records"):
                d, w = when(r)
                if d is None or _num(r.get("lat")) is None or _num(r.get("lon")) is None:
                    skipped += 1; continue
                act = (_txt(r.get("action")) or "close").lower()
                item = dict(kind="road_clear" if act in ("open", "clear", "reopen", "cleared") else "road_block",
                            lat=_num(r["lat"]), lon=_num(r["lon"]), text=_txt(r.get("note")))
                out.append((d, w, item))
        if reports_df is not None:
            if "date" not in reports_df.columns or not ({"text", "kind"} & set(reports_df.columns)):
                raise HTTPException(422, "reports file needs columns date and text (and optional wave, kind, taluk_id, people, ...)")
            for r in reports_df.to_dict("records"):
                d, w = when(r)
                if d is None:
                    skipped += 1; continue
                taluk = _txt(r.get("taluk_id"))
                if not taluk and _txt(r.get("taluk")):
                    taluk = tname.get(_txt(r["taluk"]).lower())
                item = dict(text=_txt(r.get("text")), kind=_txt(r.get("kind")), taluk_id=taluk, centre_id=_txt(r.get("centre_id")),
                            lat=_num(r.get("lat")), lon=_num(r.get("lon")))
                if _num(r.get("people")) is not None:
                    item["people"] = int(_num(r["people"]))
                if _num(r.get("days")) is not None:
                    item["days"] = int(_num(r["days"]))
                st = [_num(r.get(k)) for k in ("food", "water", "med")]
                if any(v is not None for v in st):
                    item["stock_change"] = [v or 0.0 for v in st]
                out.append((d, w, {k: v for k, v in item.items() if v is not None}))
        return out, skipped

    def stock_targets(df):
        if df is None:
            return []
        if not {"centre_id", "food", "water", "med"} <= set(df.columns):
            raise HTTPException(422, "stock file needs columns centre_id, food, water, med")
        bad = [c for c in df.centre_id if c not in M.cix]
        if bad:
            raise HTTPException(422, f"unknown centre ids in stock file: {bad[:5]}")
        return [(r["centre_id"], [float(r["food"]), float(r["water"]), float(r["med"])]) for r in df.to_dict("records")]

    def create_event(s, body: NewEvent, roads_df=None, reports_df=None, stock_df=None):
        if body.policy not in engine.POLICIES:
            raise HTTPException(422, f"policy must be one of {list(engine.POLICIES)}")
        k = body.people_per_unit
        if body.scenario:
            if body.scenario not in M.scenarios:
                raise HTTPException(422, f"scenario must be one of {list(M.scenarios)}")
            rain_df, roads_df, reports_df, stock_df, meta = M.scenario_files(body.scenario)
            rows = rain_df[["date", "taluk_id", "rain_mm"]].values.tolist()
            name, k = body.name or meta["name"], k or meta["people_per_unit"]
        elif body.preset:
            if body.preset not in M.presets:
                raise HTTPException(422, f"preset must be one of {list(M.presets)}")
            rows, p = M.preset_rain(body.preset)
            name, k = body.name or p["name"], k or p["people_per_unit"]
        else:
            rows = rain_rows(body.rain, body.stations)
            name = body.name or "New flood event"
        dates = sorted({str(r[0])[:10] for r in rows})
        if len(dates) < 2:
            raise HTTPException(422, "need at least 2 days of rainfall")
        items, skipped = feed_items(dates, roads_df, reports_df)
        targets = stock_targets(stock_df)
        ev = Event(name=name, rain=rows, people_per_unit=k or M.k_default, supply_ratio=body.supply_ratio,
                   seed=body.seed, policy=body.policy)
        s.add(ev); s.flush()
        live = get_live(s, ev)
        if targets:  # opening stock as reported by the centres
            inv = {c["centre_id"]: c["stock"] for c in live.inventory()}
            for cid, want in targets:
                have = [inv[cid][r] for r in engine.RES]
                record(s, ev, live, "stock", dict(centre_id=cid, delta=[w - h for w, h in zip(want, have)], opening=True))
        for d, w, item in items:
            s.add(Feed(event_id=ev.id, day=d, wave=w, item=item))
        s.flush()
        apply_due(s, ev, live)
        new_plan(s, ev, live, trigger="event start")
        s.commit()
        out = event_out(ev, live)
        out["scheduled_items"], out["skipped_rows"] = len(items), skipped
        return out

    # ---------- reference ----------
    @app.get("/api/health")
    def health():
        return dict(ok=True, events_loaded=len(lives))

    @app.get("/api/presets")
    def presets():
        return M.presets

    @app.get("/api/scenarios")
    def scenarios():
        return M.scenarios

    @app.get("/api/scenarios/{key}/{name}")
    def scenario_file(key: str, name: str):
        if key not in M.scenarios or name not in ("rain.csv", "roads.csv", "reports.csv", "stock.csv"):
            raise HTTPException(404, "no such file")
        f = engine.SCEN_DIR / key / name
        if not f.exists():
            raise HTTPException(404, "no such file")
        return FileResponse(f, media_type="text/csv", filename=f"{key}_{name}")

    @app.get("/api/templates/{name}")
    def template(name: str):
        f = engine.TEMPLATE_DIR / name
        if f.suffix != ".csv" or not f.exists() or f.parent != engine.TEMPLATE_DIR:
            raise HTTPException(404, "no such template")
        return FileResponse(f, media_type="text/csv", filename=name)

    @app.get("/api/policies")
    def policies():
        return engine.POLICIES

    @app.get("/api/geo/taluks")
    def geo_taluks():
        return FileResponse(config.DATA / "taluks.geojson", media_type="application/geo+json")

    @app.get("/api/geo/roads")
    def geo_roads():
        return FileResponse(config.DATA / "road_edges.geojson", media_type="application/geo+json")

    @app.get("/api/geo/centres")
    def geo_centres():
        c = M.geo.cent
        return dict(type="FeatureCollection", features=[
            dict(type="Feature", geometry=dict(type="Point", coordinates=[float(r.lon), float(r.lat)]),
                 properties=dict(centre_id=r.centre_id, name=r.name, district=r.district, taluk_id=r.taluk_id,
                                 capacity_people=int(r.capacity_people))) for r in c.itertuples()])

    @app.get("/api/metrics/models")
    def model_metrics():
        g = json.load(open(config.GAT_DIR / "metrics.json"))
        gat = {k: {a: b for a, b in v.items() if a != "impact_pred"} for k, v in g.items()}
        val = config.ROOT / "validation" / "metrics_2019.json"
        return dict(gat_2018_leave_one_district_out=gat,
                    gat_2019_unseen=json.load(open(val)) if val.exists() else None,
                    allocation=json.load(open(config.MARL_DIR / "metrics.json")))

    # ---------- events ----------
    @app.post("/api/events", status_code=201)
    def post_event(body: NewEvent, s=Depends(db)):
        return create_event(s, body)

    @app.post("/api/events/upload", status_code=201)
    async def upload_event(file: UploadFile = File(..., description="rainfall CSV"),
                           roads: UploadFile | None = File(None), reports: UploadFile | None = File(None),
                           stock: UploadFile | None = File(None), name: str = Form("Uploaded flood"),
                           people_per_unit: float | None = Form(None), supply_ratio: float = Form(0.7),
                           seed: int = Form(0), policy: str = Form("federated"), s=Depends(db)):
        async def read(f, what):
            if f is None or not f.filename:
                return None
            try:
                return pd.read_csv(io.BytesIO(await f.read()))
            except Exception:
                raise HTTPException(422, f"{what} file is not a readable CSV")
        df = await read(file, "rainfall")
        cols = set(df.columns)
        if {"date", "taluk_id", "rain_mm"} <= cols:
            body = NewEvent(name=name, rain=df[["date", "taluk_id", "rain_mm"]].astype({"date": str}).values.tolist())
        elif {"date", "lat", "lon", "rain_mm"} <= cols:
            body = NewEvent(name=name, stations=df[["date", "lat", "lon", "rain_mm"]].astype({"date": str}).values.tolist())
        else:
            raise HTTPException(422, "rainfall CSV needs columns date,taluk_id,rain_mm or date,lat,lon,rain_mm")
        body.people_per_unit, body.supply_ratio, body.seed, body.policy = people_per_unit, supply_ratio, seed, policy
        return create_event(s, body, await read(roads, "roads"), await read(reports, "reports"), await read(stock, "stock"))

    @app.get("/api/events/{eid}/feed")
    def feed(eid: int, s=Depends(db)):
        get_event(s, eid)
        return [dict(id=f.id, day=f.day, wave=f.wave + 1, status=f.status, result=f.result, report_id=f.report_id, **f.item)
                for f in s.query(Feed).filter_by(event_id=eid).order_by(Feed.day, Feed.wave, Feed.id)]

    @app.get("/api/events")
    def list_events(s=Depends(db)):
        return [dict(id=e.id, name=e.name, created_at=e.created_at, status=e.status, policy=e.policy)
                for e in s.query(Event).order_by(Event.id.desc())]

    @app.get("/api/events/{eid}")
    def get_event_state(eid: int, s=Depends(db)):
        ev = get_event(s, eid)
        return event_out(ev, get_live(s, ev))

    def reset_numbering(s):
        lives.clear(); jobs.clear()
        if s.bind.dialect.name == "postgresql":
            s.execute(text("TRUNCATE feeds, reports, plans, actions, events RESTART IDENTITY CASCADE"))
        elif s.bind.dialect.name == "sqlite":
            try:
                s.execute(text("DELETE FROM sqlite_sequence"))
            except Exception:  # tables without AUTOINCREMENT already reuse ids
                pass

    @app.post("/api/events/{eid}/restart")
    def restart_event(eid: int, s=Depends(db)):
        """Rewind an event to day 1: drops plans, reports and actions (keeps the opening stock),
        puts all scheduled feed items back to waiting and proposes a fresh first plan."""
        ev = get_event(s, eid)
        first = s.query(Plan).filter_by(event_id=eid).order_by(Plan.id).first()
        acts = s.query(Action).filter_by(event_id=eid).order_by(Action.id).all()
        flagged = any(a.payload.get("opening") for a in acts if a.kind == "stock")
        keep = {a.id for a in acts if a.kind == "stock" and (a.payload.get("opening") if flagged
                else first is not None and a.created_at <= first.created_at)}
        for a in acts:
            if a.id not in keep:
                s.delete(a)
        s.query(Plan).filter_by(event_id=eid).delete()
        s.query(Report).filter_by(event_id=eid).delete()
        s.query(Feed).filter_by(event_id=eid).update(dict(status="waiting", result=None, report_id=None))
        ev.status = "active"
        s.flush()
        lives.pop(eid, None); jobs.pop(eid, None)
        live = get_live(s, ev)
        apply_due(s, ev, live)
        new_plan(s, ev, live, trigger="event restarted")
        s.commit()
        return event_out(ev, live)

    @app.delete("/api/events/{eid}")
    def delete_event(eid: int, s=Depends(db)):
        """Remove an event and everything recorded for it."""
        ev = get_event(s, eid)
        for T in (Action, Plan, Report, Feed):
            s.query(T).filter_by(event_id=eid).delete()
        s.delete(ev)
        s.flush()
        lives.pop(eid, None); jobs.pop(eid, None)
        if s.query(Event).count() == 0:   # last event gone: numbering starts again from 1
            reset_numbering(s)
        s.commit()
        return dict(ok=True, deleted=eid)

    @app.post("/api/events/{eid}/rain")
    def update_rain(eid: int, body: RainUpdate, s=Depends(db)):
        """New observed or forecast rainfall: re-runs the GAT for today onwards and re-plans."""
        ev = get_event(s, eid); live = get_live(s, ev)
        rows = rain_rows(body.rain, body.stations)
        with live.lock:
            known = set(live.dates)
            rows = [r for r in rows if r[0] in known and r[0] >= live.dates[live.day]]
            if not rows:
                raise HTTPException(422, "no rows for today or later dates inside the event window")
            record(s, ev, live, "rain", dict(rows=rows, from_day=live.day))
            new, diff = replan(s, ev, live, "new rainfall")
            s.commit()
        return dict(updated_rows=len(rows), new_plan=new.id if new else None, changes=diff)

    # ---------- GAT ----------
    @app.get("/api/events/{eid}/gat")
    def gat(eid: int, day: int | None = None, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        return live.gat_day(live.day if day is None else day)

    # ---------- inventory ----------
    @app.get("/api/events/{eid}/inventory")
    def inventory(eid: int, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        return dict(clock=live.clock(), centres=live.inventory())

    # ---------- plans / decisions ----------
    @app.get("/api/events/{eid}/plan")
    def current_plan(eid: int, s=Depends(db)):
        ev = get_event(s, eid)
        p = pending_plan(s, ev)
        if not p:
            raise HTTPException(404, "no plan waiting for approval")
        return plan_out(p)

    @app.post("/api/events/{eid}/plan", status_code=201)
    def make_plan(eid: int, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        with live.lock:
            if pending_plan(s, ev):
                new, _ = replan(s, ev, live, "requested again")
            else:
                new = new_plan(s, ev, live, trigger="requested")
            s.commit()
        if not new:
            raise HTTPException(409, "event finished")
        return plan_out(new)

    @app.get("/api/plans/{pid}")
    def get_plan(pid: int, s=Depends(db)):
        p = s.get(Plan, pid)
        if not p:
            raise HTTPException(404, "plan not found")
        return plan_out(p)

    @app.post("/api/plans/{pid}/approve")
    def approve(pid: int, body: Approve, s=Depends(db)):
        p = s.get(Plan, pid)
        if not p:
            raise HTTPException(404, "plan not found")
        ev = get_event(s, p.event_id); live = get_live(s, ev)
        with live.lock:
            if p.status != "pending":
                raise HTTPException(409, f"plan is {p.status}")
            if live.env.step_i != p.step_i:
                raise HTTPException(409, "plan is out of date")
            exp = p.otp_expires if p.otp_expires.tzinfo else p.otp_expires.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp:
                raise HTTPException(410, "passphrase expired: request a new one")
            if not otp.check(body.passphrase, p.otp_salt, p.otp_hash):
                p.attempts += 1
                left = config.OTP_TRIES - p.attempts
                if left <= 0:
                    p.status = "locked"; p.otp_plain = None
                s.commit()
                raise HTTPException(403, "wrong passphrase" + (f", {left} tries left" if left > 0 else ": plan locked, request a new plan"))
            record(s, ev, live, "apply", p.arrays)
            out = live.waves[-1]
            p.status, p.approver, p.decided_at, p.outcome = "approved", body.approver, datetime.now(timezone.utc), out
            p.otp_plain = None; p.otp_hash = ""
            sm = p.summary
            p.message = (f"Allocation #{p.id} approved by {body.approver}. {sm['shipments']} shipments from "
                         f"{sm['centres']} centres" + (f" and {sm['transfers']} centre transfers" if sm["transfers"] else "")
                         + f" dispatched for {p.date}, wave {p.wave + 1}. Need met this wave: {out['need_met_pct']}%.")
            applied = apply_due(s, ev, live)
            nxt = new_plan(s, ev, live, trigger="next wave" + (f" + {applied} new report{'s' if applied > 1 else ''}" if applied else ""))
            s.commit()
        return dict(success=True, message=p.message, outcome=out, next_plan=nxt.id if nxt else None,
                    event_finished=ev.status == "finished")

    @app.post("/api/plans/{pid}/reject")
    def reject(pid: int, body: Reject, s=Depends(db)):
        p = s.get(Plan, pid)
        if not p or p.status != "pending":
            raise HTTPException(409, "no pending plan with this id")
        p.status, p.approver, p.decided_at = "rejected", body.approver, datetime.now(timezone.utc)
        p.message = f"Allocation #{p.id} rejected by {body.approver}" + (f": {body.reason}" if body.reason else "")
        p.otp_plain = None
        s.commit()
        return dict(success=True, message=p.message)

    @app.post("/api/plans/{pid}/resend")
    def resend(pid: int, s=Depends(db)):
        p = s.get(Plan, pid)
        if not p or p.status != "pending":
            raise HTTPException(409, "no pending plan with this id")
        phrase, salt, h = otp.make()
        p.otp_hash, p.otp_salt, p.attempts = h, salt, 0
        p.otp_plain = phrase if config.DEMO_INBOX else None
        p.otp_expires = datetime.now(timezone.utc) + timedelta(minutes=config.OTP_MINUTES)
        s.commit()
        log.warning("NEW PASSPHRASE  plan %s: %s", p.id, phrase)
        return dict(success=True, expires=p.otp_expires)

    @app.get("/api/approver/inbox")
    def inbox(s=Depends(db)):
        if not config.DEMO_INBOX:
            raise HTTPException(404, "inbox disabled")
        now_ = datetime.now(timezone.utc)
        return [dict(plan_id=p.id, event_id=p.event_id, date=p.date, wave=p.wave + 1, passphrase=p.otp_plain,
                     expires=p.otp_expires) for p in s.query(Plan).filter(Plan.status == "pending").order_by(Plan.id.desc())
                if p.otp_plain and (p.otp_expires if p.otp_expires.tzinfo else p.otp_expires.replace(tzinfo=timezone.utc)) > now_]

    @app.get("/api/events/{eid}/decisions")
    def decisions(eid: int, status: str | None = None, s=Depends(db)):
        get_event(s, eid)
        q = s.query(Plan).filter(Plan.event_id == eid)
        if status:
            q = q.filter(Plan.status == status)
        return [plan_out(p, full=False) for p in q.order_by(Plan.id.desc())]

    # ---------- reports ----------
    @app.post("/api/events/{eid}/reports", status_code=201)
    def post_report(eid: int, body: NewReport, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        with live.lock:
            if live.env.done():
                raise HTTPException(409, "event finished")
            r, effect = apply_report(s, ev, live, body)
            new, diff = replan(s, ev, live, f"report #{r.id}")
            s.commit()
        return dict(report_id=r.id, effect=effect, new_plan=new.id if new else None, changes=diff)

    @app.get("/api/events/{eid}/reports")
    def list_reports(eid: int, s=Depends(db)):
        get_event(s, eid)
        return [dict(id=r.id, created_at=r.created_at, kind=r.kind, taluk_id=r.taluk_id, centre_id=r.centre_id,
                     people=r.people, text=r.text, lat=r.lat, lon=r.lon, effect=r.effect, wave_index=r.step_i)
                for r in s.query(Report).filter_by(event_id=eid).order_by(Report.id.desc())]

    # ---------- roads ----------
    @app.get("/api/events/{eid}/roads")
    def roads(eid: int, day: int | None = None, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        return live.blocked_roads(live.day if day is None else day)

    @app.get("/api/events/{eid}/roads/taluk/{taluk_id}")
    def taluk_roads(eid: int, taluk_id: str, day: int | None = None, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        if taluk_id not in M.tix:
            raise HTTPException(422, "unknown taluk_id")
        return live.taluk_roads(taluk_id, live.day if day is None else day)

    @app.post("/api/events/{eid}/roads")
    def change_road(eid: int, body: RoadChange, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        with live.lock:
            edges = body.edge_ids or []
            if not edges and body.lat is not None and body.lon is not None:
                e, dkm = M.nearest_edge(body.lat, body.lon)
                if e is None:
                    raise HTTPException(422, f"no main road within 3 km (nearest {dkm:.1f} km)")
                edges = [e]
            if not edges or any(e < 0 or e >= len(M.e_taluk) for e in edges):
                raise HTTPException(422, "give valid edge_ids or lat/lon")
            pay = dict(edges=[int(e) for e in edges], closed=body.action == "close", from_day=live.day)
            record(s, ev, live, "road", pay)
            new, diff = replan(s, ev, live, f"road {body.action}d")
            s.commit()
        return dict(effect=pay, new_plan=new.id if new else None, changes=diff)

    @app.get("/api/events/{eid}/route")
    def route(eid: int, centre_id: str, taluk_id: str, day: int | None = None, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        if centre_id not in M.cix or taluk_id not in M.tix:
            raise HTTPException(422, "unknown centre_id or taluk_id")
        return live.route(centre_id, taluk_id, day)

    # ---------- route changes after dynamic reallocation ----------
    @app.get("/api/events/{eid}/replans")
    def replans(eid: int, s=Depends(db)):
        """Every re-plan (a plan that replaced a pending one because reports, roads or rain changed)."""
        get_event(s, eid)
        ps = s.query(Plan).filter(Plan.event_id == eid, Plan.supersedes.isnot(None)).order_by(Plan.id.desc()).all()
        return [dict(id=p.id, replaces=p.supersedes, trigger=p.trigger, date=p.date, day=p.day, wave=p.wave + 1,
                     status=p.status, created_at=p.created_at, shipments=p.summary.get("shipments"),
                     need_met=p.summary.get("projected_need_met_pct")) for p in ps]

    @app.get("/api/events/{eid}/route-changes/{pid}")
    def route_changes(eid: int, pid: int, all_routes: bool = False, s=Depends(db)):
        """Compare a re-plan with the plan it replaced: which deliveries were added, dropped, re-routed or resized,
        and the road links each set of routes uses."""
        ev = get_event(s, eid); live = get_live(s, ev)
        new = s.get(Plan, pid)
        if not new or new.event_id != eid:
            raise HTTPException(404, "plan not found")
        old = s.get(Plan, new.supersedes) if new.supersedes else None
        if old is None:
            raise HTTPException(422, "this plan did not replace another plan")
        approx = False
        def routes_of(p):
            nonlocal approx
            if "routes" in p.detail:
                return p.detail["routes"], set(p.detail.get("blocked", []))
            approx = True   # plans made before routes were stored: rebuilt on today's roads
            r, b = live.ship_routes(p.detail["shipments"], p.day)
            return r, set(b)
        r0, b0 = routes_of(old)
        r1, b1 = routes_of(new)
        def ships(p):
            out = {}
            for x in p.detail["shipments"]:
                k = f'{x["centre_id"]}|{x["taluk_id"]}'
                o = out.setdefault(k, dict(centre_id=x["centre_id"], taluk_id=x["taluk_id"], taluk=x["taluk"], district=x["district"],
                                           food=0.0, water=0.0, med=0.0, minutes=x.get("minutes")))
                for r in ("food", "water", "med"):
                    o[r] += x[r]
            return out
        s0, s1 = ships(old), ships(new)
        rows, used = [], {}
        for k in sorted(set(s0) | set(s1)):
            a, b = s0.get(k), s1.get(k)
            e0, e1 = r0.get(k), r1.get(k)
            if a and not b:
                st = "dropped"
            elif b and not a:
                st = "added"
            elif e0 is not None and e1 is not None and e0 != e1:
                st = "rerouted"
            elif abs(b["food"] - a["food"]) > max(1.0, 0.05 * max(a["food"], b["food"])) or \
                    abs(b["water"] - a["water"]) > max(20.0, 0.05 * max(a["water"], b["water"])):
                st = "resized"
            else:
                st = "same"
            base = b or a
            rows.append(dict(key=k, centre_id=base["centre_id"], taluk_id=base["taluk_id"], taluk=base["taluk"], district=base["district"],
                             status=st, before=None if not a else {r: round(a[r], 1) for r in ("food", "water", "med")} | dict(minutes=a["minutes"]),
                             after=None if not b else {r: round(b[r], 1) for r in ("food", "water", "med")} | dict(minutes=b["minutes"]),
                             edges_before=e0 or [], edges_after=e1 or []))
            for x in e0 or []:
                used.setdefault(x, [False, False])[0] = True
            for x in e1 or []:
                used.setdefault(x, [False, False])[1] = True
        r4 = lambda x: [[round(a, 4), round(b, 4)] for a, b in M.e_geom[x]]
        focus = set()
        for r in rows:   # per-delivery link lists only where something changed (keeps the reply small)
            if r["status"] == "same":
                r["edges_before"] = r["edges_after"] = []
            focus.update(r["edges_before"]); focus.update(r["edges_after"])
        feats = [dict(type="Feature", geometry=dict(type="LineString", coordinates=r4(x)),
                      properties=dict(edge_id=x, use="both" if a and b else "new" if b else "old"))
                 for x, (a, b) in used.items() if all_routes or x in focus]
        newly = sorted(b1 - b0)
        cleared = sorted(b0 - b1)
        near = set(used)
        bl = [dict(type="Feature", geometry=dict(type="LineString", coordinates=r4(x)),
                   properties=dict(edge_id=x, state="newly blocked", on_old_route=bool(used.get(x, [False])[0]))) for x in newly] + \
             [dict(type="Feature", geometry=dict(type="LineString", coordinates=r4(x)),
                   properties=dict(edge_id=x, state="reopened", on_old_route=False)) for x in cleared if x in near or len(cleared) < 200]
        n_links = len(used)
        count = {k: sum(r["status"] == k for r in rows) for k in ("added", "dropped", "rerouted", "resized", "same")}
        tx = lambda p: {f'{t["from_centre"]}>{t["to_centre"]}': t for t in p.detail.get("transfers", [])}
        t0, t1 = tx(old), tx(new)
        transfers = [dict(key=k, from_centre=(t1.get(k) or t0.get(k))["from_centre"], to_centre=(t1.get(k) or t0.get(k))["to_centre"],
                          status="added" if k not in t0 else "dropped" if k not in t1 else "same",
                          food_before=t0.get(k, {}).get("food"), food_after=t1.get(k, {}).get("food")) for k in sorted(set(t0) | set(t1))]
        return dict(plan=new.id, replaces=old.id, trigger=new.trigger, date=new.date, day=new.day, wave=new.wave + 1,
                    approx=approx, counts=count, rows=rows, transfers=transfers,
                    need_met_before=old.summary.get("projected_need_met_pct"), need_met_after=new.summary.get("projected_need_met_pct"),
                    roads=dict(type="FeatureCollection", features=feats),
                    road_changes=dict(type="FeatureCollection", features=bl),
                    newly_blocked=len(newly), reopened=len(cleared), route_links=n_links, all_routes=all_routes,
                    newly_blocked_on_old_routes=sum(1 for x in newly if used.get(x, [False])[0]))

    # ---------- method comparison on this event ----------
    def state_key(s, eid):
        return s.query(Action).filter(Action.event_id == eid, Action.kind != "apply").count()

    @app.get("/api/events/{eid}/compare")
    def compare_status(eid: int, s=Depends(db)):
        get_event(s, eid)
        j = jobs.get(eid)
        if not j:
            return dict(status="none")
        return dict(status=j["status"], done=j["done"], total=j["total"], results=j.get("results"), error=j.get("error"),
                    finished_at=j.get("finished_at"), stale=j["key"] != state_key(s, eid))

    @app.post("/api/events/{eid}/compare", status_code=202)
    def compare_start(eid: int, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        j = jobs.get(eid)
        if j and j["status"] == "running":
            return dict(status="running")
        j = jobs[eid] = dict(status="running", done=0, total=len(engine.Live.METHODS), key=state_key(s, eid))

        def work():
            try:
                j["results"] = live.compare_methods(lambda d, t: j.update(done=d))
                j["status"] = "done"
            except Exception as e:  # report, never crash the server
                log.exception("comparison failed"); j["status"], j["error"] = "failed", str(e)
            j["finished_at"] = datetime.now(timezone.utc)

        import threading
        threading.Thread(target=work, daemon=True).start()
        return dict(status="running")

    # ---------- metrics ----------
    @app.get("/api/events/{eid}/metrics")
    def metrics(eid: int, s=Depends(db)):
        ev = get_event(s, eid); live = get_live(s, ev)
        m = live.metrics()
        counts = {}
        for (st,) in s.query(Plan.status).filter(Plan.event_id == eid):
            counts[st] = counts.get(st, 0) + 1
        m["decisions"] = counts
        m["reports"] = s.query(Report).filter_by(event_id=eid).count()
        m["clock"] = live.clock()
        return m

    app.state.models = M
    app.state.db_url = db_url or config.DB_URL
    return app


app = None if "pytest" in sys.modules else create_app()
