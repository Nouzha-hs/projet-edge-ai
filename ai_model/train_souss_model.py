#!/usr/bin/env python3
"""Train/evaluate the Souss irrigation tree and export matching C and JSON models."""

import json
import hashlib
import os

import numpy as np
import pandas as pd

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "copernicus_souss_climate_data.csv")
EXPORT_C_PATH = os.path.join(
    os.path.dirname(__file__), "..", "firmware_stm32", "Drivers_Custom", "Inc", "tinyml_model_souss.h"
)
METRICS_PATH = os.path.join(os.path.dirname(__file__), "evaluation_souss.json")

FEATURE_COLS = [
    "temp_mean_c",
    "humidity_mean_pct",
    "wind_speed_max_ms",
    "solar_radiation_mj",
    "et0_fao_mm",
    "p_eff_mm",
]
TARGET_COL = "water_required"
CLASSES = [0, 1]


def gini(weighted_counts):
    total = float(sum(weighted_counts))
    if total <= 0:
        return 0.0
    probabilities = [count / total for count in weighted_counts]
    return 1.0 - sum(probability * probability for probability in probabilities)


def fit_tree(X, y, max_depth=4, min_samples_leaf=8):
    """Small CART classifier with balanced class weights; keeps inference dependency-free."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=int)
    class_counts = np.bincount(y, minlength=2).astype(float)
    if np.any(class_counts == 0):
        raise ValueError("L'entraînement doit contenir les classes 0 et 1.")
    sample_weights = np.asarray([len(y) / (2.0 * class_counts[label]) for label in y])

    model = {
        "children_left": [],
        "children_right": [],
        "feature": [],
        "threshold": [],
        "value": [],
        "classes": CLASSES,
        "feature_names": FEATURE_COLS,
    }

    def build(indices, depth):
        node = len(model["feature"])
        labels = y[indices]
        weights = sample_weights[indices]
        weighted_counts = np.bincount(labels, weights=weights, minlength=2).tolist()
        model["children_left"].append(-1)
        model["children_right"].append(-1)
        model["feature"].append(-2)
        model["threshold"].append(-2.0)
        model["value"].append(weighted_counts)

        if depth >= max_depth or len(indices) < 2 * min_samples_leaf or len(set(labels.tolist())) < 2:
            return node

        parent_weight = float(weights.sum())
        parent_impurity = gini(weighted_counts)
        best_gain = 0.0
        best_split = None
        for feature_idx in range(X.shape[1]):
            feature_values = X[indices, feature_idx]
            order = np.argsort(feature_values, kind="mergesort")
            sorted_values = feature_values[order]
            sorted_labels = labels[order]
            sorted_weights = weights[order]
            left_counts = np.bincount(
                sorted_labels[: min_samples_leaf - 1],
                weights=sorted_weights[: min_samples_leaf - 1],
                minlength=2,
            ).astype(float)
            for split_at in range(min_samples_leaf, len(indices) - min_samples_leaf + 1):
                prior = split_at - 1
                left_counts[sorted_labels[prior]] += sorted_weights[prior]
                if sorted_values[prior] == sorted_values[split_at]:
                    continue
                right_counts = np.bincount(
                    sorted_labels[split_at:], weights=sorted_weights[split_at:], minlength=2
                )
                left_weight = float(left_counts.sum())
                right_weight = float(right_counts.sum())
                child_impurity = (
                    left_weight * gini(left_counts) + right_weight * gini(right_counts)
                ) / parent_weight
                gain = parent_impurity - child_impurity
                if gain > best_gain:
                    threshold = (float(sorted_values[prior]) + float(sorted_values[split_at])) / 2.0
                    best_gain = gain
                    best_split = (feature_idx, threshold)

        if best_split is None:
            return node
        feature_idx, threshold = best_split
        left_mask = X[indices, feature_idx] <= threshold
        left_indices = indices[left_mask]
        right_indices = indices[~left_mask]
        threshold = round(threshold, 4)
        model["feature"][node] = feature_idx
        model["threshold"][node] = threshold
        model["children_left"][node] = build(left_indices, depth + 1)
        model["children_right"][node] = build(right_indices, depth + 1)
        return node

    build(np.arange(len(y)), 0)
    return model


def predict_one(model, row):
    node = 0
    while model["feature"][node] >= 0:
        feature_idx = model["feature"][node]
        child_key = "children_left" if row[feature_idx] <= model["threshold"][node] else "children_right"
        node = model[child_key][node]
    return int(model["classes"][int(np.argmax(model["value"][node]))])


def metric_report(y_true, y_pred):
    confusion = [[0, 0], [0, 0]]
    for actual, predicted in zip(y_true, y_pred):
        confusion[int(actual)][int(predicted)] += 1
    per_class = {}
    f1_values = []
    recalls = []
    for label, name in ((0, "pas_arrosage"), (1, "arrosage")):
        tp = confusion[label][label]
        fp = confusion[1 - label][label]
        fn = confusion[label][1 - label]
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[name] = {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}
        f1_values.append(f1)
        recalls.append(recall)
    total = sum(sum(row) for row in confusion)
    correct = confusion[0][0] + confusion[1][1]
    return {
        "accuracy": correct / total if total else 0.0,
        "balanced_accuracy": sum(recalls) / len(recalls),
        "macro_f1": sum(f1_values) / len(f1_values),
        "confusion_matrix_labels_0_1": confusion,
        "per_class": per_class,
    }


def error_costs(y_true, y_pred, stress_cost=10.0, water_waste_cost=1.0):
    """Illustrative weighted errors; units are relative cost points, not MAD."""
    fn = sum(int(a == 1 and p == 0) for a, p in zip(y_true, y_pred))
    fp = sum(int(a == 0 and p == 1) for a, p in zip(y_true, y_pred))
    return {"false_negatives_missed_irrigation": fn,
            "false_positives_extra_irrigation": fp,
            "assumed_cost_fn_stress_points": stress_cost,
            "assumed_cost_fp_waste_points": water_waste_cost,
            "weighted_error_cost_points": fn * stress_cost + fp * water_waste_cost}


def annual_holdout(df):
    """Leave one year out; years lacking either class cannot train/test a binary tree."""
    result = {}
    for year in sorted(df.date.dt.year.unique()):
        train, test = df[df.date.dt.year != year], df[df.date.dt.year == year]
        if len(train) < 20 or set(train[TARGET_COL]) != set(CLASSES) or set(test[TARGET_COL]) != set(CLASSES):
            result[str(year)] = {"skipped": "train/test year must contain both target classes"}
            continue
        model = fit_tree(train[FEATURE_COLS].to_numpy(float), train[TARGET_COL].to_numpy(int))
        pred = [predict_one(model, row) for row in test[FEATURE_COLS].to_numpy(float)]
        result[str(year)] = {"n_test": int(len(test)), "metrics": metric_report(test[TARGET_COL], pred),
                             "error_cost": error_costs(test[TARGET_COL], pred)}
    return result


def export_tree(model, output_path):
    c_code = [
        "/**\n * @file tinyml_model_souss.h\n",
        " * @brief Arbre de décision pour le Souss, généré depuis le CSV météo.\n",
        " * @details Métriques de latence et mémoire à relever sur STM32.\n */\n\n",
        "#ifndef TINYML_MODEL_SOUSS_H_\n#define TINYML_MODEL_SOUSS_H_\n\n#include <stdint.h>\n\n",
        "/**\n * @return 1 si irrigation requise, 0 sinon\n */\n",
        "static inline uint8_t tinyml_predict_souss_irrigation(\n",
        "    float temp_mean_c, float humidity_mean_pct, float wind_speed_max_ms,\n",
        "    float solar_radiation_mj, float et0_fao_mm, float p_eff_mm) {\n",
    ]

    def emit(node, depth):
        indent = "    " * depth
        feature_idx = model["feature"][node]
        if feature_idx < 0:
            prediction = int(np.argmax(model["value"][node]))
            c_code.append(f"{indent}return {prediction};\n")
            return
        name = model["feature_names"][feature_idx]
        c_code.append(f"{indent}if ({name} <= {model['threshold'][node]:.4f}f) {{\n")
        emit(model["children_left"][node], depth + 1)
        c_code.append(f"{indent}}} else {{\n")
        emit(model["children_right"][node], depth + 1)
        c_code.append(f"{indent}}}\n")

    emit(0, 1)
    c_code.append("}\n\n#endif /* TINYML_MODEL_SOUSS_H_ */\n")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as header_file:
        header_file.writelines(c_code)

    json_path = os.path.splitext(output_path)[0] + ".json"
    with open(json_path, "w", encoding="utf-8") as model_file:
        json.dump(model, model_file, indent=2)
    print(f"[OK] Header C et modèle JSON exportés : {output_path}, {json_path}")


def train_souss_models():
    if not os.path.exists(DATA_PATH):
        raise FileNotFoundError(f"CSV absent : {DATA_PATH}. Génère d'abord le jeu météo.")

    df = pd.read_csv(DATA_PATH)
    required = ["date", TARGET_COL, *FEATURE_COLS]
    missing = sorted(set(required) - set(df.columns))
    if missing:
        raise ValueError(f"Colonnes manquantes dans le CSV : {', '.join(missing)}")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df[required[1:]] = df[required[1:]].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=required).sort_values("date").reset_index(drop=True)
    df[TARGET_COL] = df[TARGET_COL].astype(int)
    if len(df) < 20 or set(df[TARGET_COL].unique()) != set(CLASSES):
        raise ValueError("Il faut au moins 20 lignes valides et les deux classes pour entraîner le modèle.")

    split_idx = int(len(df) * 0.8)
    train_df, test_df = df.iloc[:split_idx], df.iloc[split_idx:]
    if set(train_df[TARGET_COL].unique()) != set(CLASSES) or set(test_df[TARGET_COL].unique()) != set(CLASSES):
        raise ValueError("Le split chronologique doit contenir les deux classes dans train et test.")

    X_train = train_df[FEATURE_COLS].to_numpy(dtype=float)
    y_train = train_df[TARGET_COL].to_numpy(dtype=int)
    X_test = test_df[FEATURE_COLS].to_numpy(dtype=float)
    y_test = test_df[TARGET_COL].to_numpy(dtype=int)
    print("Source(s) : " + ", ".join(sorted(df["data_source"].astype(str).unique()))
          if "data_source" in df else "[AVERTISSEMENT] Provenance des données absente.")
    print(f"Split chronologique 80/20 : train jusqu'au {train_df['date'].max().date()}, "
          f"test du {test_df['date'].min().date()} au {test_df['date'].max().date()}")
    print(f"Labels test (0=pas d'arrosage, 1=arrosage) : {np.bincount(y_test, minlength=2).tolist()}")

    baseline_class = int(np.bincount(y_train, minlength=2).argmax())
    baseline_metrics = metric_report(y_test, np.full(len(y_test), baseline_class, dtype=int))
    model_eval = fit_tree(X_train, y_train)
    tree_predictions = np.asarray([predict_one(model_eval, row) for row in X_test], dtype=int)
    tree_metrics = metric_report(y_test, tree_predictions)
    # Labels are defined by this rule; this is a fidelity reference, not an independent predictor.
    rule_predictions = (np.maximum(0, test_df["et0_fao_mm"].to_numpy(float) * .85 -
                                  test_df["p_eff_mm"].to_numpy(float)) >= 2.0).astype(int)
    rule_metrics = metric_report(y_test, rule_predictions)
    excluded_features = [c for c in FEATURE_COLS if c not in ("et0_fao_mm", "p_eff_mm")]
    reduced_model = fit_tree(train_df[excluded_features].to_numpy(float), y_train)
    reduced_predictions = [predict_one(reduced_model, row) for row in test_df[excluded_features].to_numpy(float)]
    reduced_metrics = metric_report(y_test, reduced_predictions)
    print(f"Baseline majoritaire : accuracy={baseline_metrics['accuracy']:.3f}, "
          f"balanced_accuracy={baseline_metrics['balanced_accuracy']:.3f}, macro-F1={baseline_metrics['macro_f1']:.3f}")
    print(f"Arbre TinyML         : accuracy={tree_metrics['accuracy']:.3f}, "
          f"balanced_accuracy={tree_metrics['balanced_accuracy']:.3f}, macro-F1={tree_metrics['macro_f1']:.3f}")
    print("Matrice de confusion arbre (lignes réel, colonnes prédit; labels 0,1) :")
    print(np.asarray(tree_metrics["confusion_matrix_labels_0_1"]))
    print(f"Fidélité à la règle agronomique (référence directe) : {rule_metrics}")
    print(f"Variante sans ET0/pluie efficace (anti-fuite, {excluded_features}) : {reduced_metrics}")

    comparison_metrics = {}
    try:
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
        from sklearn.neural_network import MLPClassifier
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        comparators = {
            "random_forest": RandomForestClassifier(
                n_estimators=50, max_depth=5, class_weight="balanced", random_state=42
            ),
            "mlp": make_pipeline(
                StandardScaler(), MLPClassifier(hidden_layer_sizes=(16, 8), max_iter=1000, random_state=42)
            ),
        }
        for name, estimator in comparators.items():
            estimator.fit(X_train, y_train)
            prediction = estimator.predict(X_test)
            comparison_metrics[name] = {
                "accuracy": float(accuracy_score(y_test, prediction)),
                "balanced_accuracy": float(balanced_accuracy_score(y_test, prediction)),
                "macro_f1": float(f1_score(y_test, prediction, average="macro", zero_division=0)),
            }
            print(f"{name} : {comparison_metrics[name]}")
    except ModuleNotFoundError:
        print("[INFO] scikit-learn absent : comparatifs RF/MLP ignorés ; l'arbre TinyML est entraîné sans cette dépendance.")

    final_model = fit_tree(df[FEATURE_COLS].to_numpy(dtype=float), df[TARGET_COL].to_numpy(dtype=int))
    with open(DATA_PATH, "rb") as data_file:
        dataset_sha256 = hashlib.sha256(data_file.read()).hexdigest()
    final_model["training_dataset_sha256"] = dataset_sha256
    export_tree(final_model, EXPORT_C_PATH)
    report = {
        "data_source": sorted(df["data_source"].astype(str).unique()) if "data_source" in df else ["unknown"],
        "dataset_sha256": dataset_sha256,
        "n_rows": int(len(df)),
        "date_start": str(df["date"].min().date()),
        "date_end": str(df["date"].max().date()),
        "features": FEATURE_COLS,
        "target": TARGET_COL,
        "split": "chronological_80_20",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "test_date_start": str(test_df["date"].min().date()),
        "test_date_end": str(test_df["date"].max().date()),
        "baseline_majoritaire": baseline_metrics,
        "decision_tree": tree_metrics,
        "comparators": comparison_metrics,
        "interpretation": "Distillation d'une règle agronomique dans un modèle embarqué; les labels sont calculés par règle et ne sont pas des observations terrain.",
        "direct_rule_reference": rule_metrics,
        "decision_tree_error_cost": error_costs(y_test, tree_predictions),
        "feature_ablation_without_label_inputs": {"features": excluded_features,
            "metrics": reduced_metrics, "error_cost": error_costs(y_test, reduced_predictions)},
        "leave_one_year_out": annual_holdout(df),
        "cost_note": "Coûts illustratifs en points relatifs (FN=10, FP=1), à remplacer par des coûts terrain validés.",
    }
    with open(METRICS_PATH, "w", encoding="utf-8") as metrics_file:
        json.dump(report, metrics_file, indent=2, ensure_ascii=False)
    print(f"[OK] Résultats sauvegardés dans {METRICS_PATH}")


if __name__ == "__main__":
    train_souss_models()
