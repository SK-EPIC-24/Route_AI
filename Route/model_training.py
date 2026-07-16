"""
model_training.py
------------------
Trains two lightweight ML models directly off the custom dataset:

  1. travel_time_model.pkl  - GradientBoostingRegressor predicting travel
                               time (min) for a road segment from its
                               physical + traffic attributes.
  2. congestion_model.pkl   - RandomForestClassifier predicting a
                               congestion level (Low/Moderate/High) for a
                               road segment at a given time band.

These are used by prediction.py to give the route optimizer *predicted*
travel times / congestion instead of only the static CSV values, so routes
adapt to time-of-day and road conditions. Everything is trained purely on
our own dataset -- no external service is involved.

Run:  python model_training.py
"""

import os
import joblib
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OrdinalEncoder
from sklearn.metrics import mean_absolute_error, accuracy_score

DATASET_DIR = os.path.join(os.path.dirname(__file__), "dataset")
MODELS_DIR = os.path.join(os.path.dirname(__file__), "models")
os.makedirs(MODELS_DIR, exist_ok=True)


def load_training_frame():
    roads = pd.read_csv(os.path.join(DATASET_DIR, "roads.csv"))
    conditions = pd.read_csv(os.path.join(DATASET_DIR, "road_conditions.csv"))
    traffic = pd.read_csv(os.path.join(DATASET_DIR, "traffic.csv"))

    df = roads.merge(conditions, on="Road_ID", how="left")
    df = df.merge(traffic, on="Road_ID", how="left")  # explodes rows per time band -- good for training
    return df


def train_travel_time_model():
    df = load_training_frame()

    cat_cols = ["Road_Type", "Road_Status", "Direction", "Traffic_Level",
                "Surface_Quality", "Time_Band"]
    df[cat_cols] = df[cat_cols].fillna("Unknown")

    encoder = OrdinalEncoder()
    X_cat = encoder.fit_transform(df[cat_cols])

    num_cols = ["Distance_km", "Speed_Limit", "Priority", "Accident_Reports_30d",
                "Congestion_Multiplier"]
    df[num_cols] = df[num_cols].fillna(0)
    X_num = df[num_cols].values

    import numpy as np
    X = np.hstack([X_num, X_cat])
    # Target: effective travel time under that time band's congestion
    y = df["Travel_Time_Min"] * df["Congestion_Multiplier"]

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    model = GradientBoostingRegressor(n_estimators=150, max_depth=3, learning_rate=0.1, random_state=42)
    model.fit(X_train, y_train)
    preds = model.predict(X_test)
    mae = mean_absolute_error(y_test, preds)
    print(f"[travel_time_model] MAE on held-out set: {mae:.3f} minutes")

    joblib.dump({"model": model, "encoder": encoder, "cat_cols": cat_cols, "num_cols": num_cols},
                os.path.join(MODELS_DIR, "travel_time_model.pkl"))
    print("Saved models/travel_time_model.pkl")


def train_congestion_model():
    df = load_training_frame()

    cat_cols = ["Road_Type", "Road_Status", "Direction", "Surface_Quality", "Time_Band"]
    df[cat_cols] = df[cat_cols].fillna("Unknown")

    encoder = OrdinalEncoder()
    X_cat = encoder.fit_transform(df[cat_cols])

    num_cols = ["Distance_km", "Speed_Limit", "Priority", "Accident_Reports_30d"]
    df[num_cols] = df[num_cols].fillna(0)
    X_num = df[num_cols].values

    import numpy as np
    X = np.hstack([X_num, X_cat])
    y = df["Traffic_Level"]

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    model = RandomForestClassifier(n_estimators=200, max_depth=8, random_state=42)
    model.fit(X_train, y_train)
    preds = model.predict(X_test)
    acc = accuracy_score(y_test, preds)
    print(f"[congestion_model] Accuracy on held-out set: {acc:.3f}")

    joblib.dump({"model": model, "encoder": encoder, "cat_cols": cat_cols, "num_cols": num_cols},
                os.path.join(MODELS_DIR, "congestion_model.pkl"))
    print("Saved models/congestion_model.pkl")


if __name__ == "__main__":
    train_travel_time_model()
    train_congestion_model()
