import logging
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("namma_metro_etl")

OPEN_METEO_AQI_URL = (
    "https://" + "https://open-meteo.com"
)
# Avg passenger car emits ~0.404 kg CO2 per mile; metro electric traction offsets ~75% of that
CO2_SAVED_KG_PER_MILE = 0.303


def extract_stations_csv(csv_path: Path | str) -> pd.DataFrame:
    """Read station CSV, normalize station_code via regex, and filter invalid rows."""
    df = pd.read_csv(csv_path)

    # Normalize 'stn_002' -> 'STN-002'
    df["station_code"] = (
        df["station_code"].astype(str).str.upper().str.replace("_", "-", regex=False)
    )
    valid_code = df["station_code"].str.match(r"^STN-\d{3}$")
    valid_line = df["line"].astype(str).str.contains(r"Purple|Green|Yellow", regex=True)
    valid_miles = df["daily_miles_traveled"] > 0

    cleaned = df[valid_code & valid_line & valid_miles].copy()
    logger.info("Extracted %d valid Namma Metro stations.", len(cleaned))
    return cleaned


def extract_station_air_quality(lat: float, lon: float, timeout: int = 10) -> dict[str, Any]:
    """Fetch live PM2.5 and European AQI at each metro station's coordinates."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "pm2_5,european_aqi",
    }
    resp = requests.get(OPEN_METEO_AQI_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    current = resp.json().get("current", {})
    return {
        "live_pm2_5": float(current.get("pm2_5", 0.0)),
        "live_eu_aqi": int(current.get("european_aqi", 0)),
        "recorded_at": current.get("time", ""),
    }


def transform_station_metrics(
    stations_df: pd.DataFrame, aqi_records: list[dict[str, Any]]
) -> pd.DataFrame:
    """Merge CSV telemetry with live AQI and compute CO2 saved + alert rate metrics."""
    aqi_df = pd.DataFrame(aqi_records)
    merged = pd.concat([stations_df.reset_index(drop=True), aqi_df], axis=1)

    # Metric 1: Daily CO2 emissions avoided (in metric tons)
    merged["co2_saved_tons"] = (
        (merged["daily_miles_traveled"] * CO2_SAVED_KG_PER_MILE) / 1000.0
    ).round(2)

    # Metric 2: Operational Alerts per 100,000 commuter miles traveled
    merged["alerts_per_100k_miles"] = (
        (merged["alerts_given_out"] / merged["daily_miles_traveled"]) * 100_000
    ).round(2)

    # Metric 3: Station Operational Health Status
    merged["station_status"] = pd.cut(
        merged["alerts_per_100k_miles"],
        bins=[-1, 4.0, 6.5, float("inf")],
        labels=["Optimal", "Elevated Alerts", "High Disruption"],
    ).astype(str)

    output_cols = [
        "station_code",
        "station_name",
        "line",
        "daily_miles_traveled",
        "alerts_given_out",
        "co2_saved_tons",
        "alerts_per_100k_miles",
        "station_status",
        "live_pm2_5",
        "live_eu_aqi",
        "recorded_at",
    ]
    return merged[output_cols]


def load_to_sqlite(
    df: pd.DataFrame, db_path: Path | str, table_name: str = "metro_station_metrics"
) -> int:
    """Append enriched station telemetry into SQLite and return total row count."""
    with sqlite3.connect(db_path) as conn:
        df.to_sql(table_name, conn, if_exists="append", index=False)
        total_rows = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
    logger.info("Loaded snapshot into %s (%d total rows).", db_path, total_rows)
    return int(total_rows)


def run_pipeline( #orchestration
    csv_path: Path | str = "data/namma_metro_stations.csv",
    db_path: Path | str = "namma_metro.db",
) -> int:
    stations = extract_stations_csv(csv_path)
    aqi_data = [
        extract_station_air_quality(row.latitude, row.longitude)
        for row in stations.itertuples()
    ]
    transformed = transform_station_metrics(stations, aqi_data)
    return load_to_sqlite(transformed, db_path)


if __name__ == "__main__":
    run_pipeline()
