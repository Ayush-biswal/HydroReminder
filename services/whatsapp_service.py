import os
import requests
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
PHONE_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
VERSION = os.getenv("WHATSAPP_API_VERSION", "v25.0")

DRY_RUN = os.getenv("WHATSAPP_DRY_RUN", "true").lower() == "true"

URL = f"https://graph.facebook.com/{VERSION}/{PHONE_ID}/messages"


def send_reminder(number, message):

    number = number.strip()

    if len(number) == 10:
        number = "91" + number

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