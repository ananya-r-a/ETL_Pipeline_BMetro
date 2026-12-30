# Namma Metro Carbon Offset & Alert Telemetry ETL

A Python ETL pipeline that combines **Bengaluru Namma Metro** station commuter mileage and operational alert logs (`CSV`) with real-time air quality telemetry from the **Open-Meteo Air Quality API** (`JSON`), loading enriched analytics into **SQLite**.

## Key Metrics Computed
* **`co2_saved_tons`**: Estimated metric tons of CO₂ emissions avoided daily by commuters choosing metro rail over private cars.
* **`alerts_per_100k_miles`**: Normalized operational disruption rate across Purple, Green, and Yellow line stations.
* **`live_pm2_5` & `live_eu_aqi`**: Hyper-local ambient air quality readings per station coordinate.

## Quickstart
```bash
python -m venv .venv && source .venv/bin/activate
pip install pandas requests pytest ruff
python -m src.metro_etl
pytest -v
```
