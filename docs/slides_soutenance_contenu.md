# Présentation de soutenance — Projet Edge AI / Fog Computing

## 1. Problématique et objectif

- Irrigation dans le Souss-Massa : décider localement avec des ressources limitées.
- Objectif du prototype : embarquer sur STM32 une décision compacte inspirée d'une règle agronomique, puis illustrer la supervision Fog.
- Périmètre : démonstrateur pédagogique, pas un dispositif agronomique homologué.

## 2. Architecture Edge–Fog–Cloud

- **Edge** : STM32 Nucleo-F401RE, inférence locale et maintien d'une décision avec la dernière valeur disponible.
- **Fog** : passerelle locale simulée pour synchroniser plusieurs parcelles et condenser les données vers un message MQTT.
- **Cloud** : couche non implémentée dans ce prototype.
- Relier les choix au cours : latence, bande passante, continuité hors ligne et placement du calcul.

## 3. Provenance et préparation des données

- Open-Meteo Historical Weather API, endpoint Archive API, paramètre `models=era5` : réanalyse ERA5 via Open-Meteo, sans téléchargement direct depuis le CDS.
- 3 653 jours, du 1 janvier 2015 au 31 décembre 2024, point 30.42°N, −8.87°; fuseau Africa/Casablanca.
- Variables quotidiennes : températures moyenne/max/min, humidité relative moyenne, pluie, ET₀ de l'API, vent maximal à 10 m et rayonnement solaire.
- Détails de collecte et SHA-256 : `data/dataset_metadata.json`.

## 4. Définition de la cible : distiller une règle

- `water_required = 1` si `max(0, 0.85 × ET₀ − pluie efficace) ≥ 2 mm/jour`.
- Les labels sont générés par cette règle, pas par des observations de culture ou de sol.
- L'objectif ML est la **fidélité de l'arbre à la règle** et sa compacité sur STM32.

## 5. Évaluation temporelle

- Split chronologique 80/20 : entraînement jusqu'au 31-12-2022, test 2023–2024 (731 jours).
- Test : 35 labels 0 et 696 labels 1. Arbre : accuracy 0.993, balanced accuracy 0.996, macro-F1 0.965; matrice `[[35,0],[5,691]]`.
- Baseline majoritaire : accuracy 0.952, balanced accuracy 0.500; règle directe : 100 % par construction de la cible.
- Validation complémentaire : leave-one-year-out. Les résultats complets sont dans `ai_model/evaluation_souss.json`.

## 6. Limite de fuite de cible

- ET₀ et pluie efficace sont inclus dans les entrées tout en servant à calculer la cible : le modèle peut retrouver directement la règle.
- Ablation sans ces deux entrées : accuracy 0.934, balanced accuracy 0.871, macro-F1 0.752 (test 2023–2024).
- Les coûts FN=10 / FP=1 sont des points relatifs illustratifs, pas des coûts d'eau ni des dirhams validés.

## 7. Modèles comparés

| Modèle | Accuracy | Balanced accuracy | Macro-F1 | Rôle |
|---|---:|---:|---:|---|
| Arbre TinyML | 0.993 | 0.996 | 0.965 | Export C/int8 pour STM32 |
| Forêt aléatoire | 0.993 | 0.996 | 0.965 | Comparateur Python |
| MLP | 0.995 | 0.984 | 0.971 | Comparateur Python |

Ces scores classifient la même cible dérivée de la règle; les comparateurs ne sont pas déployés dans le firmware.

## 8. Quantification et équivalence

- 15 nœuds; estimation tableau compact : 120 octets avec seuils float, 75 octets en int8 (hors code machine, runtime, pile et alignement).
- Sur le CSV, 3 648/3 653 décisions identiques entre arbre flottant et int8 (99.863 %).
- Test C/Python : 522 vecteurs × 6 caractéristiques; 0 différence de quantification et 0 différence de prédiction.
- Cette parité vérifie l'export, pas la qualité agronomique du label.

## 9. Validation sur carte STM32

- NUCLEO-F401RE, horloge 84 MHz, configuration Debug; capture de débogueur archivée dans `docs/capture_stm32_dwt_int8.png`.
- `test_done=1`, erreurs de quantification = 0, erreurs de prédiction = 0.
- Inférence : 55 cycles moyens / 65 maximum, soit environ 0.655 / 0.774 µs.
- Préparation + quantification + inférence : 676 / 730 cycles, soit environ 8.05 / 8.69 µs.
- Tailles du firmware de banc complet : Debug 25 020 B Flash et 1 680 B RAM statique; Release 21 416 B Flash et 1 680 B RAM statique. Les vecteurs et le banc sont inclus; ce n'est pas la taille du seul modèle.

## 10. Démonstration Edge/Fog

- Trois parcelles fictives : Chtouka, Taroudant et Agadir.
- Exemple de transport : extrait CSV 303 B, corps MQTT compact 155 B, réduction calculée 48.8 %; en-têtes de protocoles exclus.
- Coupure, décision Edge depuis le cache, retour et resynchronisation sont simulés en mémoire.
- Délais configurés Edge/Fog/Cloud : 5/50/200 ms; ce ne sont pas des mesures de latence réseau réel.

## 11. Benchmark hydrique simulé

- 90 jours × 10 graines; météo, sol et pompe synthétiques.
- Stratégies : horaire fixe, seuil d'humidité, règle directe, Edge ET₀ et TinyML.
- Eau en m³/ha, jours de stress, arrosages et moyenne ± écart-type. Le prix par défaut de l'eau (1 MAD/m³) est hypothétique.

| Scénario | TinyML : eau (m³/ha) | Règle : eau (m³/ha) | Stress TinyML / règle (jours) |
|---|---:|---:|---:|
| Sécheresse | 5 040 ± 0 | 5 040 ± 0 | 0 / 0 |
| Chergui | 8 206 ± 19 | 8 206 ± 19 | 0.5 / 0 |
| Pluie | 50 ± 100.3 | 50 ± 100.3 | 1.8 / 1.8 |

Le contrôleur commun enchaîne des impulsions de 30 minutes jusqu'à 40 % d'humidité simulée (fenêtre 04:00–08:00; secours sous 20 %). Cela permet de comparer la décision TinyML et la règle directe avec le même actionneur simulé. Le benchmark ne démontre pas d'économie de terrain; l'horaire fixe sous-arrose en sécheresse.

## 12. Conclusion et limites restantes

- Réalisé : provenance traçable, évaluation de fidélité temporelle, export int8, parité C/Python, test Nucleo, démonstrations Fog et benchmark multi-scénarios.
- À réaliser avant une revendication agricole : comparaison à des mesures terrain, validation agronomique des paramètres, version de production mesurée sans code/vecteurs de test, test physique du watchdog/pompe et coupure réseau réelle.
- Message de conclusion : l'intérêt démontré est l'exécution locale compacte et la continuité illustrée en simulation; un gain réel d'eau reste à mesurer.
