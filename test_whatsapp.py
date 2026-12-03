
from dotenv import load_dotenv
from services.whatsapp_service import send_template
import os

load_dotenv()

number = os.getenv("WHATSAPP_TEST_RECIPIENT")

try:
    result = send_template(number)
    print("WhatsApp message sent!")
    print(result)
except Exception as e:
    print("Sending failed:", e)
