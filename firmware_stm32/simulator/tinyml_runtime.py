"""Python reference runner for the JSON model exported alongside the C header."""

import json
import math
import os


MODEL_PATH = os.path.join(
    os.path.dirname(__file__),
    "..",
    "Drivers_Custom",
    "Inc",
    "tinyml_model_souss.json",
)


def load_model(path=MODEL_PATH):
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Modèle absent : {path}. Lance d'abord ai_model/train_souss_model.py."
        )
    with open(path, encoding="utf-8") as model_file:
        model = json.load(model_file)
    required = {"feature_names", "classes", "children_left", "children_right", "feature", "threshold", "value"}
    missing = required - set(model)
    if missing:
        raise ValueError(f"Modèle JSON incomplet : {', '.join(sorted(missing))}")
    return model


def predict(model, values):
    """Return (class, number_of_tree_comparisons) using the exported tree."""
    missing = set(model["feature_names"]) - set(values)
    if missing:
        raise ValueError(f"Entrées manquantes : {', '.join(sorted(missing))}")
    normalized = {}
    for name in model["feature_names"]:
        value = float(values[name])
        if not math.isfinite(value):
            raise ValueError(f"Entrée non finie : {name}")
        normalized[name] = value

    node = 0
    comparisons = 0
    while model["feature"][node] >= 0:
        feature_index = model["feature"][node]
        name = model["feature_names"][feature_index]
        threshold = model["threshold"][node]
        node = (
            model["children_left"][node]
            if normalized[name] <= threshold
            else model["children_right"][node]
        )
        comparisons += 1

    leaf_values = model["value"][node]
    class_index = max(range(len(leaf_values)), key=leaf_values.__getitem__)
    return int(model["classes"][class_index]), comparisons
