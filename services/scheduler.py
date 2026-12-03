
from zoneinfo import ZoneInfo
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from database.database import db, User, ReminderLog
from services.whatsapp_service import send_reminder
from services.messages import get_random_message


scheduler = BackgroundScheduler(timezone="Asia/Kolkata")


def send_scheduled_reminder(app):

    with app.app_context():

        users = User.query.filter_by(
            active=True,
            consent=True
        ).all()

        now = datetime.now(ZoneInfo("UTC")).replace(tzinfo=None)

        current_time = datetime.now(
            ZoneInfo("Asia/Kolkata")
        ).strftime("%H:%M")

        for user in users:

            if not (user.start_time <= current_time <= user.end_time):
                continue

            if user.last_reminder_at:
                elapsed = (
                    now - user.last_reminder_at
                ).total_seconds() / 60

                # Allow for small differences in when the trigger arrives.
                if elapsed < user.interval - 2:
                    continue

            message = get_random_message()

            log = ReminderLog(
                user_id=user.id,
                message=message,
                status="pending"
            )

            db.session.add(log)

            try:
                result = send_reminder(user.phone, message)

                if result.get("dry_run"):
                    log.status = "dry_run"
                    print(f"Test reminder generated for {user.phone}")

                else:
                    messages = result.get("messages", [])
                    message_id = messages[0].get("id") if messages else None

                    if not message_id:
                        raise ValueError("Meta did not return a WhatsApp message ID.")

                    log.status = "submitted"
                    log.whatsapp_message_id = message_id

                    print(f"WhatsApp request submitted for {user.phone}")

                user.last_reminder_at = now
                db.session.commit()

            except Exception as error:

                db.session.rollback()

                failed_log = ReminderLog(
                    user_id=user.id,
                    message=message,
                    status="failed",
                    error=str(error)
                )

                db.session.add(failed_log)
                # Wait for the next interval instead of retrying every run.
                user.last_reminder_at = now
                db.session.commit()

                print(f"Reminder failed for {user.phone}: {error}")


def start_scheduler(app):

    if not scheduler.running:

        scheduler.add_job(
            send_scheduled_reminder,
            "interval",
            minutes=1,
            args=[app],
            id="hydration_reminder",
            replace_existing=True,
            max_instances=1
        )

        scheduler.start()

        print("HydroReminder scheduler started!")
