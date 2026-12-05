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

## 5. Quantification et validation STM32

Le script de quantification compare float et int8 sur les 3 653 lignes actuelles : 3 648 décisions identiques (99.863 %). Le test hôte C/Python couvre 522 vecteurs, soit 3 132 valeurs de caractéristiques : **0 différence de quantification et 0 différence de prédiction**. La parité vérifie la reproduction du modèle exporté; elle n'est pas un test indépendant de qualité du modèle.

Sur la carte **NUCLEO-F401RE à 84 MHz**, la capture CubeIDE montre `test_done=1`, `quantization_errors=0`, `prediction_errors=0`, inférence 55 cycles moyens / 65 maximum et pipeline complet 676 / 730 cycles. Cela correspond respectivement à environ 0.655/0.774 µs et 8.05/8.69 µs; la mesure a été faite en configuration Debug.

Les tailles `arm-none-eabi-size` consignées concernent le programme de banc CubeIDE et ses vecteurs, pas le seul modèle : Debug `text=25008`, `data=12`, `bss=1668` (25 020 octets Flash estimés `text+data`, 1 680 octets RAM statique `data+bss`); Release `text=21404`, `data=12`, `bss=1668` (21 416 octets Flash, 1 680 octets RAM statique). La pile, la RAM dynamique éventuelle, l'alignement linker et la séparation exacte du coût du modèle ne sont pas mesurés par ces sommes.

La quantification estime 75 octets pour les tableaux de nœuds int8 contre 120 octets pour les seuils flottants, hors code machine, runtime, alignement et pile. C'est une estimation compacte, pas une mesure de la Flash du modèle. Les valeurs ont été ajoutées à `ai_model/quantization_souss.json` avec leurs limites.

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
