# Zone d'étude du Souss-Massa et provenance du jeu météo (Maroc)

## 1. Contexte Géographique & Agronomique de la Zone d'Étude

La **région du Souss-Massa** (plaine du Souss, reliant Agadir, Taroudant et Oulad Teima) est le cas d'application idéal pour un projet d'Edge AI :
- **Rôle agricole stratégique** : C'est le premier bassin de production maraîchère (tomates, agrumes) et d'exportation agricole du Maroc.
- **Problématique hydrique critique** : Climat aride à semi-aride (précipitations faibles < 200 mm/an, fortes températures estivales > 40°C, déficit hydrique structurel).
- **Enjeu pour l'IA** : La rareté de l'eau motive une aide à la décision locale. Le prototype n'a pas mesuré une réduction réelle de consommation; les économies éventuelles nécessitent une campagne sur parcelle.

### Coordonnées Géographiques Retenues :
- **Point central (Plaine agricole du Souss / Taroudant - Oulad Teima)** :
  - **Latitude** : `30.42° N`
  - **Longitude** : `-8.87° W`
  - **Altitude moyenne** : ~250 m
- **Bounding Box Souss-Massa** :
  - Nord : `31.0° N`, Sud : `29.5° N`
  - Ouest : `-9.9° W`, Est : `-8.0° W`

---

## 2. Données climatiques utilisées par le prototype

Le CSV du projet vient de l'**Open-Meteo Historical Weather API** (Archive API), paramètre `models=era5`, soit ERA5 via Open-Meteo. Ce n'est ni une acquisition directe du CDS ni ERA5-Land. Le jeu contient 3 653 jours du 2015-01-01 au 2024-12-31 au point 30.42°N, -8.87°; voir `data/dataset_metadata.json` pour l'horodatage de téléchargement, les unités et le hash. L'ET₀ est la variable fournie par l'API; le projet ne la recalcule pas depuis les mesures météo brutes.

L'évapotranspiration de référence ($ET_0$) représente la quantité d'eau évaporée par le sol et transpirée par un couvert végétal de référence (gazon bien arrosé).

Les variables météo quotidiennes disponibles sont :
1. **$T_{mean}$, $T_{max}$, $T_{min}$ (°C)** : Température de l'air à 2 mètres.
2. **$RH$ (%)** : Humidité relative moyenne de l'air.
3. **Vent maximal à 10 m (m/s)**.
4. **$R_s$ ($MJ/m^2$ ou $W/m^2$)** : Rayonnement solaire global incident (Shortwave Radiation).
5. **$P$ (mm)** : Précipitations journalières cumulées.
6. **$ET_0$ (mm/jour)** : Évapotranspiration de référence fournie par le champ quotidien de l'API.

La formule FAO-56 Penman–Monteith est une référence théorique; elle n'est pas recalculée dans ce pipeline.

---

## 3. Logique de Décision : Calcul du Besoin en Irrigation ($I_{net}$)

Pour une culture type du Souss (ex: Agrumes ou Tomates sous serre/plein champ) :
- **Coefficient cultural ($K_c$)** : ~ 0.70 à 1.05 selon le stade végétatif.
- **Évapotranspiration de la culture** : $ET_c = K_c \times ET_0$ (mm/jour).
- **Précipitations efficaces ($P_{eff}$)** : Pluie réellement absorbée par le sol.
- **Besoin net d'irrigation journalier** : 
  $$I_{net} = \max(0, ET_c - P_{eff})$$

### Variable Cible (Label pour l'IA) :
- **Mode Classification (Recommandé pour STM32)** :
  - `0` : `max(0, 0.85 × ET₀ − pluie efficace) < 2 mm/jour`.
  - `1` : `max(0, 0.85 × ET₀ − pluie efficace) ≥ 2 mm/jour`.

Ces classes sont créées par règle et ne sont pas des observations mesurées de l'humidité du sol ou de la culture. Le modèle est présenté comme une distillation TinyML de la règle.
- **Mode Régression (Optionnel)** :
  - Prédiction de la dose exacte d'eau ($mm/jour$ ou durée d'activation de la vanne en minutes).

---

## 4. Adaptation Immédiate des Rôles (Sprint 3 Semaines)

| Rôle | Tâches adaptées au Souss et à la réanalyse météo |
| :--- | :--- |
| **👤 Membre 2 (Data / IA)** | • Documente ERA5 via Open-Meteo (2015–2024) et les variables.<br>• Entraîne et évalue l'arbre sur split chronologique et leave-one-year-out.<br>• Compare règle directe, baseline, ablation et modèles Python; exporte C/int8. |
| **👤 Membre 1 (STM32)** | • Intègre le modèle int8 et vérifie la parité C/Python.<br>• Mesure sur NUCLEO-F401RE : 55 cycles moyens d'inférence en Debug à 84 MHz.<br>• Teste séparément capteurs, relais, pompe et watchdog avant toute revendication de sécurité. |
| **👤 Membre 3 (Fog / Benchmark)** | • Compare cinq stratégies sous trois scénarios synthétiques et dix graines.<br>• Documente eau, stress et impulsions avec leurs hypothèses.<br>• Présente taille de message, reprise après coupure et latence comme simulation logicielle, pas comme économie ou réseau terrain mesurés. |
