import enum

from sqlalchemy import Enum as SAEnum


class UserRole(enum.StrEnum):
    CITIZEN = "citizen"
    PLATFORM_ADMIN = "platform_admin"


class ActivityType(enum.StrEnum):
    TREE_PLANTING = "tree_planting"
    CLEANUP = "cleanup"


class EventStatus(enum.StrEnum):
    UPCOMING = "upcoming"
    ONGOING = "ongoing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class RegistrationStatus(enum.StrEnum):
    REGISTERED = "registered"
    ATTENDED_VERIFIED = "attended_verified"
    NO_SHOW = "no_show"
    CANCELLED = "cancelled"


class SuggestionStatus(enum.StrEnum):
    PENDING = "pending"  # verified by the model, waiting for an admin
    ADDRESSED = "addressed"  # an admin organized a cleanup campaign for it


class PointsSourceType(enum.StrEnum):
    EVENT_ATTENDANCE = "event_attendance"


# Registrations that occupy a spot in the event's capacity.
SPOT_HOLDING_STATUSES = (RegistrationStatus.REGISTERED, RegistrationStatus.ATTENDED_VERIFIED)


def pg_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """Native PostgreSQL enum that stores the enum *values* (lower-case strings)."""
    return SAEnum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e], validate_strings=True)
