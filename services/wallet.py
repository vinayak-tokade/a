import sqlite3
import uuid
from datetime import datetime
from models import ServiceError, current_utc, to_iso


def _new_txn_id() -> str:
    return f"TXN-{uuid.uuid4().hex[:8].upper()}"


def get_platform_account_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM members WHERE is_platform = 1 LIMIT 1").fetchone()
    if not row:
        raise ServiceError("Platform escrow account is not configured.", 500)
    return int(row["id"])


def get_member_balance(conn: sqlite3.Connection, member_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS balance FROM transactions WHERE member_id = ?",
        (member_id,),
    ).fetchone()
    return int(row["balance"])


def record_transaction(
    conn: sqlite3.Connection,
    *,
    member_id: int,
    booking_id: str | None,
    txn_type: str,
    amount: int,
    description: str,
    now: datetime | None = None,
) -> str:
    txn_id = _new_txn_id()
    created_at = to_iso(current_utc(now))
    conn.execute(
        """
        INSERT INTO transactions (id, member_id, booking_id, txn_type, amount, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (txn_id, member_id, booking_id, txn_type, int(amount), description, created_at),
    )
    return txn_id


def get_wallet_summary(conn: sqlite3.Connection, member_id: int) -> dict:
    member = conn.execute(
        "SELECT id, name, role FROM members WHERE id = ? AND is_platform = 0",
        (member_id,),
    ).fetchone()
    if not member:
        raise ServiceError("Member not found.", 404)

    agg = conn.execute(
        """
        SELECT
            COALESCE(SUM(amount), 0) AS balance,
            COALESCE(SUM(CASE WHEN txn_type = 'Initial credit' THEN amount ELSE 0 END), 0) AS starter_credits,
            COALESCE(SUM(CASE WHEN txn_type = 'Mentor earning' THEN amount ELSE 0 END), 0) AS total_earned,
            COALESCE(SUM(CASE WHEN txn_type = 'Booking deduction' THEN ABS(amount) ELSE 0 END), 0) AS total_spent,
            COALESCE(SUM(CASE WHEN txn_type = 'Refund' THEN amount ELSE 0 END), 0) AS total_refunded
        FROM transactions
        WHERE member_id = ?
        """,
        (member_id,),
    ).fetchone()

    reconciled = (
        int(agg["starter_credits"])
        + int(agg["total_earned"])
        + int(agg["total_refunded"])
        - int(agg["total_spent"])
    )

    return {
        "member_id": member["id"],
        "member_name": member["name"],
        "balance": int(agg["balance"]),
        "starter_credits": int(agg["starter_credits"]),
        "total_earned": int(agg["total_earned"]),
        "total_spent": int(agg["total_spent"]),
        "total_refunded": int(agg["total_refunded"]),
        "reconciles": reconciled == int(agg["balance"]),
    }


def get_transactions(conn: sqlite3.Connection, member_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, member_id, booking_id, txn_type, amount, description, created_at
        FROM transactions
        WHERE member_id = ?
        ORDER BY created_at DESC, rowid DESC
        """,
        (member_id,),
    ).fetchall()
    return [dict(r) for r in rows]
