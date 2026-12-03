"""The saved ML scores (data/ml_predictions.json, written by stock_entry.ml.predict_job) for the page.

Reading needs neither pandas nor scikit-learn, so the web app and the live site can serve the file."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_live(path: Path) -> dict[str, Any] | None:
    """The record of the published lists (data/ml_live.json); None when there is none yet or it is unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("days"), list) else None


def read_predictions(path: Path, live_path: Path | None = None) -> dict[str, Any]:
    """The saved file. Raises OSError when it is missing and ValueError when it is not the expected JSON.
    With `live_path` the result also carries `live`: the record of the published lists, or None."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("predictions"), list):
        raise ValueError(f"{path.name} is not an ML predictions file")
    return data if live_path is None else {**data, "live": read_live(live_path)}
