import sqlite3
import uuid
from datetime import datetime
from models import ServiceError, current_utc, parse_iso, to_iso
from services.wallet import get_member_balance, record_transaction


def create_booking(
    conn: sqlite3.Connection,
    *,
    learner_id: int,
    offer_id: str,
    slot_id: str,
    now: datetime | None = None,
) -> dict:
    """Create a booking atomically inside an immediate SQLite write transaction."""
    now_dt = current_utc(now)
    now_iso = to_iso(now_dt)

    if not offer_id or not slot_id:
        raise ServiceError("Offer ID and time slot ID are required.", 400)

    conn.execute("BEGIN IMMEDIATE")
    try:
        learner = conn.execute(
            "SELECT id, name FROM members WHERE id = ? AND is_platform = 0",
            (learner_id,),
        ).fetchone()
        if not learner:
            raise ServiceError("Learner account not found.", 404)

        offer = conn.execute(
            """
            SELECT o.id, o.mentor_id, m.name AS mentor_name, o.title, o.duration_minutes, o.credit_cost
            FROM offers o
            JOIN members m ON m.id = o.mentor_id
            WHERE o.id = ?
            """,
            (offer_id,),
        ).fetchone()
        if not offer:
            raise ServiceError("Skill offer not found.", 404)

        if int(offer["mentor_id"]) == int(learner_id):
            raise ServiceError("You cannot book your own skill offer.", 400)

        slot = conn.execute(
            "SELECT id, offer_id, start_time, end_time, is_booked FROM time_slots WHERE id = ?",
            (slot_id,),
        ).fetchone()
        if not slot or slot["offer_id"] != offer_id:
            raise ServiceError("Selected time slot was not found for this offer.", 404)

        slot_start_dt = parse_iso(slot["start_time"])
        if slot_start_dt <= now_dt:
            raise ServiceError("Cannot book a time slot in the past.", 400)

        if int(slot["is_booked"]) == 1:
            raise ServiceError("This time slot is already booked.", 409)

        existing_slot_booking = conn.execute(
            "SELECT id FROM bookings WHERE slot_id = ? AND status IN ('Booked', 'Completed')",
            (slot_id,),
        ).fetchone()
        if existing_slot_booking:
            raise ServiceError("This time slot is already booked.", 409)

        active_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM bookings WHERE learner_id = ? AND status = 'Booked'",
            (learner_id,),
        ).fetchone()["cnt"]
        if int(active_count) >= 3:
            raise ServiceError(
                "Maximum active bookings reached (3). Complete or cancel an existing session first.",
                400,
            )

        overlap = conn.execute(
            """
            SELECT b.id, o.title, ts.start_time, ts.end_time
            FROM bookings b
            JOIN time_slots ts ON ts.id = b.slot_id
            JOIN offers o ON o.id = b.offer_id
            WHERE b.learner_id = ?
              AND b.status = 'Booked'
              AND ts.start_time < ?
              AND ts.end_time > ?
            LIMIT 1
            """,
            (learner_id, slot["end_time"], slot["start_time"]),
        ).fetchone()
        if overlap:
            raise ServiceError(
                f"This time overlaps with your existing booking '{overlap['title']}' ({overlap['start_time']}).",
                409,
            )

        balance = get_member_balance(conn, learner_id)
        cost = int(offer["credit_cost"])
        if balance < cost:
            raise ServiceError(
                f"Insufficient credits: '{offer['title']}' costs {cost} credits, but you only have {balance}.",
                400,
            )

        updated = conn.execute(
            "UPDATE time_slots SET is_booked = 1 WHERE id = ? AND is_booked = 0",
            (slot_id,),
        )
        if updated.rowcount != 1:
            raise ServiceError("This time slot is already booked.", 409)

        booking_id = f"BKG-{uuid.uuid4().hex[:8].upper()}"
        conn.execute(
            """
            INSERT INTO bookings (
                id, offer_id, slot_id, learner_id, mentor_id, credits_paid,
                status, refunded_credits, forfeited_credits, mentor_paid, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'Booked', 0, 0, 0, ?, ?)
            """,
            (booking_id, offer_id, slot_id, learner_id, offer["mentor_id"], cost, now_iso, now_iso),
        )

        record_transaction(
            conn,
            member_id=learner_id,
            booking_id=booking_id,
            txn_type="Booking deduction",
            amount=-cost,
            description=f"Booked {offer['title']} with {offer['mentor_name']}",
            now=now_dt,
        )

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {
        "id": booking_id,
        "offer_id": offer_id,
        "offer_title": offer["title"],
        "slot_id": slot_id,
        "start_time": slot["start_time"],
        "end_time": slot["end_time"],
        "mentor_name": offer["mentor_name"],
        "credits_paid": cost,
        "status": "Booked",
        "new_balance": get_member_balance(conn, learner_id),
    }


def get_learner_sessions(
    conn: sqlite3.Connection,
    learner_id: int,
    *,
    now: datetime | None = None,
) -> list[dict]:
    now_dt = current_utc(now)
    rows = conn.execute(
        """
        SELECT
            b.id,
            b.offer_id,
            b.slot_id,
            b.learner_id,
            b.mentor_id,
            b.credits_paid,
            b.status,
            b.refunded_credits,
            b.forfeited_credits,
            b.created_at,
            b.updated_at,
            o.title AS skill_title,
            o.category,
            o.level,
            o.duration_minutes,
            m.name AS mentor_name,
            ts.start_time,
            ts.end_time,
            r.score AS rating_score,
            r.comment AS rating_comment
        FROM bookings b
        JOIN offers o ON o.id = b.offer_id
        JOIN members m ON m.id = b.mentor_id
        JOIN time_slots ts ON ts.id = b.slot_id
        LEFT JOIN ratings r ON r.booking_id = b.id
        WHERE b.learner_id = ?
        ORDER BY
            CASE b.status WHEN 'Booked' THEN 0 WHEN 'Completed' THEN 1 ELSE 2 END,
            ts.start_time ASC
        """,
        (learner_id,),
    ).fetchall()

    sessions = []
    for row in rows:
        item = dict(row)
        start_dt = parse_iso(item["start_time"])
        hours_left = (start_dt - now_dt).total_seconds() / 3600.0
        if item["status"] == "Booked":
            if hours_left >= 2.0:
                item["refund_preview"] = item["credits_paid"]
                item["refund_rule"] = "100% refund (>= 2 hrs notice)"
            else:
                item["refund_preview"] = item["credits_paid"] // 2
                item["refund_rule"] = "50% rounded down (< 2 hrs notice)"
            item["can_cancel"] = True
        else:
            item["refund_preview"] = item["refunded_credits"]
            item["refund_rule"] = ""
            item["can_cancel"] = False

        item["can_rate"] = item["status"] == "Completed" and item["rating_score"] is None
        sessions.append(item)

    return sessions
