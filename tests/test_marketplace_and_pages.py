from concurrent.futures import ThreadPoolExecutor
from database import get_connection
from services.booking import create_booking


def test_all_five_pages_render_and_show_identity(test_env):
    _, client, _, _ = test_env
    for path in ("/", "/marketplace", "/wallet", "/sessions", "/mentor"):
        res = client.get(path)
        assert res.status_code == 200
        assert b"SkillSwap" in res.data
        assert b"2601040070" in res.data
        assert b"Vinayak Tokade" in res.data


def test_marketplace_combined_search_filter_and_sort(test_env):
    _, client, _, _ = test_env
    all_offers = client.get("/api/offers").get_json()["offers"]
    assert len(all_offers) >= 12
    assert any(o["open_slots"] == 0 for o in all_offers)

    filtered = client.get(
        "/api/offers",
        query_string={
            "search": "Python",
            "level": "Intermediate",
            "sort": "cost_asc",
        },
    ).get_json()["offers"]
    assert len(filtered) >= 2
    assert all(o["level"] == "Intermediate" for o in filtered)
    costs = [o["credit_cost"] for o in filtered]
    assert costs == sorted(costs)

    cat_filtered = client.get(
        "/api/offers",
        query_string={
            "search": "Python",
            "category": "Coding & Python",
            "level": "Intermediate",
        },
    ).get_json()["offers"]
    assert len(cat_filtered) == 1
    assert cat_filtered[0]["id"] == "OFR-101"

    empty = client.get("/api/offers", query_string={"search": "NonExistentSkillXYZ"}).get_json()["offers"]
    assert empty == []


def test_concurrent_double_booking_prevented(test_env):
    _, client, clock, db_file = test_env
    members = client.get("/api/members").get_json()["members"]
    vinayak_id = next(m["id"] for m in members if m["name"] == "Vinayak")
    amit_id = next(m["id"] for m in members if m["name"] == "Amit")
    slot_id = client.get("/api/slots", query_string={"offer_id": "OFR-104"}).get_json()["slots"][0]["id"]

    def attempt(learner_id):
        conn = get_connection(db_file)
        try:
            return create_booking(conn, learner_id=learner_id, offer_id="OFR-104", slot_id=slot_id, now=clock.now)
        except Exception as exc:
            return exc
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [vinayak_id, amit_id]))

    successes = [r for r in results if isinstance(r, dict)]
    errors = [r for r in results if isinstance(r, Exception)]
    assert len(successes) == 1
    assert len(errors) == 1
