from datetime import datetime, timezone

ALLOWED_LEVELS = ("Beginner", "Intermediate", "Advanced")
ALLOWED_DURATIONS = (30, 60)
ALLOWED_STATUSES = ("Booked", "Completed", "Cancelled")
ALLOWED_CATEGORIES = (
    "Coding & Python",
    "Design & UI",
    "Web Development",
    "Data & AI",
    "Databases",
    "DevOps & Tools",
)


class ServiceError(Exception):
    """Domain validation or business rule error mapped to an HTTP status code."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def current_utc(now: datetime | None = None) -> datetime:
    dt = now or datetime.now(timezone.utc)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.replace(microsecond=0)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%S")


def parse_iso(value: str) -> datetime:
    cleaned = (value or "").strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1]
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    raise ServiceError(f"Invalid date/time format: '{value}'. Expected YYYY-MM-DDTHH:MM.", 400)
