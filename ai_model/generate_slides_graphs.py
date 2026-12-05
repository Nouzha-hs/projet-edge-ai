"""
==============================================================
  GÉNÉRATION DES GRAPHIQUES POUR SLIDES DE SOUTENANCE
  Projet : Irrigation Edge AI - Région du Souss (Maroc)
  Membre 2 (Data Science & ML) + Membre 1 (STM32 métriques)
==============================================================
Génère 4 graphiques PNG prêts pour les slides :
  1. Comparaison précisions modèles ML (bar chart)
  2. Matrice de confusion (Decision Tree)
  3. Benchmark consommation eau (Seuil Fixe vs Edge AI)
  4. Métriques embarquées STM32 (Flash, RAM, Latence)
"""

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import os
import sys
import json

# Répertoire de sortie
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "docs", "schemas")
os.makedirs(OUTPUT_DIR, exist_ok=True)
METRICS_PATH = os.path.join(os.path.dirname(__file__), "evaluation_souss.json")
if not os.path.isfile(METRICS_PATH):
    raise FileNotFoundError("Lancez d'abord train_souss_model.py pour produire evaluation_souss.json")
with open(METRICS_PATH, encoding="utf-8") as metrics_file:
    metrics = json.load(metrics_file)
tree_metrics = metrics["decision_tree"]
baseline_metrics = metrics["baseline_majoritaire"]

plt.style.use('dark_background')
COULEUR_EDGE = '#00D4FF'
COULEUR_SEUIL = '#FF6B35'
COULEUR_OK = '#00FF88'
COULEUR_WARN = '#FF4444'

print("=" * 60)
print("  GÉNÉRATION DES GRAPHIQUES POUR SOUTENANCE")
print("  Projet Edge AI - Souss, Maroc")
print("=" * 60)

# ============================================================
# GRAPHIQUE 1 : Comparaison des modèles ML (Slide Membre 2)
# ============================================================
print("\n[1/4] Génération graphique comparaison modèles ML...")

fig, ax = plt.subplots(figsize=(10, 6))
fig.patch.set_facecolor('#1a1a2e')
ax.set_facecolor('#16213e')

modeles = ['Baseline\nmajoritaire', 'Arbre de\nDécision\n(TinyML)']
precisions = [100 * baseline_metrics['balanced_accuracy'], 100 * tree_metrics['balanced_accuracy']]
couleurs = [COULEUR_SEUIL, COULEUR_EDGE]

barres = ax.bar(modeles, precisions, color=couleurs, edgecolor='white', linewidth=0.5,
                width=0.5, zorder=3)

# Annotations
for barre, prec in zip(barres, precisions):
    ax.text(barre.get_x() + barre.get_width()/2, barre.get_height() + 0.1,
            f'{prec:.2f}%', ha='center', va='bottom', color='white',
            fontsize=14, fontweight='bold')

ax.set_ylim(0, 100)
ax.set_ylabel('Balanced accuracy (%)', color='white', fontsize=13)
ax.set_title(f"Évaluation chronologique — {metrics['test_rows']} dates récentes\nBalanced accuracy (jeu source : {', '.join(metrics['data_source'])})",
             color='white', fontsize=14, fontweight='bold', pad=15)
ax.tick_params(colors='white', labelsize=12)
ax.grid(axis='y', alpha=0.3, zorder=1)
ax.spines['bottom'].set_color('gray')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.spines['left'].set_color('gray')

ax.text(0.5, -0.20, 'Comparaison limitée aux métriques réellement calculées',
        transform=ax.transAxes, color='#cccccc', ha='center', fontsize=9)

fichier1 = os.path.join(OUTPUT_DIR, "slide_comparaison_modeles.png")
plt.tight_layout()
plt.savefig(fichier1, dpi=150, bbox_inches='tight', facecolor='#1a1a2e')
plt.close()
print(f"   [OK] Sauvegardé : {fichier1}")

# ============================================================
# GRAPHIQUE 2 : Matrice de confusion DT (Slide Membre 2)
# ============================================================
print("\n[2/4] Génération matrice de confusion...")

fig, ax = plt.subplots(figsize=(8, 6))
fig.patch.set_facecolor('#1a1a2e')
ax.set_facecolor('#16213e')

# Matrice calculée par train_souss_model.py (lignes = réalité, colonnes = prédiction)
cm = np.array(tree_metrics['confusion_matrix_labels_0_1'])
cm_norm = cm.astype('float') / cm.sum(axis=1)[:, np.newaxis]

# Couleurs personnalisées
colors = [[COULEUR_OK if i == j else COULEUR_WARN for j in range(2)] for i in range(2)]
alphas = [[0.7, 0.3], [0.3, 0.7]]

for i in range(2):
    for j in range(2):
        color = COULEUR_OK if i == j else COULEUR_WARN
        alpha = 0.7 if i == j else 0.4
        ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1,
                                    facecolor=color, alpha=alpha, zorder=1))
        ax.text(j, i, f'{cm[i, j]}\n({cm_norm[i, j]*100:.1f}%)',
                ha='center', va='center', fontsize=16, fontweight='bold',
                color='white', zorder=2)

classes = ['Pas d\'arrosage\n(0)', 'Arrosage requis\n(1)']
ax.set_xticks([0, 1])
ax.set_yticks([0, 1])
ax.set_xticklabels(classes, color='white', fontsize=11)
ax.set_yticklabels(classes, color='white', fontsize=11)
ax.set_xlabel('Prédiction', color='white', fontsize=13, labelpad=10)
ax.set_ylabel('Réalité', color='white', fontsize=13, labelpad=10)
ax.set_title(f"Matrice de confusion — Arbre TinyML\nTest chronologique : {metrics['test_rows']} dates ({metrics['test_date_start']} à {metrics['test_date_end']})",
             color='white', fontsize=13, fontweight='bold', pad=15)
ax.set_xlim(-0.5, 1.5)
ax.set_ylim(-0.5, 1.5)
ax.tick_params(colors='white')

# Légende
patch_ok = mpatches.Patch(color=COULEUR_OK, alpha=0.7, label='Bien classifié')
patch_err = mpatches.Patch(color=COULEUR_WARN, alpha=0.4, label='Erreur')
ax.legend(handles=[patch_ok, patch_err], loc='upper right',
          facecolor='#1a1a2e', edgecolor='gray', labelcolor='white', fontsize=11)

fichier2 = os.path.join(OUTPUT_DIR, "slide_matrice_confusion_dt.png")
plt.tight_layout()
plt.savefig(fichier2, dpi=150, bbox_inches='tight', facecolor='#1a1a2e')
plt.close()
print(f"   [OK] Sauvegardé : {fichier2}")

# ============================================================
# GRAPHIQUE 3 : Benchmark eau — Simulation 365 jours (Slide Membre 3)
# ============================================================
print("\n[3/4] Génération graphique benchmark consommation eau...")

# Simulation réaliste 365 jours Souss (aride, fort ET₀)
np.random.seed(42)
n_jours = 365
jours = np.arange(1, n_jours + 1)

# Seuil fixe : arrose TOUS les jours sauf week-end (simulation naïve)
# Edge AI : arrose intelligemment selon ET₀ simulé
et0_simule = np.clip(np.random.normal(5.2, 1.8, n_jours), 1.0, 11.0)
pluie_simule = np.random.choice([0, 2, 5, 8], size=n_jours, p=[0.80, 0.10, 0.07, 0.03])

# Seuil fixe : arrose si pas de pluie (très naïf)
seuil_fixe_arrose = (pluie_simule == 0).astype(int)
# Edge AI : arrose si ET₀ > 2.5 ET pas de pluie suffisante
edge_ai_arrose = ((et0_simule > 2.5) & (pluie_simule < et0_simule * 0.5)).astype(int)

# Consommation cumulée (L/jour normalisé)
cout_par_jour_seuil = seuil_fixe_arrose * 15.0  # 15L/jour fixe
cout_par_jour_edge = edge_ai_arrose * np.clip(et0_simule * 1.8, 5, 20)  # proportionnel ET₀

conso_seuil_cum = np.cumsum(cout_par_jour_seuil)
conso_edge_cum = np.cumsum(cout_par_jour_edge)

fig, axes = plt.subplots(2, 1, figsize=(12, 9))
fig.patch.set_facecolor('#1a1a2e')

# Sous-graphique A : Consommation cumulée
ax1 = axes[0]
ax1.set_facecolor('#16213e')
ax1.plot(jours, conso_seuil_cum, color=COULEUR_SEUIL, linewidth=2.5,
         label='Seuil Fixe (arrosage naïf)', zorder=3)
ax1.plot(jours, conso_edge_cum, color=COULEUR_EDGE, linewidth=2.5,
         label='Règle illustrative (pas une mesure)', zorder=3)
ax1.fill_between(jours, conso_edge_cum, conso_seuil_cum, alpha=0.15, color=COULEUR_OK,
                 label=f'Économie d\'eau')
ax1.set_ylabel('Consommation cumulée (L)', color='white', fontsize=12)
ax1.set_title('Exemple synthétique sur 365 jours — paramètres simulés\nNe représente ni une mesure terrain ni une évaluation du modèle',
              color='white', fontsize=13, fontweight='bold')
ax1.legend(facecolor='#1a1a2e', edgecolor='gray', labelcolor='white', fontsize=11)
ax1.tick_params(colors='white')
ax1.grid(alpha=0.2)
ax1.spines['bottom'].set_color('gray')
ax1.spines['left'].set_color('gray')
ax1.spines['top'].set_visible(False)
ax1.spines['right'].set_visible(False)

# Annotation économie finale
economie_finale = conso_seuil_cum[-1] - conso_edge_cum[-1]
pct_economie = economie_finale / conso_seuil_cum[-1] * 100
ax1.annotate(f'Économie : {economie_finale:.0f} L\n({pct_economie:.1f}%)',
             xy=(n_jours, conso_edge_cum[-1]),
             xytext=(n_jours - 80, conso_edge_cum[-1] + conso_seuil_cum[-1]*0.1),
             color=COULEUR_OK, fontsize=12, fontweight='bold',
             arrowprops=dict(arrowstyle='->', color=COULEUR_OK, lw=1.5))

# Sous-graphique B : Comparaison mensuelle
ax2 = axes[1]
ax2.set_facecolor('#16213e')
mois_labels = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Jun',
               'Jul', 'Aoû', 'Sep', 'Oct', 'Nov', 'Déc']
conso_seuil_mois = []
conso_edge_mois = []
for m in range(12):
    debut = m * 30
    fin = min(debut + 30, n_jours)
    conso_seuil_mois.append(cout_par_jour_seuil[debut:fin].sum())
    conso_edge_mois.append(cout_par_jour_edge[debut:fin].sum())

x = np.arange(12)
width = 0.35
b1 = ax2.bar(x - width/2, conso_seuil_mois, width, color=COULEUR_SEUIL, alpha=0.85,
             label='Seuil Fixe', edgecolor='white', linewidth=0.4)
b2 = ax2.bar(x + width/2, conso_edge_mois, width, color=COULEUR_EDGE, alpha=0.85,
             label='Edge AI', edgecolor='white', linewidth=0.4)
ax2.set_xticks(x)
ax2.set_xticklabels(mois_labels, color='white', fontsize=11)
ax2.set_ylabel('Consommation mensuelle (L)', color='white', fontsize=12)
ax2.set_xlabel('Mois', color='white', fontsize=12)
ax2.legend(facecolor='#1a1a2e', edgecolor='gray', labelcolor='white', fontsize=11)
ax2.tick_params(colors='white')
ax2.grid(axis='y', alpha=0.2)
ax2.spines['bottom'].set_color('gray')
ax2.spines['left'].set_color('gray')
ax2.spines['top'].set_visible(False)
ax2.spines['right'].set_visible(False)

plt.tight_layout(pad=2.0)
fichier3 = os.path.join(OUTPUT_DIR, "slide_benchmark_eau_365jours.png")
plt.savefig(fichier3, dpi=150, bbox_inches='tight', facecolor='#1a1a2e')
plt.close()
print(f"   [OK] Sauvegardé : {fichier3}")
print(f"   [INFO] Résultat illustratif uniquement : {economie_finale:.0f} L ({pct_economie:.1f}%) sur 365 jours")

# ============================================================
# GRAPHIQUE 4 : Métriques embarquées STM32 (Slide Membre 1)
# ============================================================
print("\n[4/4] Génération du panneau de mesures embarquées...")

fig, ax = plt.subplots(figsize=(10, 5))
fig.patch.set_facecolor('#1a1a2e')
ax.set_facecolor('#16213e')
ax.axis('off')
ax.set_title('Mesures STM32 à relever sur la carte', color='white', fontsize=16,
             fontweight='bold', pad=18)
mesures = [
    ('Flash', 'À mesurer avec la taille du binaire compilé (.map)'),
    ('RAM / pile', 'À mesurer dans le linker map et pendant l’exécution'),
    ('Temps d’inférence', 'À mesurer avec DWT ou un timer sur la cible'),
    ('Énergie', 'À mesurer sur carte, avec protocole et charge décrits'),
]
for idx, (label, description) in enumerate(mesures):
    y = 0.80 - idx * 0.19
    ax.text(0.08, y, label, transform=ax.transAxes, color=COULEUR_EDGE,
            fontsize=13, fontweight='bold', va='center')
    ax.text(0.35, y, description, transform=ax.transAxes, color='white',
            fontsize=12, va='center')
ax.text(0.5, 0.05, 'Aucune valeur matérielle n’est publiée tant qu’elle n’a pas été mesurée.',
        transform=ax.transAxes, color='#cccccc', fontsize=10, ha='center')

plt.tight_layout(pad=2.0)
fichier4 = os.path.join(OUTPUT_DIR, "slide_metriques_stm32.png")
plt.savefig(fichier4, dpi=150, bbox_inches='tight', facecolor='#1a1a2e')
plt.close()
print(f"   [OK] Sauvegardé : {fichier4}")

# ============================================================
# RÉSUMÉ FINAL
# ============================================================
print("\n" + "=" * 60)
print("  GRAPHIQUES GÉNÉRÉS AVEC SUCCÈS :")
print("=" * 60)
print(f"  Slide Membre 2 — Comparaison modèles :")
print(f"    → {fichier1}")
print(f"  Slide Membre 2 — Matrice de confusion :")
print(f"    → {fichier2}")
print(f"  Slide Membre 3 — Benchmark eau 365j :")
print(f"    → {fichier3}")
print(f"  Slide Membre 1 — Métriques STM32 :")
print(f"    → {fichier4}")
print("=" * 60)
print(f"\n  RÉSULTAT SYNTHÉTIQUE (illustratif, pas une mesure terrain) :")
print(f"    Économie calculée : {economie_finale:.0f} L ({pct_economie:.1f}%) sur 365 jours")
print(f"\n  ÉVALUATION LOGICIELLE (jeu de test chronologique) :")
print(f"    Balanced accuracy : {tree_metrics['balanced_accuracy']:.3f}")
print(f"    Macro F1          : {tree_metrics['macro_f1']:.3f}")
print("=" * 60)
print("\n[DONE] Tous les graphiques sont prêts pour la soutenance !")
