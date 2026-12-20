import json

import numpy as np
import pandas as pd
import pytest

import diagnose
import predict
import train

HEALTHY = {"type": "M", "air": 300.0, "process": 310.0, "speed": 1500, "torque": 40, "wear": 100}
needs_data = pytest.mark.skipif(not train.DATA_PATH.exists(), reason="dataset not downloaded")


@pytest.fixture(scope="module")
def artifact():
    """A small model fitted on random data, so the saved one is not needed."""
    rng = np.random.default_rng(0)
    X = pd.DataFrame(
        {
            "Type": rng.choice(["L", "M", "H"], 200),
            train.AIR: rng.uniform(295, 305, 200),
            train.PROCESS: rng.uniform(305, 314, 200),
            train.SPEED: rng.uniform(1200, 2800, 200),
            train.TORQUE: rng.uniform(5, 75, 200),
            train.WEAR: rng.uniform(0, 250, 200),
        }
    )
    pipeline = train.make_pipeline(train.make_models()["logreg"], engineered=True)
    pipeline.fit(X, X[train.TORQUE] > 50)
    return {
        "pipeline": pipeline,
        "model": "logreg",
        "features": "engineered",
        "threshold": 0.5,
        "holdout_metrics": {"precision": 1.0, "tp": 3},
    }


@pytest.mark.parametrize(
    ("temp_diff", "speed", "status"),
    [
        (8.5, 1379, "violated"),
        (8.6, 1379, "near"),
        (8.5, 1380, "near"),
        (8.5, 2000, "ok"),
        (12.0, 1300, "ok"),
    ],
)
def test_heat_dissipation_needs_both_conditions(temp_diff, speed, status):
    row = {"temp_diff": temp_diff, train.SPEED: speed}
    assert diagnose.check_heat_dissipation(row)["status"] == status


@pytest.mark.parametrize(
    ("power", "status"),
    [
        (3499.9, "violated"),
        (3500, "near"),
        (3675, "near"),
        (3676, "ok"),
        (8549, "ok"),
        (8550, "near"),
        (9000, "near"),
        (9000.1, "violated"),
    ],
)
def test_power_limits(power, status):
    assert diagnose.check_power({"power": power})["status"] == status


@pytest.mark.parametrize(("quality", "limit"), [("L", 11000), ("M", 12000), ("H", 13000)])
def test_overstrain_limits(quality, limit):
    def check(value):
        return diagnose.check_overstrain({"Type": quality, "wear_torque": value})

    assert check(limit)["status"] == "near"
    assert check(limit * 0.9)["status"] == "ok"
    over = check(limit + 1)
    assert over["status"] == "violated"
    assert over["measurements"][0]["margin"] == -1


@pytest.mark.parametrize(("wear", "status"), [(199, "ok"), (200, "warning"), (253, "warning")])
def test_tool_wear_only_warns(wear, status):
    assert diagnose.check_tool_wear({train.WEAR: wear})["status"] == status


@needs_data
def test_rules_match_dataset_flags():
    df = train.load_data()
    results = diagnose.diagnose(df)
    for i, flag in enumerate(["HDF", "PWF", "OSF"]):
        violated = [checks[i]["status"] == "violated" for checks in results]
        assert violated == (df[flag] == 1).tolist()


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "X"},
        {"air": "abc"},
        {"air": "nan"},
        {"torque": "inf"},
        {"air": 0},
        {"process": -1},
        {"speed": 0},
        {"torque": -0.1},
        {"wear": -1},
        {"wear": None},
    ],
)
def test_invalid_input_is_rejected(bad):
    with pytest.raises(ValueError, match=next(iter(bad))):
        predict.validate(HEALTHY | bad)


@pytest.mark.parametrize(
    "argv", [[], ["--type", "M"], ["--udi", "1", "--wear", "5"], ["--udi", "x"]]
)
def test_cli_errors_go_to_stderr(argv, capsys):
    with pytest.raises(SystemExit) as error:
        predict.main(argv)
    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == "" and "error:" in captured.err


def test_prediction_is_complete_and_deterministic(artifact):
    result = predict.predict(HEALTHY, artifact)
    assert result == predict.predict(HEALTHY, artifact)
    assert 0 <= result["risk_score"] <= 1
    assert result["alarm"] is False
    assert result["agreement"] == {"model_alarm": False, "violated_rules": [], "agree": True}
    assert len(result["diagnosis"]) == 4

    silent = predict.predict(HEALTHY, artifact | {"threshold": 1.1})
    overloaded = predict.predict(HEALTHY | {"torque": 70}, artifact | {"threshold": 1.1})
    assert silent["agreement"]["agree"] is True
    assert overloaded["agreement"]["violated_rules"] == ["power"]
    assert overloaded["agreement"]["agree"] is False


def test_cli_prints_only_json(artifact, monkeypatch, capsys):
    monkeypatch.setattr(predict, "load_artifact", lambda: artifact)
    predict.main([arg for name, v in HEALTHY.items() for arg in (f"--{name}", str(v))])
    assert json.loads(capsys.readouterr().out) == predict.predict(HEALTHY, artifact)


@needs_data
def test_udi_output_has_no_labels(artifact, monkeypatch):
    df = train.load_data()
    X_train, X_test, _, _ = train.split_data(df)
    failed = df[df[train.TARGET] == 1]
    train_udi = int(failed.loc[failed.index.isin(X_train.index), "UDI"].iloc[0])
    test_udi = int(failed.loc[failed.index.isin(X_test.index), "UDI"].iloc[0])
    results = {udi: predict.predict_udi(udi, artifact) for udi in (train_udi, test_udi)}
    assert results[train_udi]["source"]["split"] == "train"
    assert results[test_udi]["source"]["split"] == "test"
    for result in results.values():
        text = json.dumps(result, allow_nan=False)
        assert not any(word in text for word in [train.TARGET, *train.FLAGS])

    # Changing the flags must not change the output. (The target also defines the split.)
    monkeypatch.setattr(train, "load_data", lambda: df.assign(**{f: 1 for f in train.FLAGS}))
    assert predict.predict_udi(test_udi, artifact) == results[test_udi]

    with pytest.raises(ValueError, match="not found"):
        predict.predict_udi(10001, artifact)
