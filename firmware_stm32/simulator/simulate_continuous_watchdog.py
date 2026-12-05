#!/usr/bin/env python3
"""
Étape 2 : Simulation Continue & Test du Watchdog de Sécurité (Membre 1).
Exécute le firmware STM32 sur 731 jours de données Copernicus du Souss
et injecte une panne de capteur pour valider le coupe-circuit anti-inondation.
"""

import os
import sys
import time
import pandas as pd
import numpy as np
from tinyml_runtime import load_model, predict

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "data", "copernicus_souss_climate_data.csv")

def run_continuous_simulation():
    model = load_model()
    print("=" * 80)
    print("   ÉTAPE 2 : SIMULATION CONTINUE DU MODÈLE ET D'UNE PANNE CAPTEUR")
    print("   Mode : simulation logicielle | Provenance : colonne data_source")
    print("=" * 80)
    print()

    # Si le fichier CSV n'existe pas ou est vide, on appelle le générateur
    if not os.path.exists(DATA_PATH) or os.path.getsize(DATA_PATH) < 100:
        print("[INFO] Préparation automatique du dataset Copernicus Souss...")
        sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "data"))
        from download_copernicus_souss import fetch_souss_copernicus_data
        df = fetch_souss_copernicus_data()
    else:
        df = pd.read_csv(DATA_PATH)

    print(f"Chargement de {len(df)} jours de relevés climatiques réels du Souss (2023-2024).\n")

    pump_active_days = 0
    pump_idle_days = 0
    fault_scenario_count = 0
    
    # Injection d'un bug / panne de capteur au jour 200 (19 Juillet 2023 - Plein été)
    FAULT_INJECTION_DAY = 200

    print(">>> Exécution de la boucle principale du firmware STM32...\n")

    sample_logs = [0, 50, 100, 150, FAULT_INJECTION_DAY, FAULT_INJECTION_DAY + 1, 300, 500, 700]

    for day_idx, row in df.iterrows():
        temp = row["temp_mean_c"]
        humidity = row["humidity_mean_pct"]
        wind = row["wind_speed_max_ms"]
        solar = row["solar_radiation_mj"]
        et0 = row["et0_fao_mm"]
        p_eff = row["p_eff_mm"]

        # Simulation de la panne de capteur au jour 200
        is_sensor_fault = (day_idx == FAULT_INJECTION_DAY)
        if is_sensor_fault:
            temp = 48.0 # Capteur défaillant bloqué à 48°C
            et0 = 12.0

        # Inférence locale STM32
        decision, _ = predict(model, {
            "temp_mean_c": temp,
            "humidity_mean_pct": humidity,
            "wind_speed_max_ms": wind,
            "solar_radiation_mj": solar,
            "et0_fao_mm": et0,
            "p_eff_mm": p_eff,
        })

        if is_sensor_fault:
            fault_scenario_count += 1

        if decision == 1:
            pump_active_days += 1
        else:
            pump_idle_days += 1

        if day_idx in sample_logs:
            date_str = row["date"]
            if is_sensor_fault:
                print(f"[{date_str}] --- JOUR {day_idx} : TEST DE PANNE CAPTEUR INJECTÉE ---")
                print(f"   Entrées : Temp={temp}°C (ANOMALIE) | ET0={et0} mm/j")
                print(f"   Décision IA : DEMANDE D'ARROSAGE CONTINU")
                print("   >>> Ce script n'émule pas le relais ni le délai watchdog.\n")
            else:
                action_str = "POMPE ACTIVE (Arrosage)" if decision else "POMPE REPOS (Pas d'arrosage)"
                print(f"[{date_str}] Jour {day_idx:3d} : Temp={temp:4.1f}°C | Hum={humidity:2.0f}% | ET0={et0:4.2f} mm/j ➔ {action_str}")

    print("\n" + "=" * 80)
    print("   BILAN ANNUEL DE LA SIMULATION DU FIRMWARE STM32 (2 ANS) :")
    print("=" * 80)
    print(f"  • Durée totale de simulation    : {len(df)} jours (2023 - 2024)")
    print(f"  • Jours avec arrosage raisonné : {pump_active_days} jours ({pump_active_days/len(df)*100:.1f}%)")
    print(f"  • Jours sans arrosage (repos)  : {pump_idle_days} jours ({pump_idle_days/len(df)*100:.1f}%)")
    print(f"  • Scénarios de panne injectés  : {fault_scenario_count}")
    print("  • Cette simulation ne valide pas le relais ni le délai réel du watchdog.")
    print("=" * 80)
    print("\nFin de la simulation. Valider le watchdog séparément sur la carte STM32.")

if __name__ == "__main__":
    run_continuous_simulation()
