from datetime import timedelta
from app import create_app
from database import get_connection
from services.mentor import create_offer


def _switch(client, name: str) -> int:
    members = client.get("/api/members").get_json()["members"]
    mid = next(m["id"] for m in members if m["name"] == name)
    assert client.post("/api/members/switch", json={"member_id": mid}).status_code == 200
    return mid


def test_scenario_14_and_15_persistence_across_restart_and_member_switch(tmp_path):
    from datetime import datetime
    from tests.conftest import MutableClock

    db_file = str(tmp_path / "restart.db")
    clock = MutableClock(datetime(2026, 12, 14, 10, 0, 0))

    app1 = create_app(db_path=db_file, clock=clock)
    c1 = app1.test_client()

    _switch(c1, "Vinayak")
    slots = c1.get("/api/slots", query_string={"offer_id": "OFR-104"}).get_json()["slots"]
    book_res = c1.post("/api/bookings", json={"offer_id": "OFR-104", "slot_id": slots[0]["id"]})
    assert book_res.status_code == 201
    booking_id = book_res.get_json()["booking"]["id"]

    # Switch to Rahul -> Rahul sees the learner booking on his Mentor Desk; Rahul's wallet is still 10
    _switch(c1, "Rahul")
    assert c1.get("/api/wallet").get_json()["wallet"]["balance"] == 10
    mentor_bookings = c1.get("/api/mentor/dashboard").get_json()["bookings"]
    assert any(b["id"] == booking_id and b["learner_name"] == "Vinayak" for b in mentor_bookings)

    # Simulate Flask server restart (new app instance on same SQLite file)
    app2 = create_app(db_path=db_file, clock=clock)
    c2 = app2.test_client()
    _switch(c2, "Vinayak")
    wallet_after = c2.get("/api/wallet").get_json()["wallet"]
    assert wallet_after["balance"] == 7
    assert wallet_after["reconciles"] is True
    sessions_after = c2.get("/api/sessions").get_json()["sessions"]
    assert any(s["id"] == booking_id and s["status"] == "Booked" for s in sessions_after)


def test_wallet_reconciliation_after_complete_and_rating(test_env):
    _, client, clock, db_file = test_env
    _switch(client, "Rahul")
    slots = client.get("/api/slots", query_string={"offer_id": "OFR-101"}).get_json()["slots"]
    res = client.post("/api/bookings", json={"offer_id": "OFR-101", "slot_id": slots[0]["id"]})
    assert res.status_code == 201
    booking = res.get_json()["booking"]

    # Scenario 10: Mentor cannot complete before start time
    _switch(client, "Vinayak")
    early = client.post(f"/api/bookings/{booking['id']}/complete")
    assert early.status_code == 400
    assert "before its scheduled start time" in early.get_json()["error"]

    # Advance clock past start time -> Scenario 11: Complete succeeds, mentor earns 3 credits
    conn = get_connection(db_file)
    try:
        start_str = conn.execute("SELECT start_time FROM time_slots WHERE id = ?", (booking["slot_id"],)).fetchone()["start_time"]
    finally:
        conn.close()
    from models import parse_iso
    clock.now = parse_iso(start_str) + timedelta(minutes=10)

    done = client.post(f"/api/bookings/{booking['id']}/complete")
    assert done.status_code == 200
    assert done.get_json()["credits_earned"] == 3
    assert done.get_json()["new_balance"] == 13

    # Duplicate completion blocked
    dup_done = client.post(f"/api/bookings/{booking['id']}/complete")
    assert dup_done.status_code == 400

    # Scenario 12: Learner rates once -> succeeds; second rating -> rejected
    _switch(client, "Rahul")
    r1 = client.post(f"/api/bookings/{booking['id']}/rate", json={"score": 5, "comment": "Great!"})
    assert r1.status_code == 201
    assert r1.get_json()["offer_avg_rating"] == 5.0

    r2 = client.post(f"/api/bookings/{booking['id']}/rate", json={"score": 4})
    assert r2.status_code == 409
    assert "already rated" in r2.get_json()["error"].lower()
