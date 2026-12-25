import os
from datetime import date

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://neernow:neernow@localhost:5432/neernow")
DEVICE_SALT = os.environ.get("DEVICE_SALT", "change-me")

# A date on which alternate-day "group 1" wards were supplied. Confirm this against
# the Metrowater schedule: the research did not find how the two groups rotate.
CYCLE_START = date.fromisoformat(os.environ.get("CYCLE_START", "2026-12-10"))

# A report from the same device, ward and type inside this window is rejected.
DUPLICATE_WINDOW_MINUTES = 10

# The neighbour signal is only shown when this many different devices reported.
MIN_DEVICES_FOR_SIGNAL = 3
