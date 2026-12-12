"""Generador de transacciones sintéticas (contexto colombiano) para el prototipo FraudGuard.

Se usan datos sintéticos porque los datos transaccionales reales están protegidos
(Habeas Data, Ley 1581 de 2012). Los patrones de fraude se inspiran en las
modalidades más reportadas en Colombia: phishing / toma de cuenta (dispositivo nuevo,
intentos fallidos de login), transferencias inmediatas nocturnas (Bre-B / PSE),
montos atípicos frente al historial del cliente y ubicaciones lejanas.

Uso:
    python data/generate_data.py            # genera train.csv, test.csv, production.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

CANALES = ["APP", "WEB", "PSE", "BREB", "POS", "ATM"]
CANALES_P = [0.30, 0.15, 0.15, 0.12, 0.20, 0.08]
COMERCIOS = ["ecommerce", "supermercado", "transferencia_p2p", "combustible",
             "entretenimiento", "servicios_publicos", "apuestas"]
COMERCIOS_P = [0.22, 0.20, 0.20, 0.10, 0.10, 0.13, 0.05]
CIUDADES = ["Bogota", "Medellin", "Cali", "Barranquilla", "Cartagena", "Bucaramanga", "Otra"]
CIUDADES_P = [0.32, 0.18, 0.14, 0.10, 0.06, 0.06, 0.14]


def _sigmoid(x):
    return 1 / (1 + np.exp(-x))


def generate(n: int, seed: int, drift: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    canal_p = np.array(CANALES_P)
    if drift:  # adopción masiva de Bre-B: más transferencias inmediatas
        canal_p = np.array([0.24, 0.10, 0.12, 0.32, 0.16, 0.06])
    canal = rng.choice(CANALES, n, p=canal_p / canal_p.sum())
    tipo = rng.choice(COMERCIOS, n, p=COMERCIOS_P)
    ciudad = rng.choice(CIUDADES, n, p=CIUDADES_P)

    hora = np.clip(rng.normal(14, 4.5, n), 0, 23.99).astype(int)
    if drift:
        noct = rng.random(n) < 0.12
        hora[noct] = rng.integers(0, 5, noct.sum())
    dia_semana = rng.integers(0, 7, n)

    monto_promedio_30d = np.round(rng.lognormal(np.log(180_000), 0.8, n), -2)
    factor = rng.lognormal(0, 0.6 if not drift else 0.75, n)
    monto = np.round(monto_promedio_30d * factor, -2).clip(1_000, 50_000_000)

    antiguedad_cuenta_dias = rng.integers(1, 3650, n)
    dispositivo_nuevo = (rng.random(n) < 0.06).astype(int)
    intentos_fallidos_login = rng.poisson(0.15, n)
    distancia_km = np.round(rng.exponential(8, n), 1)
    txn_ultimas_24h = rng.poisson(2.2, n)
    es_internacional = (rng.random(n) < 0.03).astype(int)

    ratio = monto / monto_promedio_30d
    noche = ((hora >= 0) & (hora <= 5)).astype(int)
    inmediato = np.isin(canal, ["BREB", "PSE"]).astype(int)

    logit = (
        -6.2
        + 1.25 * np.log1p(ratio)
        + 1.6 * dispositivo_nuevo
        + 0.55 * intentos_fallidos_login
        + 0.9 * noche
        + 0.7 * inmediato
        + 0.6 * (distancia_km > 50)
        + 0.25 * np.minimum(txn_ultimas_24h, 10) / 2
        + 1.0 * (antiguedad_cuenta_dias < 30)
        + 0.8 * es_internacional
        + 0.5 * (tipo == "apuestas")
        + 1.3 * dispositivo_nuevo * inmediato
        + 0.8 * noche * (ratio > 3)
    )
    es_fraude = (rng.random(n) < _sigmoid(logit)).astype(int)

    # Comportamiento típico del fraude: montos más altos, más distancia, ráfagas
    f = es_fraude == 1
    monto[f] = np.round(monto[f] * rng.uniform(1.0, 2.5, f.sum()), -2).clip(1_000, 50_000_000)
    distancia_km[f] = np.round(distancia_km[f] + rng.exponential(20, f.sum()), 1)
    txn_ultimas_24h[f] += rng.poisson(1.2, f.sum())

    df = pd.DataFrame({
        "transaction_id": [f"TX{seed}{i:07d}" for i in range(n)],
        "monto": monto,
        "monto_promedio_30d": monto_promedio_30d,
        "hora": hora,
        "dia_semana": dia_semana,
        "canal": canal,
        "tipo_comercio": tipo,
        "ciudad": ciudad,
        "dispositivo_nuevo": dispositivo_nuevo,
        "intentos_fallidos_login": intentos_fallidos_login,
        "distancia_km": distancia_km,
        "txn_ultimas_24h": txn_ultimas_24h,
        "antiguedad_cuenta_dias": antiguedad_cuenta_dias,
        "es_internacional": es_internacional,
        "es_fraude": es_fraude,
    })
    # ruido de calidad de datos (valores faltantes) para el paso de limpieza
    for col, p in [("ciudad", 0.01), ("distancia_km", 0.01), ("monto_promedio_30d", 0.005)]:
        mask = rng.random(n) < p
        df.loc[mask, col] = np.nan
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent))
    ap.add_argument("--n-train", type=int, default=120_000)
    ap.add_argument("--n-test", type=int, default=30_000)
    ap.add_argument("--n-prod", type=int, default=5_000)
    a = ap.parse_args()
    out = Path(a.out)
    for name, n, seed, drift in [("train", a.n_train, 1, False), ("test", a.n_test, 2, False),
                                 ("production", a.n_prod, 3, True)]:
        df = generate(n, seed, drift)
        df.to_csv(out / f"{name}.csv", index=False)
        print(f"{name}: {len(df)} filas, fraude={df.es_fraude.mean():.2%}")


if __name__ == "__main__":
    main()
