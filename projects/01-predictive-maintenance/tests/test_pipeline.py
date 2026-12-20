import io
import zipfile

import numpy as np
import pandas as pd
import pytest

import download_data
import train


def sample_row(**extra) -> pd.DataFrame:
    row = {
        "Type": "M",
        train.AIR: 300.0,
        train.PROCESS: 310.0,
        train.SPEED: 1500.0,
        train.TORQUE: 40.0,
        train.WEAR: 100.0,
    }
    return pd.DataFrame([row | extra])


def test_engineered_features():
    out = train.add_engineered(sample_row()).iloc[0]
    assert out["temp_diff"] == pytest.approx(10.0)
    assert out["power"] == pytest.approx(40.0 * 1500.0 * 2 * np.pi / 60)
    assert out["wear_torque"] == pytest.approx(4000.0)


def test_no_leaking_columns_reach_the_model():
    forbidden = set(train.FLAGS) | {"UDI", "Product ID", train.TARGET}
    assert not forbidden & set(train.FEATURES + train.ENGINEERED)

    # Even if extra columns are passed in, the preprocessor drops them.
    X = pd.concat([sample_row(TWF=1, UDI=1), sample_row(TWF=0, UDI=2, Type="L")])
    pipeline = train.make_pipeline(train.make_models()["logreg"], engineered=True)
    pipeline.fit(X, [0, 1])
    names = pipeline.named_steps["preprocess"].get_feature_names_out()
    assert not any(flag in name for name in names for flag in forbidden)


def test_best_f1_threshold():
    threshold = train.best_f1_threshold([0, 0, 1, 1], [0.1, 0.4, 0.6, 0.9])
    assert threshold == pytest.approx(0.6)


def test_extract_takes_only_the_csv(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(download_data.CSV_NAME, "a,b\n1,2\n")
        archive.writestr("../evil.py", "raise SystemExit")
    target = download_data.extract_csv(buffer.getvalue(), tmp_path / "data")
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == [target.name]


@pytest.mark.skipif(not train.DATA_PATH.exists(), reason="dataset not downloaded")
def test_dataset_counts_and_split():
    df = train.load_data()
    assert train.label_counts(df) == train.EXPECTED_COUNTS

    X_train, X_test, y_train, y_test = train.split_data(df)
    assert list(X_train.columns) == train.FEATURES
    assert not set(X_train.index) & set(X_test.index)
    assert (len(y_train), len(y_test)) == (8000, 2000)
    assert abs(y_train.mean() - y_test.mean()) < 0.001
