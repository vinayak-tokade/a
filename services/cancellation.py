import sqlite3
from datetime import datetime
from models import ServiceError, current_utc, parse_iso, to_iso
from services.wallet import get_member_balance, get_platform_account_id, record_transaction


def calculate_refund(credits_paid: int, slot_start: datetime, cancel_time: datetime) -> tuple[int, int]:
    """
    Apply the official two-hour cancellation rule:
    - >= 2 hours before start: 100% refund, 0 forfeited
    - < 2 hours before start: 50% refund rounded down, remainder held by Platform Escrow
    """
    seconds_until_start = (slot_start - cancel_time).total_seconds()
    if seconds_until_start >= 7200:
        return credits_paid, 0
    refund = credits_paid // 2
    forfeited = credits_paid - refund
    return refund, forfeited


def cancel_booking(
    conn: sqlite3.Connection,
    *,
    booking_id: str,
    actor_member_id: int,
    now: datetime | None = None,
) -> dict:
    now_dt = current_utc(now)
    now_iso = to_iso(now_dt)

    conn.execute("BEGIN IMMEDIATE")
    try:
        booking = conn.execute(
            """
            SELECT b.id, b.offer_id, b.slot_id, b.learner_id, b.mentor_id, b.credits_paid,
                   b.status, ts.start_time, o.title AS offer_title
            FROM bookings b
            JOIN time_slots ts ON ts.id = b.slot_id
            JOIN offers o ON o.id = b.offer_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()
        if not booking:
            raise ServiceError("Booking not found.", 404)

        if int(booking["learner_id"]) != int(actor_member_id):
            raise ServiceError("Only the learner who made this booking can cancel it.", 403)

        if booking["status"] == "Completed":
            raise ServiceError("Completed sessions cannot be cancelled.", 400)

        if booking["status"] == "Cancelled":
            raise ServiceError("This booking has already been cancelled.", 400)

        existing_refund = conn.execute(
            "SELECT id FROM transactions WHERE booking_id = ? AND txn_type = 'Refund'",
            (booking_id,),
        ).fetchone()
        if existing_refund:
            raise ServiceError("Refund already processed for this booking.", 409)

        slot_start_dt = parse_iso(booking["start_time"])
        credits_paid = int(booking["credits_paid"])
        refund, forfeited = calculate_refund(credits_paid, slot_start_dt, now_dt)

        updated = conn.execute(
            """
            UPDATE bookings
            SET status = 'Cancelled', refunded_credits = ?, forfeited_credits = ?, updated_at = ?
            WHERE id = ? AND status = 'Booked'
            """,
            (refund, forfeited, now_iso, booking_id),
        )
        if updated.rowcount != 1:
            raise ServiceError("Booking status changed; cancellation aborted.", 409)

        conn.execute(
            "UPDATE time_slots SET is_booked = 0 WHERE id = ?",
            (booking["slot_id"],),
        )

        if refund > 0:
            record_transaction(
                conn,
                member_id=int(booking["learner_id"]),
                booking_id=booking_id,
                txn_type="Refund",
                amount=refund,
                description=f"Refund for cancelled session: {booking['offer_title']}",
                now=now_dt,
            )

        if forfeited > 0:
            platform_id = get_platform_account_id(conn)
            record_transaction(
                conn,
                member_id=platform_id,
                booking_id=booking_id,
                txn_type="Platform forfeiture",
                amount=forfeited,
                description=f"Late-cancellation fee (<2h) held for {booking['offer_title']}",
                now=now_dt,
            )

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {
        "booking_id": booking_id,
        "status": "Cancelled",
        "refunded_credits": refund,
        "forfeited_credits": forfeited,
        "new_balance": get_member_balance(conn, int(booking["learner_id"])),
    }
