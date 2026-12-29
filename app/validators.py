"""Pure validation helpers matching sql/01_schema.sql rules."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

CONNECTOR_TYPES = ("CCS2", "TYPE2", "CHADEMO")
OPERATIONAL_STATUSES = ("OPERATIONAL", "OUT_OF_SERVICE")
RESERVATION_STATUSES = ("BOOKED", "COMPLETED", "CANCELLED")


def parse_positive_int(raw: str | None, field_label: str) -> tuple[int | None, str | None]:
    """Parse a strictly positive integer from form input."""
    text = (raw or "").strip()
    if not text:
        return None, f"{field_label} is required."
    try:
        value = int(text)
    except ValueError:
        return None, f"{field_label} must be a valid integer."
    if value <= 0:
        return None, f"{field_label} must be a positive number."
    return value, None


def parse_required_text(
    raw: str | None, field_label: str, max_length: int | None = None
) -> tuple[str | None, str | None]:
    """Validate non-empty trimmed text with optional maximum length."""
    text = (raw or "").strip()
    if not text:
        return None, f"{field_label} is required."
    if max_length is not None and len(text) > max_length:
        return None, f"{field_label} must be at most {max_length} characters."
    return text, None


def parse_positive_decimal(
    raw: str | None,
    field_label: str,
    *,
    max_value: Decimal = Decimal("999999.99"),
) -> tuple[Decimal | None, str | None]:
    """Parse a strictly positive numeric value with at most 2 decimal places."""
    text = (raw or "").strip()
    if not text:
        return None, f"{field_label} is required."
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, f"{field_label} must be a valid number."
    if not value.is_finite() or value <= 0:
        return None, f"{field_label} must be greater than zero."
    if value > max_value:
        return None, f"{field_label} must not exceed {max_value}."
    if value.as_tuple().exponent < -2:
        return None, f"{field_label} can have at most 2 decimal places."
    return value.quantize(Decimal("0.01")), None


def parse_choice(
    raw: str | None, allowed: tuple[str, ...], field_label: str
) -> tuple[str | None, str | None]:
    """Validate that input matches one of the allowed enum values."""
    value = (raw or "").strip().upper()
    if value not in allowed:
        options = ", ".join(allowed)
        return None, f"{field_label} must be one of: {options}."
    return value, None


def parse_date(raw: str | None, default: date | None = None) -> tuple[date | None, str | None]:
    """Parse a YYYY-MM-DD date string."""
    text = (raw or "").strip()
    if not text:
        return default, None
    try:
        return date.fromisoformat(text), None
    except ValueError:
        return None, "Please select a valid date (YYYY-MM-DD)."


def parse_datetime_local(raw: str | None, field_label: str) -> tuple[datetime | None, str | None]:
    """Parse an HTML datetime-local or space-separated timestamp string."""
    text = (raw or "").strip()
    if not text:
        return None, f"{field_label} is required."
    normalized = text.replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(normalized, fmt), None
        except ValueError:
            continue
    return None, f"{field_label} must be a valid date and time."


def parse_slot_start(raw: str | None) -> tuple[datetime | None, str | None]:
    """Parse and validate a whole-hour reservation slot start."""
    dt, error = parse_datetime_local(raw, "Slot start")
    if error:
        return None, error
    if dt.minute != 0 or dt.second != 0 or dt.microsecond != 0:
        return None, "Reservation slot must start exactly on the hour (e.g., 10:00)."
    return dt, None


def validate_session_times(
    slot_start: datetime, start_time: datetime, end_time: datetime
) -> list[str]:
    """Validate session start/end timestamps against the reserved one-hour slot."""
    errors: list[str] = []
    slot_end = slot_start + timedelta(hours=1)
    if end_time <= start_time:
        errors.append("Session end time must be after start time.")
    if start_time < slot_start or end_time > slot_end:
        errors.append(
            f"Session times must fit within the reserved slot "
            f"({slot_start:%Y-%m-%d %H:%M} to {slot_end:%Y-%m-%d %H:%M})."
        )
    return errors
