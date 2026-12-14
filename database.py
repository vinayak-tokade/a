import os
import sqlite3
from datetime import datetime, timedelta, timezone

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "skillswap.db")


def get_db_path() -> str:
    configured_path = os.environ.get("SKILLSWAP_DB_PATH")
    if configured_path:
        return configured_path
    # Vercel's function filesystem is read-only except for /tmp. This is suitable
    # only for a demo deployment; use a managed database for durable production data.
    if (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
        return "/tmp/skillswap.db"
    return DEFAULT_DB_PATH


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    parent_dir = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent_dir, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,
    is_platform INTEGER NOT NULL DEFAULT 0 CHECK (is_platform IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offers (
    id TEXT PRIMARY KEY,
    mentor_id INTEGER NOT NULL REFERENCES members(id),
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('Beginner', 'Intermediate', 'Advanced')),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes IN (30, 60)),
    credit_cost INTEGER NOT NULL CHECK (credit_cost BETWEEN 1 AND 5),
    description TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS time_slots (
    id TEXT PRIMARY KEY,
    offer_id TEXT NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    is_booked INTEGER NOT NULL DEFAULT 0 CHECK (is_booked IN (0, 1)),
    UNIQUE (offer_id, start_time)
);

CREATE TABLE IF NOT EXISTS bookings (
    id TEXT PRIMARY KEY,
    offer_id TEXT NOT NULL REFERENCES offers(id),
    slot_id TEXT NOT NULL REFERENCES time_slots(id),
    learner_id INTEGER NOT NULL REFERENCES members(id),
    mentor_id INTEGER NOT NULL REFERENCES members(id),
    credits_paid INTEGER NOT NULL CHECK (credits_paid BETWEEN 1 AND 5),
    status TEXT NOT NULL CHECK (status IN ('Booked', 'Completed', 'Cancelled')),
    refunded_credits INTEGER NOT NULL DEFAULT 0,
    forfeited_credits INTEGER NOT NULL DEFAULT 0,
    mentor_paid INTEGER NOT NULL DEFAULT 0 CHECK (mentor_paid IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id),
    booking_id TEXT REFERENCES bookings(id),
    txn_type TEXT NOT NULL CHECK (
        txn_type IN ('Initial credit', 'Booking deduction', 'Refund', 'Mentor earning', 'Platform forfeiture')
    ),
    amount INTEGER NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ratings (
    id TEXT PRIMARY KEY,
    booking_id TEXT NOT NULL UNIQUE REFERENCES bookings(id),
    offer_id TEXT NOT NULL REFERENCES offers(id),
    learner_id INTEGER NOT NULL REFERENCES members(id),
    mentor_id INTEGER NOT NULL REFERENCES members(id),
    score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_offers_mentor ON offers(mentor_id);
CREATE INDEX IF NOT EXISTS idx_offers_category_level ON offers(category, level);
CREATE INDEX IF NOT EXISTS idx_slots_offer_time ON time_slots(offer_id, start_time);
CREATE INDEX IF NOT EXISTS idx_bookings_learner_status ON bookings(learner_id, status);
CREATE INDEX IF NOT EXISTS idx_bookings_mentor_status ON bookings(mentor_id, status);
CREATE INDEX IF NOT EXISTS idx_transactions_member_time ON transactions(member_id, created_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS idx_active_slot_booking
    ON bookings(slot_id)
    WHERE status IN ('Booked', 'Completed');

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_deduction_per_booking
    ON transactions(booking_id)
    WHERE txn_type = 'Booking deduction';

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_refund_per_booking
    ON transactions(booking_id, member_id)
    WHERE txn_type = 'Refund';

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_mentor_earning_per_booking
    ON transactions(booking_id)
    WHERE txn_type = 'Mentor earning';

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_forfeiture_per_booking
    ON transactions(booking_id)
    WHERE txn_type = 'Platform forfeiture';
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%S")


def init_db(db_path: str | None = None, now: datetime | None = None) -> None:
    """Create tables if missing and seed initial demo data only on an empty database."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        member_count = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        if member_count == 0:
            seed_data(conn, now=now)
    finally:
        conn.close()


def seed_data(conn: sqlite3.Connection, now: datetime | None = None) -> None:
    base_now = (now or datetime.now(timezone.utc)).replace(minute=0, second=0, microsecond=0)
    created_iso = base_now.strftime("%Y-%m-%dT%H:%M:%S")

    conn.execute("BEGIN")
    try:
        members = [
            ("Vinayak", "Full-Stack & Python Mentor", 0),
            ("Rahul", "Frontend & UI/UX Peer", 0),
            ("Priya", "Data Science & AI Peer", 0),
            ("Amit", "DevOps & Systems Peer", 0),
            ("Platform Escrow", "Held Late-Cancellation Account", 1),
        ]
        member_ids: dict[str, int] = {}
        for name, role, is_platform in members:
            cur = conn.execute(
                "INSERT INTO members (name, role, is_platform, created_at) VALUES (?, ?, ?, ?)",
                (name, role, is_platform, created_iso),
            )
            member_ids[name] = cur.lastrowid

        # Seed 10 initial credits for each of the 4 demo members
        txn_seq = 1
        for name in ("Vinayak", "Rahul", "Priya", "Amit"):
            conn.execute(
                """
                INSERT INTO transactions (id, member_id, booking_id, txn_type, amount, description, created_at)
                VALUES (?, ?, NULL, 'Initial credit', 10, ?, ?)
                """,
                (
                    f"TXN-{1000 + txn_seq}",
                    member_ids[name],
                    "Welcome bonus: 10 starter SkillSwap credits",
                    created_iso,
                ),
            )
            txn_seq += 1

        # 13 fictional skill offers (12+ available, plus 1 fully booked to demonstrate Fully Booked state)
        offers = [
            ("OFR-101", "Vinayak", "Python & Flask REST APIs", "Coding & Python", "Intermediate", 60, 3,
             "Build clean Flask routes, SQLite schemas, and structured JSON error handling from scratch."),
            ("OFR-102", "Vinayak", "SQLite Schema & Query Design", "Databases", "Beginner", 30, 2,
             "Learn primary keys, foreign keys, indexes, and transactional SQLite patterns."),
            ("OFR-103", "Vinayak", "Git & GitHub Workflow Mastery", "DevOps & Tools", "Beginner", 30, 1,
             "Branching, clean commit messages, pull requests, and resolving merge conflicts confidently."),
            ("OFR-104", "Rahul", "Responsive CSS & Dark UI Design", "Design & UI", "Intermediate", 60, 3,
             "Craft deep-navy SaaS layouts with CSS Grid, Flexbox, accessible contrast, and clean spacing."),
            ("OFR-105", "Rahul", "Vanilla JavaScript & Fetch API", "Web Development", "Beginner", 60, 2,
             "Connect HTML/CSS interfaces to REST APIs cleanly without heavy frontend frameworks."),
            ("OFR-106", "Rahul", "Figma Wireframing for Developers", "Design & UI", "Beginner", 30, 2,
             "Turn rough project ideas into structured component layouts in 30 minutes."),
            ("OFR-107", "Priya", "Pandas & Data Cleaning Essentials", "Data & AI", "Intermediate", 60, 3,
             "Clean messy CSV datasets, handle missing values, and build fast summary tables in Python."),
            ("OFR-108", "Priya", "Machine Learning Project Structure", "Data & AI", "Advanced", 60, 5,
             "Train-test splits, scikit-learn pipelines, and avoiding data leakage in college ML projects."),
            ("OFR-109", "Priya", "SQL Analytics & Window Functions", "Databases", "Intermediate", 30, 2,
             "Write analytical SQL queries with GROUP BY, CTEs, and ranking functions."),
            ("OFR-110", "Amit", "Linux CLI & Shell Scripting", "DevOps & Tools", "Beginner", 30, 1,
             "Navigate terminals fast, inspect logs, manage virtual environments, and automate repetitive tasks."),
            ("OFR-111", "Amit", "Automated Testing with Pytest", "Coding & Python", "Intermediate", 60, 3,
             "Write reliable unit & API tests using fixtures, monkeypatching, and isolated test databases."),
            ("OFR-112", "Amit", "Deploying Python Apps on Render", "DevOps & Tools", "Intermediate", 60, 4,
             "Configure gunicorn, requirements.txt, environment variables, and persistent storage."),
            ("OFR-113", "Rahul", "Accessibility & Mobile UX Audit", "Design & UI", "Advanced", 30, 4,
             "Live review of your app's keyboard navigation, contrast, and responsive breakpoints."),
        ]

        for oid, mentor_name, title, category, level, duration, cost, desc in offers:
            conn.execute(
                """
                INSERT INTO offers (id, mentor_id, title, category, level, duration_minutes, credit_cost, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, member_ids[mentor_name], title, category, level, duration, cost, desc, created_iso),
            )

        # Create upcoming slots across the next 7 days for OFR-101..OFR-112
        # For OFR-113, create 1 slot that is already booked (Fully Booked demo)
        slot_seq = 1
        day_offsets = [1, 2, 4]
        for idx, (oid, mentor_name, title, category, level, duration, cost, desc) in enumerate(offers):
            if oid == "OFR-113":
                # Keep one expired slot so open future slots = 0 ("Fully Booked") without orphan is_booked=1
                s_start = base_now - timedelta(hours=3)
                s_end = s_start + timedelta(minutes=duration)
                slot_id = f"SLT-{200 + slot_seq}"
                slot_seq += 1
                conn.execute(
                    "INSERT INTO time_slots (id, offer_id, start_time, end_time, is_booked) VALUES (?, ?, ?, ?, 0)",
                    (slot_id, oid, s_start.strftime("%Y-%m-%dT%H:%M:%S"), s_end.strftime("%Y-%m-%dT%H:%M:%S")),
                )
                continue

            for d_idx, day_off in enumerate(day_offsets):
                hour_off = 10 + ((idx + d_idx * 2) % 8)
                s_start = base_now + timedelta(days=day_off, hours=hour_off)
                s_end = s_start + timedelta(minutes=duration)
                slot_id = f"SLT-{200 + slot_seq}"
                slot_seq += 1
                conn.execute(
                    "INSERT INTO time_slots (id, offer_id, start_time, end_time, is_booked) VALUES (?, ?, ?, ?, 0)",
                    (slot_id, oid, s_start.strftime("%Y-%m-%dT%H:%M:%S"), s_end.strftime("%Y-%m-%dT%H:%M:%S")),
                )

        # Seed 2 balanced past completed & rated sessions between Rahul and Priya
        # Rahul paid Priya 2 credits, Priya paid Rahul 2 credits -> both remain at 10 credits & 0 active bookings!
        past_1_start = (base_now - timedelta(days=2, hours=4)).strftime("%Y-%m-%dT%H:%M:%S")
        past_1_end = (base_now - timedelta(days=2, hours=3)).strftime("%Y-%m-%dT%H:%M:%S")
        past_2_start = (base_now - timedelta(days=1, hours=5)).strftime("%Y-%m-%dT%H:%M:%S")
        past_2_end = (base_now - timedelta(days=1, hours=4)).strftime("%Y-%m-%dT%H:%M:%S")

        s_past_1 = f"SLT-{200 + slot_seq}"
        slot_seq += 1
        s_past_2 = f"SLT-{200 + slot_seq}"
        slot_seq += 1

        conn.execute(
            "INSERT INTO time_slots (id, offer_id, start_time, end_time, is_booked) VALUES (?, 'OFR-109', ?, ?, 1)",
            (s_past_1, past_1_start, past_1_end),
        )
        conn.execute(
            "INSERT INTO time_slots (id, offer_id, start_time, end_time, is_booked) VALUES (?, 'OFR-105', ?, ?, 1)",
            (s_past_2, past_2_start, past_2_end),
        )

        # Booking 1: Rahul learns SQL Analytics (OFR-109) from Priya for 2 credits
        conn.execute(
            """
            INSERT INTO bookings (id, offer_id, slot_id, learner_id, mentor_id, credits_paid, status, refunded_credits, forfeited_credits, mentor_paid, created_at, updated_at)
            VALUES ('BKG-901', 'OFR-109', ?, ?, ?, 2, 'Completed', 0, 0, 1, ?, ?)
            """,
            (s_past_1, member_ids["Rahul"], member_ids["Priya"], past_1_start, past_1_end),
        )
        conn.execute(
            """
            INSERT INTO transactions (id, member_id, booking_id, txn_type, amount, description, created_at)
            VALUES (?, ?, 'BKG-901', 'Booking deduction', -2, 'Booked SQL Analytics & Window Functions', ?)
            """,
            (f"TXN-{1000 + txn_seq}", member_ids["Rahul"], past_1_start),
        )
        txn_seq += 1
        conn.execute(
            """
            INSERT INTO transactions (id, member_id, booking_id, txn_type, amount, description, created_at)
            VALUES (?, ?, 'BKG-901', 'Mentor earning', 2, 'Completed session: SQL Analytics & Window Functions', ?)
            """,
            (f"TXN-{1000 + txn_seq}", member_ids["Priya"], past_1_end),
        )
        txn_seq += 1
        conn.execute(
            """
            INSERT INTO ratings (id, booking_id, offer_id, learner_id, mentor_id, score, comment, created_at)
            VALUES ('RAT-901', 'BKG-901', 'OFR-109', ?, ?, 5, 'Super clear explanation of CTEs and window functions.', ?)
            """,
            (member_ids["Rahul"], member_ids["Priya"], past_1_end),
        )

        # Booking 2: Priya learns Vanilla JS (OFR-105) from Rahul for 2 credits
        conn.execute(
            """
            INSERT INTO bookings (id, offer_id, slot_id, learner_id, mentor_id, credits_paid, status, refunded_credits, forfeited_credits, mentor_paid, created_at, updated_at)
            VALUES ('BKG-902', 'OFR-105', ?, ?, ?, 2, 'Completed', 0, 0, 1, ?, ?)
            """,
            (s_past_2, member_ids["Priya"], member_ids["Rahul"], past_2_start, past_2_end),
        )
        conn.execute(
            """
            INSERT INTO transactions (id, member_id, booking_id, txn_type, amount, description, created_at)
            VALUES (?, ?, 'BKG-902', 'Booking deduction', -2, 'Booked Vanilla JavaScript & Fetch API', ?)
            """,
            (f"TXN-{1000 + txn_seq}", member_ids["Priya"], past_2_start),
        )
        txn_seq += 1
        conn.execute(
            """
            INSERT INTO transactions (id, member_id, booking_id, txn_type, amount, description, created_at)
            VALUES (?, ?, 'BKG-902', 'Mentor earning', 2, 'Completed session: Vanilla JavaScript & Fetch API', ?)
            """,
            (f"TXN-{1000 + txn_seq}", member_ids["Rahul"], past_2_end),
        )
        txn_seq += 1
        conn.execute(
            """
            INSERT INTO ratings (id, booking_id, offer_id, learner_id, mentor_id, score, comment, created_at)
            VALUES ('RAT-902', 'BKG-902', 'OFR-105', ?, ?, 5, 'Great practical examples of fetch and DOM updates.', ?)
            """,
            (member_ids["Priya"], member_ids["Rahul"], past_2_end),
        )

        # Seed a few additional ratings on other offers? Keep ratings strictly tied 1:1 to completed bookings!
        # Let's add 1 more balanced completed pair? Actually 2 completed sessions + 5.0 average rating is 100% genuine and reconciles perfectly!
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
