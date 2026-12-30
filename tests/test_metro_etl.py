import sqlite3
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from src.metro_etl import (
    extract_stations_csv,
    load_to_sqlite,
    run_pipeline,
    transform_station_metrics,
)


@pytest.fixture
def sample_csv(tmp_path: Path) -> Path:
    csv_file = tmp_path / "stations.csv"
    csv_file.write_text(
        "station_code,station_name,line,latitude,longitude,daily_miles_traveled,alerts_given_out\n"
        "STN-004,JP Nagar,Green,12.9073,77.5731,100000.0,3\n"
        "stn_006,Silk Board,Yellow,12.9177,77.6238,200000.0,16\n"
        "BAD-99,Invalid Yard,Red,0.0,0.0,0.0,0\n",
        encoding="utf-8",
    )
    return csv_file


def test_extract_stations_csv_filters_and_normalizes(sample_csv: Path) -> None:
    df = extract_stations_csv(sample_csv)
    assert list(df["station_code"]) == ["STN-004", "STN-006"]
    assert len(df) == 2


def test_transform_station_metrics_calculations() -> None:
    stations = pd.DataFrame(
        {
            "station_code": ["STN-004", "STN-006"],
            "station_name": ["JP Nagar", "Silk Board"],
            "line": ["Green", "Yellow"],
            "daily_miles_traveled": [100000.0, 200000.0],
            "alerts_given_out":[3,16],
        }
    )
    aqi = [
        {"live_pm2_5": 18.5, "live_eu_aqi": 28, "recorded_at": "2026-12-29T18:30"},
        {"live_pm2_5": 42.0, "live_eu_aqi": 55, "recorded_at": "2026-12-29T18:30"},
    ]

    result = transform_station_metrics(stations, aqi)

    # JP Nagar: 100k * 0.303 / 1000 = 30.3 tons CO2 saved; 3 alerts per 100k miles -> Optimal
    assert result.loc[0, "co2_saved_tons"] == 30.3
    assert result.loc[0, "alerts_per_100k_miles"] == 3.0
    assert result.loc[0, "station_status"] == "Optimal"

    # Silk Board: 16 / 200k * 100k = 8.0 alerts per 100k miles -> High Disruption
    assert result.loc[1, "alerts_per_100k_miles"] == 8.0
    assert result.loc[1, "station_status"] == "High Disruption"


def test_load_to_sqlite_appends_rows(tmp_path: Path) -> None:
    db_file = tmp_path / "append_test.db"
    sample_df = pd.DataFrame(
        {"station_code": ["STN-004"], "co2_saved_tons": [30.3]}
    )
    assert load_to_sqlite(sample_df, db_file) == 1
    assert load_to_sqlite(sample_df, db_file) == 2


@patch("src.metro_etl.extract_station_air_quality")
def test_end_to_end_pipeline(mock_aqi, sample_csv: Path, tmp_path: Path) -> None:
    mock_aqi.return_value = {
        "live_pm2_5": 22.0,
        "live_eu_aqi": 32,
        "recorded_at": "2026-12-29T18:30",
    }
    db_file = tmp_path / "test_metro.db"

    count = run_pipeline(csv_path=sample_csv, db_path=db_file)
    assert count == 2

    with sqlite3.connect(db_file) as conn:
        saved = conn.execute(
            "SELECT station_code, co2_saved_tons FROM metro_station_metrics"
        ).fetchall()
    assert saved == [("STN-004", 30.3), ("STN-006", 60.6)]
