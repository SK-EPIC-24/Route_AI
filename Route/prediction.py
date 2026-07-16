"""
prediction.py
--------------
Loads the trained travel-time and congestion models (models/*.pkl) and
exposes simple predict_* helpers used by app.py / route_optimizer.py to
enrich routing with ML-predicted conditions instead of only static CSV
values. Falls back gracefully if models haven't been trained yet.
"""

import os
import joblib
import numpy as np

MODELS_DIR = os.path.join(os.path.dirname(__file__), "models")

_travel_time_bundle = None
_congestion_bundle = None


def _load(path):
    if os.path.exists(path):
        return joblib.load(path)
    return None


def _get_travel_time_bundle():
    global _travel_time_bundle
    if _travel_time_bundle is None:
        _travel_time_bundle = _load(os.path.join(MODELS_DIR, "travel_time_model.pkl"))
    return _travel_time_bundle


def _get_congestion_bundle():
    global _congestion_bundle
    if _congestion_bundle is None:
        _congestion_bundle = _load(os.path.join(MODELS_DIR, "congestion_model.pkl"))
    return _congestion_bundle


def models_available():
    return _get_travel_time_bundle() is not None and _get_congestion_bundle() is not None


def predict_travel_time(edge_data: dict, time_band: str) -> float:
    """Predict effective travel time (minutes) for a road segment at a
    given time band. Returns None if the model isn't trained yet."""
    bundle = _get_travel_time_bundle()
    if bundle is None:
        return None

    row_cat = [[edge_data["road_type"], edge_data["road_status"], edge_data["direction"],
                edge_data["traffic_level"], edge_data.get("surface_quality", "Fair"), time_band]]
    row_num = [[edge_data["distance_km"], edge_data["speed_limit"], edge_data["priority"],
                edge_data.get("accident_reports", 0), edge_data.get("congestion_multiplier", 1.0)]]

    X_cat = bundle["encoder"].transform(row_cat)
    X = np.hstack([np.array(row_num), X_cat])
    return float(bundle["model"].predict(X)[0])


def predict_congestion(edge_data: dict, time_band: str) -> str:
    """Predict a congestion level label (Low/Moderate/High) for a road
    segment at a given time band. Returns None if the model isn't trained."""
    bundle = _get_congestion_bundle()
    if bundle is None:
        return None

    row_cat = [[edge_data["road_type"], edge_data["road_status"], edge_data["direction"],
                edge_data.get("surface_quality", "Fair"), time_band]]
    row_num = [[edge_data["distance_km"], edge_data["speed_limit"], edge_data["priority"],
                edge_data.get("accident_reports", 0)]]

    X_cat = bundle["encoder"].transform(row_cat)
    X = np.hstack([np.array(row_num), X_cat])
    return bundle["model"].predict(X)[0]
