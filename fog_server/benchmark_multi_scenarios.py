"""Multi-scenario irrigation benchmark (synthetic teaching simulation).

Reports means and standard deviations for fixed schedule, soil threshold, direct
agronomic rule, ET0 Edge policy, and exported TinyML. Binary requests use the same
predawn soil-feedback actuator model. This is a simulator, not a field trial.
"""
import argparse
import csv
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "firmware_stm32", "simulator"))
from tinyml_runtime import load_model, predict

from benchmark_eau import (STEP_H, STEPS_PER_DAY, MM_TO_M3HA, PUMP_MM_H, SOIL0,
    STRESS_LEVEL, KC, SCENARIOS, generate_season, simulate, EdgeAI, SeuilFixe)


PROFILES = {
    "secheresse": {"mix": {"canicule": 1.0}, "rain_probability": 0.0, "rain_mm": 0.0},
    "chergui": {"mix": {"chergui": 1.0}, "rain_probability": 0.01, "rain_mm": 3.0},
    "pluie": {"mix": {"hiver": 1.0}, "rain_probability": 0.30, "rain_mm": 6.0},
}

IRRIGATION_START_HOUR = 4.0
IRRIGATION_END_HOUR = 8.0
SOIL_REFILL_TARGET_PCT = 40.0


def dose_controller(soil, requested, s):
    """Shared actuator model: pulse while requested (or critical) until soil target."""
    safety_request = soil < STRESS_LEVEL
    return (IRRIGATION_START_HOUR <= s["hour"] < IRRIGATION_END_HOUR
            and soil < SOIL_REFILL_TARGET_PCT
            and (requested or safety_request))


class HoraireFixe:
    """Arrosage non piloté par capteur: 30 minutes à 04:00 tous les deux jours."""
    def decide(self, soil, pump, s, steps, i):
        return s["hour"] == 4.0 and s["day"] % 2 == 0


class HumiditeHysteresis:
    """Approximation d'un Edge à seuil d'humidité, avec hystérésis 30/40 %."""
    def decide(self, soil, pump, s, steps, i):
        if soil < 30.0:
            return True
        if soil >= 40.0:
            return False
        return pump


class RegleAgronomique:
    """Direct daily reference with the same soil-feedback dose controller as TinyML."""
    def __init__(self):
        self.daily_decision = 0

    def decide(self, soil, pump, s, steps, i):
        if s["hour"] == 0:
            start = max(0, i - STEPS_PER_DAY)
            history = steps[start:i] if i else [s]
            et0_mm_day = sum(x["et0"] for x in history) * STEP_H if i else 5.0
            rain_mm = s.get("rain_mm", 0.0)
            effective_rain = rain_mm * 0.8 if rain_mm > 2.0 else 0.0
            self.daily_decision = int(max(0.0, 0.85 * et0_mm_day - effective_rain) >= 2.0)
        return dose_controller(soil, bool(self.daily_decision), s)


class TinyMLExportPolicy:
    """Run the exported tree; a shared soil-feedback controller sets pulse duration."""
    def __init__(self):
        self.model = load_model()
        self.daily_decision = 0
        self.daily_pulses = 0

    def decide(self, soil, pump, s, steps, i):
        if s["hour"] == 0:
            start = max(0, i - STEPS_PER_DAY)
            history = steps[start:i] if i else [s]
            denom = max(1, len(history))
            values = {
                "temp_mean_c": sum(x["t"] for x in history) / denom,
                "humidity_mean_pct": sum(x["rh"] for x in history) / denom,
                "wind_speed_max_ms": max((x["wind"] for x in history), default=s["wind"]),
                "solar_radiation_mj": sum(x["rad"] for x in history) * 0.0018,
                "et0_fao_mm": sum(x["et0"] for x in history) * STEP_H if i else 5.0,
                "p_eff_mm": s.get("rain_mm", 0.0) * 0.8,
            }
            self.daily_decision, _ = predict(self.model, values)
        # The classifier requests irrigation; soil feedback applies 30-minute
        # pulses until the refill target or the end of the predawn window.
        return dose_controller(soil, bool(self.daily_decision), s)


def make_profile_season(profile, days, seed):
    info = PROFILES[profile]
    steps = generate_season(days, info["mix"], seed)
    rng = random.Random(seed + 991)
    rainy_days = {day for day in range(days) if rng.random() < info["rain_probability"]}
    for s in steps:
        s["rain_mm"] = info["rain_mm"] if s["hour"] == 0 and s["day"] in rainy_days else 0.0
    return steps


def simulate_with_rain(steps, policy):
    soil, pump, applied, stress, irrigations = SOIL0, False, 0.0, 0, 0
    last_pump = False
    for i, s in enumerate(steps):
        pump = policy.decide(soil, pump, s, steps, i)
        if pump and not last_pump:
            irrigations += 1
        last_pump = pump
        applied += PUMP_MM_H * STEP_H if pump else 0.0
        etc = KC * s["et0"] * STEP_H
        soil += ((PUMP_MM_H * STEP_H if pump else 0.0) - etc + s.get("rain_mm", 0.0)) * 2.0
        soil = min(100.0, max(0.0, soil))
        stress += soil < STRESS_LEVEL
    n = len(steps)
    return {"water_m3ha": applied * MM_TO_M3HA,
            "stress_days": stress / STEPS_PER_DAY,
            "irrigations": irrigations,
            "soil_final_pct": soil}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--water-price-mad-m3", type=float, default=1.0,
                        help="Hypothèse de coût par m3 pompé; valeur pédagogique à remplacer par le tarif réel.")
    parser.add_argument("--out", default=".")
    args = parser.parse_args()
    policies = {"horaire_fixe": HoraireFixe, "seuil_humidite": HumiditeHysteresis,
                "regle_agronomique": RegleAgronomique,
                "edge_et0_planifie": EdgeAI, "tinyml_exported_tree": TinyMLExportPolicy}
    observations = []
    for scenario in PROFILES:
        for seed in range(args.seeds):
            steps = make_profile_season(scenario, args.days, seed)
            for name, factory in policies.items():
                result = simulate_with_rain(steps, factory())
                observations.append({"scenario": scenario, "seed": seed, "strategie": name, **result})

    grouped = {}
    for row in observations:
        grouped.setdefault((row["scenario"], row["strategie"]), []).append(row)
    summaries = []
    for (scenario, strategy), rows in sorted(grouped.items()):
        entry = {"scenario": scenario, "strategie": strategy, "n_seeds": len(rows)}
        for metric in ("water_m3ha", "stress_days", "irrigations", "soil_final_pct"):
            vals = [r[metric] for r in rows]
            entry[f"{metric}_mean"] = statistics.mean(vals)
            entry[f"{metric}_std"] = statistics.stdev(vals) if len(vals) > 1 else 0.0
        fixed_rows = grouped[(scenario, "horaire_fixe")]
        fixed_water = statistics.mean(r["water_m3ha"] for r in fixed_rows)
        entry["water_saving_vs_fixed_pct_mean"] = (
            100 * (fixed_water - entry["water_m3ha_mean"]) / fixed_water if fixed_water else 0.0)
        entry["water_saving_vs_fixed_mad_mean"] = (
            (fixed_water - entry["water_m3ha_mean"]) * args.water_price_mad_m3)
        summaries.append(entry)
    os.makedirs(args.out, exist_ok=True)
    raw_path = os.path.join(args.out, "benchmark_multi_scenarios_runs.csv")
    summary_path = os.path.join(args.out, "benchmark_multi_scenarios_resume.csv")
    for path, data in ((raw_path, observations), (summary_path, summaries)):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]), delimiter=";")
            writer.writeheader()
            writer.writerows(data)
    print("Benchmark synthétique; les écarts sont calculés sur plusieurs graines.")
    print("TinyML: arbre JSON exporté; vérifier ai_model/quantization_souss.json pour confirmer son hash d'entraînement.")
    print("Référence: regle_agronomique applique directement max(0, 0.85*ET0 - pluie efficace) >= 2 mm/jour.")
    for r in summaries:
        print(f"{r['scenario']:10s} {r['strategie']:20s} eau={r['water_m3ha_mean']:.1f}±{r['water_m3ha_std']:.1f} m3/ha; "
              f"stress={r['stress_days_mean']:.1f}±{r['stress_days_std']:.1f} jours; "
              f"arrosages={r['irrigations_mean']:.1f}±{r['irrigations_std']:.1f}; "
              f"gain eau vs horaire={r['water_saving_vs_fixed_pct_mean']:+.1f}%; "
              f"valeur hypothétique={r['water_saving_vs_fixed_mad_mean']:+.1f} MAD/ha")
    print(f"Fichiers écrits: {raw_path}; {summary_path}")


if __name__ == "__main__":
    main()
