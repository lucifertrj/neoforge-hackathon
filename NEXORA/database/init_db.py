"""CLI script to initialize the NEXORA SQLite database schema."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.db import initialize_database  # noqa: E402


def main() -> None:
    db_path = initialize_database()
    print(f"Database initialized successfully at: {db_path}")


if __name__ == "__main__":
    main()
