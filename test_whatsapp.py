
from dotenv import load_dotenv
from services.whatsapp_service import send_reminder
import os

load_dotenv()

number = os.getenv("WHATSAPP_TEST_RECIPIENT")

try:
    result = send_reminder(number, "Test reminder: time to drink water! 💧")
    if result.get("dry_run"):
        print("Test mode: nothing was sent. Set WHATSAPP_DRY_RUN=false.")
    else:
        print("Meta accepted the request (delivery not yet confirmed).")
    print(result)
except Exception as e:
    print("Sending failed:", e)
