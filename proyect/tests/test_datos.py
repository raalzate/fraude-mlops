"""Validación de datos: el esquema que entrena el modelo es el que acepta la API.

Los CSV son sintéticos (Ley 1581 de 2012): estas pruebas también frenan que alguien
reemplace un CSV por uno con columnas de datos personales.
"""
import pandas as pd
import pytest
from typing import get_args

from app.main import Transaction
from data.generate_data import generate
from src.features import RAW_INPUT

PII = {"nombre", "cedula", "documento", "email", "correo", "telefono", "celular", "direccion", "cuenta"}


@pytest.fixture(scope="module", params=["train_path", "test_path", "production_path"])
def lote(request, cfg):
    return pd.read_csv(cfg["data"][request.param])


def test_esquema_de_los_csv(lote, cfg):
    assert set(RAW_INPUT) <= set(lote.columns)
    assert cfg["data"]["target"] in lote.columns
    assert set(lote[cfg["data"]["target"]].unique()) <= {0, 1}


def test_sin_columnas_de_datos_personales(lote):
    assert not {c.lower() for c in lote.columns} & PII


def test_categorias_del_csv_las_acepta_la_api(lote):
    canales = set(get_args(Transaction.model_fields["canal"].annotation))
    comercios = set(get_args(Transaction.model_fields["tipo_comercio"].annotation))
    assert set(lote["canal"].dropna()) <= canales
    assert set(lote["tipo_comercio"].dropna()) <= comercios


def test_rangos_validos(lote):
    assert (lote["monto"] > 0).all()
    assert lote["hora"].between(0, 23).all()
    assert lote["dia_semana"].between(0, 6).all()


def test_generador_es_reproducible():
    assert generate(300, seed=7).equals(generate(300, seed=7))
