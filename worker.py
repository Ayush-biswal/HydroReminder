
import time

from app import app
from services.scheduler import start_scheduler

if __name__ == "__main__":
    start_scheduler(app)

    print("HydroReminder background worker is running!")

    while True:
        time.sleep(60)
