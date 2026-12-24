"""Import point for every ORM model so Alembic autogenerate sees the full schema.

Domain modules add their model imports here as they are implemented.
"""

from app.database.base import Base
from app.modules.audit.models import AuditLog
from app.modules.cameras.models import Camera
from app.modules.identity.models import Branch, Membership, Organization, RefreshSession, User
from app.modules.recognition.models import ModelVersion, RecognitionResult, RecognitionReview, RecognitionRun
from app.modules.vehicles.models import Vehicle, VehiclePlate

__all__ = [
    "AuditLog",
    "Base",
    "Branch",
    "Camera",
    "Membership",
    "ModelVersion",
    "Organization",
    "RecognitionResult",
    "RecognitionReview",
    "RecognitionRun",
    "RefreshSession",
    "User",
    "Vehicle",
    "VehiclePlate",
]
