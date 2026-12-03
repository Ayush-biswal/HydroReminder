
import os
import re
import requests
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
PHONE_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
VERSION = os.getenv("WHATSAPP_API_VERSION", "v25.0")

DRY_RUN = os.getenv("WHATSAPP_DRY_RUN", "true").lower() == "true"
ALLOWED_RECIPIENT = os.getenv("WHATSAPP_ALLOWED_RECIPIENT", "")

URL = f"https://graph.facebook.com/{VERSION}/{PHONE_ID}/messages"


def normalize_number(number):
    digits = re.sub(r"\D", "", number or "")

    if len(digits) == 10:
        digits = "91" + digits

    return digits


def send_reminder(number, message):

    number = normalize_number(number)
    allowed = normalize_number(ALLOWED_RECIPIENT)

    if not allowed or number != allowed:
        raise ValueError("Recipient is not authorized for WhatsApp delivery.")

    if DRY_RUN:
        print("🦆 WHATSAPP TEST MODE")
        print(f"Recipient: {number}")
        print(f"Message: {message}")
        print("Message NOT sent.")
        return {"dry_run": True}

    if not TOKEN or not PHONE_ID:
        raise ValueError("WhatsApp API credentials are missing.")

    payload = {
        "messaging_product": "whatsapp",
        "to": number,
        "type": "template",
        "template": {
            "name": "hydroreminder_notification",
            "language": {"code": "en_US"},
            "components": [{
                "type": "body",
                "parameters": [{
                    "type": "text",
                    "parameter_name": "reminder_message",
                    "text": message
                }]
            }]
        }
    }

    response = requests.post(
        URL,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=20
    )

    if not response.ok:
        raise Exception(response.text)

    return response.json()
