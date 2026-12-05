#!/usr/bin/env python3
"""
Simulateur Logiciel 100% PC de la Carte STM32 Nucleo-F401RE (Membre 1).
Exécute l'émulation du microcontrôleur Cortex-M4 et du modèle TinyML pour la région du Souss
SANS AUCUN MATÉRIEL PHYSIQUE.

Mode 1 : Validation automatique des 5 scénarios réels du Souss
Mode 2 : Mode interactif (saisie manuelle des conditions météo au clavier)
"""

import time
from tinyml_runtime import load_model, predict

SOUSS_SCENARIOS = [
    {
        "id": 1,
        "name": "Canicule d'Été à Taroudant (Juillet/Août)",
        "context": "Déficit hydrique extrême, ET0 très élevée (7.8 mm/j)",
        "temp": 38.5, "humidity": 20.0, "wind": 6.5, "solar": 28.5, "et0": 7.8, "p_eff": 0.0,
        "expected": 1
    },
    {
        "id": 2,
        "name": "Journée d'Hiver Humide (Janvier)",
        "context": "Faible évapotranspiration (1.8 mm/j), pluies résiduelles",
        "temp": 16.0, "humidity": 85.0, "wind": 3.2, "solar": 11.5, "et0": 1.8, "p_eff": 3.0,
        "expected": 0
    },
    {
        "id": 3,
        "name": "Printemps Maraîcher dans la Plaine du Souss (Avril)",
        "context": "Besoins normaux pour la croissance des cultures (ET0 4.6 mm/j)",
        "temp": 25.0, "humidity": 52.0, "wind": 4.0, "solar": 22.0, "et0": 4.6, "p_eff": 0.0,
        "expected": 1
    },
    {
        "id": 4,
        "name": "Épisode de Chergui (Vent chaud et sec du désert)",
        "context": "Évapotranspiration maximale (9.2 mm/j) et air très sec (12%)",
        "temp": 42.0, "humidity": 12.0, "wind": 9.5, "solar": 31.0, "et0": 9.2, "p_eff": 0.0,
        "expected": 1
    },
    {
        "id": 5,
        "name": "Automne Tempéré (Novembre)",
        "context": "Conditions modérées, pas de stress hydrique immédiat",
        "temp": 19.5, "humidity": 68.0, "wind": 2.5, "solar": 14.0, "et0": 2.3, "p_eff": 0.0,
        "expected": 0
    }
]

def tinyml_predict_souss_irrigation(model, temp, humidity, wind, solar, et0, p_eff):
    values = {
        "temp_mean_c": temp,
        "humidity_mean_pct": humidity,
        "wind_speed_max_ms": wind,
        "solar_radiation_mj": solar,
        "et0_fao_mm": et0,
        "p_eff_mm": p_eff,
    }
    return predict(model, values)

def run_scenarios_mode():
    model = load_model()
    print("=" * 75)
    print("   ÉMULATION LOGICIELLE 100% PC : CIBLE STM32 NUCLEO-F401RE")
    print("   Projet : Irrigation Intelligente Edge AI dans la Région du Souss")
    print("   Mode          : Simulation Python du modèle exporté en C")
    print("=" * 75)
    print()

    correct_count = 0

    print(">>> Démarrage de la boucle de test des 5 scénarios du Souss :\n")

    for sc in SOUSS_SCENARIOS:
        decision, comparisons = tinyml_predict_souss_irrigation(
            model, sc["temp"], sc["humidity"], sc["wind"], sc["solar"], sc["et0"], sc["p_eff"]
        )

        is_valid = (decision == sc["expected"])
        if is_valid:
            correct_count += 1

        status_str = "[CONFORME]" if is_valid else "[DIVERGENT]"
        action_str = ">>> POMPE ACTIVÉE (Arrosage requis)" if decision else "--- POMPE ÉTEINTE (Pas d'arrosage)"

        print(f"Scénario {sc['id']}/5 : {sc['name']}")
        print(f"  • Contexte : {sc['context']}")
        print(f"  • Entrées  : Temp={sc['temp']}°C | Hum={sc['humidity']}% | Vent={sc['wind']} m/s | Rad={sc['solar']} MJ | ET0={sc['et0']} mm/j | P_eff={sc['p_eff']} mm/j")
        print(f"  • Décision : {action_str}")
        print(f"  • Comparaisons arbre : {comparisons} | Statut : {status_str}")
        print()
        time.sleep(0.2)

    print("=" * 75)
    print("   BILAN DE LA SIMULATION LOGICIELLE :")
    print("=" * 75)
    print(f"  Conformité des vecteurs : {correct_count}/{len(SOUSS_SCENARIOS)}")
    print("  Les cycles et la mémoire doivent être mesurés sur STM32, pas par ce simulateur.")
    print("=" * 75)
    print("\nFin de l'émulation logicielle.")

def run_interactive_mode():
    model = load_model()
    print("=" * 75)
    print("   MODE INTERACTIF : TESTEZ VOS PROPRES CONDITIONS MÉTÉO DU SOUSS")
    print("=" * 75)
    try:
        t = float(input("Entrez la Température moyenne en °C (ex: 32.0) : "))
        h = float(input("Entrez l'Humidité relative en % (ex: 35.0)     : "))
        w = float(input("Entrez la Vitesse du vent en m/s (ex: 5.0)     : "))
        s = float(input("Entrez le Rayonnement solaire en MJ (ex: 26.0) : "))
        et0 = float(input("Entrez l'Évapotranspiration ET0 en mm/j (ex: 6.5) : "))
        p_eff = float(input("Entrez la pluie efficace P_eff en mm/j (ex: 0.0) : "))

        decision, comparisons = tinyml_predict_souss_irrigation(model, t, h, w, s, et0, p_eff)

        print("\n--- RÉSULTAT DU STM32 VIRTUEL ---")
        if decision:
            print(">>> DÉCISION : ARROSAGE ACTIVÉ (La pompe démarre)")
        else:
            print("--- DÉCISION : PAS D'ARROSAGE (La pompe reste éteinte)")
        print(f"Comparaisons dans l'arbre : {comparisons}. Mesurer la latence sur STM32.\n")
    except ValueError:
        print("[ERREUR] Veuillez entrer des nombres valides.")

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--interactive":
        run_interactive_mode()
    else:
        run_scenarios_mode()
