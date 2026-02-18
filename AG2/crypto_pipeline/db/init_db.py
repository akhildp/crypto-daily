"""Database initialization script."""

import logging

from crypto_pipeline.db.connection import get_engine
from crypto_pipeline.db.models import Base

logger = logging.getLogger(__name__)


def init_database():
    """Create all database tables."""
    engine = get_engine()
    logger.info("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created successfully.")


def drop_database():
    """Drop all database tables. Use with caution!"""
    engine = get_engine()
    logger.warning("Dropping all database tables...")
    Base.metadata.drop_all(bind=engine)
    logger.warning("All tables dropped.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    init_database()
