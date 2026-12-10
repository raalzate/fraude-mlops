"""Contrato de la API: lo que un banco integra no puede cambiar sin que algo se ponga rojo."""
import pytest
from fastapi.testclient import TestClient

from app.main import app, decide

TX = {"monto": 85_000, "monto_promedio_30d": 120_000, "hora": 18, "dia_semana": 2,
      "canal": "POS", "tipo_comercio": "supermercado", "ciudad": "Cali",
      "dispositivo_nuevo": 0, "intentos_fallidos_login": 0, "distancia_km": 3,
      "txn_ultimas_24h": 2, "antiguedad_cuenta_dias": 1500, "es_internacional": 0}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_decision_en_los_bordes_lee_config(cfg):
    rev, blo = cfg["decision"]["review_threshold"], cfg["decision"]["block_threshold"]
    assert decide(rev - 1e-9) == "APROBAR"
    assert decide(rev) == "REVISAR"
    assert decide(blo - 1e-9) == "REVISAR"
    assert decide(blo) == "BLOQUEAR"


def test_predict_respeta_el_esquema(client):
    r = client.post("/predict", json=dict(TX, transaction_id="TX-1")).json()
    assert set(r) == {"transaction_id", "fraud_probability", "decision", "model_version", "latency_ms"}
    assert r["transaction_id"] == "TX-1"
    assert 0 <= r["fraud_probability"] <= 1
    assert r["decision"] == decide(r["fraud_probability"])


def test_predict_asigna_id_si_no_viene(client):
    assert client.post("/predict", json=TX).json()["transaction_id"].startswith("TX-")


def test_model_expone_version_metricas_y_umbrales(client, cfg):
    r = client.get("/model").json()
    assert r["version"] == client.get("/health").json()["model_version"]
    assert r["thresholds"] == cfg["decision"]
    assert "pr_auc" in r["metrics"]


@pytest.mark.parametrize("campo,valor", [
    ("monto", 0), ("monto", -10), ("hora", 24), ("dia_semana", 7),
    ("canal", "BITCOIN"), ("dispositivo_nuevo", 2), ("antiguedad_cuenta_dias", -1),
])
def test_validacion_en_el_borde_rechaza_con_422(client, campo, valor):
    assert client.post("/predict", json=dict(TX, **{campo: valor})).status_code == 422


def test_batch_limita_el_tamano(client):
    assert client.post("/predict/batch", json=[]).status_code == 400
    assert client.post("/predict/batch", json=[TX] * 501).status_code == 400
    assert len(client.post("/predict/batch", json=[TX] * 3).json()) == 3
