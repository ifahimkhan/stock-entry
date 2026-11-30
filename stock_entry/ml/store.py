"""The saved ML scores (data/ml_predictions.json, written by stock_entry.ml.predict_job) for the page.

Reading needs neither pandas nor scikit-learn, so the web app and the live site can serve the file."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_predictions(path: Path) -> dict[str, Any]:
    """The saved file. Raises OSError when it is missing and ValueError when it is not the expected JSON."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("predictions"), list):
        raise ValueError(f"{path.name} is not an ML predictions file")
    return data
