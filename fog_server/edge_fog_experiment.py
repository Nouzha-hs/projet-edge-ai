"""Reproducible software experiment for Edge/Fog networking and outage behavior.

Latency values are injected classroom-model delays, not measurements of live hardware.
"""
import json
import time

PARCELS = {
    "Chtouka": {"t": 34.0, "rh": 25.0, "wind": 4.0, "et0": 6.4, "rain": 0.0},
    "Taroudant": {"t": 38.0, "rh": 18.0, "wind": 6.5, "et0": 7.6, "rain": 0.0},
    "Agadir": {"t": 27.0, "rh": 58.0, "wind": 3.0, "et0": 4.1, "rain": 1.0},
}


def irrigation_rule(sample):
    return int(max(0.0, 0.85 * sample["et0"] - sample["rain"]) >= 2.0)


def run_outage_demo():
    # One fog sync, internet loss, edge keeps its last valid parcel state, then resync.
    cache, trace = {}, []
    for name, reading in PARCELS.items():
        cache[name] = dict(reading)
        trace.append({"parcel": name, "event": "fog_sync", "decision": irrigation_rule(reading)})
    for name, cached in cache.items():
        trace.append({"parcel": name, "event": "internet_cut_cached_edge_decision",
                      "decision": irrigation_rule(cached), "source_age_s": 30})
    returned = {name: {**v, "et0": round(v["et0"] + 0.4, 1)} for name, v in PARCELS.items()}
    for name, reading in returned.items():
        cache[name] = reading
        trace.append({"parcel": name, "event": "fog_resync", "decision": irrigation_rule(reading)})
    return trace


def size_and_latency():
    readings = list(PARCELS.items())
    # Approximation d'un extrait CSV météo brut avec noms complets des colonnes,
    # comparée au corps des 3 petits messages d'inférence.
    csv_rows = ["date,parcel,latitude,longitude,temp_mean_c,humidity_mean_pct,wind_speed_max_ms,"
                "et0_fao_mm,precipitation_mm,shortwave_radiation_mj"]
    coordinates = {"Chtouka": (30.30, -9.35), "Taroudant": (30.47, -8.88), "Agadir": (30.42, -9.60)}
    for name, v in readings:
        lat, lon = coordinates[name]
        csv_rows.append(f"2026-06-05,{name},{lat},{lon},{v['t']},{v['rh']},{v['wind']},{v['et0']},{v['rain']},22.5")
    raw_csv = ("\n".join(csv_rows) + "\n").encode()
    # Compact MQTT message: identity, epoch, ET0 x10, effective rain x10, decision.
    messages = [json.dumps({"id": n, "ts": 1796400000, "e": round(v["et0"]*10),
                            "p": round(v["rain"]*10), "w": irrigation_rule(v)}, separators=(",", ":")).encode()
                for n, v in readings]
    compact_size = sum(map(len, messages))
    network = {"raw_daily_weather_csv_bytes": len(raw_csv), "compact_mqtt_payload_bytes": compact_size,
               "reduction_percent": round(100 * (1 - compact_size / len(raw_csv)), 1) if raw_csv else 0,
               "scope": "CSV de démonstration de 3 parcelles vs corps JSON MQTT; sans en-têtes réseau"}
    simulated = {}
    for tier, delay_ms in (("edge", 5), ("fog", 50), ("cloud", 200)):
        # Keep the declared configured delay distinct from host timing jitter.
        start = time.perf_counter()
        time.sleep(delay_ms / 1000)
        observed_ms = (time.perf_counter() - start) * 1000
        simulated[tier] = {"configured_delay_ms": delay_ms, "host_observed_ms": round(observed_ms, 2)}
    return network, simulated


def main():
    network, latency = size_and_latency()
    result = {"experiment_type": "software_simulation", "parcels": list(PARCELS),
              "network_payload_comparison": network, "latency": latency,
              "outage_trace": run_outage_demo(),
              "limitations": ["latence configurée et observée sur le PC; pas une mesure STM32/Internet",
                              "réduction compare uniquement corps JSON; MQTT/TCP/IP headers non inclus",
                              "cache et reprise simulés en mémoire, pas un test de coupure radio réel"]}
    path = "fog_server/edge_fog_experiment_result.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps({"network": network, "latency": latency}, indent=2, ensure_ascii=False))
    print(f"Rapport: {path}")


if __name__ == "__main__":
    main()
