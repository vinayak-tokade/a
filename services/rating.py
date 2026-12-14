import sqlite3
import uuid
from datetime import datetime
from models import ServiceError, current_utc, to_iso


def rate_booking(
    conn: sqlite3.Connection,
    *,
    booking_id: str,
    learner_id: int,
    score: int,
    comment: str = "",
    now: datetime | None = None,
) -> dict:
    if isinstance(score, bool) or not isinstance(score, int) or score < 1 or score > 5:
        raise ServiceError("Rating score must be a whole number from 1 to 5.", 400)

    clean_comment = (comment or "").strip()[:300]
    now_iso = to_iso(current_utc(now))

    conn.execute("BEGIN IMMEDIATE")
    try:
        booking = conn.execute(
            """
            SELECT id, offer_id, learner_id, mentor_id, status
            FROM bookings
            WHERE id = ?
            """,
            (booking_id,),
        ).fetchone()
        if not booking:
            raise ServiceError("Booking not found.", 404)

        if int(booking["learner_id"]) != int(learner_id):
            raise ServiceError("Only the learner who attended this session can rate it.", 403)

        if booking["status"] != "Completed":
            raise ServiceError("You can only rate a session after it is marked Completed.", 400)

        existing = conn.execute(
            "SELECT id FROM ratings WHERE booking_id = ?",
            (booking_id,),
        ).fetchone()
        if existing:
            raise ServiceError("You have already rated this completed session.", 409)

        rating_id = f"RAT-{uuid.uuid4().hex[:8].upper()}"
        conn.execute(
            """
            INSERT INTO ratings (id, booking_id, offer_id, learner_id, mentor_id, score, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rating_id, booking_id, booking["offer_id"], learner_id, booking["mentor_id"], score, clean_comment, now_iso),
        )

        stats = conn.execute(
            """
            SELECT ROUND(AVG(score), 1) AS avg_rating, COUNT(*) AS rating_count
            FROM ratings
            WHERE offer_id = ?
            """,
            (booking["offer_id"],),
        ).fetchone()

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {
        "rating_id": rating_id,
        "booking_id": booking_id,
        "offer_id": booking["offer_id"],
        "score": score,
        "comment": clean_comment,
        "offer_avg_rating": stats["avg_rating"],
        "offer_rating_count": stats["rating_count"],
    }
