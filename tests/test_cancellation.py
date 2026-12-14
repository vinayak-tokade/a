from datetime import timedelta
from database import get_connection
from models import parse_iso
from services.mentor import create_offer


def _switch(client, name: str) -> int:
    members = client.get("/api/members").get_json()["members"]
    mid = next(m["id"] for m in members if m["name"] == name)
    assert client.post("/api/members/switch", json={"member_id": mid}).status_code == 200
    return mid


def test_scenario_7_cancel_five_hours_before_gives_full_refund(test_env):
    _, client, clock, db_file = test_env
    conn = get_connection(db_file)
    try:
        members = client.get("/api/members").get_json()["members"]
        rahul_id = next(m["id"] for m in members if m["name"] == "Rahul")
        slot_start = (clock.now + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%S")
        ofr = create_offer(
            conn,
            mentor_id=rahul_id,
            title="Full Refund Test",
            category="Design & UI",
            level="Beginner",
            duration_minutes=60,
            credit_cost=3,
            description="Test 5h refund",
            slots=[slot_start],
            now=clock.now,
        )
    finally:
        conn.close()

    _switch(client, "Vinayak")
    b = client.post("/api/bookings", json={"offer_id": ofr["id"], "slot_id": ofr["slots"][0]["id"]}).get_json()["booking"]
    assert b["new_balance"] == 7

    cancel_res = client.post(f"/api/bookings/{b['id']}/cancel")
    assert cancel_res.status_code == 200
    cdata = cancel_res.get_json()
    assert cdata["refunded_credits"] == 3
    assert cdata["forfeited_credits"] == 0
    assert cdata["new_balance"] == 10

    # Slot must be released and re-bookable
    slots = client.get("/api/slots", query_string={"offer_id": ofr["id"]}).get_json()["slots"]
    assert len(slots) == 1


def test_scenario_8_cancel_one_hour_before_gives_half_rounded_down(test_env):
    _, client, clock, db_file = test_env
    conn = get_connection(db_file)
    try:
        members = client.get("/api/members").get_json()["members"]
        rahul_id = next(m["id"] for m in members if m["name"] == "Rahul")
        slot_start = (clock.now + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%S")
        ofr = create_offer(
            conn,
            mentor_id=rahul_id,
            title="Late Cancel Test",
            category="Design & UI",
            level="Intermediate",
            duration_minutes=60,
            credit_cost=3,
            description="Test 1h refund",
            slots=[slot_start],
            now=clock.now,
        )
    finally:
        conn.close()

    _switch(client, "Vinayak")
    b = client.post("/api/bookings", json={"offer_id": ofr["id"], "slot_id": ofr["slots"][0]["id"]}).get_json()["booking"]
    assert b["new_balance"] == 7

    # Move clock to 1 hour before start
    clock.now = parse_iso(slot_start) - timedelta(hours=1)
    cancel_res = client.post(f"/api/bookings/{b['id']}/cancel")
    assert cancel_res.status_code == 200
    cdata = cancel_res.get_json()
    assert cdata["refunded_credits"] == 1
    assert cdata["forfeited_credits"] == 2
    assert cdata["new_balance"] == 8

    # Verify Platform Escrow holds the 2 forfeited credits and mentor did NOT earn them
    conn = get_connection(db_file)
    try:
        escrow_sum = conn.execute(
            """
            SELECT COALESCE(SUM(t.amount), 0)
            FROM transactions t
            JOIN members m ON m.id = t.member_id
            WHERE m.is_platform = 1
            """
        ).fetchone()[0]
        assert escrow_sum == 2
    finally:
        conn.close()

    # Duplicate cancel must be rejected
    dup = client.post(f"/api/bookings/{b['id']}/cancel")
    assert dup.status_code == 400


def test_scenario_9_reject_cancelling_completed_session(test_env):
    _, client, clock, db_file = test_env
    _switch(client, "Amit")
    slots = client.get("/api/slots", query_string={"offer_id": "OFR-101"}).get_json()["slots"]
    b = client.post("/api/bookings", json={"offer_id": "OFR-101", "slot_id": slots[0]["id"]}).get_json()["booking"]

    # Advance clock past start and complete as Vinayak
    clock.now = parse_iso(b["start_time"]) + timedelta(minutes=5)
    _switch(client, "Vinayak")
    assert client.post(f"/api/bookings/{b['id']}/complete").status_code == 200

    # Amit tries to cancel the Completed session -> reject
    _switch(client, "Amit")
    res = client.post(f"/api/bookings/{b['id']}/cancel")
    assert res.status_code == 400
    assert "Completed sessions cannot be cancelled" in res.get_json()["error"]
