#!/usr/bin/env python3
"""Progressive evaluation of soil physical/hydraulic features and ERA5-Land soil moisture layers.

Preserves existing legacy rule-distillation results (ai_model/evaluation_souss.json)
while evaluating 4 progressive feature sets (M1 -> M2 -> M3a -> M3b) on:
  - Task A (Regression): Next-day root-zone soil water deficit relative to Field Capacity (mm)
                         and next-day root-zone volumetric soil moisture (m3/m3)
  - Task B (Classification): Soil-aware irrigation requirement at day t+1
  - Task C (Legacy comparison): Legacy agronomic rule label (to demonstrate the difference
                                between rule distillation and hydrological state prediction)

Chronological split is strictly preserved: Train = 2015-2022, Test = 2023-2024.
Also exports a compact STM32-compatible C header (`tinyml_model_souss_enriched.h`).
"""
from __future__ import annotations

import json
import argparse
import hashlib
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    mean_squared_error,
)
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

ROOT = Path(__file__).resolve().parent.parent
ENRICHED_CSV = ROOT / "data" / "souss_parcels_enriched_era5land.csv"
LEGACY_EVAL_JSON = ROOT / "ai_model" / "evaluation_souss.json"
LEGACY_QUANT_JSON = ROOT / "ai_model" / "quantization_souss.json"
OUT_JSON = ROOT / "ai_model" / "evaluation_enriched_soil_v2.json"
EXPORT_ENRICHED_H = ROOT / "firmware_stm32" / "Drivers_Custom" / "Inc" / "tinyml_model_souss_enriched_v2.h"

FEATURE_SETS = {
    "M1_initial_meteo": [
        "temp_mean_c",
        "humidity_mean_pct",
        "wind_speed_max_ms",
        "solar_radiation_mj",
        "et0_fao_mm",
        "p_eff_mm",
    ],
    "M1_meteo_sans_et0_peff": [
        "temp_mean_c",
        "humidity_mean_pct",
        "wind_speed_max_ms",
        "solar_radiation_mj",
    ],
    "M2_enrichi_physique_sol": [
        "temp_mean_c",
        "humidity_mean_pct",
        "wind_speed_max_ms",
        "solar_radiation_mj",
        "et0_fao_mm",
        "p_eff_mm",
        "sand_pct",
        "silt_pct",
        "clay_pct",
        "bulk_density_gcm3",
        "soc_gkg",
        "root_depth_cm",
    ],
    "M3a_enrichi_hydrique_statique": [
        "temp_mean_c",
        "humidity_mean_pct",
        "wind_speed_max_ms",
        "solar_radiation_mj",
        "et0_fao_mm",
        "p_eff_mm",
        "sand_pct",
        "silt_pct",
        "clay_pct",
        "bulk_density_gcm3",
        "soc_gkg",
        "root_depth_cm",
        "field_capacity_pct",
        "wilting_point_pct",
        "theta_crit_pct",
        "awc_mm",
        "raw_mm",
    ],
    "M3b_enrichi_hydrique_era5land": [
        "temp_mean_c",
        "humidity_mean_pct",
        "wind_speed_max_ms",
        "solar_radiation_mj",
        "et0_fao_mm",
        "p_eff_mm",
        "sand_pct",
        "silt_pct",
        "clay_pct",
        "bulk_density_gcm3",
        "soc_gkg",
        "root_depth_cm",
        "field_capacity_pct",
        "wilting_point_pct",
        "theta_crit_pct",
        "awc_mm",
        "raw_mm",
        "sm_0_7cm_m3m3",
        "sm_7_28cm_m3m3",
        "sm_28_100cm_m3m3",
        "sm_root_m3m3",
    ],
}


def eval_reg(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 5),
        "rmse": round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 5),
        "r2": round(float(r2_score(y_true, y_pred)), 5),
    }


def eval_clf(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 5),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, y_pred)), 5),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 5),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 5),
        "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 5),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 5),
    }


def evaluate_spatial_holdout(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_sets: dict[str, list[str]],
) -> dict[str, dict]:
    """Train on two parcels and test future dates from the third parcel."""
    results = {}
    selected_sets = (
        "M1_initial_meteo",
        "M2_enrichi_physique_sol",
        "M3b_enrichi_hydrique_era5land",
    )
    for parcel in sorted(test_df["parcel"].unique()):
        train_fold = train_df[train_df["parcel"] != parcel]
        test_fold = test_df[test_df["parcel"] == parcel]
        y_reg_train = train_fold["target_deficit_fc_next_mm"].to_numpy(float)
        y_reg_test = test_fold["target_deficit_fc_next_mm"].to_numpy(float)
        parcel_results = {
            "train_parcels": sorted(train_fold["parcel"].unique().tolist()),
            "n_test": int(len(test_fold)),
            "feature_sets": {},
        }
        for set_name in selected_sets:
            cols = feature_sets[set_name]
            reg = DecisionTreeRegressor(max_depth=5, min_samples_leaf=15, random_state=42)
            reg.fit(train_fold[cols].to_numpy(float), y_reg_train)
            reg_pred = reg.predict(test_fold[cols].to_numpy(float))
            parcel_results["feature_sets"][set_name] = {
                "deficit_regression": eval_reg(y_reg_test, reg_pred)
            }
        results[parcel] = parcel_results
    return results


def tune_residual_tree(
    fit_df: pd.DataFrame,
    validation_df: pd.DataFrame,
    feature_names: list[str],
) -> dict[str, float | int | str]:
    """Choose a small residual tree using the 2022 chronological validation window."""
    x_fit = fit_df[feature_names].to_numpy(float)
    y_delta = (
        fit_df["target_deficit_fc_next_mm"].to_numpy(float)
        - fit_df["soil_deficit_fc_mm"].to_numpy(float)
    )
    x_valid = validation_df[feature_names].to_numpy(float)
    current_deficit = validation_df["soil_deficit_fc_mm"].to_numpy(float)
    y_valid = validation_df["target_deficit_fc_next_mm"].to_numpy(float)

    candidates = []
    for max_depth in (4, 6, 8, 10, 12):
        for min_samples_leaf in (10, 20, 40):
            model = DecisionTreeRegressor(
                max_depth=max_depth,
                min_samples_leaf=min_samples_leaf,
                random_state=42,
            )
            model.fit(x_fit, y_delta)
            prediction = np.maximum(0.0, current_deficit + model.predict(x_valid))
            scores = eval_reg(y_valid, prediction)
            candidates.append(
                (
                    scores["mae"],
                    scores["rmse"],
                    max_depth,
                    min_samples_leaf,
                    scores,
                )
            )
    mae, rmse, max_depth, min_samples_leaf, scores = min(
        candidates, key=lambda candidate: candidate[:4]
    )
    return {
        "max_depth": max_depth,
        "min_samples_leaf": min_samples_leaf,
        "validation_mae": mae,
        "validation_rmse": rmse,
        "validation_r2": scores["r2"],
        "validation_window": "2022",
    }


def export_sklearn_tree_to_c(
    reg: DecisionTreeRegressor,
    feature_names: list[str],
    out_path: Path,
) -> dict[str, int]:
    """Export a residual-deficit tree and a RAW-threshold decision to pure C."""
    required_features = ("sm_root_m3m3", "field_capacity_pct", "root_depth_cm", "raw_mm")
    missing_features = [name for name in required_features if name not in feature_names]
    if missing_features:
        raise ValueError(f"Fonctionnalités requises absentes de l'export C : {missing_features}")

    sm_idx = feature_names.index("sm_root_m3m3")
    fc_idx = feature_names.index("field_capacity_pct")
    root_idx = feature_names.index("root_depth_cm")
    raw_idx = feature_names.index("raw_mm")
    lines = [
        "/**",
        " * @file tinyml_model_souss_enriched_v2.h",
        " * @brief Prévision du déficit J+1 par arbre résiduel, avec décision RAW.",
        " *        Généré par ai_model/train_enriched_soil_model.py (sans dépendance externe C).",
        " */",
        "#ifndef TINYML_MODEL_SOUSS_ENRICHED_V2_H_",
        "#define TINYML_MODEL_SOUSS_ENRICHED_V2_H_",
        "",
        "#include <stdint.h>",
        "",
        f"#define SOUSS_ENRICHED_NUM_FEATURES {len(feature_names)}",
        "",
        "static inline float tinyml_predict_enriched_delta_mm(const float *x) {",
    ]

    tree = reg.tree_

    def walk(node: int, depth: int):
        pad = "    " * depth
        feat = int(tree.feature[node])
        if feat < 0:
            lines.append(f"{pad}return {float(tree.value[node][0][0]):.5f}f;")
            return
        threshold = float(tree.threshold[node])
        lines.append(
            f"{pad}if (x[{feat}] <= {threshold:.5f}f) {{ /* {feature_names[feat]} */"
        )
        walk(int(tree.children_left[node]), depth + 1)
        lines.append(f"{pad}}} else {{")
        walk(int(tree.children_right[node]), depth + 1)
        lines.append(f"{pad}}}")

    walk(0, 1)
    lines.extend(
        [
            "}",
            "",
            "static inline float tinyml_predict_enriched_deficit_mm(const float *x) {",
            f"    float current_deficit = (x[{fc_idx}] - x[{sm_idx}] * 100.0f)",
            f"        * x[{root_idx}] * 0.1f;",
            "    if (current_deficit < 0.0f) current_deficit = 0.0f;",
            "    float prediction = current_deficit + tinyml_predict_enriched_delta_mm(x);",
            "    return prediction > 0.0f ? prediction : 0.0f;",
            "}",
            "",
            "static inline uint8_t tinyml_predict_enriched_irrigation(const float *x) {",
            f"    return tinyml_predict_enriched_deficit_mm(x) >= x[{raw_idx}] ? 1U : 0U;",
            "}",
            "",
            "#endif /* TINYML_MODEL_SOUSS_ENRICHED_V2_H_ */",
        ]
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    reg_nodes = int(reg.tree_.node_count)
    return {
        "header_bytes": out_path.stat().st_size,
        "residual_tree_nodes": reg_nodes,
        "residual_tree_depth": int(reg.get_depth()),
        "estimated_float_node_table_bytes_not_exported": reg_nodes * 8,
        "input_buffer_float_bytes": len(feature_names) * 4,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-json", type=Path, default=OUT_JSON)
    parser.add_argument("--export-header", type=Path, default=EXPORT_ENRICHED_H)
    args = parser.parse_args()

    if not ENRICHED_CSV.exists():
        raise FileNotFoundError(f"Dataset manquant : {ENRICHED_CSV}")

    metadata_path = ENRICHED_CSV.with_name("souss_parcels_enriched_metadata.json")
    if not metadata_path.exists():
        raise FileNotFoundError(f"Métadonnées de provenance manquantes : {metadata_path}")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    actual_sha256 = hashlib.sha256(ENRICHED_CSV.read_bytes()).hexdigest()
    if actual_sha256 != metadata.get("csv_sha256"):
        raise ValueError("Le SHA-256 du CSV ne correspond pas à ses métadonnées de provenance.")

    df = pd.read_csv(ENRICHED_CSV)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["date", "parcel"]).reset_index(drop=True)
    required_columns = {
        "parcel",
        "target_deficit_fc_next_mm",
        "target_sm_root_next_m3m3",
        "target_irrigation_soil_aware_next",
        "soil_deficit_fc_mm",
        "sm_root_m3m3",
        "legacy_water_required",
        *[column for columns in FEATURE_SETS.values() for column in columns],
    }
    missing_columns = sorted(required_columns - set(df.columns))
    if missing_columns:
        raise ValueError(f"Colonnes requises absentes du CSV enrichi : {missing_columns}")
    static_features = [
        "sand_pct", "silt_pct", "clay_pct", "bulk_density_gcm3", "soc_gkg",
        "root_depth_cm", "field_capacity_pct", "wilting_point_pct", "theta_crit_pct",
        "awc_mm", "raw_mm",
    ]
    if df.groupby("parcel")[static_features].nunique().gt(1).any().any():
        raise ValueError("Une caractéristique statique du sol varie dans les lignes d'une même parcelle.")
    if df[static_features].isna().any().any():
        raise ValueError("Une caractéristique statique du sol est manquante.")

    train_df = df[df["date"] < "2023-01-01"].copy()
    test_df = df[df["date"] >= "2023-01-01"].copy()
    fit_df = train_df[train_df["date"] < "2022-01-01"].copy()
    validation_df = train_df[
        (train_df["date"] >= "2022-01-01") & (train_df["date"] < "2023-01-01")
    ].copy()
    if train_df.empty or test_df.empty or fit_df.empty or validation_df.empty:
        raise ValueError("Le CSV doit couvrir le train 2015-2021, la validation 2022 et le test 2023-2024.")

    print(f"Jeu enrichi : {len(df)} lignes | Train (2015-2022)={len(train_df)} | Test (2023-2024)={len(test_df)}")

    reg_results = {}
    legacy_check_results = {}
    importance_results = {}

    # Persistence baseline for regression (predicting tomorrow's deficit == today's deficit)
    y_reg_test = test_df["target_deficit_fc_next_mm"].to_numpy(float)
    y_reg_persist = test_df["soil_deficit_fc_mm"].to_numpy(float)
    reg_results["baseline_persistence"] = {"persistence_t": eval_reg(y_reg_test, y_reg_persist)}

    y_sm_test = test_df["target_sm_root_next_m3m3"].to_numpy(float)
    y_sm_persist = test_df["sm_root_m3m3"].to_numpy(float)
    sm_persistence_metrics = eval_reg(y_sm_test, y_sm_persist)

    y_clf_test = test_df["target_irrigation_soil_aware_next"].to_numpy(int)
    y_reg_train = train_df["target_deficit_fc_next_mm"].to_numpy(float)
    y_leg_train = train_df["legacy_water_required"].to_numpy(int)
    y_leg_test = test_df["legacy_water_required"].to_numpy(int)

    class_train_counts = {
        str(key): int(value)
        for key, value in zip(*np.unique(
            train_df["target_irrigation_soil_aware_next"].to_numpy(int),
            return_counts=True,
        ))
    }
    class_test_counts = {
        str(key): int(value)
        for key, value in zip(*np.unique(y_clf_test, return_counts=True))
    }
    if len(class_test_counts) < 2:
        classification_status = {
            "status": "not_evaluable_single_class_test",
            "target": "target_irrigation_soil_aware_next",
            "train_class_counts": class_train_counts,
            "test_class_counts": class_test_counts,
            "reason": (
                "La cible dérivée de seuils hydriques ne contient qu'une classe dans le test "
                "chronologique. Les scores de classification seraient non informatifs."
            ),
        }
    else:
        classification_status = {
            "status": "descriptive_target_only",
            "target": "target_irrigation_soil_aware_next",
            "train_class_counts": class_train_counts,
            "test_class_counts": class_test_counts,
            "reason": (
                "Cette étiquette est dérivée d'une règle appliquée à ERA5-Land, pas d'observations "
                "d'irrigation terrain; la prédiction continue du déficit est l'évaluation principale."
            ),
        }

    m3b_cols = FEATURE_SETS["M3b_enrichi_hydrique_era5land"]
    residual_tree_config = tune_residual_tree(fit_df, validation_df, m3b_cols)
    exported_residual_tree = None

    for set_name, cols in FEATURE_SETS.items():
        X_train = train_df[cols].to_numpy(float)
        X_test = test_df[cols].to_numpy(float)

        # Forecast next-day root-zone water deficit measured by ERA5-Land.
        reg_models = {
            "decision_tree_d5": DecisionTreeRegressor(max_depth=5, min_samples_leaf=15, random_state=42),
            "random_forest": RandomForestRegressor(n_estimators=50, max_depth=8, min_samples_leaf=10, random_state=42, n_jobs=1),
            "hist_gbr": HistGradientBoostingRegressor(max_depth=6, max_iter=100, random_state=42),
            "mlp": make_pipeline(
                StandardScaler(),
                MLPRegressor(hidden_layer_sizes=(24, 12), max_iter=250, random_state=42),
            ),
        }
        reg_results[set_name] = {}
        for mname, model in reg_models.items():
            model.fit(X_train, y_reg_train)
            t_inf0 = time.perf_counter()
            preds = model.predict(X_test)
            inf_us_per_sample = ((time.perf_counter() - t_inf0) * 1e6) / len(X_test)
            metrics = eval_reg(y_reg_test, preds)
            metrics["host_inference_us_per_sample"] = round(inf_us_per_sample, 3)
            reg_results[set_name][mname] = metrics

            if set_name in ("M2_enrichi_physique_sol", "M3a_enrichi_hydrique_statique", "M3b_enrichi_hydrique_era5land") and mname == "random_forest":
                perm = permutation_importance(model, X_test, y_reg_test, n_repeats=8, random_state=42, n_jobs=1)
                imp_list = [
                    {
                        "feature": col,
                        "permutation_importance_mean": round(float(perm.importances_mean[i]), 5),
                        "permutation_importance_std": round(float(perm.importances_std[i]), 5),
                        "tree_gini_importance": round(float(model.feature_importances_[i]), 5),
                        "is_static_soil_feature": col in {
                            "sand_pct", "silt_pct", "clay_pct", "bulk_density_gcm3", "soc_gkg",
                            "root_depth_cm", "field_capacity_pct", "wilting_point_pct",
                            "theta_crit_pct", "awc_mm", "raw_mm",
                        },
                    }
                    for i, col in enumerate(cols)
                ]
                imp_list.sort(key=lambda x: x["permutation_importance_mean"], reverse=True)
                importance_results[f"regression_deficit_{set_name}"] = imp_list

        # Predict the change from today's deficit and add it to the persistence baseline.
        residual_model = DecisionTreeRegressor(
            max_depth=int(residual_tree_config["max_depth"]),
            min_samples_leaf=int(residual_tree_config["min_samples_leaf"]),
            random_state=42,
        )
        current_deficit_train = train_df["soil_deficit_fc_mm"].to_numpy(float)
        residual_model.fit(X_train, y_reg_train - current_deficit_train)
        t_inf0 = time.perf_counter()
        residual_prediction = np.maximum(
            0.0,
            y_reg_persist + residual_model.predict(X_test),
        )
        residual_inf_us = ((time.perf_counter() - t_inf0) * 1e6) / len(X_test)
        residual_metrics = eval_reg(y_reg_test, residual_prediction)
        residual_metrics["host_inference_us_per_sample"] = round(residual_inf_us, 3)
        reg_results[set_name]["persistence_plus_residual_tree"] = residual_metrics
        if set_name == "M3b_enrichi_hydrique_era5land":
            exported_residual_tree = residual_model

        # --- Task C: Legacy rule distillation check across feature sets ---
        if set_name in ("M1_initial_meteo", "M1_meteo_sans_et0_peff", "M2_enrichi_physique_sol", "M3b_enrichi_hydrique_era5land"):
            dt_leg = DecisionTreeClassifier(max_depth=4, min_samples_leaf=8, class_weight="balanced", random_state=42)
            dt_leg.fit(X_train, y_leg_train)
            legacy_check_results[set_name] = eval_clf(y_leg_test, dt_leg.predict(X_test))

    if exported_residual_tree is None:
        raise RuntimeError("Le modèle résiduel M3b n'a pas été entraîné.")

    # Next-day root-zone moisture is a secondary continuous target.
    sm_reg = RandomForestRegressor(n_estimators=50, max_depth=8, min_samples_leaf=10, random_state=42, n_jobs=1)
    sm_reg.fit(train_df[m3b_cols].to_numpy(float), train_df["target_sm_root_next_m3m3"].to_numpy(float))
    sm_pred_metrics = eval_reg(y_sm_test, sm_reg.predict(test_df[m3b_cols].to_numpy(float)))

    stm32_stats = export_sklearn_tree_to_c(exported_residual_tree, m3b_cols, args.export_header)

    with open(LEGACY_EVAL_JSON, encoding="utf-8") as f:
        legacy_eval = json.load(f)
    with open(LEGACY_QUANT_JSON, encoding="utf-8") as f:
        legacy_quant = json.load(f)

    spatial_holdout = evaluate_spatial_holdout(train_df, test_df, FEATURE_SETS)
    flash_budget_bytes = 524288
    ram_budget_bytes = 98304
    report = {
        "dataset": {
            "path": str(ENRICHED_CSV.relative_to(ROOT)),
            "sha256": actual_sha256,
            "source_metadata": str(metadata_path.relative_to(ROOT)),
            "n_rows": int(len(df)),
            "train_rows_2015_2022": int(len(train_df)),
            "test_rows_2023_2024": int(len(test_df)),
            "classification_target": "target_irrigation_soil_aware_next",
            "classification_target_definition": (
                "À J+1 : humidité de la zone racinaire sous le seuil critique, ou "
                "ETc - pluie efficace >= 2 mm et humidité sous capacité au champ."
            ),
            "test_class_distribution_soil_aware": {
                "0_no_irrigation": int((y_clf_test == 0).sum()),
                "1_irrigation": int((y_clf_test == 1).sum()),
            },
            "methodological_note": (
                "Séparation strictement chronologique (2015-2022 train, 2023-2024 test). "
                "Les paramètres SoilGrids/OpenLandMap sont des propriétés statiques par parcelle "
                "(3 localisations géographiques) associées aux séries journalières, et non des mesures "
                "indépendantes quotidiennes. La cible principale est le déficit hydrique ERA5-Land J+1; "
                "la cible binaire dérivée des seuils est rapportée à part et n'est pas assimilée à une "
                "observation d'irrigation."
            ),
            "coordinate_and_spatial_limitations": metadata.get("coordinate_note"),
        },
        "legacy_preserved_baseline": {
            "decision_tree_accuracy": legacy_eval["decision_tree"]["accuracy"],
            "decision_tree_balanced_accuracy": legacy_eval["decision_tree"]["balanced_accuracy"],
            "decision_tree_macro_f1": legacy_eval["decision_tree"]["macro_f1"],
            "ablation_no_et0_peff_macro_f1": legacy_eval["feature_ablation_without_label_inputs"]["metrics"]["macro_f1"],
            "stm32_dwt_inference_cycles_mean": legacy_quant["stm32_hardware_measurement"]["inference_cycles_mean"],
            "stm32_dwt_inference_cycles_max": legacy_quant["stm32_hardware_measurement"]["inference_cycles_max"],
            "stm32_int8_model_nodes": legacy_quant["model_nodes"],
            "stm32_int8_estimated_bytes": legacy_quant["estimated_int8_model_storage_bytes"],
        },
        "regression_next_day_water_deficit_mm": reg_results,
        "regression_next_day_soil_moisture_m3m3": {
            "persistence_t": sm_persistence_metrics,
            "M3b_random_forest": sm_pred_metrics,
        },
        "residual_tree_tuning": residual_tree_config,
        "classification_next_day_soil_aware_irrigation": classification_status,
        "legacy_rule_distillation_comparison": legacy_check_results,
        "feature_importance_test_set": importance_results,
        "spatial_holdout_future_test": spatial_holdout,
        "stm32_enriched_export": {
            "header_path": str(args.export_header),
            **stm32_stats,
            "flash_budget_stm32f401re_bytes": flash_budget_bytes,
            "ram_budget_stm32f401re_bytes": ram_budget_bytes,
            "source_header_fits_flash_budget": stm32_stats["header_bytes"] < flash_budget_bytes,
            "input_buffer_fits_ram_budget": stm32_stats["input_buffer_float_bytes"] < ram_budget_bytes,
            "hardware_measurement_status": "not_measured_for_enriched_model",
            "decision_note": (
                "La fonction d'irrigation C applique le seuil RAW au déficit prédit; elle n'est pas "
                "un classifieur indépendant entraîné sur la cible binaire dégénérée."
            ),
            "resource_estimate_note": (
                "Les octets du header sont du texte source, pas la taille du binaire lié. "
                "Le budget ne confirme pas à lui seul la compatibilité Flash/RAM; compiler "
                "l'application de production et mesurer sur NUCLEO-F401RE."
            ),
        },
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[OK] Rapport enrichi sauvegardé dans {args.out_json}")
    print("\n--- Résumé Régression (Déficit hydrique J+1 en mm) ---")
    for fs_name, models in reg_results.items():
        for mname, vals in models.items():
            print(f"  {fs_name:32s} | {mname:18s} | MAE={vals['mae']:.3f} | RMSE={vals['rmse']:.3f} | R²={vals['r2']:.4f}")
    print("\n--- Classification dérivée ---")
    print(" ", classification_status)
    print("\n--- Export STM32 Enrichi ---")
    print(" ", stm32_stats)


if __name__ == "__main__":
    main()
