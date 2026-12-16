# État de validation et limites du projet Edge/Fog

## Résumé

Le dépôt contient maintenant une démonstration pédagogique reproductible de bout en bout sur les volets données, TinyML, Edge/Fog simulé et test STM32. Il ne s'agit pas encore d'un système agricole validé sur une exploitation. Les expériences synthétiques et les coûts hypothétiques sont indiqués comme tels.

## 1. Données et provenance

- Fournisseur : **Open-Meteo Historical Weather API**, endpoint Archive API; requête `models=era5`.
- Jeu : réanalyse **ERA5 via Open-Meteo**, pas une commande CDS/Copernicus directe et pas ERA5-Land.
- Acquisition enregistrée le `2026-12-05` (UTC); point `30.42°N, -8.87°`, période `2015-01-01` à `2024-12-31`, fuseau `Africa/Casablanca`.
- Variables quotidiennes demandées : températures moyenne/max/min, humidité relative moyenne, précipitations, ET₀ fournie par l'API, vent maximal à 10 m et rayonnement solaire. Le CSV ajoute les variables dérivées ETc, pluie efficace, besoin net et étiquette.
- Le CSV contient 3 653 jours; source, date, variables, coordonnées et SHA-256 sont consignés dans `data/dataset_metadata.json`. Le nom historique `copernicus_souss_climate_data.csv` ne signifie pas que le fichier a été téléchargé depuis le CDS.
- Le repli synthétique est optionnel (`--allow-synthetic-fallback`) et la provenance synthétique est inscrite dans le CSV et les métadonnées. Par défaut, une panne réseau arrête l'acquisition au lieu de remplacer les données.

## 2. Cible et évaluation du modèle

`water_required` est calculé ainsi : `max(0, 0.85 × ET₀ − pluie efficace) ≥ 2 mm/jour`. Le TinyML est présenté comme une **distillation de cette règle dans un modèle embarqué**. Les scores mesurent la fidélité à la règle, pas la qualité agronomique sur le terrain.

Le rapport `ai_model/evaluation_souss.json` utilise un split chronologique 80/20 (entraînement jusqu'au 31-12-2022; test 2023–2024, 731 jours) et une validation leave-one-year-out. Sur le test chronologique, les classes sont `[35, 696]` : l'arbre obtient accuracy `0.993`, balanced accuracy `0.996`, macro-F1 `0.965`, matrice `[[35,0],[5,691]]`. La baseline majoritaire a accuracy `0.952` mais balanced accuracy `0.500`, montrant pourquoi l'accuracy seule est trompeuse. La règle directe obtient 100 % par construction de la cible.

ET₀ et pluie efficace interviennent à la fois dans les entrées du modèle et dans la cible : cette variante présente une fuite de cible connue. L'ablation qui retire ces deux variables donne accuracy `0.934`, balanced accuracy `0.871`, macro-F1 `0.752` (matrice `[[28,7],[41,655]]`). Le coût pondéré observé de l'arbre avec hypothèse `FN=10` et `FP=1` est `50` points (5 faux négatifs, 0 faux positif); ces points sont pédagogiques et ne sont ni des dirhams ni des coûts agronomiques mesurés.

La validation par année et les comparatifs forêt aléatoire/MLP sont également générés. Ils restent des comparaisons de classification de la même étiquette synthétisée par règle; ils ne démontrent pas la supériorité agronomique d'un modèle.

## 3. Évaluation hydrique et benchmark

`fog_server/benchmark_multi_scenarios.py` compare un calendrier fixe, un seuil d'humidité, une règle agronomique directe, une stratégie Edge basée sur ET₀ et l'arbre TinyML exporté. Les scénarios sécheresse, Chergui et pluie sont simulés sur 90 jours et 10 graines; les CSV enregistrent moyenne et écart-type de l'eau (m³/ha), jours de stress, nombre d'arrosages et humidité finale. La valeur monétaire est une hypothèse configurable de `1 MAD/m³` par défaut, et peut être négative si la stratégie consomme plus que l'horaire fixe.

Extrait observé pour TinyML vs règle directe, en moyenne sur 10 graines :

| Scénario | TinyML eau (m³/ha) | Règle eau (m³/ha) | Stress TinyML / règle (jours) |
|---|---:|---:|---:|
| Sécheresse | 5 040 ± 0 | 5 040 ± 0 | 0 / 0 |
| Chergui | 8 206 ± 19 | 8 206 ± 19 | 0.5 ± 0.5 / 0 |
| Pluie | 50 ± 100.3 | 50 ± 100.3 | 1.8 ± 3.3 / 1.8 ± 3.3 |

Le classifieur demande ou non un arrosage; un contrôleur commun applique ensuite des impulsions de 30 minutes entre 04:00 et 08:00 jusqu'à 40 % d'humidité simulée, avec demande de sécurité sous 20 %. Cela évite la dose unique insuffisante et met la règle directe et TinyML sur le même actionneur simulé. Les résultats dépendent toujours des hypothèses de sol/pompe et ne sont pas des mesures de parcelle. L'horaire fixe sous-arrose en sécheresse; les économies calculées contre lui ne constituent donc pas une comparaison à stress égal.

## 4. Edge/Fog et réseau

`fog_server/edge_fog_experiment.py` simule trois parcelles (Chtouka, Taroudant, Agadir), une synchronisation Fog, une coupure Internet durant laquelle l'Edge réutilise son cache, puis une resynchronisation. L'exemple compare 303 octets de CSV météo à 155 octets de corps JSON MQTT, soit 48.8 % de réduction pour cet exemple, sans en-têtes MQTT/TCP/IP. Les délais configurés sont 5/50/200 ms; le temps observé sur le PC ne mesure ni une STM32 ni une connexion réelle. Le cache et la coupure sont simulés en mémoire.

Le chemin MQTT des nœuds Edge met séparément en file les rapports d'exécution produits pendant une panne Fog. À la reconnexion, ces rapports sont archivés par le Fog et synchronisés vers le Cloud; ils ne sont pas publiés comme de nouvelles demandes d'irrigation, ce qui évite d'allouer une seconde fois une quantité déjà appliquée localement. Vérification ciblée : `python .\fog_server\test_edge_fallback_sync.py`. Ce test unitaire ne remplace pas l'essai d'intégration avec Mosquitto ni une validation sur STM32.

## 5. Quantification et validation STM32

Le script de quantification compare float et int8 sur les 3 653 lignes actuelles : 3 648 décisions identiques (99.863 %). Le test hôte C/Python couvre 522 vecteurs, soit 3 132 valeurs de caractéristiques : **0 différence de quantification et 0 différence de prédiction**. La parité vérifie la reproduction du modèle exporté; elle n'est pas un test indépendant de qualité du modèle.

Sur la carte **NUCLEO-F401RE à 84 MHz**, la capture CubeIDE montre `test_done=1`, `quantization_errors=0`, `prediction_errors=0`, inférence 55 cycles moyens / 65 maximum et pipeline complet 676 / 730 cycles. Cela correspond respectivement à environ 0.655/0.774 µs et 8.05/8.69 µs; la mesure a été faite en configuration Debug.

Les tailles `arm-none-eabi-size` consignées concernent le programme de banc CubeIDE et ses vecteurs, pas le seul modèle : Debug `text=25008`, `data=12`, `bss=1668` (25 020 octets Flash estimés `text+data`, 1 680 octets RAM statique `data+bss`); Release `text=21404`, `data=12`, `bss=1668` (21 416 octets Flash, 1 680 octets RAM statique). La pile, la RAM dynamique éventuelle, l'alignement linker et la séparation exacte du coût du modèle ne sont pas mesurés par ces sommes.

La quantification estime 75 octets pour les tableaux de nœuds int8 contre 120 octets pour les seuils flottants, hors code machine, runtime, alignement et pile. C'est une estimation compacte, pas une mesure de la Flash du modèle. Les valeurs ont été ajoutées à `ai_model/quantization_souss.json` avec leurs limites.

## 6. Améliorations multi-parcelles, modèle sol et résilience

### Données enrichies et cible de prédiction

Le jeu `data/souss_parcels_enriched_era5land.csv` rassemble 10 956 lignes quotidiennes (2015–2024) pour Chtouka, Taroudant et Agadir. Les variables de météo et d'humidité des couches 0–7, 7–28 et 28–100 cm proviennent d'ERA5-Land via l'API historique Open-Meteo. Les propriétés physiques/hydriques issues de SoilGrids et OpenLandMap sont des caractéristiques statiques par localisation; elles sont répétées dans les lignes journalières et ne sont pas présentées comme des mesures quotidiennes indépendantes.

La cible principale est le déficit hydrique de la zone racinaire à J+1. Le split respecte le temps : entraînement 2015–2022, réglage du petit arbre résiduel sur 2022, test final 2023–2024. La prévision de persistance (déficit de J) sert de baseline. Résultats M3b sur le test temporel :

| Modèle | MAE (mm) | RMSE (mm) | R² |
|---|---:|---:|---:|
| Persistance | 0,3692 | 1,2020 | 0,9842 |
| Arbre résiduel M3b (persist. + correction) | 0,3672 | 0,9658 | 0,9898 |
| MLP M3b (comparatif, non exporté) | 0,4001 | 0,8092 | 0,9929 |

L'arbre exporté réduit légèrement le MAE et améliore le RMSE par rapport à la persistance; ce gain est limité et n'établit pas une performance terrain. Le classifieur binaire d'irrigation n'est pas évalué : les 2 190 lignes du test sont positives (contre 8 676 positives et 90 négatives à l'entraînement), donc les métriques seraient trompeuses. Le code embarqué expose une décision par seuil RAW sur le déficit prédit, pas un classifieur appris à partir de cette cible dégénérée.

Un contrôle spatial futur distinct entraîne sur deux parcelles et teste 2023–2024 sur la troisième. Les R² M3b sont négatifs pour Agadir (`-2,29`), Chtouka (`-0,33`) et Taroudant (`-47,86`); les erreurs restent importantes. La généralisation entre parcelles est donc une limite majeure, possiblement aggravée par le faible nombre de localisations. Les points GPS actuels sont des points représentatifs non vérifiés; les superficies ne sont pas connues et la simulation utilise 1 ha par parcelle. La provenance du hash a également été corrigée de façon transparente : le digest présent précédemment dans les métadonnées ne correspondait pas au CSV local; l'ancien digest est conservé dans `previous_recorded_csv_sha256`, et le digest courant valide seulement l'intégrité à partir de cette version, pas l'historique du fichier.

Le header généré `firmware_stm32/Drivers_Custom/Inc/tinyml_model_souss_enriched_v2.h` contient un arbre résiduel de 395 nœuds, profondeur 12 et 84 octets d'entrée flottante; sa taille texte est 45 749 octets. Ce n'est pas la taille du binaire lié : aucune compilation ni mesure sur STM32 du nouveau modèle n'a été effectuée. L'ancien modèle/résultat TinyML reste disponible sans modification.

### Algorithme Fog et unités d'allocation

Chaque nœud Edge représente une parcelle logicielle indépendante; le STM32 demeure le nœud physique du prototype. Le Fog collecte les demandes, calcule les priorités, applique une politique partagée au budget volumique, publie les décisions et suit les accusés de réception. Le poids de priorité est une somme normalisée de :

- urgence hydrique (`0,40` brut),
- déficit relatif à la capacité au champ (`0,25`),
- pression de délai (`0,20`),
- besoin volumique normalisé (`0,15`),
- vieillissement anti-famine, plafonné après cinq cycles reportés (`0,10`).

La somme des coefficients bruts vaut `1,10`; le code les normalise avant calcul. Les coefficients effectifs sont donc environ `0,3636`, `0,2273`, `0,1818`, `0,1364` et `0,0909`. Le score final est dans `[0,1]`.

Conversion et allocation :

```text
budget_m3 = budget_reference_mm × 10              # budget de référence sur 1 ha
demande_i_m3 = demande_i_mm × superficie_i_ha × 10
si somme(demande_i_m3) ≤ budget_m3 : satisfaire toutes les demandes
sinon, selon la politique :
  FIFO / priorité stricte : servir dans l'ordre choisi jusqu'à épuisement du volume
  proportionnel : répartir au prorata des volumes demandés
  priorité pondérée :
    attribuer d'abord jusqu'à 25 % du besoin aux demandes très urgentes
    répartir itérativement le reste selon score_i × besoin_i_m3 résiduel
convertir le volume attribué de chaque parcelle en profondeur locale (mm)
```

Le Fog propose FIFO, proportionnel, priorité stricte et priorité pondérée. Le budget partagé est comparé en m³, pas en somme de profondeurs de parcelles. Les tests vérifient les conversions, les entrées invalides, les ACK et les doublons d'allocation. La déduplication des cycles appliqués par Edge est en mémoire et ne survit pas à un redémarrage du processus; une persistance durable reste à ajouter si le déploiement l'exige.

### Comparaison des politiques et architectures

`fog_server/simulate_edge_fog_cloud.py` crée le rapport v3 sans écraser `simulation_results_v2.json` ni les anciens CSV. Il combine un horizon de 90 jours, le scénario normal, une enveloppe d'eau à 70 % et des pertes simulées de 0 %, 5 % et 15 %. Le test porte sur six architectures : Edge seul, Cloud seul sain, Fog sans arbitrage, Fog avec coordination, perte du Cloud et perte du Fog avec Edge autonome. Le scénario Cloud seul n'impose pas de panne Cloud.

Sous budget à 70 % et sans perte réseau, les scénarios donnent :

| Architecture | Satisfaction des volumes (%) | Équité Jain | Latence configurée p50 (ms) | Traitement PC p50 (ms) | Observation |
|---|---:|---:|---:|---:|---|
| Edge seul | 21,57 | 0,9944 | 5,02 | 0,0249 | Part d'eau statique par Edge |
| Cloud seul | 22,41 | 0,9982 | 446,56 | 6,5605 | Envoi direct au Cloud sain |
| Fog sans coordination | 25,25 | 0,7189 | 36,13 | 0,1266 | Équité plus faible; trajectoire hydrique distincte |
| Fog coordonné | 22,40 | 0,9983 | 36,58 | 0,5795 | Allocation commune priorisée |
| Panne Cloud | 22,40 | 0,9983 | 36,66 | 0,6585 | 27 résumés Fog mis en file puis synchronisés |
| Panne Fog | 22,40 | 0,9972 | 36,65 | 0,7459 | 54 rapports Edge reçus et archivés après reprise |

Ces nombres proviennent de trajectoires simulées indépendantes : les demandes cumulées évoluent selon l'humidité simulée et ne sont donc pas identiques entre architectures. La satisfaction ne doit pas être interprétée seule comme un classement causal; elle est rapportée avec l'équité Jain, le déficit et les jours de stress. Dans le test de politiques à 70 %, FIFO donne Jain `0,9232` et 49 jours de stress sévère; proportionnel `0,9995` et 0; priorité stricte `0,9938` et 1; priorité pondérée `0,9983` et 0. Aucune politique ne domine tous les critères.

Définitions des métriques :

- satisfaction = volume total attribué / volume total demandé;
- équité Jain = `(somme des satisfactions par parcelle)² / (N × somme des carrés)`;
- déficit résiduel : déficit hydrique final moyen pondéré par la superficie;
- latence configurée : somme des délais de liaison explicitement simulés et du traitement; le temps de traitement PC est mesuré séparément;
- trafic : octets des corps applicatifs simulés, sans prétendre mesurer les en-têtes complets du réseau;
- résilience : demandes mises en file, décisions autonomes, rapports synchronisés, éléments restant en attente et temps de reprise.

Les délais simulés Edge/Fog/Cloud sont des paramètres, non des mesures réseau réelles. Sous perte de 5 % et 15 %, les lignes de résultats indiquent les pertes effectivement tirées et les pertes observées; elles ne constituent pas une émulation radio.

### Mise à l'échelle et test MQTT

La mesure de mise à l'échelle du Fog sur l'hôte local (100 cycles par taille) donne :

| Nœuds Edge | p50 (ms) | p99 (ms) | Débit (requêtes/s) | Pic RAM (Ko) |
|---:|---:|---:|---:|---:|
| 3 | 0,558 | 1,348 | 1 987 | 7,58 |
| 6 | 1,252 | 1,990 | 1 895 | 13,52 |
| 12 | 2,793 | 3,491 | 1 872 | 22,23 |
| 24 | 5,648 | 7,605 | 1 892 | 41,43 |
| 50 | 9,721 | 10,504 | 2 122 | 78,53 |

Ces temps et consommations RAM sont ceux du simulateur Python et de la machine locale, pas du STM32 ni d'un Fog de production. `fog_server/test_live_mqtt_coordination.py` a aussi été exécuté avec Mosquitto local : trois cycles normaux et trois cycles avec Cloud indisponible ont été enregistrés/synchronisés; pendant la panne Fog, chacun des trois Edge a pris trois décisions autonomes, puis les neuf rapports ont été vidés de leurs files après reconnexion. Ce test local ne remplace ni un essai radio ni un déploiement sécurisé.

Reproduction depuis la racine :

```powershell
python .\ai_model\train_enriched_soil_model.py --out-json .\ai_model\evaluation_enriched_soil_v2.json --export-header .\firmware_stm32\Drivers_Custom\Inc\tinyml_model_souss_enriched_v2.h
python .\fog_server\simulate_edge_fog_cloud.py
python .\fog_server\test_live_mqtt_coordination.py
```

## Ce qui reste à faire avant une revendication terrain

1. Comparer la règle et les décisions à des observations de sol, de culture et d'irrigation réelles; ajuster `Kc`, la pluie efficace et les seuils avec une personne compétente en agronomie.
2. Mesurer la mémoire de la version de production (sans vecteurs ni code de test), idéalement depuis le `.map`, et relever les cycles en Release par UART ou une mesure DWT conçue pour rester observable avec optimisations.
3. Tester physiquement le capteur, la pompe/relais, le mode sûr/watchdog et une perte réelle de réseau; le rapport actuel ne prétend pas que ces tests ont été faits.
4. Remplacer l'hypothèse tarifaire par un prix local vérifié si une valeur en MAD est présentée.

## Reproduction

Depuis la racine du dépôt :

```powershell
python .\ai_model\train_souss_model.py
python .\ai_model\quantize_tree_int8.py
python .\fog_server\benchmark_multi_scenarios.py --days 90 --seeds 10 --out .\work\benchmark_final
python .\fog_server\edge_fog_experiment.py
```

Le rapport d'entraînement et les scripts sont la source des métriques; les sorties expérimentales restent locales sous `work/` lorsque ce dossier est ignoré. Aucun résultat de cette évaluation ne doit être décrit comme une économie agricole démontrée.
