from datetime import datetime, timedelta
from database import get_connection
from services.mentor import create_offer


def _get_member_id(client, name: str) -> int:
    members = client.get("/api/members").get_json()["members"]
    return next(m["id"] for m in members if m["name"] == name)


def _switch(client, name: str) -> int:
    mid = _get_member_id(client, name)
    res = client.post("/api/members/switch", json={"member_id": mid})
    assert res.status_code == 200
    return mid


def test_scenario_1_book_three_credits_from_ten(test_env):
    _, client, _, _ = test_env
    _switch(client, "Vinayak")
    # OFR-104 is Rahul's offer costing 3 credits
    slots = client.get("/api/slots", query_string={"offer_id": "OFR-104"}).get_json()["slots"]
    res = client.post("/api/bookings", json={"offer_id": "OFR-104", "slot_id": slots[0]["id"]})
    assert res.status_code == 201
    data = res.get_json()
    assert data["booking"]["new_balance"] == 7

    wallet = client.get("/api/wallet").get_json()["wallet"]
    assert wallet["balance"] == 7
    assert wallet["total_spent"] == 3
    assert wallet["reconciles"] is True


def test_scenario_2_reject_insufficient_credits(test_env):
    _, client, _, _ = test_env
    _switch(client, "Vinayak")
    # Spend 6 credits first (3 + 3) so Vinayak has 4 credits left
    s104 = client.get("/api/slots", query_string={"offer_id": "OFR-104"}).get_json()["slots"][0]["id"]
    s107 = client.get("/api/slots", query_string={"offer_id": "OFR-107"}).get_json()["slots"][0]["id"]
    assert client.post("/api/bookings", json={"offer_id": "OFR-104", "slot_id": s104}).status_code == 201
    assert client.post("/api/bookings", json={"offer_id": "OFR-107", "slot_id": s107}).status_code == 201

    assert client.get("/api/wallet").get_json()["wallet"]["balance"] == 4

    # OFR-108 costs 5 credits -> must reject!
    s108 = client.get("/api/slots", query_string={"offer_id": "OFR-108"}).get_json()["slots"][0]["id"]
    res = client.post("/api/bookings", json={"offer_id": "OFR-108", "slot_id": s108})
    assert res.status_code == 400
    assert "Insufficient credits" in res.get_json()["error"]


def test_scenario_3_reject_own_offer(test_env):
    _, client, _, _ = test_env
    _switch(client, "Vinayak")
    # OFR-101 belongs to Vinayak
    slots = client.get("/api/slots", query_string={"offer_id": "OFR-101"}).get_json()["slots"]
    res = client.post("/api/bookings", json={"offer_id": "OFR-101", "slot_id": slots[0]["id"]})
    assert res.status_code == 400
    assert "own skill offer" in res.get_json()["error"]


def test_scenario_4_reject_already_occupied_slot(test_env):
    _, client, _, _ = test_env
    slots = client.get("/api/slots", query_string={"offer_id": "OFR-104"}).get_json()["slots"]
    slot_id = slots[0]["id"]

    _switch(client, "Vinayak")
    assert client.post("/api/bookings", json={"offer_id": "OFR-104", "slot_id": slot_id}).status_code == 201

    _switch(client, "Amit")
    res = client.post("/api/bookings", json={"offer_id": "OFR-104", "slot_id": slot_id})
    assert res.status_code == 409
    assert "already booked" in res.get_json()["error"]


def test_scenario_5_reject_fourth_active_booking(test_env):
    _, client, clock, db_file = test_env
    _switch(client, "Amit")

    # Create 4 cheap 1-credit offers with distinct non-overlapping future slots
    conn = get_connection(db_file)
    try:
        priya_id = _get_member_id(client, "Priya")
        offer_slots = []
        for idx in range(4):
            dt = (clock.now + timedelta(days=idx + 1, hours=1)).strftime("%Y-%m-%dT%H:%M:%S")
            ofr = create_offer(
                conn,
                mentor_id=priya_id,
                title=f"Micro Skill {idx + 1}",
                category="Coding & Python",
                level="Beginner",
                duration_minutes=30,
                credit_cost=1,
                description="Quick 30 min session",
                slots=[dt],
                now=clock.now,
            )
            offer_slots.append((ofr["id"], ofr["slots"][0]["id"]))
    finally:
        conn.close()

    for i in range(3):
        r = client.post("/api/bookings", json={"offer_id": offer_slots[i][0], "slot_id": offer_slots[i][1]})
        assert r.status_code == 201

    r4 = client.post("/api/bookings", json={"offer_id": offer_slots[3][0], "slot_id": offer_slots[3][1]})
    assert r4.status_code == 400
    assert "Maximum active bookings reached (3)" in r4.get_json()["error"]


def test_scenario_6_reject_overlapping_bookings(test_env):
    _, client, clock, db_file = test_env
    conn = get_connection(db_file)
    try:
        rahul_id = _get_member_id(client, "Rahul")
        priya_id = _get_member_id(client, "Priya")
        t1 = (clock.now + timedelta(days=2, hours=2)).strftime("%Y-%m-%dT%H:%M:%S")
        t2 = (clock.now + timedelta(days=2, hours=2, minutes=30)).strftime("%Y-%m-%dT%H:%M:%S")
        o1 = create_offer(
            conn, mentor_id=rahul_id, title="Overlap A", category="Design & UI",
            level="Beginner", duration_minutes=60, credit_cost=1, description="Desc A", slots=[t1], now=clock.now
        )
        o2 = create_offer(
            conn, mentor_id=priya_id, title="Overlap B", category="Data & AI",
            level="Beginner", duration_minutes=60, credit_cost=1, description="Desc B", slots=[t2], now=clock.now
        )
    finally:
        conn.close()

    _switch(client, "Vinayak")
    assert client.post("/api/bookings", json={"offer_id": o1["id"], "slot_id": o1["slots"][0]["id"]}).status_code == 201

    r2 = client.post("/api/bookings", json={"offer_id": o2["id"], "slot_id": o2["slots"][0]["id"]})
    assert r2.status_code == 409
    assert "overlaps" in r2.get_json()["error"].lower()


def test_reject_past_slot_and_empty_slot_offer(test_env):
    _, client, clock, db_file = test_env
    # Scenario 13: Create an offer without a slot -> reject
    _switch(client, "Vinayak")
    res_no_slot = client.post(
        "/api/offers",
        json={
            "title": "No Slot Offer",
            "category": "Coding & Python",
            "level": "Beginner",
            "duration_minutes": 30,
            "credit_cost": 2,
            "description": "Missing slots",
            "slots": [],
        },
    )
    assert res_no_slot.status_code == 400
    assert "At least one" in res_no_slot.get_json()["error"]

    # Reject booking a slot in the past (OFR-113 has a slot at clock.now - 3h)
    conn = get_connection(db_file)
    try:
        past_slot = conn.execute("SELECT id FROM time_slots WHERE offer_id = 'OFR-113'").fetchone()["id"]
    finally:
        conn.close()

    res_past = client.post("/api/bookings", json={"offer_id": "OFR-113", "slot_id": past_slot})
    assert res_past.status_code == 400
    assert "past" in res_past.get_json()["error"].lower()
