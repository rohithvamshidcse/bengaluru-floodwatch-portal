"""
Train Flood Risk Prediction Model — Bengaluru Flood Watch Portal
"""
import json
import os
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
import features

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE, "training_data.csv")
MODEL_DIR = os.path.join(BASE, "model")
MODEL_PATH = os.path.join(MODEL_DIR, "flood_model.joblib")
METRICS_PATH = os.path.join(MODEL_DIR, "metrics.json")

def main():
    os.makedirs(MODEL_DIR, exist_ok=True)
    df = pd.read_csv(DATA_PATH)
    X, y = df[features.FEATURES], df["risk_class"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )
    formula_thresholds = features.fit_thresholds(features.formula_score(X_train), y_train)
    y_pred_formula = features.apply_thresholds(features.formula_score(X_test), formula_thresholds)
    formula_acc = accuracy_score(y_test, y_pred_formula)

    model = RandomForestClassifier(
        n_estimators=100, max_depth=16, min_samples_split=10, random_state=42, n_jobs=-1
    )
    model.fit(X_train, y_train)
    y_pred_ml = model.predict(X_test)
    ml_acc = accuracy_score(y_test, y_pred_ml)

    report = classification_report(y_test, y_pred_ml, target_names=features.CLASS_NAMES, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_test, y_pred_ml)
    importances = dict(sorted(zip(features.FEATURES, [round(float(v), 4) for v in model.feature_importances_]), key=lambda x: -x[1]))

    joblib.dump({
        "model": model,
        "model_name": "Random Forest Classifier",
        "features": features.FEATURES,
        "formula_thresholds": formula_thresholds,
    }, MODEL_PATH)

    with open(METRICS_PATH, "w") as f:
        json.dump({
            "model_name": "Random Forest Classifier",
            "ml_accuracy": round(float(ml_acc), 4),
            "formula_accuracy": round(float(formula_acc), 4),
            "improvement_pct": round(float((ml_acc - formula_acc) * 100), 2),
            "classes": features.CLASS_NAMES,
            "classification_report": report,
            "confusion_matrix": cm.tolist(),
            "feature_importances": importances,
            "train_samples": len(X_train),
            "test_samples": len(X_test),
        }, f, indent=2)
    print(f"Trained! ML Accuracy: {ml_acc*100:.2f}% vs Formula: {formula_acc*100:.2f}%")

if __name__ == "__main__":
    main()
