"""Limpieza y feature engineering compartidos entre entrenamiento, API y monitoreo."""
from __future__ import annotations

import numpy as np
import pandas as pd

NUMERIC = ["monto", "monto_promedio_30d", "hora", "dia_semana", "dispositivo_nuevo",
           "intentos_fallidos_login", "distancia_km", "txn_ultimas_24h",
           "antiguedad_cuenta_dias", "es_internacional"]
CATEGORICAL = ["canal", "tipo_comercio", "ciudad"]
ENGINEERED = ["ratio_monto", "log_monto", "es_noche", "es_inmediato", "cuenta_nueva"]
FEATURES = NUMERIC + CATEGORICAL + ENGINEERED
RAW_INPUT = NUMERIC + CATEGORICAL


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ciudad"] = df["ciudad"].fillna("Otra")
    df["distancia_km"] = df["distancia_km"].fillna(df["distancia_km"].median() if df["distancia_km"].notna().any() else 0)
    df["monto_promedio_30d"] = df["monto_promedio_30d"].fillna(df["monto"])
    df["monto_promedio_30d"] = df["monto_promedio_30d"].clip(lower=1_000)
    df["monto"] = df["monto"].clip(lower=0)
    return df


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ratio_monto"] = df["monto"] / df["monto_promedio_30d"].clip(lower=1_000)
    df["log_monto"] = np.log1p(df["monto"])
    df["es_noche"] = df["hora"].between(0, 5).astype(int)
    df["es_inmediato"] = df["canal"].isin(["BREB", "PSE"]).astype(int)
    df["cuenta_nueva"] = (df["antiguedad_cuenta_dias"] < 30).astype(int)
    return df


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    return add_features(clean(df))[FEATURES]
