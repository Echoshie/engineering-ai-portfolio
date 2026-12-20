"""Train and evaluate machine-failure classifiers on AI4I 2020."""

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    matthews_corrcoef,
    precision_recall_curve,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

SEED = 42
DATA_PATH = Path(__file__).resolve().parent / "data" / "ai4i2020.csv"
MODEL_PATH = Path(__file__).resolve().parent / "models" / "model.joblib"

TARGET = "Machine failure"
AIR = "Air temperature [K]"
PROCESS = "Process temperature [K]"
SPEED = "Rotational speed [rpm]"
TORQUE = "Torque [Nm]"
WEAR = "Tool wear [min]"

NUMERIC = [AIR, PROCESS, SPEED, TORQUE, WEAR]
CATEGORICAL = ["Type"]
ENGINEERED = ["temp_diff", "power", "wear_torque"]
# An explicit allow-list: identifiers and the failure-mode flags never reach a model.
FEATURES = CATEGORICAL + NUMERIC
FLAGS = ["TWF", "HDF", "PWF", "OSF", "RNF"]
COLUMNS = ["UDI", "Product ID"] + FEATURES + [TARGET] + FLAGS

# Counts reported by third parties; printed for comparison here, enforced only in the tests.
EXPECTED_COUNTS = {
    "failures": 339,
    "TWF": 46,
    "HDF": 115,
    "PWF": 95,
    "OSF": 98,
    "RNF": 19,
    "failures_without_flag": 9,
    "rnf_without_failure": 18,
}


def load_data(path: Path = DATA_PATH) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run download_data.py first")
    df = pd.read_csv(path, encoding="utf-8-sig")
    if df.shape != (10000, 14):
        raise ValueError(f"Unexpected shape: {df.shape}")
    if set(df.columns) != set(COLUMNS):
        raise ValueError(f"Unexpected columns: {list(df.columns)}")
    if df.isna().any().any():
        raise ValueError("Missing values found")
    if set(df[TARGET].unique()) != {0, 1}:
        raise ValueError("Target is not binary")
    return df


def label_counts(df: pd.DataFrame) -> dict[str, int]:
    failed = df[TARGET] == 1
    counts = {"failures": int(failed.sum())}
    counts.update({flag: int(df[flag].sum()) for flag in FLAGS})
    counts["failures_without_flag"] = int((failed & (df[FLAGS].sum(axis=1) == 0)).sum())
    counts["rnf_without_failure"] = int((~failed & (df["RNF"] == 1)).sum())
    return counts


def add_engineered(X: pd.DataFrame) -> pd.DataFrame:
    """Row-wise physics features; no statistics are learned from the data."""
    return X.assign(
        temp_diff=X[PROCESS] - X[AIR],
        power=X[TORQUE] * X[SPEED] * 2 * np.pi / 60,  # watts
        wear_torque=X[WEAR] * X[TORQUE],
    )


def make_pipeline(model, engineered: bool) -> Pipeline:
    numeric = NUMERIC + (ENGINEERED if engineered else [])
    steps = []
    if engineered:
        steps.append(("engineer", FunctionTransformer(add_engineered)))
    preprocess = ColumnTransformer(
        [
            ("num", StandardScaler(), numeric),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ]
    )
    steps += [("preprocess", preprocess), ("model", model)]
    return Pipeline(steps)


def make_models() -> dict:
    return {
        "dummy": DummyClassifier(strategy="prior"),
        "logreg": LogisticRegression(class_weight="balanced", max_iter=1000),
        "random_forest": RandomForestClassifier(n_estimators=300, random_state=SEED),
        "hist_gb": HistGradientBoostingClassifier(random_state=SEED),
    }


def split_data(df: pd.DataFrame):
    return train_test_split(
        df[FEATURES], df[TARGET], test_size=0.2, stratify=df[TARGET], random_state=SEED
    )


def best_f1_threshold(y_true, proba) -> float:
    """Probability cut-off (predict positive if >= it) that maximises F1."""
    precision, recall, thresholds = precision_recall_curve(y_true, proba)
    precision, recall = precision[:-1], recall[:-1]  # last point has no threshold
    denom = precision + recall
    f1 = np.divide(2 * precision * recall, denom, out=np.zeros_like(denom), where=denom > 0)
    return float(thresholds[np.argmax(f1)])


def evaluate(name, engineered, X_train, X_test, y_train, y_test) -> tuple[dict, Pipeline]:
    """Cross-validate and pick the threshold on train, then score the holdout once.

    The returned pipeline is fitted on the training split only.
    """
    pipeline = make_pipeline(make_models()[name], engineered)
    folds = list(
        StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED).split(X_train, y_train)
    )
    oof = cross_val_predict(pipeline, X_train, y_train, cv=folds, method="predict_proba")[:, 1]
    fold_ap = [average_precision_score(y_train.iloc[i], oof[i]) for _, i in folds]
    # The dummy gives a constant score, so tuning its threshold is meaningless.
    threshold = 0.5 if name == "dummy" else best_f1_threshold(y_train, oof)

    proba = pipeline.fit(X_train, y_train).predict_proba(X_test)[:, 1]
    pred = (proba >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_test, pred, labels=[0, 1]).ravel()
    metrics = {
        "model": name,
        "features": "engineered" if engineered else "raw",
        "cv_pr_auc": float(np.mean(fold_ap)),
        "cv_std": float(np.std(fold_ap)),
        "test_pr_auc": average_precision_score(y_test, proba),
        "threshold": threshold,
        "precision": precision_score(y_test, pred, zero_division=0),
        "recall": recall_score(y_test, pred, zero_division=0),
        "f1": f1_score(y_test, pred, zero_division=0),
        "mcc": matthews_corrcoef(y_test, pred),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
    }
    return metrics, pipeline


def save_model(metrics: dict, pipeline: Pipeline, path: Path = MODEL_PATH) -> None:
    """Save the pipeline with its threshold and the holdout metrics that describe it."""
    names = ["test_pr_auc", "precision", "recall", "f1", "mcc", "tn", "fp", "fn", "tp"]
    artifact = {
        "pipeline": pipeline,
        "model": metrics["model"],
        "features": metrics["features"],
        "threshold": metrics["threshold"],
        "holdout_metrics": {name: metrics[name] for name in names},
    }
    path.parent.mkdir(exist_ok=True)
    joblib.dump(artifact, path)


def main() -> None:
    df = load_data()
    print(f"Shape: {df.shape}")
    for key, value in label_counts(df).items():
        expected = EXPECTED_COUNTS[key]
        status = "ok" if value == expected else f"DIFFERS (expected {expected})"
        print(f"  {key}: {value} {status}")

    X_train, X_test, y_train, y_test = split_data(df)
    print(f"Train: {len(y_train)} ({y_train.sum()} failures)")
    print(f"Test:  {len(y_test)} ({y_test.sum()} failures)\n")

    runs = [
        evaluate(name, engineered, X_train, X_test, y_train, y_test)
        for engineered in (False, True)
        for name in make_models()
    ]
    results = pd.DataFrame([metrics for metrics, _ in runs])
    print(results.to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    best = results.loc[results["cv_pr_auc"].idxmax()]
    print(
        f"\nSelected by train CV PR-AUC: {best['model']} ({best['features']}), "
        f"threshold {best['threshold']:.3f}"
    )
    print(f"Holdout confusion matrix: TN={best['tn']} FP={best['fp']} "
          f"FN={best['fn']} TP={best['tp']}")
    save_model(*runs[best.name])


if __name__ == "__main__":
    # Run through the imported module: pickle must store "train.add_engineered", not
    # "__main__.add_engineered", or predict.py cannot load the model.
    import train

    train.main()
