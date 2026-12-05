#!/usr/bin/env python3
"""
Étape 3 : Génération des Graphiques de Performance & Sécurité du Firmware STM32 (Membre 1).
Produit les visuels officiels pour les Slides 7, 8 et 9 de la soutenance :
- Chronologie des 731 jours dans le Souss (Température, ET0, Déclenchements pompe)
- Zoom sur l'incident maîtrisé par le Watchdog au jour 200
- Carte de saisie des métriques Flash/RAM/latence à relever sur la cible
"""

import os
import sys
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from tinyml_runtime import load_model, predict

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "data", "copernicus_souss_climate_data.csv")
OUTPUT_PLOT_1 = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "schemas", "stm32_watchdog_timeline_souss.png")
OUTPUT_PLOT_2 = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "schemas", "stm32_hardware_metrics.png")

os.makedirs(os.path.dirname(OUTPUT_PLOT_1), exist_ok=True)

def generate_step3_visuals():
    print("=" * 75)
    print("   ÉTAPE 3 : GÉNÉRATION DES GRAPHIQUES POUR LES SLIDES 7, 8 ET 9")
    print("=" * 75)

    if not os.path.exists(DATA_PATH):
        print(f"[ERREUR] Dataset introuvable : {DATA_PATH}")
        return

    df = pd.read_csv(DATA_PATH)
    model = load_model()
    n = len(df)
    days = np.arange(n)

    # Réplication de la logique d'inférence
    pump_decisions = []
    FAULT_DAY = 200

    for idx, row in df.iterrows():
        values = {
            "temp_mean_c": row["temp_mean_c"],
            "humidity_mean_pct": row["humidity_mean_pct"],
            "wind_speed_max_ms": row["wind_speed_max_ms"],
            "solar_radiation_mj": row["solar_radiation_mj"],
            "et0_fao_mm": row["et0_fao_mm"],
            "p_eff_mm": row["p_eff_mm"],
        }
        if idx == FAULT_DAY:
            values["temp_mean_c"] = 48.0
            values["et0_fao_mm"] = 12.0

        dec, _ = predict(model, values)
        pump_decisions.append(dec)

    pump_decisions = np.array(pump_decisions)

    # ---------------------------------------------------------
    # GRAPHIQUE 1 : CHRONOLOGIE 731 JOURS & SÉCURITÉ WATCHDOG (SLIDE 8)
    # ---------------------------------------------------------
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 6.5), sharex=True, dpi=200)

    # Température et ET0
    ax1.plot(days, df["temp_mean_c"], color="#f59e0b", label="Température Moyenne (°C)", alpha=0.85, linewidth=1.2)
    ax1.plot(days, df["et0_fao_mm"] * 4.0, color="#ef4444", label="Évapotranspiration ET0 (x4 échelle)", linewidth=1.4)
    ax1.set_ylabel("Conditions Météo", fontweight="bold", fontsize=10)
    ax1.set_title("Simulation du modèle exporté sur le CSV météo", fontweight="bold", fontsize=12)
    ax1.grid(True, linestyle=":", alpha=0.6)
    ax1.legend(loc="upper left")

    # Décisions Pompe et Alerte Watchdog
    ax2.plot(days, pump_decisions, color="#10b981", label="État Pompe Prédit (1=ON, 0=OFF)", linewidth=1.0)
    ax2.scatter([FAULT_DAY], [pump_decisions[FAULT_DAY]], color="#dc2626", s=140, zorder=5, label="Scénario de panne injecté (simulation)")
    ax2.annotate("Valeurs de capteur\nmodifiées dans la simulation", xy=(FAULT_DAY, pump_decisions[FAULT_DAY]), xytext=(FAULT_DAY + 35, 0.65),
                 arrowprops=dict(facecolor="#dc2626", shrink=0.08, width=2, headwidth=8),
                 fontweight="bold", color="#dc2626", fontsize=9.5,
                 bbox=dict(boxstyle="round,pad=0.4", fc="#fee2e2", ec="#ef4444", lw=1.2))

    ax2.set_xlabel("Jours Écoulés (2023 - 2024)", fontweight="bold", fontsize=10)
    ax2.set_ylabel("Décision Pompe", fontweight="bold", fontsize=10)
    ax2.set_ylim(-0.15, 1.25)
    ax2.set_yticks([0, 1])
    ax2.set_yticklabels(["Repos (OFF)", "Actif (ON)"])
    ax2.grid(True, linestyle=":", alpha=0.6)
    ax2.legend(loc="upper right")

    plt.tight_layout()
    plt.savefig(OUTPUT_PLOT_1)
    plt.close()
    print(f"[OK] Chronologie simulée générée : {OUTPUT_PLOT_1}")

    # ---------------------------------------------------------
    # GRAPHIQUE 2 : MÉTRIQUES MATÉRIELLES EMBARQUÉES (SLIDE 9)
    # ---------------------------------------------------------
    fig, (ax_mem, ax_lat) = plt.subplots(1, 2, figsize=(11, 4.2), dpi=200)

    ax_mem.axis("off")
    ax_lat.axis("off")
    ax_mem.text(0.5, 0.58, "Flash / RAM", ha="center", fontsize=16, fontweight="bold")
    ax_mem.text(0.5, 0.40, "À relever depuis le fichier .map\ndu build STM32", ha="center", fontsize=12)
    ax_lat.text(0.5, 0.58, "Latence DWT", ha="center", fontsize=16, fontweight="bold")
    ax_lat.text(0.5, 0.40, "À mesurer sur la carte\navec répétitions", ha="center", fontsize=12)

    plt.tight_layout()
    plt.savefig(OUTPUT_PLOT_2)
    plt.close()
    print(f"[OK] Carte de mesures à compléter générée : {OUTPUT_PLOT_2}")

    print("\nVisuels de simulation générés ; aucune métrique matérielle n'est simulée.")

if __name__ == "__main__":
    generate_step3_visuals()
