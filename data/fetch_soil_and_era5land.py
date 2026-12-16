#!/usr/bin/env python3
"""Fetch geospatial soil properties (SoilGrids v2.0 & OpenLandMap, 250 m)
and ERA5-Land daily weather + multi-layer soil moisture (~9 km, 2015-2024)
for three project reference points in Souss-Massa (Chtouka, Taroudant, Agadir).

Note: All SoilGrids and OpenLandMap values are geospatial estimates at 250 m
resolution, not in-situ laboratory soil measurements. The supplied coordinates
are representative points and must be confirmed against surveyed parcel GPS data.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import defaultdict
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PARCELS = {
    "Chtouka": {
        "parcel_id": "parcel_chtouka",
        "zone": "Périmètre maraîcher Chtouka-Biougra (Belfaa / Biougra)",
        "latitude": 30.185,
        "longitude": -9.395,
        "crop": "Tomate maraîchère",
        "kc": 0.85,
        "root_depth_cm": 60.0,
        "depletion_p": 0.45,
        "soilgrids_depths": ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm"],
        "role_edge": "Instance logicielle / Conteneur Docker Edge #2",
    },
    "Taroudant": {
        "parcel_id": "parcel_taroudant",
        "zone": "Zone agrumicole de Taroudant (Sebt El Guerdane)",
        "latitude": 30.435,
        "longitude": -8.975,
        "crop": "Agrumes (Orangers)",
        "kc": 0.75,
        "root_depth_cm": 100.0,
        "depletion_p": 0.50,
        "soilgrids_depths": ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm"],
        "role_edge": "Nœud Edge physique STM32 NUCLEO-F401RE",
    },
    "Agadir": {
        "parcel_id": "parcel_agadir",
        "zone": "Vallée agricole du Souss (Aït Melloul / Ouled Dahou)",
        "latitude": 30.345,
        "longitude": -9.455,
        "crop": "Maraîchage diversifié (Poivron / Tomate)",
        "kc": 0.85,
        "root_depth_cm": 60.0,
        "depletion_p": 0.45,
        "soilgrids_depths": ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm"],
        "role_edge": "Instance logicielle / Conteneur Docker Edge #3",
    },
}

START_DATE = "2015-01-01"
END_DATE = "2024-12-31"

SOILGRIDS_DEPTH_BOUNDS = {
    "0-5cm": (0.0, 5.0),
    "5-15cm": (5.0, 15.0),
    "15-30cm": (15.0, 30.0),
    "30-60cm": (30.0, 60.0),
    "60-100cm": (60.0, 100.0),
}

OPENLANDMAP_ASSETS = {
    "fc_33kpa_pct": {
        "stac_collection": "watercontent.33kPa_usda.4b1c",
        "scale": 1.0,  # volumetric % directly
        "depths": {
            "b0cm": "watercontent.33kPa_usda.4b1c_m_250m_b0cm",
            "b30cm": "watercontent.33kPa_usda.4b1c_m_250m_b30cm",
            "b60cm": "watercontent.33kPa_usda.4b1c_m_250m_b60cm",
            "b100cm": "watercontent.33kPa_usda.4b1c_m_250m_b100cm",
        },
    },
    "bulk_density_gcm3": {
        "stac_collection": "bulkdens.fineearth_usda.4a1h",
        "scale": 0.01,  # 10 * kg/m^3 -> g/cm^3 (100 -> 1.00 g/cm^3)
        "depths": {
            "b0cm": "bulkdens.fineearth_usda.4a1h_m_250m_b0cm",
            "b30cm": "bulkdens.fineearth_usda.4a1h_m_250m_b30cm",
            "b60cm": "bulkdens.fineearth_usda.4a1h_m_250m_b60cm",
            "b100cm": "bulkdens.fineearth_usda.4a1h_m_250m_b100cm",
        },
    },
    "sand_pct": {
        "stac_collection": "sand.wfraction_usda.3a1a1a",
        "scale": 1.0,  # % kg/kg
        "depths": {
            "b0cm": "sand.wfraction_usda.3a1a1a_m_250m_b0cm",
            "b60cm": "sand.wfraction_usda.3a1a1a_m_250m_b60cm",
            "b100cm": "sand.wfraction_usda.3a1a1a_m_250m_b100cm",
        },
    },
    "soc_gkg": {
        "stac_collection": "organic.carbon_usda.6a1c",
        "scale": 5.0,  # stored in 5 g/kg units
        "depths": {
            "b0cm": "organic.carbon_usda.6a1c_m_250m_b0cm",
            "b30cm": "organic.carbon_usda.6a1c_m_250m_b30cm",
            "b60cm": "organic.carbon_usda.6a1c_m_250m_b60cm",
            "b100cm": "organic.carbon_usda.6a1c_m_250m_b100cm",
        },
    },
}


def http_get_json(url: str, timeout: int = 30, retries: int = 5) -> dict:
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": "Souss-EdgeAI-Research/2.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 502, 503, 504) and attempt < retries - 1:
                wait_s = 5 * (2 ** attempt)
                print(f"  [HTTP {exc.code}] Pause {wait_s}s avant réessai...", flush=True)
                time.sleep(wait_s)
                continue
            raise
    raise RuntimeError(f"Échec après {retries} tentatives : {url}")


def http_range(url: str, start: int, end: int, timeout: int = 20) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"Range": f"bytes={start}-{end}", "User-Agent": "Souss-EdgeAI-Research/2.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def sample_bigtiff_cog_points(cog_url: str, points: list[tuple[float, float]]) -> list[int | None]:
    """Sample pixel values for (lon, lat) points from an OpenLandMap BigTIFF COG via HTTP Range."""
    hdr = http_range(cog_url, 0, 16383)
    magic, ver, off_sz, _, ifd_off = struct.unpack_from("<2sHHHQ", hdr, 0)
    if magic != b"II" or ver != 43 or off_sz != 8:
        raise ValueError(f"Format TIFF non supporté pour {cog_url}: {magic}, ver={ver}")

    n_tags = struct.unpack_from("<Q", hdr, ifd_off)[0]
    tags = {}
    for i in range(n_tags):
        tag, dtype, count, val_raw = struct.unpack_from("<HHQQ", hdr, ifd_off + 8 + i * 20)
        tags[tag] = (dtype, count, val_raw)

    width = tags[256][2]
    height = tags[257][2]
    bits = tags[258][2]
    comp = tags[259][2]
    predictor = tags.get(317, (3, 1, 1))[2]
    if bits != 8 or comp != 8 or predictor != 1:
        raise ValueError(f"Encodage COG inattendu (bits={bits}, comp={comp}, pred={predictor})")

    scale_ptr = tags[33550][2]
    tie_ptr = tags[33922][2]
    scale_buf = hdr[scale_ptr:scale_ptr + 24] if scale_ptr + 24 <= len(hdr) else http_range(cog_url, scale_ptr, scale_ptr + 23)
    tie_buf = hdr[tie_ptr:tie_ptr + 48] if tie_ptr + 48 <= len(hdr) else http_range(cog_url, tie_ptr, tie_ptr + 47)
    scale = struct.unpack("<3d", scale_buf)
    tie = struct.unpack("<6d", tie_buf)

    tile_cache: dict[int, bytes] = {}
    is_tiled = 322 in tags and 323 in tags and 324 in tags and 325 in tags
    is_striped = 273 in tags and 278 in tags and 279 in tags

    if is_tiled:
        tile_w = tags[322][2]
        tile_h = tags[323][2]
        off_dtype, _, off_ptr = tags[324]
        cnt_dtype, _, cnt_ptr = tags[325]
    elif is_striped:
        tile_w = width
        tile_h = tags[278][2]  # RowsPerStrip
        off_dtype, _, off_ptr = tags[273]  # StripOffsets
        cnt_dtype, _, cnt_ptr = tags[279]  # StripByteCounts
    else:
        raise ValueError(f"Structure TIFF ni tuilée ni par bandes pour {cog_url}")

    tiles_across = (width + tile_w - 1) // tile_w
    off_elem_sz = 8 if off_dtype in (16, 17) else 4
    cnt_elem_sz = 8 if cnt_dtype in (16, 17) else 4

    results: list[int | None] = []
    for lon, lat in points:
        col = int((lon - tie[3]) / scale[0])
        row = int((tie[4] - lat) / scale[1])
        if not (0 <= col < width and 0 <= row < height):
            results.append(None)
            continue
        tx, ty = (col // tile_w, row // tile_h) if is_tiled else (0, row // tile_h)
        tidx = ty * tiles_across + tx
        if tidx not in tile_cache:
            off_start = off_ptr + tidx * off_elem_sz
            off_bytes = http_range(cog_url, off_start, off_start + off_elem_sz - 1)
            toff = struct.unpack("<Q" if off_elem_sz == 8 else "<I", off_bytes)[0]

            cnt_start = cnt_ptr + tidx * cnt_elem_sz
            cnt_bytes = http_range(cog_url, cnt_start, cnt_start + cnt_elem_sz - 1)
            tcnt = struct.unpack("<Q" if cnt_elem_sz == 8 else "<I", cnt_bytes)[0]

            if toff == 0 or tcnt == 0:
                results.append(None)
                continue
            raw_tile = zlib.decompress(http_range(cog_url, toff, toff + tcnt - 1))
            tile_cache[tidx] = raw_tile
        tile = tile_cache[tidx]
        idx_in_tile = (row % tile_h) * tile_w + (col % tile_w)
        val = tile[idx_in_tile] if idx_in_tile < len(tile) else 255
        results.append(None if val == 255 else int(val))
    return results


def fetch_soilgrids_profile(lat: float, lon: float) -> dict:
    props = ["sand", "silt", "clay", "bdod", "soc", "phh2o", "wv0033", "wv1500"]
    depths = ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm"]
    qs = urllib.parse.urlencode(
        [("lon", lon), ("lat", lat), ("value", "mean")]
        + [("property", p) for p in props]
        + [("depth", d) for d in depths]
    )
    url = f"https://rest.isric.org/soilgrids/v2.0/properties/query?{qs}"
    payload = http_get_json(url, timeout=30)
    out = {}
    for layer in payload["properties"]["layers"]:
        name = layer["name"]
        d_factor = layer["unit_measure"]["d_factor"]
        target_units = layer["unit_measure"]["target_units"]
        layer_depths = {}
        for d in layer["depths"]:
            raw_val = d["values"]["mean"]
            layer_depths[d["label"]] = None if raw_val is None else round(raw_val / d_factor, 4)
        out[name] = {"units": target_units, "d_factor": d_factor, "depths": layer_depths}
    return out


def fetch_openlandmap_profiles(parcels: dict) -> dict[str, dict]:
    pts = [(info["longitude"], info["latitude"]) for info in parcels.values()]
    names = list(parcels.keys())
    per_parcel: dict[str, dict] = {n: {} for n in names}

    for metric_name, cfg in OPENLANDMAP_ASSETS.items():
        coll = cfg["stac_collection"]
        coll_json = http_get_json(f"https://s3.eu-central-1.wasabisys.com/stac/openlandmap/{coll}/collection.json")
        item_href = next(l["href"] for l in coll_json["links"] if l.get("rel") == "item")
        item_url = f"https://s3.eu-central-1.wasabisys.com/stac/openlandmap/{coll}/" + item_href.lstrip("./")
        item_json = http_get_json(item_url)
        for depth_label, asset_key in cfg["depths"].items():
            href = item_json["assets"][asset_key]["href"]
            vals = sample_bigtiff_cog_points(href, pts)
            for pname, val in zip(names, vals):
                per_parcel[pname].setdefault(metric_name, {})[depth_label] = (
                    None if val is None else round(val * cfg["scale"], 4)
                )
    return per_parcel


def depth_weighted_average(depth_dict: dict[str, float | None], root_depth_cm: float) -> float | None:
    """Thickness-weighted average over [0, root_depth_cm] using SoilGrids intervals."""
    num, den = 0.0, 0.0
    for dlabel, (z0, z1) in SOILGRIDS_DEPTH_BOUNDS.items():
        val = depth_dict.get(dlabel)
        if val is None:
            continue
        overlap = max(0.0, min(z1, root_depth_cm) - z0)
        if overlap > 0:
            num += val * overlap
            den += overlap
    return round(num / den, 4) if den > 0 else None


def openlandmap_root_average(depth_dict: dict[str, float | None], root_depth_cm: float) -> float | None:
    """Trapezoidal depth-weighted average over [0, root_depth_cm] for point-depth OLM layers."""
    depth_map = {"b0cm": 0.0, "b30cm": 30.0, "b60cm": 60.0, "b100cm": 100.0}
    pts = sorted((depth_map[k], v) for k, v in depth_dict.items() if k in depth_map and v is not None)
    if not pts:
        return None
    if len(pts) == 1:
        return round(pts[0][1], 4)
    total_area, total_len = 0.0, 0.0
    for (z0, v0), (z1, v1) in zip(pts, pts[1:]):
        if z0 >= root_depth_cm:
            break
        zb = min(z1, root_depth_cm)
        vb = v0 + (v1 - v0) * (zb - z0) / (z1 - z0)
        seg = zb - z0
        if seg > 0:
            total_area += 0.5 * (v0 + vb) * seg
            total_len += seg
    return round(total_area / total_len, 4) if total_len > 0 else None


def saxton_rawls_hydraulics(sand_pct: float, clay_pct: float, soc_gkg: float) -> tuple[float, float]:
    """Saxton & Rawls (2006) pedotransfer equations for Wilting Point (1500 kPa) and Field Capacity (33 kPa).
    Returns (theta_fc_pct, theta_wp_pct). Organic matter OM% ~= 1.724 * (SOC g/kg / 10).
    """
    S = sand_pct / 100.0
    C = clay_pct / 100.0
    OM = max(0.2, min(8.0, (soc_gkg / 10.0) * 1.724))

    t1500t = -0.024 * S + 0.487 * C + 0.006 * OM + 0.005 * (S * OM) - 0.013 * (C * OM) + 0.068 * (S * C) + 0.031
    theta_wp = t1500t + (0.14 * t1500t - 0.02)

    t33t = -0.251 * S + 0.195 * C + 0.011 * OM + 0.006 * (S * OM) - 0.027 * (C * OM) + 0.452 * (S * C) + 0.299
    theta_fc = t33t + (1.283 * t33t * t33t - 0.374 * t33t - 0.015)

    return round(theta_fc * 100.0, 2), round(theta_wp * 100.0, 2)


def fetch_era5_land_parcel(name: str, cfg: dict) -> list[dict]:
    """Fetch 2015-2024 daily weather (ERA5) + daily multi-layer soil moisture (ERA5-Land) via Open-Meteo."""
    daily_weather_vars = [
        "temperature_2m_mean",
        "temperature_2m_max",
        "temperature_2m_min",
        "relative_humidity_2m_mean",
        "precipitation_sum",
        "et0_fao_evapotranspiration",
        "wind_speed_10m_max",
        "shortwave_radiation_sum",
    ]
    daily_sm_vars = [
        "soil_moisture_0_to_7cm_mean",
        "soil_moisture_7_to_28cm_mean",
        "soil_moisture_28_to_100cm_mean",
    ]
    weather_params = {
        "latitude": cfg["latitude"],
        "longitude": cfg["longitude"],
        "start_date": START_DATE,
        "end_date": END_DATE,
        "daily": ",".join(daily_weather_vars),
        "timezone": "Africa/Casablanca",
        "models": "era5",
    }
    sm_params = {
        "latitude": cfg["latitude"],
        "longitude": cfg["longitude"],
        "start_date": START_DATE,
        "end_date": END_DATE,
        "daily": ",".join(daily_sm_vars),
        "timezone": "Africa/Casablanca",
        "models": "era5_land",
    }
    weather_payload = http_get_json("https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(weather_params), timeout=60)
    sm_payload = http_get_json("https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(sm_params), timeout=60)

    sm_daily = sm_payload["daily"]
    sm_by_day: dict[str, tuple[float, float, float]] = {}
    for i, day in enumerate(sm_daily["time"]):
        s0 = sm_daily["soil_moisture_0_to_7cm_mean"][i]
        s1 = sm_daily["soil_moisture_7_to_28cm_mean"][i]
        s2 = sm_daily["soil_moisture_28_to_100cm_mean"][i]
        if s0 is not None and s1 is not None and s2 is not None:
            sm_by_day[day] = (float(s0), float(s1), float(s2))

    daily = weather_payload["daily"]
    rows = []
    root_cm = cfg["root_depth_cm"]
    # Root-zone weights over ERA5-Land soil layers (0-7, 7-28, 28-100 cm)
    w0 = max(0.0, min(7.0, root_cm) - 0.0)
    w1 = max(0.0, min(28.0, root_cm) - 7.0)
    w2 = max(0.0, min(100.0, root_cm) - 28.0)
    wt = w0 + w1 + w2

    for i, day in enumerate(daily["time"]):
        vals = {
            "temp_mean_c": daily["temperature_2m_mean"][i],
            "temp_max_c": daily["temperature_2m_max"][i],
            "temp_min_c": daily["temperature_2m_min"][i],
            "humidity_mean_pct": daily["relative_humidity_2m_mean"][i],
            "wind_speed_max_ms": daily["wind_speed_10m_max"][i],
            "solar_radiation_mj": daily["shortwave_radiation_sum"][i],
            "precipitation_mm": daily["precipitation_sum"][i],
            "et0_fao_mm": daily["et0_fao_evapotranspiration"][i],
        }
        if any(v is None for v in vals.values()) or day not in sm_by_day:
            continue
        sm0, sm1, sm2 = sm_by_day[day]
        sm_root = (w0 * sm0 + w1 * sm1 + w2 * sm2) / wt

        et0 = float(vals["et0_fao_mm"])
        precip = float(vals["precipitation_mm"])
        etc_mm = round(et0 * cfg["kc"], 3)
        p_eff_mm = round(precip * 0.8, 3) if precip > 2.0 else 0.0
        legacy_need_mm = round(max(0.0, et0 * 0.85 - p_eff_mm), 3)

        rows.append(
            {
                "date": day,
                "parcel": name,
                "parcel_id": cfg["parcel_id"],
                "latitude": cfg["latitude"],
                "longitude": cfg["longitude"],
                "data_source": "open_meteo_archive_api",
                "data_model": "era5+era5_land",
                **{k: round(float(v), 4) for k, v in vals.items()},
                "sm_0_7cm_m3m3": round(sm0, 5),
                "sm_7_28cm_m3m3": round(sm1, 5),
                "sm_28_100cm_m3m3": round(sm2, 5),
                "sm_root_m3m3": round(sm_root, 5),
                "etc_mm": etc_mm,
                "p_eff_mm": p_eff_mm,
                "legacy_irrigation_need_mm": legacy_need_mm,
                "legacy_water_required": int(legacy_need_mm >= 2.0),
            }
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-soil", action="store_true", help="Re-télécharger SoilGrids et OpenLandMap même si déjà présents.")
    args = parser.parse_args()

    profiles_json_path = os.path.join(BASE_DIR, "parcels_soil_profiles.json")
    comp_csv_path = os.path.join(BASE_DIR, "parcels_soil_comparison.csv")

    if os.path.exists(profiles_json_path) and not args.refresh_soil:
        print(f"[1-2/3] Réutilisation des profils sol existants : {profiles_json_path}")
        with open(profiles_json_path, encoding="utf-8") as f:
            soil_profiles = json.load(f)
    else:
        print("[1/3] Extraction des profils SoilGrids v2.0 (250 m)...")
        sg_data = {}
        for name, cfg in PARCELS.items():
            sg_data[name] = fetch_soilgrids_profile(cfg["latitude"], cfg["longitude"])
            print(f"  -> {name} ({cfg['latitude']}, {cfg['longitude']}) OK")
            time.sleep(0.3)

        print("[2/3] Extraction des couches OpenLandMap (250 m COG)...")
        olm_data = fetch_openlandmap_profiles(PARCELS)
        for name in PARCELS:
            print(f"  -> {name} OLM FC 33kPa={olm_data[name].get('fc_33kpa_pct')}")

        soil_profiles = {}
        comparison_rows = []
        for name, cfg in PARCELS.items():
            z_root = cfg["root_depth_cm"]
            sg = sg_data[name]
            olm = olm_data[name]

            sand = depth_weighted_average(sg["sand"]["depths"], z_root)
            silt = depth_weighted_average(sg["silt"]["depths"], z_root)
            clay = depth_weighted_average(sg["clay"]["depths"], z_root)
            bdod = depth_weighted_average(sg["bdod"]["depths"], z_root)
            soc = depth_weighted_average(sg["soc"]["depths"], z_root)
            ph = depth_weighted_average(sg["phh2o"]["depths"], z_root)
            sg_fc = depth_weighted_average(sg["wv0033"]["depths"], z_root)
            sg_wp = depth_weighted_average(sg["wv1500"]["depths"], z_root)

            olm_fc = openlandmap_root_average(olm.get("fc_33kpa_pct", {}), z_root)
            olm_bd = openlandmap_root_average(olm.get("bulk_density_gcm3", {}), z_root)
            olm_sand = openlandmap_root_average(olm.get("sand_pct", {}), z_root)
            olm_soc = openlandmap_root_average(olm.get("soc_gkg", {}), z_root)

            sr_fc, sr_wp = saxton_rawls_hydraulics(sand, clay, soc)
            fc_pct = round((olm_fc + sg_fc) / 2.0, 2) if (olm_fc is not None and sg_fc is not None) else (olm_fc or sg_fc)
            wp_pct = round(sg_wp, 2) if sg_wp is not None else sr_wp
            awc_pct = round(max(1.0, fc_pct - wp_pct), 2)
            root_mm = z_root * 10.0
            awc_mm = round((awc_pct / 100.0) * root_mm, 2)
            raw_mm = round(awc_mm * cfg["depletion_p"], 2)
            theta_crit_pct = round(fc_pct - cfg["depletion_p"] * (fc_pct - wp_pct), 2)

            summary = {
                "parcel": name,
                "parcel_id": cfg["parcel_id"],
                "zone": cfg["zone"],
                "latitude": cfg["latitude"],
                "longitude": cfg["longitude"],
                "coordinate_status": "representative_point_to_be_confirmed_on_field",
                "crop": cfg["crop"],
                "kc": cfg["kc"],
                "root_depth_cm": z_root,
                "depletion_p": cfg["depletion_p"],
                "role_edge": cfg["role_edge"],
                "sand_pct": sand,
                "silt_pct": silt,
                "clay_pct": clay,
                "bulk_density_gcm3": bdod,
                "soc_gkg": soc,
                "organic_matter_pct": round((soc / 10.0) * 1.724, 3),
                "ph_h2o": ph,
                "soilgrids_fc_33kpa_pct": sg_fc,
                "soilgrids_wp_1500kpa_pct": sg_wp,
                "openlandmap_fc_33kpa_pct": olm_fc,
                "openlandmap_bd_gcm3": olm_bd,
                "openlandmap_sand_pct": olm_sand,
                "openlandmap_soc_gkg": olm_soc,
                "saxton_rawls_fc_pct": sr_fc,
                "saxton_rawls_wp_pct": sr_wp,
                "field_capacity_pct": fc_pct,
                "wilting_point_pct": wp_pct,
                "theta_crit_pct": theta_crit_pct,
                "awc_pct": awc_pct,
                "awc_mm": awc_mm,
                "raw_mm": raw_mm,
            }
            comparison_rows.append(summary)
            soil_profiles[name] = {
                "summary": summary,
                "soilgrids_by_depth": sg,
                "openlandmap_by_depth": olm,
                "geospatial_note": (
                    "Valeurs issues des bases géospatiales SoilGrids v2.0 (ISRIC, 250 m) et "
                    "OpenLandMap (OpenGeoHub, 250 m). Ce sont des estimations spatiales et non "
                    "des analyses physico-chimiques in situ."
                ),
            }

        with open(profiles_json_path, "w", encoding="utf-8") as f:
            json.dump(soil_profiles, f, indent=2, ensure_ascii=False)

        with open(comp_csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(comparison_rows[0].keys()), delimiter=";")
            writer.writeheader()
            writer.writerows(comparison_rows)
        print(f"[OK] Profils sol sauvegardés : {profiles_json_path} & {comp_csv_path}")

    print("[3/3] Téléchargement ERA5-Land (2015-2024, météo + 3 couches humidité du sol)...")
    all_rows = []
    for name, cfg in PARCELS.items():
        time.sleep(3.0)
        prows = fetch_era5_land_parcel(name, cfg)
        prof = soil_profiles[name]["summary"]
        # Join static soil features + compute soil-water state targets
        for idx, r in enumerate(prows):
            r["crop"] = prof["crop"]
            r["kc"] = prof["kc"]
            r["root_depth_cm"] = prof["root_depth_cm"]
            r["depletion_p"] = prof["depletion_p"]
            r["sand_pct"] = prof["sand_pct"]
            r["silt_pct"] = prof["silt_pct"]
            r["clay_pct"] = prof["clay_pct"]
            r["bulk_density_gcm3"] = prof["bulk_density_gcm3"]
            r["soc_gkg"] = prof["soc_gkg"]
            r["field_capacity_pct"] = prof["field_capacity_pct"]
            r["wilting_point_pct"] = prof["wilting_point_pct"]
            r["theta_crit_pct"] = prof["theta_crit_pct"]
            r["awc_mm"] = prof["awc_mm"]
            r["raw_mm"] = prof["raw_mm"]

            # Current soil water deficit relative to Field Capacity (mm)
            sm_pct = r["sm_root_m3m3"] * 100.0
            root_mm = prof["root_depth_cm"] * 10.0
            r["soil_deficit_fc_mm"] = round(max(0.0, (prof["field_capacity_pct"] - sm_pct) / 100.0 * root_mm), 3)
            # Net irrigation need balancing ETc, effective rain, and soil water retention vs RAW
            r["soil_aware_need_mm"] = round(
                max(0.0, r["etc_mm"] - r["p_eff_mm"] + max(0.0, (prof["theta_crit_pct"] - sm_pct) / 100.0 * root_mm * 0.25)),
                3,
            )

        # Add next-day (t+1) ERA5-Land soil moisture & irrigation state targets (strictly causal)
        for idx in range(len(prows) - 1):
            nxt = prows[idx + 1]
            cur = prows[idx]
            root_mm = prof["root_depth_cm"] * 10.0
            cur["target_sm_root_next_m3m3"] = nxt["sm_root_m3m3"]
            next_sm_pct = nxt["sm_root_m3m3"] * 100.0
            cur["target_deficit_fc_next_mm"] = round(
                max(0.0, (prof["field_capacity_pct"] - next_sm_pct) / 100.0 * root_mm), 3
            )
            # Soil-aware irrigation label for day t+1:
            # 1 if next-day ERA5-Land soil moisture is below critical RAW threshold OR (ETc - P_eff >= 2 mm AND soil below FC)
            below_crit = next_sm_pct < prof["theta_crit_pct"]
            high_demand = (nxt["etc_mm"] - nxt["p_eff_mm"] >= 2.0) and (next_sm_pct < prof["field_capacity_pct"])
            cur["target_irrigation_soil_aware_next"] = int(below_crit or high_demand)
        if prows:
            prows.pop()  # drop last day without t+1 target
        all_rows.extend(prows)
        print(f"  -> {name}: {len(prows)} jours enrichis")

    enriched_csv_path = os.path.join(BASE_DIR, "souss_parcels_enriched_era5land.csv")
    with open(enriched_csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    with open(enriched_csv_path, "rb") as f:
        enriched_sha = hashlib.sha256(f.read()).hexdigest()

    meta = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "parcels": list(PARCELS.keys()),
        "period": {"start": START_DATE, "end": END_DATE},
        "climate_and_soil_moisture_source": {
            "provider": "Open-Meteo Historical Weather API",
            "model": "era5_land",
            "spatial_resolution": "~9 km (0.1 deg)",
            "soil_moisture_layers": [
                "soil_moisture_0_to_7cm",
                "soil_moisture_7_to_28cm",
                "soil_moisture_28_to_100cm",
            ],
        },
        "soil_properties_sources": {
            "physical_and_1500kpa": "ISRIC SoilGrids v2.0 REST API (250 m resolution)",
            "hydraulic_33kpa_and_check": "OpenLandMap 250 m COG (s3.openlandmap.org/arco) + Saxton & Rawls (2006) check",
            "static_warning": (
                "Les propriétés physiques et hydriques du sol sont statiques par parcelle (3 points géographiques) "
                "et associées aux séries quotidiennes. Elles ne constituent pas des mesures quotidiennes indépendantes."
            ),
        },
        "coordinate_note": (
            "Les latitudes/longitudes enregistrées sont les points de référence actuellement fournis "
            "pour chaque zone agricole. Elles ne proviennent pas d'un relevé GPS ni des limites "
            "cadastrales des parcelles; les confirmer avec les coordonnées exactes du terrain avant "
            "toute interprétation locale."
        ),
        "coordinate_reference": {
            name: {
                "latitude": cfg["latitude"],
                "longitude": cfg["longitude"],
                "status": "representative_point_to_be_confirmed_on_field",
            }
            for name, cfg in PARCELS.items()
        },
        "n_rows": len(all_rows),
        "csv_sha256": enriched_sha,
    }
    meta_path = os.path.join(BASE_DIR, "souss_parcels_enriched_metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    print(f"[OK] Jeu multi-parcelle enrichi : {enriched_csv_path} ({len(all_rows)} lignes)")


if __name__ == "__main__":
    main()
