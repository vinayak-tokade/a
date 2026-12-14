import sqlite3
import uuid
from datetime import datetime, timedelta
from models import (
    ALLOWED_DURATIONS,
    ALLOWED_LEVELS,
    ServiceError,
    current_utc,
    parse_iso,
    to_iso,
)
from services.wallet import get_member_balance, record_transaction


def create_offer(
    conn: sqlite3.Connection,
    *,
    mentor_id: int,
    title: str,
    category: str,
    level: str,
    duration_minutes: int,
    credit_cost: int,
    description: str,
    slots: list[str],
    now: datetime | None = None,
) -> dict:
    now_dt = current_utc(now)
    now_iso = to_iso(now_dt)

    clean_title = (title or "").strip()
    clean_category = (category or "").strip()
    clean_level = (level or "").strip()
    clean_desc = (description or "").strip()

    if not clean_title:
        raise ServiceError("Skill title is required.", 400)
    if not clean_category:
        raise ServiceError("Category is required.", 400)
    if not clean_desc:
        raise ServiceError("Description is required.", 400)
    if clean_level not in ALLOWED_LEVELS:
        raise ServiceError(f"Level must be one of: {', '.join(ALLOWED_LEVELS)}.", 400)

    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int) or duration_minutes not in ALLOWED_DURATIONS:
        raise ServiceError("Duration must be either 30 or 60 minutes.", 400)

    if isinstance(credit_cost, bool) or not isinstance(credit_cost, int) or credit_cost < 1 or credit_cost > 5:
        raise ServiceError("Credit cost must be an integer between 1 and 5.", 400)

    if not isinstance(slots, list) or len(slots) == 0:
        raise ServiceError("At least one available future time slot is required.", 400)

    parsed_slots: list[tuple[str, str]] = []
    seen_starts: set[str] = set()
    for raw_slot in slots:
        start_dt = parse_iso(str(raw_slot))
        if start_dt <= now_dt:
            raise ServiceError(f"Slot '{raw_slot}' must be in the future.", 400)
        start_iso = to_iso(start_dt)
        if start_iso in seen_starts:
            raise ServiceError(f"Duplicate slot time '{start_iso}' is not allowed.", 400)
        seen_starts.add(start_iso)
        end_iso = to_iso(start_dt + timedelta(minutes=duration_minutes))
        parsed_slots.append((start_iso, end_iso))

    conn.execute("BEGIN IMMEDIATE")
    try:
        mentor = conn.execute(
            "SELECT id, name FROM members WHERE id = ? AND is_platform = 0",
            (mentor_id,),
        ).fetchone()
        if not mentor:
            raise ServiceError("Mentor account not found.", 404)

        offer_id = f"OFR-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            INSERT INTO offers (
                id, mentor_id, title, category, level, duration_minutes,
                credit_cost, description, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                offer_id,
                mentor_id,
                clean_title,
                clean_category,
                clean_level,
                duration_minutes,
                credit_cost,
                clean_desc,
                now_iso,
            ),
        )

        created_slots = []
        for start_iso, end_iso in parsed_slots:
            slot_id = f"SLT-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(
                """
                INSERT INTO time_slots (id, offer_id, start_time, end_time, is_booked)
                VALUES (?, ?, ?, ?, 0)
                """,
                (slot_id, offer_id, start_iso, end_iso),
            )
            created_slots.append({"id": slot_id, "start_time": start_iso, "end_time": end_iso})

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {
        "id": offer_id,
        "mentor_id": mentor_id,
        "mentor_name": mentor["name"],
        "title": clean_title,
        "category": clean_category,
        "level": clean_level,
        "duration_minutes": duration_minutes,
        "credit_cost": credit_cost,
        "description": clean_desc,
        "slots": created_slots,
    }


def complete_booking(
    conn: sqlite3.Connection,
    *,
    booking_id: str,
    actor_mentor_id: int,
    now: datetime | None = None,
) -> dict:
    now_dt = current_utc(now)
    now_iso = to_iso(now_dt)

    conn.execute("BEGIN IMMEDIATE")
    try:
        booking = conn.execute(
            """
            SELECT b.id, b.offer_id, b.slot_id, b.learner_id, b.mentor_id, b.credits_paid,
                   b.status, b.mentor_paid, ts.start_time, o.title AS offer_title,
                   lm.name AS learner_name
            FROM bookings b
            JOIN time_slots ts ON ts.id = b.slot_id
            JOIN offers o ON o.id = b.offer_id
            JOIN members lm ON lm.id = b.learner_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()
        if not booking:
            raise ServiceError("Booking not found.", 404)

        if int(booking["mentor_id"]) != int(actor_mentor_id):
            raise ServiceError("Only the mentor of this offer can mark the session completed.", 403)

        if booking["status"] == "Cancelled":
            raise ServiceError("Cancelled sessions cannot be completed.", 400)

        if booking["status"] == "Completed" or int(booking["mentor_paid"]) == 1:
            raise ServiceError("This session has already been completed.", 400)

        slot_start_dt = parse_iso(booking["start_time"])
        if now_dt < slot_start_dt:
            raise ServiceError("Cannot complete a session before its scheduled start time.", 400)

        existing_earning = conn.execute(
            "SELECT id FROM transactions WHERE booking_id = ? AND txn_type = 'Mentor earning'",
            (booking_id,),
        ).fetchone()
        if existing_earning:
            raise ServiceError("Mentor earning has already been credited for this booking.", 409)

        updated = conn.execute(
            """
            UPDATE bookings
            SET status = 'Completed', mentor_paid = 1, updated_at = ?
            WHERE id = ? AND status = 'Booked' AND mentor_paid = 0
            """,
            (now_iso, booking_id),
        )
        if updated.rowcount != 1:
            raise ServiceError("Session completion conflict; please refresh.", 409)

        earned = int(booking["credits_paid"])
        record_transaction(
            conn,
            member_id=int(booking["mentor_id"]),
            booking_id=booking_id,
            txn_type="Mentor earning",
            amount=earned,
            description=f"Completed '{booking['offer_title']}' for {booking['learner_name']}",
            now=now_dt,
        )

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {
        "booking_id": booking_id,
        "status": "Completed",
        "credits_earned": earned,
        "new_balance": get_member_balance(conn, int(booking["mentor_id"])),
    }


def get_mentor_dashboard(
    conn: sqlite3.Connection,
    mentor_id: int,
    *,
    now: datetime | None = None,
) -> dict:
    now_dt = current_utc(now)
    now_iso = to_iso(now_dt)

    offer_rows = conn.execute(
        """
        SELECT o.id, o.title, o.category, o.level, o.duration_minutes, o.credit_cost, o.description, o.created_at,
               COALESCE((
                   SELECT COUNT(*) FROM time_slots ts
                   WHERE ts.offer_id = o.id AND ts.is_booked = 0 AND ts.start_time > ?
               ), 0) AS open_slots,
               COALESCE((SELECT COUNT(*) FROM time_slots ts WHERE ts.offer_id = o.id), 0) AS total_slots,
               COALESCE((SELECT ROUND(AVG(r.score), 1) FROM ratings r WHERE r.offer_id = o.id), 0) AS avg_rating,
               COALESCE((SELECT COUNT(*) FROM ratings r WHERE r.offer_id = o.id), 0) AS rating_count
        FROM offers o
        WHERE o.mentor_id = ?
        ORDER BY o.created_at DESC, o.id ASC
        """,
        (now_iso, mentor_id),
    ).fetchall()

    booking_rows = conn.execute(
        """
        SELECT b.id, b.offer_id, b.slot_id, b.credits_paid, b.status, b.mentor_paid,
               o.title AS skill_title, o.duration_minutes,
               lm.id AS learner_id, lm.name AS learner_name, lm.role AS learner_role,
               ts.start_time, ts.end_time
        FROM bookings b
        JOIN offers o ON o.id = b.offer_id
        JOIN members lm ON lm.id = b.learner_id
        JOIN time_slots ts ON ts.id = b.slot_id
        WHERE b.mentor_id = ?
        ORDER BY ts.start_time ASC
        """,
        (mentor_id,),
    ).fetchall()

    bookings = []
    for row in booking_rows:
        item = dict(row)
        start_dt = parse_iso(item["start_time"])
        item["can_complete"] = item["status"] == "Booked" and now_dt >= start_dt
        bookings.append(item)

    return {
        "offers": [dict(r) for r in offer_rows],
        "bookings": bookings,
    }
