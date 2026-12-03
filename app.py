import os
import re
import random
from datetime import datetime, timedelta

from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from functools import wraps
import hmac
import hashlib
from threading import Lock
from dotenv import load_dotenv
from sqlalchemy import inspect, text

from database.database import db, User, ReminderLog, WaterEntry
from services.scheduler import start_scheduler, send_scheduled_reminder

load_dotenv()

app = Flask(__name__)
scheduler_run_lock = Lock()

app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY")

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"

if not app.config["SECRET_KEY"]:
    raise RuntimeError("FLASK_SECRET_KEY is not configured.")

database_url = os.getenv("DATABASE_URL", "sqlite:///hydroreminder.db")

# requirements.txt installs psycopg 3, so name that driver explicitly.
for prefix in ("postgres://", "postgresql://"):
    if database_url.startswith(prefix):
        database_url = database_url.replace(prefix, "postgresql+psycopg://", 1)
        break

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

LOGIN_PASSWORD = os.getenv("HYDRO_PASSWORD")


def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not LOGIN_PASSWORD:
            return jsonify(success=False, message="Authentication is not configured."), 500

        if not session.get("authenticated"):
            return jsonify(success=False, message="Please log in first."), 401

        return func(*args, **kwargs)

    return wrapper


# CREATE DATABASE TABLES AND UPDATE EXISTING DATABASE

with app.app_context():
    db.create_all()

    columns = {
        column["name"]
        for column in inspect(db.engine).get_columns("user")
    }

    if "daily_goal_ml" not in columns:
        with db.engine.begin() as connection:
            connection.execute(
                text(
                    'ALTER TABLE "user" ADD COLUMN daily_goal_ml INTEGER DEFAULT 2000'
                )
            )

    reminder_columns = {
        column["name"]
        for column in inspect(db.engine).get_columns("reminder_log")
    }

    if "whatsapp_message_id" not in reminder_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE reminder_log "
                    "ADD COLUMN whatsapp_message_id VARCHAR(255)"
                )
            )

    with db.engine.begin() as connection:
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "ix_reminder_log_whatsapp_message_id "
                "ON reminder_log (whatsapp_message_id)"
            )
        )


# LOGIN AND LOGOUT

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        password = request.form.get("password", "")

        if LOGIN_PASSWORD and hmac.compare_digest(password, LOGIN_PASSWORD):
            session["authenticated"] = True
            return jsonify(success=True)

        return jsonify(success=False, message="Incorrect password."), 401

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(success=True)


# SECURE SCHEDULER ENDPOINT

@app.route("/api/scheduler/run", methods=["POST"])
def run_scheduler():
    scheduler_secret = os.getenv("SCHEDULER_SECRET", "")
    auth_header = request.headers.get("Authorization", "")

    if not scheduler_secret or not hmac.compare_digest(
        auth_header, f"Bearer {scheduler_secret}"
    ):
        return jsonify(success=False, message="Unauthorized."), 401

    if not scheduler_run_lock.acquire(blocking=False):
        return jsonify(
            success=False,
            message="Scheduler is already running."
        ), 409

    try:
        send_scheduled_reminder(app)

        return jsonify(
            success=True,
            message="Scheduler executed."
        )

    finally:
        scheduler_run_lock.release()


# WHATSAPP WEBHOOK

@app.route("/webhook", methods=["GET", "POST"])
def whatsapp_webhook():

    if request.method == "GET":
        verify_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge", "")

        if mode == "subscribe" and verify_token and hmac.compare_digest(
            token or "", verify_token
        ):
            return challenge, 200

        return "Verification failed", 403

    app_secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not app_secret:
        app.logger.error("WHATSAPP_APP_SECRET is not configured")
        return "Webhook secret not configured", 500

    raw_body = request.get_data(cache=True)

    expected_signature = "sha256=" + hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(
        signature.encode("utf-8"),
        expected_signature.encode("utf-8")
    ):
        # Meta App Secrets are normally 32 hexadecimal characters.
        app.logger.warning(
            "Webhook signature invalid (header present: %s, "
            "secret looks like an App Secret: %s)",
            bool(signature),
            bool(re.fullmatch(r"[0-9a-f]{32}", app_secret))
        )
        return "Invalid signature", 403

    payload = request.get_json(silent=True) or {}

    try:
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})

                for status_update in value.get("statuses", []):
                    message_id = status_update.get("id")
                    new_status = status_update.get("status")

                    if not message_id or new_status not in {
                        "sent", "delivered", "read", "failed"
                    }:
                        continue

                    app.logger.warning(
                        "WhatsApp status: %s, errors: %s",
                        new_status,
                        status_update.get("errors", [])
                    )

                    log = ReminderLog.query.filter_by(
                        whatsapp_message_id=message_id
                    ).first()

                    if log is None:
                        app.logger.warning(
                            "WhatsApp status received for unknown message ID"
                        )
                        continue

                    priority = {
                        "submitted": 0,
                        "sent": 1,
                        "delivered": 2,
                        "read": 3,
                        "failed": 4
                    }

                    current_priority = priority.get(log.status, 0)
                    new_priority = priority.get(new_status, 0)

                    if new_priority >= current_priority:
                        log.status = new_status

                    if new_status == "failed":
                        errors = status_update.get("errors", [])
                        if errors:
                            log.error = str(errors)

        db.session.commit()

    except Exception:
        db.session.rollback()
        app.logger.exception("WhatsApp webhook processing failed")
        return "Webhook processing failed", 500

    return "EVENT_RECEIVED", 200


# BASIC ROUTES

@app.route("/")
def home():
    if not session.get("authenticated"):
        return redirect(url_for("login"))

    return render_template("index.html")


@app.route("/dashboard")
def dashboard():
    if not session.get("authenticated"):
        return redirect(url_for("login"))

    return render_template("dashboard.html")


@app.route("/verify")
def verify():
    return render_template("verify.html")


# HELPER FUNCTIONS

def clean_phone(phone):
    digits = re.sub(r"\D", "", phone or "")

    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]

    return digits if len(digits) == 10 else None


def get_user(phone):
    number = clean_phone(phone)

    if not number:
        return None

    return User.query.filter_by(phone=number).first()


def valid_time(value):
    try:
        datetime.strptime(value, "%H:%M")
        return True
    except (ValueError, TypeError):
        return False


IST_OFFSET = timedelta(hours=5, minutes=30)


def local_today():
    # Timestamps are stored in UTC; days are counted in India time.
    return (datetime.utcnow() + IST_OFFSET).date()


def daily_totals(user, days=370):
    start = local_today() - timedelta(days=days - 1)
    start_utc = datetime.combine(start, datetime.min.time()) - IST_OFFSET

    rows = db.session.query(
        WaterEntry.logged_at,
        WaterEntry.amount_ml
    ).filter(
        WaterEntry.user_id == user.id,
        WaterEntry.logged_at >= start_utc
    ).all()

    totals = {}

    for logged_at, amount in rows:
        day = (logged_at + IST_OFFSET).date().isoformat()
        totals[day] = totals.get(day, 0) + amount

    return totals


def today_total(user):
    return daily_totals(user, 1).get(local_today().isoformat(), 0)


def calculate_streak(user):
    totals = daily_totals(user)
    goal = user.daily_goal_ml or 2000

    current_day = local_today()

    if totals.get(current_day.isoformat(), 0) < goal:
        current_day -= timedelta(days=1)

    streak = 0

    while totals.get(current_day.isoformat(), 0) >= goal:
        streak += 1
        current_day -= timedelta(days=1)

    return streak


def get_achievements(user, total, streak):
    goal = user.daily_goal_ml or 2000

    first_sip = WaterEntry.query.filter_by(
        user_id=user.id
    ).first() is not None

    return [
        {
            "name": "First Sip",
            "description": "Log your first glass of water.",
            "unlocked": first_sip
        },
        {
            "name": "Hydration Hero",
            "description": "Reach your daily water goal.",
            "unlocked": total >= goal
        },
        {
            "name": "Three Day Glow",
            "description": "Complete your goal for 3 days.",
            "unlocked": streak >= 3
        },
        {
            "name": "Week of Water",
            "description": "Complete your goal for 7 days.",
            "unlocked": streak >= 7
        }
    ]


# SAVE REMINDER SETTINGS

@app.route("/api/reminders", methods=["POST"])
@login_required
def save_reminders():
    data = request.get_json(silent=True) or {}

    phone = clean_phone(data.get("phone"))

    try:
        interval = int(data.get("interval"))
    except (ValueError, TypeError):
        return jsonify(
            success=False,
            message="Invalid interval."
        ), 400

    start_time = data.get("start_time")
    end_time = data.get("end_time")

    if not phone:
        return jsonify(
            success=False,
            message="Enter a valid 10-digit number."
        ), 400

    if interval not in [30, 45, 60, 90, 120]:
        return jsonify(
            success=False,
            message="Invalid interval."
        ), 400

    if not valid_time(start_time) or not valid_time(end_time):
        return jsonify(
            success=False,
            message="Invalid reminder hours."
        ), 400

    if start_time >= end_time:
        return jsonify(
            success=False,
            message="End time must be later than start time."
        ), 400

    if data.get("consent") is not True:
        return jsonify(
            success=False,
            message="Please provide consent."
        ), 400

    user = User.query.filter_by(phone=phone).first()

    if user is None:
        user = User(phone=phone)
        db.session.add(user)

    user.interval = interval
    user.start_time = start_time
    user.end_time = end_time
    user.consent = True
    user.active = True

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save reminder settings")

        return jsonify(
            success=False,
            message="Could not save settings."
        ), 500

    return jsonify(
        success=True,
        active=True,
        message="Your reminders are set up! 💗"
    )


# GET REMINDER STATUS

@app.route("/api/reminders/status")
@login_required
def reminder_status():
    user = get_user(request.args.get("phone"))

    if not user:
        return jsonify(
            success=False,
            message="User not found."
        ), 404

    return jsonify(
        success=True,
        active=user.active,
        consent=user.consent
    )

# PAUSE / RESUME REMINDERS

@app.route("/api/reminders/toggle", methods=["POST"])
@login_required
def toggle_reminders():
    data = request.get_json(silent=True) or {}

    phone = clean_phone(data.get("phone"))
    active = data.get("active")

    if not phone or not isinstance(active, bool):
        return jsonify(
            success=False,
            message="Invalid request."
        ), 400

    user = User.query.filter_by(phone=phone).first()

    if user is None:
        return jsonify(
            success=False,
            message="No reminder settings found."
        ), 404

    user.active = active

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not update reminder status")

        return jsonify(
            success=False,
            message="Could not update status."
        ), 500

    message = (
        "Reminders resumed! 💗"
        if active
        else "Reminders paused. 🦆"
    )

    return jsonify(
        success=True,
        active=user.active,
        message=message
    )


# REMINDER HISTORY

@app.route("/api/reminders/history")
@login_required
def reminder_history():
    user = get_user(request.args.get("phone"))

    if not user:
        return jsonify(
            success=False,
            message="User not found."
        ), 404

    logs = ReminderLog.query.filter_by(
        user_id=user.id
    ).order_by(
        ReminderLog.attempted_at.desc()
    ).limit(20).all()

    history = []

    for log in logs:
        history.append({
            "message": log.message,
            "status": log.status,
            "attempted_at": (
                log.attempted_at.isoformat() + "Z"
                if log.attempted_at else None
            ),
            "error": log.error
        })

    return jsonify(
        success=True,
        history=history
    )


# WATER TRACKER DASHBOARD

@app.route("/api/water", methods=["GET"])
@login_required
def water_dashboard():
    user = get_user(request.args.get("phone"))

    if not user:
        return jsonify(
            success=False,
            message="Save your phone number in reminder settings first."
        ), 404

    total = today_total(user)
    goal = user.daily_goal_ml or 2000
    streak = calculate_streak(user)

    progress = min(
        100,
        round(total / goal * 100)
    )

    if total >= goal:
        mood = "celebrating"
        message = "YOU DID IT! The duck is so proud! 🎉"

    elif total >= goal * 0.5:
        mood = "happy"
        message = "You're doing amazing! Keep sipping! 💗"

    elif total > 0:
        mood = "hopeful"
        message = "A few more sips, bestie! 🦆"

    else:
        mood = "sleepy"
        message = "The duck is waiting for your first sip. 🥺"

    weekly_totals = daily_totals(user, 7)

    weekly = []

    for i in range(6, -1, -1):
        day = local_today() - timedelta(days=i)
        amount = weekly_totals.get(day.isoformat(), 0)

        weekly.append({
            "date": day.isoformat(),
            "day": day.strftime("%a"),
            "amount": amount,
            "completed": amount >= goal
        })

    return jsonify(
        success=True,
        total=total,
        goal=goal,
        progress=progress,
        streak=streak,
        mood=mood,
        mood_message=message,
        weekly=weekly,
        achievements=get_achievements(user, total, streak)
    )


# ADD WATER

@app.route("/api/water", methods=["POST"])
@login_required
def add_water():
    data = request.get_json(silent=True) or {}

    user = get_user(data.get("phone"))

    if not user:
        return jsonify(
            success=False,
            message="Save your phone number first."
        ), 404

    try:
        amount = int(data.get("amount_ml"))
    except (ValueError, TypeError):
        return jsonify(
            success=False,
            message="Invalid water amount."
        ), 400

    if amount not in [100, 150, 200, 250, 300, 500]:
        return jsonify(
            success=False,
            message="Choose a valid water amount."
        ), 400

    entry = WaterEntry(
        user_id=user.id,
        amount_ml=amount
    )

    db.session.add(entry)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save water entry")

        return jsonify(
            success=False,
            message="Could not save water entry."
        ), 500

    return jsonify(
        success=True,
        message=f"{amount} ml added! Good job! 💗",
        total=today_total(user)
    )


# UPDATE DAILY WATER GOAL

@app.route("/api/water/goal", methods=["POST"])
@login_required
def update_goal():
    data = request.get_json(silent=True) or {}

    user = get_user(data.get("phone"))

    if not user:
        return jsonify(
            success=False,
            message="User not found."
        ), 404

    try:
        goal = int(data.get("goal"))
    except (ValueError, TypeError):
        return jsonify(
            success=False,
            message="Invalid goal."
        ), 400

    if not 500 <= goal <= 5000:
        return jsonify(
            success=False,
            message="Goal must be between 500 and 5000 ml."
        ), 400

    user.daily_goal_ml = goal

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not update daily goal")

        return jsonify(
            success=False,
            message="Could not update goal."
        ), 500

    return jsonify(
        success=True,
        message="Daily goal updated! 🎀"
    )


# PERSONAL SURPRISES

@app.route("/api/surprise")
@login_required
def surprise():
    notes = [
        "A little reminder: you're someone's favourite person. 💗",
        "If I could send you one thing right now, it would be a hug. 🫂",
        "You make ordinary days feel special. 🎀",
        "The duck says you're doing great. I agree. 🦆",
        "Here's your reminder that you're loved more than you know. ♡",
        "If today feels heavy, take it one sip and one step at a time. 💕"
    ]

    return jsonify(
        success=True,
        message=random.choice(notes)
    )


# START APPLICATION

if __name__ == "__main__":
    start_scheduler(app)
    app.run(debug=True, use_reloader=False)
