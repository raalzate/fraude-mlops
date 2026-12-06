import os

os.environ.setdefault("DISABLE_MLFLOW", "1")

import pandas as pd
from fastapi.testclient import TestClient

from data.generate_data import generate
from src.features import FEATURES, prepare


def test_prepare_handles_missing_values():
    df = generate(500, seed=9)
    X = prepare(df)
    assert list(X.columns) == FEATURES
    assert not X.isna().any().any()


def test_generator_fraud_rate_reasonable():
    df = generate(20_000, seed=10)
    assert 0.005 < df.es_fraude.mean() < 0.06


def test_drift_detected_on_production_batch():
    from monitor.drift import run
    r = run()
    assert r["psi"]["canal"] > r["psi"]["dia_semana"]


def _client():
    from app.main import app
    return TestClient(app)


SUSP = {"monto": 4_800_000, "monto_promedio_30d": 150_000, "hora": 2, "dia_semana": 5,
        "canal": "BREB", "tipo_comercio": "transferencia_p2p", "ciudad": "Bogota",
        "dispositivo_nuevo": 1, "intentos_fallidos_login": 3, "distancia_km": 120,
        "txn_ultimas_24h": 6, "antiguedad_cuenta_dias": 400, "es_internacional": 0}
NORMAL = {"monto": 85_000, "monto_promedio_30d": 120_000, "hora": 18, "dia_semana": 2,
          "canal": "POS", "tipo_comercio": "supermercado", "ciudad": "Cali",
          "dispositivo_nuevo": 0, "intentos_fallidos_login": 0, "distancia_km": 3,
          "txn_ultimas_24h": 2, "antiguedad_cuenta_dias": 1500, "es_internacional": 0}


def test_api_health_and_predict():
    with _client() as c:
        assert c.get("/health").json()["status"] == "ok"
        s = c.post("/predict", json=SUSP).json()
        n = c.post("/predict", json=NORMAL).json()
        assert s["fraud_probability"] > n["fraud_probability"]
        assert n["decision"] == "APROBAR"
        assert s["decision"] in ("REVISAR", "BLOQUEAR")


def test_api_validation():
    with _client() as c:
        bad = dict(NORMAL, canal="BITCOIN")
        assert c.post("/predict", json=bad).status_code == 422
        assert c.post("/predict/batch", json=[NORMAL, SUSP]).status_code == 200
