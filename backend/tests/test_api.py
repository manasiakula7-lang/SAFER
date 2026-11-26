"""API tests on a throwaway SQLite database (no PostgreSQL needed).
Run from the Responda folder:  python -m pytest backend/tests -q"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db = tmp_path_factory.mktemp("db") / "t.db"
    return TestClient(main.create_app(f"sqlite:///{db}"))


@pytest.fixture(scope="module")
def event(client):
    r = client.post("/api/events", json={"preset": "2018"})
    assert r.status_code == 201, r.text
    return r.json()


def passphrase(client, plan_id):
    return next(x["passphrase"] for x in client.get("/api/approver/inbox").json() if x["plan_id"] == plan_id)


def test_reference(client):
    assert client.get("/api/health").json()["ok"]
    assert set(client.get("/api/presets").json()) == {"2018", "2019", "2024"}
    assert len(client.get("/api/geo/centres").json()["features"]) == 52
    m = client.get("/api/metrics/models").json()
    assert "GAT" in m["gat_2018_leave_one_district_out"]


def test_event_and_gat(client, event):
    assert event["clock"]["days"] == 17 and event["clock"]["step"] == 0
    g = client.get(f"/api/events/{event['id']}/gat", params={"day": 8}).json()
    assert len(g["taluks"]) == 63 and g["attention"] and len(g["timeline"]) == 17
    assert sorted(x["rank"] for x in g["taluks"]) == list(range(1, 64))


def test_plan_has_inventory_before_after(client, event):
    p = client.get(f"/api/events/{event['id']}/plan").json()
    assert p["status"] == "pending" and p["summary"]["shipments"] > 0
    inv = p["detail"]["inventory"]
    assert len(inv) == 52
    for c in inv:
        for r in range(3):
            assert abs(c["before"][r] - c["transfer_out"][r] - c["shipped"][r] - c["after"][r]) < 1.0


def test_wrong_passphrase_then_approve(client, event):
    p = client.get(f"/api/events/{event['id']}/plan").json()
    r = client.post(f"/api/plans/{p['id']}/approve", json={"approver": "Test", "passphrase": "nope"})
    assert r.status_code == 403 and "2 tries left" in r.json()["detail"]
    r = client.post(f"/api/plans/{p['id']}/approve", json={"approver": "Test", "passphrase": passphrase(client, p["id"])})
    assert r.status_code == 200 and r.json()["success"] and "approved by Test" in r.json()["message"]
    nxt = r.json()["next_plan"]
    # a used plan cannot be approved again
    assert client.post(f"/api/plans/{p['id']}/approve", json={"approver": "T", "passphrase": "x"}).status_code == 409
    assert client.get(f"/api/events/{event['id']}").json()["clock"]["step"] == 1
    assert client.get(f"/api/events/{event['id']}/plan").json()["id"] == nxt


def test_three_wrong_tries_lock(client, event):
    p = client.get(f"/api/events/{event['id']}/plan").json()
    for _ in range(3):
        client.post(f"/api/plans/{p['id']}/approve", json={"approver": "X", "passphrase": "bad"})
    assert client.get(f"/api/plans/{p['id']}").json()["status"] == "locked"
    r = client.post(f"/api/events/{event['id']}/plan")
    assert r.status_code == 201 and r.json()["status"] == "pending"


def test_report_triggers_replan(client, event):
    eid = event["id"]
    old = client.get(f"/api/events/{eid}/plan").json()
    r = client.post(f"/api/events/{eid}/reports", json={"text": "500 families stranded in Chengannur need food and water"})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["effect"]["taluk_id"] == "T16" and j["effect"]["people"] == 2000
    assert j["new_plan"] != old["id"]
    assert client.get(f"/api/plans/{old['id']}").json()["status"] == "superseded"
    assert any(t["id"] == "T16" for t in j["changes"]["taluks"])


def test_road_block_and_reroute(client, event):
    eid = event["id"]
    rt = client.get(f"/api/events/{eid}/route", params={"centre_id": "THI-1", "taluk_id": "T04"}).json()
    assert rt["reachable"] and rt["route_now"]
    # close the first link of the current route: the new route must avoid it
    c = rt["route_now"]["coordinates"][len(rt["route_now"]["coordinates"]) // 2][0]
    r = client.post(f"/api/events/{eid}/roads", json={"action": "close", "lat": c[1], "lon": c[0]})
    assert r.status_code == 200, r.text
    edge = r.json()["effect"]["edges"][0]
    roads = client.get(f"/api/events/{eid}/roads").json()
    assert any(f["properties"]["edge_id"] == edge and f["properties"]["reason"] == "reported closed" for f in roads["features"])
    rt2 = client.get(f"/api/events/{eid}/route", params={"centre_id": "THI-1", "taluk_id": "T04"}).json()
    assert rt2["reachable"] and rt2["minutes_now"] >= rt["minutes_now"]


def test_restart_rebuilds_same_state(client, event, tmp_path_factory):
    eid = event["id"]
    p = client.get(f"/api/events/{eid}/plan").json()
    client.post(f"/api/plans/{p['id']}/approve", json={"approver": "A", "passphrase": passphrase(client, p["id"])})
    inv1 = client.get(f"/api/events/{eid}/inventory").json()
    # rebuild from the action log in a fresh Live object, as after a server restart
    import engine
    from db import Action, Event, make_session
    Session = make_session(client.app.state.db_url)
    s = Session(); ev = s.get(Event, eid)
    live = engine.Live(client.app.state.models, ev)
    for a in s.query(Action).filter_by(event_id=eid).order_by(Action.id):
        live.mutate(a.kind, a.payload)
    inv2 = live.inventory()
    assert [c["stock"] for c in inv1["centres"]] == [c["stock"] for c in inv2]


def test_metrics_and_decisions(client, event):
    eid = event["id"]
    m = client.get(f"/api/events/{eid}/metrics").json()
    assert m["waves_done"] >= 2 and m["need_met_pct"] > 0 and len(m["districts"]) == 14
    d = client.get(f"/api/events/{eid}/decisions").json()
    st = {x["status"] for x in d}
    assert {"approved", "superseded", "locked", "pending"} <= st


def test_upload_station_csv(client):
    csv = "date,lat,lon,rain_mm\n" + "\n".join(f"2024-07-{d},{lat},{lon},{mm}" for d in (28, 29, 30)
                                               for lat, lon, mm in ((11.6, 76.1, 120), (10.0, 76.3, 40), (8.5, 76.9, 10)))
    r = client.post("/api/events/upload", files={"file": ("r.csv", csv)}, data={"name": "test", "people_per_unit": "0.01"})
    assert r.status_code == 201, r.text
    assert r.json()["clock"]["days"] == 3


def test_stock_report(client, event):
    eid = event["id"]
    before = next(c for c in client.get(f"/api/events/{eid}/inventory").json()["centres"] if c["centre_id"] == "ALA-1")
    r = client.post(f"/api/events/{eid}/reports", json={"kind": "stock", "centre_id": "ALA-1", "stock_change": [-1000, 0, 0]})
    assert r.status_code == 201
    after = next(c for c in client.get(f"/api/events/{eid}/inventory").json()["centres"] if c["centre_id"] == "ALA-1")
    assert after["stock"]["food"] == pytest.approx(max(before["stock"]["food"] - 1000, 0), abs=0.2)


def test_scenario_event_feeds_reports_as_clock_moves(client):
    sc = client.get("/api/scenarios").json()
    assert {"south_deluge", "malabar_cloudburst", "statewide_two_spell"} <= set(sc)
    r = client.post("/api/events", json={"scenario": "malabar_cloudburst"})
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["clock"]["days"] == 9 and ev["scheduled_items"] > 5 and ev["name"].startswith("Simulated")
    feed = client.get(f"/api/events/{ev['id']}/feed").json()
    first = min((f["day"], f["wave"]) for f in feed)
    # approve waves until the first scheduled item is due, then it must be applied
    for _ in range(first[0] * 4 + first[1] - 1):  # feed waves are 1-based
        p = client.get(f"/api/events/{ev['id']}/plan").json()
        assert client.post(f"/api/plans/{p['id']}/approve", json={"approver": "T", "passphrase": passphrase(client, p["id"])}).status_code == 200
    feed = client.get(f"/api/events/{ev['id']}/feed").json()
    done = [f for f in feed if (f["day"], f["wave"]) <= first]
    assert done and all(f["status"] in ("applied", "failed") for f in done)
    assert any(f["status"] == "applied" for f in done)
    assert all(f["status"] == "waiting" for f in feed if (f["day"], f["wave"]) > first)
    assert len(client.get(f"/api/events/{ev['id']}/reports").json()) >= sum(f["status"] == "applied" for f in feed)


def test_upload_real_event_files(client):
    T = Path(__file__).resolve().parents[2] / "data" / "templates"
    files = {"file": ("rain.csv", open(T / "rainfall_taluk.csv", "rb"), "text/csv"),
             "roads": ("roads.csv", open(T / "roads.csv", "rb"), "text/csv"),
             "reports": ("reports.csv", open(T / "reports.csv", "rb"), "text/csv"),
             "stock": ("stock.csv", open(T / "stock.csv", "rb"), "text/csv")}
    r = client.post("/api/events/upload", files=files, data={"name": "Real flood test"})
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["name"] == "Real flood test" and ev["clock"]["days"] == 4 and ev["scheduled_items"] == 5
    inv = {c["centre_id"]: c["stock"] for c in client.get(f"/api/events/{ev['id']}/inventory").json()["centres"]}
    assert abs(inv["THI-1"]["food"] - 15000) < 1
    assert client.get("/api/templates/reports.csv").status_code == 200
    assert client.get("/api/templates/../config.py").status_code == 404


def test_compare_methods_on_event(client):
    import time
    ev = client.post("/api/events", json={"scenario": "malabar_cloudburst"}).json()
    assert client.get(f"/api/events/{ev['id']}/compare").json()["status"] == "none"
    assert client.post(f"/api/events/{ev['id']}/compare").status_code == 202
    for _ in range(240):
        j = client.get(f"/api/events/{ev['id']}/compare").json()
        if j["status"] != "running":
            break
        time.sleep(1)
    assert j["status"] == "done", j
    assert len(j["results"]) == 8 and all(0 <= r["need_met_pct"] <= 100 for r in j["results"].values())
    assert not j["stale"]


def test_restart_and_delete_event(client):
    ev = client.post("/api/events", json={"scenario": "malabar_cloudburst"}).json()
    eid = ev["id"]
    p = client.get(f"/api/events/{eid}/plan").json()
    r = client.post(f"/api/plans/{p['id']}/approve", json={"approver": "t", "passphrase": passphrase(client, p["id"])})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/events/{eid}").json()["clock"]["step"] == 1
    r = client.post(f"/api/events/{eid}/restart")
    assert r.status_code == 200, r.text
    st = client.get(f"/api/events/{eid}").json()
    assert st["clock"]["step"] == 0 and st["status"] == "active"
    plans = client.get(f"/api/events/{eid}/decisions").json()
    assert len(plans) == 1 and plans[0]["trigger"] == "event restarted"
    assert client.delete(f"/api/events/{eid}").status_code == 200
    assert client.get(f"/api/events/{eid}").status_code == 404
    assert all(e["id"] != eid for e in client.get("/api/events").json())


def test_numbering_restarts_when_all_events_deleted(tmp_path):
    c = TestClient(main.create_app(f"sqlite:///{tmp_path / 'n.db'}"))
    a = c.post("/api/events", json={"scenario": "central_week"}).json()["id"]
    b = c.post("/api/events", json={"scenario": "central_week"}).json()["id"]
    assert (a, b) == (1, 2)
    c.delete("/api/events/1"); c.delete("/api/events/2")
    assert c.get("/api/events").json() == []
    assert c.post("/api/events", json={"scenario": "central_week"}).json()["id"] == 1


def test_route_changes_after_road_closure(client):
    eid = client.post("/api/events", json={"scenario": "central_week"}).json()["id"]
    p = client.get(f"/api/events/{eid}/plan").json()
    big = max(p["detail"]["shipments"], key=lambda x: x["food"])
    rt = client.get(f"/api/events/{eid}/route", params={"centre_id": big["centre_id"], "taluk_id": big["taluk_id"]}).json()
    assert rt["route_now"]
    # close the middle road link of the biggest delivery: the plan must be re-made around it
    import engine as E  # noqa: F401
    feats = client.get(f"/api/events/{eid}/roads/taluk/{big['taluk_id']}").json()["features"]
    eids = [f["properties"]["edge_id"] for f in feats][:40]
    r = client.post(f"/api/events/{eid}/roads", json={"action": "close", "edge_ids": eids})
    assert r.status_code == 200, r.text
    rp = client.get(f"/api/events/{eid}/replans").json()
    assert rp and rp[0]["replaces"] == p["id"]
    ch = client.get(f"/api/events/{eid}/route-changes/{rp[0]['id']}").json()
    assert ch["replaces"] == p["id"] and not ch["approx"]
    assert ch["newly_blocked"] >= 1 and ch["roads"]["features"]
    assert sum(ch["counts"].values()) == len(ch["rows"])
    assert "routes" not in client.get(f"/api/plans/{rp[0]['id']}").json()["detail"]
