#!/usr/bin/env python3
"""Initialize the database schema."""

import logging
import sys

# Add parent directory to path
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])

from crypto_pipeline.db.init_db import init_database


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    
    print("Initializing crypto pipeline database...")
    init_database()
    print("Database initialized successfully!")


if __name__ == "__main__":
    main()
