"""Import point for every ORM model so Alembic autogenerate sees the full schema.

Domain modules add their model imports here as they are implemented.
"""

from app.database.base import Base
from app.modules.audit.models import AuditLog
from app.modules.cameras.models import Camera
from app.modules.identity.models import Branch, Membership, Organization, RefreshSession, User
from app.modules.recognition.models import ModelVersion, RecognitionResult, RecognitionReview, RecognitionRun
from app.modules.traffic.models import (
    AccessDecision,
    AccessRule,
    Alert,
    ApiKey,
    ParkingFacility,
    ParkingSession,
    TrafficEvent,
)
from app.modules.vehicles.models import Vehicle, VehiclePlate

__all__ = [
    "AccessDecision",
    "AccessRule",
    "Alert",
    "ApiKey",
    "AuditLog",
    "Base",
    "Branch",
    "Camera",
    "Membership",
    "ModelVersion",
    "Organization",
    "ParkingFacility",
    "ParkingSession",
    "RecognitionResult",
    "RecognitionReview",
    "RecognitionRun",
    "RefreshSession",
    "TrafficEvent",
    "User",
    "Vehicle",
    "VehiclePlate",
]
