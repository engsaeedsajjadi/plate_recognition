"""Import point for every ORM model so Alembic autogenerate sees the full schema.

Domain modules add their model imports here as they are implemented.
"""

from app.database.base import Base

__all__ = ["Base"]
