"""The ML Prediction list's file: today's scores, the track record, and the reader the page uses."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from stock_entry.ml.dataset import build_panel
from stock_entry.ml.predict_job import TRACK_KEYS, build_predictions, today_scores, track_record
from stock_entry.ml.store import read_predictions
from tests.ml_helpers import TEST_CONFIG, random_store

pytestmark = pytest.mark.unit
NOW = datetime(2026, 11, 30, 18, 0, 0)


def test_today_scores_are_ranked_best_first_for_the_latest_day() -> None:
    scores = today_scores(build_panel(random_store(), TEST_CONFIG), TEST_CONFIG)
    assert [row["rank"] for row in scores] == list(range(1, 7))
    assert [row["score"] for row in scores] == sorted((row["score"] for row in scores), reverse=True)
    assert {row["ticker"] for row in scores} == set(random_store())
    assert all(0.0 <= row["score"] <= 1.0 for row in scores)


def test_today_scores_list_only_the_given_stocks() -> None:
    scores = today_scores(build_panel(random_store(), TEST_CONFIG), TEST_CONFIG, tickers={"T1.NS", "T4.NS", "GONE.NS"})
    assert sorted(row["ticker"] for row in scores) == ["T1.NS", "T4.NS"]
    assert [row["rank"] for row in scores] == [1, 2]


def test_track_record_has_the_measures_and_its_period() -> None:
    track = track_record(build_panel(random_store(), TEST_CONFIG), TEST_CONFIG)
    assert track is not None
    assert set(TRACK_KEYS) <= set(track)
    assert track["rows"] > 0 and track["from"] <= track["to"]


def test_track_record_is_none_when_the_history_is_too_short() -> None:
    assert track_record(build_panel(random_store(days=15), TEST_CONFIG), TEST_CONFIG) is None


def test_build_predictions_is_json_ready_and_dated_by_the_latest_bar() -> None:
    store = random_store()
    result = build_predictions(store, TEST_CONFIG, now=NOW)
    assert result["data_date"] == store["T0.NS"]["Date"].max().strftime("%Y-%m-%d")
    assert result["generated_at"] == "2026-11-30T18:00:00"
    assert result["horizon"] == TEST_CONFIG.horizon and result["model"] == "Random forest"
    assert len(result["predictions"]) == len(store) and result["track"]["rows"] > 0
    assert json.loads(json.dumps(result)) == result


def test_build_predictions_keeps_a_saved_track_record_without_the_test() -> None:
    saved = {"rows": 9, "from": "2026-01-01", "to": "2026-02-01"}
    result = build_predictions(random_store(), TEST_CONFIG, track=saved, with_track=False, now=NOW)
    assert result["track"] == saved


def test_read_predictions_returns_the_file_and_rejects_anything_else(tmp_path: Path) -> None:
    path = tmp_path / "ml_predictions.json"
    with pytest.raises(OSError):
        read_predictions(path)
    path.write_text('{"predictions": [{"ticker": "A.NS", "score": 0.6, "rank": 1}], "track": null}', encoding="utf-8")
    assert read_predictions(path)["predictions"][0]["ticker"] == "A.NS"
    for wrong in ("[1, 2]", '{"predictions": "none"}'):
        path.write_text(wrong, encoding="utf-8")
        with pytest.raises(ValueError):
            read_predictions(path)
