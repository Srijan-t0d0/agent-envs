"""Append records to a file that has one JSON object per line."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def append_record(path: Path, **fields: Any) -> None:
    """Write the record in one piece. Without an "at", it gets the time of writing."""
    record = {"at": datetime.now(UTC).isoformat(), **fields}
    with path.open("a") as file:
        file.write(json.dumps(record) + "\n")
