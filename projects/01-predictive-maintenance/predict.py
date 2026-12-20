"""Score one machine state and check it against the physical rules; prints JSON."""

import argparse
import json
import math
from pathlib import Path

import joblib
import pandas as pd

import train
from diagnose import diagnose

# Command-line name -> dataset column. The column names carry the units.
INPUTS = {
    "type": "Type",
    "air": train.AIR,
    "process": train.PROCESS,
    "speed": train.SPEED,
    "torque": train.TORQUE,
    "wear": train.WEAR,
}
POSITIVE = {"air", "process", "speed"}
DECIMALS = 6

NOTES = [
    "The dataset is synthetic; results do not show performance on a real machine.",
    "risk_score is a model score, not a calibrated probability of failure.",
    "alarm is true when risk_score >= threshold.",
    "Margins are signed: negative means past the limit. relative_margin = margin / limit.",
    "past_limit uses unrounded values, so it can be true at a displayed margin of 0.",
    "agree compares the alarm with the violated rules only; near and warning do not count.",
]
TRAIN_ROW_NOTE = "This row was used to fit the model, so its risk_score is optimistic."


def validate(values: dict) -> dict:
    """Check raw inputs and return them keyed by dataset column."""
    missing = [name for name in INPUTS if values.get(name) is None]
    if missing:
        raise ValueError(f"missing inputs: {', '.join(missing)}")
    if values["type"] not in ("L", "M", "H"):
        raise ValueError(f"type must be L, M or H, got {values['type']!r}")
    row = {"Type": values["type"]}
    for name, column in list(INPUTS.items())[1:]:
        try:
            value = float(values[name])
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a number, got {values[name]!r}") from None
        if not math.isfinite(value):
            raise ValueError(f"{name} must be finite, got {value}")
        if name in POSITIVE and value <= 0:
            raise ValueError(f"{name} must be positive, got {value}")
        if value < 0:
            raise ValueError(f"{name} must not be negative, got {value}")
        row[column] = value
    return row


def load_artifact(path: Path = train.MODEL_PATH) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run train.py first")
    return joblib.load(path)


def predict(values: dict, artifact: dict | None = None) -> dict:
    """Predict from explicit inputs: type, air, process, speed, torque, wear."""
    row = validate(values)
    artifact = artifact or load_artifact()
    X = pd.DataFrame([row])
    score = float(artifact["pipeline"].predict_proba(X)[0, 1])
    alarm = score >= artifact["threshold"]
    checks = diagnose(X)[0]
    violated = [c["check"] for c in checks if c["status"] == "violated"]
    return {
        "source": {"kind": "explicit"},
        "inputs": row,
        "risk_score": round(score, DECIMALS),
        "threshold": round(artifact["threshold"], DECIMALS),
        "alarm": alarm,
        "diagnosis": checks,
        "agreement": {
            "model_alarm": alarm,
            "violated_rules": violated,
            "agree": alarm == bool(violated),
        },
        "model": {
            "name": artifact["model"],
            "features": artifact["features"],
            "holdout_metrics": {
                k: round(v, DECIMALS) for k, v in artifact["holdout_metrics"].items()
            },
        },
        "notes": list(NOTES),
    }


def predict_udi(udi: int, artifact: dict | None = None) -> dict:
    """Predict for a dataset row. Only the model inputs are read, never the labels."""
    df = train.load_data()
    match = df[df["UDI"] == udi]
    if match.empty:
        raise ValueError(f"udi {udi} not found; use {df['UDI'].min()}-{df['UDI'].max()}")
    record = match.iloc[0]
    result = predict({name: record[column] for name, column in INPUTS.items()}, artifact)
    in_train = match.index[0] in train.split_data(df)[0].index
    result["source"] = {"kind": "dataset", "udi": udi, "split": "train" if in_train else "test"}
    if in_train:
        result["notes"].append(TRAIN_ROW_NOTE)
    return result


def build_parser(description: str) -> argparse.ArgumentParser:
    """Parser with the machine-state options, shared with report.py."""
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("--udi", type=int, help="dataset row; replaces all other inputs")
    parser.add_argument("--type", help="product quality: L, M or H")
    for name, column in list(INPUTS.items())[1:]:
        parser.add_argument(f"--{name}", help=column)
    return parser


def predict_args(values: dict) -> dict:
    """Predict from parsed options: either udi or the explicit inputs."""
    values = dict(values)
    udi = values.pop("udi")
    if udi is None:
        return predict(values)
    if any(v is not None for v in values.values()):
        raise ValueError("use either --udi or the explicit inputs, not both")
    return predict_udi(udi)


def main(argv: list[str] | None = None) -> None:
    parser = build_parser(__doc__)
    try:
        result = predict_args(vars(parser.parse_args(argv)))
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))  # message on stderr, exit code 2
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
