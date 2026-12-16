# Projet Edge AI : Système d'Irrigation Intelligent dans la Région du Souss (Maroc)

Prototype pédagogique d'irrigation intelligente qui réunit un modèle C pour STM32, un simulateur climatique, un broker MQTT et un tableau de bord Node-RED. Le dépôt permet d'étudier une architecture Edge/Fog ; les résultats de simulation ne constituent pas encore une validation agronomique sur le terrain.

---

## 🎯 Contexte & Objectifs du Projet

La **plaine du Souss-Massa** (Taroudant / Agadir : `30.42° N`, `-8.87° W`) est le cœur de la production agricole maraîchère et agrumicole du Maroc. Soumise à un climat semi-aride et à un épuisement critique des nappes phréatiques, l'irrigation doit être raisonnée au plus juste.

La règle agronomique de référence est le besoin net en eau :
$$I_{net} = \max(0, K_c \times ET_0 - P_{eff})$$
Le CSV fourni a été téléchargé depuis le modèle ERA5 via l'API historique Open-Meteo (ce n'est pas un téléchargement direct depuis le CDS Copernicus). Il couvre 2015–2024 à `30.42° N, -8.87° W`, avec température moyenne/max/min, humidité relative moyenne, précipitations, ET₀, vent maximal et rayonnement solaire quotidien. Les détails et la date de téléchargement sont dans `data/dataset_metadata.json`. Le script `data/download_copernicus_souss.py` permet de répéter l'acquisition. Le secours synthétique est désactivé par défaut et doit être demandé avec `--allow-synthetic-fallback`.

Les variables utilisées sont :
- **$T$** : Température de l'air (°C)
- **$RH$** : Humidité relative (%)
- **Vent** : Vitesse du vent à 10m (m/s)
- **Rayonnement** : Énergie solaire incidente (MJ/m²)
- **$ET_0$** : évapotranspiration de référence (mm/jour). Le chemin de secours du script utilise une approximation, pas le calcul FAO-56 Penman-Monteith.

### Interprétation du modèle et évaluations

La cible `water_required` est définie par `max(0, 0.85 × ET₀ − pluie efficace) ≥ 2 mm/jour`. Le TinyML est donc présenté comme une **distillation de règle agronomique dans un modèle embarqué**, et ses métriques mesurent sa fidélité à cette règle; ce ne sont pas des performances agronomiques validées sur le terrain. Le rapport d'entraînement compare aussi la règle directe, une variante sans ses variables de calcul (ET₀/pluie efficace) et une validation par année. Les coûts de faux négatifs/faux positifs sont des points relatifs illustratifs.

`fog_server/benchmark_multi_scenarios.py` compare horaire fixe, seuil d'humidité, planification Edge basée sur ET₀ et l'arbre TinyML exporté dans trois scénarios synthétiques, sur plusieurs graines; il sort la moyenne et l'écart-type. Les montants MAD sont calculés à partir d'un prix d'eau hypothétique de 1 MAD/m³ par défaut. `fog_server/edge_fog_experiment.py` illustre les trois parcelles, le cache pendant une coupure, la reprise, la taille du message compact et les délais configurés Edge/Fog/Cloud. Ces mesures sont des expériences logicielles de cours, pas des mesures d'une STM32 ou d'un réseau terrain.

---

## 🏗️ Architecture Edge/Fog (prototype simulé)

```
+------------------------------------------------------------------------+
|                     1. DONNÉES CLIMATIQUES                             |
|  - Réanalyse ERA5 quotidienne (3653 dates, 2015–2024)                  |
|  - Variables : Température, Humidité, Vent, Rayonnement, Pluie, ET0    |
+-----------------------------------+------------------------------------+
                                    |
                                    v
+------------------------------------------------------------------------+
|                  2. PIPELINE DATA SCIENCE & TINYML (PYTHON)            |
|  - Nettoyage et formulation agronomique du besoin d'irrigation         |
|  - Fidélité de l'arbre à une règle calculée à partir ET0 et pluie      |
|  - Export de l'arbre en C; quantification int8 en étape séparée        |
+-----------------------------------+------------------------------------+
                                    |
                                    v
+------------------------------------------------------------------------+
|              3. EDGE COMPUTING (STM32 NUCLEO-F401RE / CORTEX-M4)       |
|  - Inférence locale en C pur sur vecteurs de scénarios                 |
|  - Mesure DWT présente ; confirmer les chiffres sur carte et build     |
|  - Tests capteurs/relais séparés de la simulation d'inférence          |
+-----------------------------------+------------------------------------+
                                    |
                                    v
+------------------------------------------------------------------------+
|                  4. FOG COMPUTING, BENCHMARK & SUPERVISION             |
|  - Broker MQTT local (Eclipse Mosquitto)                               |
|  - Fog Coordinator : priorités, politiques et allocation d'eau         |
|  - Décisions Edge autonomes et mise en tampon SQLite hors ligne       |
|  - Tableau de bord Node-RED et benchmarks multi-scénarios              |
+-----------------------------------+------------------------------------+
                                    |
                                    v
+------------------------------------------------------------------------+
|                      5. CLOUD (SERVICE OPTIONNEL)                      |
|  - API HTTP et stockage historique SQLite                              |
|  - Synchronisation des résumés Fog après reconnexion                   |
|  - La coordination Fog ne dépend pas de la disponibilité du Cloud      |
+------------------------------------------------------------------------+
```

### Améliorations Edge/Fog et données sol

- `data/souss_parcels_enriched_era5land.csv` contient 10 956 lignes quotidiennes pour trois parcelles logicielles (2015–2024). Les couches d'humidité proviennent d'ERA5-Land via Open-Meteo; les propriétés SoilGrids/OpenLandMap sont statiques par point de référence et ne sont pas des mesures quotidiennes.
- Les trois coordonnées ne sont pas des relevés GPS vérifiés et les superficies réelles n'ont pas été fournies. La simulation suppose donc **1 ha par parcelle**; confirmer coordonnées, limites et hectares avant toute interprétation agronomique.
- Le Fog convertit les demandes en volumes (`1 mm × 1 ha = 10 m³`) et compare FIFO, proportionnel, priorité stricte et priorité pondérée. Les décisions incluent accusés de réception; en panne Fog, l'Edge applique son secours local et synchronise un rapport d'exécution qui ne peut pas être réalloué.
- Le modèle enrichi prédit le déficit hydrique continu à J+1. Sur le test temporel 2023–2024, M3b (arbre résiduel) atteint MAE `0,367 mm`, RMSE `0,966 mm`, contre `0,369 mm` et `1,202 mm` pour la persistance. La cible binaire est non évaluable (2 190 positifs sur 2 190); le test spatial en laissant une parcelle de côté montre une généralisation insuffisante. Ne pas présenter ces résultats comme une validation terrain.
- Les résultats reproductibles sont conservés dans `ai_model/evaluation_enriched_soil_v2.json`, `firmware_stm32/Drivers_Custom/Inc/tinyml_model_souss_enriched_v2.h` et `fog_server/simulation_results_v3.json` (avec les CSV de synthèse v3). Les fichiers d'expérience antérieurs ne sont pas remplacés.
- Reproduire : `python .\ai_model\train_enriched_soil_model.py` puis `python .\fog_server\simulate_edge_fog_cloud.py`. L'évaluation complète, les formules de métriques, les comparaisons de scénarios et les limites sont détaillées dans [`docs/evaluation_et_plan_ameliorations.md`](docs/evaluation_et_plan_ameliorations.md).

### État des résultats

- Le CSV contient 3653 dates (2015-01-01 à 2024-12-31), `data_source=open_meteo_archive_api`, `data_model=era5`. Voir `data/dataset_metadata.json` pour la provenance et le hash SHA-256.
- Le modèle est une distillation de la règle utilisée pour créer `water_required`; ET₀ et pluie efficace sont donc des entrées qui révèlent la cible. Le rapport donne aussi une ablation sans elles, la validation chronologique, les métriques de classe et un coût d'erreur relatif illustratif.
- `ai_model/evaluation_souss.json` a été réentraîné sur le CSV actuel (3 653 jours, SHA-256 vérifié). Le test chronologique 2023–2024 donne à l'arbre accuracy 0.993, balanced accuracy 0.996, macro-F1 0.965; ce sont des scores de fidélité aux labels de règle, pas des performances agronomiques terrain.
- La quantification int8 donne 3 648/3 653 décisions identiques au modèle flottant sur le CSV (99.863 %). Le test hôte C/Python donne 0 différence sur 522 vecteurs (3 132 caractéristiques). Ce test vérifie l'équivalence du code exporté, pas la validité agronomique.
- La validation sur NUCLEO-F401RE à 84 MHz a donné 0 erreur de quantification et de prédiction, 55/65 cycles d'inférence moyens/max et 676/730 cycles pour le pipeline. Tailles du programme de banc complet : Debug 25 020 octets Flash et 1 680 octets RAM statique; Release 21 416 octets Flash et 1 680 octets RAM statique. Ces sommes incluent le banc et ses vecteurs, pas seulement TinyML.
- Le benchmark compare horaire fixe, seuil d'humidité, règle directe, stratégie Edge ET₀ et arbre TinyML dans trois scénarios synthétiques, sur plusieurs graines. Eau, stress et arrosages sont des sorties simulées; les montants MAD reposent sur un prix hypothétique.
- Le broker de démonstration autorise les connexions anonymes. Garder cette configuration sur un réseau isolé de TP, ou ajouter authentification et ACL avant tout déploiement partagé.
- `fog_server/fog_coordinator.py` implémente la coordination des demandes et quatre politiques d'allocation (FIFO, proportionnelle, priorité stricte et priorité pondérée). Les décisions et rapports Edge sont mis en tampon localement pour synchronisation ultérieure vers le service Cloud optionnel de `cloud_server/`.
- Lors d'une panne Fog, un Edge exécute sa stratégie autonome et synchronise ensuite un rapport d'exécution non ré-allouable. Les tests unitaires associés se lancent avec `python .\fog_server\test_edge_fallback_sync.py`; ils ne remplacent pas un test MQTT de bout en bout ni une validation sur matériel.
- Pour une évaluation détaillée et un plan d'amélioration aligné sur le cours, voir [`docs/evaluation_et_plan_ameliorations.md`](docs/evaluation_et_plan_ameliorations.md).
- Réacquisition ERA5 : `python data/download_copernicus_souss.py`. Après installation des dépendances de `ai_model/requirements.txt`, entraîner avec `python ai_model/train_souss_model.py`, puis générer l'int8 et ses vecteurs de parité avec `python ai_model/quantize_tree_int8.py`. Expériences : `python fog_server/benchmark_multi_scenarios.py` et `python fog_server/edge_fog_experiment.py`.

---

## 👥 Répartition des Rôles (Groupe de 3 Personnes)

- **👤 Membre 1 (Toi - Ingénieur Embarqué & Edge AI)** :
  - Firmware sous **STM32CubeIDE** (cible STM32F401RE / Cortex-M4).
  - Intégration du modèle IA en C pur (`tinyml_model_souss.h`).
  - Simulation des épisodes météo du Souss (`souss_test_vectors.h` : canicule, Chergui, hiver).
  - Démonstration du watchdog et mesure de latence avec `DWT->CYCCNT` à valider sur la carte.
- **👤 Membre 2 (Data Scientist & Ingénieur Machine Learning)** :
  - Acquisition et traçabilité des données météo ; distinction entre archive et données de démonstration (`data/download_copernicus_souss.py`).
  - Entraînement multi-modèles et évaluation statistique (`ai_model/train_souss_model.py`).
  - Matrice de confusion, F1-score et export du modèle vers le code C.
- **👤 Membre 3 (Fog Computing, Simulation Système & Dashboard)** :
  - Simulateur climatique réaliste du Souss (`fog_server/simulateur_souss.py`) et pont série-MQTT (`fog_server/bridge_serial_mqtt.py`).
  - Déploiement du broker Mosquitto MQTT (`fog_server/mosquitto.conf`) et du tableau de bord Node-RED (`fog_server/flow_souss_export.json`).
  - Benchmark comparatif simulé (`fog_server/benchmark_eau.py`) : seuil fixe vs stratégie planifiée ; rapporter les hypothèses et les deux résultats avec/sans pertes.

---

## 🗓️ Calendrier de Réalisation (Sprint de 3 Semaines)

### Semaine 1 : Cadrage, Données météo & Firmware de Base
- Récupération et traçabilité du dataset ; distinguer les données d'archive du jeu synthétique de démonstration.
- Initialisation du projet C sous STM32CubeIDE pour Cortex-M4 et activation du port virtuel ST-Link.
- Mise en place du simulateur météo et installation du broker Mosquitto MQTT.
- Validation des premiers scénarios de test statiques.

### Semaine 2 : Modélisation IA & Intégration Embarquée
- Entraînement comparatif des algorithmes (Decision Tree vs Random Forest vs MLP).
- Évaluation chronologique : matrice de confusion, F1 par classe, rappel de la classe « pas d'arrosage » et comparaison à une baseline majoritaire.
- Quantification `int8` et génération du header C `tinyml_model_souss.h`.
- Intégration du modèle STM32 testée sur banc; l'essai physique du watchdog, des capteurs et du relais reste à documenter.
- Connexion du flux MQTT et conception du tableau de bord sous Node-RED.

### Semaine 3 : Benchmarking Écologique, Métriques Matérielles & Soutenance
- Relevé des métriques Cortex-M4 depuis le build : cycles d'inférence répétés, taille Flash du linker, RAM statique et dynamique.
- Benchmark saisonnier simulé : publier les hypothèses, les résultats avec/sans pertes et le niveau de stress hydrique.
- Finalisation du firmware, répétition de la démonstration en direct.
- Finalisation du support de présentation (12 diapositives réparties) et rapport de projet.

---

## 📁 Structure du Répertoire

```text
projet-edge-ai/
├── docs/                 # Documentation technique, plan 3 semaines, guide d'impression PDF
│   ├── Repartition_Taches_Projet_Edge_AI.html   # Fiche de répartition imprimable (Ctrl + P)
│   ├── zone_etude_souss_copernicus.md           # Analyse géographique et agronomique du Souss
│   ├── taches_pratiques_equipe.md               # Guide technique des tâches pour les 3 membres
│   └── guide_membre_1_edge_stm32.md             # Guide dédié pour le Membre 1 (STM32)
├── data/                 # CSV ERA5 via Open-Meteo et métadonnées de provenance
│   └── download_copernicus_souss.py             # Script de récupération automatique des données
├── ai_model/             # Scripts d'entraînement Machine Learning & export TinyML
│   ├── train_souss_model.py                     # Pipeline d'entraînement sur le climat du Souss
│   └── requirements.txt                         # Dépendances Python (pandas, scikit-learn, etc.)
├── firmware_stm32/       # Code source C pour STM32CubeIDE (Nucleo-F401RE)
│   ├── Drivers_Custom/Inc/
│   │   ├── tinyml_model_souss.h                 # Modèle d'inférence TinyML en C pur
│   │   └── souss_test_vectors.h                 # Vecteurs de démonstration (canicule, Chergui, hiver)
│   └── test_simulation_souss_main.c             # Programme complet de benchmark avec DWT
├── fog_server/           # Architecture Fog Computing, MQTT, Node-RED & Benchmark
│   ├── simulateur_souss.py                      # Simulateur météo réaliste du Souss (canicule, Chergui, hiver)
│   ├── bridge_serial_mqtt.py                    # Pont série UART STM32 <-> broker MQTT Mosquitto
│   ├── benchmark_eau.py                         # Benchmark comparatif de consommation d'eau
│   ├── flow_souss_export.json                   # Dashboard temps réel Node-RED 2.0
│   └── mosquitto.conf                           # Configuration du broker local Mosquitto MQTT
└── README.md             # Présentation générale du projet
```
