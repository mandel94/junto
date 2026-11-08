"""
LightGBM gira in un processo separato: training e predizione funzionano anche con pandas già caricato.

Il import di pandas qui sotto è di proposito: è la condizione che faceva crashare LightGBM
(access violation su Windows) quando girava nello stesso processo.
"""
import numpy as np
import pandas as pd  # noqa: F401  (caricato prima di LightGBM, come nell'app)

from ranking.lgbm_client import predict, train

PARAMS = {"n_estimators": 50, "learning_rate": 0.05, "max_depth": 5, "random_state": 42, "verbose": -1}


def test_train_and_predict_run_in_worker():
    rng = np.random.default_rng(0)
    X = rng.random((200, 7))  # con meno di ~40 righe LightGBM non può dividere i dati e predice una costante
    y = X[:, 0]

    blob, preds_val = train(X[:150], y[:150], X[150:], PARAMS)
    assert preds_val.shape == (50,)

    preds = predict(blob, X)
    assert preds.shape == (200,)
    assert np.isfinite(preds).all()
    assert np.corrcoef(preds, y)[0, 1] > 0.5


def test_predict_accepts_memoryview_blob():
    # Il checkpoint letto dal DB arriva come memoryview (BYTEA di psycopg), non come bytes
    rng = np.random.default_rng(1)
    X = rng.random((200, 7))
    y = X[:, 0]

    blob, _ = train(X[:150], y[:150], X[150:], PARAMS)
    preds = predict(memoryview(blob), X)
    assert preds.shape == (200,)
    assert np.isfinite(preds).all()
