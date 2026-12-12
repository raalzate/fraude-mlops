"""Capa src/features.py: la misma transformación la usan entrenamiento, API y drift."""
import numpy as np
import pandas as pd

from src.features import FEATURES, RAW_INPUT, add_features, clean, prepare

BASE = {"monto": 100_000.0, "monto_promedio_30d": 50_000.0, "hora": 3, "dia_semana": 1,
        "canal": "BREB", "tipo_comercio": "ecommerce", "ciudad": "Cali", "dispositivo_nuevo": 0,
        "intentos_fallidos_login": 0, "distancia_km": 2.0, "txn_ultimas_24h": 1,
        "antiguedad_cuenta_dias": 10, "es_internacional": 0}


def _df(**cambios):
    return pd.DataFrame([{**BASE, **cambios}])


def test_clean_rellena_faltantes_sin_nan():
    df = _df(ciudad=None, distancia_km=np.nan, monto_promedio_30d=np.nan)
    out = clean(df)
    assert out.loc[0, "ciudad"] == "Otra"
    assert out.loc[0, "monto_promedio_30d"] == 100_000.0  # sin historia: el propio monto
    assert not out.isna().any().any()


def test_clean_acota_montos():
    out = clean(_df(monto=-5.0, monto_promedio_30d=10.0))
    assert out.loc[0, "monto"] == 0
    assert out.loc[0, "monto_promedio_30d"] == 1_000  # piso: evita ratios explosivos


def test_features_derivadas():
    out = add_features(clean(_df()))
    assert out.loc[0, "ratio_monto"] == 2.0
    assert out.loc[0, "es_noche"] == 1          # 3 a. m.
    assert out.loc[0, "es_inmediato"] == 1      # Bre-B es inmediato
    assert out.loc[0, "cuenta_nueva"] == 1      # 10 días < 30
    assert np.isclose(out.loc[0, "log_monto"], np.log1p(100_000))


def test_prepare_devuelve_exactamente_las_features_en_orden():
    X = prepare(_df())
    assert list(X.columns) == FEATURES
    assert set(RAW_INPUT) <= set(FEATURES)


def test_prepare_no_muta_la_entrada():
    df = _df(ciudad=None)
    prepare(df)
    assert df.loc[0, "ciudad"] is None
