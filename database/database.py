
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    phone = db.Column(db.String(10), unique=True, nullable=False)
    verified = db.Column(db.Boolean, default=False)
    consent = db.Column(db.Boolean, default=False)

    interval = db.Column(db.Integer, default=30)
    start_time = db.Column(db.String(5), default="08:00")
    end_time = db.Column(db.String(5), default="22:00")

    active = db.Column(db.Boolean, default=False)
    daily_goal_ml = db.Column(db.Integer, default=2000)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_reminder_at = db.Column(db.DateTime, nullable=True)


class ReminderLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default="pending")

    whatsapp_message_id = db.Column(
        db.String(255),
        unique=True,
        nullable=True
    )

    attempted_at = db.Column(db.DateTime, default=datetime.utcnow)
    error = db.Column(db.Text, nullable=True)

    user = db.relationship("User", backref="reminder_logs")


class WaterEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    amount_ml = db.Column(db.Integer, nullable=False)
    logged_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship("User", backref="water_entries")
