#!/usr/bin/env python3
"""Download explicitly selected ERA5 reanalysis for the Souss study area.

Despite the historical filename, this uses Open-Meteo's Archive API, not CDS.
Synthetic data are available only when explicitly requested with
``--allow-synthetic-fallback`` and are never silently substituted.
"""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import random
import urllib.parse
import urllib.request


BASE_DIR = os.path.dirname(__file__)
OUTPUT_CSV = os.path.join(BASE_DIR, "copernicus_souss_climate_data.csv")
METADATA_JSON = os.path.join(BASE_DIR, "dataset_metadata.json")
LATITUDE, LONGITUDE = 30.42, -8.87
START_DATE, END_DATE = "2015-01-01", "2024-12-31"
MODEL = "era5"
DAILY_VARIABLES = [
    "temperature_2m_mean", "temperature_2m_max", "temperature_2m_min",
    "relative_humidity_2m_mean", "precipitation_sum",
    "et0_fao_evapotranspiration", "wind_speed_10m_max", "shortwave_radiation_sum",
]


def synthetic_demo(start_date=START_DATE, end_date=END_DATE):
    """Create a clearly synthetic teaching dataset (not observed/reanalysis data)."""
    start, end = datetime.strptime(start_date, "%Y-%m-%d").date(), datetime.strptime(end_date, "%Y-%m-%d").date()
    rng, rows = random.Random(42), []
    for day_index in range((end-start).days + 1):
        current = start.fromordinal(start.toordinal() + day_index)
        doy = current.timetuple().tm_yday
        chergui = 8.0 if 170 <= doy <= 230 and rng.random() > .8 else 0.0
        tmean = max(11., min(44., 24 + 9.5*math.sin(2*math.pi*(doy-105)/365) + rng.gauss(0, 2.2) + chergui))
        tmax, tmin = tmean + rng.uniform(5, 9), tmean - rng.uniform(4, 8)
        rh = max(12., min(88., 52-22*math.sin(2*math.pi*(doy-105)/365)+rng.gauss(0, 5)-chergui*2))
        wind = max(1.5, min(12.5, rng.gammavariate(4, 1)+chergui*.4))
        rad = max(10., min(32.5, 21+8.5*math.sin(2*math.pi*(doy-80)/365)+rng.gauss(0, 1.8)))
        rainy = doy <= 80 or doy >= 310
        precip = round(rng.expovariate(1/9), 1) if rng.random() < (.09 if rainy else .01) else 0.0
        et0 = max(1.4, min(9.8, .0023*(tmean+17.8)*math.sqrt(max(.1, tmax-tmin))*(rad*.408)))
        rows.append({"date": current.isoformat(), "temp_mean_c": tmean, "temp_max_c": tmax,
            "temp_min_c": tmin, "humidity_mean_pct": rh, "wind_speed_max_ms": wind,
            "solar_radiation_mj": rad, "precipitation_mm": precip, "et0_fao_mm": et0,
            "data_source": "synthetic_demo", "data_model": "synthetic_approximation"})
    return rows


def fetch_archive(start_date=START_DATE, end_date=END_DATE, allow_synthetic_fallback=False):
    params = {
        "latitude": LATITUDE, "longitude": LONGITUDE,
        "start_date": start_date, "end_date": end_date,
        "daily": ",".join(DAILY_VARIABLES), "timezone": "Africa/Casablanca",
        "models": MODEL,
    }
    url = "https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(params)
    source = "open_meteo_archive_api"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Souss-EdgeAI-Educational/1.0"})
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.loads(response.read().decode("utf-8"))
        daily = payload["daily"]
        keys = [("temp_mean_c", "temperature_2m_mean"), ("temp_max_c", "temperature_2m_max"),
                ("temp_min_c", "temperature_2m_min"), ("humidity_mean_pct", "relative_humidity_2m_mean"),
                ("wind_speed_max_ms", "wind_speed_10m_max"), ("solar_radiation_mj", "shortwave_radiation_sum"),
                ("precipitation_mm", "precipitation_sum"), ("et0_fao_mm", "et0_fao_evapotranspiration")]
        rows = []
        for i, date in enumerate(daily["time"]):
            row = {"date": date, "data_source": source, "data_model": MODEL}
            row.update({name: daily[key][i] for name, key in keys})
            if all(row[name] is not None for name, _ in keys):
                rows.append(row)
        df = rows
    except Exception as exc:
        if not allow_synthetic_fallback:
            raise RuntimeError(f"Téléchargement ERA5 impossible; aucun CSV n'a été remplacé: {exc}") from exc
        print(f"[AVERTISSEMENT] Archive indisponible ({exc}); génération synthétique demandée explicitement.")
        df, source = synthetic_demo(start_date, end_date), "synthetic_demo"

    for row in df:
        row["etc_mm"] = round(float(row["et0_fao_mm"]) * .85, 2)
        row["p_eff_mm"] = round(float(row["precipitation_mm"]) * .8, 2) if float(row["precipitation_mm"]) > 2 else 0.0
        row["irrigation_need_mm"] = round(max(0.0, row["etc_mm"] - row["p_eff_mm"]), 2)
        row["water_required"] = int(row["irrigation_need_mm"] >= 2)
    fieldnames = list(df[0])
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(df)
    with open(OUTPUT_CSV, "rb") as f:
        dataset_sha256 = hashlib.sha256(f.read()).hexdigest()
    metadata = {
        "provider": "Open-Meteo Historical Weather API" if source.startswith("open_meteo") else "Synthetic demonstration generator",
        "endpoint": "https://archive-api.open-meteo.com/v1/archive" if source.startswith("open_meteo") else None,
        "dataset": "ERA5 reanalysis" if source.startswith("open_meteo") else "synthetic_demo",
        "model_parameter": MODEL if source.startswith("open_meteo") else None,
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "coordinates": {"latitude": LATITUDE, "longitude": LONGITUDE},
        "period": {"start": start_date, "end": end_date},
        "daily_api_variables": DAILY_VARIABLES if source.startswith("open_meteo") else [],
        "csv_variables": fieldnames, "timezone": "Africa/Casablanca",
        "csv_sha256": dataset_sha256,
        "data_source_column": source,
        "target_definition": "water_required = 1 si max(0, 0.85*ET0 - pluie_efficace) >= 2 mm/jour",
        "warning": "ERA5 via Open-Meteo, pas un téléchargement CDS direct. ET0/labels ne sont pas des mesures de besoins réels de parcelle." if source.startswith("open_meteo") else "Données entièrement synthétiques; ne pas présenter comme observations ou données ERA5.",
    }
    with open(METADATA_JSON, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)
    print(f"Source utilisée: {source} ({MODEL if source.startswith('open_meteo') else 'jeu synthétique'})")
    print(f"Enregistre: {OUTPUT_CSV} - {len(df)} lignes ({start_date} -> {end_date})")
    print(f"Métadonnées: {METADATA_JSON}")
    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default=START_DATE)
    parser.add_argument("--end", default=END_DATE)
    parser.add_argument("--allow-synthetic-fallback", action="store_true",
                        help="Autoriser explicitement le remplacement par un jeu synthétique étiqueté.")
    args = parser.parse_args()
    fetch_archive(args.start, args.end, args.allow_synthetic_fallback)
