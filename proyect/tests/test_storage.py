"""Capa src/storage.py: sin BUCKET todo va a disco local (P4 — offline primero)."""
import pandas as pd

from src import storage


def test_sin_bucket_el_almacenamiento_es_disco(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", None)
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    destino = storage.write_json("models/vX/metrics.json", {"pr_auc": 0.5})
    assert destino == str(tmp_path / "models/vX/metrics.json")
    assert storage.read_json("models/vX/metrics.json") == {"pr_auc": 0.5}


def test_read_json_devuelve_default_si_no_existe(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", None)
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    assert storage.read_json("no/existe.json", default={"champion": None}) == {"champion": None}


def test_csv_ida_y_vuelta(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", None)
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    storage.write_bytes("data/x.csv", b"a,b\n1,2\n")
    assert storage.read_csv("data/x.csv").equals(pd.DataFrame({"a": [1], "b": [2]}))


def test_sin_bucket_no_se_crea_cliente_s3(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", None)
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    monkeypatch.setattr(storage, "_s3", None)
    storage.write_bytes("k", b"x")
    storage.read_bytes("k")
    assert storage._s3 is None  # ni siquiera importa boto3
