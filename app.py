import os
from typing import Callable
from datetime import datetime
from flask import Flask, jsonify, render_template, request, session
from database import get_connection, init_db
from models import ALLOWED_CATEGORIES, ALLOWED_DURATIONS, ALLOWED_LEVELS, ServiceError
from services.booking import create_booking, get_learner_sessions
from services.cancellation import cancel_booking
from services.marketplace import get_categories, list_offers, list_slots
from services.mentor import complete_booking, create_offer, get_mentor_dashboard
from services.rating import rate_booking
from services.wallet import get_transactions, get_wallet_summary


def create_app(
    db_path: str | None = None,
    clock: Callable[[], datetime] | None = None,
) -> Flask:
    app = Flask(__name__)
    secret_key = os.environ.get("SKILLSWAP_SECRET_KEY")
    if not secret_key and (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
        raise RuntimeError("Set SKILLSWAP_SECRET_KEY in the Vercel project environment variables.")
    app.secret_key = secret_key or "skillswap-local-development-only-change-me"
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool((os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))),
    )
    if db_path:
        app.config["DB_PATH"] = db_path

    def now_fn() -> datetime | None:
        return clock() if clock else None

    def conn_for_app():
        return get_connection(app.config.get("DB_PATH"))

    init_db(app.config.get("DB_PATH"), now=now_fn())

    def get_demo_members(conn):
        rows = conn.execute(
            """
            SELECT m.id, m.name, m.role,
                   COALESCE((SELECT SUM(t.amount) FROM transactions t WHERE t.member_id = m.id), 0) AS balance
            FROM members m
            WHERE m.is_platform = 0
            ORDER BY m.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def get_current_member(conn):
        members = get_demo_members(conn)
        active_id = session.get("member_id")
        for m in members:
            if m["id"] == active_id:
                return m, members
        default_member = members[0]
        session["member_id"] = default_member["id"]
        return default_member, members

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    @app.errorhandler(ServiceError)
    def handle_service_error(err: ServiceError):
        return jsonify({"error": err.message}), err.status_code

    def common_page_context(conn, active_page: str):
        current_member, members = get_current_member(conn)
        recent_txns = get_transactions(conn, current_member["id"])[:5]
        return {
            "active_page": active_page,
            "current_member": current_member,
            "members": members,
            "recent_txns": recent_txns,
        }

    # -----------------
    # Page Routes
    # -----------------

    @app.route("/")
    def index():
        conn = conn_for_app()
        try:
            ctx = common_page_context(conn, "home")
            all_offers = list_offers(conn, sort_by="rating_desc", now=now_fn())
            available_offers = sum(1 for o in all_offers if o["open_slots"] > 0)
            rating_row = conn.execute("SELECT ROUND(AVG(score), 1) AS avg_r FROM ratings").fetchone()
            completed_row = conn.execute("SELECT COUNT(*) AS cnt FROM bookings WHERE status = 'Completed'").fetchone()

            # Feature 4 open offers (prioritizing offers the active member can book immediately)
            open_other = [o for o in all_offers if o["open_slots"] > 0 and o["mentor_id"] != ctx["current_member"]["id"]]
            open_own = [o for o in all_offers if o["open_slots"] > 0 and o["mentor_id"] == ctx["current_member"]["id"]]
            popular_offers = (open_other + open_own + all_offers)[:4]

            stats = {
                "available_offers": available_offers,
                "avg_rating": rating_row["avg_r"] if rating_row and rating_row["avg_r"] is not None else None,
                "completed_sessions": completed_row["cnt"],
                "demo_members": len(ctx["members"]),
            }
            return render_template(
                "index.html",
                **ctx,
                popular_offers=popular_offers,
                stats=stats,
            )
        finally:
            conn.close()

    @app.route("/marketplace")
    def marketplace():
        conn = conn_for_app()
        try:
            ctx = common_page_context(conn, "marketplace")
            categories = sorted(set(ALLOWED_CATEGORIES) | set(get_categories(conn)))
            return render_template(
                "marketplace.html",
                **ctx,
                categories=categories,
                levels=ALLOWED_LEVELS,
                selected_offer_id=request.args.get("offer", ""),
            )
        finally:
            conn.close()

    @app.route("/wallet")
    def wallet():
        conn = conn_for_app()
        try:
            ctx = common_page_context(conn, "wallet")
            return render_template("wallet.html", **ctx)
        finally:
            conn.close()

    @app.route("/sessions")
    def sessions():
        conn = conn_for_app()
        try:
            ctx = common_page_context(conn, "sessions")
            return render_template("sessions.html", **ctx)
        finally:
            conn.close()

    @app.route("/mentor")
    def mentor():
        conn = conn_for_app()
        try:
            ctx = common_page_context(conn, "mentor")
            return render_template(
                "mentor.html",
                **ctx,
                categories=ALLOWED_CATEGORIES,
                levels=ALLOWED_LEVELS,
                durations=ALLOWED_DURATIONS,
            )
        finally:
            conn.close()

    # -----------------
    # REST API Routes
    # -----------------

    @app.route("/api/health", methods=["GET"])
    def api_health():
        return jsonify({"status": "ok"})

    @app.route("/api/members", methods=["GET"])
    def api_members():
        conn = conn_for_app()
        try:
            return jsonify({"members": get_demo_members(conn)})
        finally:
            conn.close()

    @app.route("/api/members/current", methods=["GET"])
    def api_current_member():
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            return jsonify({"member": current_member})
        finally:
            conn.close()

    @app.route("/api/members/switch", methods=["POST"])
    def api_switch_member():
        payload = request.get_json(silent=True) or {}
        member_id = payload.get("member_id")
        if isinstance(member_id, bool) or not isinstance(member_id, int):
            return jsonify({"error": "Invalid member_id"}), 400
        conn = conn_for_app()
        try:
            members = get_demo_members(conn)
            target = next((m for m in members if m["id"] == member_id), None)
            if not target:
                return jsonify({"error": "Member not found"}), 404
            session["member_id"] = target["id"]
            return jsonify({"member": target})
        finally:
            conn.close()

    @app.route("/api/offers", methods=["GET"])
    def api_list_offers():
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            offers = list_offers(
                conn,
                search=request.args.get("search", ""),
                category=request.args.get("category", ""),
                level=request.args.get("level", ""),
                sort_by=request.args.get("sort", "rating_desc"),
                now=now_fn(),
            )
            return jsonify({"offers": offers, "current_member_id": current_member["id"]})
        finally:
            conn.close()

    @app.route("/api/offers", methods=["POST"])
    def api_create_offer():
        payload = request.get_json(silent=True) or {}
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            try:
                duration_minutes = int(payload.get("duration_minutes"))
            except (TypeError, ValueError):
                return jsonify({"error": "Duration must be 30 or 60 minutes."}), 400
            try:
                credit_cost = int(payload.get("credit_cost"))
            except (TypeError, ValueError):
                return jsonify({"error": "Credit cost must be an integer between 1 and 5."}), 400

            offer = create_offer(
                conn,
                mentor_id=current_member["id"],
                title=payload.get("title", ""),
                category=payload.get("category", ""),
                level=payload.get("level", ""),
                duration_minutes=duration_minutes,
                credit_cost=credit_cost,
                description=payload.get("description", ""),
                slots=payload.get("slots", []),
                now=now_fn(),
            )
            return jsonify({"offer": offer, "message": "Skill offer published successfully."}), 201
        finally:
            conn.close()

    @app.route("/api/slots", methods=["GET"])
    def api_slots():
        conn = conn_for_app()
        try:
            include_past = request.args.get("include_past", "false").lower() == "true"
            only_available = request.args.get("only_available", "true").lower() == "true"
            slots = list_slots(
                conn,
                offer_id=request.args.get("offer_id"),
                include_past=include_past,
                only_available=only_available,
                now=now_fn(),
            )
            return jsonify({"slots": slots})
        finally:
            conn.close()

    @app.route("/api/wallet", methods=["GET"])
    def api_wallet():
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            summary = get_wallet_summary(conn, current_member["id"])
            txns = get_transactions(conn, current_member["id"])
            return jsonify({"wallet": summary, "transactions": txns})
        finally:
            conn.close()

    @app.route("/api/wallet/transactions", methods=["GET"])
    def api_wallet_transactions():
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            txns = get_transactions(conn, current_member["id"])
            return jsonify({"transactions": txns})
        finally:
            conn.close()

    @app.route("/api/bookings", methods=["POST"])
    def api_create_booking():
        payload = request.get_json(silent=True) or {}
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            booking = create_booking(
                conn,
                learner_id=current_member["id"],
                offer_id=str(payload.get("offer_id", "")).strip(),
                slot_id=str(payload.get("slot_id", "")).strip(),
                now=now_fn(),
            )
            return jsonify({"booking": booking, "message": "Session booked successfully!"}), 201
        finally:
            conn.close()

    @app.route("/api/sessions", methods=["GET"])
    def api_sessions():
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            sessions_list = get_learner_sessions(conn, current_member["id"], now=now_fn())
            return jsonify({"sessions": sessions_list, "member": current_member})
        finally:
            conn.close()

    @app.route("/api/bookings/<booking_id>/cancel", methods=["POST"])
    def api_cancel_booking(booking_id: str):
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            result = cancel_booking(
                conn,
                booking_id=booking_id,
                actor_member_id=current_member["id"],
                now=now_fn(),
            )
            return jsonify({**result, "message": "Session cancelled and refund processed."})
        finally:
            conn.close()

    @app.route("/api/bookings/<booking_id>/complete", methods=["POST"])
    def api_complete_booking(booking_id: str):
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            result = complete_booking(
                conn,
                booking_id=booking_id,
                actor_mentor_id=current_member["id"],
                now=now_fn(),
            )
            return jsonify({**result, "message": "Session marked completed and credits earned."})
        finally:
            conn.close()

    @app.route("/api/bookings/<booking_id>/rate", methods=["POST"])
    def api_rate_booking(booking_id: str):
        payload = request.get_json(silent=True) or {}
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            raw_score = payload.get("score")
            if isinstance(raw_score, bool):
                return jsonify({"error": "Rating score must be an integer between 1 and 5."}), 400
            try:
                score = int(raw_score)
            except (TypeError, ValueError):
                return jsonify({"error": "Rating score must be an integer between 1 and 5."}), 400

            result = rate_booking(
                conn,
                booking_id=booking_id,
                learner_id=current_member["id"],
                score=score,
                comment=payload.get("comment", ""),
                now=now_fn(),
            )
            return jsonify({**result, "message": "Thank you for rating this session!"}), 201
        finally:
            conn.close()

    @app.route("/api/mentor/dashboard", methods=["GET"])
    def api_mentor_dashboard():
        conn = conn_for_app()
        try:
            current_member, _ = get_current_member(conn)
            dashboard = get_mentor_dashboard(conn, current_member["id"], now=now_fn())
            return jsonify({**dashboard, "member": current_member})
        finally:
            conn.close()

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
