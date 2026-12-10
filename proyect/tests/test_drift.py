"""Capa monitor/drift.py: PSI por variable y decisión de alerta."""
import numpy as np
import pandas as pd

from monitor.drift import feature_psi, psi


def test_psi_es_cero_con_distribuciones_iguales():
    assert psi([0.2, 0.3, 0.5], [0.2, 0.3, 0.5]) == 0


def test_psi_crece_con_el_corrimiento():
    leve = psi([0.5, 0.5], [0.45, 0.55])
    fuerte = psi([0.5, 0.5], [0.1, 0.9])
    assert 0 < leve < fuerte


def test_psi_tolera_categorias_ausentes():
    # Una categoría que no aparece en producción no puede dar infinito (log de 0).
    assert np.isfinite(psi([0.5, 0.5], [1.0, 0.0]))


def test_feature_psi_categorica_detecta_cambio_de_canal(cfg):
    ref = {"type": "cat", "freq": {"POS": 0.6, "APP": 0.3, "BREB": 0.1}}
    igual = pd.Series(["POS"] * 60 + ["APP"] * 30 + ["BREB"] * 10)
    con_drift = pd.Series(["POS"] * 20 + ["APP"] * 30 + ["BREB"] * 50)   # Bre-B se dispara
    assert feature_psi(ref, igual) < cfg["monitoring"]["psi_threshold"]
    assert feature_psi(ref, con_drift) > cfg["monitoring"]["psi_threshold"]


def test_feature_psi_numerica_acota_valores_fuera_de_rango():
    ref = {"type": "num", "edges": [0, 10, 20], "freq": [0.5, 0.5]}
    # Valores fuera de los bordes cuentan en el bin extremo en vez de perderse.
    assert np.isfinite(feature_psi(ref, pd.Series([-5.0, 25.0, 5.0, 15.0])))


def test_drift_del_lote_de_produccion_dispara_la_alerta(cfg):
    from monitor.drift import run
    r = run()
    assert r["alert"] is (r["drift_share"] > cfg["monitoring"]["drift_share_alert"])
    assert r["alert"], "el lote simulado trae drift a propósito: si no alerta, el monitor está ciego"
