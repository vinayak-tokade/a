import sqlite3
from datetime import datetime
from models import current_utc, to_iso


def list_offers(
    conn: sqlite3.Connection,
    *,
    search: str = "",
    category: str = "",
    level: str = "",
    sort_by: str = "rating_desc",
    now: datetime | None = None,
) -> list[dict]:
    now_iso = to_iso(current_utc(now))

    where_clauses = ["1=1"]
    params: list = [now_iso]

    if search.strip():
        like = f"%{search.strip()}%"
        where_clauses.append("(o.title LIKE ? OR m.name LIKE ? OR o.description LIKE ?)")
        params.extend([like, like, like])

    if category.strip() and category.strip().lower() != "all":
        where_clauses.append("o.category = ?")
        params.append(category.strip())

    if level.strip() and level.strip().lower() != "all":
        where_clauses.append("o.level = ?")
        params.append(level.strip())

    order_map = {
        "cost_asc": "o.credit_cost ASC, avg_rating DESC, open_slots DESC",
        "cost_desc": "o.credit_cost DESC, avg_rating DESC, open_slots DESC",
        "rating_desc": "avg_rating DESC, rating_count DESC, open_slots DESC, o.id ASC",
        "rating_asc": "avg_rating ASC, o.credit_cost ASC, o.id ASC",
        "slots_desc": "open_slots DESC, avg_rating DESC, o.id ASC",
    }
    order_sql = order_map.get(sort_by, order_map["rating_desc"])

    sql = f"""
        SELECT
            o.id,
            o.mentor_id,
            m.name AS mentor_name,
            m.role AS mentor_role,
            o.title,
            o.category,
            o.level,
            o.duration_minutes,
            o.credit_cost,
            o.description,
            o.created_at,
            COALESCE((
                SELECT COUNT(*)
                FROM time_slots ts
                WHERE ts.offer_id = o.id AND ts.is_booked = 0 AND ts.start_time > ?
            ), 0) AS open_slots,
            COALESCE((
                SELECT ROUND(AVG(r.score), 1)
                FROM ratings r
                WHERE r.offer_id = o.id
            ), 0) AS avg_rating,
            COALESCE((
                SELECT COUNT(*)
                FROM ratings r
                WHERE r.offer_id = o.id
            ), 0) AS rating_count
        FROM offers o
        JOIN members m ON m.id = o.mentor_id
        WHERE {' AND '.join(where_clauses)}
        ORDER BY {order_sql}
    """

    offer_rows = conn.execute(sql, params).fetchall()
    offers = [dict(r) for r in offer_rows]

    if not offers:
        return []

    offer_ids = [o["id"] for o in offers]
    placeholders = ",".join("?" for _ in offer_ids)
    slot_rows = conn.execute(
        f"""
        SELECT id, offer_id, start_time, end_time, is_booked
        FROM time_slots
        WHERE offer_id IN ({placeholders}) AND is_booked = 0 AND start_time > ?
        ORDER BY start_time ASC
        """,
        (*offer_ids, now_iso),
    ).fetchall()

    slots_by_offer: dict[str, list[dict]] = {oid: [] for oid in offer_ids}
    for s in slot_rows:
        slots_by_offer[s["offer_id"]].append(dict(s))

    for offer in offers:
        offer["slots"] = slots_by_offer.get(offer["id"], [])
    return offers


def list_slots(
    conn: sqlite3.Connection,
    *,
    offer_id: str | None = None,
    include_past: bool = False,
    only_available: bool = True,
    now: datetime | None = None,
) -> list[dict]:
    now_iso = to_iso(current_utc(now))
    clauses = ["1=1"]
    params: list = []

    if offer_id:
        clauses.append("ts.offer_id = ?")
        params.append(offer_id)
    if only_available:
        clauses.append("ts.is_booked = 0")
    if not include_past:
        clauses.append("ts.start_time > ?")
        params.append(now_iso)

    rows = conn.execute(
        f"""
        SELECT ts.id, ts.offer_id, ts.start_time, ts.end_time, ts.is_booked,
               o.title AS offer_title, o.credit_cost, o.duration_minutes, o.mentor_id
        FROM time_slots ts
        JOIN offers o ON o.id = ts.offer_id
        WHERE {' AND '.join(clauses)}
        ORDER BY ts.start_time ASC
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def get_categories(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT DISTINCT category FROM offers ORDER BY category ASC").fetchall()
    return [r["category"] for r in rows]
